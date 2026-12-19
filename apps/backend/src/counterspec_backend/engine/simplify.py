"""Optional semantics-preserving CSL v1 AST simplification (CS-32).

The original specification is never mutated. Callers keep it for traces,
explanations, and source evidence, and may use the simplified copy only for
solving.
"""

from __future__ import annotations

from dataclasses import dataclass

from counterspec_contracts import (
    MAX_SCALE, MAX_SAFE_INT, MIN_SAFE_INT, Definition, Interpretation, Specification, ast,
    validate_spec,
)


@dataclass(frozen=True, slots=True)
class SimplificationResult:
    original: Specification
    simplified: Specification
    changed: bool
    passes: tuple[str, ...]


def _safe(value: int) -> bool:
    return MIN_SAFE_INT <= value <= MAX_SAFE_INT


def _round_ratio(numerator: int, denominator: int, mode: str) -> int:
    quotient, remainder = divmod(abs(numerator), denominator)
    negative = numerator < 0
    match mode:
        case "FLOOR":
            increment = negative and remainder != 0
        case "CEIL":
            increment = not negative and remainder != 0
        case "TRUNCATE":
            increment = False
        case "HALF_UP":
            increment = 2 * remainder >= denominator
        case "HALF_EVEN":
            twice = 2 * remainder
            increment = twice > denominator or (twice == denominator and quotient % 2 == 1)
        case _:
            raise ValueError(f"unknown rounding mode: {mode}")
    magnitude = quotient + increment
    return -magnitude if negative else magnitude


def _const(value: bool | int, *, kind: str, unit: str | None = None, scale: int | None = None) -> ast.ConstExpr:
    return ast.ConstExpr(type="const", kind=kind, unit=unit, scale=scale, value=value)


def _fold_const(node: ast.Expr) -> ast.ConstExpr | None:
    """Return a folded constant when exact and safe; otherwise return None."""

    if isinstance(node, ast.ConstExpr):
        return node
    if isinstance(node, ast.NotExpr):
        arg = node.arg
        if isinstance(arg, ast.ConstExpr) and arg.kind == "bool":
            return _const(not arg.value, kind="bool")
        return None
    if isinstance(node, (ast.NegExpr, ast.AbsExpr, ast.MulConstExpr, ast.DivConstExpr,
                         ast.RoundExpr, ast.FloorExpr, ast.CeilExpr)):
        arg = node.arg
        if not isinstance(arg, ast.ConstExpr) or arg.kind == "bool" or type(arg.value) is not int:
            return None
        ticks = arg.value
        if isinstance(node, ast.NegExpr):
            result = -ticks
            if not _safe(result):
                return None
            return _const(result, kind=arg.kind, unit=arg.unit, scale=arg.scale)
        if isinstance(node, ast.AbsExpr):
            result = abs(ticks)
            if not _safe(result):
                return None
            return _const(result, kind=arg.kind, unit=arg.unit, scale=arg.scale)
        if isinstance(node, ast.MulConstExpr):
            result = ticks * node.factor
            if not _safe(result):
                return None
            return _const(result, kind=arg.kind, unit=arg.unit, scale=arg.scale)
        if isinstance(node, ast.DivConstExpr):
            if node.divisor <= 0:
                return None
            valid_scale = node.target_scale == 0 if arg.kind == "int" else 1 <= node.target_scale <= MAX_SCALE
            if not valid_scale:
                return None
            delta = node.target_scale - (arg.scale or 0)
            numerator = ticks * 10 ** max(delta, 0)
            denominator = node.divisor * 10 ** max(-delta, 0)
            result = _round_ratio(numerator, denominator, node.mode)
            if not _safe(result):
                return None
            return _const(result, kind=arg.kind, unit=arg.unit, scale=node.target_scale or None)
        # round / floor / ceil
        if node.step <= 0:
            return None
        mode = node.mode if isinstance(node, ast.RoundExpr) else (
            "FLOOR" if isinstance(node, ast.FloorExpr) else "CEIL"
        )
        result = node.step * _round_ratio(ticks, node.step, mode)
        if not _safe(result):
            return None
        return _const(result, kind=arg.kind, unit=arg.unit, scale=arg.scale)
    if isinstance(node, ast.IteExpr):
        return None
    if isinstance(node, (ast.AndExpr, ast.OrExpr, ast.ImpliesExpr, ast.XorExpr)):
        left, right = node.left, node.right
        if not (isinstance(left, ast.ConstExpr) and isinstance(right, ast.ConstExpr)):
            return None
        if left.kind != "bool" or right.kind != "bool":
            return None
        if isinstance(node, ast.AndExpr):
            result = bool(left.value) and bool(right.value)
        elif isinstance(node, ast.OrExpr):
            result = bool(left.value) or bool(right.value)
        elif isinstance(node, ast.ImpliesExpr):
            result = (not bool(left.value)) or bool(right.value)
        else:
            result = bool(left.value) != bool(right.value)
        return _const(result, kind="bool")
    if isinstance(node, (ast.AddExpr, ast.SubExpr, ast.MinExpr, ast.MaxExpr,
                         ast.EqExpr, ast.NeqExpr, ast.GtExpr, ast.GteExpr, ast.LtExpr, ast.LteExpr)):
        left, right = node.left, node.right
        if not (isinstance(left, ast.ConstExpr) and isinstance(right, ast.ConstExpr)):
            return None
        if left.kind != right.kind or left.unit != right.unit or left.scale != right.scale:
            return None
        if isinstance(node, (ast.AddExpr, ast.SubExpr, ast.MinExpr, ast.MaxExpr)):
            if left.kind == "bool" or type(left.value) is not int or type(right.value) is not int:
                return None
            if isinstance(node, ast.AddExpr):
                result = left.value + right.value
            elif isinstance(node, ast.SubExpr):
                result = left.value - right.value
            elif isinstance(node, ast.MinExpr):
                result = min(left.value, right.value)
            else:
                result = max(left.value, right.value)
            if not _safe(result):
                return None
            return _const(result, kind=left.kind, unit=left.unit, scale=left.scale)
        if isinstance(node, (ast.EqExpr, ast.NeqExpr)):
            result = left.value == right.value if isinstance(node, ast.EqExpr) else left.value != right.value
            return _const(result, kind="bool")
        if left.kind == "bool" or type(left.value) is not int or type(right.value) is not int:
            return None
        if isinstance(node, ast.GtExpr):
            result = left.value > right.value
        elif isinstance(node, ast.GteExpr):
            result = left.value >= right.value
        elif isinstance(node, ast.LtExpr):
            result = left.value < right.value
        else:
            result = left.value <= right.value
        return _const(result, kind="bool")
    return None


def _simplify_expr(node: ast.Expr, fired: set[str]) -> ast.Expr:
    if isinstance(node, (ast.ConstExpr, ast.VarExpr, ast.RefExpr)):
        return node

    if isinstance(node, ast.IteExpr):
        condition = _simplify_expr(node.condition, fired)
        if isinstance(condition, ast.ConstExpr) and condition.kind == "bool":
            fired.add("dead_ite")
            return _simplify_expr(node.then_expr if condition.value else node.else_expr, fired)
        then_expr = _simplify_expr(node.then_expr, fired)
        else_expr = _simplify_expr(node.else_expr, fired)
        updated = node.model_copy(update={"condition": condition, "then_expr": then_expr, "else_expr": else_expr})
        folded = _fold_const(updated)
        if folded is not None:
            fired.add("constant_folding")
        return folded if folded is not None else updated

    if isinstance(node, (ast.AndExpr, ast.OrExpr)):
        left = _simplify_expr(node.left, fired)
        if isinstance(left, ast.ConstExpr) and left.kind == "bool":
            if isinstance(node, ast.AndExpr) and left.value is False:
                fired.add("safe_boolean")
                return _const(False, kind="bool")
            if isinstance(node, ast.OrExpr) and left.value is True:
                fired.add("safe_boolean")
                return _const(True, kind="bool")
        right = _simplify_expr(node.right, fired)
        updated = node.model_copy(update={"left": left, "right": right})
        if isinstance(updated, ast.AndExpr):
            if isinstance(left, ast.ConstExpr) and left.value is True:
                fired.add("safe_boolean")
                return right
            if isinstance(right, ast.ConstExpr) and right.value is True:
                fired.add("safe_boolean")
                return left
        if isinstance(updated, ast.OrExpr):
            if isinstance(left, ast.ConstExpr) and left.value is False:
                fired.add("safe_boolean")
                return right
            if isinstance(right, ast.ConstExpr) and right.value is False:
                fired.add("safe_boolean")
                return left
        folded = _fold_const(updated)
        if folded is not None:
            fired.add("constant_folding")
        return folded if folded is not None else updated

    if isinstance(node, ast.ImpliesExpr):
        left = _simplify_expr(node.left, fired)
        right = _simplify_expr(node.right, fired)
        if isinstance(left, ast.ConstExpr) and left.kind == "bool" and left.value is True:
            fired.add("safe_boolean")
            return right
        updated = node.model_copy(update={"left": left, "right": right})
        folded = _fold_const(updated)
        if folded is not None:
            fired.add("constant_folding")
        return folded if folded is not None else updated

    if isinstance(node, ast.XorExpr):
        left = _simplify_expr(node.left, fired)
        right = _simplify_expr(node.right, fired)
        updated = node.model_copy(update={"left": left, "right": right})
        folded = _fold_const(updated)
        if folded is not None:
            fired.add("constant_folding")
        return folded if folded is not None else updated

    if isinstance(node, ast.NotExpr):
        arg = _simplify_expr(node.arg, fired)
        if isinstance(arg, ast.NotExpr):
            fired.add("safe_boolean")
            return arg.arg
        updated = node.model_copy(update={"arg": arg})
        folded = _fold_const(updated)
        if folded is not None:
            fired.add("constant_folding")
        return folded if folded is not None else updated

    if isinstance(node, (ast.NegExpr, ast.AbsExpr, ast.MulConstExpr, ast.DivConstExpr,
                         ast.RoundExpr, ast.FloorExpr, ast.CeilExpr)):
        arg = _simplify_expr(node.arg, fired)
        if isinstance(node, ast.MulConstExpr) and node.factor == 1:
            fired.add("safe_numeric")
            return arg
        updated = node.model_copy(update={"arg": arg})
        folded = _fold_const(updated)
        if folded is not None:
            fired.add("constant_folding")
        return folded if folded is not None else updated

    if isinstance(node, (ast.AddExpr, ast.SubExpr, ast.MinExpr, ast.MaxExpr,
                         ast.EqExpr, ast.NeqExpr, ast.GtExpr, ast.GteExpr, ast.LtExpr, ast.LteExpr)):
        left = _simplify_expr(node.left, fired)
        right = _simplify_expr(node.right, fired)
        if isinstance(node, ast.AddExpr):
            if isinstance(right, ast.ConstExpr) and right.kind != "bool" and right.value == 0:
                fired.add("safe_numeric")
                return left
            if isinstance(left, ast.ConstExpr) and left.kind != "bool" and left.value == 0:
                fired.add("safe_numeric")
                return right
        if isinstance(node, ast.SubExpr) and isinstance(right, ast.ConstExpr) and right.kind != "bool" and right.value == 0:
            fired.add("safe_numeric")
            return left
        updated = node.model_copy(update={"left": left, "right": right})
        folded = _fold_const(updated)
        if folded is not None:
            fired.add("constant_folding")
        return folded if folded is not None else updated

    return node


def simplify_expression(expression: ast.Expr) -> tuple[ast.Expr, tuple[str, ...]]:
    """Simplify one expression and return the copy plus fired pass names."""

    fired: set[str] = set()
    simplified = _simplify_expr(expression, fired)
    return simplified, tuple(sorted(fired))


def simplify_specification(specification: Specification) -> SimplificationResult:
    """Return a simplified copy while leaving the original specification intact."""

    original = specification
    spec = specification.validate_contract()
    fired: set[str] = set()
    definitions = tuple(
        definition.model_copy(update={"expr": _simplify_expr(definition.expr, fired)})
        for definition in spec.definitions
    )
    interpretations = tuple(
        interpretation.model_copy(update={
            "results": {name: _simplify_expr(expr, fired) for name, expr in interpretation.results.items()},
        })
        for interpretation in spec.interpretations
    )
    if not fired:
        return SimplificationResult(original, original, False, ())
    simplified = validate_spec(spec.model_copy(update={
        "definitions": definitions,
        "interpretations": interpretations,
    }).model_dump(mode="json", exclude_none=True))
    return SimplificationResult(original, simplified, simplified != original, tuple(sorted(fired)))
