"""Validate provenance links without treating an exact quote as proof of intent."""

import re
from fractions import Fraction

from counterspec_contracts import (
    ContractValidationError, ErrorCode, Expr, Interpretation, ProvenanceRecord,
    ProvenanceSidecar, Specification, ValidationIssue, validate_provenance_sidecar,
)

# Deliberately limited to exact literals, not a natural-language parser.
NUMBER = re.compile(
    r'(?<![\w./,$+-])(?:(?P<currency_sign>[+-])?(?P<currency>R\$|US\$|\bBRL\b|\bUSD\b|\bEUR\b|\bGBP\b|\$|€|£))?\s*'
    r'(?P<number>[+-]?(?:\d{1,3}(?:\.\d{3})+|\d{1,3}(?:,\d{3})+|\d+)(?:[.,]\d{1,6})?)'
    r'(?P<percent>\s*%)?(?![\w/]|\.\d|,\d|\s*%)',
    re.ASCII | re.IGNORECASE,
)
# Source symbols and codes already recognized by CSL provenance. Factors
# express a quoted major unit in each accepted target unit, not FX rates.
_CURRENCY_CODES = {
    '$': 'USD', 'US$': 'USD', 'USD': 'USD', 'R$': 'BRL', 'BRL': 'BRL',
    '€': 'EUR', 'EUR': 'EUR', '£': 'GBP', 'GBP': 'GBP',
}
_CURRENCY_FACTORS = {
    code: {code: 1, f'{code}_cent': 100} for code in _CURRENCY_CODES.values()
}
_CURRENCY_SUFFIX = re.compile(r'\s+(USD|BRL|EUR|GBP)(?P<minor>_cent|\s+cents?)?\b', re.I | re.ASCII)


def _money(match: re.Match[str], quote: str) -> tuple[str | None, bool]:
    prefix = _CURRENCY_CODES.get((match['currency'] or '').upper())
    suffix = _CURRENCY_SUFFIX.match(quote, match.end())
    if suffix is None:
        return prefix, False
    code = suffix[1].upper()
    if prefix is not None and (prefix != code or suffix['minor']):
        return '', False  # Conflicting currency or major/minor markers.
    return code, bool(suffix['minor'])


def _candidate_fractions(raw: str) -> tuple[Fraction, ...]:
    """Parse dot/comma numeric forms, yielding both readings for ambiguous groups."""

    sign = -1 if raw.startswith('-') else 1
    body = raw.lstrip('+-')
    if '.' in body and ',' in body:
        if body.rfind(',') > body.rfind('.'):
            return (sign * Fraction(body.replace('.', '').replace(',', '.')),)
        return (sign * Fraction(body.replace(',', '')),)
    if ',' in body:
        if body.count(',') > 1:
            return (sign * Fraction(body.replace(',', '')),)
        left, right = body.split(',', 1)
        if len(right) == 3:
            return (sign * Fraction(left + right), sign * Fraction(f'{left}.{right}'))
        return (sign * Fraction(f'{left}.{right}'),)
    if '.' in body:
        if body.count('.') > 1:
            return (sign * Fraction(body.replace('.', '')),)
        left, right = body.split('.', 1)
        if len(right) == 3:
            return (sign * Fraction(left + right), sign * Fraction(f'{left}.{right}'))
        return (sign * Fraction(body),)
    return (sign * Fraction(body),)


def _matches_literal(kind: str, quote: str, node: Expr) -> bool:
    if kind == 'threshold' and node.type == 'const' and node.kind != 'bool':
        value = Fraction(node.value, 10 ** (node.scale or 0))
        for match in NUMBER.finditer(quote):
            if match['percent']:
                continue
            currency, minor = _money(match, quote)
            factor = 1 if currency is None else _CURRENCY_FACTORS.get(currency, {}).get(node.unit)
            if factor is None or len(match['number']) > 48:
                continue
            raw = match['number']
            if match['currency_sign']:
                if raw.startswith(('-', '+')):
                    continue
                raw = match['currency_sign'] + raw
            for number in _candidate_fractions(raw):
                if value == number * (Fraction(factor, 100) if minor else factor):
                    return True
        return False
    if kind == 'rate':
        if node.type == 'const' and node.kind != 'bool' and node.unit == 'ratio':
            value = Fraction(node.value, 10 ** (node.scale or 0))
        elif node.type == 'div_const' and node.arg.type == 'mul_const':
            value = Fraction(node.arg.factor, node.divisor)
        else:
            return False
        for match in NUMBER.finditer(quote):
            if not match['percent'] or match['currency'] or len(match['number']) > 48:
                continue
            if any(value == number / 100 for number in _candidate_fractions(match['number'])):
                return True
        return False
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
                                          message='Evidence does not substantiate the targeted numeric fact',
                                          details={
                                              'relation': record.kind,
                                              'target_shape': 'invalid' if record.kind == 'threshold' and (
                                                  node.type != 'const' or node.kind == 'bool'
                                              ) else 'unchecked',
                                          }))
        resolved.append(record.model_copy(update=update))
    if issues:
        raise ContractValidationError(issues)
    return tuple(resolved)
