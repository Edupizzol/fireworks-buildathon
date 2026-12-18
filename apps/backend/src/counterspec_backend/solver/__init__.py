"""CSL v1 pairwise reasoning, proven equivalence, and witness minimization."""

from ._compare import Counterexample, PairResult, Status, VerificationError, compare_pair, compare_pairs
from ._equivalence import (
    EquivalenceClass,
    EquivalencePartition,
    EvidenceConsistencyError,
    PairRelationship,
    RelationshipKind,
    group_equivalent,
)

from ._minimize import MinimizationOutcome, MinimizationResult, ObjectiveScores, minimize_counterexample

__all__ = [
    "Counterexample", "EquivalenceClass", "EquivalencePartition", "EvidenceConsistencyError",
    "MinimizationOutcome", "MinimizationResult", "ObjectiveScores", "PairRelationship", "PairResult", "RelationshipKind", "Status", "VerificationError",
    "compare_pair", "compare_pairs", "group_equivalent", "minimize_counterexample",
]
