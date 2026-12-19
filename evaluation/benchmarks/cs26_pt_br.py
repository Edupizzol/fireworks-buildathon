"""Evaluate paired Brazilian Portuguese/English extraction and Spanish-free CSL mapping (CS-26)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter
from collections.abc import Mapping
from itertools import combinations
from pathlib import Path
from typing import Any

from counterspec_contracts import validate_spec

from counterspec_backend import solver
from counterspec_backend.analysis.adapters import AnalysisFailure, Deadline
from counterspec_backend.extraction import LiveExtractor
from counterspec_backend.extraction.provider import InvalidCompletion
from counterspec_backend.interpretations import CSLSemanticValidator

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evaluation.benchmarks.cs16_provider import DEFAULT_BASE_URL, metered_provider_from_env
from evaluation.benchmarks.cs16_runner import ambiguity_label_from_id, verify_witness
from evaluation.benchmarks.cs16_scoring import exact_set_match, infer_category, normalize_labels

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = ROOT / "evaluation/datasets/pt/paired.json"
DEFAULT_OUTPUT = ROOT / "evaluation/results/cs26_pt_br.json"


def load_pairs(path: Path = DEFAULT_DATASET) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    manifest = path.with_name("SHA256SUMS")
    if manifest.exists():
        expected = manifest.read_text(encoding="utf-8").strip().split()[0]
        if digest != expected:
            raise ValueError(f"PT/EN dataset digest mismatch: expected {expected}, got {digest}")
    data = json.loads(raw.decode("utf-8"))
    if data.get("schema_version") != 1 or data.get("split") != "pt_br_paired":
        raise ValueError("Expected a schema_version 1 pt_br_paired dataset")
    pairs = data.get("pairs")
    if not isinstance(pairs, list) or len(pairs) != 6:
        raise ValueError("Expected six paired Portuguese/English cases")
    seen: set[str] = set()
    for pair in pairs:
        identifier = pair.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in seen:
            raise ValueError(f"Invalid or duplicate pair id: {identifier!r}")
        seen.add(identifier)
        for language in ("en", "pt"):
            source = pair.get(language)
            if not isinstance(source, str) or not source:
                raise ValueError(f"{identifier}: missing {language} source")
            for section in ("ambiguities", "missing_facts", "unsupported"):
                for item in pair.get("expected", {}).get(section, []):
                    key = f"{language}_evidence"
                    for quote in item.get(key, []):
                        if source.count(quote) != 1:
                            raise ValueError(f"{identifier}: {language} evidence must occur once: {quote!r}")
            for item in pair.get("expected", {}).get("controls", []):
                for quote in item.get(f"{language}_evidence", []):
                    if source.count(quote) != 1:
                        raise ValueError(f"{identifier}: {language} control evidence must occur once: {quote!r}")
    return data, digest


def _labels(spec) -> tuple[str, ...]:
    return normalize_labels(ambiguity_label_from_id(item.id) for item in spec.ambiguities)


def run_one(provider, validator, text: str, language: str, *, provider_timeout_ms: int, analyze_timeout_ms: int, solver_timeout_ms: int) -> dict[str, Any]:
    extractor = LiveExtractor(provider, validator, attempt_timeout_ms=provider_timeout_ms)
    provider.begin_record()
    start = time.perf_counter_ns()
    status = "ok"
    labels: tuple[str, ...] = ()
    span_preserved: bool | None = None
    pair_results: list[dict[str, Any]] = []
    failure_category: str | None = None
    try:
        result = extractor.extract(text, deadline=Deadline.start(analyze_timeout_ms), language=language)
        spec = validate_spec(result.specification_json)
        labels = _labels(spec)
        span_preserved = spec.source == text and bool(spec.source_evidence) and all(
            text[item.start:item.end] == item.quote for item in spec.source_evidence
        )
        for left, right in combinations((item.id for item in spec.interpretations), 2):
            try:
                pair = solver.compare_pair(spec, left, right, timeout_ms=solver_timeout_ms)
                pair_results.append({
                    "status": pair.status.value,
                    "witness_valid": verify_witness(spec, pair),
                })
            except Exception:
                pair_results.append({"status": "REPLAY_FAILURE", "witness_valid": None})
    except AnalysisFailure as exc:
        if exc.code in {"missing_facts", "unsupported_specification"}:
            status = "missing_facts" if exc.code == "missing_facts" else "unsupported"
        elif exc.code == "timeout":
            status, failure_category = "timeout", "timeout"
        elif exc.code in {"dependency_failure", "unavailable_dependency"}:
            status, failure_category = "provider_error", exc.code
        else:
            status, failure_category = "error", exc.code
    except TimeoutError:
        status, failure_category = "timeout", "timeout"
    except (InvalidCompletion, ValueError):
        status, failure_category = "invalid_output", "invalid_output"
    usage = provider.record_usage()
    latency_ms = (time.perf_counter_ns() - start) / 1_000_000
    inferred = infer_category(status, labels)
    return {
        "language": language,
        "status": status,
        "inferred_category": inferred,
        "ambiguity_labels": list(labels),
        "span_preserved": span_preserved,
        "pair_results": pair_results,
        "failure_category": failure_category,
        "latency_ms": round(latency_ms, 3),
        "calls": usage.get("calls", 0),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run CS-26 paired Portuguese/English evaluation")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--model", default=os.environ.get("COUNTERSPEC_INFERENCE_MODEL", ""))
    parser.add_argument("--base-url", default=os.environ.get("COUNTERSPEC_INFERENCE_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--provider-timeout-ms", type=int, default=20_000)
    parser.add_argument("--analyze-timeout-ms", type=int, default=45_000)
    parser.add_argument("--solver-timeout-ms", type=int, default=2_000)
    args = parser.parse_args(argv)

    api_key = os.environ.get("COUNTERSPEC_INFERENCE_API_KEY", "").strip()
    if not args.model.strip() or not api_key:
        parser.error(
            "Set --model (or COUNTERSPEC_INFERENCE_MODEL) and COUNTERSPEC_INFERENCE_API_KEY; "
            "the harness does not fabricate live results.",
        )
    dataset, digest = load_pairs(args.dataset)
    env = {
        **os.environ,
        "COUNTERSPEC_INFERENCE_API_KEY": api_key,
        "COUNTERSPEC_INFERENCE_MODEL": args.model.strip(),
        "COUNTERSPEC_INFERENCE_BASE_URL": args.base_url,
    }
    provider = metered_provider_from_env(env)
    if provider is None:
        parser.error("Runtime inference configuration is incomplete; no PT/EN results were fabricated.")
    validator = CSLSemanticValidator()
    pair_records = []
    mismatches = []
    for pair in dataset["pairs"]:
        expected_labels = normalize_labels(item["label"] for item in pair["expected"].get("ambiguities", []))
        expected_category = pair["category"]
        runs = {}
        for key in ("en", "pt"):
            language = "pt-BR" if key == "pt" else "en"
            runs[key] = run_one(
                provider, validator, pair[key], language,
                provider_timeout_ms=args.provider_timeout_ms,
                analyze_timeout_ms=args.analyze_timeout_ms,
                solver_timeout_ms=args.solver_timeout_ms,
            )
        pt, en = runs["pt"], runs["en"]
        for run in (pt, en):
            run["interpretation_set_match"] = (
                run["inferred_category"] == expected_category
                and exact_set_match(run["ambiguity_labels"], expected_labels)
            )
            run["category_match"] = run["inferred_category"] == expected_category
        status_agreement = pt["status"] == en["status"]
        label_agreement = set(pt["ambiguity_labels"]) == set(en["ambiguity_labels"])
        record = {
            "id": pair["id"],
            "domain": pair["domain"],
            "expected_category": expected_category,
            "expected_labels": list(expected_labels),
            "pt": pt,
            "en": en,
            "status_agreement": status_agreement,
            "label_agreement": label_agreement,
        }
        pair_records.append(record)
        if not (pt["interpretation_set_match"] and en["interpretation_set_match"] and status_agreement and label_agreement):
            mismatches.append(pair["id"])
    summary = {
        "pairs": len(pair_records),
        "pt_interpretation_match": sum(record["pt"]["interpretation_set_match"] for record in pair_records),
        "en_interpretation_match": sum(record["en"]["interpretation_set_match"] for record in pair_records),
        "pt_span_preserved": sum(record["pt"]["span_preserved"] is True for record in pair_records),
        "en_span_preserved": sum(record["en"]["span_preserved"] is True for record in pair_records),
        "status_agreement": sum(record["status_agreement"] for record in pair_records),
        "label_agreement": sum(record["label_agreement"] for record in pair_records),
        "mismatches": mismatches,
        "pt_status_counts": dict(sorted(Counter(record["pt"]["status"] for record in pair_records).items())),
        "en_status_counts": dict(sorted(Counter(record["en"]["status"] for record in pair_records).items())),
    }
    result = {
        "schema_version": 1,
        "benchmark": "cs26_pt_br",
        "dataset": {
            "path": "evaluation/datasets/pt/paired.json",
            "sha256": digest,
            "pair_count": len(pair_records),
        },
        "config": {
            "model": args.model.strip(),
            "temperature": 0,
            "max_tokens": 8192,
            "prompt_version": "cs08-live-v2+pt-br-v1",
            "provider_schema": "csl_v1_grouped_ast_v1",
            "reasoning_effort": provider.reasoning_effort,
            "seed": provider.seed,
            "provider_timeout_ms": args.provider_timeout_ms,
            "analyze_timeout_ms": args.analyze_timeout_ms,
            "solver_timeout_ms": args.solver_timeout_ms,
        },
        "summary": summary,
        "records": pair_records,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
