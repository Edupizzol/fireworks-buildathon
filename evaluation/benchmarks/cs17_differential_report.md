# CS-17 differential testing report

> Scope: bounded differential testing across the CS-03 concrete interpreter,
> the CS-05 Z3 symbolic compiler/solver, and exhaustive enumeration of small
> finite CSL v1 domains. This report does not claim universal correctness.

## Method

For each generated CSL v1 specification, the suite triangulates three
independent observations:

1. **CS-03 concrete execution** (`counterspec_backend.engine.evaluate`) on every
   input in the small bounded domain.
2. **CS-05 symbolic lowering** (`counterspec_backend.solver._compile.Compiler`)
   evaluated at the same concrete inputs, comparing every declared output
   (including non-observable outputs) and the path-sensitive safety predicate.
3. **Exhaustive enumeration** of the same finite domain, computing the exact
   disagreement set for every pair of interpretations and the concrete overflow
   inputs.

The suite then calls `compare_pairs` (CS-05). Every `DIVERGENT` witness is
replayed independently through CS-03, checked against the exhaustive
disagreement set, and re-checked symbolically. Any contradiction between
CS-03, CS-05, and exhaustive enumeration raises an assertion, so CI fails.
`UNKNOWN` results are left unclassified and are never treated as agreement.
Dedicated forced-timeout tests assert `UNKNOWN` separately.

## Commands

```bash
make test-differential
# equivalent focused invocation:
uv run --locked --package counterspec-backend pytest tests/integration/solver
```

Local measured runtime for the full `tests/integration/solver` suite: 79 tests
in 8.27 s (observed 8.27–8.47 s across local runs; Python 3.12.16,
`z3-solver` 4.16.0.0, `hypothesis` 6.177.1, local Linux host). CI runtime may
vary with runner hardware.

## Checked bounds

### Deterministic multi-operator pairs

- **Programs:** 58 deterministic specifications (60 interpretation pairs).
- **Integer input bounds used:** `x ∈ [-15, 15]`, `[-10, 10]`, `[-5, 5]`,
  `[-4, 4]` with `y ∈ [-2, 2]`, `[-3, 3]` (with or without `y ∈ [-2, 2]`),
  `[0, 2]`, `[3, 3]`, and `[MIN_SAFE_INT, MIN_SAFE_INT]`; Boolean inputs use
  the implicit domain `{false, true}`.
- **Decimal input bounds used:** scale-2 ticks `[-20, 20]` and `[-10, 10]`,
  scale-1 ticks `[-12, 12]`, and scale-6 ticks `[-10, 10]`.
- **Observed maximum bundle size:** 16 expression nodes; maximum AST depth 4
  (CSL limits are 256 nodes and reference-expanded depth 24).

### Deterministic seeded sweep

- **Programs:** 64 generated specifications (`seeds 17000..17063`), alternating
  between two bounded profiles.
- **Profiles:** `x: int ∈ [-10, 10]` plus `flag: bool` (42 inputs), or
  `d: decimal scale 2 ∈ [-10, 10]` ticks plus `flag: bool` (42 inputs).
- **Observed maximum bundle size:** 21 expression nodes; maximum AST depth 5.

### Hypothesis property-based tests

All Hypothesis tests use `derandomize=True`, `database=None`, `deadline=None`,
and deterministic fixed settings:

- **Random differential programs:** 60 examples from the same int/decimal
  profiles above (42 inputs each). Maximum observed bundle size 25 nodes;
  maximum AST depth 5.
- **Equivalent-expression transforms:** 40 examples over the same profiles,
  rewriting one side with `add 0`, `sub 0`, `mul_const 1`, double negation,
  `ite(true, e, 0)`, or `min(e, e)`. Maximum observed bundle size 20 nodes;
  maximum AST depth 5.
- **Overflow-safety programs:** 40 examples over `x: int ∈ [-2, 2]` plus
  `flag: bool` (10 inputs each), combining boundary constants
  (`±(2^53 - 1)`, `±((2^53 - 1) - 1)`, `(2^53 - 1) // 2`) with arithmetic,
  rounding, and conditional operators. Maximum observed bundle size 7 nodes;
  maximum AST depth 3.

## Measured results

| Suite | Programs | Pairs | Inputs enumerated | Symbolic checks | DIVERGENT | EQUIVALENT_WITHIN_DOMAIN | UNSAFE_EVALUATION | UNKNOWN | Witness replays |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Deterministic pairs | 58 | 60 | 1,830 | 3,674 | 22 | 31 | 7 | 0 | 22 |
| Seeded sweep (64) | 64 | 64 | 2,688 | 5,376 | 46 | 18 | 0 | 0 | 46 |
| Hypothesis random | 60 | 60 | 2,520 | 5,040 | 42 | 18 | 0 | 0 | 42 |
| Hypothesis equivalent | 40 | 40 | 1,680 | 3,360 | 0 | 40 | 0 | 0 | 0 |
| Hypothesis overflow | 40 | 40 | 400 | 800 | 26 | 2 | 12 | 0 | 26 |
| **Total** | **262** | **264** | **9,118** | **18,250** | **136** | **109** | **19** | **0** | **136** |

- Every `DIVERGENT` witness (136 total) was independently replayed through
  CS-03 and checked against the exhaustive disagreement set and symbolic
  values.
- Every `EQUIVALENT_WITHIN_DOMAIN` result had an empty exhaustive disagreement
  set over the tested domain.
- Every `UNSAFE_EVALUATION` result matched at least one concrete overflow input
  in exhaustive enumeration; `UNSAFE_EVALUATION` takes precedence over
  disagreement as specified by CS-05.
- **UNKNOWN accounting:** the differential suites above observed **0 UNKNOWN**
  results. Dedicated forced-timeout tests observed **5 expected UNKNOWN**
  outcomes (3 injected Z3 `unknown`/timeout phases, 1 simulated deadline
  exhaustion, and 1 batch-budget exhaustion). Each was asserted to be
  `UNKNOWN` and not agreement. `UNKNOWN` is never converted to
  `EQUIVALENT_WITHIN_DOMAIN`.

## Coverage

- All **26 CSL v1 operator types** are exercised by the deterministic cases and
  independently by the seeded sweep: `const`, `var`, `ref`, `neg`, `abs`,
  `not`, `mul_const`, `div_const`, `round`, `floor`, `ceil`, `add`, `sub`,
  `min`, `max`, `and`, `or`, `implies`, `xor`, `eq`, `neq`, `gt`, `gte`, `lt`,
  `lte`, and `ite`.
- All **five rounding modes** are exercised explicitly in `round` and
  `div_const`: `HALF_UP`, `HALF_EVEN`, `FLOOR`, `CEIL`, and `TRUNCATE`
  (`floor`/`ceil` also exercise `FLOOR`/`CEIL` implicitly).
- Deterministic and generated cases include negative values, tie boundaries,
  conditional `ite` branches, strict/non-strict comparisons, Boolean
  compositions, multiple observables (including unobserved differences),
  equivalent expressions, multiple interpretations, invalid inputs, invalid
  expressions, path-sensitive overflow, and forced solver timeouts.

## Discovered discrepancies and regressions

- **Discovered semantic discrepancies: 0.** No CS-03/CS-05/exhaustive
  contradiction was observed in the deterministic cases, seeded sweep, or
  Hypothesis examples above.
- Because no discrepancy was discovered, no new bug regression fixture was
  added. The deterministic cases and `test_regressions.py` remain as permanent
  deterministic regressions pinning rounding ties, scale shifts, path-sensitive
  safety, and observable selection.

## Limitations

- Results apply only to the finite domains, expression sizes, and generator
  bounds listed above; they are **not** a universal proof of CSL v1 correctness.
- The random generators cap expression depth (observed maximum 5) and bundle
  nodes (observed maximum 25), far below the CSL limits of depth 24 and 256
  nodes.
- The seeded and Hypothesis generators use decimal scales 1–4; deterministic
  cases cover the scale 1 and scale 6 endpoints. Random constants are kept
  small to avoid accidental overflow except in the dedicated overflow-safety
  strategy.
- Forced-timeout tests inject Z3 `unknown`/deadline conditions rather than
  relying on long-running formulas; they verify solver timeout handling, not
  hard process preemption.
- CS-05 witnesses are not guaranteed minimal or stable across Z3 versions.
- No LLM extraction, holdout dataset, inference provider, or Nexus call is used
  by this suite.
