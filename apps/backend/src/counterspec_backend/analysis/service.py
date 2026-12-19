"""Stateless orchestration. Only trusted adapters and server-computed engine results enter here."""

from collections.abc import Callable
from dataclasses import dataclass
from itertools import combinations
from typing import Literal

from counterspec_contracts import (
    ContractValidationError, ErrorCode, Interpretation, ProvenanceSidecar, Specification,
    validate_provenance_sidecar, validate_spec,
)
from pydantic import ValidationError

from .. import engine, solver
from .adapters import (
    Adapters, AnalysisFailure, Answer, Clarification, Deadline, Dependency, ExportBundle,
    InputValues, ValidatedSpecification,
)

MAX_PAYLOAD_BYTES = 1 << 19  # Also bounds raw extractor output (per document).
DEFAULT_TIMEOUT_MS = 2_000
CLARIFICATION_RESERVE_MS = 100  # Leave request time to report incomplete comparisons and replay answers.


@dataclass(frozen=True, slots=True)
class Optimization:
    outcome: solver.MinimizationOutcome | Literal[solver.Status.REPLAY_FAILURE]
    reason: str | None = None
    result: solver.MinimizationResult | None = None


@dataclass(frozen=True, slots=True)
class Comparisons:
    partition: solver.EquivalencePartition
    pairs: tuple[solver.PairResult, ...]
    optimizations: dict[tuple[str, str], Optimization]


def unavailable(dependency: Dependency) -> AnalysisFailure:
    return AnalysisFailure("unavailable_dependency", f"No {dependency} adapter is configured", dependency=dependency)


def candidate(spec: Specification, interpretation_id: str) -> Interpretation:
    for item in spec.interpretations:
        if item.id == interpretation_id:
            return item
    raise AnalysisFailure("invalid_interpretation", "Interpretation ID is not declared")


def _read_extraction(raw: str | bytes) -> str | bytes:
    try:
        size = len(raw.encode("utf-8")) if isinstance(raw, str) else len(raw)
    except UnicodeError as exc:
        raise AnalysisFailure("dependency_failure", "Extractor returned invalid Unicode", dependency="extraction") from exc
    if size > MAX_PAYLOAD_BYTES:
        raise AnalysisFailure("dependency_failure", "Extractor document exceeds size limit", dependency="extraction")
    return raw


class Analysis:
    def __init__(self, adapters: Adapters, deadline: Deadline) -> None:
        self.adapters = adapters
        self.deadline = deadline

    def _call[T](self, dependency: Dependency, method: Callable[..., T], *args, **kwargs) -> T:
        self.deadline.require_time()
        try:
            result = method(*args, **kwargs, deadline=self.deadline)
        except TimeoutError as exc:
            raise AnalysisFailure("timeout", f"{dependency} timed out", dependency=dependency) from exc
        self.deadline.require_time()
        return result

    def validate(
        self, spec: Specification, provenance: ProvenanceSidecar | None = None,
    ) -> ValidatedSpecification:
        validator = self.adapters.semantic_validator
        if validator is None:
            raise unavailable("semantic_validation")
        result = self._call("semantic_validation", validator.validate, spec, provenance=provenance)
        normalized = result.specification.validate_contract()
        if normalized.source != spec.source:
            raise AnalysisFailure("dependency_failure", "Validator changed the original source", dependency="semantic_validation")
        self.deadline.require_time()
        return ValidatedSpecification(normalized, result.limitations, result.provenance)

    def extract(self, text: str, language: str = "en") -> tuple[ValidatedSpecification, ProvenanceSidecar | None]:
        extractor = self.adapters.extractor
        if extractor is None:
            raise unavailable("extraction")
        if self.adapters.semantic_validator is None:
            raise unavailable("semantic_validation")
        extracted = self._call("extraction", extractor.extract, text, language=language)
        spec = validate_spec(_read_extraction(extracted.specification_json))
        if spec.source != text:
            raise AnalysisFailure("invalid_specification", "Extracted source differs from submitted text", dependency="extraction")
        provenance = None
        if extracted.provenance_json is not None:
            provenance = validate_provenance_sidecar(_read_extraction(extracted.provenance_json), spec)
        validated = self.validate(spec, provenance)
        provenance = validated.provenance if validated.provenance is not None else provenance
        if provenance is not None:
            # Never emit a dangling link after normalization.
            provenance = validate_provenance_sidecar(
                provenance.model_dump(mode="json", exclude_none=True), validated.specification,
            )
        self.deadline.require_time()
        return ValidatedSpecification(validated.specification, (*extracted.limitations, *validated.limitations), provenance), provenance

    def evaluate(self, spec: Specification, interpretation_id: str, values: InputValues) -> engine.EvaluationResult:
        self.deadline.require_time()
        candidate(spec, interpretation_id)
        try:
            result = engine.evaluate(spec, interpretation_id, values)
        except engine.EvaluationError as exc:
            issue = exc.issue
            code = ("invalid_input" if issue.path.startswith("/inputs") else
                    "unsafe_evaluation" if issue.code is ErrorCode.OUT_OF_SAFE_INTEGER_RANGE else
                    "invalid_specification")
            raise AnalysisFailure(code, "Concrete evaluation failed", issues=(issue,)) from exc
        self.deadline.require_time()
        return result

    def compare(
        self, spec: Specification, ids: tuple[str, str] | None = None, *, minimize: bool = False, reserve_ms: int = 0,
        simplify: bool = False,
    ) -> Comparisons:
        if ids is not None:
            for item in ids:
                candidate(spec, item)
            if ids[0] == ids[1]:
                raise AnalysisFailure("invalid_interpretation", "Comparison requires two distinct IDs")
        pairs = (ids,) if ids is not None else combinations((item.id for item in spec.interpretations), 2)
        results = []
        trusted = []
        for pair in pairs:
            remaining = self.deadline.remaining_ms() - reserve_ms
            if remaining <= 0:
                reason = "Comparison budget exhausted" if reserve_ms else "Request deadline exhausted"
                result = _pair_failure(spec, pair, solver.Status.UNKNOWN, reason, timed_out=True)
            else:
                try:
                    if simplify:
                        result = solver.compare_pair(spec, *pair, timeout_ms=remaining, simplify=True)
                    else:
                        result = solver.compare_pair(spec, *pair, timeout_ms=remaining)
                except solver.VerificationError as exc:
                    result = _pair_failure(spec, pair, solver.Status.REPLAY_FAILURE, exc.reason)
                else:
                    if not self.deadline.remaining_ms() and result.status is not solver.Status.UNKNOWN:
                        result = _pair_failure(spec, pair, solver.Status.UNKNOWN, "Request deadline exhausted", timed_out=True)
                    else:
                        trusted.append(result)
            results.append(result)
        try:
            partition = solver.group_equivalent(spec, trusted)
        except solver.EvidenceConsistencyError as exc:
            raise AnalysisFailure("inconsistent_comparisons", "Server-computed comparison results conflict") from exc

        optimizations = {}
        if minimize:
            for result in results:
                if result.status is not solver.Status.DIVERGENT:
                    continue
                optimizations[result.interpretation_ids] = self._optimize(spec, result)
        return Comparisons(partition, tuple(results), optimizations)

    def _optimize(self, spec: Specification, result: solver.PairResult) -> Optimization:
        remaining = self.deadline.remaining_ms()
        if remaining:
            try:
                minimized = solver.minimize_counterexample(spec, result, timeout_ms=remaining)
            except solver.VerificationError as exc:
                return Optimization(solver.Status.REPLAY_FAILURE, exc.reason)
            if minimized.outcome is not solver.MinimizationOutcome.OPTIMAL or self.deadline.remaining_ms():
                return Optimization(minimized.outcome, minimized.fallback_reason, minimized)
        return Optimization(solver.MinimizationOutcome.TIMEOUT, "Request deadline exhausted before optimization completed")

    def clarify(self, comparisons: Comparisons, answers: tuple[Answer, ...]) -> Clarification:
        clarifier = self.adapters.clarifier
        if clarifier is None:
            raise unavailable("clarification")
        evidence = comparisons.partition
        ambiguities = {item.id: item.options for item in evidence.specification.ambiguities}
        if any(answer.option_id not in ambiguities.get(answer.ambiguity_id, ()) for answer in answers):
            raise AnalysisFailure("invalid_request", "Answer does not name a declared ambiguity and option")
        try:
            state = Clarification.model_validate(self._call("clarification", clarifier.clarify, evidence, answers))
        except ValidationError as exc:
            raise AnalysisFailure("dependency_failure", "Invalid clarification response", dependency="clarification") from exc
        ids = {item.id for item in evidence.specification.interpretations}
        viable = set(state.viable_ids)
        question = state.question
        verified_pairs = {frozenset(item.interpretation_ids) for item in comparisons.pairs if item.counterexample is not None}
        if (len(viable) != len(state.viable_ids) or not viable <= ids
                or tuple(step.answer for step in state.history) != answers
                or any(not set((*step.remaining_ids, *step.eliminated_ids)) <= ids for step in state.history)
                or (state.status == "QUESTION") != (question is not None)
                or (state.status == "RESOLVED" and not _one_class(evidence, viable))
                or (question is not None and (
                    not set(question.options) <= set(ambiguities.get(question.ambiguity_id, ()))
                    or (question.witness_pair is not None and (
                        not set(question.witness_pair) <= viable or frozenset(question.witness_pair) not in verified_pairs))))):
            raise AnalysisFailure("dependency_failure", "Clarification response is inconsistent with server evidence", dependency="clarification")
        return state

    def export(
        self, spec: Specification, interpretation_id: str, answers: tuple[Answer, ...],
    ) -> tuple[Specification, ExportBundle]:
        exporter = self.adapters.exporter
        if exporter is None:
            raise unavailable("export")
        confirmed = candidate(spec, interpretation_id)
        if answers and self.adapters.clarifier is None:
            raise unavailable("clarification")
        comparisons = self.compare(spec, reserve_ms=CLARIFICATION_RESERVE_MS if answers else 0)
        viable = {item.id for item in spec.interpretations}
        if answers:
            state = self.clarify(comparisons, answers)
            viable = set(state.viable_ids)
            if state.status != "RESOLVED":
                raise AnalysisFailure("unresolved_specification", "Clarification has not resolved the specification")
        if (interpretation_id not in viable or not _one_class(comparisons.partition, viable)
                or (len(viable) > 1 and set(spec.observables) != set(spec.outputs))):
            self.deadline.require_time()
            raise AnalysisFailure("unresolved_specification", "Confirm a single behavior across all declared outputs before export")
        # Preserve the normalized program and the selected interpretation's decisions.
        resolved = validate_spec({**spec.model_dump(mode="json"), "interpretations": [confirmed.model_dump(mode="json")]})
        inputs = tuple(pair.counterexample.inputs for pair in comparisons.pairs
                       if pair.counterexample is not None and interpretation_id in pair.interpretation_ids)
        try:
            bundle = ExportBundle.model_validate(self._call("export", exporter.export, resolved, interpretation_id, inputs))
        except ValidationError as exc:
            raise AnalysisFailure("dependency_failure", "Invalid export bundle", dependency="export") from exc
        for case in bundle.cases:
            self.deadline.require_time()
            try:
                actual = engine.evaluate(resolved, interpretation_id, case.inputs)
            except engine.EvaluationError as exc:
                raise AnalysisFailure("dependency_failure", "Export contains a case that cannot be evaluated", dependency="export") from exc
            if (case.expected.keys() != actual.outputs.keys() or any(
                type(case.expected[name]) is not type(value.value) or case.expected[name] != value.value
                for name, value in actual.outputs.items()
            )):
                raise AnalysisFailure("dependency_failure", "Exported expectation failed concrete replay", dependency="export")
        self.deadline.require_time()
        return resolved, bundle


def _one_class(partition: solver.EquivalencePartition, ids: set[str]) -> bool:
    return any(ids <= {member.id for member in group.members} for group in partition.classes)


def _pair_failure(
    spec: Specification, pair: tuple[str, str], status: solver.Status, reason: str, *, timed_out: bool = False,
) -> solver.PairResult:
    # No proof scope: these observations are never passed to the grouping engine as evidence.
    return solver.PairResult(status, pair, spec.domains, spec.observables, 0, reason, timed_out=timed_out)
