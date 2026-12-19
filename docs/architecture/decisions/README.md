# Architecture Decision Records (ADRs)

This directory stores significant architectural decisions made during development.

## Index

| ID | Title | Status | Date |
| --- | --- | --- | --- |
| [0001](0001-csl-v1-contract.md) | CSL v1 contract and validation boundary | Accepted | 2026-12-17 |
| [0002](0002-csl-v1-path-sensitive-overflow.md) | CSL v1 overflow follows the execution path | Accepted | 2026-12-17 |
| [0003](0003-application-build-toolchains.md) | Locked application workspaces and CI | Accepted | 2026-12-17 |
| [0004](0004-scoped-equivalence-evidence.md) | Scope-bound comparison evidence | Accepted | 2026-12-18 |
| [0005](0005-separate-witness-minimization.md) | Separate witness discovery from minimization | Accepted | 2026-12-18 |
| [0006](0006-stateless-analysis-boundary.md) | Stateless analysis API and trust boundary | Accepted | 2026-12-18 |
| [0007](0007-interpretation-normalization.md) | Normalize candidate structure before analysis | Accepted | 2026-12-18 |

## ADR Template

Create new records as `NNNN-short-title.md` (for example, `0004-short-title.md`) using the structure below:

```markdown
# NNNN: Short Title

- **Status:** Proposed | Accepted | Superseded
- **Date:** YYYY-MM-DD

## Context

What problem or constraint requires a decision?

## Decision

What choice was made?

## Consequences

What trade-offs, risks, and follow-up actions result from this decision?
```
