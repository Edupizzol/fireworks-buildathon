# syntax=docker/dockerfile:1
# Toolchains are pinned to .nvmrc, .python-version, and uv.lock.

FROM node:24.16.0-bookworm-slim AS frontend-builder
WORKDIR /build
COPY package.json package-lock.json ./
COPY apps/frontend/package.json apps/frontend/package.json
RUN npm ci
COPY apps/frontend apps/frontend
# Single-origin build: the browser calls the same host that serves this bundle.
ENV VITE_BACKEND_URL=same-origin
RUN npm run build --workspace apps/frontend

FROM ghcr.io/astral-sh/uv:0.13.17 AS uv

FROM python:3.12.16-slim-bookworm AS python-builder
COPY --from=uv /uv /uvx /usr/local/bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY apps/backend/pyproject.toml apps/backend/pyproject.toml
COPY packages/contracts/pyproject.toml packages/contracts/pyproject.toml
COPY apps/backend/src apps/backend/src
COPY packages/contracts/src packages/contracts/src
RUN uv sync --locked --no-dev --package counterspec-backend --no-editable

FROM python:3.12.16-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    HOST=0.0.0.0 \
    PORT=8000 \
    COUNTERSPEC_FRONTEND_DIR=/app/frontend \
    COUNTERSPEC_CORS_ORIGINS="" \
    COUNTERSPEC_MAX_CONCURRENT_REQUESTS=4 \
    COUNTERSPEC_MAX_PROVIDER_CALLS=100
RUN groupadd --gid 10001 counterspec \
    && useradd --uid 10001 --gid 10001 --home-dir /app --shell /usr/sbin/nologin counterspec
WORKDIR /app
COPY --from=python-builder /app/.venv /app/.venv
COPY --from=frontend-builder /build/apps/frontend/dist /app/frontend
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8000'), timeout=2)"
CMD ["python", "-m", "counterspec_backend"]
