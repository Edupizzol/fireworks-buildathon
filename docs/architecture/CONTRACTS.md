# Shared Contracts

> Status: CSL v1 contract established by CS-01. CS-03 provides concrete execution and CS-05 provides symbolic comparison; CS-04 provides semantic validation and interpretation graphs. CS-07 adds the health endpoint below.

This document defines the shared interfaces between CounterSpec components. Do not silently modify shared contracts; coordinate changes across affected areas and update this document alongside code changes.

## 1. CSL v1 scope and ownership

CounterSpec Language (CSL) v1 is a bounded, pure, versioned JSON expression language for representing competing formal interpretations of natural-language software requirements. It is deliberately domain-independent: checkout, education, and employment examples all use the same envelope, types, operators, and validation rules. No execution engine may branch on a domain name, fixture name, or UI label.

| Layer | Owner | Responsibility |
| --- | --- | --- |
| Structural contract | CS-01 (`packages/contracts/`) | Closed JSON shape, strict scalar types, discriminated AST nodes, local node invariants, reference existence/order, evidence span integrity, explicit resource limits, and deterministic JSON Schema generation. |
| Semantic analysis | CS-04 (`counterspec_backend.interpretations`) | Static type inference, unit/scale compatibility, `ite` arm compatibility, output-expression compatibility, cross-interpretation observable compatibility, source-quote intent, provenance grounding, structural deduplication, and candidate caps. |
| Concrete execution | CS-03 (`counterspec_backend.engine`) | Deterministic evaluation with exact Python integer/rational arithmetic and traces. See the [engine API](../engineering/REFERENCE_INTERPRETER.md). |
| Symbolic execution | CS-05 (`counterspec_backend.solver`) | Compilation of the same typed AST to Z3, pairwise disagreement queries, domain-wide numerical safety checks, and independent replay through CS-03. See the [solver API](../engineering/SYMBOLIC_SOLVER.md). |
| Equivalence grouping | CS-29 (`counterspec_backend.solver`) | Deterministic proof components over trusted CS-05 results, with pair-level evidence and explicit unresolved relationships. |
| Tooling and CI | CS-07 | Pinned build toolchains, backend/frontend CI jobs, and schema drift checks. |

CS-01 intentionally does not implement a type checker, interpreter, solver, LLM extraction, graph algorithm, API, or frontend. CS-04 reuses the contract models and structural validation without redefining them. It deduplicates and selects candidates before constructing the final bounded `Specification`, and reports any truncation to its caller. CS-01 rejects an oversized final bundle; it does not silently select candidates.

## 2. Canonical envelope

The authoritative Pydantic v2 models live in [`packages/contracts/src/counterspec_contracts/`](../../packages/contracts/src/counterspec_contracts/). The generated schemas are:

- [`packages/contracts/schemas/csl-v1.schema.json`](../../packages/contracts/schemas/csl-v1.schema.json)
- [`packages/contracts/schemas/csl-v1-provenance.schema.json`](../../packages/contracts/schemas/csl-v1-provenance.schema.json)

The canonical envelope has these top-level fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `csl_version` | `"csl/1"` | Language and contract version. Unknown versions are rejected. |
| `source` | string | Original requirement text, preserved exactly. |
| `inputs` | map `name -> InputDecl` | Typed input declarations (kind, unit, scale). |
| `domains` | map `name -> InputDomain` | Inclusive bounds for numeric inputs; `{}` for boolean inputs. Keys must match `inputs`. |
| `outputs` | map `name -> OutputDecl` | Typed observable output declarations. |
| `observables` | list of output names | Outputs selected for disagreement comparison. Must be unique, non-empty, and declared in `outputs`. |
| `assumptions` | list of `Assumption` | Shared, visible assumptions. Distinct from candidate interpretations and missing facts. |
| `source_evidence` | list of `SourceEvidence` | Exact spans in `source` with exact quotes. |
| `definitions` | ordered list of `Definition` | Shared, acyclic named expressions. |
| `ambiguities` | list of `Ambiguity` | Explicit interpretation choices, each with options and evidence IDs. |
| `interpretations` | list of `Interpretation` | Candidate readings. Each assigns every ambiguity and produces every declared output. |

Record objects reject unknown fields (`additionalProperties: false`). Maps such as `inputs` and `results` instead validate every property name against `Identifier`: an ASCII letter followed by zero or more ASCII letters, digits, underscores, periods, or hyphens, at most 64 characters total. The schema expresses this via `propertyNames`.

Validated document models are frozen; nested collections are tuples and read-only mappings in Python, serialized as ordinary JSON arrays and objects. Use `Specification.to_json()` for canonical output: it sorts keys recursively, escapes non-ASCII characters, omits optional null fields, and preserves array order and each expression's operand positions. For a fixed `indent` setting, mapping insertion order does not affect the output. This is structural canonicalization, not proof of semantic equivalence.

The CS-01 contract uses the issue-aligned names above. The earlier design draft used `version`, `choices`, `branches`, and `evidence`; those map to `csl_version`, `ambiguities`, `interpretations`, and `source_evidence`. The draft's `op` discriminator is `type`, its `Decimal`/`Int`/`Bool` kinds are `decimal`/`int`/`bool`, and its `ge`/`half_away` spellings are `gte`/`HALF_UP`.

## 3. Primitive types and wire representation

CSL v1 has exactly three primitive kinds: `int`, `decimal`, and `bool`.

### 3.1 `int`

- Exact JSON integer. No floats, no strings, no booleans.
- Must declare a non-empty `unit`.
- Must not declare `scale`.
- Used for exact integer quantities such as money in `USD_cent` or whole cents.

### 3.2 `decimal`

- Fixed-point scaled integer: an exact integer count of ticks plus a `scale` in `1..6` and a `unit`.
- A value `n` at scale `s` represents `n / 10^s` in the declared unit. For example, `scale: 2`, `value: 697` represents `6.97`.
- No binary floating-point arithmetic and no JSON floating-point literals are accepted anywhere in the payload.
- Exact string rendering is available through `counterspec_contracts.format_decimal(ticks, scale)` for display/export. The wire representation remains exact integer ticks; strings are not accepted as decimal values, avoiding coercion ambiguity.

### 3.3 `bool`

- JSON boolean only. Must not declare a `unit` or `scale`.
- Boolean values are never accepted where an integer is required. Python's `bool` subclassing `int` is neutralized by Pydantic strict mode and explicit checks.

### 3.4 Strict numeric rules

- Reject JSON floating-point literals (`1.0`, `6.97`, `1e3`) with `binary_float_literal`.
- Reject non-finite literals (`NaN`, `Infinity`, `-Infinity`) with `binary_float_literal`.
- Reject numeric strings (`"697"`, `"6.97"`) without coercion.
- Reject numeric values outside the JSON safe integer range `±(2^53 - 1)` with `out_of_safe_integer_range`.
- Reject booleans in integer positions with `invalid_type`.
- Reject missing or malformed units and scales as described below.

## 4. Units, scales, and domains

- Units are identifiers matching `^[A-Za-z][A-Za-z0-9_./-]*$`, max 64 characters. Examples: `USD_cent`, `grade`, `ratio`.
- Numeric declarations (`int`, `decimal`) require a unit. Boolean declarations must omit it.
- `decimal` declarations require `scale` in `1..6`. `int` and `bool` declarations must omit it.
- There is no implicit unit conversion and no implicit scale conversion. CS-04 rejects mixed kind/unit/scale operands.
- Domain bounds are inclusive and expressed in the same representation as the input: raw integers for `int`, ticks for `decimal`. For example, `grade` scale 2 with `min: 0, max: 1000` covers `0.00` through `10.00`.
- Boolean inputs use the implicit domain `{false, true}` and therefore use `{}` in `domains`. Numeric inputs require both `min` and `max`, with `min <= max`.
- A numeric domain with `min == max` is valid (a single-point domain).
- An input without a matching domain entry, an extra domain without an input, a boolean domain with bounds, or reversed bounds is rejected with `invalid_domain`.

## 5. Typed AST and operator set

Every expression node is a discriminated Pydantic model with a required `type` field. The discriminated union is closed: absence is `missing_field`; a present unsupported discriminator is `unknown_operator`. Every node rejects unknown fields. The complete v1 node set is:

| `type` | Fields | Result | Structural rule |
| --- | --- | --- | --- |
| `const` | `kind`, `unit?`, `scale?`, `value` | `kind` | Metadata must match `kind`; value must be exact and in the safe range. |
| `var` | `name` | declared input type | `name` must be a declared input. |
| `ref` | `id` | referenced definition type | Must reference an earlier definition; forward references and cycles are rejected. |
| `add` | `left`, `right` | numeric | CS-04: same kind, unit, and scale. |
| `sub` | `left`, `right` | numeric | CS-04: same kind, unit, and scale. |
| `mul_const` | `arg`, `factor` | same as `arg` | `factor` is a signed dimensionless exact integer. |
| `div_const` | `arg`, `divisor`, `target_scale`, `mode` | same kind/unit as `arg`, at `target_scale` | `divisor` is a positive integer; exact quotient is rounded with `mode`. CS-04: `int` requires `target_scale: 0`; `decimal` requires `1..6`. |
| `neg` | `arg` | numeric | CS-04: numeric `arg`. |
| `abs` | `arg` | numeric | CS-04: numeric `arg`. |
| `min` | `left`, `right` | numeric | CS-04: same kind, unit, and scale. |
| `max` | `left`, `right` | numeric | CS-04: same kind, unit, and scale. |
| `and` | `left`, `right` | bool | CS-04: both bool. |
| `or` | `left`, `right` | bool | CS-04: both bool. |
| `not` | `arg` | bool | CS-04: `arg` bool. |
| `implies` | `left`, `right` | bool | CS-04: both bool; truth table `not(left) or right`. |
| `xor` | `left`, `right` | bool | CS-04: both bool; exactly one true. |
| `eq` | `left`, `right` | bool | CS-04: both bool, or both numeric with same kind/unit/scale. |
| `neq` | `left`, `right` | bool | CS-04: same as `eq`. |
| `gt`, `gte`, `lt`, `lte` | `left`, `right` | bool | CS-04: both numeric with same kind/unit/scale. |
| `ite` | `condition`, `then_expr`, `else_expr` | arm type | CS-04: condition bool; both arms have identical kind/unit/scale (or both bool). Both arms are validated structurally. |
| `round` | `arg`, `step`, `mode` | same numeric type | `step` positive integer ticks; `mode` one of five modes. |
| `floor` | `arg`, `step` | same numeric type | `step` positive integer ticks; equivalent to `round(..., mode="FLOOR")`. |
| `ceil` | `arg`, `step` | same numeric type | `step` positive integer ticks; equivalent to `round(..., mode="CEIL")`. |

### 5.1 Definitions and references

- `definitions` is an ordered list. A `ref` inside a definition may only name a definition that appears earlier. This makes the definition graph a DAG by construction and guarantees memoizable evaluation.
- A `ref` inside an interpretation result may name any declared definition.
- References to undefined IDs are rejected with `undefined_reference`. Forward references are rejected with `forward_reference`. Self-references and multi-hop cycles are rejected with `cyclic_reference`.
- Shared definitions are evaluated on demand when a reachable `ref` is evaluated; memoize demanded definitions per input. Their AST nodes are counted once toward the bundle budget; reference-expanded depth is counted separately.

### 5.2 Interpretation completeness

- Every interpretation must assign every ambiguity exactly once, using one of that ambiguity's declared options. Missing/extra decisions or invalid options are rejected with `invalid_interpretation`.
- Every interpretation must produce exactly the declared output names. Missing or extra results are rejected with `invalid_interpretation`.
- Every ambiguity must cite at least one declared source-evidence ID. Undeclared evidence is rejected with `undefined_reference`.
- `observables` selects which declared outputs are compared; it does not change the output schema shared by all interpretations. If only `displayed` is observable in the education fixture, the two branches are equivalent over the entire domain even though their `passed` outputs differ.

### 5.3 CS-04 type compatibility (not duplicated by CS-01)

CS-04 implements static type inference over this AST. In particular, CS-04 must reject:

- binary arithmetic/comparison operands with different kinds, units, or scales;
- boolean operators applied to non-booleans;
- `ite` arms with different types or a non-boolean condition;
- `div_const` target scales incompatible with the argument kind;
- `round`/`floor`/`ceil` applied to booleans;
- output expressions whose inferred type differs from the shared output declaration;
- output declarations that cannot be shared across interpretations.

CS-01 defines the stable error codes `invalid_type` and `incompatible_output_schema` for these diagnostics, but deliberately does not duplicate CS-04's type checker. CS-01's `invalid_type` is used for structural scalar violations such as a boolean in an integer position.

## 6. Exact numerical semantics

### 6.1 Exact arithmetic

- All numeric values are exact integers (raw `int` or scaled `decimal` ticks). No binary floating point is used at any stage.
- `add`, `sub`, `neg`, `abs`, `min`, and `max` operate on exact tick counts and preserve kind, unit, and scale.
- `mul_const` multiplies exact ticks by a signed dimensionless integer `factor`. It preserves kind, unit, and scale.
- `div_const` divides by a positive dimensionless integer `divisor` and rounds exactly once to `target_scale` using `mode`. It preserves kind and unit.
- No variable-by-variable multiplication, variable divisor, nonlinear arithmetic, loops, recursion, mutable state, or arbitrary code execution exists in CSL v1.
- CS-01 rejects out-of-range literals and bounds. Computed values are subject to the execution-path rules in §6.6.

### 6.2 Quantization and rounding modes

`round(arg, step, mode)`, `floor(arg, step)`, and `ceil(arg, step)` quantize an exact tick count `n` to a positive integer multiple `k` of ticks (`step = k`). The quantized result is `k` times the rounded exact quotient `n / k`.

Let `sign(n)` be `-1` for negative `n`, `1` for positive `n`, and `0` for `n = 0`. The five modes are:

| Mode | Definition | Tie behavior |
| --- | --- | --- |
| `HALF_UP` | nearest; `sign(n) * k * floor((2|n| + k) / (2k))` | Ties away from zero. This is the draft's `half_away`. |
| `HALF_EVEN` | nearest; on an exact tie choose the even quotient | Ties to even. |
| `FLOOR` | `k * floor(n / k)` | Toward negative infinity. |
| `CEIL` | `k * ceil(n / k)` | Toward positive infinity. |
| `TRUNCATE` | `k * trunc(n / k)` | Toward zero. |

`floor(arg, step)` is exactly `round(arg, step, "FLOOR")`; `ceil(arg, step)` is exactly `round(arg, step, "CEIL")`. `TRUNCATE` is available through `round` with `mode: "TRUNCATE"`.

Examples at `step = 10`:

| Input ticks `n` | `HALF_UP` | `HALF_EVEN` | `FLOOR` | `CEIL` | `TRUNCATE` |
| ---: | ---: | ---: | ---: | ---: | ---: |
| `-15` | `-20` | `-20` | `-20` | `-10` | `-10` |
| `-5` | `-10` | `0` | `-10` | `0` | `0` |
| `5` | `10` | `0` | `0` | `10` | `0` |
| `15` | `20` | `20` | `10` | `20` | `10` |
| `25` | `30` | `20` | `20` | `30` | `20` |

For `-15` ticks at step 10, the design's floor/ceil/nearest expectations are `-20`, `-10`, and `-20`, matching the table.

### 6.3 `div_const` with explicit target precision

`div_const` combines exact division and explicit rounding into one node, preventing bare fractional outputs and satisfying the issue requirement for an explicit target precision and rounding mode. The draft's transient exact fraction plus parent `round`/`floor`/`ceil` constraint is represented by this explicit node instead.

If `arg` has scale `s` and tick count `n`, and `div_const` has positive divisor `d`, target scale `t`, and mode `m`, the exact result in target-scale ticks is:

```text
n * 10^(t - s) / d
```

Apply mode `m` to that exact rational value to obtain the integer output ticks at scale `t`. For `int` inputs, `s = t = 0`. For `decimal`, `s` and `t` are in `1..6`. The unit is preserved. No binary floating point is used, and no intermediate rounding occurs before the final mode application.

Examples:

- `div_const(11000, divisor=5, target_scale=0, mode="FLOOR")` on `int` cents gives `2200` cents.
- `div_const(697, divisor=10, target_scale=1, mode="HALF_UP")` on scale-2 ticks gives exact `6.97` scale-1 ticks, which rounds to `7` ticks (`0.7`).
- `div_const(697, divisor=10, target_scale=1, mode="FLOOR")` gives `6` ticks (`0.6`).

### 6.4 Boolean and comparison semantics

- `and`, `or`, `not`, `implies`, and `xor` use ordinary Boolean truth tables on evaluated values. `implies` is false only for true implying false; `xor` is true exactly when one operand is true. Evaluation order and short-circuiting are defined in §6.6.
- `eq` and `neq` compare exact tick counts for numeric operands (same kind/unit/scale required by CS-04) or Boolean values for Boolean operands.
- `gt`, `gte`, `lt`, and `lte` compare exact numeric ticks and return Boolean values.
- `ite` evaluates its Boolean condition and returns the selected arm; both arms must be structurally valid and, per CS-04, have identical types.

### 6.5 Evaluation determinism and resource behavior

- Evaluation is pure and deterministic: identical inputs and AST produce identical outputs and traces.
- There are no loops, recursion in the expression language, mutable state, or side effects.
- Shared definitions are memoized. No evaluator may execute arbitrary Python code or call Z3 from the concrete interpreter.
- The starting per-request budgets are: 8 inputs, 8 outputs, 8 interpretations, 8 ambiguities, 32 assumptions, 64 evidence records, 128 definitions, 256 expression nodes across the bundle, depth 24 including references, and scale 1..6. The strict JSON document decoder allows at most 64 open object/array levels (root counts as one), separate from the reference-expanded AST limit. Source text and evidence quotes are limited to 10,000 Unicode code points each, assumption text and provenance notes to 2,000 code points each, identifiers and units to 64 characters each, and provenance sidecars to 256 records. Oversize input is rejected explicitly. The solver time budget (2 seconds total in the draft) is a CS-05 runtime configuration, not a structural field.

### 6.6 Reachability and numerical safety

- **Static validation is unconditional.** CS-01 checks structure, and CS-04 checks types, in every definition and both arms/operands even when they cannot execute for any permitted input. In particular, a malformed literal or a non-Boolean guard in dead code still fails validation.
- **Runtime evaluation follows the actual path.** For `ite`, evaluate the condition first, then only the selected arm. For `and`, evaluate the left operand first and evaluate the right only if the left is true. For `or`, evaluate the left first and evaluate the right only if the left is false. Other binary operators, including `implies` and `xor`, demand both operands. A shared definition is not evaluated solely because it was declared; it must be reached through a `ref`.
- **Overflow is a runtime failure, not a value.** For any permitted input and interpretation, every evaluated numeric AST node result, intermediate or final, must lie in `[-M, M]`, where `M = 2^53 - 1`. This applies to every declared output; selecting observables changes comparison, not the output contract. Internal exact arithmetic used *within* one node (e.g. a rational numerator in `div_const`) is not a separate AST node result. Do not wrap, saturate, or discard a reachable failure because a later result would fit. Unexecuted arithmetic does not cause runtime overflow.
- **Domain-wide safety must be established before claiming equivalence.** CS-03 detects overflow on concrete executed paths. CS-05 must check for reachable overflow across the permitted domain, using guards derived from successful preceding evaluations and the actual branch/short-circuit conditions. For example, an `ite` arm's guard includes its parent's reachability and the corresponding value of the condition; a demanded definition inherits the disjunction of the reachability conditions of its references. An unsafe guard that can be reached proves a numerical failure, not a normal output disagreement. A sound proof that no such guard can be reached establishes safety. If the check is inconclusive, report numerical safety as unproven; do not claim safety or semantic equivalence, even if a separate output comparison is unsatisfiable.

Examples use compatible integer units, with `M` as above and `x` bounded to `[0, 1]`:

| Expression | Runtime result |
| --- | --- |
| `ite(false, add(M, 1), 0)` | Returns `0`; the addition is unreachable. |
| `sub(add(M, 1), 1)` | Fails at the inner addition, even though the exact mathematical final value would fit. |
| `ite(gt(x, 0), ite(eq(x, 1), add(M, 1), 0), 0)` | Returns `0` at `x = 0`. At `x = 1`, both guards select the overflowing arm; the domain is not numerically safe. |
| `and(false, gt(add(M, 1), 0))` / `or(true, gt(add(M, 1), 0))` | Return `false` and `true`, respectively, without executing the addition. Changing the left operand to require the right operand makes the overflow reachable. |

These are execution requirements for CS-03/CS-05, not runtime checks implemented by CS-01.

## 7. Source evidence, assumptions, and provenance

### 7.1 Source evidence

`SourceEvidence` records an exact span in `source`:

```json
{"id": "limit", "start": 0, "end": 42, "quote": "Students pass with a minimum grade of 7.0."}
```

- `start` and `end` are zero-based **Unicode code point** offsets with an exclusive end. They are not UTF-8 byte offsets and not UTF-16 code units.
- `0 <= start <= end <= len(source)` and `source[start:end] == quote` are enforced. A mismatch is `evidence_quote_mismatch`; an out-of-range or reversed span is `invalid_span`.
- `source` is preserved exactly, including Unicode and whitespace. No normalization is performed.
- Evidence IDs are unique. Ambiguities must cite at least one declared evidence ID.

CS-01 verifies span mechanics and exact quoting. CS-04 checks source/target grounding and verifies supported numeric provenance links; neither an exact substring nor a matching literal can certify intent.

### 7.2 Assumptions

`Assumption` records a shared, visible assumption with `id`, `origin` (`fixture`, `source`, or `user_confirmed`), and `text`. Assumptions are separate from candidate interpretations and from missing facts. CS-04/CS-08 must not infer a missing percentage, currency, rounding method, or eligibility condition; missing facts belong in extraction diagnostics, not as invented constants.

### 7.3 Provenance sidecar

Live extraction may return an optional `ProvenanceSidecar` (separate from the core envelope, as proposed in the design):

```json
{
  "csl_version": "csl/1",
  "records": [
    {
      "id": "threshold_provenance",
      "kind": "threshold",
      "evidence_id": "limit",
      "definition_id": "cutoff",
      "note": "The 7.0 threshold comes from the pass rule."
    }
  ]
}
```

`kind` is one of `threshold`, `rate`, `unit`, `condition`, or `assumption`. Each record must target at least one of `definition_id`, `interpretation_id` + `output`, or `ast_path`. `validate_provenance_sidecar` checks record shape, unique IDs, and, when a `Specification` is supplied, that referenced evidence, definitions, interpretations, and outputs exist. CS-04 resolves the target and checks supported numeric claims; see the [CS-04 sidecar rules](../engineering/SEMANTIC_VALIDATION.md#sidecar-grounding). CS-08 remains responsible for grounding the translation of source intent.

## 8. Validation errors

`validate_spec` and `validate_provenance_sidecar` accept UTF-8 JSON text/bytes or decoded mappings and raise `ContractValidationError` with `ValidationIssue` records. `Specification.from_json` uses the same decoder and validator. The `Specification` model itself enforces bundle invariants, including through normal Pydantic construction, `model_validate`, and `TypeAdapter` validation. Direct model APIs report model validation failures as Pydantic `ValidationError`; the direct document `model_validate_json` methods use the strict decoder and report its failures as `ContractValidationError`. To enforce JSON lexical rules (such as duplicate keys), pass raw JSON through a CSL document decoder; an already decoded mapping or Pydantic's generic JSON adapter cannot recover lexical information it has discarded. Trusted-data APIs such as `model_construct` and `model_copy(update=...)` are not validation entry points.

Example structured rejection:

```json
{
  "error": "contract_validation_failed",
  "issues": [
    {
      "code": "division_by_zero",
      "path": "$.definitions[3].expr.then_expr.divisor",
      "message": "divisor must be nonzero",
      "details": {"pydantic_type": "division_by_zero"}
    }
  ]
}
```

Stable error codes:

| Code | Stage | Meaning |
| --- | --- | --- |
| `invalid_json` | CS-01 | Invalid UTF-8 bytes or malformed JSON syntax. |
| `duplicate_json_key` | CS-01 | Duplicate object key in JSON. |
| `binary_float_literal` | CS-01 | JSON float or non-finite literal. |
| `unknown_version` | CS-01 | Unsupported `csl_version`. |
| `unknown_field` | CS-01 | Extra field in any object. |
| `unknown_operator` | CS-01 | Unknown AST `type` discriminator. |
| `missing_field` | CS-01 | Required field missing. |
| `invalid_type` | CS-01 / CS-04 | Structural scalar type violation (e.g., bool-as-int) or semantic type error from CS-04. |
| `invalid_number` | CS-01 | Non-integer value supplied for a numeric field. |
| `out_of_safe_integer_range` | CS-01 | Numeric value outside `±(2^53 - 1)`. |
| `missing_unit` | CS-01 | Numeric declaration/constant without a unit. |
| `invalid_unit` | CS-01 | Malformed unit or unit on a boolean. |
| `invalid_scale` | CS-01 | Missing/out-of-range scale or scale on a non-decimal. |
| `invalid_rounding_mode` | CS-01 | Rounding mode outside the five v1 modes. |
| `division_by_zero` | CS-01 | Zero `div_const` divisor. |
| `invalid_divisor` | CS-01 | Negative `div_const` divisor. |
| `invalid_step` | CS-01 | Non-positive quantization step. |
| `invalid_domain` | CS-01 | Missing/mismatched/reversed bounds or bounds on a boolean. |
| `duplicate_identifier` | CS-01 | Duplicate definition, evidence, ambiguity, assumption, interpretation, or provenance ID. |
| `undefined_reference` | CS-01 | Undeclared `ref`, evidence ID, or provenance target. |
| `undefined_input` | CS-01 | `var` names an undeclared input. |
| `forward_reference` | CS-01 | Definition references a later definition. |
| `cyclic_reference` | CS-01 | Reference cycle. |
| `invalid_span` | CS-01 | Invalid evidence offsets or empty quote. |
| `evidence_quote_mismatch` | CS-01 | Quote differs from `source[start:end]`. |
| `invalid_observable` | CS-01 | Duplicate or undeclared observable. |
| `invalid_ambiguity` | CS-01 | Duplicate options/evidence or empty evidence. |
| `invalid_interpretation` | CS-01 | Missing/extra decisions, invalid option, or missing/extra results. |
| `incompatible_output_schema` | CS-04 | Output declarations incompatible across interpretations. |
| `resource_limit` | CS-01 | JSON nesting or collection/declaration count exceeds a limit. |
| `ast_too_deep` | CS-01 | Reference-expanded depth above 24. |
| `ast_too_large` | CS-01 | Expression bundle above 256 nodes. |
| `invalid_provenance` | CS-01 | Provenance record lacks a valid target or pairs fields incorrectly. |
| `invalid_contract` | CS-01 | Other structural contract violation. |

Pydantic errors are translated into these codes; consumers must not parse Pydantic's native error strings. For integer fields, validate scalar type first (a Boolean is not an integer), then the JSON safe range, then field-specific restrictions (e.g. positive divisor/step or valid scale/span), then cross-field rules. Thus an unsafe domain bound reports `out_of_safe_integer_range`, not `invalid_domain`; a reversed pair of safe bounds reports `invalid_domain`. A safe zero divisor reports `division_by_zero`. Before conversion the JSON decoder rejects integer literals with more than 16 digits (excluding the sign) with `out_of_safe_integer_range` at `$`; shorter tokens are converted with bounded work so typed validation can report the field path. Decoder errors precede model validation.

## 9. Reference fixtures and oracles

All fixtures use the same CSL v1 envelope. Expected outcomes are frozen test oracles at this stage; CS-01 does not implement an evaluator.

| Domain | Fixture | Oracle |
| --- | --- | --- |
| Education | [`tests/fixtures/csl/valid/education_grade_rounding.json`](../../tests/fixtures/csl/valid/education_grade_rounding.json) | [`tests/fixtures/csl/oracles/education_grade_rounding.json`](../../tests/fixtures/csl/oracles/education_grade_rounding.json) |
| Checkout | [`tests/fixtures/csl/valid/checkout_discount_shipping.json`](../../tests/fixtures/csl/valid/checkout_discount_shipping.json) | [`tests/fixtures/csl/oracles/checkout_discount_shipping.json`](../../tests/fixtures/csl/oracles/checkout_discount_shipping.json) |
| Employment | [`tests/fixtures/csl/valid/employment_overtime_weekend.json`](../../tests/fixtures/csl/valid/employment_overtime_weekend.json) | [`tests/fixtures/csl/oracles/employment_overtime_weekend.json`](../../tests/fixtures/csl/oracles/employment_overtime_weekend.json) |
| All nodes | [`tests/fixtures/csl/valid/all_nodes.json`](../../tests/fixtures/csl/valid/all_nodes.json) | — |

- **Education:** grade scale 2 in hundredths, domain `0..1000`, threshold `700` (`7.00`), display rounding step `10` (`0.10`) with `HALF_UP`. At `697` (`6.97`) both branches display `700`; branch A (`round_first`) passes and branch B (`compare_first`) fails. The disagreement set is exactly `695..699` inclusive; `694` and `700` agree. If only `displayed` is observable, the branches are equivalent over the whole domain.
- **Checkout:** subtotal in `USD_cent` over `0..100000`, member boolean, four interpretations (additive/sequential stacking × shipping before/after discounts). At `11000` cents for a member the totals are `7700`, `8700`, `7920`, and `8920`. At `14000` cents for a member the totals are `9800`, `10800`, `10080`, and `10080`: with after-discount shipping, the larger additive discount costs `720` cents more because sequential discounts cross the free-shipping threshold.
- **Employment:** base pay in `USD_cent` over `1..10000`, overtime and weekend booleans. At `2000` cents with both flags true, applying the weekend premium to base pay yields `3400`; applying it to pay including overtime yields `3600`. Controls: overtime only `3000`, weekend only `2400`, neither `2000`.
- **Malformed fixtures:** [`tests/fixtures/csl/invalid/manifest.json`](../../tests/fixtures/csl/invalid/manifest.json) maps each invalid payload to its expected structured error code. These cover unknown operators/fields, floats, bool-as-int, missing units/scales, zero/negative divisors, invalid steps/domains, duplicate identifiers/keys, undefined/forward/cyclic references, bad evidence spans/quotes, unknown versions, missing fields, invalid observables/interpretations, and depth/size limits.

## 10. Schema generation and test commands

The committed JSON Schemas are generated from the Pydantic models, not hand-maintained. Generation sorts keys and writes UTF-8 with a trailing newline for deterministic diffs.

```bash
# Install the minimal contract package in a Python 3.12 environment
uv sync --locked --package counterspec-contracts

# Regenerate committed schemas
uv run --locked --package counterspec-contracts python -m counterspec_contracts

# Verify committed schemas are current (suitable for CI)
uv run --locked --package counterspec-contracts python -m counterspec_contracts --check

# Run the contract suite
make test-contracts
```

The JSON Schema describes structural shape and field constraints. Cross-field invariants (reference order/cycles, evidence span equality, interpretation completeness, node/depth budgets) are enforced by `validate_spec`; CI must exercise both the schema drift check and the pytest suite.

## 11. Versioning and change control

- `csl_version` is `"csl/1"` for this contract. Unknown versions are rejected.
- A breaking change to fields, node semantics, rounding, units, or error codes requires a new version once the v1 contract is published, and coordinated updates to CS-03, CS-04, CS-05, CS-07, and fixtures.
- Any shared-interface change must be documented here and in an ADR before downstream code depends on it.
- CS-01 does not implement semantic type checking, concrete evaluation, Z3 compilation, graph construction, Union-Find, counterexample minimization, APIs, frontend, or inference. Those remain with their assigned issues.

## 12. Application health (CS-07)

`GET /health` returns HTTP `200` with JSON `{"status":"ok"}`, without credentials or request payload. It is a process liveness check, not a guarantee that future solver or provider dependencies are ready. The temporary frontend uses this endpoint only. No analysis API is defined by CS-07.

## 13. Bounded equivalence grouping (CS-29)

CS-05 `PairResult` adds a `scope_id` binding the result to the full specification,
selected observables and comparison semantics. `group_equivalent(spec, comparisons)`
requires that binding and preserves the original specification, member models and
all supplied evidence. See the [Python API and limitations](../engineering/SYMBOLIC_SOLVER.md#bounded-equivalence-classes-cs-29)
and [ADR 0004](decisions/0004-scoped-equivalence-evidence.md). No CSL JSON Schema
or HTTP contract changes; CS-09 must define its own response serialization.

## 14. Bounded counterexample minimization (CS-30)

The additive Python API `minimize_counterexample(spec, evidence, *, reference=None,
timeout_ms=2000)` consumes trusted, same-scope CS-05 divergence and returns a
`MinimizationResult` separate from `PairResult`. It does not change proof or
equivalence classifications. See the [objectives and proof requirements](../engineering/SYMBOLIC_SOLVER.md#bounded-counterexample-minimization-cs-30).
No CSL JSON Schema or HTTP contract changes.

## 15. Stateless analysis HTTP API (CS-09 infrastructure)

The default app exposes the following POST routes, with production validation, clarification and export; live extraction requires provider configuration. Use `/openapi.json` for full Pydantic v2 schemas. Send UTF-8 `application/json` (or `application/*+json`); all request objects are closed to extra fields. `specification` is the CSL v1 **object** from §2, not an escaped JSON string or a server-side ID. Except for `/analyze`, every route takes it verbatim and requires semantic validation again. Do not send prior proofs, witnesses, classes, resolution flags, or export artifacts back to the API. None of these authenticate a decision, even with a matching `scope_id`.

| POST route | Request fields | HTTP 200 fields (in addition to `mode`, `limitations`) |
| --- | --- | --- |
| `/analyze` | `text` (nonblank requirement text), `minimize` (optional, default `false`), `language` (optional `"en"` or `"pt-BR"`, default `"en"`) | `specification`, optional `provenance`, `comparison` |
| `/interpretations/inspect` | `specification`, `interpretation_id` | `interpretation` (including decisions and result ASTs), `source`, `source_evidence`, `ambiguities`, `definitions`, `inputs`, `domains`, `outputs`, `observables` |
| `/compare` | `specification`, `interpretation_ids` (optional array of two distinct IDs; omitted or null compares all pairs), `minimize` (optional, default `false`) | `comparison` |
| `/evaluate` | `specification`, `interpretation_id`, `inputs` (complete assignment) | `domains`, `evaluation`, including **all** outputs and trace; never invokes extraction or Z3 |
| `/simulate` | `specification`, `interpretation_ids` (two submitted IDs in A/B order), `seed` (optional), `sample_count` (optional) | `simulation` (synthetic sampling only; see below) |
| `/clarify` | `specification`, `answers` (optional, defaults to `[]`) | `clarification`, `comparison` (recomputed before calling CS-10) |
| `/export` | `specification`, `interpretation_id` (explicitly confirmed candidate), `answers` (optional, defaults to `[]`) | `specification` restricted to the confirmed candidate, `interpretation_id`, `bundle` |

`mode` is `live` or `fixture`, chosen by server wiring, never by a JSON field. `limitations` carries adapter notices such as fixture use or candidate truncation. Optional null fields are omitted in responses. Source, IDs, bounds and traces use the shared CSL types; `inputs` and golden cases use exact integers/ticks or booleans. Each evaluation contains `interpretation_id`, `outputs` (`kind`, `value`, optional `unit`/`scale`), `observables`, and `trace` (`path`, `op`, `result`, and branch/short-circuit/reference/cache metadata as applicable).

### Synthetic impact (CS-15)

`POST /simulate` uses the submitted candidate IDs after CS-01/CS-04 validation, including repeated IDs for self-comparison. It uses no extraction, solver, clarification, or export. `seed` is an integer in `0..4294967295` (default `42`); `sample_count` is an integer in `1..1000` (default `1000`). The distribution ID `independent_uniform_with_replacement_v1` means an independent uniform integer/tick per inclusive numerical domain and a fair draw for each Boolean, in sorted input name order, with replacement. This uses Python 3.12 `random.Random(seed)` (`randint` for numbers, `getrandbits(1)` for Booleans). CSL v1 has no cross-input predicates; textual assumptions are not executable filters.

`simulation` echoes `interpretation_ids`, `seed`, `sample_count`, and `distribution`. A row contributes once to `disagreement_count` if any observable differs. `disagreement_frequency` is that count divided by `sample_count`, as a reduced rational string (or integer string). `observables` maps output names to summaries with `kind` and `disagreements`. Numeric summaries include `unit`, `signed_total` (B − A), `signed_mean` (exact rational over **all** draws), and `largest_absolute_deviation`. These are strings in declared units, not raw ticks or JSON floats; totals and deviations can exceed the CSL safe-integer range. Boolean summaries include `false_to_true` and `true_to_false` (A → B). `examples` contains up to five first distinct disagreeing assignments, each with its 1-based `sample` index, `inputs`, typed observable `outputs` in A/B order, and `differing_observables`. Repeated draws still count in the metrics.

An invalid domain is a validation error. If either CS-03 evaluation fails, even on a non-observable output, no partial report is returned; sampled overflow is HTTP 422 `unsafe_evaluation`. Request deadline exhaustion is HTTP 504. Zero observed disagreements do not establish equivalence or domain-wide numerical safety. See the [reference runs and limits](../engineering/EVALUATION.md#cs-15-synthetic-impact).

### Comparison report

`comparison` contains `scope_id`, `domains`, `observables`, `pairs`, `classes`, `relationships`, and `unresolved_pairs`. A pair reports its `interpretation_ids` in comparison order, `status`, `timed_out`, `solver_elapsed_ms`, optional `reason`, and a `counterexample` **only** for verified divergence. A witness contains `inputs`, two `evaluations` in pair order, and `differing_observables`. A class lists `representative_id` and `member_ids`. Relationships cover the entire candidate set, even when only one pair was requested: `DIRECT_EQUIVALENCE`, `TRANSITIVE_EQUIVALENCE`, `VERIFIED_DIVERGENCE`, or `UNRESOLVED`. Separate classes do not by themselves establish divergence. Bounds and observables are part of the claim, not user-intent resolution. A singleton without any comparison is not a domain-wide safety proof.

Pair statuses: `DIVERGENT`, `EQUIVALENT_WITHIN_DOMAIN`, `UNKNOWN` (with `timed_out: true` for time exhaustion, including unattempted pairs), `EMPTY_DOMAIN`, `UNSAFE_EVALUATION`, `UNSUPPORTED`, and `REPLAY_FAILURE`. These are HTTP 200 analysis outcomes, not equivalent to a request-level error or to each other. `REPLAY_FAILURE` produces no candidate input. When requested, `minimization` is separate from the original verified counterexample: `outcome` is `OPTIMAL`, `TIMEOUT`, `UNKNOWN`, or `REPLAY_FAILURE`; `minimality_proven` is true only for `OPTIMAL`, which includes `selected`. If optimization is inconclusive or its replay fails, use the original CS-05 witness, not an optimizer candidate. If available, `before`/`after` contain `changed_inputs`, `threshold_distance`, `magnitude`, `tie_break`; fractional scores are exact JSON strings. `fallback_reason` describes an unselected optimization.

### Clarification and export

An answer is `{ "ambiguity_id": "…", "option_id": "…" }`. Send the entire ordered history of proposed answers; undo drops the last entry and resubmits. CS-10 must replay history against server-computed evidence. `clarification` contains `status` (`QUESTION`, `RESOLVED`, `INCONCLUSIVE`), `viable_ids`, `history` (validated answer, `eliminated_ids`, `remaining_ids`, `rationale` per decision), `limitations`, and, for `QUESTION`, `question` (`ambiguity_id`, `prompt`, `options`, optional `witness_pair` referencing a freshly verified pair). No question is generated in the HTTP layer.
The production CS-10 adapter ranks CSL ambiguity branches by mutual information
between the answer and the viable CS-29 proof class. Each live class has equal
prior weight, split evenly among its distinct available option IDs for that
question, regardless of candidate count. Only questions with positive gain that
distinguish at least one verified-divergent class pair are eligible. Scores are
compared to 12 decimal places, ties use ascending ambiguity ID, and options are
sorted by ID. When there is a verified pair of viable candidates with different
answers, `witness_pair` links to its concrete inputs, differing observables and
both outputs in `comparison`; an inherited class proof may support a question
without a directly linkable pair.

Replay applies only explicit choices to matching candidate decisions; repeated,
unavailable and non-narrowing answers are rejected. It does not require the same
ranking on subsequent requests, so a changed solver budget cannot rewrite an
accepted decision or change the set restored by undo. `RESOLVED` means one viable
proof class (possibly a singleton), not inferred intent or an extra safety proof.
Unresolved comparisons never merge or eliminate candidates; scores may be
provisional and no supported question means `INCONCLUSIVE`. Missing specification
facts use the existing structured `missing_facts` error at the extraction or
semantic boundary; CSL branch questions do not invent values for missing facts.
Clarification reserves some of the shared request budget for replay and reporting
when comparisons run out of time.

Export requires the chosen candidate to remain viable. Without answers, the full set is viable. With answers it requires a `RESOLVED` replay from CS-10. If multiple candidates remain, export requires a single proven class over **all** declared outputs, not just a display subset. `bundle` contains `summary`, `signature`, `precision_notes`, `cases` (`id`, `inputs`, `expected`), and `pytest_source`. The API replays every expected output through CS-03 and never executes the returned pytest source. The production CS-12 adapter renders the suite with a fixed template and JSON data only. Case IDs are prefixed `witness-`, `boundary-`, or `nominal-`. The target is `implementation.evaluate(inputs)`; both inputs and returned outputs are dictionaries of exact integer/tick or boolean values.

`POST /export` returns the same JSON schema by default. Send `Accept: application/zip` to receive the same artifacts as a `counterspec-acceptance.zip` attachment instead: `clarified-spec.txt`, `specification.json`, `README.txt` (interface and precision), `cases.json`, and `test_acceptance.py`. Errors still use the JSON envelope.

### Resource limits and errors

- 512 KiB streaming request body cap (even without `Content-Length`); UTF-8, strict CSL JSON decoder, 64 levels of JSON nesting including the HTTP envelope, no duplicate keys, floats, non-finite literals or unsafe integers in CSL fields. Existing CSL declaration, AST depth/size, and precision limits in §6.5 apply. Text is capped at 10,000 code points; there are at most 8 candidates, 28 pair attempts, 8 proposed answers and 8 concrete input values. Raw extractor output is capped at 512 KiB per document. Configured live `/analyze` has a 45-second cooperative total budget, with a wall-clock cap of 20 seconds per inference call and at most one repair on invalid model output. Other analysis routes retain their two-second budget. Export bundles allow up to 64 golden cases and 65,536 characters of test source.
- One 2,000 ms monotonic deadline starts before reading the body and includes validation, adapter calls, worker queue time, comparisons, and optimization. Comparison and optimization receive only the remaining milliseconds; discovery and grouping run before optimization. No new solver work starts after exhaustion. Unattempted/late pair proofs become timed-out `UNKNOWN`; completed proofs survive exhaustion in later phases. Non-comparison phases that miss their deadline return HTTP 504. Sync engines/adapters run in the worker pool, not on the event loop. This is a cooperative budget, not a process kill: bounded Python work, native solver teardown, grouping and response serialization can add overhead; downstream adapters must time-limit their own I/O/work to the remaining budget.
- Errors are `{error, message, issues, missing_facts, mode?, dependency?}`. `issues` uses §8 diagnostic records; up to 32 Pydantic request diagnostics are returned. `missing_facts` lists unresolved requirement facts from an adapter, not missing concrete input fields. `mode` is omitted for errors before adapter wiring is known. Unexpected implementation errors remain server errors, not fabricated analysis outcomes.

| HTTP | `error` |
| --- | --- |
| 413 | `payload_too_large` |
| 415 | `unsupported_media_type` |
| 422 | `invalid_request`, `invalid_specification`, `invalid_input`, `invalid_interpretation`, `missing_facts`, `unsupported_specification`, `unsafe_evaluation` |
| 409 | `unresolved_specification` |
| 500 | `inconsistent_comparisons` |
| 502 | `dependency_failure` |
| 503 | `unavailable_dependency` (`dependency` identifies the missing adapter) |
| 504 | `timeout` |

Deployment bounds are additive and use the existing error envelope: the Python entry point reads `PORT`/`HOST`; `COUNTERSPEC_FRONTEND_DIR` serves the compiled SPA on non-API paths; process-level `COUNTERSPEC_MAX_CONCURRENT_REQUESTS` rejects excess in-flight analysis requests with HTTP 503 `unavailable_dependency`; and `COUNTERSPEC_MAX_PROVIDER_CALLS` caps billable provider calls per process with HTTP 503 `unavailable_dependency` (`dependency: "extraction"`). Provider HTTP 402/429 maps to the same 503 `unavailable_dependency` without returning provider bodies. Request body/text limits, the two-attempt extraction cap, and existing timeouts are unchanged.

Python addition: `PairResult.timed_out` defaults to `False`; CS-05 sets it for deadline and Z3 timeout/cancellation outcomes. It does not alter `Status`, scope hashing, or proof rules. See the [adapter handoff and runnable examples](../engineering/ANALYSIS_API.md).

CS-04 implements the existing `SemanticValidator.validate` protocol. `ValidatedSpecification` adds optional normalized `provenance`; CS-09 prefers it over the input sidecar and rechecks retained references. `SemanticResult.graph` is Python-only. See the [semantic validator guide](../engineering/SEMANTIC_VALIDATION.md) and [ADR 0007](decisions/0007-interpretation-normalization.md). No CSL JSON Schema or HTTP shape changes.

CS-26 adds the optional `language` field to `/analyze`. `"pt-BR"` opts into Brazilian Portuguese extraction with deterministic decimal-comma normalization and exact Portuguese source spans; mixed currencies and ambiguous numeric separators are rejected with HTTP 422 `invalid_request` before any provider call, with no currency conversion. The default `"en"` behavior is unchanged. See the [live extraction guide](../engineering/EXTRACTION.md#brazilian-portuguese-opt-in-cs-26).

CS-08 adds no request fields: the production factory installs CS-04 and enables
inference only with server credentials and model configuration. For live extraction,
`missing_facts` (HTTP 422) contains specific questions in the existing `missing_facts`
array; `unsupported_specification` (HTTP 422) contains no partial specification.
Absent configuration, provider/invalid-response failures, and inference timeouts
map to `unavailable_dependency` (503), `dependency_failure` (502), and `timeout`
(504), respectively. See the [live extraction guide](../engineering/EXTRACTION.md).
