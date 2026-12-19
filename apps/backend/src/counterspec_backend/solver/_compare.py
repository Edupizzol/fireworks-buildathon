"""Budgeted pairwise proofs and fail-closed independent replay."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from itertools import combinations
from time import monotonic_ns
from types import MappingProxyType

import z3
from counterspec_contracts import MAX_INTERPRETATIONS, InputDomain, Specification

from .. import engine
from ._compile import Compiler, Term, UnsupportedExpression

# Bump when proof semantics change, even if the CSL wire version does not.
_PROOF_SEMANTICS = "csl-exact-safe-comparison/1"
_DEFAULT_TIMEOUT_MS = 2_000
_PAIR_LIMIT = MAX_INTERPRETATIONS * (MAX_INTERPRETATIONS - 1) // 2


class Status(StrEnum):
    DIVERGENT = "DIVERGENT"
    EQUIVALENT_WITHIN_DOMAIN = "EQUIVALENT_WITHIN_DOMAIN"
    EMPTY_DOMAIN = "EMPTY_DOMAIN"
    UNKNOWN = "UNKNOWN"
    UNSAFE_EVALUATION = "UNSAFE_EVALUATION"
    UNSUPPORTED = "UNSUPPORTED"
    REPLAY_FAILURE = "REPLAY_FAILURE"


class VerificationError(RuntimeError):
    """A SAT candidate failed replay; no input or partial witness is exported."""

    status = Status.REPLAY_FAILURE

    def __init__(self, interpretation_ids: tuple[str, str], reason: str):
        self.interpretation_ids = interpretation_ids
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True, slots=True)
class Counterexample:
    inputs: Mapping[str, int | bool]
    evaluations: tuple[engine.EvaluationResult, engine.EvaluationResult]
    differing_observables: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PairResult:
    status: Status
    interpretation_ids: tuple[str, str]
    domains: Mapping[str, InputDomain]
    observables: tuple[str, ...]
    solver_elapsed_ms: float
    reason: str | None = None
    counterexample: Counterexample | None = None
    scope_id: str | None = None
    timed_out: bool = False


def _comparison_scope_id(spec: Specification) -> str:
    payload = spec.model_dump(mode="json", exclude_none=True)
    # Candidate and observable order do not affect the proof. Other arrays
    # (including AST operands and definitions) retain their original order.
    payload["interpretations"].sort(key=lambda item: item["id"])
    payload["observables"].sort()
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return sha256(f"{_PROOF_SEMANTICS}\n{canonical}".encode()).hexdigest()


class _Inconclusive(RuntimeError):
    def __init__(self, reason: str, *, timed_out: bool = False):
        super().__init__(reason)
        self.timed_out = timed_out


class _Budget:
    def __init__(self, timeout_ms: int):
        self.deadline = monotonic_ns() + timeout_ms * 1_000_000
        self.solver_ns = 0

    def check(self, solver: z3.Solver, phase: str, *assumptions: z3.BoolRef) -> z3.CheckSatResult:
        remaining_ms = (self.deadline - monotonic_ns()) // 1_000_000
        if remaining_ms < 1:
            raise _Inconclusive(f"{phase}: pair deadline exhausted", timed_out=True)
        solver.set(timeout=remaining_ms)
        start = monotonic_ns()
        try:
            result = solver.check(*assumptions)
        except z3.Z3Exception as exc:
            raise _Inconclusive(f"{phase}: Z3 check failed: {exc}") from exc
        finally:
            end = monotonic_ns()
            self.solver_ns += end - start
        if result == z3.unknown:
            reason = solver.reason_unknown()
            raise _Inconclusive(f"{phase}: {reason}", timed_out=reason.lower() in {"timeout", "canceled"})
        if end >= self.deadline:
            raise _Inconclusive(f"{phase}: pair deadline exhausted", timed_out=True)
        return result


def _decode(model: z3.ModelRef, term: Term) -> int | bool:
    value = model.eval(term.value, model_completion=True)
    if term.metadata[0] == "bool":
        if z3.is_true(value):
            return True
        if z3.is_false(value):
            return False
    elif z3.is_int_value(value):
        return value.as_long()
    raise ValueError("model did not produce a value of the expected sort")


def _safe_outputs(*vectors: Mapping[str, Term]) -> z3.BoolRef:
    return z3.And(*(term.safe for vector in vectors for term in vector.values()))


def _disagrees(spec: Specification, a: Mapping[str, Term], b: Mapping[str, Term]) -> z3.BoolRef:
    return z3.Or(*(a[name].value != b[name].value for name in spec.observables))


def _replay(
    spec: Specification,
    ids: tuple[str, str],
    inputs: Mapping[str, Term],
    left: Mapping[str, Term],
    right: Mapping[str, Term],
    model: z3.ModelRef,
) -> Counterexample:
    try:
        assignment = {name: _decode(model, term) for name, term in inputs.items()}
        # Model completion must cover unused inputs too. Check the decoded
        # assignment against the same model used to evaluate the observables.
        for name, term in inputs.items():
            raw = assignment[name]
            expected_type = bool if term.metadata[0] == "bool" else int
            if type(raw) is not expected_type or not z3.is_true(model.eval(term.value == raw)):
                raise VerificationError(ids, f"decoded assignment differs from model for {name}")
        a = engine.evaluate(spec, ids[0], assignment)
        b = engine.evaluate(spec, ids[1], assignment)
        for vector, replay, interpretation_id in zip((left, right), (a, b), ids, strict=True):
            if replay.interpretation_id != interpretation_id or replay.observables != spec.observables:
                raise VerificationError(ids, "concrete replay scope differs from comparison")
            for name in spec.observables:
                term = vector[name]
                kind, unit, scale = term.metadata
                raw = _decode(model, term)
                concrete = replay.outputs.get(name)
                if (not isinstance(concrete, engine.Value) or type(raw) is not type(concrete.value)
                        or engine.Value(kind, raw, unit, scale) != concrete):
                    raise VerificationError(ids, f"symbolic/concrete mismatch for {replay.interpretation_id}.{name}")
    except engine.EvaluationError as exc:
        raise VerificationError(ids, f"concrete replay failed: {exc.issue.code.value} at {exc.issue.path}") from exc
    except (ValueError, z3.Z3Exception) as exc:
        raise VerificationError(ids, "could not decode or verify the candidate model") from exc
    differing = tuple(name for name in spec.observables if a.outputs[name] != b.outputs[name])
    if not differing:
        raise VerificationError(ids, "concrete observables do not differ")
    return Counterexample(MappingProxyType(assignment), (a, b), differing)


def _validate_timeout(timeout_ms: int) -> None:
    if type(timeout_ms) is not int or not 1 <= timeout_ms <= 2**31 - 1:
        raise ValueError("timeout_ms must be a positive integer in signed 32-bit range")


def compare_pair(
    spec: Specification, left_id: str, right_id: str, *, timeout_ms: int = _DEFAULT_TIMEOUT_MS,
    simplify: bool = False,
) -> PairResult:
    """Compare two distinct interpretations of a structurally and semantically valid spec."""
    _validate_timeout(timeout_ms)
    if type(simplify) is not bool:
        raise ValueError("simplify must be a boolean")
    solver_spec = engine.simplify_specification(spec).simplified if simplify else spec
    interpretations = {item.id: item for item in solver_spec.interpretations}
    if left_id == right_id or left_id not in interpretations or right_id not in interpretations:
        raise ValueError("compare_pair requires two distinct declared interpretation IDs")
    ids = (left_id, right_id)
    budget = _Budget(timeout_ms)

    def finish(
        status: Status, reason: str | None = None, witness: Counterexample | None = None, *, timed_out: bool = False,
    ) -> PairResult:
        return PairResult(
            status, ids, spec.domains, spec.observables, budget.solver_ns / 1_000_000,
            reason, witness, scope_id=_comparison_scope_id(spec), timed_out=timed_out,
        )

    try:
        ctx = z3.Context()
        compiler = Compiler(solver_spec, ctx)
        solver = z3.Solver(ctx=ctx)
        solver.add(compiler.domain)
        if budget.check(solver, "domain") == z3.unsat:
            return finish(Status.EMPTY_DOMAIN, "no legal shared input")
        a = compiler.outputs(interpretations[left_id])
        b = compiler.outputs(interpretations[right_id])
        safe = _safe_outputs(a, b)
        if budget.check(solver, "numerical safety", z3.Not(safe)) == z3.sat:
            return finish(Status.UNSAFE_EVALUATION, "reachable overflow in at least one declared output evaluation")
        disagree = _disagrees(spec, a, b)
        if budget.check(solver, "disagreement", disagree) == z3.unsat:
            return finish(Status.EQUIVALENT_WITHIN_DOMAIN)
    except _Inconclusive as exc:
        return finish(Status.UNKNOWN, str(exc), timed_out=exc.timed_out)
    except (UnsupportedExpression, z3.Z3Exception) as exc:
        return finish(Status.UNSUPPORTED, str(exc))

    try:
        model = solver.model()
    except z3.Z3Exception as exc:
        raise VerificationError(ids, "SAT disagreement did not provide a model") from exc
    return finish(Status.DIVERGENT, witness=_replay(spec, ids, compiler.inputs, a, b, model))


def compare_pairs(
    spec: Specification, *, timeout_ms: int = _DEFAULT_TIMEOUT_MS, max_pairs: int = _PAIR_LIMIT,
    simplify: bool = False,
) -> tuple[PairResult, ...]:
    """Attempt up to max_pairs comparisons; label unattempted pairs UNKNOWN."""
    _validate_timeout(timeout_ms)
    if type(max_pairs) is not int or not 0 <= max_pairs <= _PAIR_LIMIT:
        raise ValueError(f"max_pairs must be an integer between 0 and {_PAIR_LIMIT}")
    pairs = combinations((item.id for item in spec.interpretations), 2)
    scope_id = _comparison_scope_id(spec)
    return tuple(
        (compare_pair(spec, *ids, timeout_ms=timeout_ms, simplify=True) if simplify
         else compare_pair(spec, *ids, timeout_ms=timeout_ms)) if i < max_pairs else
        PairResult(
            Status.UNKNOWN, ids, spec.domains, spec.observables, 0, "pair comparison budget exhausted",
            scope_id=scope_id,
        )
        for i, ids in enumerate(pairs)
    )
