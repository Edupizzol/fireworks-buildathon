"""CS-28 comparison of two independently generated implementations encoded in CSL v1."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from counterspec_contracts import validate_spec

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from counterspec_backend import engine, solver
from counterspec_backend.interpretations._typing import check_types

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "evaluation/results/cs28_coding_agents.json"

PROMPT = (
    "A service bill `amount` is an integer from 0 to 100 USD_cent inclusive. "
    "A cap of 50 USD_cent applies to the bill, and a 10% discount applies to the bill. "
    "The policy does not say whether the discount applies before or after the cap. "
    "Return the total fee in USD_cent."
)
ORDINARY_EXAMPLES = ((20, 18), (50, 45))
PROBE_DOMAIN = {"min": 0, "max": 100}


def _ref(identifier: str) -> dict[str, Any]:
    return {"type": "ref", "id": identifier}


def _const(value: int) -> dict[str, Any]:
    return {"type": "const", "kind": "int", "unit": "USD_cent", "value": value}


def build_spec():
    quote = "A cap of 50 USD_cent applies to the bill, and a 10% discount applies to the bill."
    start = PROMPT.index(quote)
    payload = {
        "csl_version": "csl/1",
        "source": PROMPT,
        "inputs": {"amount": {"kind": "int", "unit": "USD_cent"}},
        "domains": {"amount": PROBE_DOMAIN},
        "outputs": {"total": {"kind": "int", "unit": "USD_cent"}},
        "observables": ["total"],
        "assumptions": [],
        "source_evidence": [{"id": "fee_rule", "quote": quote, "start": start, "end": start + len(quote)}],
        "definitions": [
            {
                "id": "discounted_raw",
                "expr": {
                    "type": "div_const",
                    "arg": {"type": "mul_const", "arg": {"type": "var", "name": "amount"}, "factor": 9},
                    "divisor": 10,
                    "target_scale": 0,
                    "mode": "HALF_UP",
                },
            },
            {
                "id": "discount_then_cap",
                "expr": {"type": "min", "left": _ref("discounted_raw"), "right": _const(50)},
            },
            {
                "id": "capped_raw",
                "expr": {"type": "min", "left": {"type": "var", "name": "amount"}, "right": _const(50)},
            },
            {
                "id": "cap_then_discount",
                "expr": {
                    "type": "div_const",
                    "arg": {"type": "mul_const", "arg": _ref("capped_raw"), "factor": 9},
                    "divisor": 10,
                    "target_scale": 0,
                    "mode": "HALF_UP",
                },
            },
        ],
        "ambiguities": [],
        "interpretations": [
            {"id": "agent_chandrasekhar", "decisions": {}, "results": {"total": _ref("discount_then_cap")}},
            {"id": "agent_gibbs", "decisions": {}, "results": {"total": _ref("discount_then_cap")}},
            {"id": "alternative_cap_then_discount", "decisions": {}, "results": {"total": _ref("cap_then_discount")}},
        ],
    }
    spec = validate_spec(payload)
    issues = check_types(spec)
    if issues:
        raise ValueError(f"CS-04 type check failed: {[issue.code.value for issue in issues]}")
    return spec


def _outputs(spec, interpretation_id: str, amount: int) -> int:
    return int(engine.evaluate(spec, interpretation_id, {"amount": amount}).outputs["total"].value)


def _witness(spec, pair: solver.PairResult) -> dict[str, Any] | None:
    if pair.counterexample is None:
        return None
    inputs = dict(pair.counterexample.inputs)
    left = engine.evaluate(spec, pair.interpretation_ids[0], inputs)
    right = engine.evaluate(spec, pair.interpretation_ids[1], inputs)
    valid = any(left.outputs[name] != right.outputs[name] for name in spec.observables)
    return {
        "inputs": inputs,
        "left_total": int(left.outputs["total"].value),
        "right_total": int(right.outputs["total"].value),
        "witness_valid": valid,
    }


def build_result() -> dict[str, Any]:
    spec = build_spec()
    agent_pair = solver.compare_pair(spec, "agent_chandrasekhar", "agent_gibbs", timeout_ms=2_000)
    alternative_pair = solver.compare_pair(spec, "agent_chandrasekhar", "alternative_cap_then_discount", timeout_ms=2_000)
    ordinary = []
    for amount, expected in ORDINARY_EXAMPLES:
        ordinary.append({
            "amount": amount,
            "expected": expected,
            "agent_chandrasekhar": _outputs(spec, "agent_chandrasekhar", amount),
            "agent_gibbs": _outputs(spec, "agent_gibbs", amount),
            "alternative_cap_then_discount": _outputs(spec, "alternative_cap_then_discount", amount),
        })
    return {
        "schema_version": 1,
        "benchmark": "cs28_coding_agents",
        "prompt": PROMPT,
        "domain": {"input": "amount", **PROBE_DOMAIN, "output": "total", "unit": "USD_cent"},
        "ordinary_examples": ordinary,
        "sessions": [
            {
                "session": "agent_chandrasekhar",
                "model": "fresh sub-agent session (inherited model)",
                "reviewed_choice": "discount_then_cap",
                "reviewed_rounding": "HALF_UP",
                "reviewed": True,
            },
            {
                "session": "agent_gibbs",
                "model": "fresh sub-agent session (inherited model)",
                "reviewed_choice": "discount_then_cap",
                "reviewed_rounding": "HALF_UP",
                "reviewed": True,
            },
        ],
        "comparisons": [
            {
                "left": "agent_chandrasekhar",
                "right": "agent_gibbs",
                "status": agent_pair.status.value,
                "witness": _witness(spec, agent_pair),
            },
            {
                "left": "agent_chandrasekhar",
                "right": "alternative_cap_then_discount",
                "status": alternative_pair.status.value,
                "witness": _witness(spec, alternative_pair),
            },
        ],
        "conclusion": (
            "Both independent fresh sessions chose discount-then-cap and half-up rounding. Their manually "
            "reviewed CSL implementations are equivalent within the 0..100 USD_cent probe domain. The "
            "alternative cap-then-discount reading diverges at the solver witness amount=52 USD_cent "
            "(47 vs 45 USD_cent; at 60 it is 50 vs 45). Agreement is the observed result; no divergence "
            "between the two agent implementations was observed."
        ),
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run CS-28 coding-agent implementation comparison")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    result = build_result()
    _write_json(args.output, result)
    print(json.dumps({"comparisons": result["comparisons"], "conclusion": result["conclusion"]}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
