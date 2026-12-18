# 0001: CSL v1 contract and validation boundary

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

CS-01 must establish the shared CounterSpec Language (CSL) v1 contract before the extractor, semantic validator, concrete interpreter, symbolic compiler, API, and frontend can be built independently. The design draft proposed a wire envelope and semantics; the revised GitHub issue #1 specifies the outer Specification IR, a `type`-discriminated AST, five rounding modes, and explicit target precision/rounding for `div_const`. The two sources used different field names and two details needed reconciliation:

1. The draft's `div_const` returned a transient exact fraction that required an immediate precision parent and only supported `half_away`; issue #1 requires an explicit target precision and rounding mode on `div_const` and five rounding modes.
2. The draft used scaled integer ticks for `decimal`; issue #1's wording mentions exact string literal serialization.

## Decision

1. **Issue-aligned canonical names.** Use `csl_version: "csl/1"`, `source`, `inputs`, `domains`, `outputs`, `observables`, `assumptions`, `source_evidence`, `definitions`, `ambiguities`, and `interpretations`. Use `type` as the AST discriminator. Primitive kinds are `int`, `decimal`, and `bool`. Operators use `gte`/`lte`. The draft's `version`, `choices`, `branches`, `evidence`, `op`, `Decimal`/`Int`/`Bool`, `ge`, and `half_away` map to these names.
2. **Explicit division rounding.** `div_const` carries `divisor`, `target_scale`, and `mode`. It computes the exact rational quotient of ticks and rounds once to `target_scale`; no bare fractional output exists. This replaces the draft's transient-fraction parent constraint while preserving its exactness goal.
3. **Exact integer ticks on the wire.** `decimal` values are exact integer ticks plus a scale in `1..6`, matching the design's `697 = 6.97` example and the fixture totals in cents. JSON floats and numeric strings are rejected. `format_decimal` provides exact string rendering for display/export without changing the wire representation.
4. **Five rounding modes.** `HALF_UP` is nearest with ties away from zero (the draft's `half_away`). `HALF_EVEN`, `FLOOR`, `CEIL`, and `TRUNCATE` are defined with exact formulas in [CONTRACTS.md](../CONTRACTS.md). `floor` and `ceil` nodes are equivalent to `round` with the corresponding mode.
5. **Separate declarations and domains.** `inputs` holds kind/unit/scale declarations; `domains` holds inclusive bounds (or `{}` for booleans). Keys must match, and bounds use the input's wire representation.
6. **Strict CS-01 / CS-04 boundary.** CS-01 owns JSON shape, strict scalar types, local node invariants, duplicate IDs, reference existence/order/cycles, evidence span mechanics, interpretation completeness, observable selection, and resource limits. CS-04 owns static type inference, unit/scale compatibility, `ite`/output compatibility, quote intent, provenance grounding, deduplication, and candidate caps. CS-01 defines `invalid_type` and `incompatible_output_schema` codes but does not duplicate CS-04's type checker.
7. **Generated schema.** The committed JSON Schemas are generated deterministically from the Pydantic v2 models and checked for drift.

## Consequences

- CS-03, CS-04, and CS-05 consume one immutable, typed AST and one canonical envelope. No domain-specific branches are needed in execution engines.
- The issue-compliant `div_const` is simpler for interpreters and Z3 (constant divisor, explicit scale/mode) and avoids parent-sensitive typing. Downstream components must use `target_scale` and `mode` rather than expecting a transient fractional type.
- Decimal values remain exact integer ticks; frontend/export code must use `format_decimal` or an equivalent exact renderer, never binary floating point.
- CS-04 must implement the semantic checks listed in [CONTRACTS.md](../CONTRACTS.md) section 5.3; CS-01's acceptance does not replace them.
- Resource limits are conservative starting budgets (8 inputs/outputs/interpretations/ambiguities, 256 nodes, depth 24, scale 1..6). They should be measured and revised only through a contract version change.
