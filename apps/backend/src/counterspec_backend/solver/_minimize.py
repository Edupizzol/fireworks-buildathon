"""Bounded lexicographic minimization of trusted CS-05 disagreement evidence."""

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from math import lcm
from time import monotonic_ns

import z3
from counterspec_contracts import MAX_SAFE_INT, Interpretation, Specification, ast, iter_expr_nodes

from ..engine import Value
from ..engine._evaluate import _input_values
from ._compare import (
    Counterexample, PairResult, Status, VerificationError, _comparison_scope_id,
    _disagrees, _replay, _safe_outputs, _validate_timeout,
)
from ._compile import Compiler


class MinimizationOutcome(StrEnum):
    OPTIMAL = "OPTIMAL"
    TIMEOUT = "TIMEOUT"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class ObjectiveScores:
    changed_inputs: int | None
    threshold_distance: Fraction | None
    magnitude: Fraction
    tie_break: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class MinimizationResult:
    original: Counterexample
    selected: Counterexample
    outcome: MinimizationOutcome
    before: ObjectiveScores
    after: ObjectiveScores
    minimality_proven: bool
    fallback_reason: str | None
    elapsed_ms: float


class _Inconclusive(RuntimeError):
    def __init__(self, outcome: MinimizationOutcome, reason: str):
        self.outcome = outcome
        super().__init__(reason)


@dataclass(frozen=True, slots=True)
class _Deadline:
    end_ns: int

    def ensure_time(self, phase: str, *, reserve_ns: int = 0) -> int:
        remaining_ns = self.end_ns - monotonic_ns()
        if remaining_ns <= 0 or remaining_ns < reserve_ns:
            raise _Inconclusive(MinimizationOutcome.TIMEOUT, f"{phase}: optimization deadline exhausted")
        return remaining_ns

    def check(self, solver: z3.Solver | z3.Optimize, phase: str) -> z3.CheckSatResult:
        try:
            solver.set(timeout=self.ensure_time(phase, reserve_ns=1_000_000) // 1_000_000)
            result = solver.check()
            self.ensure_time(phase)
            if result == z3.unknown:
                reason = solver.reason_unknown()
                # Z3 Optimize can report cancellation when its time limit fires.
                outcome = (MinimizationOutcome.TIMEOUT if reason.lower() in {"timeout", "canceled"}
                           else MinimizationOutcome.UNKNOWN)
                raise _Inconclusive(outcome, f"{phase}: {reason}")
            return result
        except z3.Z3Exception as exc:
            raise _Inconclusive(MinimizationOutcome.UNKNOWN, f"{phase}: Z3 check failed: {exc}") from exc


def _observable_nodes(compiler: Compiler, pair: tuple[Interpretation, Interpretation]) -> Iterator[ast.Expr]:
    seen: set[str] = set()

    def walk(root: ast.Expr) -> Iterator[ast.Expr]:
        for node, _ in iter_expr_nodes(root, ""):
            yield node
            if isinstance(node, ast.RefExpr) and node.id not in seen:
                seen.add(node.id)
                yield from walk(compiler.definitions[node.id])

    for interpretation in pair:
        for name in sorted(compiler.spec.observables):
            yield from walk(interpretation.results[name])


def _abs(value: z3.ArithRef) -> z3.ArithRef:
    return z3.If(value < 0, -value, value)


def _threshold_gaps(compiler: Compiler, pair: tuple[Interpretation, Interpretation]) -> Iterator[tuple[z3.ArithRef, int]]:
    # A boundary is a numerical comparison against a constant, not a literal
    # used in an output, rounding factor, or unused definition.
    seen: set[tuple] = set()
    for node in _observable_nodes(compiler, pair):
        if not isinstance(node, (ast.EqExpr, ast.NeqExpr, ast.GtExpr, ast.GteExpr, ast.LtExpr, ast.LteExpr)):
            continue
        left, right = compiler.visit(node.left), compiler.visit(node.right)
        kind, unit, scale = left.metadata
        if kind == "bool":
            continue
        a, b = z3.simplify(left.value), z3.simplify(right.value)
        if z3.is_int_value(a) and not z3.is_int_value(b):
            a, b, left, right = b, a, right, left
        if z3.is_int_value(a) or not z3.is_int_value(b) or not z3.is_true(z3.simplify(right.safe)):
            continue
        safe = z3.simplify(left.safe)
        # Keep AST objects (not just IDs) alive in the deduplication set.
        threshold = b.as_long()
        key = (a, safe, threshold, unit, scale)
        if key not in seen:
            seen.add(key)
            gap = z3.If(safe, _abs(a - threshold), 2 * MAX_SAFE_INT)
            yield gap, max(10 ** (scale or 0), abs(threshold))


def _scaled_sum(parts: Iterable[tuple[z3.ArithRef, int]], ctx: z3.Context) -> tuple[z3.ArithRef, int]:
    parts = tuple(parts)
    denominator = lcm(*(d for _, d in parts))
    terms = [value * (denominator // d) for value, d in parts]
    return (z3.Sum(terms) if terms else z3.IntVal(0, ctx)), denominator


def _objectives(
    compiler: Compiler, pair: tuple[Interpretation, Interpretation], reference: Mapping[str, int | bool] | None,
) -> tuple[tuple[z3.ArithRef, ...], Callable[[tuple[int, ...]], ObjectiveScores]]:
    inputs, domains = compiler.inputs, compiler.spec.domains
    gaps = tuple(_threshold_gaps(compiler, pair))
    distance, distance_den = _scaled_sum(gaps, compiler.ctx)
    magnitude, magnitude_den = _scaled_sum((
        (_abs(term.value), max(1, abs(domains[name].min), abs(domains[name].max)))
        for name, term in inputs.items() if term.metadata[0] != "bool"
    ), compiler.ctx)
    tie = tuple(z3.If(t.value, 1, 0) if t.metadata[0] == "bool" else t.value for t in inputs.values())
    changes = () if reference is None else (z3.Sum([
        z3.If(term.value == reference[name], 0, 1) for name, term in inputs.items()
    ]),)
    objectives = changes + ((distance,) if gaps else ()) + (magnitude,) + tie

    def scores(values: tuple[int, ...]) -> ObjectiveScores:
        parts = iter(values)
        return ObjectiveScores(
            next(parts) if changes else None, Fraction(next(parts), distance_den) if gaps else None,
            Fraction(next(parts), magnitude_den), tuple(parts),
        )

    return objectives, scores


def _integer(value: z3.ExprRef) -> int:
    if not z3.is_int_value(value):
        raise ValueError("expected a ground integer objective")
    return value.as_long()


def _substitution(compiler: Compiler, inputs: Mapping[str, int | bool]) -> tuple[tuple[z3.ExprRef, z3.ExprRef], ...]:
    def literal(raw: int | bool) -> z3.ExprRef:
        return z3.BoolVal(raw, compiler.ctx) if type(raw) is bool else z3.IntVal(raw, compiler.ctx)

    return tuple((term.value, literal(inputs[name])) for name, term in compiler.inputs.items())


def _strictly_better(objectives: tuple[z3.ArithRef, ...], values: tuple[int, ...]) -> z3.BoolRef:
    better = z3.BoolVal(False, objectives[0].ctx)
    for objective, value in reversed(tuple(zip(objectives, values, strict=True))):
        better = z3.Or(objective < value, z3.And(objective == value, better))
    return better


def minimize_counterexample(
    spec: Specification, evidence: PairResult, *, reference: Mapping[str, int | bool] | None = None,
    timeout_ms: int = 2_000,
) -> MinimizationResult:
    """Select a proven optimum or retain trusted, same-scope CS-05 evidence.

    Invalid arguments raise ValueError (including engine.EvaluationError for
    invalid references). Replay failures raise VerificationError, not fallback.
    """
    start = monotonic_ns()
    _validate_timeout(timeout_ms)
    deadline = _Deadline(start + timeout_ms * 1_000_000)
    original, ids = evidence.counterexample, evidence.interpretation_ids
    candidates = {item.id: item for item in spec.interpretations}
    if (evidence.status is not Status.DIVERGENT or original is None or evidence.reason is not None
            or len(ids) != 2 or ids[0] == ids[1] or any(i not in candidates for i in ids)
            or evidence.scope_id != _comparison_scope_id(spec) or evidence.domains != spec.domains
            or sorted(evidence.observables) != sorted(spec.observables)
            or tuple(run.interpretation_id for run in original.evaluations) != ids
            or any(sorted(run.observables) != sorted(spec.observables) for run in original.evaluations)
            or not original.differing_observables):
        raise ValueError("expected verified CS-05 divergence in the same comparison scope")
    _input_values(spec, original.inputs)
    if reference is not None:
        reference = {name: value.value for name, value in _input_values(spec, reference).items()}

    ctx = z3.Context()
    compiler = Compiler(spec, ctx)
    pair = (candidates[ids[0]], candidates[ids[1]])
    a, b = (compiler.outputs(item) for item in pair)
    # CS-05 already proved safety throughout the domain. These redundant
    # predicates also ensure the optimization never uses an unsafe candidate.
    feasible = (compiler.domain, _safe_outputs(a, b), _disagrees(spec, a, b))
    objectives, scores = _objectives(compiler, pair, reference)
    substitution = _substitution(compiler, original.inputs)

    def at_original(expr: z3.ExprRef) -> z3.ExprRef:
        return z3.simplify(z3.substitute(expr, *substitution))

    if not z3.is_true(at_original(z3.And(*feasible))):
        raise ValueError("original witness is not a legal disagreement in this scope")
    for outputs, run in zip((a, b), original.evaluations, strict=True):
        for name in spec.observables:
            term, recorded = outputs[name], run.outputs.get(name)
            kind = term.metadata[0]
            if (not isinstance(recorded, Value) or (recorded.kind, recorded.unit, recorded.scale) != term.metadata
                    or type(recorded.value) is not (bool if kind == "bool" else int)
                    or not z3.is_true(at_original(term.value == recorded.value))):
                raise ValueError("original witness observables do not match the comparison scope")
    disagreed = sorted(name for name in spec.observables
                       if original.evaluations[0].outputs[name] != original.evaluations[1].outputs[name])
    if sorted(original.differing_observables) != disagreed:
        raise ValueError("original witness has inconsistent differing observables")
    before = scores(tuple(_integer(at_original(o)) for o in objectives))

    def finish(selected: Counterexample, after: ObjectiveScores, outcome: MinimizationOutcome,
               reason: str | None = None) -> MinimizationResult:
        return MinimizationResult(original, selected, outcome, before, after, outcome is MinimizationOutcome.OPTIMAL,
                                  reason, (monotonic_ns() - start) / 1_000_000)

    try:
        deadline.ensure_time("preparation")
        optimizer = z3.Optimize(ctx=ctx)
        optimizer.set(priority="lex")
        optimizer.add(*feasible)
        for objective in objectives:
            optimizer.minimize(objective)
        if deadline.check(optimizer, "optimization") != z3.sat:
            raise VerificationError(ids, "optimization excluded the original verified disagreement")
        try:
            model = optimizer.model()
            if not z3.is_true(model.eval(z3.And(*feasible), model_completion=True)):
                raise VerificationError(ids, "optimization model is not a legal disagreement")
            values = tuple(_integer(model.eval(o, model_completion=True)) for o in objectives)
        except (ValueError, z3.Z3Exception) as exc:
            raise VerificationError(ids, "could not read optimization candidate scores") from exc
        deadline.ensure_time("candidate decoding")
        selected = _replay(spec, ids, compiler.inputs, a, b, model)
        deadline.ensure_time("candidate replay")
        # SAT from Optimize alone is not accepted as a proof. Certify there
        # is no strictly better complete vector anywhere in the same domain.
        proof = z3.Solver(ctx=ctx)
        proof.add(*feasible, _strictly_better(objectives, values))
        if deadline.check(proof, "optimality proof") != z3.unsat:
            raise _Inconclusive(MinimizationOutcome.UNKNOWN, "optimality proof: a better candidate exists")
        return finish(selected, scores(values), MinimizationOutcome.OPTIMAL)
    except _Inconclusive as exc:
        return finish(original, before, exc.outcome, str(exc))
