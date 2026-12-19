"""Deterministic CS-16 scoring for frozen holdout annotations and benchmark outputs."""

from __future__ import annotations

import math
import statistics
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

AMBIGUITY_LABELS = frozenset({
    "boundary_inclusion",
    "operation_ordering",
    "rounding_position",
    "percentage_composition",
    "boolean_grouping",
    "rule_precedence",
})
COMPLETED_SOLVER_STATUSES = frozenset({"DIVERGENT", "EQUIVALENT_WITHIN_DOMAIN"})


def normalize_labels(labels: Iterable[str]) -> tuple[str, ...]:
    """Return a sorted, unique tuple of non-empty labels."""

    return tuple(sorted({label for label in labels if isinstance(label, str) and label}))


def exact_set_match(predicted: Iterable[str], gold: Iterable[str]) -> bool:
    """Return whether two label collections represent the same set."""

    return set(normalize_labels(predicted)) == set(normalize_labels(gold))


def infer_category(status: str, ambiguity_labels: Iterable[str]) -> str | None:
    """Map a system outcome to the holdout category vocabulary."""

    if status == "missing_facts":
        return "missing_information"
    if status == "unsupported":
        return "unsupported"
    if status != "ok":
        return None
    labels = normalize_labels(ambiguity_labels)
    if not labels:
        return "explicit"
    if len(labels) == 1:
        return "single_ambiguity"
    return "multiple_ambiguities"


def classify_failure(code: str | None) -> tuple[str, str | None]:
    """Map an internal failure code to a benchmark status and failure category."""

    if code == "missing_facts":
        return "missing_facts", None
    if code == "unsupported_specification":
        return "unsupported", None
    if code == "timeout":
        return "timeout", "timeout"
    if code == "invalid_output":
        return "invalid_output", "invalid_output"
    if code in {"dependency_failure", "unavailable_dependency"}:
        return "provider_error", code
    if code:
        return "error", code
    return "error", "unknown"


def percentile(values: Sequence[float], p: float) -> float | None:
    """Nearest-rank percentile, returning None for an empty sample."""

    if not values:
        return None
    if not 0 <= p <= 100:
        raise ValueError("percentile must be between 0 and 100")
    ordered = sorted(float(value) for value in values)
    rank = max(1, math.ceil((p / 100.0) * len(ordered)))
    return ordered[rank - 1]


def _metric(count: int, total: int) -> dict[str, Any]:
    return {"count": count, "total": total, "rate": None if total == 0 else count / total}


def _gold_labels(example: Mapping[str, Any]) -> tuple[str, ...]:
    expected = example.get("expected", {})
    return normalize_labels(item.get("label", "") for item in expected.get("ambiguities", []))


def _language_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    explicit = [row for row in rows if row["gold_category"] == "explicit"]
    missing = [row for row in rows if row["gold_category"] == "missing_information"]
    unsupported = [row for row in rows if row["gold_category"] == "unsupported"]
    abstention_rows = [*missing, *unsupported]
    return {
        "interpretation_set_accuracy": _metric(sum(row["interpretation_match"] for row in rows), total),
        "category_accuracy": _metric(sum(row["category_match"] for row in rows), total),
        "false_ambiguity_rate": _metric(sum(row["false_ambiguity"] for row in explicit), len(explicit)),
        "abstention_accuracy": _metric(
            sum(row["abstention_correct"] is True for row in abstention_rows), len(abstention_rows),
        ),
        "abstention_by_type": {
            "missing_information": _metric(
                sum(row["abstention_correct"] is True for row in missing), len(missing),
            ),
            "unsupported": _metric(
                sum(row["abstention_correct"] is True for row in unsupported), len(unsupported),
            ),
        },
        "status_counts": dict(sorted(Counter(row["status"] for row in rows).items())),
    }


def _breakdown(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, Any]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row[key]), []).append(row)
    return {name: _language_metrics(group) for name, group in sorted(grouped.items())}


def score_records(
    records: Sequence[Mapping[str, Any]],
    holdout: Mapping[str, Any],
) -> dict[str, Any]:
    """Score sanitized benchmark records against the frozen CS-14 holdout.

    Records may cover the full 30-example holdout or a predeclared balanced
    subset. Denominators are always the number of records supplied, never an
    inferred or extrapolated population.
    """

    examples = {example["id"]: example for example in holdout["examples"]}
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    pair_results: list[Mapping[str, Any]] = []
    failure_counts: Counter[str] = Counter()
    latencies: list[float] = []
    calls = 0
    input_tokens = 0
    output_tokens = 0
    input_usage_records = 0
    output_usage_records = 0

    for record in records:
        record_id = record.get("id")
        if not isinstance(record_id, str) or record_id not in examples:
            raise ValueError(f"Unknown holdout example id: {record_id!r}")
        if record_id in seen:
            raise ValueError(f"Duplicate benchmark record id: {record_id!r}")
        seen.add(record_id)

        example = examples[record_id]
        gold_category = example["category"]
        gold_labels = _gold_labels(example)
        status = str(record.get("status", "error"))
        pred_labels = normalize_labels(record.get("ambiguity_labels", ()))
        pred_category = infer_category(status, pred_labels)
        interpretation_match = pred_category == gold_category and exact_set_match(pred_labels, gold_labels)
        category_match = pred_category == gold_category
        false_ambiguity = gold_category == "explicit" and (status != "ok" or bool(pred_labels))
        if gold_category == "missing_information":
            abstention_correct: bool | None = status == "missing_facts"
        elif gold_category == "unsupported":
            abstention_correct = status == "unsupported"
        else:
            abstention_correct = None

        failure_category = record.get("failure_category")
        if failure_category:
            failure_counts[str(failure_category)] += 1

        latency = record.get("latency_ms")
        if isinstance(latency, (int, float)) and not isinstance(latency, bool):
            latencies.append(float(latency))

        record_calls = record.get("calls")
        if isinstance(record_calls, int) and not isinstance(record_calls, bool) and record_calls >= 0:
            calls += record_calls
        record_input = record.get("input_tokens")
        if isinstance(record_input, int) and not isinstance(record_input, bool) and record_input >= 0:
            input_tokens += record_input
            input_usage_records += 1
        record_output = record.get("output_tokens")
        if isinstance(record_output, int) and not isinstance(record_output, bool) and record_output >= 0:
            output_tokens += record_output
            output_usage_records += 1

        for pair in record.get("pair_results", ()) or ():
            if isinstance(pair, Mapping):
                pair_results.append(pair)

        rows.append({
            "id": record_id,
            "domain": example["domain"],
            "gold_category": gold_category,
            "predicted_category": pred_category,
            "status": status,
            "predicted_labels": pred_labels,
            "gold_labels": gold_labels,
            "interpretation_match": interpretation_match,
            "category_match": category_match,
            "false_ambiguity": false_ambiguity,
            "abstention_correct": abstention_correct,
        })

    divergent_pairs = [pair for pair in pair_results if pair.get("status") == "DIVERGENT"]
    completed_pairs = [pair for pair in pair_results if pair.get("status") in COMPLETED_SOLVER_STATUSES]
    valid_witnesses = sum(pair.get("witness_valid") is True for pair in divergent_pairs)
    total = len(rows)

    return {
        "language_extraction": {
            **_language_metrics(rows),
            "per_domain": _breakdown(rows, "domain"),
            "per_category": _breakdown(rows, "gold_category"),
            "failure_classifications": dict(sorted(failure_counts.items())),
        },
        "symbolic_verification": {
            "witness_validity_rate": _metric(valid_witnesses, len(divergent_pairs)),
            "solver_completion_rate": _metric(len(completed_pairs), len(pair_results)),
            "solver_pair_status_counts": dict(sorted(Counter(str(pair.get("status", "UNKNOWN")) for pair in pair_results).items())),
        },
        "runtime": {
            "latency_ms": {
                "count": len(latencies),
                "median": statistics.median(latencies) if latencies else None,
                "p95": percentile(latencies, 95),
            },
            "model_usage": {
                "calls": calls,
                "input_tokens": input_tokens if input_usage_records == total else None,
                "output_tokens": output_tokens if output_usage_records == total else None,
                "records_with_input_usage": input_usage_records,
                "records_with_output_usage": output_usage_records,
                "records": total,
            },
        },
    }
