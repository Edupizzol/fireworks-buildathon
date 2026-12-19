"""Trust boundary for the CS-04/08/10/12 adapters."""

from collections.abc import Mapping
from dataclasses import dataclass
from time import monotonic_ns
from typing import Annotated, Literal, Protocol

from counterspec_contracts import (
    Identifier, MAX_AMBIGUITIES, MAX_INPUTS, MAX_INTERPRETATIONS, MAX_OUTPUTS,
    MAX_TEXT_LENGTH, ProvenanceSidecar, SafeInt, Specification, ValidationIssue,
)
from pydantic import BaseModel, ConfigDict, Field

from ..solver import EquivalencePartition

Mode = Literal["live", "fixture"]
Dependency = Literal["semantic_validation", "extraction", "clarification", "export"]
Failure = Literal[
    "invalid_request", "invalid_specification", "invalid_input", "invalid_interpretation",
    "missing_facts", "unsupported_specification", "unavailable_dependency", "dependency_failure",
    "timeout", "unresolved_specification", "unsafe_evaluation", "inconsistent_comparisons",
    "payload_too_large", "unsupported_media_type",
]
Text = Annotated[str, Field(min_length=1, max_length=MAX_TEXT_LENGTH)]
InputValues = Annotated[dict[Identifier, SafeInt | bool], Field(max_length=MAX_INPUTS)]
CandidateIDs = Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=MAX_INTERPRETATIONS)]


class AnalysisFailure(Exception):
    """An expected, public-safe failure. Do not include provider secrets in diagnostics."""

    def __init__(
        self, code: Failure, message: str, *, dependency: Dependency | None = None,
        issues: tuple[ValidationIssue, ...] = (), missing_facts: tuple[str, ...] = (),
    ) -> None:
        super().__init__(message)
        self.code = code
        self.dependency = dependency
        self.issues = issues
        self.missing_facts = missing_facts


@dataclass(frozen=True, slots=True)
class Deadline:
    end_ns: int

    @classmethod
    def start(cls, timeout_ms: int) -> "Deadline":
        return cls(monotonic_ns() + timeout_ms * 1_000_000)

    def remaining_ms(self) -> int:
        return max(0, (self.end_ns - monotonic_ns()) // 1_000_000)

    def require_time(self) -> int:
        remaining = self.remaining_ms()
        if not remaining:
            raise AnalysisFailure("timeout", "Request deadline exhausted")
        return remaining


@dataclass(frozen=True, slots=True)
class Extraction:
    specification_json: str | bytes
    provenance_json: str | bytes | None = None
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidatedSpecification:
    specification: Specification
    limitations: tuple[str, ...] = ()
    provenance: ProvenanceSidecar | None = None


class Extractor(Protocol):
    def extract(self, text: str, *, deadline: Deadline, language: str = "en") -> Extraction: ...


class SemanticValidator(Protocol):
    def validate(
        self, specification: Specification, *, provenance: ProvenanceSidecar | None, deadline: Deadline,
    ) -> ValidatedSpecification: ...


class AdapterModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, revalidate_instances="always")


class Answer(AdapterModel):
    ambiguity_id: Identifier
    option_id: Identifier


class Decision(AdapterModel):
    answer: Answer
    remaining_ids: CandidateIDs
    eliminated_ids: Annotated[tuple[Identifier, ...], Field(max_length=MAX_INTERPRETATIONS)]
    rationale: Text


class Question(AdapterModel):
    ambiguity_id: Identifier
    prompt: Text
    options: Annotated[tuple[Identifier, ...], Field(min_length=2, max_length=8)]
    witness_pair: tuple[Identifier, Identifier] | None = None


class Clarification(AdapterModel):
    status: Literal["QUESTION", "RESOLVED", "INCONCLUSIVE"]
    viable_ids: CandidateIDs
    history: Annotated[tuple[Decision, ...], Field(max_length=MAX_AMBIGUITIES)] = ()
    question: Question | None = None
    limitations: tuple[Text, ...] = ()


class Clarifier(Protocol):
    def clarify(
        self, evidence: EquivalencePartition, answers: tuple[Answer, ...], *, deadline: Deadline,
    ) -> Clarification: ...


class GoldenCase(AdapterModel):
    id: Identifier
    inputs: InputValues
    expected: Annotated[dict[Identifier, SafeInt | bool], Field(max_length=MAX_OUTPUTS)]


class ExportBundle(AdapterModel):
    summary: Text
    signature: Text
    precision_notes: Text
    cases: Annotated[tuple[GoldenCase, ...], Field(min_length=1, max_length=64)]
    pytest_source: Annotated[str, Field(min_length=1, max_length=65536)]


class Exporter(Protocol):
    def export(
        self, specification: Specification, interpretation_id: str,
        witness_inputs: tuple[Mapping[str, int | bool], ...], *, deadline: Deadline,
    ) -> ExportBundle: ...


@dataclass(frozen=True, slots=True)
class Adapters:
    mode: Mode = "live"
    extractor: Extractor | None = None
    semantic_validator: SemanticValidator | None = None
    clarifier: Clarifier | None = None
    exporter: Exporter | None = None
