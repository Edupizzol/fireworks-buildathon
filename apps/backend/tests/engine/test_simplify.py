from counterspec_contracts import MAX_SAFE_INT, MIN_SAFE_INT, validate_spec
from counterspec_contracts import ast

from counterspec_backend.engine import simplify_expression, simplify_specification
from counterspec_backend.interpretations._typing import check_types


def iconst(value, *, unit="u"):
    return ast.ConstExpr(type="const", kind="int", unit=unit, value=value)


def dconst(value, *, unit="u", scale=2):
    return ast.ConstExpr(type="const", kind="decimal", unit=unit, scale=scale, value=value)


def bconst(value):
    return ast.ConstExpr(type="const", kind="bool", value=value)


def var(name="x"):
    return ast.VarExpr(type="var", name=name)


def ref(identifier="r"):
    return ast.RefExpr(type="ref", id=identifier)


def test_constant_folding_covers_operators_and_rounding_modes():
    cases = [
        (ast.NegExpr(type="neg", arg=iconst(2)), -2, "int"),
        (ast.AbsExpr(type="abs", arg=iconst(-3)), 3, "int"),
        (ast.NotExpr(type="not", arg=bconst(True)), False, "bool"),
        (ast.MulConstExpr(type="mul_const", arg=iconst(4), factor=3), 12, "int"),
        (ast.RoundExpr(type="round", arg=iconst(15), step=10, mode="HALF_EVEN"), 20, "int"),
        (ast.RoundExpr(type="round", arg=iconst(15), step=10, mode="HALF_UP"), 20, "int"),
        (ast.FloorExpr(type="floor", arg=iconst(15), step=10), 10, "int"),
        (ast.CeilExpr(type="ceil", arg=iconst(15), step=10), 20, "int"),
        (ast.RoundExpr(type="round", arg=iconst(-15), step=10, mode="HALF_UP"), -20, "int"),
        (ast.FloorExpr(type="floor", arg=iconst(-15), step=10), -20, "int"),
        (ast.CeilExpr(type="ceil", arg=iconst(-15), step=10), -10, "int"),
        (ast.AddExpr(type="add", left=iconst(2), right=iconst(3)), 5, "int"),
        (ast.SubExpr(type="sub", left=iconst(7), right=iconst(2)), 5, "int"),
        (ast.MinExpr(type="min", left=iconst(2), right=iconst(3)), 2, "int"),
        (ast.MaxExpr(type="max", left=iconst(2), right=iconst(3)), 3, "int"),
        (ast.AndExpr(type="and", left=bconst(True), right=bconst(False)), False, "bool"),
        (ast.OrExpr(type="or", left=bconst(False), right=bconst(True)), True, "bool"),
        (ast.ImpliesExpr(type="implies", left=bconst(True), right=bconst(False)), False, "bool"),
        (ast.XorExpr(type="xor", left=bconst(True), right=bconst(False)), True, "bool"),
        (ast.EqExpr(type="eq", left=iconst(2), right=iconst(2)), True, "bool"),
        (ast.NeqExpr(type="neq", left=iconst(2), right=iconst(3)), True, "bool"),
        (ast.GtExpr(type="gt", left=iconst(3), right=iconst(2)), True, "bool"),
        (ast.GteExpr(type="gte", left=iconst(2), right=iconst(2)), True, "bool"),
        (ast.LtExpr(type="lt", left=iconst(2), right=iconst(3)), True, "bool"),
        (ast.LteExpr(type="lte", left=iconst(2), right=iconst(2)), True, "bool"),
        (ast.IteExpr(type="ite", condition=bconst(True), then_expr=iconst(1), else_expr=iconst(2)), 1, "int"),
    ]
    for expression, expected, kind in cases:
        simplified, _ = simplify_expression(expression)
        assert isinstance(simplified, ast.ConstExpr), expression
        assert simplified.kind == kind and simplified.value == expected

    for mode, expected in (("FLOOR", 3), ("CEIL", 4), ("TRUNCATE", 3), ("HALF_UP", 4), ("HALF_EVEN", 4)):
        simplified, _ = simplify_expression(
            ast.DivConstExpr(type="div_const", arg=iconst(7), divisor=2, target_scale=0, mode=mode)
        )
        assert isinstance(simplified, ast.ConstExpr) and simplified.value == expected

    simplified, _ = simplify_expression(
        ast.DivConstExpr(type="div_const", arg=dconst(12345), divisor=10, target_scale=1, mode="HALF_UP")
    )
    assert isinstance(simplified, ast.ConstExpr)
    assert (simplified.kind, simplified.unit, simplified.scale, simplified.value) == ("decimal", "u", 1, 123)


def test_safe_normalization_preserves_evaluation_and_does_not_skip_errors():
    x = var("x")
    y = var("y")
    cases = [
        (ast.AndExpr(type="and", left=bconst(True), right=x), x),
        (ast.OrExpr(type="or", left=bconst(False), right=x), x),
        (ast.AndExpr(type="and", left=x, right=bconst(True)), x),
        (ast.OrExpr(type="or", left=x, right=bconst(False)), x),
        (ast.NotExpr(type="not", arg=ast.NotExpr(type="not", arg=x)), x),
        (ast.AddExpr(type="add", left=x, right=iconst(0)), x),
        (ast.AddExpr(type="add", left=iconst(0), right=x), x),
        (ast.SubExpr(type="sub", left=x, right=iconst(0)), x),
        (ast.MulConstExpr(type="mul_const", arg=x, factor=1), x),
        (ast.IteExpr(type="ite", condition=bconst(True), then_expr=x, else_expr=y), x),
        (ast.IteExpr(type="ite", condition=bconst(False), then_expr=x, else_expr=y), y),
    ]
    for expression, expected in cases:
        simplified, _ = simplify_expression(expression)
        assert simplified == expected

    for expression in (
        ast.AndExpr(type="and", left=x, right=bconst(False)),
        ast.OrExpr(type="or", left=x, right=bconst(True)),
        ast.MulConstExpr(type="mul_const", arg=x, factor=0),
        ast.DivConstExpr(type="div_const", arg=x, divisor=2, target_scale=0, mode="FLOOR"),
        ast.IteExpr(type="ite", condition=x, then_expr=y, else_expr=y),
    ):
        simplified, _ = simplify_expression(expression)
        assert simplified == expression


def test_unsafe_constant_folding_is_not_applied():
    expressions = (
        ast.MulConstExpr(type="mul_const", arg=iconst(MAX_SAFE_INT), factor=2),
        ast.AddExpr(type="add", left=iconst(MAX_SAFE_INT), right=iconst(1)),
    )
    for expression in expressions:
        simplified, _ = simplify_expression(expression)
        assert simplified == expression


def test_specification_simplification_preserves_original_and_validates():
    source = "A constant is folded."
    payload = {
        "csl_version": "csl/1",
        "source": source,
        "inputs": {"x": {"kind": "int", "unit": "u"}},
        "domains": {"x": {"min": 0, "max": 10}},
        "outputs": {"y": {"kind": "int", "unit": "u"}},
        "observables": ["y"],
        "assumptions": [],
        "source_evidence": [{"id": "policy", "quote": source, "start": 0, "end": len(source)}],
        "definitions": [{"id": "five", "expr": {"type": "add", "left": {"type": "const", "kind": "int", "unit": "u", "value": 2},
                                                   "right": {"type": "const", "kind": "int", "unit": "u", "value": 3}}}],
        "ambiguities": [],
        "interpretations": [{"id": "main", "decisions": {}, "results": {
            "y": {"type": "add", "left": {"type": "const", "kind": "int", "unit": "u", "value": 4},
                  "right": {"type": "const", "kind": "int", "unit": "u", "value": 5}},
        }}],
    }
    original = validate_spec(payload)
    before = original.model_dump(mode="json", exclude_none=True)
    result = simplify_specification(original)
    assert result.changed and "constant_folding" in result.passes
    assert result.original is original
    assert original.model_dump(mode="json", exclude_none=True) == before
    assert result.simplified.definitions[0].expr == iconst(5)
    assert result.simplified.interpretations[0].results["y"] == iconst(9)
    assert not check_types(result.simplified)
    assert result.simplified.validate_contract() == result.simplified
