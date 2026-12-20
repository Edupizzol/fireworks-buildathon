import asyncio
import json

import httpx
import pytest

from counterspec_backend.api import main
from counterspec_backend.extraction.provider import ChatCompletionsProvider, provider_from_env

from test_extraction import CHECKOUT, EDUCATION, checkout, completion, education


def configure(monkeypatch, handler, *, reasoning_effort=None, seed=None):
    monkeypatch.setenv("COUNTERSPEC_INFERENCE_API_KEY", "inference-test-key")
    monkeypatch.setenv("COUNTERSPEC_INFERENCE_MODEL", "accounts/example/models/mock")
    monkeypatch.delenv("COUNTERSPEC_INFERENCE_BASE_URL", raising=False)
    for key, value in (("COUNTERSPEC_INFERENCE_REASONING_EFFORT", reasoning_effort),
                       ("COUNTERSPEC_INFERENCE_SEED", seed)):
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, str(value))

    def provider(env):
        configured = provider_from_env(env)
        return ChatCompletionsProvider(configured.model, configured.api_key, configured.base_url,
                                       httpx.MockTransport(handler), configured.reasoning_effort, configured.seed)

    monkeypatch.setattr(main, "provider_from_env", provider)
    return main.create_app()


def post(app, path, payload):
    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.post(path, json=payload)
    return asyncio.run(request())


def reply(body, finish="stop"):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": json.dumps(body)},
                                                 "finish_reason": finish}]})


def test_production_factory_calls_structured_provider_semantics_and_solver(monkeypatch):
    calls = []

    async def handle(request):
        calls.append(request)
        return reply(education())

    app = configure(monkeypatch, handle)
    result = post(app, "/analyze", {"text": EDUCATION})
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["mode"] == "live"
    spec = body["specification"]
    assert body["comparison"]["pairs"][0]["status"] == "DIVERGENT"
    assert body["provenance"]["records"][0]["interpretation_id"].startswith("candidate-")
    request, = calls
    assert str(request.url) == "https://api.fireworks.ai/inference/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer inference-test-key"
    payload = json.loads(request.content)
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["response_format"]["json_schema"]["schema"]["$defs"]["specification"]
    assert "Trusted output JSON Schema" not in payload["messages"][0]["content"]
    assert payload["model"] == "accounts/example/models/mock"
    assert "tools" not in payload
    assert [message["role"] for message in payload["messages"]] == ["system", "user"]
    assert json.loads(payload["messages"][1]["content"]) == {"requirements": EDUCATION}
    assert "inference-test-key" not in request.content.decode()
    assert "inference-test-key" not in result.text
    result = post(app, "/evaluate", {
        "specification": spec, "interpretation_id": spec["interpretations"][0]["id"], "inputs": {"grade": 645},
    })
    assert result.status_code == 200
    assert len(calls) == 1


@pytest.mark.parametrize("case,status,code", [
    ("outage", 502, "dependency_failure"), ("redirect", 502, "dependency_failure"),
    ("io_timeout", 504, "timeout"), ("gateway_timeout", 504, "timeout"),
    ("missing", 422, "missing_facts"), ("unsupported", 422, "unsupported_specification"),
    ("bad_envelope", 502, "dependency_failure"),
])
def test_http_failure_classification_is_public_safe_and_not_retried(monkeypatch, case, status, code):
    calls = []
    marker = "private-provider-diagnostic"

    async def handle(request):
        calls.append(request)
        if case == "io_timeout":
            raise httpx.ReadTimeout(marker)
        if case == "missing":
            return reply(completion("missing_facts", facts=["What are the bounds?"]))
        if case == "unsupported":
            return reply(completion("unsupported_specification"))
        if case == "bad_envelope":
            return httpx.Response(200, json={"error": marker})
        return httpx.Response({"outage": 503, "gateway_timeout": 504, "redirect": 307}[case], text=marker,
                              headers={"Location": "https://example.org/untrusted"})

    result = post(configure(monkeypatch, handle), "/analyze", {"text": "A test requirement."})
    assert result.status_code == status
    assert result.json()["error"] == code and result.json()["dependency"] == "extraction"
    if case == "missing":
        assert result.json()["missing_facts"] == ["What are the bounds?"]
    assert marker not in result.text and len(calls) == 1


def test_truncated_completion_is_repaired(monkeypatch, caplog):
    replies = iter([reply(checkout(), finish="length"), reply(checkout())])
    app = configure(monkeypatch, lambda request: next(replies))
    assert post(app, "/analyze", {"text": CHECKOUT}).status_code == 200
    assert next(replies, None) is None
    assert "stage=provider outcome=INCOMPLETE_COMPLETION" in caplog.text
    assert "attempt=1" in caplog.text and "retry=True" in caplog.text


def test_wall_clock_deadline_applies_even_if_transport_never_completes():
    cancelled = []

    async def handle(request):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    provider = ChatCompletionsProvider("mock", "secret", transport=httpx.MockTransport(handle))
    with pytest.raises(TimeoutError):
        provider.complete(system="system", user="user", schema={}, timeout_ms=10)
    assert cancelled == [True]


def test_inference_credentials_are_explicit_and_separate():
    assert provider_from_env({"FIREWORKS_API_KEY": "coding-only", "NEXUS_API_KEY": "coding-only",
                              "COUNTERSPEC_INFERENCE_MODEL": "mock"}) is None
    options = {"COUNTERSPEC_INFERENCE_API_KEY": "private", "COUNTERSPEC_INFERENCE_MODEL": "mock"}
    configured = provider_from_env(options | {"COUNTERSPEC_INFERENCE_BASE_URL": "https://inference.example/v1"})
    assert configured.base_url == "https://inference.example/v1" and "private" not in repr(configured)
    with pytest.raises(ValueError, match="HTTPS base URL"):
        provider_from_env(options | {"COUNTERSPEC_INFERENCE_BASE_URL": "http://inference.example/v1"})
    with pytest.raises(ValueError, match="REASONING_EFFORT"):
        provider_from_env(options | {"COUNTERSPEC_INFERENCE_REASONING_EFFORT": "extreme"})
    configured = provider_from_env(options | {"COUNTERSPEC_INFERENCE_REASONING_EFFORT": "LOW"})
    assert configured.reasoning_effort == "low"
    with pytest.raises(ValueError, match="SEED"):
        provider_from_env(options | {"COUNTERSPEC_INFERENCE_SEED": "abc"})
    with pytest.raises(ValueError, match="SEED"):
        provider_from_env(options | {"COUNTERSPEC_INFERENCE_SEED": "-1"})
    configured = provider_from_env(options | {"COUNTERSPEC_INFERENCE_SEED": "0"})
    assert configured.seed == 0


def test_optional_reasoning_effort_is_forwarded(monkeypatch):
    calls = []

    async def handle(request):
        calls.append(request)
        return reply(checkout())

    app = configure(monkeypatch, handle, reasoning_effort="low")
    assert post(app, "/analyze", {"text": CHECKOUT}).status_code == 200
    request, = calls
    payload = json.loads(request.content)
    assert payload["reasoning_effort"] == "low"
    assert "seed" not in payload


def test_optional_seed_is_forwarded(monkeypatch):
    calls = []

    async def handle(request):
        calls.append(request)
        return reply(checkout())

    app = configure(monkeypatch, handle, seed=0)
    assert post(app, "/analyze", {"text": CHECKOUT}).status_code == 200
    request, = calls
    assert json.loads(request.content)["seed"] == 0
