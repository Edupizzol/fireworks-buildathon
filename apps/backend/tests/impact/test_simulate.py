from fractions import Fraction
from pathlib import Path

import pytest
from counterspec_contracts import validate_spec

from counterspec_backend.impact import BooleanSummary, NumericSummary, simulate

FIXTURES = Path(__file__).resolve().parents[4] / "tests/fixtures/csl/valid"


def fixture(name):
    return validate_spec((FIXTURES / f"{name}.json").read_bytes())


def test_seed_and_input_order_reproducibility_and_swap():
    spec = fixture("checkout_discount_shipping")
    ids = ("additive_before", "additive_after")
    result = simulate(spec, ids)
    payload = spec.model_dump(mode="json", exclude_none=True)
    payload["inputs"] = dict(reversed(tuple(payload["inputs"].items())))
    assert simulate(validate_spec(payload), ids) == result
    assert simulate(spec, ids, seed=43).examples != result.examples
    reversed_result = simulate(spec, ids[::-1])
    assert reversed_result.disagreement_count == result.disagreement_count
    assert reversed_result.disagreement_frequency == result.disagreement_frequency
    assert reversed_result.examples[0].inputs == result.examples[0].inputs
    assert reversed_result.examples[0].outputs == result.examples[0].outputs[::-1]
    a, b = result.observables["total"], reversed_result.observables["total"]
    assert a == NumericSummary("int", "USD_cent", 34, "34000", "34", "1000")
    assert Fraction(a.signed_total) == -Fraction(b.signed_total)
    assert Fraction(a.signed_mean) == -Fraction(b.signed_mean)
    assert a.largest_absolute_deviation == b.largest_absolute_deviation


def test_five_hand_calculated_rows():
    payload = fixture("education_grade_rounding").model_dump(mode="json", exclude_none=True)
    payload["domains"]["grade"] = {"min": 694, "max": 700}
    payload["interpretations"][1]["results"]["displayed"] = {"type": "var", "name": "grade"}
    spec = validate_spec(payload)
    # Seed 0 draws 700, 697, 700, 697, 694. B−A in ticks: 0, −3, 0, −3, +4.
    # Passed flips true→false on both 697s only. Duplicate draws count in metrics.
    result = simulate(spec, ("A", "B"), seed=0, sample_count=5)
    assert (result.disagreement_count, result.disagreement_frequency) == (3, "3/5")
    assert result.observables["displayed"] == NumericSummary("decimal", "grade", 3, "-0.02", "-1/250", "0.04")
    assert result.observables["passed"] == BooleanSummary("bool", 2, 0, 2)
    assert [(row.sample, row.inputs["grade"], row.differing_observables) for row in result.examples] == [
        (2, 697, ("displayed", "passed")), (5, 694, ("displayed",)),
    ]
    swapped = simulate(spec, ("B", "A"), seed=0, sample_count=5)
    assert swapped.observables["passed"] == BooleanSummary("bool", 2, 2, 0)
    assert swapped.observables["displayed"] == NumericSummary("decimal", "grade", 3, "0.02", "1/250", "0.04")


def test_identical_policy_and_observable_subset():
    spec = fixture("education_grade_rounding")
    result = simulate(spec, ("A", "A"))
    assert result.disagreement_count == 0
    assert result.disagreement_frequency == "0"
    assert result.examples == ()
    assert result.observables["passed"] == BooleanSummary("bool", 0, 0, 0)
    assert result.observables["displayed"] == NumericSummary("decimal", "grade", 0, "0.00", "0", "0.00")
    assert simulate(spec.model_copy(update={"observables": ("displayed",)}), ("A", "B")).disagreement_count == 0


@pytest.mark.parametrize("params", [{"seed": -1}, {"seed": True}, {"sample_count": 0}, {"sample_count": 1001}])
def test_simulator_bounds(params):
    with pytest.raises(ValueError):
        simulate(fixture("education_grade_rounding"), ("A", "B"), **params)


def test_budget_checked_between_paired_draws(monkeypatch):
    from counterspec_backend import engine

    calls = []
    evaluate = engine.evaluate

    def replay(spec, id, inputs):
        calls.append((id, inputs))
        return evaluate(spec, id, inputs)

    def check_budget():
        if calls:
            raise TimeoutError

    monkeypatch.setattr(engine, "evaluate", replay)
    with pytest.raises(TimeoutError):
        simulate(fixture("education_grade_rounding"), ("A", "B"), check_budget=check_budget)
    assert [id for id, _ in calls] == ["A", "B"]
    assert calls[0][1] is calls[1][1]
