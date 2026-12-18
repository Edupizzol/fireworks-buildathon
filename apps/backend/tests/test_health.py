import asyncio

import httpx
import pytest

from counterspec_backend.api.main import create_app


async def read_health(headers: dict[str, str] | None = None) -> httpx.Response:
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get("/health", headers=headers)


def test_health():
    response = asyncio.run(read_health())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("configured", "origin", "allowed"),
    [
        (None, "http://127.0.0.1:5173", True),
        (None, "http://localhost:5173", True),
        (" http://localhost:5174 , http://127.0.0.1:5174 ", "http://localhost:5174", True),
        ("http://localhost:5174", "http://localhost:5173", False),
        ("", "http://localhost:5173", False),
    ],
)
def test_health_cors(monkeypatch, configured, origin, allowed):
    if configured is None:
        monkeypatch.delenv("COUNTERSPEC_CORS_ORIGINS", raising=False)
    else:
        monkeypatch.setenv("COUNTERSPEC_CORS_ORIGINS", configured)
    response = asyncio.run(read_health(headers={"Origin": origin}))

    assert response.headers.get("access-control-allow-origin") == (origin if allowed else None)


def test_wildcard_cors_is_rejected(monkeypatch):
    monkeypatch.setenv("COUNTERSPEC_CORS_ORIGINS", "*")
    with pytest.raises(ValueError, match="explicit origins"):
        create_app()
