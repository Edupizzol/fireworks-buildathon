# 0002: CSL v1 overflow follows the execution path

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

The CS-01 review approved exact arithmetic with safe-integer bounds but needed to distinguish static validation from runtime overflow. Checking every subexpression eagerly would reject safe conditional calculations; checking only final outputs would conceal unsafe intermediate results.

## Decision

Validate structure and types in all branches and definitions, independent of reachability. At runtime, `ite` evaluates only the selected arm, `and`/`or` short-circuit left to right, and shared definitions are evaluated on demand. A numeric AST result must be a safe integer whenever it is evaluated for a permitted input; unreachable operations do not overflow. See [CONTRACTS.md §6.6](../CONTRACTS.md#66-reachability-and-numerical-safety) for examples and the proof requirement.

## Consequences

CS-03 checks evaluated results during replay. CS-05 must guard numerical failures by execution path and cannot claim semantic equivalence when domain-wide safety is inconclusive. Future optimizer passes cannot freely reorder eager and lazy operations or erase reachable overflow. CS-01 documents these semantics without implementing execution or proof.
