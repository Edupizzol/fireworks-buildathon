# CounterSpec Contracts (`counterspec-contracts`)

Authoritative CSL v1 Pydantic v2 models, strict JSON validation, structured errors, and deterministic JSON Schema generation for CounterSpec.

## Scope

- `src/counterspec_contracts/` — typed AST, Specification IR, provenance sidecar, validation, limits, and errors.
- `schemas/` — generated JSON Schemas checked into the repository.
- `tests/` — contract, round-trip, schema, fixture, and malformed-payload tests.

The shared language and mathematical semantics are documented in [docs/architecture/CONTRACTS.md](../../docs/architecture/CONTRACTS.md). The CS-01 decision record is [docs/architecture/decisions/0001-csl-v1-contract.md](../../docs/architecture/decisions/0001-csl-v1-contract.md).

## Commands

Run from the repository root. CS-07 moved the Python lockfile and environment to the workspace root; the standalone `packages/contracts/.venv` and lockfile are no longer used.

```bash
# Install only the contracts package and its test dependencies
uv sync --locked --package counterspec-contracts

# Regenerate schemas
uv run --locked --package counterspec-contracts python -m counterspec_contracts

# Check schema drift and run tests
make schema-check test-contracts
```

## Public API

```python
from counterspec_contracts import (
    ContractValidationError,
    Specification,
    validate_provenance_sidecar,
    validate_spec,
)

spec = validate_spec(json_text)  # returns Specification or raises ContractValidationError
```

`validate_spec` is the authoritative structural validation entry point. It parses JSON with duplicate-key and float-literal rejection, applies strict Pydantic validation, and then enforces cross-field invariants and resource limits. CS-04 owns semantic type checking and cross-interpretation output compatibility; see [CONTRACTS.md](../../docs/architecture/CONTRACTS.md).

Validated collections are tuples and read-only mappings in Python. Use
`Specification.to_json()` for sorted-key serialization with the existing JSON
array/object shapes. For raw JSON, use the CSL document entry points so lexical
checks run before Pydantic validation.
