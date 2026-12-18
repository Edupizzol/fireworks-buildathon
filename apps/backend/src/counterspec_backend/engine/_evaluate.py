"""Direct, path-sensitive evaluation of the shared typed AST."""

from collections.abc import Mapping
from dataclasses import replace
from operator import add, eq, ge, gt, le, lt, ne, sub
from types import MappingProxyType
from typing import Literal, NoReturn

from counterspec_contracts import (
    MAX_EXPR_DEPTH,
    MAX_EXPR_NODES,
    MAX_SAFE_INT,
    MAX_SCALE,
    MIN_SAFE_INT,
    Definition,
    ErrorCode,
    Specification,
    ValidationIssue,
)
from counterspec_contracts import ast

from ._result import EvaluationError, EvaluationResult, TraceStep, Value


_NUMERIC_BINARY = {
    ast.AddExpr: add,
    ast.SubExpr: sub,
    ast.MinExpr: min,
    ast.MaxExpr: max,
}
_COMPARISONS = {
    ast.EqExpr: eq,
    ast.NeqExpr: ne,
    ast.GtExpr: gt,
    ast.GteExpr: ge,
    ast.LtExpr: lt,
    ast.LteExpr: le,
}
_BOOLEAN_BINARY = (ast.AndExpr, ast.OrExpr, ast.ImpliesExpr, ast.XorExpr)
_UNARY = (
    ast.NegExpr, ast.AbsExpr, ast.NotExpr, ast.MulConstExpr, ast.DivConstExpr,
    ast.RoundExpr, ast.FloorExpr, ast.CeilExpr,
)


def _fail(code: ErrorCode, path: str, message: str, **details: int) -> NoReturn:
    raise EvaluationError(ValidationIssue(code=code, path=path, message=message, details=details))


def _metadata(value: Value) -> tuple[str, str | None, int | None]:
    return value.kind, value.unit, value.scale


def _numeric(value: Value, path: str) -> int:
    if value.kind not in ("int", "decimal") or type(value.value) is not int:
        _fail(ErrorCode.INVALID_TYPE, path, "expected a numeric operand")
    return value.value


def _boolean(value: Value, path: str) -> bool:
    if value.kind != "bool" or type(value.value) is not bool:
        _fail(ErrorCode.INVALID_TYPE, path, "expected a boolean operand")
    return value.value


def _check_safe(value: int, path: str) -> None:
    if not MIN_SAFE_INT <= value <= MAX_SAFE_INT:
        _fail(
            ErrorCode.OUT_OF_SAFE_INTEGER_RANGE, path, "value exceeds the CSL safe integer range",
            min=MIN_SAFE_INT, max=MAX_SAFE_INT,
        )


def _round_ratio(numerator: int, denominator: int, mode: str, path: str) -> int:
    """Round a signed exact quotient; the denominator is strictly positive."""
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
            _fail(ErrorCode.INVALID_ROUNDING_MODE, path, "unknown rounding mode")
    magnitude = quotient + increment
    return -magnitude if negative else magnitude


def _input_values(spec: Specification, inputs: Mapping[str, int | bool]) -> dict[str, Value]:
    if not isinstance(inputs, Mapping) or any(type(key) is not str for key in inputs):
        _fail(ErrorCode.INVALID_TYPE, "/inputs", "expected a mapping with string input names")
    for name in sorted(spec.inputs):
        if name not in inputs:
            _fail(ErrorCode.MISSING_FIELD, f"/inputs/{name}", "required input is missing")
    extra = min((name for name in inputs if name not in spec.inputs), default=None)
    if extra is not None:
        escaped = extra.replace("~", "~0").replace("/", "~1")
        _fail(ErrorCode.UNKNOWN_FIELD, f"/inputs/{escaped}", "unexpected input")

    values = {}
    for name, decl in sorted(spec.inputs.items()):
        path = f"/inputs/{name}"
        raw = inputs[name]
        value = Value(decl.kind, raw, decl.unit, decl.scale)
        if decl.kind == "bool":
            _boolean(value, path)
        else:
            ticks = _numeric(value, path)
            _check_safe(ticks, path)
            domain = spec.domains[name]
            if domain.min is None or domain.max is None:
                _fail(ErrorCode.INVALID_DOMAIN, path, "numeric input requires domain bounds")
            if not domain.min <= ticks <= domain.max:
                _fail(
                    ErrorCode.INVALID_DOMAIN, path, "input is outside its inclusive domain",
                    min=domain.min, max=domain.max,
                )
        values[name] = value
    return values


def evaluate(
    spec: Specification,
    interpretation_id: str,
    inputs: Mapping[str, int | bool],
) -> EvaluationResult:
    """Evaluate all declared outputs of one structurally and semantically valid interpretation.

    Inputs are exact Python bools or ints (decimal values use integer ticks).
    Raise EvaluationError for invalid inputs or a reachable evaluation failure.
    """
    if not isinstance(spec, Specification):
        _fail(ErrorCode.INVALID_TYPE, "", "expected a validated Specification")
    for index, interpretation in enumerate(spec.interpretations):
        if type(interpretation_id) is str and interpretation.id == interpretation_id:
            break
    else:
        _fail(ErrorCode.INVALID_INTERPRETATION, "/interpretations", "unknown interpretation identifier")

    run = _Run(_input_values(spec, inputs), spec.definitions)
    outputs: dict[str, Value] = {}
    for name, decl in sorted(spec.outputs.items()):
        path = f"/interpretations/{index}/results/{name}"
        value = run.visit(interpretation.results[name], path, depth=1)
        if _metadata(value) != (decl.kind, decl.unit, decl.scale):
            _fail(ErrorCode.INCOMPATIBLE_OUTPUT_SCHEMA, path, "result type differs from output declaration")
        outputs[name] = value
    return EvaluationResult(interpretation_id, MappingProxyType(outputs), spec.observables, tuple(run.trace))


class _Run:
    def __init__(self, inputs: dict[str, Value], definitions: tuple[Definition, ...]):
        self.inputs = inputs
        self.definitions = {
            definition.id: (index, definition.expr) for index, definition in enumerate(definitions)
        }
        self.memo: dict[str, Value] = {}
        self.trace: list[TraceStep] = []
        self.visits = 0

    def visit(self, node: ast.Expr, path: str, depth: int) -> Value:
        # CS-01 checks the entire bundle, even dormant ASTs. These are local
        # backstops for reachable work, not a replacement for bundle validation.
        if depth > MAX_EXPR_DEPTH:
            _fail(ErrorCode.AST_TOO_DEEP, path, "expression depth limit exceeded", limit=MAX_EXPR_DEPTH)
        self.visits += 1
        if self.visits > MAX_EXPR_NODES:
            _fail(ErrorCode.AST_TOO_LARGE, path, "expression visit limit exceeded", limit=MAX_EXPR_NODES)

        def child(field: str) -> Value:
            return self.visit(getattr(node, field), f"{path}/{field}", depth + 1)

        selected: Literal["then_expr", "else_expr"] | None = None
        reference = None
        cached = short_circuit = False
        node_type = type(node)
        match node:
            case ast.ConstExpr():
                value = Value(node.kind, node.value, node.unit, node.scale)
            case ast.VarExpr():
                if node.name not in self.inputs:
                    _fail(ErrorCode.UNDEFINED_INPUT, path, "variable names an undeclared input")
                value = self.inputs[node.name]
            case ast.RefExpr():
                reference = node.id
                cached = reference in self.memo
                if not cached:
                    if reference not in self.definitions:
                        _fail(ErrorCode.UNDEFINED_REFERENCE, path, "reference names an undeclared definition")
                    index, expr = self.definitions[reference]
                    self.memo[reference] = self.visit(expr, f"/definitions/{index}/expr", depth + 1)
                value = self.memo[reference]
            case ast.IteExpr():
                condition = _boolean(child("condition"), f"{path}/condition")
                selected = "then_expr" if condition else "else_expr"
                value = child(selected)
            case _ if node_type in _BOOLEAN_BINARY:
                left = _boolean(child("left"), f"{path}/left")
                short_circuit = (node_type is ast.AndExpr and not left) or (node_type is ast.OrExpr and left)
                if short_circuit:
                    value = Value("bool", left)
                else:
                    right = _boolean(child("right"), f"{path}/right")
                    if node_type is ast.ImpliesExpr:
                        value = Value("bool", not left or right)
                    elif node_type is ast.XorExpr:
                        value = Value("bool", left != right)
                    else:  # Reaching the right side of and/or makes it the result.
                        value = Value("bool", right)
            case _ if node_type in _NUMERIC_BINARY or node_type in _COMPARISONS:
                left = child("left")
                right = child("right")
                if _metadata(left) != _metadata(right):
                    _fail(ErrorCode.INVALID_TYPE, path, "operands must share kind, unit and scale")
                if node_type in _NUMERIC_BINARY:
                    ticks = _NUMERIC_BINARY[node_type](_numeric(left, path), _numeric(right, path))
                    value = replace(left, value=ticks)
                elif node_type in (ast.EqExpr, ast.NeqExpr):
                    value = Value("bool", _COMPARISONS[node_type](left.value, right.value))
                else:
                    value = Value("bool", _COMPARISONS[node_type](_numeric(left, path), _numeric(right, path)))
            case _ if node_type in _UNARY:
                value = self.unary(node, child("arg"), path)
            case _:
                _fail(ErrorCode.UNKNOWN_OPERATOR, path, "unsupported CSL expression node")

        if value.kind == "bool":
            _boolean(value, path)
        else:
            _check_safe(_numeric(value, path), path)
        self.trace.append(TraceStep(
            path, node.type, value, selected=selected, short_circuit=short_circuit,
            reference=reference, cached=cached,
        ))
        return value

    @staticmethod
    def unary(node: ast.Expr, arg: Value, path: str) -> Value:
        if isinstance(node, ast.NotExpr):
            return Value("bool", not _boolean(arg, f"{path}/arg"))
        ticks = _numeric(arg, f"{path}/arg")
        match node:
            case ast.NegExpr():
                result = -ticks
            case ast.AbsExpr():
                result = abs(ticks)
            case ast.MulConstExpr():
                result = ticks * node.factor
            case ast.DivConstExpr():
                if node.divisor == 0:
                    _fail(ErrorCode.DIVISION_BY_ZERO, f"{path}/divisor", "divisor must be nonzero")
                if node.divisor < 0:
                    _fail(ErrorCode.INVALID_DIVISOR, f"{path}/divisor", "divisor must be positive")
                target = node.target_scale
                valid_scale = target == 0 if arg.kind == "int" else 1 <= target <= MAX_SCALE
                if not valid_scale:
                    _fail(
                        ErrorCode.INVALID_SCALE, f"{path}/target_scale",
                        "target scale is incompatible with operand kind",
                    )
                delta = target - (arg.scale or 0)
                # Move the scale factor to the numerator or denominator; do
                # not round or range-check either as a separate AST result.
                numerator = ticks * 10 ** max(delta, 0)
                denominator = node.divisor * 10 ** max(-delta, 0)
                result = _round_ratio(numerator, denominator, node.mode, f"{path}/mode")
                return replace(arg, scale=target or None, value=result)
            case ast.RoundExpr() | ast.FloorExpr() | ast.CeilExpr():
                if node.step <= 0:
                    _fail(ErrorCode.INVALID_STEP, f"{path}/step", "step must be positive")
                mode = node.mode if isinstance(node, ast.RoundExpr) else (
                    "FLOOR" if isinstance(node, ast.FloorExpr) else "CEIL"
                )
                result = node.step * _round_ratio(ticks, node.step, mode, f"{path}/mode")
            case _:
                _fail(ErrorCode.UNKNOWN_OPERATOR, path, "unsupported CSL unary expression")
        return replace(arg, value=result)
