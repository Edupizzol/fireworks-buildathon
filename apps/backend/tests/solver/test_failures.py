from dataclasses import replace

import pytest
import z3

from counterspec_backend.solver import Status, VerificationError, compare_pair
from counterspec_backend.solver import _compare as comparison
from counterspec_contracts import ContractValidationError, validate_spec

from test_pairs import EDUCATION, load


@pytest.mark.parametrize("phase,index,reason", [
    ("domain", 0, "timeout"), ("numerical safety", 1, "incomplete arithmetic"),
    ("disagreement", 2, "timeout"),
])
def test_solver_unknown(monkeypatch, phase, index, reason):
    spec = validate_spec(load(EDUCATION))
    calls = []
    check = z3.Solver.check

    def unknown_at_phase(self, *assumptions):
        calls.append(assumptions)
        if len(calls) == index + 1:
            return z3.unknown
        return check(self, *assumptions)

    monkeypatch.setattr(z3.Solver, "check", unknown_at_phase)
    monkeypatch.setattr(z3.Solver, "reason_unknown", lambda _: reason)
    result = compare_pair(spec, "A", "B")
    assert result.status is Status.UNKNOWN
    assert result.reason == f"{phase}: {reason}"
    assert result.timed_out is (reason == "timeout")
    assert result.counterexample is None
    assert len(calls) == index + 1


def test_deadline_is_shared_across_checks(monkeypatch):
    spec = validate_spec(load(EDUCATION))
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
        set_options(self, timeout=2000)  # isolate the simulated clock from actual solver speed

    monkeypatch.setattr(comparison, "monotonic_ns", lambda: now)
    monkeypatch.setattr(z3.Solver, "check", timed_check)
    monkeypatch.setattr(z3.Solver, "set", record_timeout)
    result = compare_pair(spec, "A", "B", timeout_ms=100)
    assert timeouts == [100, 50]
    assert result.status is Status.UNKNOWN
    assert result.reason == "numerical safety: pair deadline exhausted"
    assert result.timed_out
    assert result.solver_elapsed_ms == 100


def test_empty_domain_query_before_compilation(monkeypatch):
    data = load(EDUCATION)
    spec = validate_spec(data)
    # CSL v1 cannot express an empty domain with valid bounds. Exercise the
    # actual UNSAT query via an injected domain formula, not a forged spec.
    data["domains"]["grade"] = {"min": 1, "max": 0}
    with pytest.raises(ContractValidationError):
        validate_spec(data)

    class EmptyDomainCompiler(comparison.Compiler):
        def __init__(self, spec, ctx):
            super().__init__(spec, ctx)
            self.domain = z3.BoolVal(False, ctx)

        def outputs(self, interpretation):
            pytest.fail("must stop at the empty domain")

    monkeypatch.setattr(comparison, "Compiler", EmptyDomainCompiler)
    result = compare_pair(spec, "A", "B")
    assert result.status is Status.EMPTY_DOMAIN
    assert result.counterexample is None


def test_invalid_operand_sort_is_unsupported():
    data = load(EDUCATION)
    data["interpretations"][0]["results"]["passed"] = {
        "type": "not", "arg": {"type": "var", "name": "grade"},
    }
    result = compare_pair(validate_spec(data), "A", "B")
    assert result.status is Status.UNSUPPORTED
    assert result.counterexample is None


def test_corrupt_agreeing_symbolic_observable_is_rejected(monkeypatch):
    original = comparison.Compiler.outputs

    def corrupt(self, interpretation):
        outputs = original(self, interpretation)
        # Keep both displayed grades equal symbolically so the disagreement
        # query still finds the real pass/fail discrepancy, but corrupt the
        # supposedly agreeing observable on both sides.
        old = outputs["displayed"]
        outputs["displayed"] = replace(old, value=old.value + 10)
        return outputs

    monkeypatch.setattr(comparison.Compiler, "outputs", corrupt)
    spec = validate_spec(load(EDUCATION))
    with pytest.raises(VerificationError, match=r"symbolic/concrete mismatch for A\.displayed") as caught:
        compare_pair(spec, "A", "B")
    assert caught.value.status is Status.REPLAY_FAILURE
    assert caught.value.interpretation_ids == ("A", "B")


def test_corrupt_assignment_is_rejected_even_in_witness_region(monkeypatch):
    decode = comparison._decode

    def corrupt(model, term):
        value = decode(model, term)
        if z3.is_const(term.value):
            return 699 if value == 695 else 695
        return value

    monkeypatch.setattr(comparison, "_decode", corrupt)
    with pytest.raises(VerificationError, match="decoded assignment differs from model"):
        compare_pair(validate_spec(load(EDUCATION)), "A", "B")


def test_sat_candidate_that_replays_but_does_not_differ_is_rejected(monkeypatch):
    spec = validate_spec(load(EDUCATION))
    check = comparison._Budget.check

    def bogus_candidate(self, solver, phase, *assumptions):
        if phase == "disagreement":
            # Emulate a broken disagreement encoding at a point of agreement.
            grade = z3.Int("input_0", solver.ctx)
            return check(self, solver, phase, grade == 700)
        return check(self, solver, phase, *assumptions)

    monkeypatch.setattr(comparison._Budget, "check", bogus_candidate)
    with pytest.raises(VerificationError, match="concrete observables do not differ"):
        compare_pair(spec, "A", "B")
