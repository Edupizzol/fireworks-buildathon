import json
from pathlib import Path

import pytest

from counterspec_backend.engine import evaluate
from counterspec_backend.solver import Status, compare_pair, compare_pairs
from counterspec_contracts import validate_spec

FIXTURES = Path(__file__).resolve().parents[4] / "tests/fixtures/csl"
EDUCATION = "education_grade_rounding"
CHECKOUT = "checkout_discount_shipping"
EMPLOYMENT = "employment_overtime_weekend"


def load(name, folder="valid"):
    return json.loads((FIXTURES / folder / f"{name}.json").read_bytes())


def raw(evaluation):
    return {k: v.value for k, v in evaluation.outputs.items()}


def verified(spec, result):
    assert result.status is Status.DIVERGENT
    assert result.domains == spec.domains
    assert result.observables == spec.observables
    witness = result.counterexample
    assert witness.inputs.keys() == spec.inputs.keys()
    a, b = witness.evaluations
    assert (a.interpretation_id, b.interpretation_id) == result.interpretation_ids
    assert (a, b) == tuple(evaluate(spec, i, witness.inputs) for i in result.interpretation_ids)
    assert a.trace and b.trace
    assert witness.differing_observables == tuple(k for k in spec.observables if a.outputs[k] != b.outputs[k])
    assert witness.differing_observables
    return witness


def test_education():
    data = load(EDUCATION)
    spec = validate_spec(data)
    oracle = load(EDUCATION, "oracles")
    witness = verified(spec, compare_pair(spec, "A", "B"))
    assert witness.inputs["grade"] in oracle["disagreement_set"]
    assert witness.differing_observables == ("passed",)
    assert [raw(x) for x in witness.evaluations] == list(oracle["cases"][2]["expected"].values())
    displayed = validate_spec(dict(data, observables=["displayed"]))
    result = compare_pair(displayed, "A", "B")
    assert oracle["displayed_only_equivalent"]
    assert result.status is Status.EQUIVALENT_WITHIN_DOMAIN
    assert result.counterexample is None
    assert result.domains["grade"].min == 0 and result.domains["grade"].max == 1000

    # Change the actual cutoff and corresponding source evidence (same length).
    data["source"] = data["source"].replace("7.0", "8.0")
    data["source_evidence"][0]["quote"] = data["source_evidence"][0]["quote"].replace("7.0", "8.0")
    data["definitions"][1]["expr"]["value"] = 800
    changed = validate_spec(data)
    witness = verified(changed, compare_pair(changed, "A", "B"))
    assert witness.inputs["grade"] in range(795, 800)
    assert [raw(x) for x in witness.evaluations] == [
        {"displayed": 800, "passed": True}, {"displayed": 800, "passed": False},
    ]


def checkout_oracle(inputs, interpretation_id):
    subtotal, member = inputs["subtotal"], inputs["member"]
    stacking, timing = interpretation_id.split("_")
    base = subtotal // 5 if subtotal > 10_000 else 0
    member_basis = subtotal if stacking == "additive" else subtotal - base
    loyalty = member_basis // 10 if member else 0
    net = subtotal - base - loyalty
    shipping = 1000 if (subtotal if timing == "before" else net) <= 10_000 else 0
    return {"base_discount": base, "member_discount": loyalty, "discount": base + loyalty,
            "shipping": shipping, "total": net + shipping}


def employment_oracle(inputs, interpretation_id):
    base = inputs["base_pay"]
    overtime = base // 2 if inputs["overtime"] else 0
    basis = base if interpretation_id == "base_basis" else base + overtime
    weekend = basis // 5 if inputs["weekend"] else 0
    return {"overtime_premium": overtime, "weekend_premium": weekend, "total_pay": base + overtime + weekend}


@pytest.mark.parametrize("name,expected_pairs,formula", [
    (CHECKOUT, 6, checkout_oracle), (EMPLOYMENT, 1, employment_oracle),
])
def test_fixture_pairs_and_independent_math(name, expected_pairs, formula):
    spec = validate_spec(load(name))
    for case in load(name, "oracles")["cases"]:
        for i, expected in case["expected"].items():
            computed = formula(case["inputs"], i)
            assert all(computed[k] == v for k, v in expected.items())
    results = compare_pairs(spec)
    assert len({r.interpretation_ids for r in results}) == expected_pairs
    for result in results:
        witness = verified(spec, result)
        for replay in witness.evaluations:
            assert raw(replay) == formula(witness.inputs, replay.interpretation_id)


def test_pair_limit():
    spec = validate_spec(load(CHECKOUT))
    first, *tail = compare_pairs(spec, max_pairs=1)
    assert first.status is Status.DIVERGENT
    assert len(tail) == 5
    assert all(r.status is Status.UNKNOWN and r.solver_elapsed_ms == 0 and "budget" in r.reason for r in tail)
