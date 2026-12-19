"""Invalid-input, invalid-expression, and forced-timeout differential tests."""

from __future__ import annotations

import json

import pytest
import z3

from counterspec_backend.engine import EvaluationError, evaluate
from counterspec_backend.interpretations._typing import check_types
from counterspec_backend.solver import Status, compare_pair, compare_pairs
from counterspec_backend.solver import _compare as comparison
from counterspec_contracts import MAX_SAFE_INT, ContractValidationError, validate_spec

from deterministic_cases import DETERMINISTIC_CASES
from differential_support import (
    BOOL_DECL,
    INT_DECL,
    analyze_exhaustively,
    binary,
    check_pair_result,
    const,
    const_bool,
    dec_decl,
    div_const,
    expected_status,
    independent_replay,
    ite,
    pair_spec,
    round_,
    unknown_results,
    var,
)

CASES = dict(DETERMINISTIC_CASES)


@pytest.fixture
def simple_spec():
    return pair_spec(
        binary("add", var("x"), const(1)),
        var("x"),
        inputs={"x": INT_DECL, "flag": BOOL_DECL},
        domains={"x": {"min": -5, "max": 5}, "flag": {}},
        output=INT_DECL,
    )


@pytest.mark.parametrize("inputs,code,path", [
    ({}, "missing_field", "/inputs/flag"),
    ({"flag": True}, "missing_field", "/inputs/x"),
    ({"x": 0, "flag": True, "extra": 1}, "unknown_field", "/inputs/extra"),
    ({"x": True, "flag": True}, "invalid_type", "/inputs/x"),
    ({"x": 0, "flag": 1}, "invalid_type", "/inputs/flag"),
    ({"x": 1.0, "flag": True}, "invalid_type", "/inputs/x"),
    ({"x": "0", "flag": True}, "invalid_type", "/inputs/x"),
    ({"x": None, "flag": True}, "invalid_type", "/inputs/x"),
    ({"x": 6, "flag": True}, "invalid_domain", "/inputs/x"),
    ({"x": -6, "flag": True}, "invalid_domain", "/inputs/x"),
    ({"x": MAX_SAFE_INT + 1, "flag": True}, "out_of_safe_integer_range", "/inputs/x"),
    ([], "invalid_type", "/inputs"),
    ({0: 1}, "invalid_type", "/inputs"),
])
def test_invalid_inputs_rejected_by_concrete_interpreter(simple_spec, inputs, code, path):
    with pytest.raises(EvaluationError) as caught:
        evaluate(simple_spec, "A", inputs)
    assert (caught.value.issue.code.value, caught.value.issue.path) == (code, path)
    with pytest.raises(EvaluationError):
        evaluate(simple_spec, "B", inputs)


def test_unknown_interpretation_rejected(simple_spec):
    with pytest.raises(EvaluationError) as caught:
        evaluate(simple_spec, "missing", {"x": 0, "flag": True})
    assert caught.value.issue.code.value == "invalid_interpretation"


def test_independent_replay_rejects_tampered_witness(simple_spec):
    for bad_inputs in (
        {"x": 6, "flag": True},
        {"x": True, "flag": True},
        {"x": 0},
        {"x": 0, "flag": 1},
    ):
        with pytest.raises(AssertionError):
            independent_replay(simple_spec, "A", "B", bad_inputs)


def _raw_spec(left, right, *, output=INT_DECL):
    return {
        "csl_version": "csl/1",
        "source": "Invalid expression differential probe.",
        "inputs": {"x": INT_DECL, "flag": BOOL_DECL},
        "domains": {"x": {"min": -5, "max": 5}, "flag": {}},
        "outputs": {"result": output},
        "observables": ["result"],
        "assumptions": [],
        "source_evidence": [],
        "definitions": [],
        "ambiguities": [],
        "interpretations": [
            {"id": "A", "decisions": {}, "results": {"result": left}},
            {"id": "B", "decisions": {}, "results": {"result": right}},
        ],
    }


@pytest.mark.parametrize("expr,code", [
    ({"type": "unknown_operator"}, "unknown_operator"),
    (div_const(var("x"), 0, 0, "HALF_UP"), "division_by_zero"),
    (div_const(var("x"), -1, 0, "HALF_UP"), "invalid_divisor"),
    (round_(var("x"), 0, "HALF_UP"), "invalid_step"),
    (round_(var("x"), 1, "NEAREST"), "invalid_rounding_mode"),
    ({"type": "const", "kind": "int", "value": 1}, "missing_unit"),
])
def test_structurally_invalid_expressions_rejected(expr, code):
    with pytest.raises(ContractValidationError) as caught:
        validate_spec(_raw_spec(expr, const(0)))
    assert code in {issue.code.value for issue in caught.value.issues}




def test_json_float_literal_rejected_by_strict_decoder():
    data = _raw_spec(
        {"type": "const", "kind": "int", "unit": "tick", "value": 1.0},
        const(0),
    )
    with pytest.raises(ContractValidationError) as caught:
        validate_spec(json.dumps(data).encode())
    assert "binary_float_literal" in {issue.code.value for issue in caught.value.issues}


@pytest.mark.parametrize("left,right,output", [
    ({"type": "not", "arg": var("x")}, const_bool(False), BOOL_DECL),
    (binary("add", var("x"), const(1, dec_decl(2))), const(0), INT_DECL),
    (binary("gt", var("flag"), const_bool(True)), const_bool(False), BOOL_DECL),
    (ite(var("x"), const(1), const(0)), const(0), INT_DECL),
    (ite(var("flag"), const(1), const_bool(True)), const(0), INT_DECL),
    (div_const(var("x"), 2, 1, "HALF_UP"), const(0), INT_DECL),
    (round_(var("flag"), 1, "HALF_UP"), const(0), INT_DECL),
    (binary("eq", var("x"), const(1, dec_decl(2))), const_bool(False), BOOL_DECL),
    (const_bool(True), const_bool(False), INT_DECL),
])
def test_ill_typed_expressions_are_unsupported_never_agreement(left, right, output):
    spec = validate_spec(_raw_spec(left, right, output=output))
    assert check_types(spec), "the CS-04 oracle should reject this specification"
    result = compare_pair(spec, "A", "B")
    assert result.status is Status.UNSUPPORTED
    assert result.counterexample is None
    assert result.status is not Status.EQUIVALENT_WITHIN_DOMAIN


@pytest.mark.parametrize("phase,index", [
    ("domain", 0), ("numerical safety", 1), ("disagreement", 2),
])
def test_forced_solver_timeout_is_unknown_not_agreement(monkeypatch, phase, index):
    spec = CASES["gt_vs_gte"]
    exhaustive = analyze_exhaustively(spec)
    assert expected_status(exhaustive, ("A", "B")) is Status.DIVERGENT
    calls = []
    check = z3.Solver.check

    def unknown_at_phase(self, *assumptions):
        calls.append(assumptions)
        if len(calls) == index + 1:
            return z3.unknown
        return check(self, *assumptions)

    monkeypatch.setattr(z3.Solver, "check", unknown_at_phase)
    monkeypatch.setattr(z3.Solver, "reason_unknown", lambda _: "timeout")
    result = compare_pair(spec, "A", "B")
    assert result.status is Status.UNKNOWN
    assert result.status is not Status.EQUIVALENT_WITHIN_DOMAIN
    assert result.timed_out is True
    assert result.counterexample is None
    assert result.reason == f"{phase}: timeout"
    assert unknown_results((result,)) == (result,)
    assert len(calls) == index + 1


def test_deadline_exhaustion_is_unknown(monkeypatch):
    spec = CASES["gt_vs_gte"]
    now = 0
    timeouts = []
    check, set_options = z3.Solver.check, z3.Solver.set

    def timed_check(self, *args):
        nonlocal now
        result = check(self, *args)
        now += 50_000_000
        return result

    def record_timeout(self, *, timeout):
        timeouts.append(timeout)
        set_options(self, timeout=2_000)

    monkeypatch.setattr(comparison, "monotonic_ns", lambda: now)
    monkeypatch.setattr(z3.Solver, "check", timed_check)
    monkeypatch.setattr(z3.Solver, "set", record_timeout)
    result = compare_pair(spec, "A", "B", timeout_ms=100)
    assert timeouts == [100, 50]
    assert result.status is Status.UNKNOWN
    assert result.timed_out is True
    assert result.counterexample is None
    assert result.reason == "numerical safety: pair deadline exhausted"
    assert unknown_results((result,)) == (result,)


def test_batch_budget_exhaustion_is_unknown_and_not_agreement():
    spec = CASES["gt_vs_gte"]
    exhaustive = analyze_exhaustively(spec)
    results = compare_pairs(spec, max_pairs=0)
    assert len(results) == 1
    result = results[0]
    assert result.status is Status.UNKNOWN
    assert result.status is not Status.EQUIVALENT_WITHIN_DOMAIN
    assert result.counterexample is None
    assert result.solver_elapsed_ms == 0
    assert result.reason is not None and "budget" in result.reason
    # The harness deliberately leaves UNKNOWN unclassified rather than treating
    # it as agreement with the exhaustive oracle.
    check_pair_result(exhaustive, result)
    assert unknown_results(results) == (result,)
