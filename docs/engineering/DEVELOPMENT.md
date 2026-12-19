# Development Guide

## Clean-checkout setup

From the repository root, use GNU Make, **uv 0.13.17**, Python **3.12** (the checkout pins **3.12.16**), and Node.js **24.16.0** with bundled **npm 11.13.0**. Install uv before running the commands below. The `nvm` commands assume nvm is installed; with another Node version manager, select the same version from `.nvmrc`.

```bash
nvm install
nvm use
make setup
make browser
make check
```

uv fetches the pinned Python if it is not installed. On Linux, if Chromium needs OS libraries, run `npm exec -- playwright install --with-deps --only-shell chromium` instead of `make browser`; installing OS packages may require administrator access. First-time setup needs access to package registries and the browser download. Running the applications and tests does not require external application services or credentials.

`make setup` runs `uv sync --locked --all-packages` and `npm ci`. Python uses one root `.venv` and one root `uv.lock` for both member packages. The backend declares `counterspec-contracts` as an editable workspace dependency; Pydantic and other shared packages have one resolution. The previous `packages/contracts/.venv` is no longer used; see the [contracts README](../../packages/contracts/README.md) for contract-only commands. The Node workspace has one root `package-lock.json` for the frontend and root browser tests. Use `uv lock` or `npm install --package-lock-only` from the root after intentional manifest changes, review the resulting diff, and commit the corresponding lockfile.

## Local launch and environment

From the root, in separate terminals:

```bash
make backend   # Uvicorn with reload at http://127.0.0.1:8000
make frontend  # Vite at http://127.0.0.1:5173
```

Open the frontend address for the [exploration workbench](EXPLORATION_FRONTEND.md); its header shows the result of `GET /health`. The endpoint can also be checked with `curl --fail http://127.0.0.1:8000/health`. `make smoke` and `make check` use separate ports (18000 and 15173), so your development servers can stay running. If the default development ports are busy, set `BACKEND_PORT` or `FRONTEND_PORT` on the respective `make` command and update the other app’s URL or CORS setting to match.

No env file is needed. [.env.example](../../.env.example) documents the defaults:

- **Backend**: export `COUNTERSPEC_CORS_ORIGINS` before `make backend` to override the comma-separated allowlist of frontend origins. The default allows `http://127.0.0.1:5173` and `http://localhost:5173`; an empty setting disables cross-origin access. Use explicit origins without a trailing slash. The backend does not automatically load a root `.env` file.
- **Frontend**: set `VITE_BACKEND_URL` when launching Vite or building, or put it in `apps/frontend/.env.local`. Use the backend origin, not a `/health` URL. The default is `http://127.0.0.1:8000`. Vite embeds this setting at build time; never use it for secrets.

## Container deployment (single origin)

The root `Dockerfile` builds the frontend and backend in separate pinned stages (Node **24.16.0**, Python **3.12.16**, uv **0.13.17**) using `package-lock.json` and `uv.lock`. The runtime image serves the compiled frontend and existing API from one origin on `PORT` (default `8000`), runs as non-root UID `10001`, and exposes `GET /health`.

```bash
# Build and run the credential-free fixture demo
docker build -t counterspec .
docker run --rm -p 8000:8000 --name counterspec counterspec
curl --fail http://127.0.0.1:8000/health

# Minimal local Compose configuration
docker compose up --build

# Configurable container port
PORT=8080 docker run --rm -p 8080:8080 -e PORT=8080 counterspec
```

Compose interpolates `PORT` and provider variables from the shell or a local untracked `.env`; never commit `.env`. Open `http://127.0.0.1:8000/` for the workbench and `http://127.0.0.1:8000/?view=fixtures` for the credential-free **Static example mode (not live)** demo. The server returns `index.html` for client-side paths and refreshes while keeping `/health`, `/analyze`, `/interpretations/*`, `/compare`, `/evaluate`, `/simulate`, `/clarify`, `/export`, and generated API docs on their API routes. To exercise the same-origin path without Docker:

```bash
VITE_BACKEND_URL=same-origin npm run build --workspace apps/frontend
COUNTERSPEC_FRONTEND_DIR=apps/frontend/dist COUNTERSPEC_CORS_ORIGINS= \
  .venv/bin/python -m counterspec_backend
```

### Production configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `PORT` | `8000` | Container/listener port read by `python -m counterspec_backend`. |
| `HOST` | `127.0.0.1` | Listener host in the Python entry point; the image sets `0.0.0.0`. |
| `COUNTERSPEC_FRONTEND_DIR` | unset | Compiled frontend directory to serve on the same origin; the image uses `/app/frontend`. |
| `COUNTERSPEC_CORS_ORIGINS` | dev Vite origins | Explicit cross-origin allowlist; the image sets it empty because deployment is same-origin. |
| `COUNTERSPEC_MAX_CONCURRENT_REQUESTS` | `4` | In-flight analysis API requests (1–64). Excess requests return HTTP 503 `unavailable_dependency` without queueing. |
| `COUNTERSPEC_MAX_PROVIDER_CALLS` | `100` | Process-lifetime billable provider call cap (1–10000). Restart resets it; replicas multiply it. |
| `COUNTERSPEC_INFERENCE_API_KEY` / `MODEL` / `BASE_URL` | unset | Optional runtime-only live inference. Never pass these as build args, `VITE_` variables, or committed files. |

Existing bounds still apply: 512 KiB streaming request bodies, 10,000 code-point requirement text, at most two provider calls per `/analyze` (one initial call plus one repair), 20 seconds per provider call, a 45-second live `/analyze` budget, and a 2-second budget on other analysis routes. The container runs one Uvicorn process by default.

### Offline behavior and quota exhaustion

- The static fixture demo is bundled in the frontend and needs no credentials, API, or network; it is explicitly labelled **Static example mode (not live)**.
- Without provider configuration, `/analyze` returns HTTP 503 `unavailable_dependency` (`dependency: "extraction"`, `mode: "live"`) and never substitutes fixture content. `/health` and the submitted-CSL routes (`/interpretations/inspect`, `/compare`, `/evaluate`, `/simulate`, `/clarify`, `/export`) remain available.
- Reaching `COUNTERSPEC_MAX_PROVIDER_CALLS` returns HTTP 503 `unavailable_dependency` with `Inference provider call budget exhausted`; no further provider call is made until the process restarts or the cap is raised. Provider HTTP 402/429 responses map to HTTP 503 `unavailable_dependency` (`Inference provider quota or rate limit exceeded`) without retrying or exposing provider bodies. Provider 408/504 responses return HTTP 504 `timeout`; other transport/provider failures return HTTP 502 `dependency_failure`.
- Credentials are read only from server-side runtime environment variables. They are not embedded in frontend bundles, build arguments, logs, error responses, or image layers.

## Contributor boundaries

| Area | Location and convention |
| --- | --- |
| Shared CSL | `packages/contracts/src/counterspec_contracts/`; import `Specification`, `validate_spec`, and diagnostics from `counterspec_contracts`. Do not duplicate the types in backend modules. |
| Backend | `apps/backend/src/counterspec_backend/`; put HTTP handlers in `api/`, and put the concrete interpreter (`engine/`), semantic validation (`interpretations/`), symbolic solver (`solver/`), and extraction (`extraction/`) in their own sibling packages as those issues land. Keep engine logic independent of FastAPI. |
| Frontend | `apps/frontend/src/`; shared workbench components live under `components/`, and typed API/state logic lives under `exploration/`. |
| Tests | Keep backend tests in `apps/backend/tests/`. Reuse canonical fixtures in `tests/fixtures/csl/`. Put future cross-module/API integration tests in `tests/integration/` and browser tests in `tests/e2e/`. |

**Heitor:** use the frontend workspace for the CS-06 static fixture prototype. Keep analysis API wiring for Eduardo’s CS-11. For CS-04 and CS-08, add the backend sibling packages above and consume the shared contract; do not put interpretation or extraction logic in the health app. Start with `make typecheck build` for frontend work or `make test-contracts test-backend` for backend work; run `make check` before handoff.

See the [Testing Guide](TESTING.md), [Contributing Guide](../../CONTRIBUTING.md), and [agent instructions](../../AGENTS.md).
