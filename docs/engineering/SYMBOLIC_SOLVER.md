# CSL v1 symbolic solver (CS-05)

## Python API

```python
from counterspec_backend.solver import Status, VerificationError, compare_pair, compare_pairs

result = compare_pair(spec, "A", "B", timeout_ms=2000)
if result.status is Status.DIVERGENT:
    witness = result.counterexample
    print(dict(witness.inputs), witness.differing_observables)
    print([run.to_payload() for run in witness.evaluations])

results = compare_pairs(spec, timeout_ms=2000, max_pairs=28)
```

Pass an immutable `Specification` validated by CS-01 **and** semantically
validated by CS-04. Until CS-04 is available, use only known-valid fixtures or
carefully constructed test specs. Validate all definitions and branches,
including dormant code, and check operand kinds/units/scales, `ite` arms,
`div_const` precision and output compatibility. Compiler backstops at lowering
sites are not a semantic validator or a grounding check. IDs for `compare_pair`
must be distinct and declared. `compare_pairs` attempts unordered pairs in
specification order and marks any beyond `max_pairs` as `UNKNOWN` without
calling the solver. Invalid arguments raise `ValueError`.

`PairResult` includes `status`, `interpretation_ids`, ordered `observables`,
`domains` (inclusive raw ticks or implicit Boolean bounds), a proof `scope_id`, cumulative Z3
`check` wall time in `solver_elapsed_ms`, and a `reason` for non-success. Only
`DIVERGENT` has a `counterexample`. Its read-only `inputs` contain all declared
names; `evaluations` contains both CS-03 `EvaluationResult`s in pair order,
including IDs, all typed outputs and execution traces. `differing_observables`
contains precisely the differing declared observables, in specification order.

| Outcome | Required evidence |
| --- | --- |
| `DIVERGENT` | Nonempty domain, proven numerical safety, SAT observable disagreement and verified concrete replay. |
| `EQUIVALENT_WITHIN_DOMAIN` | Nonempty domain, proven numerical safety and UNSAT observable disagreement. |
| `EMPTY_DOMAIN` | Domain constraints alone are UNSAT. Valid CSL v1 domains are nonempty products of intervals/Boolean domains; there are no additional predicate constraints. |
| `UNSAFE_EVALUATION` | There is an allowed input on which at least one interpretation fails a reachable numerical safety check. This takes precedence over disagreement. |
| `UNKNOWN` | Query timeout, deadline exhaustion, solver unknown (with phase/reason), or unattempted pair due to the batch limit. Safety-phase `UNKNOWN` means safety is unproven. |
| `UNSUPPORTED` | Lowering encountered unsupported or incompatible semantics. |
| `REPLAY_FAILURE` | Raised as `VerificationError` with `.status`, `.interpretation_ids` and `.reason`, not a result with a witness. A batch stops and propagates the error. |

The monotonic per-pair deadline starts before compilation and is shared by
all three solver queries. Each Z3 check receives at most the remaining
millisecond budget. Late check results are not accepted. Timing metadata
excludes compilation, solver setup and replay. This is a cooperative solver
budget, not a process-level watchdog or a global batch wall-clock limit.

## Encoding and proof obligations

Each typed term has an exact Z3 `Bool` or `Int` value and a Boolean predicate
for successful evaluation. Numeric inputs are shared across interpretations
and constrained to inclusive bounds. Decimal values are integer ticks;
kind, unit and scale travel with each term without implicit conversions. CSL
v1 uses affine operations, `ite`, comparisons and constant `div`/`mod`, with
no nonlinear multiplication, variable divisors, quantifiers or reals.

For positive divisor `d`, Z3 integer division gives `q = floor(n/d)` and
`r = n mod d`, with `0 <= r < d`. Ceiling is `-floor(-n/d)`. Truncation
increments `q` only for negative `n` with a nonzero remainder. The nearest
modes increment if `2*r > d`; at a tie, `HALF_UP` increments for nonnegative
`n`, while `HALF_EVEN` increments if `q` is odd. Quantization multiplies the
rounded quotient by the step. For `div_const`, the compiler incorporates
`10^(target_scale - source_scale)` into the numerator or denominator before
rounding once. These formulas do not call the interpreter's arithmetic.

Per [ADR 0002](../architecture/decisions/0002-csl-v1-path-sensitive-overflow.md),
computed numeric AST results must fit `±(2^53−1)`; literal and input safety
follow from the contract, and a selected arm or reference inherits the
already checked result. Internal exact arithmetic within a node need not fit.

- Eager operators require both children to succeed. For detecting whether a
  failure occurs, `safe(left) AND safe(right)` is equivalent to guarding the
  right failure by `safe(left)`: `!safe(left) OR (safe(left) AND !safe(right))`.
  This includes eager `implies` and `xor`.
- `ite` requires the condition to succeed, then requires the selected arm to
  succeed. `and` requires the right to succeed only if the left succeeds and
  is true; `or` only if it succeeds and is false.
- A shared definition's value and success predicates are memoized once per
  pair. The predicate contributes only under the demand path of each `ref`.
  Negating the combined success predicate detects failure under the union of
  reachable demand paths, even across outputs. Successful concrete memoization
  does not change the result of a later demand for the same input.

The solver checks the domain by itself, then asks if the domain intersects
**failure of any declared output evaluation** in either interpretation.
Safety is not asserted as an input restriction. Only after proving safety
for the whole domain does the solver ask if the domain intersects the
**disjunction of declared observable inequalities**. Unobserved outputs are
checked for safety but do not contribute to disagreement.

On SAT, model completion supplies values for unused inputs. Replay checks
that the decoded values match the model, then calls CS-03 separately for both
sides. It checks every symbolic observable against the corresponding typed
concrete result, including observables that agree, and verifies that at least
one concrete observable differs. CS-03 validates input legality and executes
all declared outputs. No unverified input or partial witness is returned.

## Verification and limits

```bash
uv run --locked --package counterspec-backend pytest apps/backend/tests/solver
make check
```

Fixtures exercise all six checkout pairs, education (including a changed
threshold and displayed-only equivalence), and employment. Tests also cover
all 26 AST variants, exhaustive small signed domains against fractional
oracles and CS-03, guarded overflow, deadline/unknown handling and corrupted
witnesses. A witness is not necessarily minimal or stable across Z3 versions.
Pairwise bounded equivalence is not equivalence outside the stated domains or
validation of a natural-language interpretation. CS-17 evaluation, minimization,
extraction, HTTP and UI integration are separate work.

## Bounded equivalence classes (CS-29)

```python
from counterspec_backend.solver import compare_pairs, group_equivalent

partition = group_equivalent(spec, compare_pairs(spec))
for cls in partition.classes:
    print(cls.class_id, cls.representative_id, [member.id for member in cls.members])
print(partition.unresolved_pairs)
```

`group_equivalent` accepts any subset of trusted in-process CS-05 results,
including none, and makes **no solver or interpreter calls**. Pass the same
validated specification used to produce the results (known-valid fixtures
until CS-04 is available). Evidence supplied with a missing or mismatched
scope raises `ValueError`. `scope_id` fingerprints the full specification and a
versioned comparison-semantics tag; only candidate order, observable order
and map insertion order are ignored. It is a compatibility check, not proof
of authenticity. Do not consume client-supplied results as trusted proofs.

The result retains the original specification and candidate models (including
ASTs and links to source evidence). Keep any upstream provenance sidecar and
truncation metadata alongside it. Classes and members are sorted by candidate
ID; the lexicographically smallest member ID is both the representative and
class ID. IDs are local to the result and can change when more proofs connect
classes. Each unordered pair has one relationship, with all supplied attempts
in deterministic order, including duplicate attempts, their original direction,
replay/witness data, time and reasons:

- `DIRECT_EQUIVALENCE`: the pair has a bounded proof.
- `TRANSITIVE_EQUIVALENCE`: a path of direct proofs connects the pair; a missing
  or inconclusive direct comparison is not rewritten as a direct proof.
- `VERIFIED_DIVERGENCE`: this pair has a directly replayed witness.
- `UNRESOLVED`: neither equivalence nor direct divergence is established for
  this pair. An empty `comparisons` tuple means no evidence was supplied;
  otherwise inspect the original statuses and reasons.

Every union uses a nonempty-domain, safe-evaluation CS-05 equivalence proof.
Equality of the same observable vector on every allowed input is transitive;
Union-Find (path compression and union by size) computes exactly the connected
components of those proof edges, including isolated candidates. It does not prove
that a singleton is safe, that separate classes differ, that unobserved outputs
agree, or that any proof holds beyond the declared bounds. A verified divergence
within a component, or contradictory domain/safety evidence, raises
`EvidenceConsistencyError` with the offending pair and reason, with no partition
returned. CS-05 replay errors already propagate before grouping.

CS-09 can regroup with newly obtained evidence and schedule only from
`unresolved_pairs` within its own retry and time budgets. Recomputing the
partition after new proofs lets the caller skip pairs resolved by transitivity.
The existing eager `compare_pairs` API is unchanged in scheduling; grouping
neither retries unresolved checks nor infers cross-class divergence. No CS-04,
HTTP or clarification integration is included here.
