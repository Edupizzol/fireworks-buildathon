"""FastAPI entry point for health and stateless analysis."""

import os
from typing import Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..analysis.adapters import Adapters
from ..analysis.service import DEFAULT_TIMEOUT_MS
from ..clarification import InformationGainClarifier
from ..config import DeploymentSettings
from ..export import AcceptanceExporter
from ..extraction import DEFAULT_ANALYZE_TIMEOUT_MS, LiveExtractor
from ..extraction.provider import BudgetedProvider, ProviderBudget, provider_from_env
from ..interpretations import CSLSemanticValidator
from .analysis import install_analysis
from .concurrency import ConcurrencyGate
from .static import install_frontend

DEFAULT_ORIGINS = "http://127.0.0.1:5173,http://localhost:5173"


def create_app() -> FastAPI:
    app = FastAPI(title="CounterSpec")
    settings = DeploymentSettings.from_env(os.environ)
    app.state.concurrency_gate = ConcurrencyGate(settings.max_concurrent_requests)
    raw_origins = os.environ.get("COUNTERSPEC_CORS_ORIGINS", DEFAULT_ORIGINS)
    origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
    if "*" in origins:
        raise ValueError("COUNTERSPEC_CORS_ORIGINS must list explicit origins")
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"])

    @app.get("/health")
    async def health() -> dict[str, Literal["ok"]]:
        return {"status": "ok"}

    validator = CSLSemanticValidator()
    provider = provider_from_env(os.environ)
    if provider is not None:
        provider = BudgetedProvider(provider, ProviderBudget(settings.max_provider_calls))
    app.state.adapters = Adapters(
        extractor=LiveExtractor(provider, validator) if provider is not None else None,
        semantic_validator=validator,
        clarifier=InformationGainClarifier(),
        exporter=AcceptanceExporter(),
    )
    app.state.analyze_timeout_ms = DEFAULT_ANALYZE_TIMEOUT_MS if provider is not None else DEFAULT_TIMEOUT_MS
    install_analysis(app)
    frontend_dir = os.environ.get("COUNTERSPEC_FRONTEND_DIR", "").strip()
    if frontend_dir:
        install_frontend(app, frontend_dir)
    return app
