# Testing Guide

After [setup](DEVELOPMENT.md#clean-checkout-setup), run these commands from the repository root:

| Command | Verification |
| --- | --- |
| `make test-contracts` | Full CSL v1 suite, including fixtures, structured errors, and schema generation. |
| `make test-backend` | Reference interpreter tests (including frozen oracles and exhaustive education replay), symbolic solver, replay, proof grouping and exhaustive small-domain minimization, stateless analysis API integration with trusted fixture overrides, app startup, health/CORS, contract import, and native Z3 loading. |
| `make test` | Both Python suites. |
| `make schema-check` | Compare generated schemas with tracked files; a difference exits nonzero without rewriting the files. |
| `make typecheck` | Strict TypeScript checks for the app, configs, and browser tests. |
| `make build` | Vite production build in `apps/frontend/dist/`. |
| `make smoke` | Chromium tests for successful browser-to-backend health and the unavailable-backend state. |
| `make check` | Both Python suites, schema check, TypeScript check, production build, and Chromium smoke. |

Playwright starts Uvicorn and Vite, waits up to 45 seconds per server, and tears both down after the run. It uses the local fixture-free health endpoint; the unavailable-path test deliberately aborts the browser's health request. Keep smoke ports 18000 and 15173 free; Playwright does not reuse pre-existing servers. Tests do not require provider keys, Nexus, or live inference.

Application CI runs four independent jobs on pull requests and pushes to `main`. The contract and backend jobs use `uv run --locked`; the frontend uses `npm ci`, and the smoke job installs both locked environments and Chromium with its OS dependencies. The separate Repository Hygiene CI is unchanged.

Add deterministic regression tests for new behavior. Report observed results and any skipped or blocked checks before requesting review.

CS-08 uses deterministic mock inference in backend CI. For focused commands and the
opt-in checkout and education provider smoke, see [Live extraction](EXTRACTION.md).
