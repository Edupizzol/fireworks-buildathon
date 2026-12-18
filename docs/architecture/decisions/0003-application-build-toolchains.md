# 0003: Locked application workspaces and CI

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

CS-07 needs runnable apps and deterministic checks for two parallel development tracks without restructuring the CSL v1 package or introducing external services.

## Decision

Use a root uv workspace for the existing contracts project and the FastAPI backend. Move the existing lock to the root, retain the contract dependency resolution, and install the contract package through its workspace declaration. Use a private root npm workspace so the frontend and shared browser tests use one Node lockfile. Keep four parallel application CI jobs separate from repository hygiene. Let Playwright own both loopback servers and their lifecycle instead of starting background processes in CI shell scripts.

## Consequences

Use root commands and lockfiles even for isolated contract work; CI can still install only the Python package it is testing. Health runs without any solver computation, inference, or credentials. Engine and product UI modules land in their respective issues.
