"""OpenAPI request/response types for CS-09; CSL retains its own contract models."""

from fractions import Fraction
from typing import Annotated, Literal

from counterspec_contracts import (
    Ambiguity, Definition, Identifier, InputDecl, InputDomain, Interpretation, MAX_AMBIGUITIES,
    MAX_SOURCE_LENGTH, OutputDecl, ProvenanceSidecar, SourceEvidence, Specification, ValidationIssue,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .. import engine, solver
from ..analysis.adapters import Answer, Clarification, Dependency, ExportBundle, Failure, InputValues, Mode
from ..analysis.service import Comparisons, Optimization
from ..impact import DEFAULT_SEED, MAX_SAMPLES, MAX_SEED, Simulation


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ErrorResponse(Message):
    error: Failure
    message: str
    mode: Mode | None = None
    dependency: Dependency | None = None
    issues: tuple[ValidationIssue, ...] = ()
    missing_facts: tuple[str, ...] = ()


class AnalyzeRequest(Message):
    text: Annotated[str, Field(min_length=1, max_length=MAX_SOURCE_LENGTH)]
    minimize: bool = False
    language: Literal["en", "pt-BR"] = "en"

    @field_validator("text")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("requirements must not be blank")
        return value


class SpecRequest(Message):
    specification: Specification


class InspectRequest(SpecRequest):
    interpretation_id: Identifier


class CompareRequest(SpecRequest):
    interpretation_ids: Annotated[list[Identifier], Field(min_length=2, max_length=2)] | None = None
    minimize: bool = False


class EvaluateRequest(InspectRequest):
    inputs: InputValues


class SimulateRequest(SpecRequest):
    interpretation_ids: Annotated[list[Identifier], Field(min_length=2, max_length=2)]
    seed: Annotated[int, Field(ge=0, le=MAX_SEED)] = DEFAULT_SEED
    sample_count: Annotated[int, Field(ge=1, le=MAX_SAMPLES)] = MAX_SAMPLES


class ClarifyRequest(SpecRequest):
    answers: Annotated[list[Answer], Field(max_length=MAX_AMBIGUITIES)] = Field(default_factory=list)


class ExportRequest(ClarifyRequest):
    interpretation_id: Identifier


class Result(Message):
    mode: Mode
    limitations: tuple[str, ...] = ()


class SimulateResponse(Result):
    simulation: Simulation


class InspectResponse(Result):
    interpretation: Interpretation
    source: str
    source_evidence: tuple[SourceEvidence, ...]
    ambiguities: tuple[Ambiguity, ...]
    definitions: tuple[Definition, ...]
    inputs: dict[str, InputDecl]
    domains: dict[str, InputDomain]
    outputs: dict[str, OutputDecl]
    observables: tuple[str, ...]


class Evaluation(Message):
    interpretation_id: Identifier
    outputs: dict[str, engine.Value]
    observables: tuple[str, ...]
    trace: tuple[engine.TraceStep, ...]

    @classmethod
    def from_run(cls, run: engine.EvaluationResult) -> "Evaluation":
        return cls(interpretation_id=run.interpretation_id, outputs=dict(run.outputs),
                   observables=run.observables, trace=run.trace)


class Witness(Message):
    inputs: InputValues
    evaluations: tuple[Evaluation, Evaluation]
    differing_observables: tuple[str, ...]

    @classmethod
    def from_counterexample(cls, witness: solver.Counterexample | None) -> "Witness | None":
        if witness is None:
            return None
        return cls(inputs=dict(witness.inputs),
                   evaluations=(Evaluation.from_run(witness.evaluations[0]), Evaluation.from_run(witness.evaluations[1])),
                   differing_observables=witness.differing_observables)


class EvaluateResponse(Result):
    domains: dict[str, InputDomain]
    evaluation: Evaluation


class Scores(Message):
    changed_inputs: int | None
    threshold_distance: Fraction | None
    magnitude: Fraction
    tie_break: tuple[int, ...]


class Minimized(Message):
    outcome: solver.MinimizationOutcome | Literal[solver.Status.REPLAY_FAILURE]
    fallback_reason: str | None = None
    selected: Witness | None = None
    minimality_proven: bool = False
    before: Scores | None = None
    after: Scores | None = None

    @classmethod
    def from_optimization(cls, optimization: Optimization) -> "Minimized":
        result = optimization.result
        return cls(
            outcome=optimization.outcome, fallback_reason=optimization.reason,
            selected=Witness.from_counterexample(result.selected) if result and result.minimality_proven else None,
            minimality_proven=bool(result and result.minimality_proven),
            before=Scores.model_validate(result.before, from_attributes=True) if result else None,
            after=Scores.model_validate(result.after, from_attributes=True) if result else None,
        )


class Pair(Message):
    interpretation_ids: tuple[str, str]
    status: solver.Status
    timed_out: bool
    reason: str | None = None
    solver_elapsed_ms: float
    counterexample: Witness | None = None
    minimization: Minimized | None = None


class Class(Message):
    representative_id: str
    member_ids: tuple[str, ...]


class Relationship(Message):
    interpretation_ids: tuple[str, str]
    kind: solver.RelationshipKind


class ComparisonReport(Message):
    scope_id: str
    domains: dict[str, InputDomain]
    observables: tuple[str, ...]
    pairs: tuple[Pair, ...]
    classes: tuple[Class, ...]
    relationships: tuple[Relationship, ...]
    unresolved_pairs: tuple[tuple[str, str], ...]

    @classmethod
    def from_comparisons(cls, comparisons: Comparisons) -> "ComparisonReport":
        partition = comparisons.partition
        return cls(
            scope_id=partition.scope_id, domains=dict(partition.specification.domains),
            observables=partition.specification.observables,
            pairs=tuple(Pair(
                interpretation_ids=pair.interpretation_ids, status=pair.status, timed_out=pair.timed_out,
                reason=pair.reason, solver_elapsed_ms=pair.solver_elapsed_ms, counterexample=Witness.from_counterexample(pair.counterexample),
                minimization=Minimized.from_optimization(opt) if (opt := comparisons.optimizations.get(pair.interpretation_ids)) else None,
            ) for pair in comparisons.pairs),
            classes=tuple(Class(representative_id=group.representative_id, member_ids=tuple(item.id for item in group.members))
                          for group in partition.classes),
            relationships=tuple(Relationship(interpretation_ids=item.interpretation_ids, kind=item.kind)
                                for item in partition.relationships),
            unresolved_pairs=partition.unresolved_pairs,
        )


class CompareResponse(Result):
    comparison: ComparisonReport


class AnalyzeResponse(CompareResponse):
    specification: Specification
    provenance: ProvenanceSidecar | None = None


class ClarifyResponse(CompareResponse):
    clarification: Clarification


class ExportResponse(Result):
    specification: Specification
    interpretation_id: Identifier
    bundle: ExportBundle
