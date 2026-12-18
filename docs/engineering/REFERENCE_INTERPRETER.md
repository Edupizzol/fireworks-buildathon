# CSL v1 reference interpreter (CS-03)

`counterspec_backend.engine` evaluates the shared CSL AST directly. It uses the
standard library and `counterspec_contracts`, not FastAPI, a symbolic compiler,
Z3, generated code, an LLM, or an external service.

## API

```python
evaluate(spec: Specification, interpretation_id: str, inputs: Mapping[str, int | bool]) -> EvaluationResult
```

- Pass a `Specification` from `validate_spec` (or an equivalent validated model
  entry point) and a case-sensitive interpretation ID. CS-01 owns unconditional
  structural validation, including the whole-bundle limits of 256 nodes and
  reference-expanded depth 24. Do not use `model_construct` or unvalidated
  `model_copy(update=...)` as input validation.
- CS-04 must validate the entire specification statically before production
  replay, including unused definitions, both `ite` arms, both Boolean operands,
  and output compatibility. The interpreter checks types where it runs but
  cannot certify that dormant expressions are semantically valid.
- Provide exactly the declared input names, even for unused inputs. Use Python
  `bool` for `bool`, `int` for `int`, and `int` scaled ticks for `decimal`. No
  `float`, `Decimal`, numeric strings, tagged objects, or bool-as-int coercion.
  Numeric bounds are inclusive, in the input's declared units and ticks.
- `EvaluationResult.outputs` is a read-only mapping of **all** declared outputs
  to immutable `Value` records (`kind`, `value`, `unit`, `scale`). `value` is a
  Boolean or exact integer; `scale` applies only to decimals. `observables` is
  the ordered selection for comparison, not an evaluation filter.
- `result.to_payload()` creates fresh JSON-compatible containers with
  `interpretation_id`, `outputs`, `observables`, and `trace`. Absent metadata is
  omitted; decimal payloads retain integer ticks. This is an engine payload,
  not a published HTTP schema.

## Execution and arithmetic

Outputs run in lexicographic name order. Binary expressions run left to right;
only `and` and `or` can skip their right operand (`implies` and `xor` are eager).
`ite` runs its condition followed by just the selected arm. Definitions are
resolved on demand and memoized once per call, across outputs of that call.
Nothing is cached across calls, interpretations, or specifications.

Arithmetic and comparison use exact integers, with no implicit kind, unit, or
scale conversion. `round`, `floor`, and `ceil` round the rational quotient of
actual ticks and the step, then multiply by the step. `div_const` shifts a power
of ten into the numerator or denominator for the target scale and rounds that
exact quotient **once**. All five modes follow [the contract](../architecture/CONTRACTS.md#6-exact-numerical-semantics):
`HALF_UP` ties go away from zero, `HALF_EVEN` ties to an even quotient, and
`FLOOR`, `CEIL`, and `TRUNCATE` go toward negative infinity, positive infinity,
and zero respectively. Integer division keeps integer kind and no scale.

Every reachable numeric AST result is checked against `±(2^53 - 1)` before the
parent can consume it. A large internal numerator or denominator is not an AST
result. A skipped overflowing expression is not a failure. See
[ADR 0002](../architecture/decisions/0002-csl-v1-path-sensitive-overflow.md).

## Trace and errors

`trace` is an immutable tuple of `TraceStep` records in completion (postorder)
order. Each record contains an RFC 6901 JSON Pointer `path` into the original
specification, its `op`, and a typed `result`. An `ite` includes `selected`
(`then_expr` or `else_expr`); a skipped Boolean right operand is indicated by
`short_circuit: true`. Each `ref` records its `reference` definition ID and
`cached` flag. A definition body is traced only on its first demand. Output
roots are identifiable by `/interpretations/<index>/results/<name>`; definition
roots use `/definitions/<index>/expr`. No skipped nodes appear as evaluated.

`EvaluationError` carries a `ValidationIssue` as `.issue` (`code`, `path`,
`message`, `details`). Use the code and path, not the message, for programmatic
handling. `error.to_payload()` returns an `evaluation_failed` envelope with one
entry in `issues`. No partial result or trace is returned. The first failure is
reported: interpretation selection, then input checks (shape, missing names,
extra names, values; each name scan sorted), then left-to-right execution in
sorted output order. Paths are JSON Pointers; input errors refer to the logical
`/inputs` member of a call. Typical codes include `invalid_interpretation`,
`missing_field`, `unknown_field`, `invalid_type`, `invalid_domain`,
`incompatible_output_schema`, and `out_of_safe_integer_range`. Out-of-range
inputs point to the input; arithmetic overflow points to the offending AST node.
Unvalidated or deliberately modified model objects are not a supported API input.

## Reproduce the 6.97 example

Run from the repository root after [setup](DEVELOPMENT.md#clean-checkout-setup):

```bash
uv run --locked --package counterspec-backend python - <<'PY'
import json
from pathlib import Path
from counterspec_backend.engine import evaluate
from counterspec_contracts import format_decimal, validate_spec

path = Path('tests/fixtures/csl/valid/education_grade_rounding.json')
spec = validate_spec(path.read_bytes())
for interpretation_id in ('A', 'B'):
    result = evaluate(spec, interpretation_id, {'grade': 697})
    shown = result.outputs['displayed']
    # The AST preserves scale 2 ("7.00"); this display uses one decimal place.
    print(interpretation_id, format_decimal(shown.value, shown.scale).removesuffix('0'),
          result.outputs['passed'].value)
    print(json.dumps(result.to_payload()))
PY
```

A prints `A 7.0 True`; B prints `B 7.0 False`. Both return 700 ticks at scale 2.

## Integration for CS-05 (and other callers)

Validate structure with CS-01 and all static semantics with CS-04. Decode each
candidate solver assignment into the exact raw tick/Boolean input map. Call
`evaluate` separately with the same `Specification` and inputs for both IDs.
Compare the typed output values for `spec.observables` and retain both traces
when reporting a replayed disagreement. Treat any `EvaluationError` as a
failure to replay a normal output, not as a normal disagreement. Do not use this
interpreter's execution helpers to implement symbolic semantics: independence is
what makes replay a useful check. CS-05 must separately establish path-sensitive
numerical safety across the whole input domain before claiming equivalence.
