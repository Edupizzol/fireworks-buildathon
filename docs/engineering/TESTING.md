# Testing Guide

After [setup](DEVELOPMENT.md#clean-checkout-setup), run these commands from the repository root:

| Command | Verification |
| --- | --- |
| `make test-contracts` | Full CSL v1 suite, including fixtures, structured errors, and schema generation. |
| `make test-backend` | Reference interpreter tests (including frozen oracles and exhaustive education replay), symbolic solver, replay, proof grouping and exhaustive small-domain minimization, stateless analysis API integration with trusted fixture overrides, app startup, health/CORS, contract import, and native Z3 loading. |
| `make test-differential` | CS-17 differential tests triangulating CS-03 concrete execution, CS-05 symbolic execution, and exhaustive small-domain enumeration. |
| `make test` | All three Python suites. |
| `make schema-check` | Compare generated schemas with tracked files; a difference exits nonzero without rewriting the files. |
| `make typecheck` | Strict TypeScript checks for the app, configs, and browser tests. |
| `make build` | Vite production build in `apps/frontend/dist/`. |
| `make smoke` | Chromium tests for health, the workbench, and downloading and executing acceptance suites. |
| `make check` | All three Python suites, schema check, TypeScript check, production build, and Chromium smoke. |

Playwright starts Uvicorn and Vite, waits up to 45 seconds per server, and tears both down after the run. Health checks use the same liveness endpoint as production; the unavailable-path test deliberately aborts the browser's health request. Keep smoke ports 18000 and 15173 free; Playwright does not reuse pre-existing servers. Tests do not require provider keys, Nexus, or live inference.

Application CI runs five independent jobs on pull requests and pushes to `main`. The contract, backend, and differential jobs use `uv run --locked`; the frontend uses `npm ci`, and the smoke job installs both locked environments and Chromium with its OS dependencies. The separate Repository Hygiene CI is unchanged.

Add deterministic regression tests for new behavior. Report observed results and any skipped or blocked checks before requesting review.

CS-08 uses deterministic mock inference in backend CI. For focused commands and the
opt-in checkout and education provider smoke, see [Live extraction](EXTRACTION.md).

## CS-17 differential testing

```bash
make test-differential
```

This focused suite lives in `tests/integration/solver/` and triangulates CS-03
concrete execution, CS-05 symbolic lowering/solving, and exhaustive enumeration
of small finite CSL v1 domains. It covers all 26 operator types and all five
rounding modes across deterministic multi-operator pairs, a deterministic
seeded sweep, and Hypothesis property-based programs. Every discovered symbolic
witness is replayed independently through CS-03; `UNKNOWN` outcomes are
reported separately and never treated as agreement. The measured bounds,
program/pair/input counts, disagreement counts, and limitations are recorded in
[the CS-17 differential report](../../evaluation/benchmarks/cs17_differential_report.md).
These checks are bounded: they do not claim universal correctness outside the
tested domains or replace the CS-01/CS-04 validators.

## Deployment checks

```bash
uv run --locked --package counterspec-backend pytest -q apps/backend/tests/test_deployment.py
```

Covers same-origin compiled-frontend serving and SPA refresh fallback, reserved API routes, configurable `PORT` parsing, request concurrency rejection, the process provider-call budget, provider 402/429 quota mapping, and Dockerfile/`.dockerignore` secret and non-root guards. Building and running the image requires Docker; see [Container deployment](DEVELOPMENT.md#container-deployment-single-origin).

## CS-13 browser workflow

```bash
npm run smoke -- workflow.spec.ts
```

The Application CI smoke job runs this spec as part of `make smoke`. Checkout uses a new 4,375-cent boundary and grade rounding uses an 8.4 cutoff. The test-only server replaces only inference completions and explicitly reports **Fixture mode (not live)**. Production extraction/grounding, semantic validation, CSL solving and concrete replay, clarification, and ZIP generation all run. The spec checks that export waits for confirmation and uses the actual downloaded archive to run pytest against independently written correct and wrong implementations. The wrong implementation must fail on an exported witness, not just exit with a collection or infrastructure error.

Domain policy and independent test oracles live under `tests/e2e/`. The core `solver/` and `engine/` packages were reviewed for checkout, education and employment-specific branches; none were found, and neither package was changed for CS-13.

### Opt-in live browser smoke

After `make setup` and `make browser`, run from the repository root in a private Bash terminal (choose a model that supports the production structured-output schema):

```bash
export COUNTERSPEC_INFERENCE_MODEL='YOUR_MODEL_ID'
read -rs -p 'Runtime inference key: ' COUNTERSPEC_INFERENCE_API_KEY; printf '\n'
export COUNTERSPEC_INFERENCE_API_KEY
# Optional: export COUNTERSPEC_INFERENCE_BASE_URL='https://your-provider.example/v1'
# Optional for Fireworks reasoning models: export COUNTERSPEC_INFERENCE_REASONING_EFFORT=none
# Optional reproducibility: export COUNTERSPEC_INFERENCE_SEED=0
COUNTERSPEC_WORKFLOW_LIVE=1 npm run smoke -- workflow.spec.ts
unset COUNTERSPEC_INFERENCE_API_KEY
```

This selects the production factory, requires dedicated runtime credentials, and never substitutes fixtures. On success it prints per-domain browser `/analyze` elapsed time, end-to-end elapsed time (including exported pytest), and the pass/fail verdict for both implementations. On failure it prints the failed stage, elapsed time and a sanitized HTTP status/category when available. Share only those sanitized lines; keep local browser artifacts private. To run the deterministic check intentionally, omit `COUNTERSPEC_WORKFLOW_LIVE=1`.

### Live browser evidence (2026-12-19)

- Model: `accounts/fireworks/models/deepseek-v4p1-flash`; `temperature=0`,
  `COUNTERSPEC_INFERENCE_REASONING_EFFORT=none`, `COUNTERSPEC_INFERENCE_SEED=0`.
- Command: `COUNTERSPEC_WORKFLOW_LIVE=1 npm run smoke -- workflow.spec.ts`.
- Observed: checkout `live analysis=4703 ms, full workflow=8187 ms`; grade
  `live analysis=4714 ms, full workflow=7732 ms`; both printed
  `exported pytest correct=pass wrong=fail (witness)`; `2 passed`, 1 skipped
  (deterministic-only test) in 22.5 s. A second live run also passed both
  domains. No fixture substitution occurred.
