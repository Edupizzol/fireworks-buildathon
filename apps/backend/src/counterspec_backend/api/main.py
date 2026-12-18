"""FastAPI entry point for the development foundation."""

import os
from typing import Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

DEFAULT_ORIGINS = "http://127.0.0.1:5173,http://localhost:5173"


def create_app() -> FastAPI:
    app = FastAPI(title="CounterSpec")
    raw_origins = os.environ.get("COUNTERSPEC_CORS_ORIGINS", DEFAULT_ORIGINS)
    origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
    if "*" in origins:
        raise ValueError("COUNTERSPEC_CORS_ORIGINS must list explicit origins")
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET"])

    @app.get("/health")
    async def health() -> dict[str, Literal["ok"]]:
        return {"status": "ok"}

    return app
