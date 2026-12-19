"""CS-04 interpretation graph, static validation and CS-09 adapter."""

import json
from base64 import b32encode
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from counterspec_contracts import (
    MAX_INTERPRETATIONS, ContractValidationError, ErrorCode, Interpretation,
    ProvenanceSidecar, Specification, ValidationIssue, validate_spec,
)

from ..analysis.adapters import AnalysisFailure, Deadline, ValidatedSpecification
from ._provenance import verify_provenance
from ._typing import check_types
from .transformations import TransformationCandidate, TransformationResult, apply_semantic_transformations

# Independent work budget for the in-process, decoded draft pool (not a CSL wire limit).
MAX_DRAFT_CANDIDATES = 64


@dataclass(frozen=True, slots=True)
class CandidateNode:
    id: str
    original_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DecisionBranch:
    ambiguity_id: str
    option_id: str
    evidence_ids: tuple[str, ...]
    candidate_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class InterpretationGraph:
    candidates: tuple[CandidateNode, ...]
    branches: tuple[DecisionBranch, ...]
    duplicate_count: int
    omitted_candidate_ids: tuple[str, ...]

    @property
    def truncated(self) -> bool:
        return bool(self.omitted_candidate_ids)


@dataclass(frozen=True, slots=True, kw_only=True)
class SemanticResult(ValidatedSpecification):
    graph: InterpretationGraph


def _identifier(candidate: Interpretation) -> str:
    body = json.dumps(candidate.model_dump(mode='json', exclude={'id'}, exclude_none=True),
                      sort_keys=True, separators=(',', ':'))
    digest = b32encode(sha256(body.encode('ascii')).digest()).decode('ascii').rstrip('=').lower()
    return f'candidate-{digest}'


def _reject(*issues: ValidationIssue) -> AnalysisFailure:
    return AnalysisFailure('invalid_specification', 'CSL validation failed', issues=issues,
                           dependency='semantic_validation')


def _normalize(
    spec: Specification, candidates: tuple[Interpretation, ...], *,
    provenance: ProvenanceSidecar | None, deadline: Deadline,
) -> SemanticResult:
    records = verify_provenance(spec, candidates, provenance) if provenance is not None else ()
    by_id: dict[str, Interpretation] = {}
    original_ids: dict[str, list[str]] = defaultdict(list)
    aliases = {}
    for candidate in candidates:
        deadline.require_time()
        key = _identifier(candidate)
        aliases[candidate.id] = key
        original_ids[key].append(candidate.id)
        if key not in by_id:
            by_id[key] = candidate.model_copy(update={'id': key})
    ordered = sorted(by_id)
    kept, omitted = ordered[:MAX_INTERPRETATIONS], tuple(ordered[MAX_INTERPRETATIONS:])
    final = spec.model_copy(update={'interpretations': tuple(by_id[key] for key in kept)}).validate_contract()
    retained = set(kept)
    remapped = []
    for record in sorted(records, key=lambda item: item.id):
        if record.interpretation_id is None:
            remapped.append(record)
        elif (key := aliases[record.interpretation_id]) in retained:
            remapped.append(record.model_copy(update={'interpretation_id': key}))
    normalized_provenance = ProvenanceSidecar(csl_version='csl/1', records=tuple(remapped)) if remapped else None
    duplicate_count = len(candidates) - len(ordered)
    limitations = []
    if omitted:
        limitations.append(f'Candidate set truncated to {MAX_INTERPRETATIONS}; '
                           f'{len(omitted)} unique candidates omitted (including their candidate provenance).')
    graph = InterpretationGraph(
        candidates=tuple(CandidateNode(key, tuple(sorted(original_ids[key]))) for key in kept),
        branches=tuple(
            DecisionBranch(ambiguity.id, option, tuple(sorted(ambiguity.evidence)), tuple(
                item.id for item in final.interpretations if item.decisions[ambiguity.id] == option
            ))
            for ambiguity in sorted(spec.ambiguities, key=lambda item: item.id)
            for option in sorted(ambiguity.options)
        ),
        duplicate_count=duplicate_count, omitted_candidate_ids=omitted,
    )
    deadline.require_time()
    return SemanticResult(final, tuple(limitations), provenance=normalized_provenance, graph=graph)


class CSLSemanticValidator:
    """Implement CS-09's SemanticValidator protocol for a bounded CSL envelope."""

    def validate(
        self, specification: Specification, *, provenance: ProvenanceSidecar | None, deadline: Deadline,
    ) -> SemanticResult:
        deadline.require_time()
        try:
            spec = specification.validate_contract()
            if issues := check_types(spec):
                raise _reject(*issues)
            return _normalize(spec, spec.interpretations, provenance=provenance, deadline=deadline)
        except ContractValidationError as exc:
            raise _reject(*exc.issues) from exc


def build_interpretation_graph(
    draft: Mapping[str, object], *, deadline: Deadline, provenance: ProvenanceSidecar | None = None,
    missing_facts: tuple[str, ...] = (),
) -> SemanticResult:
    """Validate a decoded pre-envelope draft, then dedup/cap before the final CSL envelope.

    Use after strict decoding in the extraction adapter, not as a replacement for wire validation.
    Missing facts are caller-reported, never expanded into possible candidate values.
    """
    deadline.require_time()
    if missing_facts:
        raise AnalysisFailure('missing_facts', 'Required specification facts are missing',
                              missing_facts=missing_facts, dependency='semantic_validation')
    pool = draft.get('interpretations')
    if not isinstance(pool, (list, tuple)) or not pool:
        raise _reject(ValidationIssue(code=ErrorCode.INVALID_INTERPRETATION, path='$.interpretations',
                                      message='Draft requires a nonempty candidate array'))
    if len(pool) > MAX_DRAFT_CANDIDATES:
        raise _reject(ValidationIssue(code=ErrorCode.RESOURCE_LIMIT, path='$.interpretations',
                                      message=f'Draft allows at most {MAX_DRAFT_CANDIDATES} candidates'))
    candidates = []
    seen = set()
    header = dict(draft)
    for index, item in enumerate(pool):
        deadline.require_time()
        try:
            spec = validate_spec({**header, 'interpretations': [item]})
            if issues := check_types(spec):
                raise ContractValidationError(issues)
        except ContractValidationError as exc:
            raise _reject(*(issue.model_copy(update={
                'path': issue.path.replace('$.interpretations[0]', f'$.interpretations[{index}]', 1),
            }) for issue in exc.issues)) from exc
        candidate = spec.interpretations[0]
        if candidate.id in seen:
            raise _reject(ValidationIssue(code=ErrorCode.DUPLICATE_IDENTIFIER,
                                          path=f'$.interpretations[{index}].id', message='Candidate ID is not unique'))
        seen.add(candidate.id)
        candidates.append(candidate)
    try:
        return _normalize(spec, tuple(candidates), provenance=provenance, deadline=deadline)
    except ContractValidationError as exc:
        raise _reject(*exc.issues) from exc
