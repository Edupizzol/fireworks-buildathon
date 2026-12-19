BACKEND_PORT ?= 8000
FRONTEND_PORT ?= 5173

.PHONY: setup browser backend frontend test test-contracts test-backend test-differential schema-check typecheck build smoke check

setup:
	uv sync --locked --all-packages
	npm ci

browser:
	npm exec -- playwright install --only-shell chromium

backend:
	uv run --locked --package counterspec-backend uvicorn counterspec_backend.api.main:create_app --factory --reload --reload-dir apps/backend/src --host 127.0.0.1 --port $(BACKEND_PORT)

frontend:
	npm run dev --workspace apps/frontend -- --port $(FRONTEND_PORT)

test: test-contracts test-backend test-differential

test-contracts:
	uv run --locked --package counterspec-contracts pytest packages/contracts/tests

test-backend:
	uv run --locked --package counterspec-backend pytest apps/backend/tests

test-differential:
	uv run --locked --package counterspec-backend pytest tests/integration/solver

schema-check:
	uv run --locked --package counterspec-contracts python -m counterspec_contracts --check

typecheck:
	npm run typecheck --workspace apps/frontend

build:
	npm run build --workspace apps/frontend

smoke:
	npm run smoke

check: test schema-check typecheck build smoke
