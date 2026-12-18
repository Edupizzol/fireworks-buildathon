from dataclasses import replace
from fractions import Fraction
from itertools import product

import pytest
import z3

from counterspec_backend import engine
from counterspec_backend.solver import (
    MinimizationOutcome, ObjectiveScores, Status, VerificationError, compare_pair, compare_pairs,
    group_equivalent, minimize_counterexample,
)
from counterspec_backend.solver import _minimize as minimization
from counterspec_contracts import MAX_SAFE_INT, validate_spec

from test_pairs import CHECKOUT, EDUCATION, EMPLOYMENT, checkout_oracle, employment_oracle, load, raw


@pytest.mark.parametrize("fixture", [EDUCATION, CHECKOUT, EMPLOYMENT])
def test_fixture_minimization_preserves_cs05_and_cs29(fixture):
    spec = validate_spec(load(fixture))
    comparisons = compare_pairs(spec)
    partition = group_equivalent(spec, comparisons)
    for evidence in comparisons:
        result = minimize_counterexample(spec, evidence)
        assert result.outcome is MinimizationOutcome.OPTIMAL
        assert result.minimality_proven and result.fallback_reason is None
        assert result.original is evidence.counterexample
        assert result.elapsed_ms > 0
        for side, replay in zip(evidence.interpretation_ids, result.selected.evaluations, strict=True):
            assert replay == engine.evaluate(spec, side, result.selected.inputs)
            if fixture == CHECKOUT:
                assert raw(replay) == checkout_oracle(result.selected.inputs, side)
            if fixture == EMPLOYMENT:
                assert raw(replay) == employment_oracle(result.selected.inputs, side)
        if fixture == EDUCATION:
            assert result.selected.inputs == {"grade": 699}
            assert result.after.threshold_distance == Fraction(1, 700)
        elif fixture == EMPLOYMENT:
            assert result.selected.inputs == {"base_pay": 4, "overtime": True, "weekend": True}
            assert result.after.threshold_distance is None
        else:
            after_discount_pair = evidence.interpretation_ids == ("additive_after", "sequential_after")
            assert result.selected.inputs["subtotal"] == (13888 if after_discount_pair else 10001)
        assert evidence.status is Status.DIVERGENT
    assert group_equivalent(spec, comparisons) == partition


def test_threshold_change_moves_the_optimum():
    data = load(EDUCATION)
    data["source"] = data["source"].replace("7.0", "8.0")
    data["source_evidence"][0]["quote"] = data["source_evidence"][0]["quote"].replace("7.0", "8.0")
    data["definitions"][1]["expr"]["value"] = 800
    spec = validate_spec(data)
    result = minimize_counterexample(spec, compare_pair(spec, "A", "B"))
    assert result.minimality_proven and result.selected.inputs == {"grade": 799}
    assert result.after.threshold_distance == Fraction(1, 800)


def var(name):
    return {"type": "var", "name": name}


def const(value, **metadata):
    return {"type": "const", "value": value, **metadata}


def binary(op, left, right):
    return {"type": op, "left": left, "right": right}


def synthetic(inputs, domains, output, left, right, *, extra=None):
    results = [{"result": left}, {"result": right}]
    outputs = {"result": output}
    if extra is not None:
        outputs["unobserved"], x, y = extra
        results[0]["unobserved"], results[1]["unobserved"] = x, y
    return validate_spec({
        "csl_version": "csl/1", "source": "Compare values.", "inputs": inputs, "domains": domains,
        "outputs": outputs, "observables": ["result"], "assumptions": [], "definitions": [],
        "source_evidence": [{"id": "e", "start": 0, "end": 15, "quote": "Compare values."}],
        "ambiguities": [{"id": "a", "options": ["left", "right"], "evidence": ["e"]}],
        "interpretations": [
            {"id": ident, "decisions": {"a": choice}, "results": outputs}
            for ident, choice, outputs in zip(("A", "B"), ("left", "right"), results, strict=True)
        ],
    })


def exhaustive(spec, score):
    names = sorted(spec.inputs)
    domains = [((False, True) if spec.inputs[n].kind == "bool" else range(spec.domains[n].min, spec.domains[n].max + 1))
               for n in names]
    valid = []
    for values in product(*domains):
        assignment = dict(zip(names, values, strict=True))
        a, b = (engine.evaluate(spec, ident, assignment) for ident in ("A", "B"))
        if any(a.outputs[name] != b.outputs[name] for name in spec.observables):
            valid.append(assignment)
    return min(valid, key=score)


BOOL = {"kind": "bool"}
DEC = {"kind": "decimal", "scale": 2, "unit": "alpha"}
INT = {"kind": "int", "unit": "beta"}


@pytest.mark.parametrize("reference,expected", [
    (None, {"flag": True, "x": 4, "y": 2}),
    ({"flag": True, "x": 3, "y": 2}, {"flag": True, "x": 4, "y": 2}),
    ({"flag": False, "x": -2, "y": 3}, {"flag": True, "x": -2, "y": 3}),
])
def test_exhaustive_priority_and_normalization(reference, expected):
    # The unobserved comparison includes an actual cutoff that is irrelevant
    # to the selected observable and would shift the optimum if included.
    comparison = binary("xor", binary("gt", var("x"), const(3, **DEC)), binary("gt", var("y"), const(2, **INT)))
    spec = synthetic(
        {"x": DEC, "y": INT, "flag": BOOL}, {"x": {"min": -5, "max": 5}, "y": {"min": -6, "max": 6}, "flag": {}},
        BOOL, binary("and", var("flag"), comparison), const(False, **BOOL),
        extra=(BOOL, binary("gt", var("x"), const(-1, **DEC)), const(False, **BOOL)),
    )

    def score(a):
        x, y = a["x"], a["y"]
        changes = () if reference is None else (sum(a[k] != reference[k] for k in a),)
        return (*changes, Fraction(abs(x - 3), 100) + Fraction(abs(y - 2), 2),
                Fraction(abs(x), 5) + Fraction(abs(y), 6), (int(a["flag"]), x, y))

    evidence = compare_pair(spec, "A", "B")
    result = minimize_counterexample(spec, evidence, reference=reference)
    assert result.minimality_proven and result.selected.inputs == exhaustive(spec, score) == expected
    for witness, scores in [(result.original, result.before), (result.selected, result.after)]:
        *changes, distance, magnitude, tie = score(witness.inputs)
        assert scores == ObjectiveScores(changes[0] if changes else None, distance, magnitude, tie)


def test_exhaustive_magnitude_and_ties_without_thresholds():
    spec = synthetic(
        {"x": INT, "flag": BOOL}, {"x": {"min": -3, "max": 3}, "flag": {}},
        INT, var("x"), const(0, **INT),
    )
    expected = exhaustive(spec, lambda a: (Fraction(abs(a["x"]), 3), int(a["flag"]), a["x"]))
    for pair in [("A", "B"), ("B", "A"), ("A", "B")]:
        result = minimize_counterexample(spec, compare_pair(spec, *pair))
        assert result.minimality_proven and result.selected.inputs == expected == {"flag": False, "x": -1}
        assert result.after == ObjectiveScores(None, None, Fraction(1, 3), (0, -1))


def test_dormant_unsafe_threshold_expression_does_not_restrict_the_domain():
    # CS-05 proves both outputs safe because the comparison cannot execute.
    # Its objective term needs an explicit score even on a legal input where
    # that comparison's operand, considered in isolation, would overflow.
    cutoff = binary("gt", {"type": "mul_const", "arg": var("x"), "factor": MAX_SAFE_INT}, const(0, **INT))
    spec = synthetic(
        {"x": INT, "flag": BOOL}, {"x": {"min": 0, "max": 2}, "flag": {}},
        BOOL, binary("or", var("flag"), binary("and", const(False, **BOOL), cutoff)), const(False, **BOOL),
    )
    evidence = compare_pair(spec, "A", "B")
    reference = {"x": 2, "flag": True}
    result = minimize_counterexample(spec, evidence, reference=reference)
    assert result.minimality_proven and result.selected.inputs == reference
    assert result.after == ObjectiveScores(0, Fraction(2 * MAX_SAFE_INT), Fraction(1), (1, 2))


def test_already_optimal_with_reference_and_boolean_only():
    spec = synthetic({"x": BOOL}, {"x": {}}, BOOL, var("x"), const(False, **BOOL))
    evidence = compare_pair(spec, "A", "B")
    result = minimize_counterexample(spec, evidence, reference=evidence.counterexample.inputs)
    assert result.minimality_proven and result.original == result.selected
    assert result.before == result.after == ObjectiveScores(0, None, Fraction(0), (1,))


@pytest.mark.parametrize("reference", [{}, {"grade": True}, {"grade": 1.0}, {"grade": 1001}, {"grade": 1, "extra": False}])
def test_invalid_reference(reference):
    spec = validate_spec(load(EDUCATION))
    with pytest.raises(engine.EvaluationError):
        minimize_counterexample(spec, compare_pair(spec, "A", "B"), reference=reference)


def test_invalid_evidence_and_scope():
    data = load(EDUCATION)
    spec = validate_spec(data)
    evidence = compare_pair(spec, "A", "B")
    changed = validate_spec(dict(data, observables=["displayed"]))
    with pytest.raises(ValueError, match="scope"):
        minimize_counterexample(changed, evidence)
    for invalid in [replace(evidence, scope_id=None), replace(evidence, interpretation_ids=("B", "A")),
                    compare_pair(changed, "A", "B"),
                    replace(evidence, counterexample=replace(evidence.counterexample, inputs={"grade": 700}))]:
        with pytest.raises(ValueError, match="scope"):
            minimize_counterexample(spec, invalid)


@pytest.mark.parametrize("reason,outcome", [("timeout", MinimizationOutcome.TIMEOUT), ("incomplete", MinimizationOutcome.UNKNOWN)])
def test_unknown_or_timeout_retains_original(monkeypatch, reason, outcome):
    spec = validate_spec(load(EDUCATION))
    evidence = compare_pair(spec, "A", "B")
    monkeypatch.setattr(z3.Optimize, "check", lambda _: z3.unknown)
    monkeypatch.setattr(z3.Optimize, "reason_unknown", lambda _: reason)
    result = minimize_counterexample(spec, evidence)
    assert result.outcome is outcome and not result.minimality_proven
    assert result.original is result.selected is evidence.counterexample and result.before == result.after
    assert result.fallback_reason == f"optimization: {reason}"
    assert compare_pair(spec, "A", "B").status is Status.DIVERGENT


def test_deadline_shared_and_late_proof_discarded(monkeypatch):
    spec = validate_spec(load(EDUCATION))
    evidence = compare_pair(spec, "A", "B")
    now = 0
    timeouts = []

    def record(cls, solver, kwargs):
        if "timeout" in kwargs:
            timeouts.append(kwargs["timeout"])
            kwargs["timeout"] = 2000  # Actual solving is independent of the fake clock.
        setters[cls](solver, **kwargs)

    setters = {cls: cls.set for cls in (z3.Optimize, z3.Solver)}
    opt_check, proof_check = z3.Optimize.check, z3.Solver.check

    def timed_check(original, advance):
        def check(solver):
            nonlocal now
            result = original(solver)
            now += advance * 1_000_000
            return result
        return check

    monkeypatch.setattr(minimization, "monotonic_ns", lambda: now)
    monkeypatch.setattr(z3.Optimize, "set", lambda self, **kw: record(z3.Optimize, self, kw))
    monkeypatch.setattr(z3.Solver, "set", lambda self, **kw: record(z3.Solver, self, kw))
    monkeypatch.setattr(z3.Optimize, "check", timed_check(opt_check, 60))
    monkeypatch.setattr(z3.Solver, "check", timed_check(proof_check, 40))
    result = minimize_counterexample(spec, evidence, timeout_ms=100)
    assert timeouts == [100, 40]
    assert result.elapsed_ms == 100 and result.outcome is MinimizationOutcome.TIMEOUT
    assert not result.minimality_proven and result.selected is evidence.counterexample
    assert result.fallback_reason.startswith("optimality proof:")


def test_feasible_but_suboptimal_model_is_not_a_proof(monkeypatch):
    spec = validate_spec(load(EDUCATION))
    evidence = compare_pair(spec, "A", "B")
    check = z3.Optimize.check
    def force_suboptimal(opt):
        opt.add(z3.Int("input_0", opt.ctx) == 695)
        return check(opt)

    monkeypatch.setattr(z3.Optimize, "check", force_suboptimal)
    result = minimize_counterexample(spec, evidence)
    assert result.outcome is MinimizationOutcome.UNKNOWN and not result.minimality_proven
    assert result.selected is evidence.counterexample and "better candidate" in result.fallback_reason


@pytest.mark.parametrize("corruption", ["value", "missing", "scope"])
def test_replay_corruption_fails_closed(monkeypatch, corruption):
    spec = validate_spec(load(EDUCATION))
    evidence = compare_pair(spec, "A", "B")
    evaluate = engine.evaluate

    def corrupt(*args):
        replay = evaluate(*args)
        # Corrupt an agreeing observable, not the actual pass/fail difference.
        if corruption == "scope":
            return replace(replay, interpretation_id="wrong")
        outputs = dict(replay.outputs)
        if corruption == "missing":
            del outputs["displayed"]
        else:
            outputs["displayed"] = replace(outputs["displayed"], value=10)
        return replace(replay, outputs=outputs)

    monkeypatch.setattr(engine, "evaluate", corrupt)
    with pytest.raises(VerificationError) as exc:
        minimize_counterexample(spec, evidence)
    assert exc.value.status is Status.REPLAY_FAILURE
