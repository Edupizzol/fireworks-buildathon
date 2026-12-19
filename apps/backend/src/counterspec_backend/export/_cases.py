"""Bounded input sampling; no expected values or CSL evaluation here."""

from collections import defaultdict
from collections.abc import Iterator
from fractions import Fraction
from itertools import zip_longest

from counterspec_contracts import Interpretation, Specification
from counterspec_contracts.ast import Expr

Values = dict[str, int | bool]
_COMPARISONS = {"eq", "neq", "lt", "lte", "gt", "gte"}


def samples(spec: Specification, selected: Interpretation) -> Iterator[tuple[str, Values]]:
    definitions = {item.id: item.expr for item in spec.definitions}
    nominal: Values = {}
    for name, domain in sorted(spec.domains.items()):
        nominal[name] = False if domain.min is None else (domain.min + domain.max) // 2
    yield "nominal", nominal
    active = {name: True if type(value) is bool else value for name, value in nominal.items()}
    yield "nominal", active

    def deref(expr: Expr) -> Expr:
        while expr.type == "ref":
            expr = definitions[expr.id]
        return expr

    def source_input(expr: Expr) -> str | None:
        expr = deref(expr)
        while expr.type in {"round", "floor", "ceil"}:
            expr = deref(expr.arg)
        return expr.name if expr.type == "var" else None

    thresholds: dict[str, set[int]] = defaultdict(set)
    grids: dict[str, set[tuple[Fraction, bool]]] = defaultdict(set)
    pending = list(selected.results.values())
    seen = set()
    while pending:
        expr = deref(pending.pop())
        if id(expr) in seen:
            continue
        seen.add(id(expr))
        if expr.type in _COMPARISONS:
            left, right = deref(expr.left), deref(expr.right)
            for target, literal in ((left, right), (right, left)):
                name = source_input(target)
                if name is not None and literal.type == "const" and type(literal.value) is int:
                    thresholds[name].add(literal.value)
        if expr.type in {"round", "floor", "ceil", "div_const"}:
            arg = deref(expr.arg)
            factor = 1
            if expr.type == "div_const" and arg.type == "mul_const":
                factor = abs(arg.factor)
                arg = deref(arg.arg)
            if arg.type == "var" and factor:
                if expr.type == "div_const":
                    scale = spec.inputs[arg.name].scale or 0
                    step = Fraction(expr.divisor * 10**scale, factor * 10**expr.target_scale)
                else:
                    step = Fraction(expr.step)
                nearest = getattr(expr, "mode", None) in {"HALF_UP", "HALF_EVEN"}
                if step > 1:
                    grids[arg.name].add((step, nearest))
        for attr in ("arg", "left", "right", "condition", "then_expr", "else_expr"):
            if (child := getattr(expr, attr, None)) is not None:
                pending.append(child)

    def landmarks(name: str) -> Iterator[int]:
        domain = spec.domains[name]
        lo, hi = domain.min, domain.max
        anchors = sorted(t for t in thresholds[name] if lo <= t <= hi)
        points = [lo, lo + 1, hi - 1, hi]
        for anchor in anchors:
            points.extend((anchor - 1, anchor, anchor + 1))
        for step, nearest in sorted(grids[name]):
            for anchor in (*anchors, nominal[name]):
                base = (anchor // step) * step
                for pivot in (base, base - step / 2, base + step / 2) if nearest else (base,):
                    tick = pivot // 1
                    points.extend((tick - 1, tick, tick + 1))
        yield from dict.fromkeys(point for point in points if lo <= point <= hi)

    for name, value in nominal.items():
        if type(value) is bool:
            yield "boundary", {**active, name: False}
            yield "boundary", {**nominal, name: True}
    numeric_names = [name for name in nominal if spec.domains[name].min is not None]
    # Round-robin so a busy input cannot consume the entire case budget.
    for row in zip_longest(*(landmarks(name) for name in numeric_names)):
        for name, point in zip(numeric_names, row, strict=True):
            if point is not None:
                yield "boundary", {**active, name: point}
