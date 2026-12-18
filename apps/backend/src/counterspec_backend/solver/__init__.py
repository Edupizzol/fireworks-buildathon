"""CSL v1 pairwise reasoning and grouping of proven equivalence."""

from ._compare import Counterexample, PairResult, Status, VerificationError, compare_pair, compare_pairs
from ._equivalence import (
    EquivalenceClass,
    EquivalencePartition,
    EvidenceConsistencyError,
    PairRelationship,
    RelationshipKind,
    group_equivalent,
)

__all__ = [
    "Counterexample", "EquivalenceClass", "EquivalencePartition", "EvidenceConsistencyError",
    "PairRelationship", "PairResult", "RelationshipKind", "Status", "VerificationError",
    "compare_pair", "compare_pairs", "group_equivalent",
]
