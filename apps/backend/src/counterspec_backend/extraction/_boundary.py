"""Check evidenced scalar boundary partitions, not natural-language entailment."""

import re
from dataclasses import dataclass
from functools import cache

from counterspec_contracts import MAX_SAFE_INT, ConstExpr, Expr, ProvenanceSidecar, Specification

from ..interpretations._provenance import NUMBER, _CURRENCY_SUFFIX, _candidate_fractions, _matches_literal

# Map to the FIRST tick in the upper partition, relative to the quoted cutoff.
# Longer overlapping phrases must come first. Negation complements the truth
# value, but never changes the partition (e.g. `not gt` and `lte`).
_WORDS = {
    'greater than or equal to': 0, 'less than or equal to': 1,
    'at or above': 0, 'at or below': 1, 'at or over': 0, 'at or under': 1,
    'no less than': 0, 'no more than': 1, 'not less than': 0, 'not greater than': 1,
    'strictly above': 1, 'strictly below': 0, 'strictly over': 1,
    'greater than': 1, 'more than': 1, 'less than': 0, 'at least': 0, 'at most': 1,
    'above': 1, 'over': 1, 'exceeds': 1, 'below': 0,
    'maior ou igual a': 0, 'menor ou igual a': 1,
    'no mínimo': 0, 'no máximo': 1, 'pelo menos': 0,
    'acima de': 1, 'abaixo de': 0, 'maior que': 1, 'menor que': 0,
}
_PHRASES = re.compile(r'\b(' + '|'.join(map(re.escape, sorted(_WORDS, key=len, reverse=True))) + r')\s+', re.I)
_BREAK = re.compile(r'(?<=[.!?;])\s+|\n')
_HEDGE = re.compile(r"\b(?:unless|except|approximately|about|unclear|unspecified|ambiguous|whether|not specified|not stated|não (?:está |é )?(?:definid\w+|informad\w+)|se exatamente)\b", re.I)
_NEGATED_PREFIX = re.compile(r"(?:\bnot\b|n['’]t|\bnão\b|\bnever\b|\bno longer\b)\s*(?:strictly\s+)?$", re.I)
_TRAILING = re.compile(r'\b(?:or\s+(?:equal|higher|lower|more|less|above|below)|and\s+(?:above|below|up)|ou\s+(?:igual|mais|menos))\b', re.I)
_ORDER = {'gt', 'gte', 'lt', 'lte'}


@dataclass(frozen=True, slots=True)
class _Rule:
    token: str
    delta: int


class _Evidence:
    def __init__(self, spec: Specification) -> None:
        self.source = spec.source
        self.spans = {e.id: e for e in spec.source_evidence}
        # Lex maximal phrases from the original text. A quote cropped to
        # "more than" inside "no more than" may not change the relation.
        self.phrases = {m.span() for m in _PHRASES.finditer(spec.source)}
        self.breaks = [(m.start(), m.end()) for m in _BREAK.finditer(spec.source)]
        self.rules = {key: self._rules(e) for key, e in self.spans.items()}

    def _rules(self, evidence) -> tuple[_Rule, ...]:
        rules = []
        for phrase in _PHRASES.finditer(evidence.quote):
            absolute = evidence.start + phrase.start()
            if (absolute, evidence.start + phrase.end()) not in self.phrases:
                continue
            if _NEGATED_PREFIX.search(self.source[max(0, absolute - 48):absolute]):
                continue  # Unparsed negation, not an affirmative comparator.
            match = NUMBER.match(evidence.quote, phrase.end())
            if (not match or match['percent'] or len(match['number']) > 48
                    or len(set(_candidate_fractions(match['number']))) != 1):
                continue
            # Examine only the enclosing clause; reopeners in the next clause
            # must mention the same cutoff (the caller checks value and unit).
            pos = evidence.start + match.end()
            left = max((end for _, end in self.breaks if end <= pos), default=0)
            right = next((start for start, _ in self.breaks if start >= pos), len(self.source))
            if _HEDGE.search(self.source[left:right]) or _TRAILING.search(self.source[pos:right]):
                continue
            suffix = _CURRENCY_SUFFIX.match(evidence.quote, match.end())
            token = evidence.quote[match.start():suffix.end() if suffix else match.end()]
            # Do not match a numeric prefix if evidence truncated the token.
            end = evidence.start + match.end()
            full = NUMBER.match(self.source, evidence.start + match.start())
            if not full or full.end() != end or bool(full['percent']) != bool(match['percent']):
                continue
            full_suffix = _CURRENCY_SUFFIX.match(self.source, end)
            if full_suffix and not suffix:
                token = self.source[evidence.start + match.start():full_suffix.end()]
            rules.append(_Rule(token, _WORDS[phrase[1].lower()]))
        return tuple(rules)

    def reopened(self, node: Expr) -> bool:
        # A reopener is contrary evidence, not a reason to impose a comparison.
        # Require the matching cutoff in the hedged clause, not just a keyword.
        return any(_HEDGE.search(clause) and _matches_literal('threshold', clause, node)
                   for clause in _BREAK.split(self.source))


def _children(expr: Expr) -> tuple[Expr, ...]:
    return tuple(child for key in ('condition', 'then_expr', 'else_expr', 'left', 'right', 'arg')
                 if (child := getattr(expr, key, None)) is not None)


def boundary_conflict(spec: Specification, provenance: ProvenanceSidecar | None) -> bool:
    """Find a uniquely bound opposite equality partition; skip unclear uses.

    Called only after semantic provenance validation. A named scalar can bind
    one distinct reachable comparison per candidate. A verified condition link
    can bind an exact comparison (including an adjacent normalized tick), and
    claimed boundary choices can bind a unique inline comparison via their own
    evidence. Never infer the Boolean meaning of a branch from its polarity.
    """
    evidence = _Evidence(spec)
    if not any(evidence.rules.values()):
        return False
    definitions = {d.id: d.expr for d in spec.definitions}
    outputs = {(c.id, k): v for c in spec.interpretations for k, v in c.results.items()}

    def resolve(node: Expr) -> Expr:
        while node.type == 'ref':
            node = definitions[node.id]
        return node

    def select(record):
        node = (definitions[record.definition_id] if record.definition_id is not None
                else outputs.get((record.interpretation_id, record.output)))
        for index in record.ast_path or ():
            if node is None:
                return None
            node = _children(node)[index]  # The verified named path never goes through a ref.
        return resolve(node) if node is not None else None

    grounded: dict[int, list[_Rule]] = {}
    conditions: dict[int, list[_Rule]] = {}
    for record in provenance.records if provenance else ():
        if record.kind not in {'threshold', 'condition'} or not evidence.rules[record.evidence_id]:
            continue
        target = select(record)
        if target is None:
            continue
        rules = evidence.rules[record.evidence_id]
        if record.kind == 'threshold' and target.type == 'const':
            grounded.setdefault(id(target), []).extend(r for r in rules if _matches_literal('threshold', r.token, target))
        elif record.kind == 'condition':
            conditions.setdefault(id(target), []).extend(rules)

    @cache
    def reopened(kind, unit, scale, value):
        return evidence.reopened(ConstExpr(type='const', kind=kind, unit=unit, scale=scale, value=value))

    def conflicts(node, delta, rules, *, adjacent=False):
        # Compare integer tick partitions, also for decimal CSL kinds. The
        # alternate source tick may not be representable beyond contract limits.
        cutoff = node
        alternatives = {r.delta for r in rules if _matches_literal('threshold', r.token, node)}
        if not alternatives and adjacent:
            for tick in (node.value - 1, node.value + 1):
                if abs(tick) > MAX_SAFE_INT:
                    continue
                shifted = node.model_copy(update={'value': tick})
                choices = {tick + r.delta - node.value for r in rules if _matches_literal('threshold', r.token, shifted)}
                if choices:
                    cutoff = shifted
                    alternatives |= choices
        return len(alternatives) == 1 and delta not in alternatives and not reopened(
            cutoff.kind, cutoff.unit, cutoff.scale, cutoff.value,
        )

    for candidate in spec.interpretations:
        comparisons = []
        uses: dict[int, int] = {}
        seen = set()
        stack = list(candidate.results.values())
        while stack:
            node = resolve(stack.pop())
            if id(node) in seen:
                continue
            seen.add(id(node))
            stack.extend(_children(node))
            if node.type not in _ORDER:
                continue
            left, right = resolve(node.left), resolve(node.right)
            if (left.type == 'const') == (right.type == 'const'):
                continue
            literal = left if left.type == 'const' else right
            if literal.kind == 'bool':
                continue
            delta = int(node.type in ({'lt', 'gte'} if literal is left else {'gt', 'lte'}))
            comparisons.append((node, literal, delta))
            uses[id(literal)] = uses.get(id(literal), 0) + 1
        for node, literal, delta in comparisons:
            if conflicts(literal, delta, conditions.get(id(node), ()), adjacent=True):
                return True
            if uses[id(literal)] == 1 and conflicts(literal, delta, grounded.get(id(literal), ())):
                return True
        for ambiguity in spec.ambiguities:
            if ambiguity.id != 'boundary_inclusion' and not ambiguity.id.startswith('boundary_inclusion-'):
                continue
            for evidence_id in ambiguity.evidence:
                for rule in evidence.rules[evidence_id]:
                    matches = [(literal, delta) for _, literal, delta in comparisons
                               if (len(comparisons) == 1 or rule in grounded.get(id(literal), ()))
                               and _matches_literal('threshold', rule.token, literal)]
                    if len(matches) == 1 and conflicts(matches[0][0], matches[0][1], (rule,)):
                        return True
    return False
