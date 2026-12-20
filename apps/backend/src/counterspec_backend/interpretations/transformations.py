"""Deterministic, evidence-grounded semantic transformations for CSL v1 (CS-31)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from counterspec_contracts import (
    AddExpr,
    AndExpr,
    Definition,
    Expr,
    GtExpr,
    GteExpr,
    Interpretation,
    IteExpr,
    LtExpr,
    LteExpr,
    MAX_AMBIGUITIES,
    MAX_IDENTIFIER_LENGTH,
    MAX_INTERPRETATIONS,
    MaxExpr,
    MinExpr,
    OrExpr,
    RefExpr,
    Specification,
    SubExpr,
    iter_expr_nodes,
    validate_spec,
)

from ._typing import check_types

ORIGINAL_OPTION = "as_extracted"
ALTERNATIVE_OPTION = "alternative"

_UNARY_TYPES = frozenset({"neg", "abs", "not", "mul_const", "div_const", "round", "floor", "ceil"})
_BINARY_TYPES = frozenset({
    "add", "sub", "min", "max", "and", "or", "implies", "xor", "eq", "neq", "gt", "gte", "lt", "lte",
})
_FLIP_COMPARISON = {
    "gt": ("gte", GteExpr),
    "gte": ("gt", GtExpr),
    "lt": ("lte", LteExpr),
    "lte": ("lt", LtExpr),
}


@dataclass(frozen=True, slots=True)
class TransformationCandidate:
    """Public-safe metadata for one generated alternative interpretation."""

    category: str
    ambiguity_id: str
    option_id: str
    evidence_ids: tuple[str, ...]
    description: str
    interpretation_id: str
    base_interpretation_id: str


@dataclass(frozen=True, slots=True)
class TransformationResult:
    """Result of applying deterministic transformations to a CSL specification."""

    specification: Specification
    candidates: tuple[TransformationCandidate, ...]
    limitations: tuple[str, ...] = ()
    truncated: bool = False
    omitted_count: int = 0


@dataclass(slots=True)
class _TransformState:
    applied: bool = False
    description: str | None = None


@dataclass(slots=True)
class _RewriteContext:
    definitions: Mapping[str, Expr]
    existing_definition_ids: set[str]
    suffix: str
    new_definitions: list[Definition] = field(default_factory=list)
    cache: dict[str, str] = field(default_factory=dict)
    visiting: set[str] = field(default_factory=set)

    def clone_definition(
        self,
        definition_id: str,
        transform: Callable[[Expr, "_RewriteContext", _TransformState], Expr | None],
        state: _TransformState,
    ) -> str:
        if definition_id in self.cache:
            return self.cache[definition_id]
        if definition_id not in self.definitions or definition_id in self.visiting:
            return definition_id
        self.visiting.add(definition_id)
        try:
            rewritten, changed = _rewrite_expr(self.definitions[definition_id], transform, self, state)
        finally:
            self.visiting.remove(definition_id)
        if not changed:
            self.cache[definition_id] = definition_id
            return definition_id
        new_id = _unique_identifier(
            f"{definition_id[:50]}__{self.suffix}",
            self.existing_definition_ids,
        )
        self.existing_definition_ids.add(new_id)
        self.cache[definition_id] = new_id
        self.new_definitions.append(Definition(id=new_id, expr=rewritten))
        return new_id


def _children(expr: Expr) -> dict[str, Expr]:
    if expr.type in _UNARY_TYPES:
        return {"arg": expr.arg}  # type: ignore[union-attr]
    if expr.type in _BINARY_TYPES:
        return {"left": expr.left, "right": expr.right}  # type: ignore[union-attr]
    if expr.type == "ite":
        return {
            "condition": expr.condition,  # type: ignore[union-attr]
            "then_expr": expr.then_expr,  # type: ignore[union-attr]
            "else_expr": expr.else_expr,  # type: ignore[union-attr]
        }
    return {}


def _rewrite_expr(
    expr: Expr,
    transform: Callable[[Expr, _RewriteContext, _TransformState], Expr | None],
    context: _RewriteContext,
    state: _TransformState,
) -> tuple[Expr, bool]:
    if expr.type == "ref":
        new_id = context.clone_definition(expr.id, transform, state)
        node = expr.model_copy(update={"id": new_id}) if new_id != expr.id else expr
        changed = new_id != expr.id
        transformed = transform(node, context, state)
        return (transformed, True) if transformed is not None else (node, changed)

    updates: dict[str, Expr] = {}
    changed = False
    for field_name, child in _children(expr).items():
        new_child, child_changed = _rewrite_expr(child, transform, context, state)
        if child_changed:
            updates[field_name] = new_child
            changed = True
    node = expr.model_copy(update=updates) if changed else expr
    transformed = transform(node, context, state)
    if transformed is not None:
        return transformed, True
    return node, changed


def _unique_identifier(base: str, existing: set[str]) -> str:
    candidate = base[:MAX_IDENTIFIER_LENGTH]
    if not candidate or not candidate[0].isalpha():
        candidate = ("x" + candidate)[:MAX_IDENTIFIER_LENGTH]
    if candidate not in existing:
        return candidate
    for index in range(1, 10_000):
        suffix = f"_{index}"
        stem = base[:MAX_IDENTIFIER_LENGTH - len(suffix)]
        if not stem or not stem[0].isalpha():
            stem = ("x" + stem)[:MAX_IDENTIFIER_LENGTH - len(suffix)]
        candidate = stem + suffix
        if candidate not in existing:
            return candidate
    raise RuntimeError("Could not allocate a unique identifier")


def _expr_key(expr: Expr) -> str:
    return json.dumps(expr.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def _results_key(results: Mapping[str, Expr]) -> str:
    return json.dumps(
        {name: expr.model_dump(mode="json") for name, expr in results.items()},
        sort_keys=True,
        separators=(",", ":"),
    )


def _same_expr(left: Expr, right: Expr) -> bool:
    return _expr_key(left) == _expr_key(right)


def _resolve_expr(expr: Expr, definitions: Mapping[str, Expr], seen: set[str] | None = None) -> Expr:
    seen = set() if seen is None else seen
    while expr.type == "ref":
        if expr.id in seen or expr.id not in definitions:
            return expr
        seen.add(expr.id)
        expr = definitions[expr.id]
    return expr


def _is_threshold(expr: Expr, context: _RewriteContext) -> bool:
    resolved = _resolve_expr(expr, context.definitions)
    return resolved.type == "const" and resolved.kind != "bool"


def _quantized_parts(expr: Expr, context: _RewriteContext) -> tuple[Expr, str] | None:
    if expr.type in {"round", "floor", "ceil"}:
        return expr.arg, expr.type  # type: ignore[union-attr]
    if expr.type == "div_const":
        return expr.arg, expr.type  # type: ignore[union-attr]
    if expr.type == "ref":
        definition = context.definitions.get(expr.id)
        if definition is not None:
            return _quantized_parts(definition, context)
    return None


def _find_quantized_definition(raw: Expr, context: _RewriteContext) -> Expr | None:
    for definition_id, definition in context.definitions.items():
        parts = _quantized_parts(definition, context)
        if parts is not None and _same_expr(parts[0], raw):
            return RefExpr(type="ref", id=definition_id)
    return None


def _rate_parts(expr: Expr) -> tuple[Expr, Expr] | None:
    if expr.type == "div_const" and expr.divisor == 100:
        if expr.arg.type == "mul_const":
            return expr, expr.arg.arg
        return expr, expr.arg
    return None


def _replace_rate_arg(rate_expr: Expr, new_arg: Expr) -> Expr:
    if rate_expr.type == "div_const" and rate_expr.arg.type == "mul_const":
        return rate_expr.model_copy(
            update={"arg": rate_expr.arg.model_copy(update={"arg": new_arg})},
        )
    if rate_expr.type == "div_const":
        return rate_expr.model_copy(update={"arg": new_arg})
    return rate_expr


def _find_adjusted_definition(base: Expr, context: _RewriteContext) -> Expr | None:
    for definition in context.definitions.values():
        for node, _ in iter_expr_nodes(definition, "$"):
            if node.type in {"add", "sub"} and _same_expr(node.left, base):  # type: ignore[union-attr]
                return node
    return None


def _minmax_parts(expr: Expr, context: _RewriteContext) -> tuple[str, Expr, Expr] | None:
    if expr.type not in {"min", "max"}:
        return None
    left_threshold = _is_threshold(expr.left, context)  # type: ignore[union-attr]
    right_threshold = _is_threshold(expr.right, context)  # type: ignore[union-attr]
    if left_threshold == right_threshold:
        return None
    if right_threshold:
        return expr.type, _resolve_expr(expr.left, context.definitions), expr.right  # type: ignore[union-attr]
    return expr.type, _resolve_expr(expr.right, context.definitions), expr.left  # type: ignore[union-attr]


def _make_minmax(kind: str, left: Expr, right: Expr) -> Expr:
    if kind == "min":
        return MinExpr(type="min", left=left, right=right)
    return MaxExpr(type="max", left=left, right=right)


def _transform_boundary(expr: Expr, context: _RewriteContext, state: _TransformState) -> Expr | None:
    if state.applied or expr.type not in _FLIP_COMPARISON:
        return None
    if not (_is_threshold(expr.left, context) or _is_threshold(expr.right, context)):  # type: ignore[union-attr]
        return None
    new_type, model = _FLIP_COMPARISON[expr.type]
    state.applied = True
    state.description = f"Treat equality at the threshold as {'excluded' if new_type in {'gt', 'lt'} else 'included'}."
    return model(type=new_type, left=expr.left, right=expr.right)  # type: ignore[union-attr]


def _transform_rounding(expr: Expr, context: _RewriteContext, state: _TransformState) -> Expr | None:
    if state.applied or expr.type not in {"gt", "gte", "lt", "lte", "eq", "neq"}:
        return None
    left = expr.left  # type: ignore[union-attr]
    right = expr.right  # type: ignore[union-attr]
    left_quantized = _quantized_parts(left, context)
    right_quantized = _quantized_parts(right, context)
    if left_quantized is not None and right_quantized is None:
        state.applied = True
        state.description = "Compare the raw value instead of the rounded value."
        return expr.model_copy(update={"left": left_quantized[0]})
    if right_quantized is not None and left_quantized is None:
        state.applied = True
        state.description = "Compare the raw value instead of the rounded value."
        return expr.model_copy(update={"right": right_quantized[0]})
    if left_quantized is None and right_quantized is None:
        quantized = _find_quantized_definition(left, context)
        if quantized is not None:
            state.applied = True
            state.description = "Compare the rounded value instead of the raw value."
            return expr.model_copy(update={"left": quantized})
        quantized = _find_quantized_definition(right, context)
        if quantized is not None:
            state.applied = True
            state.description = "Compare the rounded value instead of the raw value."
            return expr.model_copy(update={"right": quantized})
    return None


def _transform_percentage(expr: Expr, context: _RewriteContext, state: _TransformState) -> Expr | None:
    if state.applied:
        return None
    parts = _rate_parts(expr)
    if parts is None:
        return None
    rate_expr, rate_arg = parts
    if rate_arg.type in {"add", "sub"}:
        state.applied = True
        state.description = "Apply the percentage to the base amount instead of the adjusted amount."
        return _replace_rate_arg(rate_expr, rate_arg.left)  # type: ignore[union-attr]
    adjusted = _find_adjusted_definition(rate_arg, context)
    if adjusted is not None:
        state.applied = True
        state.description = "Apply the percentage to the adjusted amount instead of the base amount."
        return _replace_rate_arg(rate_expr, adjusted)
    return None


def _transform_boolean(expr: Expr, context: _RewriteContext, state: _TransformState) -> Expr | None:
    if state.applied:
        return None
    if expr.type == "or" and expr.right.type == "and":  # type: ignore[union-attr]
        state.applied = True
        state.description = "Group the connective as (A or B) and C instead of A or (B and C)."
        return AndExpr(
            type="and",
            left=OrExpr(type="or", left=expr.left, right=expr.right.left),  # type: ignore[union-attr]
            right=expr.right.right,  # type: ignore[union-attr]
        )
    if expr.type == "and" and expr.left.type == "or":  # type: ignore[union-attr]
        state.applied = True
        state.description = "Group the connective as A or (B and C) instead of (A or B) and C."
        return OrExpr(
            type="or",
            left=expr.left.left,  # type: ignore[union-attr]
            right=AndExpr(type="and", left=expr.left.right, right=expr.right),  # type: ignore[union-attr]
        )
    if expr.type == "and" and expr.right.type == "or":  # type: ignore[union-attr]
        state.applied = True
        state.description = "Group the connective as (A and B) or C instead of A and (B or C)."
        return OrExpr(
            type="or",
            left=AndExpr(type="and", left=expr.left, right=expr.right.left),  # type: ignore[union-attr]
            right=expr.right.right,  # type: ignore[union-attr]
        )
    if expr.type == "or" and expr.left.type == "and":  # type: ignore[union-attr]
        state.applied = True
        state.description = "Group the connective as A and (B or C) instead of (A and B) or C."
        return AndExpr(
            type="and",
            left=expr.left.left,  # type: ignore[union-attr]
            right=OrExpr(type="or", left=expr.left.right, right=expr.right),  # type: ignore[union-attr]
        )
    return None


def _transform_precedence(expr: Expr, context: _RewriteContext, state: _TransformState) -> Expr | None:
    if state.applied or expr.type != "ite":
        return None
    inner = expr.else_expr  # type: ignore[union-attr]
    if inner.type != "ite":
        return None
    if _same_expr(expr.then_expr, inner.then_expr):  # type: ignore[union-attr]
        return None
    if _resolve_expr(expr.condition, context.definitions).type == "const":  # type: ignore[union-attr]
        return None
    if _resolve_expr(inner.condition, context.definitions).type == "const":
        return None
    state.applied = True
    state.description = "Reverse rule precedence so the second overlapping rule is evaluated first."
    return IteExpr(
        type="ite",
        condition=inner.condition,
        then_expr=inner.then_expr,
        else_expr=IteExpr(
            type="ite",
            condition=expr.condition,  # type: ignore[union-attr]
            then_expr=expr.then_expr,  # type: ignore[union-attr]
            else_expr=inner.else_expr,
        ),
    )


def _transform_operation_ordering(expr: Expr, context: _RewriteContext, state: _TransformState) -> Expr | None:
    if state.applied:
        return None
    if expr.type in {"min", "max"}:
        parts = _minmax_parts(expr, context)
        if parts is None:
            return None
        kind, base, threshold = parts
        if base.type not in {"add", "sub"}:
            return None
        inner = _make_minmax(kind, base.left, threshold)  # type: ignore[union-attr]
        state.applied = True
        state.description = f"Apply the {kind} threshold after the {base.type} operation instead of before it."
        return base.model_copy(update={"left": inner})
    if expr.type in {"add", "sub"}:
        left_parts = _minmax_parts(expr.left, context)  # type: ignore[union-attr]
        if left_parts is not None:
            kind, base, threshold = left_parts
            if base.type not in {"add", "sub"}:
                combined = expr.model_copy(update={"left": base, "right": expr.right})  # type: ignore[union-attr]
                state.applied = True
                state.description = f"Apply the {kind} threshold before the {expr.type} operation instead of after it."
                return _make_minmax(kind, combined, threshold)
        if expr.type == "add":
            right_parts = _minmax_parts(expr.right, context)  # type: ignore[union-attr]
            if right_parts is not None:
                kind, base, threshold = right_parts
                if base.type not in {"add", "sub"}:
                    combined = expr.model_copy(update={"left": base, "right": expr.left})  # type: ignore[union-attr]
                    state.applied = True
                    state.description = f"Apply the {kind} threshold before the add operation instead of after it."
                    return _make_minmax(kind, combined, threshold)
    return None


@dataclass(frozen=True, slots=True)
class _Rule:
    category: str
    transform: Callable[[Expr, _RewriteContext, _TransformState], Expr | None]
    evidence_pattern: re.Pattern[str]
    explicit_pattern: re.Pattern[str]


_RULES: tuple[_Rule, ...] = (
    _Rule(
        "boundary_inclusion",
        _transform_boundary,
        re.compile(
            r"\b(?:over|under|above|below|at least|at most|minimum|maximum|up to|greater than|"
            r"less than|more than|no more than|no less than|inclusive|exclusive|cutoff|threshold|exceeds?)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:strictly|over|under|above|below|more than|less than|greater than|at least|at most|"
            r"minimum|maximum|inclusive|exclusive|no more than|no less than|up to and including|exceeds?)\b",
            re.IGNORECASE,
        ),
    ),
    _Rule(
        "rounding_position",
        _transform_rounding,
        re.compile(
            r"\b(?:round(?:ed|ing)?|nearest|ties?|tenth|hundredth|whole|half|decimal|precision)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:round\s+(?:at\s+the\s+end|after|before|only\s+for\s+display|first)|after\s+rounding|"
            r"before\s+rounding|compare\s+(?:the\s+)?(?:raw|unrounded|rounded)|use\s+(?:the\s+)?"
            r"(?:raw|unrounded|rounded)|(?:raw|unrounded|rounded)\s+(?:value|grade|amount|rate|result|score|"
            r"total|price|number|figure)\s+(?:(?:is|are)\s+(?:used|compared|checked|tested|at\s+least|at\s+"
            r"most|greater|less|above|below|over|under|equal)|(?:qualifies|meets|determines|controls|decides|"
            r"drives|must|should)))\b",
            re.IGNORECASE,
        ),
    ),
    _Rule(
        "percentage_composition",
        _transform_percentage,
        re.compile(
            r"(?:%|\bpercent(?:age)?\b|\bpremium\b|\buplift\b|\bdiscount\b|\btax\b|\brate\b|\bcommission\b)",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:on|of|against)\s+(?:the\s+)?(?:base|original|subtotal|gross|adjusted|total|net|"
            r"pay including)\b|\b(?:before|after)\s+(?:adding|applying|the)\b|\b(?:applied\s+)?"
            r"(?:sequentially|compounded|stacked)\b|\bcompound(?:ed)?\b|\bon\s+top\s+of\b",
            re.IGNORECASE,
        ),
    ),
    _Rule(
        "boolean_grouping",
        _transform_boolean,
        re.compile(r"\b(?:and|or)\b", re.IGNORECASE),
        re.compile(
            r"[()]|\b(?:both|either|neither|only if|only when|provided that|unless|without|as well as|"
            r"together with|in addition|requires both|both conditions|each of|all of)\b",
            re.IGNORECASE,
        ),
    ),
    _Rule(
        "rule_precedence",
        _transform_precedence,
        re.compile(
            r"\b(?:if|when|otherwise|but|except|however|also|still|separately|neither|must|should|"
            r"always|never|only|unless|while|during|hidden|shown|suppress(?:ed)?|waive[ds]?|"
            r"receive|denied|eligible|paid)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:take[s]?\s+precedence|override[s]?|wins?|regardless of|even during|even when|even if|"
            r"notwithstanding|first apply|apply .* first|before applying|after applying|except when|except if)\b",
            re.IGNORECASE,
        ),
    ),
    _Rule(
        "operation_ordering",
        _transform_operation_ordering,
        re.compile(
            r"\b(?:maximum|minimum|cap(?:ped)?|limit(?:ed)?|floor|credit|deduct|subtract|add|before|after|then|"
            r"outside|already[- ]issued|remaining|owed)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?:before\s+(?:applying|deducting|adding|the\s+(?:cap|limit|floor))|after\s+"
            r"(?:applying|deducting|adding|the\s+(?:cap|limit|floor))|then\s+(?:add|deduct|subtract|"
            r"apply|cap|limit)|(?:cap|limit|floor)\s+(?:applies\s+)?(?:before|after)|(?:deduct|subtract|"
            r"add)\s+(?:before|after)|(?:inclusive|exclusive)\s+of|net\s+of|gross\s+of|outside\s+the\s+"
            r"(?:cap|limit|floor)|within\s+the\s+(?:cap|limit|floor))\b",
            re.IGNORECASE,
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class _PendingCandidate:
    category: str
    ambiguity_id: str
    interpretation_id: str
    evidence_ids: tuple[str, ...]
    description: str
    base_interpretation: Interpretation
    results: Mapping[str, Expr]
    new_definitions: tuple[Definition, ...]


def _selected_evidence(spec: Specification, pattern: re.Pattern[str]) -> tuple[str, ...]:
    return tuple(
        evidence.id for evidence in spec.source_evidence
        if pattern.search(evidence.quote)
    )


def _explicitly_settled(spec: Specification, evidence_ids: Sequence[str], pattern: re.Pattern[str]) -> bool:
    by_id = {evidence.id: evidence.quote for evidence in spec.source_evidence}
    return bool(pattern.search(spec.source)) or any(
        pattern.search(by_id.get(evidence_id, "")) for evidence_id in evidence_ids
    )


def _candidate_spec(spec: Specification, candidate: _PendingCandidate) -> Specification:
    ambiguity_id = candidate.ambiguity_id
    ambiguity = {
        "id": ambiguity_id,
        "options": [ORIGINAL_OPTION, ALTERNATIVE_OPTION],
        "evidence": list(candidate.evidence_ids),
    }
    interpretations = []
    for item in spec.interpretations:
        decisions = {**item.decisions, ambiguity_id: ORIGINAL_OPTION}
        interpretations.append({
            "id": item.id,
            "decisions": decisions,
            "results": {name: expr.model_dump(mode="json") for name, expr in item.results.items()},
        })
    decisions = {
        **candidate.base_interpretation.decisions,
        ambiguity_id: ALTERNATIVE_OPTION,
    }
    interpretations.append({
        "id": candidate.interpretation_id,
        "decisions": decisions,
        "results": {name: expr.model_dump(mode="json") for name, expr in candidate.results.items()},
    })
    payload = spec.model_dump(mode="json", exclude_none=True)
    payload["definitions"] = [
        *(item.model_dump(mode="json", exclude_none=True) for item in spec.definitions),
        *(item.model_dump(mode="json", exclude_none=True) for item in candidate.new_definitions),
    ]
    payload["ambiguities"] = [*(item.model_dump(mode="json", exclude_none=True) for item in spec.ambiguities), ambiguity]
    payload["interpretations"] = interpretations
    return validate_spec(payload)


def _candidate_is_valid(spec: Specification, candidate: _PendingCandidate) -> bool:
    try:
        candidate_spec = _candidate_spec(spec, candidate)
    except Exception:
        return False
    return not check_types(candidate_spec)


def _build_final_spec(spec: Specification, kept: Sequence[_PendingCandidate]) -> Specification:
    new_ambiguities = [
        *(item.model_dump(mode="json", exclude_none=True) for item in spec.ambiguities),
        *(
            {
                "id": candidate.ambiguity_id,
                "options": [ORIGINAL_OPTION, ALTERNATIVE_OPTION],
                "evidence": list(candidate.evidence_ids),
            }
            for candidate in kept
        ),
    ]
    new_ids = [candidate.ambiguity_id for candidate in kept]
    interpretations = []
    for item in spec.interpretations:
        decisions = {**item.decisions, **{ambiguity_id: ORIGINAL_OPTION for ambiguity_id in new_ids}}
        interpretations.append({
            "id": item.id,
            "decisions": decisions,
            "results": {name: expr.model_dump(mode="json") for name, expr in item.results.items()},
        })
    for candidate in kept:
        decisions = {
            **candidate.base_interpretation.decisions,
            **{ambiguity_id: ORIGINAL_OPTION for ambiguity_id in new_ids},
            candidate.ambiguity_id: ALTERNATIVE_OPTION,
        }
        interpretations.append({
            "id": candidate.interpretation_id,
            "decisions": decisions,
            "results": {name: expr.model_dump(mode="json") for name, expr in candidate.results.items()},
        })
    payload = spec.model_dump(mode="json", exclude_none=True)
    payload["definitions"] = [
        *(item.model_dump(mode="json", exclude_none=True) for item in spec.definitions),
        *(
            item.model_dump(mode="json", exclude_none=True)
            for candidate in kept
            for item in candidate.new_definitions
        ),
    ]
    payload["ambiguities"] = new_ambiguities
    payload["interpretations"] = interpretations
    return validate_spec(payload)


def apply_semantic_transformations(
    specification: Specification,
    *,
    max_candidates: int = MAX_INTERPRETATIONS,
    categories: frozenset[str] | None = None,
) -> TransformationResult:
    """Return a new specification with deterministic, evidence-grounded alternatives.

    The original definitions and original interpretation result ASTs are preserved.
    Each new interpretation is backed by existing source evidence and is validated
    with the CS-04 static type checker before it is retained. The function never
    invents facts or changes an explicit requirement: wording that settles a
    decision blocks that rule.
    """

    if max_candidates < 1:
        raise ValueError("max_candidates must be positive")
    spec = specification.validate_contract()
    existing_result_keys = {_results_key(item.results) for item in spec.interpretations}
    existing_definition_ids = {item.id for item in spec.definitions}
    existing_interpretation_ids = {item.id for item in spec.interpretations}
    existing_ambiguity_ids = {item.id for item in spec.ambiguities}

    generated: list[_PendingCandidate] = []
    seen_result_keys = set(existing_result_keys)
    next_index = 1

    for base in spec.interpretations:
        for rule in _RULES:
            if categories is not None and rule.category not in categories:
                continue
            evidence_ids = _selected_evidence(spec, rule.evidence_pattern)
            if not evidence_ids or _explicitly_settled(spec, evidence_ids, rule.explicit_pattern):
                continue
            context = _RewriteContext(
                definitions={item.id: item.expr for item in spec.definitions},
                existing_definition_ids=set(existing_definition_ids),
                suffix=rule.category,
            )
            state = _TransformState()
            rewritten_results: dict[str, Expr] = {}
            changed = False
            for output_name, expr in base.results.items():
                new_expr, output_changed = _rewrite_expr(expr, rule.transform, context, state)
                rewritten_results[output_name] = new_expr
                changed = changed or output_changed
            if not state.applied or not changed or not state.description:
                continue
            result_key = _results_key(rewritten_results)
            if result_key in seen_result_keys:
                continue
            ambiguity_id = _unique_identifier(f"{rule.category}-{next_index}", existing_ambiguity_ids)
            interpretation_id = _unique_identifier(f"transform-{rule.category}-{next_index}", existing_interpretation_ids)
            candidate = _PendingCandidate(
                category=rule.category,
                ambiguity_id=ambiguity_id,
                interpretation_id=interpretation_id,
                evidence_ids=evidence_ids,
                description=state.description,
                base_interpretation=base,
                results=rewritten_results,
                new_definitions=tuple(context.new_definitions),
            )
            if not _candidate_is_valid(spec, candidate):
                continue
            existing_ambiguity_ids.add(ambiguity_id)
            existing_interpretation_ids.add(interpretation_id)
            existing_definition_ids.update(item.id for item in candidate.new_definitions)
            seen_result_keys.add(result_key)
            generated.append(candidate)
            next_index += 1

    available_slots = max(0, min(max_candidates, MAX_INTERPRETATIONS) - len(spec.interpretations))
    available_ambiguities = max(0, MAX_AMBIGUITIES - len(spec.ambiguities))
    limit = min(available_slots, available_ambiguities)
    kept = generated[:limit]
    omitted = len(generated) - len(kept)
    limitations: list[str] = []
    if omitted:
        limitations.append(
            f"Semantic transformation candidates truncated to {len(kept)} "
            f"({omitted} omitted) to respect the CS-04 interpretation/ambiguity cap."
        )
    if not kept:
        return TransformationResult(spec, (), tuple(limitations), truncated=bool(omitted), omitted_count=omitted)

    final_spec = _build_final_spec(spec, kept)
    if check_types(final_spec):
        return TransformationResult(
            spec,
            (),
            ("Semantic transformations skipped because generated ASTs failed CS-04 type validation.",),
            truncated=False,
            omitted_count=0,
        )
    candidates = tuple(
        TransformationCandidate(
            category=candidate.category,
            ambiguity_id=candidate.ambiguity_id,
            option_id=ALTERNATIVE_OPTION,
            evidence_ids=candidate.evidence_ids,
            description=candidate.description,
            interpretation_id=candidate.interpretation_id,
            base_interpretation_id=candidate.base_interpretation.id,
        )
        for candidate in kept
    )
    return TransformationResult(
        final_spec,
        candidates,
        tuple(limitations),
        truncated=bool(omitted),
        omitted_count=omitted,
    )
