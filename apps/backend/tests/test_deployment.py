"""Focused deployment checks: same-origin serving, bounds, and secret hygiene."""

import asyncio
from dataclasses import replace
from pathlib import Path
from threading import Event

import httpx
import pytest

from counterspec_backend.analysis.adapters import AnalysisFailure
from counterspec_backend.api import main
from counterspec_backend.api.analysis import get_adapters
from counterspec_backend.config import DeploymentSettings, ServerSettings
from counterspec_backend.extraction.provider import ChatCompletionsProvider

ROOT = Path(__file__).resolve().parents[3]


def request(app, method: str, path: str, **kwargs) -> httpx.Response:
    async def run() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            return await client.request(method, path, **kwargs)
    return asyncio.run(run())


def test_compiled_frontend_is_served_same_origin_with_spa_fallback(monkeypatch, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>CounterSpec</title>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")
    monkeypatch.setenv("COUNTERSPEC_FRONTEND_DIR", str(tmp_path))
    monkeypatch.delenv("COUNTERSPEC_INFERENCE_API_KEY", raising=False)
    monkeypatch.delenv("COUNTERSPEC_INFERENCE_MODEL", raising=False)
    app = main.create_app()

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            root = await client.get("/")
            asset = await client.get("/assets/app.js")
            refresh = await client.get("/workbench/checkout?view=fixtures")
            fixture_demo = await client.get("/?view=fixtures")
            health = await client.get("/health")
            api_get = await client.get("/analyze")
            assert (await client.get("/simulate")).status_code == 404
            api_post = await client.post("/analyze", json={"text": "A requirement."})
            missing_asset = await client.get("/assets/missing.js")
        return root, asset, refresh, fixture_demo, health, api_get, api_post, missing_asset

    root, asset, refresh, fixture_demo, health, api_get, api_post, missing_asset = asyncio.run(run())
    assert root.status_code == 200 and "CounterSpec" in root.text
    assert root.headers["content-type"].startswith("text/html")
    assert asset.status_code == 200 and "console.log" in asset.text
    assert refresh.status_code == 200 and "CounterSpec" in refresh.text
    assert fixture_demo.status_code == 200 and "CounterSpec" in fixture_demo.text
    assert health.status_code == 200 and health.json() == {"status": "ok"}
    assert api_get.status_code == 404
    assert api_post.status_code == 503
    assert api_post.json()["error"] == "unavailable_dependency"
    assert api_post.json()["dependency"] == "extraction"
    assert missing_asset.status_code == 404


def test_frontend_directory_requires_index(monkeypatch, tmp_path):
    monkeypatch.setenv("COUNTERSPEC_FRONTEND_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="index.html"):
        main.create_app()


def test_request_concurrency_is_bounded(monkeypatch):
    monkeypatch.setenv("COUNTERSPEC_MAX_CONCURRENT_REQUESTS", "1")
    started = Event()
    release = Event()

    class BlockingExtractor:
        def extract(self, text, *, deadline, language="en"):
            started.set()
            if not release.wait(5):
                raise AnalysisFailure("timeout", "Test extractor timed out", dependency="extraction")
            raise AnalysisFailure("dependency_failure", "Synthetic extraction failure", dependency="extraction")

    app = main.create_app()
    app.dependency_overrides[get_adapters] = lambda: replace(app.state.adapters, extractor=BlockingExtractor())

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            first = asyncio.create_task(client.post("/analyze", json={"text": "A requirement."}))
            try:
                assert await asyncio.to_thread(started.wait, 2)
                second = await client.post("/analyze", json={"text": "A requirement."})
                assert second.status_code == 503
                assert second.json()["error"] == "unavailable_dependency"
                assert "concurrency" in second.json()["message"]
            finally:
                release.set()
            first_response = await first
            assert first_response.status_code == 502
            assert first_response.json()["error"] == "dependency_failure"

    asyncio.run(run())


def test_provider_call_budget_is_bounded(monkeypatch):
    monkeypatch.setenv("COUNTERSPEC_MAX_PROVIDER_CALLS", "1")
    calls: list[str] = []

    class CountingProvider:
        def complete(self, *, system, user, schema, timeout_ms):
            calls.append(user)
            raise AnalysisFailure("dependency_failure", "Synthetic provider outage", dependency="extraction")

    monkeypatch.setattr(main, "provider_from_env", lambda env: CountingProvider())
    app = main.create_app()

    first = request(app, "POST", "/analyze", json={"text": "A requirement."})
    assert first.status_code == 502
    assert first.json()["error"] == "dependency_failure"
    second = request(app, "POST", "/analyze", json={"text": "A requirement."})
    assert second.status_code == 503
    assert second.json()["error"] == "unavailable_dependency"
    assert second.json()["dependency"] == "extraction"
    assert "budget exhausted" in second.json()["message"]
    assert len(calls) == 1


@pytest.mark.parametrize("status", [402, 429])
def test_provider_quota_exhaustion_is_public_safe(status):
    marker = "private-provider-quota-detail"

    async def handler(request):
        return httpx.Response(status, text=marker)

    provider = ChatCompletionsProvider("mock-model", "runtime-secret", transport=httpx.MockTransport(handler))
    with pytest.raises(AnalysisFailure) as caught:
        provider.complete(system="system", user="user", schema={}, timeout_ms=1_000)
    assert caught.value.code == "unavailable_dependency"
    assert caught.value.dependency == "extraction"
    assert "quota" in str(caught.value)
    assert marker not in str(caught.value)
    assert "runtime-secret" not in repr(provider)


def test_server_settings_read_configurable_port():
    assert ServerSettings.from_env({}) == ServerSettings("127.0.0.1", 8000)
    assert ServerSettings.from_env({"HOST": "0.0.0.0", "PORT": "8080"}) == ServerSettings("0.0.0.0", 8080)
    with pytest.raises(ValueError, match="PORT"):
        ServerSettings.from_env({"PORT": "0"})


@pytest.mark.parametrize("env", [
    {"COUNTERSPEC_MAX_CONCURRENT_REQUESTS": "0"},
    {"COUNTERSPEC_MAX_CONCURRENT_REQUESTS": "65"},
    {"COUNTERSPEC_MAX_CONCURRENT_REQUESTS": "many"},
    {"COUNTERSPEC_MAX_PROVIDER_CALLS": "0"},
    {"COUNTERSPEC_MAX_PROVIDER_CALLS": "10001"},
])
def test_invalid_deployment_bounds_are_rejected(env):
    with pytest.raises(ValueError):
        DeploymentSettings.from_env(env)


def test_container_files_keep_credentials_runtime_only_and_runtime_non_root():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert "COUNTERSPEC_INFERENCE_API_KEY" not in dockerfile
    assert "VITE_BACKEND_URL=same-origin" in dockerfile
    assert "USER 10001:10001" in dockerfile
    assert ".env" in dockerignore
    assert "apps/frontend/dist/" in dockerignore
