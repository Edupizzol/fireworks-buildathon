"""Structured contract validation errors.

CSL validation never relies on opaque exception strings. Every rejection is
reported as one or more :class:`ValidationIssue` objects with a stable code,
a JSON-path-like location, and a human-readable message.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Iterable, Sequence

from pydantic import BaseModel, ConfigDict, Field
from pydantic_core import ErrorDetails


class ErrorCode(str, Enum):
    """Stable error classifications shared by CS-01 and downstream stages."""

    INVALID_JSON = "invalid_json"
    DUPLICATE_JSON_KEY = "duplicate_json_key"
    BINARY_FLOAT_LITERAL = "binary_float_literal"
    UNKNOWN_VERSION = "unknown_version"
    UNKNOWN_FIELD = "unknown_field"
    UNKNOWN_OPERATOR = "unknown_operator"
    MISSING_FIELD = "missing_field"
    INVALID_TYPE = "invalid_type"
    INVALID_NUMBER = "invalid_number"
    OUT_OF_SAFE_INTEGER_RANGE = "out_of_safe_integer_range"
    MISSING_UNIT = "missing_unit"
    INVALID_UNIT = "invalid_unit"
    INVALID_SCALE = "invalid_scale"
    INVALID_ROUNDING_MODE = "invalid_rounding_mode"
    DIVISION_BY_ZERO = "division_by_zero"
    INVALID_DIVISOR = "invalid_divisor"
    INVALID_STEP = "invalid_step"
    INVALID_DOMAIN = "invalid_domain"
    DUPLICATE_IDENTIFIER = "duplicate_identifier"
    UNDEFINED_REFERENCE = "undefined_reference"
    UNDEFINED_INPUT = "undefined_input"
    FORWARD_REFERENCE = "forward_reference"
    CYCLIC_REFERENCE = "cyclic_reference"
    INVALID_SPAN = "invalid_span"
    EVIDENCE_QUOTE_MISMATCH = "evidence_quote_mismatch"
    INVALID_OBSERVABLE = "invalid_observable"
    INVALID_AMBIGUITY = "invalid_ambiguity"
    INVALID_INTERPRETATION = "invalid_interpretation"
    INCOMPATIBLE_OUTPUT_SCHEMA = "incompatible_output_schema"
    RESOURCE_LIMIT = "resource_limit"
    AST_TOO_DEEP = "ast_too_deep"
    AST_TOO_LARGE = "ast_too_large"
    INVALID_PROVENANCE = "invalid_provenance"
    INVALID_CONTRACT = "invalid_contract"


class ValidationIssue(BaseModel):
    """A single structured rejection produced by contract validation."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    code: ErrorCode
    path: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def make_issue(code: ErrorCode, path: str, message: str, **details: Any) -> ValidationIssue:
    return ValidationIssue(code=code, path=path, message=message, details=details)


class ContractValidationError(ValueError):
    """Raised when a CSL payload fails structural contract validation."""

    def __init__(self, issues: Iterable[ValidationIssue]):
        self.issues: tuple[ValidationIssue, ...] = tuple(issues)
        summary = "; ".join(f"{issue.code.value} at {issue.path}: {issue.message}" for issue in self.issues)
        super().__init__(summary or "CSL contract validation failed")

    def to_payload(self) -> dict[str, Any]:
        return {
            "error": "contract_validation_failed",
            "issues": [issue.to_json() for issue in self.issues],
        }


def format_path(loc: Sequence[Any]) -> str:
    """Render a Pydantic location tuple as a compact JSON path."""

    path = "$"
    for part in loc:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}"
    return path


def _loc_has(loc: Sequence[Any], name: str) -> bool:
    return any(str(part) == name for part in loc)


def _last_loc(loc: Sequence[Any]) -> str:
    return str(loc[-1]) if loc else ""


def issue_from_pydantic(error: ErrorDetails) -> ValidationIssue:
    """Translate a Pydantic v2 error into a stable CSL issue."""

    loc = tuple(error.get("loc", ()))
    err_type = str(error.get("type", "value_error"))
    msg = str(error.get("msg", "invalid value"))
    ctx = dict(error.get("ctx") or {})
    last = _last_loc(loc)
    if isinstance(issue := ctx.get("contract_issue"), ValidationIssue):
        return issue

    # Custom errors raised by our model validators use the ErrorCode value as
    # their Pydantic error type.
    try:
        code = ErrorCode(err_type)
    except ValueError:
        code = None

    if code is None:
        if err_type == "extra_forbidden":
            code = ErrorCode.UNKNOWN_FIELD
        elif err_type == "missing":
            code = ErrorCode.MISSING_FIELD
        elif err_type in {"union_tag_invalid", "union_tag_not_found"}:
            code = ErrorCode.MISSING_FIELD if err_type == "union_tag_not_found" else ErrorCode.UNKNOWN_OPERATOR
            loc += ("type",)
        elif err_type == "literal_error":
            if last == "csl_version":
                code = ErrorCode.UNKNOWN_VERSION
            elif last == "type":
                code = ErrorCode.UNKNOWN_OPERATOR
            elif last == "mode":
                code = ErrorCode.INVALID_ROUNDING_MODE
            elif last == "kind":
                code = ErrorCode.INVALID_TYPE
            else:
                code = ErrorCode.INVALID_TYPE
        elif err_type in {"int_type", "int_parsing"}:
            if isinstance(error.get("input"), bool):
                code = ErrorCode.INVALID_TYPE
            elif any(
                _loc_has(loc, field)
                for field in ("value", "factor", "min", "max", "divisor", "step", "start", "end", "scale", "target_scale")
            ):
                code = ErrorCode.INVALID_NUMBER
            else:
                code = ErrorCode.INVALID_TYPE
        elif err_type in {"bool_type", "bool_parsing"}:
            code = ErrorCode.INVALID_TYPE
        elif err_type in {"string_type", "string_parsing"}:
            if _loc_has(loc, "unit"):
                code = ErrorCode.INVALID_UNIT
            elif any(
                _loc_has(loc, field)
                for field in ("value", "factor", "min", "max", "divisor", "step", "start", "end", "scale", "target_scale")
            ):
                code = ErrorCode.INVALID_NUMBER
            else:
                code = ErrorCode.INVALID_TYPE
        elif err_type in {"string_too_short", "string_too_long", "string_pattern_mismatch"}:
            if last == "unit":
                code = ErrorCode.INVALID_UNIT
            elif last == "quote":
                code = ErrorCode.INVALID_SPAN
            else:
                code = ErrorCode.INVALID_CONTRACT
        elif err_type in {"greater_than", "greater_than_equal", "less_than", "less_than_equal"}:
            if _loc_has(loc, "scale") or _loc_has(loc, "target_scale"):
                code = ErrorCode.INVALID_SCALE
            elif _loc_has(loc, "step"):
                code = ErrorCode.INVALID_STEP
            elif _loc_has(loc, "divisor"):
                code = ErrorCode.INVALID_DIVISOR
            elif _loc_has(loc, "min") or _loc_has(loc, "max"):
                code = ErrorCode.INVALID_DOMAIN
            elif _loc_has(loc, "value") or _loc_has(loc, "factor"):
                code = ErrorCode.OUT_OF_SAFE_INTEGER_RANGE
            elif _loc_has(loc, "start") or _loc_has(loc, "end"):
                code = ErrorCode.INVALID_SPAN
            else:
                code = ErrorCode.INVALID_NUMBER
        elif err_type in {"too_long"}:
            code = ErrorCode.RESOURCE_LIMIT
        elif err_type in {"too_short"}:
            if _loc_has(loc, "ambiguities"):
                code = ErrorCode.INVALID_AMBIGUITY
            elif _loc_has(loc, "interpretations"):
                code = ErrorCode.INVALID_INTERPRETATION
            elif _loc_has(loc, "observables"):
                code = ErrorCode.INVALID_OBSERVABLE
            elif _loc_has(loc, "quote"):
                code = ErrorCode.INVALID_SPAN
            else:
                code = ErrorCode.INVALID_CONTRACT
        elif err_type in {"dict_type", "list_type", "model_type", "model_attributes_type", "tuple_type"}:
            code = ErrorCode.INVALID_TYPE
        elif err_type == "json_invalid":
            code = ErrorCode.INVALID_JSON
        else:
            code = ErrorCode.INVALID_CONTRACT

    details: dict[str, Any] = {"pydantic_type": err_type}
    if ctx:
        details["context"] = {k: str(v) for k, v in ctx.items()}
    return ValidationIssue(
        code=code,
        path=format_path(loc),
        message=msg,
        details=details,
    )
