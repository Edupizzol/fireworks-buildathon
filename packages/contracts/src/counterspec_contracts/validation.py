"""Structural contract validation for CSL v1 payloads.

CS-01 owns JSON shape, strict scalar types, local node invariants, evidence
span integrity, reference existence/order, and explicit resource limits.
CS-04 owns semantic type inference, cross-interpretation output compatibility,
grounding intent, structural deduplication, and candidate capping.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError
from pydantic_core import PydanticCustomError

from .ast import Expr
from .errors import (
    ContractValidationError,
    ErrorCode,
    ValidationIssue,
    format_path,
    issue_from_pydantic,
)
from .limits import MAX_EXPR_DEPTH, MAX_EXPR_NODES
from .specification import (
    ProvenanceSidecar,
    Specification,
)

_UNARY_TYPES = {"neg", "abs", "not", "mul_const", "div_const", "round", "floor", "ceil"}
_BINARY_TYPES = {
    "add",
    "sub",
    "min",
    "max",
    "and",
    "or",
    "implies",
    "xor",
    "eq",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
}


class _DuplicateJSONKeyError(ValueError):
    def __init__(self, key: str):
        self.key = key
        super().__init__(f"duplicate JSON object key: {key!r}")


class _FloatLiteralError(ValueError):
    def __init__(self, token: str):
        self.token = token
        super().__init__(f"binary floating-point JSON literal is not allowed: {token!r}")


class _ConstantLiteralError(ValueError):
    def __init__(self, token: str):
        self.token = token
        super().__init__(f"non-finite JSON literal is not allowed: {token!r}")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJSONKeyError(key)
        result[key] = value
    return result


def _reject_float(token: str) -> Any:
    raise _FloatLiteralError(token)


def _reject_constant(token: str) -> Any:
    raise _ConstantLiteralError(token)


def strict_json_loads(text: str | bytes | bytearray) -> Any:
    """Parse JSON while rejecting duplicate keys and binary float literals."""

    return json.loads(
        text,
        object_pairs_hook=_no_duplicate_keys,
        parse_float=_reject_float,
        parse_constant=_reject_constant,
    )


def _issue(code: ErrorCode, path: str, message: str, **details: Any) -> ValidationIssue:
    return ValidationIssue(code=code, path=path, message=message, details=details)


def _children(expr: Expr) -> list[tuple[str, Expr]]:
    node_type = expr.type
    if node_type in _UNARY_TYPES:
        return [("arg", expr.arg)]  # type: ignore[union-attr]
    if node_type in _BINARY_TYPES:
        return [("left", expr.left), ("right", expr.right)]  # type: ignore[union-attr]
    if node_type == "ite":
        return [
            ("condition", expr.condition),  # type: ignore[union-attr]
            ("then_expr", expr.then_expr),  # type: ignore[union-attr]
            ("else_expr", expr.else_expr),  # type: ignore[union-attr]
        ]
    return []


def iter_expr_nodes(expr: Expr, path: str) -> list[tuple[Expr, str]]:
    """Return all nodes in an expression tree with their JSON-like paths."""

    nodes: list[tuple[Expr, str]] = [(expr, path)]
    for field_name, child in _children(expr):
        nodes.extend(iter_expr_nodes(child, f"{path}.{field_name}"))
    return nodes


def count_expr_nodes(expr: Expr) -> int:
    return 1 + sum(count_expr_nodes(child) for _, child in _children(expr))


def _resolved_depth(expr: Expr, definition_depths: Mapping[str, int]) -> int:
    if expr.type == "ref":
        return 1 + definition_depths.get(expr.id, 1)  # type: ignore[union-attr]
    child_depths = [_resolved_depth(child, definition_depths) for _, child in _children(expr)]
    return 1 + (max(child_depths) if child_depths else 0)


def _collect_refs(expr: Expr, path: str) -> list[tuple[str, str]]:
    refs: list[tuple[str, str]] = []
    for node, node_path in iter_expr_nodes(expr, path):
        if node.type == "ref":
            refs.append((node.id, node_path))  # type: ignore[union-attr]
    return refs


def _collect_vars(expr: Expr, path: str) -> list[tuple[str, str]]:
    vars_: list[tuple[str, str]] = []
    for node, node_path in iter_expr_nodes(expr, path):
        if node.type == "var":
            vars_.append((node.name, node_path))  # type: ignore[union-attr]
    return vars_


def _check_unique_ids(
    items: list[Any],
    base_path: str,
    label: str,
    issues: list[ValidationIssue],
) -> dict[str, int]:
    seen: dict[str, int] = {}
    for index, item in enumerate(items):
        if item.id in seen:
            issues.append(
                _issue(
                    ErrorCode.DUPLICATE_IDENTIFIER,
                    f"{base_path}[{index}].id",
                    f"duplicate {label} identifier {item.id!r}",
                    id=item.id,
                    first_index=seen[item.id],
                )
            )
        else:
            seen[item.id] = index
    return seen


def _find_cycles(edges: list[set[int]]) -> set[int]:
    state = [0] * len(edges)
    stack: list[int] = []
    cycle_nodes: set[int] = set()

    def visit(node: int) -> None:
        state[node] = 1
        stack.append(node)
        for neighbor in sorted(edges[node]):
            if state[neighbor] == 0:
                visit(neighbor)
            elif state[neighbor] == 1:
                start = stack.index(neighbor)
                cycle_nodes.update(stack[start:])
        stack.pop()
        state[node] = 2

    for index in range(len(edges)):
        if state[index] == 0:
            visit(index)
    return cycle_nodes


def collect_structural_issues(spec: Specification) -> list[ValidationIssue]:
    """Collect every CS-01 structural issue for a Pydantic-valid envelope."""

    issues: list[ValidationIssue] = []

    # 1. Unique identifiers inside ordered collections.
    _check_unique_ids(spec.definitions, "$.definitions", "definition", issues)
    _check_unique_ids(spec.source_evidence, "$.source_evidence", "evidence", issues)
    _check_unique_ids(spec.ambiguities, "$.ambiguities", "ambiguity", issues)
    _check_unique_ids(spec.assumptions, "$.assumptions", "assumption", issues)
    _check_unique_ids(spec.interpretations, "$.interpretations", "interpretation", issues)

    # 2. Domains must match declared inputs and respect primitive kinds.
    for name, decl in spec.inputs.items():
        domain = spec.domains.get(name)
        path = f"$.domains.{name}"
        if domain is None:
            issues.append(_issue(ErrorCode.INVALID_DOMAIN, path, f"input {name!r} has no domain"))
            continue
        if decl.kind == "bool":
            if domain.min is not None or domain.max is not None:
                issues.append(_issue(ErrorCode.INVALID_DOMAIN, path, "boolean domains must omit min and max"))
        else:
            if domain.min is None or domain.max is None:
                issues.append(_issue(ErrorCode.INVALID_DOMAIN, path, "numeric domains require both min and max"))
            elif domain.min > domain.max:
                issues.append(_issue(ErrorCode.INVALID_DOMAIN, path, "domain min must be <= max"))
    for name in spec.domains:
        if name not in spec.inputs:
            issues.append(_issue(ErrorCode.INVALID_DOMAIN, f"$.domains.{name}", f"domain {name!r} has no matching input"))

    # 3. Observable selection.
    observable_seen: set[str] = set()
    for index, name in enumerate(spec.observables):
        path = f"$.observables[{index}]"
        if name in observable_seen:
            issues.append(_issue(ErrorCode.INVALID_OBSERVABLE, path, f"duplicate observable {name!r}"))
        elif name not in spec.outputs:
            issues.append(_issue(ErrorCode.INVALID_OBSERVABLE, path, f"observable {name!r} is not a declared output"))
        observable_seen.add(name)

    # 4. Exact source evidence spans (Unicode code point offsets).
    evidence_ids: set[str] = set()
    for index, evidence in enumerate(spec.source_evidence):
        evidence_ids.add(evidence.id)
        path = f"$.source_evidence[{index}]"
        if evidence.start > evidence.end or evidence.end > len(spec.source):
            issues.append(
                _issue(
                    ErrorCode.INVALID_SPAN,
                    path,
                    "evidence span must satisfy 0 <= start <= end <= len(source)",
                    start=evidence.start,
                    end=evidence.end,
                    source_length=len(spec.source),
                )
            )
        elif spec.source[evidence.start : evidence.end] != evidence.quote:
            issues.append(
                _issue(
                    ErrorCode.EVIDENCE_QUOTE_MISMATCH,
                    path,
                    "evidence quote must equal source[start:end] exactly",
                    start=evidence.start,
                    end=evidence.end,
                )
            )

    # 5. Ambiguity evidence references.
    ambiguity_by_id: dict[str, Any] = {}
    for index, ambiguity in enumerate(spec.ambiguities):
        ambiguity_by_id.setdefault(ambiguity.id, ambiguity)
        for evidence_index, evidence_id in enumerate(ambiguity.evidence):
            if evidence_id not in evidence_ids:
                issues.append(
                    _issue(
                        ErrorCode.UNDEFINED_REFERENCE,
                        f"$.ambiguities[{index}].evidence[{evidence_index}]",
                        f"evidence {evidence_id!r} is not declared",
                        reference=evidence_id,
                    )
                )

    # 6. Named definition reference graph: existence, cycles, order.
    definition_index: dict[str, int] = {}
    for index, definition in enumerate(spec.definitions):
        definition_index.setdefault(definition.id, index)

    edges: list[set[int]] = [set() for _ in spec.definitions]
    refs_by_definition: list[list[tuple[str, str]]] = []
    for index, definition in enumerate(spec.definitions):
        refs = _collect_refs(definition.expr, f"$.definitions[{index}].expr")
        refs_by_definition.append(refs)
        for ref_id, node_path in refs:
            if ref_id not in definition_index:
                issues.append(
                    _issue(
                        ErrorCode.UNDEFINED_REFERENCE,
                        node_path,
                        f"reference {ref_id!r} does not name a definition",
                        reference=ref_id,
                    )
                )
            else:
                edges[index].add(definition_index[ref_id])

    cycle_nodes = _find_cycles(edges)
    for index in sorted(cycle_nodes):
        issues.append(
            _issue(
                ErrorCode.CYCLIC_REFERENCE,
                f"$.definitions[{index}].expr",
                f"definition {spec.definitions[index].id!r} participates in a reference cycle",
                definition_id=spec.definitions[index].id,
            )
        )

    for index, refs in enumerate(refs_by_definition):
        if index in cycle_nodes:
            continue
        for ref_id, node_path in refs:
            target_index = definition_index.get(ref_id)
            if target_index is not None and target_index > index:
                issues.append(
                    _issue(
                        ErrorCode.FORWARD_REFERENCE,
                        node_path,
                        f"definition {spec.definitions[index].id!r} references later definition {ref_id!r}",
                        definition_id=spec.definitions[index].id,
                        reference=ref_id,
                    )
                )

    # 7. Results may reference any definition, but not other results.
    for interp_index, interpretation in enumerate(spec.interpretations):
        for output_name, expr in interpretation.results.items():
            for ref_id, node_path in _collect_refs(
                expr, f"$.interpretations[{interp_index}].results.{output_name}"
            ):
                if ref_id not in definition_index:
                    issues.append(
                        _issue(
                            ErrorCode.UNDEFINED_REFERENCE,
                            node_path,
                            f"reference {ref_id!r} does not name a definition",
                            reference=ref_id,
                        )
                    )

    # 8. Variable references must name declared inputs.
    for index, definition in enumerate(spec.definitions):
        for name, node_path in _collect_vars(definition.expr, f"$.definitions[{index}].expr"):
            if name not in spec.inputs:
                issues.append(
                    _issue(
                        ErrorCode.UNDEFINED_INPUT,
                        node_path,
                        f"variable {name!r} is not a declared input",
                        input=name,
                    )
                )
    for interp_index, interpretation in enumerate(spec.interpretations):
        for output_name, expr in interpretation.results.items():
            for name, node_path in _collect_vars(
                expr, f"$.interpretations[{interp_index}].results.{output_name}"
            ):
                if name not in spec.inputs:
                    issues.append(
                        _issue(
                            ErrorCode.UNDEFINED_INPUT,
                            node_path,
                            f"variable {name!r} is not a declared input",
                            input=name,
                        )
                    )

    # 9. Interpretation decisions and results must be complete and well-scoped.
    ambiguity_ids = set(ambiguity_by_id)
    output_names = set(spec.outputs)
    for interp_index, interpretation in enumerate(spec.interpretations):
        decisions = interpretation.decisions
        for ambiguity_id, option in decisions.items():
            ambiguity = ambiguity_by_id.get(ambiguity_id)
            if ambiguity is None:
                issues.append(
                    _issue(
                        ErrorCode.INVALID_INTERPRETATION,
                        f"$.interpretations[{interp_index}].decisions.{ambiguity_id}",
                        f"decision references unknown ambiguity {ambiguity_id!r}",
                    )
                )
            elif option not in ambiguity.options:
                issues.append(
                    _issue(
                        ErrorCode.INVALID_INTERPRETATION,
                        f"$.interpretations[{interp_index}].decisions.{ambiguity_id}",
                        f"option {option!r} is not valid for ambiguity {ambiguity_id!r}",
                    )
                )
        missing_decisions = sorted(ambiguity_ids - set(decisions))
        if missing_decisions:
            issues.append(
                _issue(
                    ErrorCode.INVALID_INTERPRETATION,
                    f"$.interpretations[{interp_index}].decisions",
                    f"interpretation is missing decisions for {missing_decisions!r}",
                )
            )
        result_names = set(interpretation.results)
        missing_results = sorted(output_names - result_names)
        extra_results = sorted(result_names - output_names)
        if missing_results:
            issues.append(
                _issue(
                    ErrorCode.INVALID_INTERPRETATION,
                    f"$.interpretations[{interp_index}].results",
                    f"interpretation is missing outputs {missing_results!r}",
                )
            )
        if extra_results:
            issues.append(
                _issue(
                    ErrorCode.INVALID_INTERPRETATION,
                    f"$.interpretations[{interp_index}].results",
                    f"interpretation declares undeclared outputs {extra_results!r}",
                )
            )

    # 10. Expression size and depth budgets.
    definition_depths: dict[str, int] = {}
    total_nodes = 0
    max_depth = 0
    for definition in spec.definitions:
        total_nodes += count_expr_nodes(definition.expr)
        depth = _resolved_depth(definition.expr, definition_depths)
        definition_depths.setdefault(definition.id, depth)
        max_depth = max(max_depth, depth)
    for interpretation in spec.interpretations:
        for expr in interpretation.results.values():
            total_nodes += count_expr_nodes(expr)
            max_depth = max(max_depth, _resolved_depth(expr, definition_depths))

    if total_nodes > MAX_EXPR_NODES:
        issues.append(
            _issue(
                ErrorCode.AST_TOO_LARGE,
                "$",
                f"expression bundle has {total_nodes} nodes; maximum is {MAX_EXPR_NODES}",
                node_count=total_nodes,
                limit=MAX_EXPR_NODES,
            )
        )
    if max_depth > MAX_EXPR_DEPTH:
        issues.append(
            _issue(
                ErrorCode.AST_TOO_DEEP,
                "$",
                f"expression depth including references is {max_depth}; maximum is {MAX_EXPR_DEPTH}",
                depth=max_depth,
                limit=MAX_EXPR_DEPTH,
            )
        )

    return issues


def validate_spec(data: str | bytes | bytearray | Mapping[str, Any]) -> Specification:
    """Parse and validate a CSL v1 Specification, raising structured errors."""

    if isinstance(data, (str, bytes, bytearray)):
        try:
            raw = strict_json_loads(data)
        except _DuplicateJSONKeyError as exc:
            raise ContractValidationError(
                [
                    _issue(
                        ErrorCode.DUPLICATE_JSON_KEY,
                        "$",
                        str(exc),
                        key=exc.key,
                    )
                ]
            ) from exc
        except _FloatLiteralError as exc:
            raise ContractValidationError(
                [
                    _issue(
                        ErrorCode.BINARY_FLOAT_LITERAL,
                        "$",
                        str(exc),
                        literal=exc.token,
                    )
                ]
            ) from exc
        except _ConstantLiteralError as exc:
            raise ContractValidationError(
                [
                    _issue(
                        ErrorCode.BINARY_FLOAT_LITERAL,
                        "$",
                        str(exc),
                        literal=exc.token,
                    )
                ]
            ) from exc
        except json.JSONDecodeError as exc:
            raise ContractValidationError(
                [
                    _issue(
                        ErrorCode.INVALID_JSON,
                        "$",
                        f"invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}",
                    )
                ]
            ) from exc
    elif isinstance(data, Mapping):
        raw = data
    else:
        raise ContractValidationError(
            [_issue(ErrorCode.INVALID_CONTRACT, "$", "CSL payload must be a JSON object")]
        )

    if not isinstance(raw, Mapping):
        raise ContractValidationError(
            [_issue(ErrorCode.INVALID_CONTRACT, "$", "CSL payload must be a JSON object")]
        )

    try:
        spec = Specification.model_validate(raw)
    except ValidationError as exc:
        raise ContractValidationError([issue_from_pydantic(error) for error in exc.errors()]) from exc

    issues = collect_structural_issues(spec)
    if issues:
        raise ContractValidationError(issues)
    return spec


def validate_provenance_sidecar(
    data: str | bytes | bytearray | Mapping[str, Any],
    spec: Specification | None = None,
) -> ProvenanceSidecar:
    """Validate the optional extraction provenance sidecar.

    When ``spec`` is supplied, evidence/definition/interpretation/output
    references are checked for existence. Grounding intent remains CS-04's
    responsibility.
    """

    if isinstance(data, (str, bytes, bytearray)):
        try:
            raw = strict_json_loads(data)
        except (_DuplicateJSONKeyError, _FloatLiteralError, _ConstantLiteralError, json.JSONDecodeError) as exc:
            code = (
                ErrorCode.DUPLICATE_JSON_KEY
                if isinstance(exc, _DuplicateJSONKeyError)
                else ErrorCode.BINARY_FLOAT_LITERAL
                if isinstance(exc, (_FloatLiteralError, _ConstantLiteralError))
                else ErrorCode.INVALID_JSON
            )
            raise ContractValidationError([_issue(code, "$", str(exc))]) from exc
    elif isinstance(data, Mapping):
        raw = data
    else:
        raise ContractValidationError([_issue(ErrorCode.INVALID_CONTRACT, "$", "provenance must be a JSON object")])

    try:
        sidecar = ProvenanceSidecar.model_validate(raw)
    except ValidationError as exc:
        raise ContractValidationError([issue_from_pydantic(error) for error in exc.errors()]) from exc

    if spec is not None:
        issues: list[ValidationIssue] = []
        evidence_ids = {item.id for item in spec.source_evidence}
        definition_ids = {item.id for item in spec.definitions}
        interpretations = {item.id: item for item in spec.interpretations}
        for index, record in enumerate(sidecar.records):
            base = f"$.records[{index}]"
            if record.evidence_id not in evidence_ids:
                issues.append(
                    _issue(
                        ErrorCode.UNDEFINED_REFERENCE,
                        f"{base}.evidence_id",
                        f"evidence {record.evidence_id!r} is not declared",
                    )
                )
            if record.definition_id is not None and record.definition_id not in definition_ids:
                issues.append(
                    _issue(
                        ErrorCode.UNDEFINED_REFERENCE,
                        f"{base}.definition_id",
                        f"definition {record.definition_id!r} is not declared",
                    )
                )
            if record.interpretation_id is not None:
                interpretation = interpretations.get(record.interpretation_id)
                if interpretation is None:
                    issues.append(
                        _issue(
                            ErrorCode.UNDEFINED_REFERENCE,
                            f"{base}.interpretation_id",
                            f"interpretation {record.interpretation_id!r} is not declared",
                        )
                    )
                elif record.output is not None and record.output not in interpretation.results:
                    issues.append(
                        _issue(
                            ErrorCode.UNDEFINED_REFERENCE,
                            f"{base}.output",
                            f"output {record.output!r} is not produced by interpretation {record.interpretation_id!r}",
                        )
                    )
        if issues:
            raise ContractValidationError(issues)
    return sidecar


__all__ = [
    "collect_structural_issues",
    "count_expr_nodes",
    "iter_expr_nodes",
    "strict_json_loads",
    "validate_provenance_sidecar",
    "validate_spec",
]
