"""Bounded equivalence from existing CS-05 evidence; never invokes Z3."""

import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations

from counterspec_contracts import Interpretation, Specification

from ._compare import PairResult, Status, _comparison_scope_id

_Pair = tuple[str, str]
_PROVEN = (Status.EQUIVALENT_WITHIN_DOMAIN, Status.DIVERGENT)


class RelationshipKind(StrEnum):
    DIRECT_EQUIVALENCE = "DIRECT_EQUIVALENCE"
    TRANSITIVE_EQUIVALENCE = "TRANSITIVE_EQUIVALENCE"
    VERIFIED_DIVERGENCE = "VERIFIED_DIVERGENCE"
    UNRESOLVED = "UNRESOLVED"


@dataclass(frozen=True, slots=True)
class PairRelationship:
    interpretation_ids: _Pair
    kind: RelationshipKind
    comparisons: tuple[PairResult, ...]


@dataclass(frozen=True, slots=True)
class EquivalenceClass:
    representative_id: str
    members: tuple[Interpretation, ...]

    @property
    def class_id(self) -> str:
        return self.representative_id


@dataclass(frozen=True, slots=True)
class EquivalencePartition:
    specification: Specification
    scope_id: str
    classes: tuple[EquivalenceClass, ...]
    relationships: tuple[PairRelationship, ...]

    @property
    def unresolved_pairs(self) -> tuple[_Pair, ...]:
        return tuple(r.interpretation_ids for r in self.relationships if r.kind is RelationshipKind.UNRESOLVED)


class EvidenceConsistencyError(ValueError):
    """Contradictory results under one scope; no partition is returned."""

    def __init__(self, interpretation_ids: _Pair, reason: str):
        self.interpretation_ids = interpretation_ids
        self.reason = reason
        super().__init__(f"{interpretation_ids}: {reason}")


class _UnionFind:
    def __init__(self, ids: Iterable[str]):
        self.parent = {item: item for item in ids}
        self.size = dict.fromkeys(self.parent, 1)

    def find(self, item: str) -> str:
        if self.parent[item] != item:
            self.parent[item] = self.find(self.parent[item])
        return self.parent[item]

    def union(self, left: str, right: str) -> None:
        left, right = self.find(left), self.find(right)
        if left == right:
            return
        if self.size[left] < self.size[right]:
            left, right = right, left
        self.parent[right] = left
        self.size[left] += self.size[right]


def _evidence_key(result: PairResult) -> tuple:
    witness = result.counterexample
    # Sort retries deterministically without rewriting their orientation or replay traces.
    payload = "" if witness is None else json.dumps({
        "inputs": dict(witness.inputs), "evaluations": [run.to_payload() for run in witness.evaluations],
        "differing_observables": witness.differing_observables,
    }, sort_keys=True)
    return (result.interpretation_ids, result.status, result.observables, result.reason is not None,
            result.reason or "", result.solver_elapsed_ms, payload)


def group_equivalent(
    spec: Specification, comparisons: Iterable[PairResult] = (),
) -> EquivalencePartition:
    """Partition a validated spec using only trusted, same-scope CS-05 results."""
    candidates = {item.id: item for item in spec.interpretations}
    ids = sorted(candidates)
    scope_id = _comparison_scope_id(spec)
    observables = sorted(spec.observables)
    by_pair: dict[_Pair, list[PairResult]] = defaultdict(list)
    for result in comparisons:
        left, right = result.interpretation_ids
        if left == right or left not in candidates or right not in candidates:
            raise ValueError("evidence must name two distinct declared interpretation IDs")
        if (result.scope_id != scope_id or result.domains != spec.domains
                or sorted(result.observables) != observables):
            raise ValueError("comparison evidence does not match the specification and proof scope")
        if (not isinstance(result.status, Status)
                or (result.status is Status.DIVERGENT) != (result.counterexample is not None)
                or (result.status in _PROVEN and result.reason is not None)):
            raise ValueError("invalid CS-05 evidence")
        pair = (min(left, right), max(left, right))
        by_pair[pair].append(result)

    uf = _UnionFind(ids)
    statuses = {pair: {r.status for r in results} for pair, results in by_pair.items()}
    safe = set()
    nonempty = False
    for pair, outcomes in statuses.items():
        if Status.EQUIVALENT_WITHIN_DOMAIN in outcomes:
            uf.union(*pair)
        if any(status in outcomes for status in _PROVEN):
            safe.update(pair)
        nonempty |= bool(outcomes.intersection((*_PROVEN, Status.UNSAFE_EVALUATION)))

    relationships = []
    for pair in combinations(ids, 2):
        left, right = pair
        outcomes = statuses.get(pair, set())
        same_class = uf.find(left) == uf.find(right)
        if Status.EMPTY_DOMAIN in outcomes and nonempty:
            raise EvidenceConsistencyError(pair, "empty-domain result contradicts evidence of a nonempty domain")
        if Status.UNSAFE_EVALUATION in outcomes and left in safe and right in safe:
            raise EvidenceConsistencyError(pair, "unsafe evaluation contradicts domain-wide safety proofs")
        if Status.DIVERGENT in outcomes:
            if same_class:
                raise EvidenceConsistencyError(pair, "verified divergence within a proven equivalence class")
            kind = RelationshipKind.VERIFIED_DIVERGENCE
        elif Status.EQUIVALENT_WITHIN_DOMAIN in outcomes:
            kind = RelationshipKind.DIRECT_EQUIVALENCE
        elif same_class:
            kind = RelationshipKind.TRANSITIVE_EQUIVALENCE
        else:
            kind = RelationshipKind.UNRESOLVED
        relationships.append(PairRelationship(pair, kind, tuple(sorted(by_pair.get(pair, ()), key=_evidence_key))))

    members = defaultdict(list)
    for item in ids:
        members[uf.find(item)].append(candidates[item])
    # Insertion order follows sorted IDs, not internal Union-Find roots.
    classes = tuple(EquivalenceClass(group[0].id, tuple(group)) for group in members.values())
    return EquivalencePartition(spec, scope_id, classes, tuple(relationships))
