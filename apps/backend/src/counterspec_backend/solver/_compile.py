"""Independent CSL lowering: each term has a value and a success predicate."""

from collections.abc import Mapping
from dataclasses import dataclass
from operator import add, eq, ge, gt, le, lt, ne, sub

import z3
from counterspec_contracts import MAX_SAFE_INT, MIN_SAFE_INT, Interpretation, PrimitiveKind, Specification
from counterspec_contracts import ast


class UnsupportedExpression(ValueError):
    pass


type Metadata = tuple[PrimitiveKind, str | None, int | None]
_BOOL: Metadata = ("bool", None, None)


@dataclass(frozen=True, slots=True)
class Term:
    value: z3.ExprRef
    safe: z3.BoolRef
    metadata: Metadata


_COMPARISONS = {"eq": eq, "neq": ne, "gt": gt, "gte": ge, "lt": lt, "lte": le}
_NUMERIC_BINARY = {
    "add": add, "sub": sub,
    "min": lambda a, b: z3.If(a <= b, a, b),
    "max": lambda a, b: z3.If(a >= b, a, b),
}


def _round_ratio(n: z3.ArithRef, d: int, mode: str) -> z3.ArithRef:
    # SMT integer division with a positive denominator is floor, including for
    # negative n. The remainder is always in [0, d). Pick q or q+1 directly.
    q = n / d
    if mode == "FLOOR":
        return q
    if mode == "CEIL":
        return -((-n) / d)
    r = n % d
    match mode:
        case "TRUNCATE":
            up = z3.And(n < 0, r != 0)
        case "HALF_UP":
            up = z3.Or(2 * r > d, z3.And(2 * r == d, n >= 0))
        case "HALF_EVEN":
            up = z3.Or(2 * r > d, z3.And(2 * r == d, q % 2 != 0))
        case _:
            raise UnsupportedExpression(f"unknown rounding mode: {mode}")
    return z3.If(up, q + 1, q)


class Compiler:
    def __init__(self, spec: Specification, ctx: z3.Context):
        self.spec = spec
        self.ctx = ctx
        self.true = z3.BoolVal(True, ctx)
        self.inputs: dict[str, Term] = {}
        bounds = []
        for i, (name, decl) in enumerate(sorted(spec.inputs.items())):
            if decl.kind == "bool":
                value = z3.Bool(f"input_{i}", ctx)
            else:
                value = z3.Int(f"input_{i}", ctx)
                domain = spec.domains[name]
                bounds.extend([value >= domain.min, value <= domain.max])
            # Validated input bounds already imply numeric safety.
            self.inputs[name] = Term(value, self.true, (decl.kind, decl.unit, decl.scale))
        self.domain = z3.And(*bounds) if bounds else self.true
        self.definitions = {definition.id: definition.expr for definition in spec.definitions}
        self.memo: dict[str, Term] = {}

    def outputs(self, interpretation: Interpretation) -> Mapping[str, Term]:
        outputs = {}
        for name, decl in sorted(self.spec.outputs.items()):
            term = self.visit(interpretation.results[name])
            if term.metadata != (decl.kind, decl.unit, decl.scale):
                raise UnsupportedExpression(f"incompatible type for {interpretation.id}.{name}")
            outputs[name] = term
        return outputs

    @staticmethod
    def _result(value: z3.ExprRef, safe: z3.BoolRef, metadata: Metadata) -> Term:
        if metadata != _BOOL:
            safe = z3.And(safe, value >= MIN_SAFE_INT, value <= MAX_SAFE_INT)
        return Term(value, safe, metadata)

    def visit(self, node: ast.Expr) -> Term:
        match node:
            case ast.ConstExpr():
                value = z3.BoolVal(node.value, self.ctx) if node.kind == "bool" else z3.IntVal(node.value, self.ctx)
                # Literal safety is a structural contract invariant.
                return Term(value, self.true, (node.kind, node.unit, node.scale))
            case ast.VarExpr():
                return self.inputs[node.name]
            case ast.RefExpr():
                if node.id not in self.memo:
                    self.memo[node.id] = self.visit(self.definitions[node.id])
                # Reusing a term reuses its safety predicate, not a demand
                # condition. Every caller guards it along its own path.
                return self.memo[node.id]
            case ast.IteExpr():
                cond = self.visit(node.condition)
                yes, no = self.visit(node.then_expr), self.visit(node.else_expr)
                if cond.metadata != _BOOL or yes.metadata != no.metadata:
                    raise UnsupportedExpression("incompatible ite operands")
                # The selected arm's result is already range-checked there.
                return Term(z3.If(cond.value, yes.value, no.value),
                            z3.And(cond.safe, z3.If(cond.value, yes.safe, no.safe)), yes.metadata)
            case ast.AndExpr() | ast.OrExpr() | ast.ImpliesExpr() | ast.XorExpr():
                a, b = self.visit(node.left), self.visit(node.right)
                if a.metadata != _BOOL or b.metadata != _BOOL:
                    raise UnsupportedExpression(f"{node.type} requires booleans")
                match node.type:
                    case "and":
                        value, demand = z3.And(a.value, b.value), a.value
                    case "or":
                        value, demand = z3.Or(a.value, b.value), z3.Not(a.value)
                    case "implies":
                        value, demand = z3.Implies(a.value, b.value), self.true
                    case "xor":
                        value, demand = z3.Xor(a.value, b.value), self.true
                return Term(value, z3.And(a.safe, z3.Implies(demand, b.safe)), _BOOL)
            case (ast.AddExpr() | ast.SubExpr() | ast.MinExpr() | ast.MaxExpr()
                  | ast.EqExpr() | ast.NeqExpr() | ast.GtExpr() | ast.GteExpr() | ast.LtExpr() | ast.LteExpr()):
                a, b = self.visit(node.left), self.visit(node.right)
                if a.metadata != b.metadata or (a.metadata == _BOOL and node.type not in ("eq", "neq")):
                    raise UnsupportedExpression(f"incompatible {node.type} operands")
                safe = z3.And(a.safe, b.safe)
                if node.type in _COMPARISONS:
                    return Term(_COMPARISONS[node.type](a.value, b.value), safe, _BOOL)
                return self._result(_NUMERIC_BINARY[node.type](a.value, b.value), safe, a.metadata)
            case (ast.NotExpr() | ast.NegExpr() | ast.AbsExpr() | ast.MulConstExpr()
                  | ast.DivConstExpr() | ast.RoundExpr() | ast.FloorExpr() | ast.CeilExpr()):
                return self._unary(node)
            case _:
                raise UnsupportedExpression(f"unsupported CSL node: {type(node).__name__}")

    def _unary(self, node: ast.Expr) -> Term:
        arg = self.visit(node.arg)
        n, (kind, unit, scale) = arg.value, arg.metadata
        if isinstance(node, ast.NotExpr):
            if arg.metadata != _BOOL:
                raise UnsupportedExpression("not requires a boolean")
            return Term(z3.Not(n), arg.safe, _BOOL)
        if arg.metadata == _BOOL:
            raise UnsupportedExpression(f"{node.type} requires a numeric operand")
        match node:
            case ast.NegExpr():
                value = -n
            case ast.AbsExpr():
                value = z3.If(n < 0, -n, n)
            case ast.MulConstExpr():
                value = n * node.factor
            case ast.DivConstExpr():
                if (kind == "int") != (node.target_scale == 0):
                    raise UnsupportedExpression("div_const target scale differs from operand kind")
                delta = node.target_scale - (scale or 0)
                value = _round_ratio(n * 10 ** max(delta, 0), node.divisor * 10 ** max(-delta, 0), node.mode)
                scale = node.target_scale or None
            case ast.RoundExpr() | ast.FloorExpr() | ast.CeilExpr():
                mode = node.mode if isinstance(node, ast.RoundExpr) else node.type.upper()
                value = node.step * _round_ratio(n, node.step, mode)
            case _:
                raise UnsupportedExpression(f"unsupported unary node: {type(node).__name__}")
        return self._result(value, arg.safe, (kind, unit, scale))
