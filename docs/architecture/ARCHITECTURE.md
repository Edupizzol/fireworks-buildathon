# System Architecture

> Status: CSL v1 contracts and the runnable application foundation are in place. Product pipeline implementation is tracked separately.

## System Overview

*Pending: High-level summary of the system purpose, boundaries, and major runtime interactions.*

## Components

- `apps/backend`: FastAPI HTTP entry point and an independent [CSL reference interpreter](../engineering/REFERENCE_INTERPRETER.md) in the sibling `engine` package. The interpreter consumes the shared typed CSL AST without using the HTTP layer or a solver.
- `counterspec_backend.solver`: [CSL symbolic compiler and pairwise solver](../engineering/SYMBOLIC_SOLVER.md). It checks domain satisfiability and numerical safety before comparing observables; SAT candidates are verified by the independent interpreter. [CS-29 grouping](../engineering/SYMBOLIC_SOLVER.md#bounded-equivalence-classes-cs-29) consumes these scoped results without calling Z3. No HTTP integration is provided.
- `apps/frontend`: React browser app. CS-07 only connects to the backend health endpoint.
- `packages/contracts`: authoritative CSL v1 models, schema generation, and structural validation.

## Data Flow

*Pending: End-to-end request, inference, persistence, and event flows between components.*

## Technology Stack

Python 3.12 with uv, FastAPI/Uvicorn, Pydantic v2, and Z3; React and TypeScript with Vite; pytest and Playwright Chromium in GitHub Actions. CS-07 does not configure storage or inference.

## Architectural Decisions

Significant architectural choices are tracked as Architecture Decision Records (ADRs) in [decisions/](decisions/README.md).

## Failure Handling

*Pending: Timeout budgets, retry policies, fallback behavior, error propagation, and observability.*

## Security Considerations

*Pending: Authentication, authorization, secret management, input validation, data handling, and threat boundaries.*
