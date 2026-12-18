"""Frozen oracles and independent calculations for the canonical fixtures."""

import json
from pathlib import Path

from counterspec_backend.engine import evaluate
from counterspec_contracts import EXPR_NODE_TYPES, validate_spec

FIXTURES = Path(__file__).resolve().parents[4] / "tests" / "fixtures" / "csl"


def load(name, folder="valid"):
    return (FIXTURES / folder / f"{name}.json").read_bytes()


def raw(result):
    return {name: value.value for name, value in result.outputs.items()}


def test_education_exhaustive():
    name = "education_grade_rounding"
    spec = validate_spec(load(name))
    oracle = json.loads(load(name, "oracles"))
    actual = {}
    disagreements = []
    for grade in range(1001):
        outputs = {i.id: raw(evaluate(spec, i.id, {"grade": grade})) for i in spec.interpretations}
        tens, ones = divmod(grade, 10)
        shown = 10 * (tens + (ones >= 5))
        assert outputs == {
            "A": {"displayed": shown, "passed": grade >= 695},
            "B": {"displayed": shown, "passed": grade >= 700},
        }
        if outputs["A"] != outputs["B"]:
            disagreements.append(grade)
        actual[grade] = outputs
    assert len(actual) == oracle["domain_size"] == 1001
    assert disagreements == oracle["disagreement_set"] == [695, 696, 697, 698, 699]
    assert len(disagreements) == oracle["disagreement_count"] == 5
    assert len(actual) - len(disagreements) == oracle["agreement_count"] == 996
    assert all(actual[g]["A"] == actual[g]["B"] for g in oracle["agreement_examples"])
    assert oracle["displayed_only_equivalent"] is True
    for case in oracle["cases"]:
        assert actual[case["inputs"]["grade"]] == case["expected"]


def test_checkout_oracle_and_thresholds():
    name = "checkout_discount_shipping"
    spec = validate_spec(load(name))
    oracle = json.loads(load(name, "oracles"))

    def check(inputs):
        subtotal, member = inputs["subtotal"], inputs["member"]
        totals = {}
        for interpretation in spec.interpretations:
            stacking = interpretation.decisions["stacking"]
            timing = interpretation.decisions["shipping_timing"]
            base_discount = subtotal * 20 // 100 if subtotal > 10000 else 0
            member_basis = subtotal if stacking == "additive" else subtotal - base_discount
            member_discount = member_basis * 10 // 100 if member else 0
            discount = base_discount + member_discount
            net = subtotal - discount
            basis = subtotal if timing == "before_discounts" else net
            shipping = 0 if basis > 10000 else 1000
            result = evaluate(spec, interpretation.id, inputs)
            assert raw(result) == {
                "base_discount": base_discount, "member_discount": member_discount,
                "discount": discount, "shipping": shipping, "total": net + shipping,
            }
            totals[interpretation.id] = {"total": result.outputs["total"].value}
        return totals

    for case in oracle["cases"]:
        assert check(case["inputs"]) == case["expected"]
    for case in (oracle["canonical_example"], oracle["interaction_example"]):
        assert check(case["inputs"]) == {i: {"total": n} for i, n in case["totals"].items()}
    # Contiguous neighborhoods around the before-discount and all three net
    # shipping thresholds (non-member, additive member, sequential member).
    for center in (10000, 12500, 14285, 13888):
        for subtotal in range(center - 4, center + 5):
            for member in (False, True):
                check({"subtotal": subtotal, "member": member})


def test_employment_oracle_and_additional_pay_cases():
    name = "employment_overtime_weekend"
    spec = validate_spec(load(name))
    oracle = json.loads(load(name, "oracles"))

    def check(inputs):
        pay = inputs["base_pay"]
        overtime = pay // 2 if inputs["overtime"] else 0
        totals = {}
        for interpretation in spec.interpretations:
            basis = pay if interpretation.id == "base_basis" else pay + overtime
            weekend = basis // 5 if inputs["weekend"] else 0
            result = evaluate(spec, interpretation.id, inputs)
            assert raw(result) == {
                "overtime_premium": overtime, "weekend_premium": weekend,
                "total_pay": pay + overtime + weekend,
            }
            totals[interpretation.id] = raw(result)
        return totals

    for case in oracle["cases"]:
        assert check(case["inputs"]) == case["expected"]
    case = oracle["canonical_example"]
    assert {i: out["total_pay"] for i, out in check(case["inputs"]).items()} == case["results"]
    for pay in (1, 3333, 10000):
        for overtime in (False, True):
            for weekend in (False, True):
                check({"base_pay": pay, "overtime": overtime, "weekend": weekend})


def test_all_nodes_fixture_and_demanded_definition_values():
    data = json.loads(load("all_nodes"))
    spec = validate_spec(data)
    inputs = {"amount": 70, "flag": True, "rate": 70}
    expected = {
        "amount_result": 100, "amount_bounds": 210, "amount_truncated": 100,
        "amount_arithmetic": 410, "boolean_result": False, "comparison_result": False,
        "rate_result": 310, "rate_comparison": False,
    }
    initial = evaluate(spec, "A", inputs)
    assert raw(initial) == expected
    assert raw(evaluate(spec, "A", dict(inputs, rate=71))) == dict(expected, rate_result=320)
    assert raw(evaluate(spec, "A", dict(inputs, flag=False, rate=71))) == expected

    # The fixture's conjunctions make some definitions unreachable. In memory
    # only, demand each original definition as an output in batches of eight.
    # Check the actual value of each node, not just a dispatch counter.
    numbers = {
        "zero": 0, "hundred": 100, "fifty": 50, "sum": 170, "diff": 70,
        "scaled": 210, "divided": 105, "signed": -200, "negated": -100,
        "absolute": 200, "min_value": 100, "max_value": 100, "floor_value": 100,
        "ceil_value": 110, "round_half_up": 110, "round_half_even": 100,
        "round_floor": 100, "round_ceil": 110, "round_truncate": 100,
    }
    decimals = {
        "dec_500": 500, "dec_100": 100, "rate_scaled": 210, "rate_divided": 105,
        "rate_negated": -70, "rate_absolute": 70, "rate_min": 70, "rate_max": 100,
        "rate_rounded": 100, "rate_floor": 100, "rate_ceil": 110, "rate_ite": 100,
    }
    booleans = {
        "true_const": True, "bool_not": False, "bool_and": False, "bool_or": True,
        "bool_implies": True, "bool_xor": True, "bool_eq": True, "bool_neq": False,
        "bool_ite": True, "cmp_gt": True, "cmp_gte": True, "cmp_lt": False,
        "cmp_lte": False, "cmp_eq": False, "cmp_neq": True, "rate_eq": False,
        "rate_neq": True, "rate_gt": True, "rate_gte": True, "rate_lt": False, "rate_lte": False,
    }
    seen = {step.op for step in initial.trace}
    for keys, decl in ((numbers, data["outputs"]["amount_result"]),
                       (decimals, data["outputs"]["rate_result"]),
                       (booleans, {"kind": "bool"})):
        names = list(keys)
        for offset in range(0, len(names), 8):
            batch = names[offset:offset + 8]
            projection = dict(data, outputs=dict.fromkeys(batch, decl), observables=batch,
                              interpretations=[{"id": "projected", "decisions": {}, "results": {
                                  name: {"type": "ref", "id": name} for name in batch
                              }}])
            result = evaluate(validate_spec(projection), "projected", inputs)
            assert raw(result) == {name: keys[name] for name in batch}
            seen.update(step.op for step in result.trace)
    assert set(numbers) | set(decimals) | set(booleans) == {d.id for d in spec.definitions}
    assert seen == set(EXPR_NODE_TYPES)


def test_engine_import_and_replay_without_solver_or_http():
    import subprocess
    import sys

    script = """
import sys
from pathlib import Path

class BlockImports:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'z3', 'fastapi'} or fullname.startswith((
            'counterspec_backend.api', 'counterspec_backend.solver',
        )):
            raise AssertionError(f'Unexpected dependency: {fullname}')

sys.meta_path.insert(0, BlockImports())
from counterspec_backend.engine import evaluate
from counterspec_contracts import validate_spec
spec = validate_spec(Path(sys.argv[1]).read_bytes())
assert evaluate(spec, 'A', {'grade': 697}).outputs['passed'].value is True
"""
    subprocess.run([sys.executable, "-c", script, str(FIXTURES / "valid" / "education_grade_rounding.json")],
                   check=True)
