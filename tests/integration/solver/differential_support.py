"""Shared helpers for CS-17 differential testing.

The suite triangulates three independent observations for bounded CSL v1
programs:

1. Concrete execution through ``counterspec_backend.engine`` (CS-03).
2. Symbolic lowering through ``counterspec_backend.solver._compile`` (CS-05).
3. Exhaustive enumeration of every legal input in a small finite domain.

Every discovered symbolic witness is replayed independently through CS-03.
``UNKNOWN`` solver outcomes are returned to the caller so they can be counted
separately and are never treated as agreement.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations, product
from types import MappingProxyType

import z3

from counterspec_backend.engine import EvaluationError, EvaluationResult, Value, evaluate
from counterspec_backend.interpretations._typing import check_types
from counterspec_backend.solver import PairResult, Status, VerificationError, compare_pairs
from counterspec_backend.solver._compile import Compiler, Term
from counterspec_contracts import Specification, iter_expr_nodes, validate_spec

INT_UNIT = "tick"
DEC_UNIT = "tick"
INT_DECL: dict[str, object] = {"kind": "int", "unit": INT_UNIT}
BOOL_DECL: dict[str, object] = {"kind": "bool"}
InputKey = tuple[tuple[str, int | bool], ...]


def dec_decl(scale: int) -> dict[str, object]:
    return {"kind": "decimal", "unit": DEC_UNIT, "scale": scale}


def const(value: int, decl: Mapping[str, object] = INT_DECL) -> dict[str, object]:
    return {"type": "const", **decl, "value": value}


def const_bool(value: bool) -> dict[str, object]:
    return {"type": "const", "kind": "bool", "value": value}


def var(name: str) -> dict[str, object]:
    return {"type": "var", "name": name}


def ref(name: str) -> dict[str, object]:
    return {"type": "ref", "id": name}


def unary(op: str, arg: Mapping[str, object]) -> dict[str, object]:
    return {"type": op, "arg": arg}


def neg(arg: Mapping[str, object]) -> dict[str, object]:
    return unary("neg", arg)


def abs_(arg: Mapping[str, object]) -> dict[str, object]:
    return unary("abs", arg)


def not_(arg: Mapping[str, object]) -> dict[str, object]:
    return unary("not", arg)


def mul_const(arg: Mapping[str, object], factor: int) -> dict[str, object]:
    return {"type": "mul_const", "arg": arg, "factor": factor}


def div_const(arg: Mapping[str, object], divisor: int, target_scale: int, mode: str) -> dict[str, object]:
    return {
        "type": "div_const", "arg": arg, "divisor": divisor,
        "target_scale": target_scale, "mode": mode,
    }


def round_(arg: Mapping[str, object], step: int, mode: str) -> dict[str, object]:
    return {"type": "round", "arg": arg, "step": step, "mode": mode}


def floor_(arg: Mapping[str, object], step: int) -> dict[str, object]:
    return {"type": "floor", "arg": arg, "step": step}


def ceil_(arg: Mapping[str, object], step: int) -> dict[str, object]:
    return {"type": "ceil", "arg": arg, "step": step}


def binary(op: str, left: Mapping[str, object], right: Mapping[str, object]) -> dict[str, object]:
    return {"type": op, "left": left, "right": right}


def ite(
    condition: Mapping[str, object], then_expr: Mapping[str, object], else_expr: Mapping[str, object],
) -> dict[str, object]:
    return {
        "type": "ite", "condition": condition,
        "then_expr": then_expr, "else_expr": else_expr,
    }


def make_spec(
    *,
    inputs: Mapping[str, Mapping[str, object]],
    domains: Mapping[str, Mapping[str, int]],
    outputs: Mapping[str, Mapping[str, object]],
    observables: Sequence[str],
    results: Sequence[tuple[str, Mapping[str, object]]],
    definitions: Sequence[tuple[str, Mapping[str, object]]] = (),
    source: str = "Synthetic CS-17 differential specification.",
) -> Specification:
    """Build, structurally validate, and type-check a CSL v1 specification."""
    spec = validate_spec({
        "csl_version": "csl/1",
        "source": source,
        "inputs": dict(inputs),
        "domains": dict(domains),
        "outputs": dict(outputs),
        "observables": list(observables),
        "assumptions": [],
        "source_evidence": [],
        "definitions": [{"id": name, "expr": expr} for name, expr in definitions],
        "ambiguities": [],
        "interpretations": [
            {"id": name, "decisions": {}, "results": dict(result)}
            for name, result in results
        ],
    })
    issues = check_types(spec)
    if issues:
        raise AssertionError(f"generated specification is not well-typed: {issues}")
    return spec


def pair_spec(
    left: Mapping[str, object],
    right: Mapping[str, object],
    *,
    inputs: Mapping[str, Mapping[str, object]],
    domains: Mapping[str, Mapping[str, int]],
    output: Mapping[str, object],
    definitions: Sequence[tuple[str, Mapping[str, object]]] = (),
) -> Specification:
    return make_spec(
        inputs=inputs,
        domains=domains,
        outputs={"result": output},
        observables=["result"],
        results=[("A", {"result": left}), ("B", {"result": right})],
        definitions=definitions,
    )


def input_key(inputs: Mapping[str, int | bool]) -> InputKey:
    return tuple(sorted((name, value) for name, value in inputs.items()))


def enumerate_inputs(
    spec: Specification, *, max_domain_size: int = 2_000,
) -> tuple[dict[str, int | bool], ...]:
    """Enumerate every legal input assignment in a small bounded domain."""
    names = sorted(spec.inputs)
    axes: list[tuple[int | bool, ...]] = []
    total = 1
    for name in names:
        decl = spec.inputs[name]
        if decl.kind == "bool":
            axis: tuple[int | bool, ...] = (False, True)
        else:
            domain = spec.domains[name]
            if domain.min is None or domain.max is None:
                raise AssertionError(f"numeric input {name} has no domain bounds")
            axis = tuple(range(domain.min, domain.max + 1))
        total *= len(axis)
        axes.append(axis)
    if total > max_domain_size:
        raise AssertionError(f"domain size {total} exceeds bounded exhaustive limit {max_domain_size}")
    return tuple(dict(zip(names, combination, strict=True)) for combination in product(*axes))


@dataclass(frozen=True, slots=True)
class SymbolicOutcome:
    safe: bool
    values: Mapping[str, Value] | None


class SymbolicModel:
    """Compile one validated spec once and evaluate its Z3 terms at concrete inputs."""

    def __init__(self, spec: Specification):
        self.spec = spec
        self.ctx = z3.Context()
        self.compiler = Compiler(spec, self.ctx)
        self._terms: dict[str, Mapping[str, Term]] = {}

    def terms(self, interpretation_id: str) -> Mapping[str, Term]:
        if interpretation_id not in self._terms:
            interpretation = next(item for item in self.spec.interpretations if item.id == interpretation_id)
            self._terms[interpretation_id] = self.compiler.outputs(interpretation)
        return self._terms[interpretation_id]

    def _substitute(self, expression: z3.ExprRef, inputs: Mapping[str, int | bool]) -> z3.ExprRef:
        pairs = []
        for name in sorted(self.spec.inputs):
            value = inputs[name]
            literal = z3.BoolVal(value, self.ctx) if type(value) is bool else z3.IntVal(value, self.ctx)
            pairs.append((self.compiler.inputs[name].value, literal))
        return z3.simplify(z3.substitute(expression, *pairs))

    def evaluate(self, interpretation_id: str, inputs: Mapping[str, int | bool]) -> SymbolicOutcome:
        terms = self.terms(interpretation_id)
        domain = self._substitute(self.compiler.domain, inputs)
        if not z3.is_true(domain):
            raise AssertionError(f"enumerated input {inputs} violates the compiled domain: {domain}")
        safety_expr = z3.And(*(term.safe for term in terms.values()))
        safety = self._substitute(safety_expr, inputs)
        if z3.is_false(safety):
            return SymbolicOutcome(False, None)
        if not z3.is_true(safety):
            raise AssertionError(f"symbolic safety did not simplify to a Boolean constant: {safety}")
        values: dict[str, Value] = {}
        for name, term in sorted(terms.items()):
            raw = self._substitute(term.value, inputs)
            kind, unit, scale = term.metadata
            if kind == "bool":
                if z3.is_true(raw):
                    value: int | bool = True
                elif z3.is_false(raw):
                    value = False
                else:
                    raise AssertionError(f"symbolic boolean {name} did not simplify: {raw}")
            else:
                if not z3.is_int_value(raw):
                    raise AssertionError(f"symbolic integer {name} did not simplify: {raw}")
                value = raw.as_long()
            values[name] = Value(kind, value, unit, scale)
        return SymbolicOutcome(True, MappingProxyType(values))


@dataclass(frozen=True, slots=True)
class ExhaustiveResult:
    spec: Specification
    domain_size: int
    safe_inputs: int
    unsafe_inputs: tuple[Mapping[str, int | bool], ...]
    symbolic_checks: int
    disagreements: Mapping[tuple[str, str], frozenset[InputKey]]
    input_by_key: Mapping[InputKey, Mapping[str, int | bool]]
    concrete_outputs: Mapping[InputKey, Mapping[str, Mapping[str, Value]]]


def analyze_exhaustively(spec: Specification, *, max_domain_size: int = 2_000) -> ExhaustiveResult:
    """Compare CS-03 and CS-05 on every input and compute disagreement sets."""
    assignments = enumerate_inputs(spec, max_domain_size=max_domain_size)
    ids = tuple(item.id for item in spec.interpretations)
    pair_keys = tuple(tuple(sorted(pair)) for pair in combinations(ids, 2))
    disagreements: dict[tuple[str, str], set[InputKey]] = {pair: set() for pair in pair_keys}
    symbolic = SymbolicModel(spec)
    unsafe: list[Mapping[str, int | bool]] = []
    safe_count = 0
    symbolic_checks = 0
    input_by_key: dict[InputKey, Mapping[str, int | bool]] = {}
    concrete_outputs: dict[InputKey, Mapping[str, Mapping[str, Value]]] = {}

    for inputs in assignments:
        key = input_key(inputs)
        input_by_key[key] = inputs
        outputs_by_id: dict[str, Mapping[str, Value] | None] = {}
        for interpretation_id in ids:
            try:
                result = evaluate(spec, interpretation_id, inputs)
            except EvaluationError as exc:
                if exc.issue.code.value != "out_of_safe_integer_range":
                    raise AssertionError(
                        f"unexpected CS-03 failure {exc.issue.code.value} at {exc.issue.path} for {inputs}"
                    ) from exc
                outputs_by_id[interpretation_id] = None
            else:
                outputs_by_id[interpretation_id] = result.outputs

        for interpretation_id in ids:
            outcome = symbolic.evaluate(interpretation_id, inputs)
            symbolic_checks += 1
            concrete = outputs_by_id[interpretation_id]
            if concrete is None:
                if outcome.safe:
                    raise AssertionError(
                        f"CS-03 overflowed but CS-05 marked safe: {interpretation_id} at {inputs}"
                    )
            else:
                if not outcome.safe:
                    raise AssertionError(
                        f"CS-03 succeeded but CS-05 marked unsafe: {interpretation_id} at {inputs}"
                    )
                assert outcome.values is not None
                if dict(outcome.values) != dict(concrete):
                    raise AssertionError(
                        f"symbolic/concrete mismatch for {interpretation_id} at {inputs}: "
                        f"{dict(outcome.values)} != {dict(concrete)}"
                    )

        if any(outputs is None for outputs in outputs_by_id.values()):
            unsafe.append(inputs)
            continue
        safe_count += 1
        concrete = {iid: outputs for iid, outputs in outputs_by_id.items() if outputs is not None}
        concrete_outputs[key] = MappingProxyType(concrete)
        for pair in pair_keys:
            left, right = pair
            a, b = concrete[left], concrete[right]
            if any(a[name] != b[name] for name in spec.observables):
                disagreements[pair].add(key)

    return ExhaustiveResult(
        spec=spec,
        domain_size=len(assignments),
        safe_inputs=safe_count,
        unsafe_inputs=tuple(unsafe),
        symbolic_checks=symbolic_checks,
        disagreements=MappingProxyType({pair: frozenset(keys) for pair, keys in disagreements.items()}),
        input_by_key=MappingProxyType(input_by_key),
        concrete_outputs=MappingProxyType(concrete_outputs),
    )


@dataclass(frozen=True, slots=True)
class ReplayResult:
    evaluations: tuple[EvaluationResult, EvaluationResult]
    differing_observables: tuple[str, ...]


def independent_replay(
    spec: Specification, left: str, right: str, inputs: Mapping[str, int | bool],
) -> ReplayResult:
    """Replay a symbolic witness through CS-03 and validate the input shape and bounds."""
    if set(inputs) != set(spec.inputs):
        raise AssertionError(f"witness inputs {sorted(inputs)} do not match {sorted(spec.inputs)}")
    for name, decl in spec.inputs.items():
        raw = inputs[name]
        if decl.kind == "bool":
            if type(raw) is not bool:
                raise AssertionError(f"witness input {name} is not a bool: {raw!r}")
        else:
            if type(raw) is not int:
                raise AssertionError(f"witness input {name} is not an int: {raw!r}")
            domain = spec.domains[name]
            if domain.min is None or domain.max is None or not domain.min <= raw <= domain.max:
                raise AssertionError(f"witness input {name}={raw} is outside its inclusive domain")
    a = evaluate(spec, left, inputs)
    b = evaluate(spec, right, inputs)
    differing = tuple(name for name in spec.observables if a.outputs[name] != b.outputs[name])
    if not differing:
        raise AssertionError(f"independent replay did not differ for {left}/{right} at {dict(inputs)}")
    return ReplayResult((a, b), differing)


def expected_status(exhaustive: ExhaustiveResult, pair: tuple[str, str]) -> Status:
    pair_key = tuple(sorted(pair))
    if exhaustive.unsafe_inputs:
        return Status.UNSAFE_EVALUATION
    if exhaustive.disagreements[pair_key]:
        return Status.DIVERGENT
    return Status.EQUIVALENT_WITHIN_DOMAIN


def check_pair_result(exhaustive: ExhaustiveResult, result: PairResult) -> None:
    """Fail on any contradiction; leave UNKNOWN for separate accounting."""
    spec = exhaustive.spec
    left, right = result.interpretation_ids
    pair_key = tuple(sorted((left, right)))
    if result.status is Status.UNKNOWN:
        return
    expected = expected_status(exhaustive, pair_key)
    if result.status is not expected:
        raise AssertionError(
            f"CS-05 status {result.status} contradicts exhaustive oracle {expected} "
            f"for {result.interpretation_ids}: reason={result.reason}"
        )
    if result.domains != spec.domains:
        raise AssertionError("comparison domains differ from the specification")
    if result.observables != spec.observables:
        raise AssertionError("comparison observables differ from the specification")
    if result.status is Status.UNSAFE_EVALUATION:
        if result.counterexample is not None:
            raise AssertionError("UNSAFE_EVALUATION must not carry a witness")
        if not exhaustive.unsafe_inputs:
            raise AssertionError("UNSAFE_EVALUATION without any concrete overflow input")
        return
    if result.status is Status.EQUIVALENT_WITHIN_DOMAIN:
        if result.counterexample is not None:
            raise AssertionError("EQUIVALENT_WITHIN_DOMAIN must not carry a witness")
        if exhaustive.disagreements[pair_key]:
            raise AssertionError("EQUIVALENT_WITHIN_DOMAIN contradicts a nonempty exhaustive disagreement set")
        return
    if result.status is Status.DIVERGENT:
        witness = result.counterexample
        if witness is None:
            raise AssertionError("DIVERGENT must carry a witness")
        witness_key = input_key(witness.inputs)
        if witness_key not in exhaustive.disagreements[pair_key]:
            raise AssertionError(
                f"witness {dict(witness.inputs)} is not in the exhaustive disagreement set for {pair_key}"
            )
        replay = independent_replay(spec, left, right, witness.inputs)
        if (replay.evaluations[0] != witness.evaluations[0]
                or replay.evaluations[1] != witness.evaluations[1]):
            raise AssertionError("independent CS-03 replay differs from the solver witness evaluations")
        if replay.differing_observables != witness.differing_observables:
            raise AssertionError("independent replay differing observables differ from the witness")
        expected_differing = tuple(
            name for name in spec.observables
            if exhaustive.concrete_outputs[witness_key][left][name]
            != exhaustive.concrete_outputs[witness_key][right][name]
        )
        if witness.differing_observables != expected_differing:
            raise AssertionError("witness differing_observables do not match exhaustive concrete outputs")
        symbolic = SymbolicModel(spec)
        for interpretation_id, evaluation in zip((left, right), replay.evaluations, strict=True):
            outcome = symbolic.evaluate(interpretation_id, witness.inputs)
            if not outcome.safe or outcome.values is None:
                raise AssertionError("symbolic evaluation is unsafe at a verified witness")
            if dict(outcome.values) != dict(evaluation.outputs):
                raise AssertionError("symbolic outputs differ from concrete replay at the witness")
        return
    raise AssertionError(
        f"unexpected CS-05 status {result.status} for {result.interpretation_ids}: {result.reason}"
    )


def verify_spec(
    spec: Specification, *, timeout_ms: int = 2_000,
) -> tuple[ExhaustiveResult, tuple[PairResult, ...]]:
    """Run exhaustive triangulation and every CS-05 pair comparison."""
    exhaustive = analyze_exhaustively(spec)
    try:
        results = compare_pairs(spec, timeout_ms=timeout_ms)
    except VerificationError as exc:
        raise AssertionError(f"CS-05 replay failure is a semantic contradiction: {exc}") from exc
    for result in results:
        check_pair_result(exhaustive, result)
    return exhaustive, results


def unknown_results(results: Iterable[PairResult]) -> tuple[PairResult, ...]:
    return tuple(result for result in results if result.status is Status.UNKNOWN)


def expression_coverage(specs: Iterable[Specification]) -> tuple[frozenset[str], frozenset[str]]:
    """Collect exercised operator types and explicit rounding modes."""
    operators: set[str] = set()
    modes: set[str] = set()
    for spec in specs:
        roots = [definition.expr for definition in spec.definitions]
        for interpretation in spec.interpretations:
            roots.extend(interpretation.results.values())
        for root in roots:
            for node, _ in iter_expr_nodes(root, ""):
                operators.add(node.type)
                if node.type in {"round", "div_const"}:
                    modes.add(node.mode)
    return frozenset(operators), frozenset(modes)


@dataclass(frozen=True, slots=True)
class SuiteMetrics:
    programs: int
    pairs: int
    inputs_enumerated: int
    symbolic_checks: int
    divergent: int
    equivalent: int
    unsafe: int
    unknown: int
    witness_replays: int


def summarize(observations: Iterable[tuple[ExhaustiveResult, tuple[PairResult, ...]]]) -> SuiteMetrics:
    programs = pairs = inputs = checks = divergent = equivalent = unsafe = unknown = replays = 0
    for exhaustive, results in observations:
        programs += 1
        inputs += exhaustive.domain_size
        checks += exhaustive.symbolic_checks
        for result in results:
            pairs += 1
            if result.status is Status.DIVERGENT:
                divergent += 1
                replays += 1
            elif result.status is Status.EQUIVALENT_WITHIN_DOMAIN:
                equivalent += 1
            elif result.status is Status.UNSAFE_EVALUATION:
                unsafe += 1
            elif result.status is Status.UNKNOWN:
                unknown += 1
    return SuiteMetrics(programs, pairs, inputs, checks, divergent, equivalent, unsafe, unknown, replays)
