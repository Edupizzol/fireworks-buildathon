from __future__ import annotations

import json
from pathlib import Path

from counterspec_contracts import Specification, validate_spec
from conftest import ORACLES_DIR, VALID_DIR


def _load_spec(name: str) -> Specification:
    return validate_spec((VALID_DIR / name).read_text(encoding="utf-8"))


def _load_oracle(name: str) -> dict:
    return json.loads((ORACLES_DIR / name).read_text(encoding="utf-8"))


def test_education_fixture_contract_shape() -> None:
    spec = _load_spec("education_grade_rounding.json")
    assert spec.csl_version == "csl/1"
    assert spec.inputs["grade"].kind == "decimal"
    assert spec.inputs["grade"].unit == "grade"
    assert spec.inputs["grade"].scale == 2
    assert spec.domains["grade"].min == 0
    assert spec.domains["grade"].max == 1000
    assert spec.outputs["displayed"].kind == "decimal"
    assert spec.outputs["passed"].kind == "bool"
    assert spec.observables == ("displayed", "passed")
    assert [item.id for item in spec.ambiguities] == ["timing"]
    assert [item.id for item in spec.interpretations] == ["A", "B"]
    assert spec.interpretations[0].decisions == {"timing": "round_first"}
    assert spec.interpretations[1].decisions == {"timing": "compare_first"}
    assert [item.id for item in spec.source_evidence] == ["limit", "rounding"]


def test_education_oracle_matches_approved_example() -> None:
    oracle = _load_oracle("education_grade_rounding.json")
    assert oracle["disagreement_set"] == [695, 696, 697, 698, 699]
    assert oracle["agreement_examples"] == [694, 700]
    assert oracle["domain_size"] == 1001
    assert oracle["disagreement_count"] == 5
    assert oracle["agreement_count"] == 996
    assert oracle["displayed_only_equivalent"] is True

    by_grade = {case["inputs"]["grade"]: case["expected"] for case in oracle["cases"]}
    assert by_grade[697] == {
        "A": {"displayed": 700, "passed": True},
        "B": {"displayed": 700, "passed": False},
    }
    assert by_grade[694] == {
        "A": {"displayed": 690, "passed": False},
        "B": {"displayed": 690, "passed": False},
    }
    assert by_grade[700] == {
        "A": {"displayed": 700, "passed": True},
        "B": {"displayed": 700, "passed": True},
    }


def test_checkout_fixture_has_four_canonical_interpretations() -> None:
    spec = _load_spec("checkout_discount_shipping.json")
    assert spec.csl_version == "csl/1"
    assert spec.inputs["subtotal"].kind == "int"
    assert spec.inputs["subtotal"].unit == "USD_cent"
    assert spec.domains["subtotal"].min == 0
    assert spec.domains["subtotal"].max == 100000
    assert spec.inputs["member"].kind == "bool"
    assert spec.domains["member"].min is None
    assert spec.domains["member"].max is None
    assert set(spec.outputs) == {"total", "discount", "base_discount", "member_discount", "shipping"}
    assert spec.observables == ("total",)
    assert [item.id for item in spec.interpretations] == [
        "additive_before",
        "additive_after",
        "sequential_before",
        "sequential_after",
    ]
    assert [item.id for item in spec.ambiguities] == ["stacking", "shipping_timing"]
    assert spec.interpretations[0].decisions == {
        "stacking": "additive",
        "shipping_timing": "before_discounts",
    }
    assert spec.interpretations[3].decisions == {
        "stacking": "sequential",
        "shipping_timing": "after_discounts",
    }


def test_checkout_oracle_preserves_canonical_and_interaction_examples() -> None:
    oracle = _load_oracle("checkout_discount_shipping.json")
    assert oracle["canonical_example"] == {
        "inputs": {"subtotal": 11000, "member": True},
        "totals": {
            "additive_before": 7700,
            "additive_after": 8700,
            "sequential_before": 7920,
            "sequential_after": 8920,
        },
    }
    interaction = oracle["interaction_example"]
    assert interaction["inputs"] == {"subtotal": 14000, "member": True}
    assert interaction["totals"] == {
        "additive_before": 9800,
        "additive_after": 10800,
        "sequential_before": 10080,
        "sequential_after": 10080,
    }
    assert interaction["totals"]["additive_after"] - interaction["totals"]["sequential_after"] == 720
    assert len(oracle["cases"]) == 13


def test_employment_fixture_and_oracle_match_approved_example() -> None:
    spec = _load_spec("employment_overtime_weekend.json")
    assert spec.inputs["base_pay"].kind == "int"
    assert spec.inputs["base_pay"].unit == "USD_cent"
    assert spec.domains["base_pay"].min == 1
    assert spec.domains["base_pay"].max == 10000
    assert spec.inputs["overtime"].kind == "bool"
    assert spec.inputs["weekend"].kind == "bool"
    assert spec.observables == ("total_pay",)
    assert [item.id for item in spec.interpretations] == ["base_basis", "overtime_basis"]

    oracle = _load_oracle("employment_overtime_weekend.json")
    assert oracle["canonical_example"] == {
        "inputs": {"base_pay": 2000, "overtime": True, "weekend": True},
        "results": {"base_basis": 3400, "overtime_basis": 3600},
    }
    cases = {
        (case["inputs"]["overtime"], case["inputs"]["weekend"]): case["expected"]
        for case in oracle["cases"]
    }
    assert cases[(True, True)]["base_basis"]["total_pay"] == 3400
    assert cases[(True, True)]["overtime_basis"]["total_pay"] == 3600
    assert cases[(True, False)]["base_basis"]["total_pay"] == 3000
    assert cases[(True, False)]["overtime_basis"]["total_pay"] == 3000
    assert cases[(False, True)]["base_basis"]["total_pay"] == 2400
    assert cases[(False, True)]["overtime_basis"]["total_pay"] == 2400
    assert cases[(False, False)]["base_basis"]["total_pay"] == 2000
    assert cases[(False, False)]["overtime_basis"]["total_pay"] == 2000


def test_all_oracles_reference_declared_fixture_entities() -> None:
    for oracle_path in sorted(ORACLES_DIR.glob("*.json")):
        oracle = json.loads(oracle_path.read_text(encoding="utf-8"))
        spec = _load_spec(oracle["fixture"])
        interpretation_ids = {item.id for item in spec.interpretations}
        output_names = set(spec.outputs)
        input_names = set(spec.inputs)

        for case in oracle["cases"]:
            assert set(case["inputs"]) <= input_names
            assert set(case["expected"]) <= interpretation_ids
            for outputs in case["expected"].values():
                assert set(outputs) <= output_names
