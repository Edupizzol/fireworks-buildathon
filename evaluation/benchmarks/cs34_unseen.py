"""Run the CS-34 unseen-domain generalization probes on the unmodified pipeline."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from counterspec_backend.interpretations import CSLSemanticValidator

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evaluation.benchmarks.cs16_provider import DEFAULT_BASE_URL, metered_provider_from_env
from evaluation.benchmarks.cs16_runner import (
    COUNTERSPEC_PROMPT_VERSION,
    COUNTERSPEC_PROVIDER_SCHEMA,
    run_counterspec_record,
)
from evaluation.benchmarks.cs16_scoring import score_records

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = ROOT / "evaluation/datasets/unseen/unseen.json"
DEFAULT_OUTPUT = ROOT / "evaluation/results/cs34_unseen.json"
ALLOWED_DOMAINS = {
    "subscription-billing",
    "loyalty-points",
    "delivery-fees",
    "inventory-thresholds",
}


def load_unseen(path: Path = DEFAULT_DATASET) -> tuple[dict[str, Any], str]:
    """Load the unseen-domain probe set and verify its checked-in digest."""

    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    manifest = path.with_name("SHA256SUMS")
    if manifest.exists():
        expected = manifest.read_text(encoding="utf-8").strip().split()[0]
        if digest != expected:
            raise ValueError(f"Unseen dataset digest mismatch: expected {expected}, got {digest}")
    data = json.loads(raw.decode("utf-8"))
    if data.get("schema_version") != 1 or data.get("split") != "unseen_probe":
        raise ValueError("Expected a schema_version 1 unseen_probe dataset")
    examples = data.get("examples")
    if not isinstance(examples, list) or not examples:
        raise ValueError("Expected a non-empty unseen-domain probe set")
    seen: set[str] = set()
    domains: set[str] = set()
    for example in examples:
        identifier = example.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in seen:
            raise ValueError(f"Invalid or duplicate unseen example id: {identifier!r}")
        seen.add(identifier)
        domain = example.get("domain")
        if domain not in ALLOWED_DOMAINS:
            raise ValueError(f"Unexpected unseen domain: {domain!r}")
        domains.add(domain)
        source = example.get("source")
        expected = example.get("expected")
        if not isinstance(source, str) or not source or not isinstance(expected, Mapping):
            raise ValueError(f"Malformed unseen example: {identifier}")
        for section in ("ambiguities", "missing_facts", "unsupported"):
            items = expected.get(section, [])
            if not isinstance(items, list):
                raise ValueError(f"{identifier}: expected.{section} must be a list")
            for item in items:
                for quote in item.get("evidence", []):
                    if not isinstance(quote, str) or source.count(quote) != 1:
                        raise ValueError(f"{identifier}: evidence quote must occur exactly once: {quote!r}")
    if domains != ALLOWED_DOMAINS:
        raise ValueError(f"Expected all four unseen domains, found: {sorted(domains)}")
    return data, digest


def build_unseen_result(
    *,
    records: Sequence[Mapping[str, Any]],
    dataset: Mapping[str, Any],
    dataset_digest: str,
    model: str,
    provider_timeout_ms: int,
    analyze_timeout_ms: int,
    solver_timeout_ms: int,
    reasoning_effort: str | None = None,
    seed: int | None = None,
) -> dict[str, Any]:
    status_counts = dict(sorted(Counter(str(record.get("status", "error")) for record in records).items()))
    return {
        "schema_version": 1,
        "benchmark": "cs34_unseen",
        "dataset": {
            "path": "evaluation/datasets/unseen/unseen.json",
            "sha256": dataset_digest,
            "example_count": len(dataset["examples"]),
            "scored_count": len(records),
            "domains": sorted({str(example["domain"]) for example in dataset["examples"]}),
        },
        "config": {
            "model": model,
            "temperature": 0,
            "max_tokens": 8192,
            "prompt_version": COUNTERSPEC_PROMPT_VERSION,
            "provider_schema": COUNTERSPEC_PROVIDER_SCHEMA,
            "reasoning_effort": reasoning_effort,
            "seed": seed,
            "provider_timeout_ms": provider_timeout_ms,
            "analyze_timeout_ms": analyze_timeout_ms,
            "solver_timeout_ms": solver_timeout_ms,
            "max_attempts": 2,
        },
        "summary": {
            "status_counts": status_counts,
            "ok_records": status_counts.get("ok", 0),
            "abstention_records": status_counts.get("missing_facts", 0) + status_counts.get("unsupported", 0),
            "provider_errors": status_counts.get("provider_error", 0),
            "timeouts": status_counts.get("timeout", 0),
        },
        "records": list(records),
        "metrics": score_records(records, dataset),
    }


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run CS-34 unseen-domain generalization probes")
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

    dataset, digest = load_unseen(args.dataset)
    env = {
        **os.environ,
        "COUNTERSPEC_INFERENCE_API_KEY": api_key,
        "COUNTERSPEC_INFERENCE_MODEL": args.model.strip(),
        "COUNTERSPEC_INFERENCE_BASE_URL": args.base_url,
    }
    provider = metered_provider_from_env(env)
    if provider is None:
        parser.error("Runtime inference configuration is incomplete; no unseen-domain results were fabricated.")

    validator = CSLSemanticValidator()
    records = [
        run_counterspec_record(
            example,
            provider,
            validator,
            provider_timeout_ms=args.provider_timeout_ms,
            analyze_timeout_ms=args.analyze_timeout_ms,
            solver_timeout_ms=args.solver_timeout_ms,
        )
        for example in dataset["examples"]
    ]
    result = build_unseen_result(
        records=records,
        dataset=dataset,
        dataset_digest=digest,
        model=args.model.strip(),
        provider_timeout_ms=args.provider_timeout_ms,
        analyze_timeout_ms=args.analyze_timeout_ms,
        solver_timeout_ms=args.solver_timeout_ms,
        reasoning_effort=provider.reasoning_effort,
        seed=provider.seed,
    )
    _write_json(args.output, result)
    print(json.dumps({"summary": result["summary"], "metrics": result["metrics"]}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
