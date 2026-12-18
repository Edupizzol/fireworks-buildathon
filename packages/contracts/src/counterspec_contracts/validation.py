"""Public CSL validation entry points and structured error translation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ._structural import collect_structural_issues, count_expr_nodes, iter_expr_nodes
from ._wire import strict_json_loads, validate_document
from .errors import (
    ContractValidationError,
    ErrorCode,
    ValidationIssue,
    make_issue as _issue,
)
from .specification import ProvenanceSidecar, Specification

def validate_spec(data: str | bytes | bytearray | Mapping[str, Any]) -> Specification:
    """Parse and validate a CSL v1 Specification, raising structured errors."""
    return validate_document(Specification, data)


def validate_provenance_sidecar(
    data: str | bytes | bytearray | Mapping[str, Any],
    spec: Specification | None = None,
) -> ProvenanceSidecar:
    """Validate the optional sidecar and, if supplied, its references to spec."""
    sidecar = validate_document(ProvenanceSidecar, data)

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
