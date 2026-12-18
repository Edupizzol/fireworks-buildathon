"""Independent exact-arithmetic and execution-order regressions."""

import json
from decimal import Decimal, localcontext
from fractions import Fraction
from math import ceil, floor, trunc
from types import MappingProxyType, SimpleNamespace

import pytest
from hypothesis import given, settings, strategies as st

from counterspec_backend.engine import EvaluationError, Value, evaluate
from counterspec_contracts import (
    MAX_EXPR_DEPTH, MAX_EXPR_NODES, MAX_SAFE_INT, ROUNDING_MODES,
    ContractValidationError, validate_spec,
)


M = MAX_SAFE_INT
ROOT = "/interpretations/0/results/result"
BOOL = {"kind": "bool"}
INT = {"kind": "int", "unit": "pulse"}
VAR = {"type": "var", "name": "x"}


def decimal(scale):
    return {"kind": "decimal", "unit": "pulse", "scale": scale}


def const(value, decl=INT):
    return {"type": "const", **decl, "value": value}


def binary(op, left, right):
    return {"type": op, "left": left, "right": right}


def ite(condition, then_expr, else_expr):
    return {"type": "ite", "condition": condition, "then_expr": then_expr, "else_expr": else_expr}


def ref(name):
    return {"type": "ref", "id": name}


def document(expr, output=INT, *, inputs=None, domains=None, definitions=()):
    if inputs is None:
        inputs, domains = {"x": INT}, {"x": {"min": -M, "max": M}}
    return {
        "csl_version": "csl/1", "source": "Synthetic pulse monitor", "inputs": inputs,
        "domains": domains, "outputs": {"result": output}, "observables": ["result"],
        "assumptions": [], "source_evidence": [], "definitions": list(definitions), "ambiguities": [],
        "interpretations": [{"id": "test", "decisions": {}, "results": {"result": expr}}],
    }


def run(expr, x=0, output=INT, **kwargs):
    return evaluate(validate_spec(document(expr, output, **kwargs)), "test", {"x": x})


def assert_failure(spec, inputs, code, path, interpretation="test"):
    with pytest.raises(EvaluationError) as captured:
        evaluate(spec, interpretation, inputs)
    issue = captured.value.issue
    assert (issue.code.value, issue.path) == (code, path)
    assert captured.value.to_payload() == {"error": "evaluation_failed", "issues": [issue.to_json()]}
    return captured.value.to_payload()


def nearest_away(value):
    magnitude = floor(abs(value) + Fraction(1, 2))
    return -magnitude if value < 0 else magnitude


REFERENCES = {"FLOOR": floor, "CEIL": ceil, "TRUNCATE": trunc, "HALF_EVEN": round,
              "HALF_UP": nearest_away}


@pytest.mark.parametrize("mode", ROUNDING_MODES)
@pytest.mark.parametrize("ticks", [-25, -15, -5, -1, 0, 1, 5, 15, 25, 30])
def test_signed_rounding_and_parity(mode, ticks):
    expr = {"type": "round", "arg": VAR, "mode": mode, "step": 10}
    assert run(expr, ticks).outputs["result"] == Value("int", 10 * REFERENCES[mode](Fraction(ticks, 10)), "pulse")
    if mode in ("FLOOR", "CEIL"):
        del expr["mode"]
        expr["type"] = mode.lower()
        assert run(expr, ticks).outputs["result"].value == 10 * REFERENCES[mode](Fraction(ticks, 10))


@settings(max_examples=80, derandomize=True)
@given(n=st.integers(-10**10, 10**10), step=st.integers(1, 10**8))
def test_quantization_against_fraction(n, step):
    for mode, reference in REFERENCES.items():
        result = run({"type": "round", "arg": VAR, "mode": mode, "step": step}, n)
        assert result.outputs["result"].value == step * reference(Fraction(n, step))


def division(n, source, target, divisor, mode):
    expr = {"type": "div_const", "arg": VAR, "target_scale": target, "divisor": divisor, "mode": mode}
    return run(expr, n, decimal(target) if target else INT,
               inputs={"x": decimal(source) if source else INT}, domains={"x": {"min": -M, "max": M}})


@settings(max_examples=120, derandomize=True)
@given(n=st.integers(-10**9, 10**9), source=st.integers(1, 6), target=st.integers(1, 6),
       divisor=st.integers(1, 10**7))
def test_decimal_division_against_fraction(n, source, target, divisor):
    exact = Fraction(n, 10**source) / divisor * 10**target
    for mode, reference in REFERENCES.items():
        result = division(n, source, target, divisor, mode)
        assert result.outputs["result"] == Value("decimal", reference(exact), "pulse", target)


@pytest.mark.parametrize("n,source,target,divisor,mode,expected", [
    (29, 2, 1, 2, "HALF_UP", 1),       # 1.45 target ticks; rounding 14.5 source ticks first yields 2.
    (-29, 2, 1, 2, "HALF_UP", -1),
    (149, 3, 1, 1, "HALF_UP", 1),      # Skipping the intermediate scale-2 rounding is essential.
    (15, 2, 1, 1, "HALF_UP", 2),
    (25, 2, 1, 1, "HALF_EVEN", 2),
    (-25, 2, 1, 1, "HALF_EVEN", -2),
    (-35, 2, 1, 1, "HALF_EVEN", -4),
    (-29, 2, 1, 2, "FLOOR", -2),
    (-29, 2, 1, 2, "CEIL", -1),
    (-29, 2, 1, 2, "TRUNCATE", -1),
    (125, 2, 4, 5, "HALF_EVEN", 2500),  # Exact, increasing precision.
    (5, 0, 0, 2, "HALF_UP", 3),
    (0, 6, 1, M, "FLOOR", 0),            # Internal denominator exceeds M.
    (M, 1, 6, 100000, "HALF_EVEN", M),    # Internal numerator exceeds M.
    (-M, 1, 6, 100000, "HALF_EVEN", -M),
])
def test_division_regressions(n, source, target, divisor, mode, expected):
    with localcontext() as ctx:
        ctx.prec = 1
        assert division(n, source, target, divisor, mode).outputs["result"].value == expected


@pytest.mark.parametrize("inputs,code,path", [
    ({}, "missing_field", "/inputs/flag"),
    ({"flag": True}, "missing_field", "/inputs/x"),
    ({"x": 100, "flag": True, "z": 1, "a/b~": 2}, "unknown_field", "/inputs/a~1b~0"),
    ({"x": 100, "flag": 1}, "invalid_type", "/inputs/flag"),
    ({"x": True, "flag": False}, "invalid_type", "/inputs/x"),
    ({"x": 1.0, "flag": False}, "invalid_type", "/inputs/x"),
    ({"x": "100", "flag": False}, "invalid_type", "/inputs/x"),
    ({"x": "1.00", "flag": False}, "invalid_type", "/inputs/x"),
    ({"x": Decimal("1.00"), "flag": False}, "invalid_type", "/inputs/x"),
    ({"x": {"value": 100, "scale": 2}, "flag": False}, "invalid_type", "/inputs/x"),
    ({"x": None, "flag": False}, "invalid_type", "/inputs/x"),
    ({"x": 101, "flag": False}, "invalid_domain", "/inputs/x"),
    ({"x": -1, "flag": False}, "invalid_domain", "/inputs/x"),
    ({"x": M + 1, "flag": False}, "out_of_safe_integer_range", "/inputs/x"),
    ({"x": 100, "flag": True, 4: 0}, "invalid_type", "/inputs"),
    ([], "invalid_type", "/inputs"),
])
def test_rejects_inputs_even_when_unused(inputs, code, path):
    spec = validate_spec(document(const(0), inputs={"x": decimal(2), "flag": BOOL},
                                  domains={"x": {"min": 0, "max": 100}, "flag": {}}))
    assert_failure(spec, inputs, code, path)


def test_closed_domain_and_invalid_interpretation():
    spec = validate_spec(document(VAR, domains={"x": {"min": -1, "max": 1}}))
    for n in (-1, 1):
        assert evaluate(spec, "test", {"x": n}).outputs["result"].value == n
    for invalid in ("Test", "missing", None, []):
        assert_failure(spec, {"x": 0}, "invalid_interpretation", "/interpretations", invalid)
    assert_failure({}, {"x": 0}, "invalid_type", "")


OVERFLOW = binary("add", const(M), const(1))
OVERFLOW_BOOL = binary("gt", OVERFLOW, const(0))


def test_lazy_nested_branches_definitions_and_error_order():
    small = binary("gt", VAR, const(0))
    expr = ite(small, ite(small, ref("unsafe"), const(1)), const(2))
    spec = validate_spec(document(expr, definitions=[{"id": "unsafe", "expr": OVERFLOW}]))
    good = evaluate(spec, "test", {"x": 0})
    assert good.outputs["result"].value == 2
    assert [step.selected for step in good.trace if step.selected] == ["else_expr"]
    assert not any("/then_expr" in step.path or step.path.startswith("/definitions") for step in good.trace)
    assert_failure(spec, {"x": 1}, "out_of_safe_integer_range", "/definitions/0/expr")
    # Both operands would fail: the left one is the deterministic error.
    both = validate_spec(document(binary("sub", OVERFLOW, OVERFLOW)))
    assert_failure(both, {"x": 0}, "out_of_safe_integer_range", ROOT + "/left")
    # Reducing the value in a parent does not conceal the intermediate failure.
    canceled = validate_spec(document(binary("sub", OVERFLOW, const(1))))
    assert_failure(canceled, {"x": 0}, "out_of_safe_integer_range", ROOT + "/left")


@pytest.mark.parametrize("op,left", [("and", False), ("or", True), ("implies", False), ("xor", True)])
def test_only_and_or_short_circuit(op, left):
    expr = binary(op, const(left, BOOL), OVERFLOW_BOOL)
    spec = validate_spec(document(expr, BOOL))
    if op in ("and", "or"):
        result = evaluate(spec, "test", {"x": 0})
        assert result.outputs["result"].value is left
        assert [step.path for step in result.trace] == [ROOT + "/left", ROOT]
        assert result.trace[-1].short_circuit
        expr["left"]["value"] = not left
        spec = validate_spec(document(expr, BOOL))
    assert_failure(spec, {"x": 0}, "out_of_safe_integer_range", ROOT + "/right/left")


@pytest.mark.parametrize("expr", [
    binary("sub", const(-M), const(1)),
    {"type": "mul_const", "arg": const(M), "factor": 2},
    {"type": "ceil", "arg": const(M), "step": 2},
    {"type": "floor", "arg": const(-M), "step": 2},
])
def test_overflow_at_ast_result(expr):
    assert_failure(validate_spec(document(expr)), {"x": 0}, "out_of_safe_integer_range", ROOT)


def test_increased_scale_can_overflow():
    expr = {"type": "div_const", "arg": const(M, decimal(1)), "target_scale": 2, "divisor": 1, "mode": "TRUNCATE"}
    assert_failure(validate_spec(document(expr, decimal(2))), {"x": 0}, "out_of_safe_integer_range", ROOT)


def test_unselected_observables_do_not_skip_output_evaluation():
    data = document(VAR)
    data["outputs"]["unsafe"] = INT
    data["interpretations"][0]["results"]["unsafe"] = OVERFLOW
    assert_failure(validate_spec(data), {"x": 0}, "out_of_safe_integer_range", "/interpretations/0/results/unsafe")


@pytest.mark.parametrize("expr,output,code,suffix", [
    (binary("add", VAR, const(1, decimal(2))), INT, "invalid_type", ""),
    (binary("eq", VAR, const(1, {"kind": "int", "unit": "second"})), BOOL, "invalid_type", ""),
    (binary("lt", const(False, BOOL), const(True, BOOL)), BOOL, "invalid_type", ""),
    (ite(VAR, const(1), const(0)), INT, "invalid_type", "/condition"),
    (ite(const(True, BOOL), const(True, BOOL), const(0)), INT, "incompatible_output_schema", ""),
    ({"type": "floor", "arg": const(True, BOOL), "step": 1}, INT, "invalid_type", "/arg"),
    ({"type": "div_const", "arg": VAR, "target_scale": 1, "divisor": 2, "mode": "CEIL"}, INT, "invalid_scale", "/target_scale"),
    ({"type": "div_const", "arg": const(1, decimal(2)), "target_scale": 0, "divisor": 2, "mode": "CEIL"},
     decimal(2), "invalid_scale", "/target_scale"),
])
def test_reachable_semantic_precondition_failures(expr, output, code, suffix):
    assert_failure(validate_spec(document(expr, output)), {"x": 0}, code, ROOT + suffix)


def test_synthetic_threshold_regression_and_branch_trace():
    def spec(threshold):
        return validate_spec(document(ite(binary("gte", VAR, const(threshold)), const(7), const(-7))))

    for threshold in (42, 43):
        for n in (threshold - 1, threshold, threshold + 1):
            result = evaluate(spec(threshold), "test", {"x": n})
            arm = "then_expr" if n >= threshold else "else_expr"
            assert result.outputs["result"].value == (7 if arm == "then_expr" else -7)
            assert result.trace[-1].selected == arm
            assert result.trace[-2].path == f"{ROOT}/{arm}"
    assert evaluate(spec(42), "test", {"x": 42}).outputs != evaluate(spec(43), "test", {"x": 42}).outputs


def test_deep_shared_dag_memoization_and_immutability():
    # Each layer refers twice to the one below. Expanding references would
    # revisit x exponentially; successful evaluation is linear in AST nodes.
    layers = (MAX_EXPR_DEPTH - 2) // 2
    definitions = [{"id": "d0", "expr": VAR}]
    for index in range(1, layers + 1):
        definitions.append({"id": f"d{index}", "expr": binary("add", ref(f"d{index-1}"), ref(f"d{index-1}"))})
    data = document(ref(f"d{layers}"), definitions=definitions)
    data["interpretations"].append({"id": "other", "decisions": {}, "results": {"result": ref(f"d{layers}")}})
    spec = validate_spec(data)
    original = spec.to_json()
    supplied = {"x": -3}
    result = evaluate(spec, "test", MappingProxyType(supplied))
    assert result.outputs["result"].value == -3 * 2**layers
    assert len(result.trace) == 3 * layers + 2
    assert sum(step.cached for step in result.trace) == layers
    assert sum(step.op == "var" for step in result.trace) == 1
    assert result == evaluate(spec, "test", supplied)
    assert evaluate(spec, "test", {"x": 5}).outputs["result"].value == 5 * 2**layers
    other = evaluate(spec, "other", supplied)
    assert len(other.trace) == len(result.trace)
    assert not other.trace[-1].cached
    assert supplied == {"x": -3}
    assert spec.to_json() == original
    with pytest.raises(TypeError):
        result.outputs["result"] = Value("int", 0, "pulse")
    payload = result.to_payload()
    assert json.loads(json.dumps(payload)) == payload
    payload["outputs"]["result"]["value"] = 0
    assert result.outputs["result"].value == -3 * 2**layers


def test_depth_limit_and_deep_valid_expression():
    expr = VAR
    for _ in range(MAX_EXPR_DEPTH - 1):
        expr = {"type": "neg", "arg": expr}
    result = run(expr, M)
    assert len(result.trace) == MAX_EXPR_DEPTH
    assert result.outputs["result"].value == -M
    with pytest.raises(ContractValidationError) as exc:
        validate_spec(document({"type": "neg", "arg": expr}))
    assert {issue.code.value for issue in exc.value.issues} == {"ast_too_deep"}


def test_node_budget_limit_includes_unused_arms():
    tree = const(0)
    for _ in range(7):  # 255 nodes, followed by a unary root.
        tree = binary("add", tree, tree)
    result = run({"type": "neg", "arg": tree})
    assert len(result.trace) == MAX_EXPR_NODES
    with pytest.raises(ContractValidationError) as exc:
        validate_spec(document(ite(const(False, BOOL), tree, const(0))))
    assert {issue.code.value for issue in exc.value.issues} == {"ast_too_large"}


@pytest.mark.parametrize("expr,code", [
    ({"type": "unsupported"}, "unknown_operator"),
    ({"type": "neg", "arg": const(True)}, "invalid_type"),
    ({"type": "div_const", "arg": VAR, "target_scale": 0, "divisor": 0, "mode": "CEIL"}, "division_by_zero"),
])
def test_structural_validation_remains_unconditional(expr, code):
    with pytest.raises(ContractValidationError) as exc:
        validate_spec(document(ite(const(False, BOOL), expr, const(0))))
    assert code in {issue.code.value for issue in exc.value.issues}


def test_defensive_errors_for_reachable_malformed_nodes():
    # Trusted-data model APIs do not validate; these are backstop checks only.
    expr = {"type": "div_const", "arg": VAR, "target_scale": 0, "divisor": 2, "mode": "CEIL"}
    spec = validate_spec(document(expr))
    default = spec.interpretations[0]
    for bad, code, path in (
        (default.results["result"].model_copy(update={"divisor": 0}), "division_by_zero", ROOT + "/divisor"),
        (SimpleNamespace(type="const", value=5), "unknown_operator", ROOT),
    ):
        corrupted = spec.model_copy(update={"interpretations": (default.model_copy(update={"results": {"result": bad}}),)})
        assert_failure(corrupted, {"x": 0}, code, path)


@pytest.mark.parametrize("left,right", [(False, False), (False, True), (True, False), (True, True)])
def test_boolean_truth_tables(left, right):
    expected = {"and": bool(left and right), "or": bool(left or right),
                "implies": (left, right) != (True, False), "xor": left + right == 1,
                "eq": left == right, "neq": left != right}
    for op, value in expected.items():
        expr = binary(op, const(left, BOOL), const(right, BOOL))
        assert run(expr, output=BOOL).outputs["result"].value is value
    assert run({"type": "not", "arg": const(left, BOOL)}, output=BOOL).outputs["result"].value is not left
