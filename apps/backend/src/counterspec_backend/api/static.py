"""Serve the compiled frontend from the API origin when configured."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# API, health, and generated-docs paths must never fall through to the SPA shell.
RESERVED_PATHS = (
    "/health", "/analyze", "/interpretations", "/compare", "/evaluate", "/simulate",
    "/clarify", "/export", "/openapi.json", "/docs", "/redoc",
)


def install_frontend(app: FastAPI, directory: str | Path) -> None:
    root = Path(directory).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise ValueError(f"COUNTERSPEC_FRONTEND_DIR must contain index.html: {root}")
    assets = root / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="frontend-assets")

    @app.get("/", include_in_schema=False)
    async def frontend_index() -> FileResponse:
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend_fallback(path: str) -> FileResponse:
        normalized = "/" + path.lstrip("/")
        if any(normalized == prefix or normalized.startswith(prefix + "/") for prefix in RESERVED_PATHS):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (root / path).resolve()
        if candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        # Client-side routes and refreshes receive the SPA shell.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
