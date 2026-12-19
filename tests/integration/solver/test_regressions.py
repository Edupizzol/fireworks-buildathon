"""Permanent deterministic regression checks for CS-17 edge cases.

No CS-03/CS-05 semantic discrepancies were discovered while implementing CS-17.
These tests pin the rounding-tie, scale-shift, path-sensitive safety, and
observable-selection behaviors that the differential search exercises so any
future semantic drift fails visibly.
"""

from __future__ import annotations

import pytest

from counterspec_backend.engine import evaluate
from counterspec_backend.solver import Status
from counterspec_contracts import MAX_SAFE_INT

from differential_support import (
    BOOL_DECL,
    INT_DECL,
    SymbolicModel,
    binary,
    const,
    const_bool,
    dec_decl,
    div_const,
    ite,
    make_spec,
    pair_spec,
    round_,
    var,
    verify_spec,
)


def _agreeing_value(spec, interpretation_id, inputs, output_name="result"):
    concrete = evaluate(spec, interpretation_id, inputs).outputs[output_name]
    symbolic = SymbolicModel(spec).evaluate(interpretation_id, inputs)
    assert symbolic.safe and symbolic.values is not None
    assert dict(symbolic.values)[output_name] == concrete
    return concrete.value


@pytest.mark.parametrize("mode,expected", [
    ("HALF_UP", {-15: -20, -5: -10, 5: 10, 15: 20}),
    ("HALF_EVEN", {-15: -20, -5: 0, 5: 0, 15: 20}),
    ("FLOOR", {-15: -20, -5: -10, 5: 0, 15: 10}),
    ("CEIL", {-15: -10, -5: 0, 5: 10, 15: 20}),
    ("TRUNCATE", {-15: -10, -5: 0, 5: 0, 15: 10}),
])
def test_round_negative_tie_regressions(mode, expected):
    spec = pair_spec(
        round_(var("x"), 10, mode),
        const(0),
        inputs={"x": INT_DECL},
        domains={"x": {"min": -15, "max": 15}},
        output=INT_DECL,
    )
    for x, value in expected.items():
        assert _agreeing_value(spec, "A", {"x": x}) == value


@pytest.mark.parametrize("mode,expected", [
    ("HALF_UP", {-5: -3, -1: -1, 1: 1, 5: 3}),
    ("HALF_EVEN", {-5: -2, -1: 0, 1: 0, 5: 2}),
    ("FLOOR", {-5: -3, -1: -1, 1: 0, 5: 2}),
    ("CEIL", {-5: -2, -1: 0, 1: 1, 5: 3}),
    ("TRUNCATE", {-5: -2, -1: 0, 1: 0, 5: 2}),
])
def test_div_const_int_tie_regressions(mode, expected):
    spec = pair_spec(
        div_const(var("x"), 2, 0, mode),
        const(0),
        inputs={"x": INT_DECL},
        domains={"x": {"min": -5, "max": 5}},
        output=INT_DECL,
    )
    for x, value in expected.items():
        assert _agreeing_value(spec, "A", {"x": x}) == value


@pytest.mark.parametrize("mode,expected", [
    ("HALF_UP", {-10: -1, 10: 1}),
    ("HALF_EVEN", {-10: 0, 10: 0}),
    ("FLOOR", {-10: -1, 10: 0}),
    ("CEIL", {-10: 0, 10: 1}),
    ("TRUNCATE", {-10: 0, 10: 0}),
])
def test_div_const_decimal_scale_shift_tie_regressions(mode, expected):
    spec = pair_spec(
        div_const(var("d"), 2, 1, mode),
        const(0, dec_decl(1)),
        inputs={"d": dec_decl(2)},
        domains={"d": {"min": -20, "max": 20}},
        output=dec_decl(1),
    )
    for d, value in expected.items():
        assert _agreeing_value(spec, "A", {"d": d}) == value


def test_path_sensitive_safety_regressions():
    safe_ite = pair_spec(
        ite(const_bool(False), binary("add", const(MAX_SAFE_INT), const(1)), var("x")),
        var("x"),
        inputs={"x": INT_DECL},
        domains={"x": {"min": -1, "max": 1}},
        output=INT_DECL,
    )
    assert verify_spec(safe_ite)[1][0].status is Status.EQUIVALENT_WITHIN_DOMAIN

    eager_implies = pair_spec(
        binary(
            "implies", const_bool(False),
            binary("gt", binary("add", const(MAX_SAFE_INT), const(1)), const(0)),
        ),
        const_bool(False),
        inputs={"flag": BOOL_DECL},
        domains={"flag": {}},
        output=BOOL_DECL,
    )
    assert verify_spec(eager_implies)[1][0].status is Status.UNSAFE_EVALUATION


def test_multiple_observable_selection_regression():
    inputs = {"x": INT_DECL, "flag": BOOL_DECL}
    domains = {"x": {"min": -2, "max": 2}, "flag": {}}
    spec = make_spec(
        inputs=inputs,
        domains=domains,
        outputs={"visible": INT_DECL, "hidden": INT_DECL},
        observables=["visible"],
        results=[
            ("A", {"visible": var("x"), "hidden": var("x")}),
            ("B", {"visible": var("x"), "hidden": binary("add", var("x"), const(1))}),
        ],
    )
    exhaustive, results = verify_spec(spec)
    assert results[0].status is Status.EQUIVALENT_WITHIN_DOMAIN
    assert exhaustive.disagreements[("A", "B")] == frozenset()
    sample = next(iter(exhaustive.concrete_outputs.values()))
    assert sample["A"]["hidden"] != sample["B"]["hidden"]
