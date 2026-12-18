# CounterSpec Contracts (`counterspec-contracts`)

Authoritative CSL v1 Pydantic v2 models, strict JSON validation, structured errors, and deterministic JSON Schema generation for CounterSpec.

## Scope

- `src/counterspec_contracts/` — typed AST, Specification IR, provenance sidecar, validation, limits, and errors.
- `schemas/` — generated JSON Schemas checked into the repository.
- `tests/` — contract, round-trip, schema, fixture, and malformed-payload tests.

The shared language and mathematical semantics are documented in [docs/architecture/CONTRACTS.md](../../docs/architecture/CONTRACTS.md). The CS-01 decision record is [docs/architecture/decisions/0001-csl-v1-contract.md](../../docs/architecture/decisions/0001-csl-v1-contract.md).

## Commands

```bash
# Resolve dependencies in a Python 3.12 environment
uv sync --project packages/contracts

# Regenerate schemas
packages/contracts/.venv/bin/python -m counterspec_contracts

# Check schema drift
packages/contracts/.venv/bin/python -m counterspec_contracts --check

# Run tests
packages/contracts/.venv/bin/pytest packages/contracts/tests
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
