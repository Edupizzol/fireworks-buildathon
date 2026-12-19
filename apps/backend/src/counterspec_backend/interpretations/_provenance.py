"""Validate provenance links without treating an exact quote as proof of intent."""

import re
from fractions import Fraction

from counterspec_contracts import (
    ContractValidationError, ErrorCode, Expr, Interpretation, ProvenanceRecord,
    ProvenanceSidecar, Specification, ValidationIssue, validate_provenance_sidecar,
)

# Deliberately limited to exact literals, not a natural-language parser.
NUMBER = re.compile(r'(?<![\w./,$+-])(?P<currency>\$)?(?P<number>[+-]?\d{1,16}(?:\.\d{1,6})?)(?P<percent>\s*%)?(?![\w/,]|\.\d|\s*%)', re.ASCII)


def _matches_literal(kind: str, quote: str, node: Expr) -> bool:
    if kind == 'threshold' and node.type == 'const' and node.kind != 'bool':
        value = Fraction(node.value, 10 ** (node.scale or 0))
        return any(not m['percent'] and value == Fraction(m['number']) * (100 if m['currency'] else 1)
                   and (not m['currency'] or node.unit == 'USD_cent') for m in NUMBER.finditer(quote))
    if kind == 'rate':
        if node.type == 'const' and node.kind != 'bool' and node.unit == 'ratio':
            value = Fraction(node.value, 10 ** (node.scale or 0))
        elif node.type == 'div_const' and node.arg.type == 'mul_const':
            value = Fraction(node.arg.factor, node.divisor)
        else:
            return False
        return any(m['percent'] and not m['currency'] and value == Fraction(m['number']) / 100
                   for m in NUMBER.finditer(quote))
    return kind not in {'threshold', 'rate'}


def verify_provenance(
    spec: Specification, candidates: tuple[Interpretation, ...], provenance: ProvenanceSidecar,
) -> tuple[ProvenanceRecord, ...]:
    # Reuse CS-01 sidecar shape checks. Resolve references here against the draft pool,
    # which may not fit in a Specification and is still ordered as submitted.
    sidecar = validate_provenance_sidecar(provenance.model_dump(mode='json', exclude_none=True))
    definitions = {d.id: d.expr for d in spec.definitions}
    results = {(c.id, name): expr for c in candidates for name, expr in sorted(c.results.items())}
    roots = [(expr, {'definition_id': key}) for key, expr in definitions.items()]
    roots.extend((expr, {'interpretation_id': key, 'output': name}) for (key, name), expr in results.items())
    evidence = {item.id: item.quote for item in spec.source_evidence}
    resolved = []
    issues = []
    for index, record in enumerate(sidecar.records):
        base = f'$.records[{index}]'
        update = {}
        path = record.ast_path or ()
        quote = evidence.get(record.evidence_id)
        if quote is None:
            issues.append(ValidationIssue(code=ErrorCode.UNDEFINED_REFERENCE, path=f'{base}.evidence_id',
                                          message='Evidence ID is not declared'))
        if record.definition_id is not None and record.interpretation_id is not None:
            node = None
            code = ErrorCode.INVALID_PROVENANCE
        elif record.definition_id is not None:
            node = definitions.get(record.definition_id)
            code = ErrorCode.UNDEFINED_REFERENCE
        elif record.interpretation_id is not None:
            node = results.get((record.interpretation_id, record.output))
            code = ErrorCode.UNDEFINED_REFERENCE
        else:
            code = ErrorCode.INVALID_PROVENANCE
            node = None
            if path and path[0] < len(roots):
                node, update = roots[path[0]]
                path = path[1:]
                update = {**update, 'ast_path': path}
        if node is None:
            issues.append(ValidationIssue(code=code, path=base, message='Provenance needs one valid AST root'))
            continue
        for child_index in path:
            # Ordered by AST operand position; never chase refs in a physical path.
            fields = ('condition', 'then_expr', 'else_expr', 'left', 'right', 'arg')
            children = [child for field in fields if (child := getattr(node, field, None)) is not None]
            if child_index >= len(children):
                issues.append(ValidationIssue(code=ErrorCode.INVALID_PROVENANCE, path=f'{base}.ast_path',
                                              message='AST path does not select an expression'))
                node = None
                break
            node = children[child_index]
        while node is not None and node.type == 'ref':
            node = definitions[node.id]
        if node is not None and quote is not None and not _matches_literal(record.kind, quote, node):
            issues.append(ValidationIssue(code=ErrorCode.INVALID_PROVENANCE, path=base,
                                          message='Evidence does not substantiate the targeted numeric fact'))
        resolved.append(record.model_copy(update=update))
    if issues:
        raise ContractValidationError(issues)
    return tuple(resolved)
