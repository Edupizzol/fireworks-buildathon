"""CSL v1 Specification IR, source evidence, assumptions, and provenance."""

from __future__ import annotations

import json
from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, Any, Literal, Self, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from pydantic_core import PydanticCustomError

from ._structural import collect_structural_issues
from ._wire import strict_json_loads, validate_document
from .ast import Expr
from .errors import ErrorCode
from .limits import (
    MAX_AMBIGUITIES,
    MAX_ASSUMPTIONS,
    MAX_DEFINITIONS,
    MAX_EVIDENCE,
    MAX_INPUTS,
    MAX_INTERPRETATIONS,
    MAX_OUTPUTS,
    MAX_PROVENANCE_RECORDS,
    MAX_SOURCE_LENGTH,
    MAX_TEXT_LENGTH,
)
from .primitives import (
    AssumptionOrigin,
    Identifier,
    NonNegativeSafeInt,
    PrimitiveKind,
    SafeInt,
    Scale,
    Unit,
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


_T = TypeVar("_T")
_Array = Annotated[
    tuple[_T, ...],
    BeforeValidator(lambda value: tuple(value) if isinstance(value, list) else value),
]
# Draft 2020-12 validates map keys via propertyNames, including length constraints.
_IDENTIFIER_SCHEMA = TypeAdapter(Identifier).json_schema()
# Python/ECMAScript regex '$' can match before a final newline; require the true end.
_IDENTIFIER_SCHEMA["pattern"] = _IDENTIFIER_SCHEMA["pattern"].removesuffix("$") + r"(?![\s\S])"
_IdentifierMap = Annotated[
    Mapping[Identifier, _T],
    BeforeValidator(lambda value: dict(value) if isinstance(value, Mapping) else value),
    AfterValidator(MappingProxyType),
    PlainSerializer(dict),
    Field(json_schema_extra={"propertyNames": _IDENTIFIER_SCHEMA}),
]


class _Document(_Model):
    @classmethod
    def model_validate_json(cls, json_data: str | bytes | bytearray, **kwargs: Any) -> Self:
        """Use the strict decoder rather than Pydantic's permissive JSON parser."""
        return cls.model_validate(strict_json_loads(json_data), **kwargs)


def _check_typed_metadata(kind: PrimitiveKind, unit: Unit | None, scale: int | None) -> None:
    if kind == "bool":
        if unit is not None:
            raise PydanticCustomError(ErrorCode.INVALID_UNIT.value, "boolean declarations are unitless")
        if scale is not None:
            raise PydanticCustomError(ErrorCode.INVALID_SCALE.value, "boolean declarations have no scale")
        return

    if unit is None:
        raise PydanticCustomError(ErrorCode.MISSING_UNIT.value, f"{kind} declarations require a unit")
    if kind == "int":
        if scale is not None:
            raise PydanticCustomError(ErrorCode.INVALID_SCALE.value, "int declarations must not declare a scale")
    else:
        if scale is None:
            raise PydanticCustomError(ErrorCode.INVALID_SCALE.value, "decimal declarations require a scale")


class _TypedDecl(_Model):
    kind: PrimitiveKind
    unit: Unit | None = None
    scale: Scale | None = None

    @model_validator(mode="after")
    def _validate_metadata(self) -> "_TypedDecl":
        _check_typed_metadata(self.kind, self.unit, self.scale)
        return self


class InputDecl(_TypedDecl):
    """A typed, unit-aware input variable declaration.

    Bounds live in the top-level ``domains`` map so declarations and domains
    remain separately inspectable by semantic validation (CS-04).
    """


class OutputDecl(_TypedDecl):
    """A typed, unit-aware observable output declaration."""


class InputDomain(_Model):
    """Bounded numeric domain, or an empty object for a boolean input.

    Numeric bounds are inclusive and expressed in the same representation as
    the input: raw integers for ``int`` and scaled ticks for ``decimal``.
    Boolean inputs use the implicit domain ``{false, true}`` and therefore
    omit both bounds.
    """

    min: SafeInt | None = None
    max: SafeInt | None = None

    @model_validator(mode="after")
    def _validate_bounds(self) -> "InputDomain":
        if (self.min is None) != (self.max is None):
            raise PydanticCustomError(ErrorCode.INVALID_DOMAIN.value, "numeric domains require both min and max")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise PydanticCustomError(ErrorCode.INVALID_DOMAIN.value, "domain min must be less than or equal to max")
        return self


class Definition(_Model):
    """A named, immutable expression definition shared by all interpretations."""

    id: Identifier
    expr: Expr


class Ambiguity(_Model):
    """An explicit interpretation choice backed by source evidence."""

    id: Identifier
    options: _Array[Identifier] = Field(min_length=2, max_length=8)
    evidence: _Array[Identifier] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def _validate_options(self) -> "Ambiguity":
        if len(set(self.options)) != len(self.options):
            raise PydanticCustomError(ErrorCode.INVALID_AMBIGUITY.value, "ambiguity options must be unique")
        if len(set(self.evidence)) != len(self.evidence):
            raise PydanticCustomError(ErrorCode.INVALID_AMBIGUITY.value, "ambiguity evidence IDs must be unique")
        return self


class Assumption(_Model):
    """A shared, visible assumption; distinct from a candidate interpretation."""

    id: Identifier
    origin: AssumptionOrigin
    text: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=MAX_TEXT_LENGTH)]


class SourceEvidence(_Model):
    """An exact span in the original source text.

    ``start`` and ``end`` are zero-based Unicode code point offsets with an
    exclusive end. ``quote`` must equal ``source[start:end]`` exactly.
    """

    id: Identifier
    start: NonNegativeSafeInt
    end: NonNegativeSafeInt
    quote: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=MAX_SOURCE_LENGTH)]


class Interpretation(_Model):
    """One candidate formal reading of the shared specification."""

    id: Identifier
    decisions: _IdentifierMap[Identifier] = Field(default_factory=dict, validate_default=True)
    results: _IdentifierMap[Expr] = Field(min_length=1)


class Specification(_Document):
    """The closed, versioned CSL v1 envelope shared by every candidate."""

    csl_version: Literal["csl/1"]
    source: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=MAX_SOURCE_LENGTH)]
    inputs: _IdentifierMap[InputDecl] = Field(min_length=1, max_length=MAX_INPUTS)
    domains: _IdentifierMap[InputDomain] = Field(min_length=1, max_length=MAX_INPUTS)
    outputs: _IdentifierMap[OutputDecl] = Field(min_length=1, max_length=MAX_OUTPUTS)
    observables: _Array[Identifier] = Field(min_length=1, max_length=MAX_OUTPUTS)
    assumptions: _Array[Assumption] = Field(max_length=MAX_ASSUMPTIONS)
    source_evidence: _Array[SourceEvidence] = Field(max_length=MAX_EVIDENCE)
    definitions: _Array[Definition] = Field(max_length=MAX_DEFINITIONS)
    ambiguities: _Array[Ambiguity] = Field(max_length=MAX_AMBIGUITIES)
    interpretations: _Array[Interpretation] = Field(min_length=1, max_length=MAX_INTERPRETATIONS)

    @model_validator(mode="after")
    def _validate_structure(self) -> Self:
        issues = collect_structural_issues(self)
        if issues:
            raise ValidationError.from_exception_data(type(self).__name__, [
                {
                    "type": PydanticCustomError(
                        issue.code.value, "{path}: {message}",
                        {"path": issue.path, "message": issue.message, "contract_issue": issue},
                    ),
                    "loc": (),
                    "input": None,
                }
                for issue in issues
            ])
        return self

    def to_json(self, *, indent: int | None = 2) -> str:
        """Serialize canonically without null-valued optional fields."""

        payload = self.model_dump(mode="json", exclude_none=True)
        text = json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=indent)
        return text + ("\n" if indent is not None else "")

    @classmethod
    def from_json(cls, text: str | bytes | bytearray) -> "Specification":
        """Parse and fully validate a CSL v1 JSON payload."""

        return validate_document(cls, text)

    def validate_contract(self) -> "Specification":
        """Re-run the full contract validator against this object."""

        return validate_document(type(self), self.model_dump(mode="json", exclude_none=True))


class ProvenanceRecord(_Model):
    """A public-safe link from a source fact to an AST location.

    The core Specification envelope stays compact; live extraction can return
    this sidecar alongside it. CS-04/CS-08 validate that the quoted fact
    supports the normalized value.
    """

    id: Identifier
    kind: Literal["threshold", "rate", "unit", "condition", "assumption"]
    evidence_id: Identifier
    definition_id: Identifier | None = None
    interpretation_id: Identifier | None = None
    output: Identifier | None = None
    ast_path: _Array[NonNegativeSafeInt] | None = None
    note: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=MAX_TEXT_LENGTH)] | None = None

    @model_validator(mode="after")
    def _require_target(self) -> "ProvenanceRecord":
        has_definition = self.definition_id is not None
        has_result = self.interpretation_id is not None and self.output is not None
        has_path = self.ast_path is not None
        if not (has_definition or has_result or has_path):
            raise PydanticCustomError(
                ErrorCode.INVALID_PROVENANCE.value,
                "provenance record needs a definition_id, interpretation_id+output, or ast_path",
            )
        if (self.interpretation_id is None) != (self.output is None):
            raise PydanticCustomError(
                ErrorCode.INVALID_PROVENANCE.value,
                "interpretation_id and output must be provided together",
            )
        return self


class ProvenanceSidecar(_Document):
    """Optional sidecar returned by live extraction alongside a Specification."""

    csl_version: Literal["csl/1"]
    records: _Array[ProvenanceRecord] = Field(min_length=1, max_length=MAX_PROVENANCE_RECORDS)

    @model_validator(mode="after")
    def _unique_ids(self) -> "ProvenanceSidecar":
        ids = [record.id for record in self.records]
        if len(set(ids)) != len(ids):
            raise PydanticCustomError(ErrorCode.DUPLICATE_IDENTIFIER.value, "provenance record IDs must be unique")
        return self


__all__ = [
    "Ambiguity",
    "Assumption",
    "Definition",
    "InputDecl",
    "InputDomain",
    "Interpretation",
    "OutputDecl",
    "ProvenanceRecord",
    "ProvenanceSidecar",
    "SourceEvidence",
    "Specification",
]
