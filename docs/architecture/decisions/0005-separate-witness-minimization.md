# 0005: Separate witness discovery from minimization

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

CS-05 establishes scoped bounded comparison evidence; CS-29 consumes it to
classify relationships. A simpler counterexample helps explain divergence,
but finding one can cost more than establishing divergence in the first place.

## Decision

CS-30 accepts trusted scoped divergence as input and returns a separate
`MinimizationResult`. It reuses the CS-05 compiler and disagreement predicate,
replays the selected model with CS-03, and requires an UNSAT check for a
strictly better complete score before labeling a witness optimal. Optimization
and certification share one deadline; inconclusive optimization retains the
original verified witness. See the [Python API and objectives](../../engineering/SYMBOLIC_SOLVER.md#bounded-counterexample-minimization-cs-30).

## Consequences

Discovery and grouping never wait on optimization or change their evidence.
Callers can budget minimization independently and present an original witness
when no optimum has been proven. No HTTP or CSL serialization is implied.
