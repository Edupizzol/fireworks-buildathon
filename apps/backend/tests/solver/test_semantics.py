from fractions import Fraction
from itertools import product
from math import ceil, floor, trunc

import pytest
import z3

from counterspec_backend.engine import EvaluationError, Value, evaluate
from counterspec_backend.solver import Status, compare_pair
from counterspec_backend.solver._compile import Compiler
from counterspec_contracts import EXPR_NODE_TYPES, MAX_SAFE_INT as M, RefExpr, validate_spec

from test_pairs import load

INT = {"kind": "int", "unit": "pulse"}
BOOL = {"kind": "bool"}
X = {"type": "var", "name": "x"}
FLAG = {"type": "var", "name": "flag"}


def decimal(scale):
    return {"kind": "decimal", "unit": "pulse", "scale": scale}


def const(value, decl=INT):
    return {"type": "const", **decl, "value": value}


def binary(op, left, right):
    return {"type": op, "left": left, "right": right}


def ite(condition, yes, no):
    return {"type": "ite", "condition": condition, "then_expr": yes, "else_expr": no}


def ref(name):
    return {"type": "ref", "id": name}


def spec_for(left, right, *, inp=INT, out=INT, bounds=(-50, 50), definitions=(), extra=None):
    outputs = {"result": out}
    results = [{"result": candidate} for candidate in (left, right)]
    if extra is not None:
        outputs["unobserved"] = INT
        results[0]["unobserved"], results[1]["unobserved"] = extra, const(0)
    return validate_spec({
        "csl_version": "csl/1", "source": "Synthetic operator test.",
        "assumptions": [], "source_evidence": [], "ambiguities": [],
        "inputs": {"x": inp, "flag": BOOL},
        "domains": {"x": {"min": bounds[0], "max": bounds[1]}, "flag": {}},
        "outputs": outputs, "observables": ["result"],
        "definitions": [{"id": name, "expr": expr} for name, expr in definitions],
        "interpretations": [{"id": i, "decisions": {}, "results": r} for i, r in zip(("A", "B"), results)],
    })


def ground(compiler, expression, assignment):
    ctx = compiler.ctx
    pairs = [(compiler.inputs[k].value, z3.BoolVal(v, ctx) if type(v) is bool else z3.IntVal(v, ctx))
             for k, v in assignment.items()]
    return z3.simplify(z3.substitute(expression, *pairs))


def value_at(compiler, term, assignment):
    assert z3.is_true(ground(compiler, term.safe, assignment))
    value = ground(compiler, term.value, assignment)
    kind, unit, scale = term.metadata
    if kind == "bool":
        assert z3.is_true(value) or z3.is_false(value)
        raw = z3.is_true(value)
    else:
        raw = value.as_long()
    return Value(kind, raw, unit, scale)


def test_all_nodes_and_small_domain_exhaustive():
    data = load("all_nodes")
    data["domains"]["amount"] = {"min": 68, "max": 72}
    data["domains"]["rate"] = {"min": 68, "max": 72}
    spec = validate_spec(data)
    compiler = Compiler(spec, z3.Context())
    vector = compiler.outputs(spec.interpretations[0])
    seen = set()
    for amount, rate, flag in product(range(68, 73), range(68, 73), (False, True)):
        inputs = dict(amount=amount, rate=rate, flag=flag)
        concrete = evaluate(spec, "A", inputs)
        assert {name: value_at(compiler, term, inputs) for name, term in vector.items()} == concrete.outputs
        seen.update(step.op for step in concrete.trace)
    inputs = dict(amount=70, rate=70, flag=True)
    # Demand the fixture definitions directly too: short-circuiting hides
    # several operators at the original output roots.
    for definition in spec.definitions:
        expr = ref(definition.id)
        term = compiler.visit(RefExpr(**expr))
        kind, unit, scale = term.metadata
        decl = {k: v for k, v in dict(kind=kind, unit=unit, scale=scale).items() if v is not None}
        projected = validate_spec(dict(data, outputs={"projected": decl}, observables=["projected"],
                                      interpretations=[{"id": "A", "decisions": {}, "results": {"projected": expr}}]))
        replay = evaluate(projected, "A", inputs)
        assert value_at(compiler, term, inputs) == replay.outputs["projected"]
        seen.update(step.op for step in replay.trace)
    assert seen == set(EXPR_NODE_TYPES)


def half_away(value):
    magnitude = floor(abs(value) + Fraction(1, 2))
    return -magnitude if value < 0 else magnitude


REFERENCES = {"FLOOR": floor, "CEIL": ceil, "TRUNCATE": trunc, "HALF_EVEN": round, "HALF_UP": half_away}


@pytest.mark.parametrize("mode,reference", REFERENCES.items())
@pytest.mark.parametrize("operation,src,dst,d", [
    ("round", 0, 0, 10), ("div_const", 0, 0, 2), ("div_const", 2, 1, 2),
    ("div_const", 3, 1, 1), ("div_const", 1, 3, 9),
])
def test_signed_single_rounding_exhaustive(mode, reference, operation, src, dst, d):
    expr = {"type": operation, "arg": X, "mode": mode}
    expr.update({"step": d} if operation == "round" else {"divisor": d, "target_scale": dst})
    inp, out = decimal(src) if src else INT, decimal(dst) if dst else INT
    spec = spec_for(expr, const(0, out), inp=inp, out=out, bounds=(-150, 150))
    compiler = Compiler(spec, z3.Context())
    term = compiler.outputs(spec.interpretations[0])["result"]
    for x in range(-150, 151):
        inputs = dict(x=x, flag=False)
        expected = d * reference(Fraction(x, d)) if operation == "round" else reference(Fraction(x * 10**dst, d * 10**src))
        symbolic = value_at(compiler, term, inputs)
        assert symbolic == evaluate(spec, "A", inputs).outputs["result"]
        assert symbolic.value == expected


def test_structurally_distinct_equivalent_and_unused_inputs():
    inverse = {"type": "neg", "arg": X}
    spec = spec_for(binary("sub", const(0), X), inverse, bounds=(-M, M), extra=const(123))
    assert compare_pair(spec, "A", "B").status is Status.EQUIVALENT_WITHIN_DOMAIN
    divergent = spec_for(const(1), const(0), bounds=(7, 9))
    result = compare_pair(divergent, "A", "B")
    assert result.status is Status.DIVERGENT
    assert type(result.counterexample.inputs["flag"]) is bool
    assert result.counterexample.inputs["x"] in range(7, 10)


OVER = binary("add", const(M), const(1))
UNDER = binary("sub", const(-M), const(1))
ZERO = const(0)
BAD_CONDITION = binary("gt", OVER, ZERO)


@pytest.mark.parametrize("expr,baseline,safe", [
    (ite(const(False, BOOL), OVER, ZERO), ZERO, True),
    (ite(const(True, BOOL), ZERO, UNDER), ZERO, True),
    (ite(BAD_CONDITION, ZERO, ZERO), ZERO, False),
    (binary("sub", OVER, const(1)), const(M), False),
    (binary("add", UNDER, const(1)), const(-M), False),
    ({"type": "ceil", "arg": const(M), "step": 2}, const(M), False),
    ({"type": "floor", "arg": const(-M), "step": 2}, const(-M), False),
])
def test_numeric_safety(expr, baseline, safe):
    spec = spec_for(expr, baseline)
    result = compare_pair(spec, "A", "B")
    assert result.status is (Status.EQUIVALENT_WITHIN_DOMAIN if safe else Status.UNSAFE_EVALUATION)
    assert result.counterexample is None
    if not safe:
        with pytest.raises(EvaluationError, match="out_of_safe_integer_range"):
            evaluate(spec, "A", dict(x=0, flag=False))


@pytest.mark.parametrize("op,lhs,safe", [
    ("and", False, True), ("and", True, False), ("or", True, True), ("or", False, False),
    ("implies", False, False), ("xor", False, False),
])
def test_boolean_safety(op, lhs, safe):
    spec = spec_for(binary(op, const(lhs, BOOL), BAD_CONDITION), const(lhs, BOOL), out=BOOL)
    assert compare_pair(spec, "A", "B").status is (Status.EQUIVALENT_WITHIN_DOMAIN if safe else Status.UNSAFE_EVALUATION)


def test_shared_definitions_and_nonobservable_safety():
    guarded = ite(FLAG, OVER, ZERO)
    spec = spec_for(ite(FLAG, ZERO, ref("shared")), ZERO,
                    definitions=[("unused", UNDER), ("shared", guarded)])
    assert compare_pair(spec, "A", "B").status is Status.EQUIVALENT_WITHIN_DOMAIN
    # The first ref is safe (flag=false); the second path demands it at
    # flag=true. Check a second output and a different interpretation too.
    for variant in (
        spec_for(ite(FLAG, ZERO, ref("shared")), ite(FLAG, ref("shared"), ZERO),
                 definitions=[("shared", guarded)]),
        spec_for(ite(FLAG, ZERO, ref("shared")), ZERO, extra=ite(FLAG, ref("shared"), ZERO),
                 definitions=[("shared", guarded)]),
    ):
        assert compare_pair(variant, "A", "B").status is Status.UNSAFE_EVALUATION


def test_internal_rational_components_are_not_ast_results():
    expr = {"type": "div_const", "arg": X, "divisor": 100_000, "target_scale": 6, "mode": "HALF_EVEN"}
    spec = spec_for(expr, const(M, decimal(6)), inp=decimal(1), out=decimal(6), bounds=(M, M))
    assert compare_pair(spec, "A", "B").status is Status.EQUIVALENT_WITHIN_DOMAIN
    overflow = spec_for(dict(expr, divisor=1), const(0, decimal(6)), inp=decimal(1), out=decimal(6), bounds=(M, M))
    assert compare_pair(overflow, "A", "B").status is Status.UNSAFE_EVALUATION


def test_overflow_is_not_filtered_out_to_report_a_safe_disagreement():
    check_x = binary("eq", X, const(1))
    spec = spec_for(ite(check_x, OVER, const(1)), ZERO, bounds=(0, 1))
    assert evaluate(spec, "A", dict(x=0, flag=False)).outputs["result"].value == 1
    with pytest.raises(EvaluationError, match="out_of_safe_integer_range"):
        evaluate(spec, "A", dict(x=1, flag=False))
    result = compare_pair(spec, "A", "B")
    assert result.status is Status.UNSAFE_EVALUATION
    assert result.counterexample is None
