"""Static types only: neither evaluate branches nor prove numerical safety."""

from dataclasses import dataclass

from counterspec_contracts import (
    MAX_SCALE, ErrorCode, Expr, PrimitiveKind, Specification, ValidationIssue,
)


@dataclass(frozen=True, slots=True)
class Type:
    kind: PrimitiveKind
    unit: str | None = None
    scale: int | None = None


BOOL = Type('bool')


def check_types(spec: Specification) -> tuple[ValidationIssue, ...]:
    """Requires valid CS-01 structure (including topological definition order)."""
    issues: list[ValidationIssue] = []
    inputs = {name: Type(decl.kind, decl.unit, decl.scale) for name, decl in spec.inputs.items()}
    definitions: dict[str, Type | None] = {}
    outputs = {name: Type(decl.kind, decl.unit, decl.scale) for name, decl in spec.outputs.items()}

    def issue(path: str, message: str, code: ErrorCode = ErrorCode.INVALID_TYPE) -> None:
        issues.append(ValidationIssue(code=code, path=path, message=message))

    def require(actual: Type | None, expected: Type | None, path: str, message: str) -> None:
        if actual is not None and expected is not None and actual != expected:
            issue(path, message)

    def infer(expr: Expr, path: str) -> Type | None:
        match expr.type:
            case 'const':
                return Type(expr.kind, expr.unit, expr.scale)
            case 'var':
                return inputs[expr.name]
            case 'ref':
                return definitions[expr.id]
            case 'ite':
                condition = infer(expr.condition, f'{path}.condition')
                left = infer(expr.then_expr, f'{path}.then_expr')
                right = infer(expr.else_expr, f'{path}.else_expr')
                require(condition, BOOL, f'{path}.condition', 'ite condition must be boolean')
                require(right, left, f'{path}.else_expr', 'ite arms must have the same kind, unit and scale')
                return left if condition == BOOL and left == right else None
            case 'not' | 'neg' | 'abs' | 'mul_const' | 'div_const' | 'round' | 'floor' | 'ceil':
                arg = infer(expr.arg, f'{path}.arg')
                if arg is None:
                    return None
                if expr.type == 'not':
                    require(arg, BOOL, f'{path}.arg', 'not requires a boolean operand')
                    return BOOL if arg == BOOL else None
                if arg == BOOL:
                    issue(f'{path}.arg', f'{expr.type} requires a numeric operand')
                    return None
                if expr.type == 'div_const':
                    scale = expr.target_scale
                    if not (scale == 0 if arg.kind == 'int' else 1 <= scale <= MAX_SCALE):
                        issue(f'{path}.target_scale', f'Division target scale is incompatible with {arg.kind}')
                        return None
                    return Type(arg.kind, arg.unit, scale or None)
                return arg
            case 'and' | 'or' | 'implies' | 'xor' | 'add' | 'sub' | 'min' | 'max' | 'eq' | 'neq' | 'gt' | 'gte' | 'lt' | 'lte':
                left = infer(expr.left, f'{path}.left')
                right = infer(expr.right, f'{path}.right')
                if expr.type in {'and', 'or', 'implies', 'xor'}:
                    require(left, BOOL, f'{path}.left', 'Expected boolean operand')
                    require(right, BOOL, f'{path}.right', 'Expected boolean operand')
                    return BOOL if left == right == BOOL else None
                require(right, left, f'{path}.right', 'Operands must have the same kind, unit and scale')
                if expr.type not in {'eq', 'neq'}:
                    for side, value in [('left', left), ('right', right)]:
                        if value == BOOL:
                            issue(f'{path}.{side}', f'{expr.type} requires numeric operands')
                    if left == BOOL or right == BOOL:
                        return None
                if left is None or left != right:
                    return None
                return left if expr.type in {'add', 'sub', 'min', 'max'} else BOOL
        raise AssertionError(f'Unimplemented CSL node: {expr.type}')

    for index, item in enumerate(spec.definitions):
        definitions[item.id] = infer(item.expr, f'$.definitions[{index}].expr')
    for index, item in enumerate(spec.interpretations):
        for name, expr in sorted(item.results.items()):
            path = f'$.interpretations[{index}].results.{name}'
            actual = infer(expr, path)
            if actual is not None and actual != outputs[name]:
                issue(path, 'Result kind, unit and scale must match the shared output declaration',
                      ErrorCode.INCOMPATIBLE_OUTPUT_SCHEMA)
    return tuple(issues)
