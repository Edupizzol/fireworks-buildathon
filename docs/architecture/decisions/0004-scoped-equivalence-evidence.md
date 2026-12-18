# 0004: Scope-bound comparison evidence

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

CS-29 combines CS-05 results transitively. Matching interpretation IDs, bounds
and observable names alone cannot establish that two results concern the same
ASTs or use the same proof semantics.

## Decision

CS-05 attaches a scope fingerprint of the canonical specification and a
versioned proof-semantics tag to every result, including budget exhaustion.
Candidate and observable order are normalized for the fingerprint only. CS-29
rejects other scopes and consumes results without invoking the solver, leaving
retry and budget policy to the caller. See the [Python API](../../engineering/SYMBOLIC_SOLVER.md#bounded-equivalence-classes-cs-29).

## Consequences

Changing candidates, definitions, domain bounds, observable selection or proof
semantics invalidates cached results for grouping. Changes to source or
provenance inside the spec also invalidate results conservatively. Update the
proof-semantics tag when comparison semantics change. The fingerprint does not
authenticate evidence; results must come from trusted CS-05 execution.
