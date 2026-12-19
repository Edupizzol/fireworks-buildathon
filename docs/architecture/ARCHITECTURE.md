# System Architecture

> Status: CSL v1 contracts and the runnable application foundation are in place. Stateless analysis infrastructure is in place; live pipeline adapters are tracked separately.

## System Overview

*Pending: High-level summary of the system purpose, boundaries, and major runtime interactions.*

## Components

- `apps/backend`: FastAPI HTTP entry point and an independent [CSL reference interpreter](../engineering/REFERENCE_INTERPRETER.md) in the sibling `engine` package. The interpreter consumes the shared typed CSL AST without using the HTTP layer or a solver.
- `counterspec_backend.solver`: [CSL symbolic compiler and pairwise solver](../engineering/SYMBOLIC_SOLVER.md). It checks domain satisfiability and numerical safety before comparing observables; SAT candidates are verified by the independent interpreter. [CS-29 grouping](../engineering/SYMBOLIC_SOLVER.md#bounded-equivalence-classes-cs-29) consumes these scoped results without calling Z3.
- `counterspec_backend.interpretations`: [CSL static validation and interpretation graphs](../engineering/SEMANTIC_VALIDATION.md), before evaluation or comparison.
- `counterspec_backend.analysis`: stateless orchestration across semantic validation, the concrete interpreter, and the symbolic solver. The HTTP layer handles raw CSL decoding, typed requests/responses, and error translation. See the [API contract](CONTRACTS.md#15-stateless-analysis-http-api-cs-09-infrastructure) and [adapter handoff](../engineering/ANALYSIS_API.md).
- `counterspec_backend.impact`: bounded synthetic sampling and aggregation via CS-03 only. Its [standalone endpoint](CONTRACTS.md#synthetic-impact-cs-15) does not participate in solving, clarification, or export.
- `apps/frontend`: React browser app with a separate sampled impact panel in the analysis workbench.
- `packages/contracts`: authoritative CSL v1 models, schema generation, and structural validation.

## Data Flow

Analysis decodes raw extraction output and passes it through the server-side semantic adapter before any solver work. Subsequent requests resubmit the CSL document and revalidate it; concrete evaluation requires neither extraction nor symbolic comparison. Clarification and export recompute proofs rather than trusting client state.

## Technology Stack

Python 3.12 with uv, FastAPI/Uvicorn, Pydantic v2, and Z3; React and TypeScript with Vite; pytest and Playwright Chromium in GitHub Actions. CS-07 does not configure storage or inference.

## Architectural Decisions

Significant architectural choices are tracked as Architecture Decision Records (ADRs) in [decisions/](decisions/README.md).

## Failure Handling

The HTTP request carries one cooperative deadline into worker-thread orchestration. Comparison discovery precedes optional minimization; inconclusive optimization leaves the original verified witness intact. Missing production adapters return structured errors without fallback to fixture content.

## Security Considerations

- The container serves the compiled frontend and API from one origin, so deployment does not need cross-origin browser access; `COUNTERSPEC_CORS_ORIGINS` remains an explicit allowlist for local or cross-origin development.
- The runtime image runs as non-root UID `10001`. `.dockerignore` excludes `.env*`, credentials, local environments, and private evidence. Provider credentials are read only from server-side runtime environment variables, never build arguments, frontend `VITE_` variables, logs, error responses, or container layers.
- Request bodies are capped at 512 KiB, requirement text at 10,000 code points, and live extraction to at most two provider calls per `/analyze` (20 s per call, 45 s total). Process-level request concurrency and provider-call budgets bound billing exposure; excess requests and provider 402/429 responses return public-safe HTTP 503 `unavailable_dependency` errors.
- The credential-free fixture demo is static frontend data explicitly labelled "Static example mode (not live)"; missing or failed provider configuration never silently substitutes fixture content.
