"""Generate static CS-06 frontend example data from committed CSL fixtures and oracles.

The output is a verified snapshot produced by the CS-03 reference interpreter and
the CS-05/CS-29/CS-30 solver stack. It is consumed only by the static frontend
prototype; live API integration belongs to CS-11.
"""

from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path

from counterspec_backend import engine, solver
from counterspec_backend.analysis.service import Comparisons, Optimization
from counterspec_backend.api import models as api_models
from counterspec_contracts import Specification, validate_spec

ROOT = Path(__file__).resolve().parents[1]
VALID = ROOT / "tests/fixtures/csl/valid"
ORACLES = ROOT / "tests/fixtures/csl/oracles"
OUT = ROOT / "apps/frontend/src/fixtures/staticExamples.json"


def evaluation_payload(spec: Specification, interpretation_id: str, inputs: dict[str, int | bool]) -> dict:
    run = engine.evaluate(spec, interpretation_id, inputs)
    return api_models.Evaluation.from_run(run).model_dump(mode="json", exclude_none=True)


def comparison_payload(spec: Specification) -> dict:
    return comparison_reports(spec)[0]


def comparison_reports(spec: Specification) -> tuple[dict, dict]:
    """Return the compact static summary and the full CS-09 report with verified witnesses and traces."""
    pairs = solver.compare_pairs(spec, timeout_ms=2_000)
    partition = solver.group_equivalent(spec, pairs)
    optimizations: dict[tuple[str, str], Optimization] = {}
    for pair in pairs:
        if pair.status is solver.Status.DIVERGENT:
            minimized = solver.minimize_counterexample(spec, pair, timeout_ms=2_000)
            optimizations[pair.interpretation_ids] = Optimization(
                minimized.outcome, minimized.fallback_reason, minimized
            )
    report = api_models.ComparisonReport.from_comparisons(Comparisons(partition, pairs, optimizations))
    full = report.model_dump(mode="json", exclude_none=True)
    # The compact summary feeds the static comparison panels; the full report keeps the
    # verified original and minimized witnesses (with CS-03 traces) for the CS-33 visualization.
    summary = {
        "scope_id": full["scope_id"],
        "domains": full["domains"],
        "observables": full["observables"],
        "pairs": [],
        "classes": full["classes"],
        "relationships": full["relationships"],
        "unresolved_pairs": full["unresolved_pairs"],
    }
    for pair in full["pairs"]:
        item = {
            "interpretation_ids": pair["interpretation_ids"],
            "status": pair["status"],
            "timed_out": pair["timed_out"],
            "solver_elapsed_ms": pair["solver_elapsed_ms"],
        }
        if "reason" in pair:
            item["reason"] = pair["reason"]
        if "counterexample" in pair:
            item["counterexample_inputs"] = pair["counterexample"]["inputs"]
        if "minimization" in pair:
            item["minimization"] = {
                "outcome": pair["minimization"]["outcome"],
                "minimality_proven": pair["minimization"]["minimality_proven"],
            }
        summary["pairs"].append(item)
    return summary, full


def differing_observables(spec: Specification, evaluations: dict[str, dict]) -> list[str]:
    values = list(evaluations.values())
    result = []
    for name in spec.observables:
        rendered = [item["outputs"][name] for item in values]
        if any(value != rendered[0] for value in rendered[1:]):
            result.append(name)
    return result


def build_case(spec: Specification, case_id: str, label: str, inputs: dict[str, int | bool],
               is_counterexample: bool = False) -> dict:
    evaluations = {
        interpretation.id: evaluation_payload(spec, interpretation.id, inputs)
        for interpretation in spec.interpretations
    }
    return {
        "id": case_id,
        "label": label,
        "inputs": inputs,
        "isCounterexample": is_counterexample,
        "differingObservables": differing_observables(spec, evaluations),
        "evaluations": evaluations,
    }


def load_spec(name: str) -> Specification:
    return validate_spec((VALID / f"{name}.json").read_bytes())


def load_oracle(name: str) -> dict:
    return json.loads((ORACLES / f"{name}.json").read_text(encoding="utf-8"))


def main() -> None:
    education = load_spec("education_grade_rounding")
    checkout = load_spec("checkout_discount_shipping")
    employment = load_spec("employment_overtime_weekend")

    education_oracle = load_oracle("education_grade_rounding")
    checkout_oracle = load_oracle("checkout_discount_shipping")
    employment_oracle = load_oracle("employment_overtime_weekend")

    education_summary, education_report = comparison_reports(education)
    checkout_summary, checkout_report = comparison_reports(checkout)
    employment_summary, employment_report = comparison_reports(employment)

    education_cases = [
        build_case(education, "grade-694", "6.94 · below", {"grade": 694}),
        build_case(education, "grade-695", "6.95 · boundary", {"grade": 695}),
        build_case(education, "grade-697", "6.97 · inside", {"grade": 697}),
        build_case(education, "grade-699", "6.99 · closest", {"grade": 699}, is_counterexample=True),
        build_case(education, "grade-700", "7.00 · threshold", {"grade": 700}),
    ]

    checkout_cases = [
        build_case(checkout, "subtotal-0-member", "$0.00 · member", {"subtotal": 0, "member": True}),
        build_case(checkout, "subtotal-10000-member", "$100.00 · member", {"subtotal": 10000, "member": True}),
        build_case(checkout, "subtotal-10001-member", "$100.01 · member", {"subtotal": 10001, "member": True}),
        build_case(checkout, "subtotal-11000-member", "$110.00 · member", {"subtotal": 11000, "member": True}, is_counterexample=True),
        build_case(checkout, "subtotal-11000-nonmember", "$110.00 · non-member", {"subtotal": 11000, "member": False}),
        build_case(checkout, "subtotal-12500-nonmember", "$125.00 · non-member", {"subtotal": 12500, "member": False}),
        build_case(checkout, "subtotal-14000-member", "$140.00 · member", {"subtotal": 14000, "member": True}),
    ]

    employment_cases = [
        build_case(employment, "pay-2000-both", "$20.00 · overtime + weekend",
                   {"base_pay": 2000, "overtime": True, "weekend": True}, is_counterexample=True),
        build_case(employment, "pay-2000-overtime", "$20.00 · overtime only",
                   {"base_pay": 2000, "overtime": True, "weekend": False}),
        build_case(employment, "pay-2000-weekend", "$20.00 · weekend only",
                   {"base_pay": 2000, "overtime": False, "weekend": True}),
        build_case(employment, "pay-2000-neither", "$20.00 · neither",
                   {"base_pay": 2000, "overtime": False, "weekend": False}),
    ]

    displayed_only = validate_spec({**education.model_dump(mode="json"), "observables": ["displayed"]})

    examples = [
        {
            "id": "education",
            "label": "Education",
            "summary": "Grade rounding vs. pass threshold",
            "domainSummary": "Grades 0.00–10.00 in hundredths · 1,001 values",
            "disagreementSummary": "Disagrees on 5 of 1,001 grades: 6.95–6.99",
            "specification": education.model_dump(mode="json"),
            "comparison": education_summary,
            "report": education_report,
            "presentation": {
                "unitDisplay": {},
                "ambiguityLabels": {
                    "timing": "Rounding timing"
                },
                "ambiguityPrompts": {
                    "timing": "Does rounding happen before or after the 7.0 comparison?"
                },
                "optionLabels": {
                    "timing.round_first": "Round before comparing",
                    "timing.compare_first": "Compare before rounding"
                },
                "interpretationLabels": {
                    "A": {
                        "name": "Round first",
                        "rule": "Round the grade to one decimal place, then compare the rounded value with 7.0."
                    },
                    "B": {
                        "name": "Compare first",
                        "rule": "Compare the raw grade with 7.0, then round only the displayed grade."
                    }
                },
                "counterexample": {
                    "label": "Grade 6.99",
                    "headline": "A student with grade 6.99 can pass or fail depending on rounding order.",
                    "detail": "6.99 rounds to 7.0 for display. Rounding before the comparison lifts it to 7.00; comparing first leaves it below the 7.00 threshold.",
                    "minimized": True,
                    "caseId": "grade-699",
                    "question": "A student receives 6.99. Do they pass?",
                    "reasoning": {
                        "A": "6.99 → 7.0",
                        "B": "6.99 < 7.0"
                    }
                },
                "notes": education_oracle["notes"],
                "inputLabels": {
                    "grade": "Grade"
                },
                "outputLabels": {
                    "displayed": "Displayed grade",
                    "passed": "Outcome"
                },
                "booleanLabels": {
                    "outputs.passed": {
                        "true": "Pass",
                        "false": "Fail",
                        "tones": {
                            "true": "positive",
                            "false": "negative"
                        }
                    }
                }
            },
            "cases": education_cases,
            "alternateScopes": [
                {
                    "id": "displayed",
                    "label": "Displayed grade only",
                    "note": "The two branches agree on displayed for every grade. Equivalence is bounded by the selected observables.",
                    "observables": ["displayed"],
                    "comparison": comparison_payload(displayed_only)
                }
            ]
        },
        {
            "id": "checkout",
            "label": "Checkout",
            "summary": "Discount stacking and shipping timing",
            "domainSummary": "Subtotal $0.00–$1,000.00 · member or non-member",
            "disagreementSummary": "Every pair of the 4 interpretations disagrees on the total for some order",
            "specification": checkout.model_dump(mode="json"),
            "comparison": checkout_summary,
            "report": checkout_report,
            "presentation": {
                "unitDisplay": {
                    "USD_cent": {"divisor": 100, "prefix": "$", "decimals": 2}
                },
                "ambiguityLabels": {
                    "stacking": "Discount stacking",
                    "shipping_timing": "Shipping timing"
                },
                "ambiguityPrompts": {
                    "stacking": "Does the member discount apply to the original subtotal or the discounted subtotal?",
                    "shipping_timing": "Is free-shipping eligibility assessed before or after discounts?"
                },
                "optionLabels": {
                    "stacking.additive": "Additive · both apply to subtotal",
                    "stacking.sequential": "Sequential · member applies after base discount",
                    "shipping_timing.before_discounts": "Before discounts",
                    "shipping_timing.after_discounts": "After discounts"
                },
                "interpretationLabels": {
                    "additive_before": {
                        "name": "Additive · before",
                        "rule": "Both discounts apply to the subtotal; shipping eligibility uses the pre-discount subtotal."
                    },
                    "additive_after": {
                        "name": "Additive · after",
                        "rule": "Both discounts apply to the subtotal; shipping eligibility uses the post-discount subtotal."
                    },
                    "sequential_before": {
                        "name": "Sequential · before",
                        "rule": "The member discount applies after the 20% discount; shipping uses the pre-discount subtotal."
                    },
                    "sequential_after": {
                        "name": "Sequential · after",
                        "rule": "The member discount applies after the 20% discount; shipping uses the post-discount subtotal."
                    }
                },
                "counterexample": {
                    "label": "Subtotal $110.00 · member",
                    "headline": "The same $110.00 member order totals $77.00, $87.00, $79.20, or $89.20.",
                    "detail": "All four readings agree on the 20% base discount and disagree on how the member discount stacks and when free shipping is assessed.",
                    "minimized": False,
                    "caseId": "subtotal-11000-member",
                    "question": "A member orders $110.00. What do they pay?",
                    "reasoning": {
                        "additive_before": "$110 − 20% − 10% · free shipping",
                        "additive_after": "$110 − 20% − 10% + $10 shipping",
                        "sequential_before": "$110 − 20%, then − 10% · free shipping",
                        "sequential_after": "$110 − 20%, then − 10% + $10 shipping"
                    }
                },
                "notes": checkout_oracle["notes"],
                "inputLabels": {
                    "subtotal": "Subtotal",
                    "member": "Member"
                },
                "outputLabels": {
                    "total": "Order total",
                    "discount": "Total discount",
                    "base_discount": "Base discount",
                    "member_discount": "Member discount",
                    "shipping": "Shipping"
                },
                "booleanLabels": {
                    "inputs.member": {
                        "true": "Yes",
                        "false": "No"
                    }
                }
            },
            "cases": checkout_cases,
            "alternateScopes": []
        },
        {
            "id": "employment",
            "label": "Employment",
            "summary": "Overtime and weekend premium basis",
            "domainSummary": "Base pay $0.01–$100.00 · overtime and weekend flags",
            "disagreementSummary": "Verified disagreement on total pay when overtime and weekend both apply",
            "specification": employment.model_dump(mode="json"),
            "comparison": employment_summary,
            "report": employment_report,
            "presentation": {
                "unitDisplay": {
                    "USD_cent": {"divisor": 100, "prefix": "$", "decimals": 2}
                },
                "ambiguityLabels": {
                    "weekend_basis": "Weekend premium basis"
                },
                "ambiguityPrompts": {
                    "weekend_basis": "Is the weekend premium calculated on base pay or on pay including overtime?"
                },
                "optionLabels": {
                    "weekend_basis.base_pay": "Base pay only",
                    "weekend_basis.pay_including_overtime": "Pay including overtime"
                },
                "interpretationLabels": {
                    "base_basis": {
                        "name": "Weekend on base",
                        "rule": "The 20% weekend premium applies to base pay only."
                    },
                    "overtime_basis": {
                        "name": "Weekend on overtime-inclusive pay",
                        "rule": "The 20% weekend premium applies to base pay plus the overtime premium."
                    }
                },
                "counterexample": {
                    "label": "$20.00 base · overtime + weekend",
                    "headline": "The same hour pays $34.00 or $36.00 depending on the weekend premium basis.",
                    "detail": "With both flags true, the overtime premium is $10.00. Applying 20% to base pay adds $4.00; applying it to overtime-inclusive pay adds $6.00.",
                    "minimized": False,
                    "caseId": "pay-2000-both",
                    "question": "A $20.00 hour is both overtime and weekend. What does it pay?",
                    "reasoning": {
                        "base_basis": "$20 + $10 overtime + 20% of $20",
                        "overtime_basis": "$20 + $10 overtime + 20% of $30"
                    }
                },
                "notes": employment_oracle["notes"],
                "inputLabels": {
                    "base_pay": "Base pay",
                    "overtime": "Overtime",
                    "weekend": "Weekend"
                },
                "outputLabels": {
                    "total_pay": "Total pay",
                    "overtime_premium": "Overtime premium",
                    "weekend_premium": "Weekend premium"
                },
                "booleanLabels": {
                    "inputs.overtime": {
                        "true": "Yes",
                        "false": "No"
                    },
                    "inputs.weekend": {
                        "true": "Yes",
                        "false": "No"
                    }
                }
            },
            "cases": employment_cases,
            "alternateScopes": []
        }
    ]

    payload = {
        "generatedFrom": "CS-01 CSL fixtures and oracles, replayed through CS-03 and CS-05/CS-29/CS-30",
        "examples": examples,
        "stateSamples": [
            {
                "id": "unknown-timeout",
                "label": "UNKNOWN · timed out",
                "status": "UNKNOWN",
                "timed_out": True,
                "reason": "disagreement: pair deadline exhausted",
                "interpretation_ids": ["A", "B"],
                "description": "No proof or witness was produced before the solver budget expired. UNKNOWN is a bounded analysis outcome, not a request error."
            },
            {
                "id": "unsupported-expression",
                "label": "UNSUPPORTED",
                "status": "UNSUPPORTED",
                "timed_out": False,
                "reason": "expression outside the supported comparison fragment",
                "interpretation_ids": ["A", "B"],
                "description": "The comparison engine declined to reason about this expression; no counterexample is claimed."
            }
        ]
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
