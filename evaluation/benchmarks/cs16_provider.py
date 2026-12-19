"""Metered Chat Completions provider for the CS-16 benchmark harness."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass

import httpx

from counterspec_backend.analysis.adapters import AnalysisFailure
from counterspec_backend.analysis.service import MAX_PAYLOAD_BYTES
from counterspec_backend.extraction.provider import InvalidCompletion, provider_from_env

DEFAULT_BASE_URL = "https://api.fireworks.ai/inference/v1"


@dataclass(slots=True)
class _RecordUsage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    input_missing: bool = False
    output_missing: bool = False


def _token_count(usage: Mapping[str, object], *keys: str) -> int | None:
    for key in keys:
        value = usage.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


class MeteredChatProvider:
    """Call the Fireworks-compatible Chat Completions endpoint and record usage.

    The provider implements the same call shape as ``ChatCompletionsProvider``
    but keeps per-record call and token counters for the benchmark output. It
    never records prompts, raw completions, credentials, or provider diagnostics.
    """

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
        reasoning_effort: str | None = None,
        seed: int | None = None,
    ) -> None:
        url = httpx.URL(base_url)
        if url.scheme != "https" or not url.host or url.userinfo or url.query or url.fragment:
            raise ValueError("COUNTERSPEC_INFERENCE_BASE_URL must be an HTTPS base URL")
        self.model = model
        self.api_key = api_key
        self.base_url = str(url).rstrip("/")
        self.transport = transport
        self.reasoning_effort = reasoning_effort
        self.seed = seed
        self._record = _RecordUsage()

    def begin_record(self) -> None:
        self._record = _RecordUsage()

    def record_usage(self) -> dict[str, int | None]:
        calls = self._record.calls
        return {
            "calls": calls,
            "input_tokens": None if calls == 0 or self._record.input_missing else self._record.input_tokens,
            "output_tokens": None if calls == 0 or self._record.output_missing else self._record.output_tokens,
        }

    def complete(
        self,
        *,
        system: str,
        user: str,
        schema: dict,
        timeout_ms: int,
        schema_name: str = "csl_v1_extraction",
    ) -> str:
        """Return model text, matching ``StructuredProvider.complete``."""

        self._record.calls += 1
        loop = asyncio.new_event_loop()
        try:
            text, usage = loop.run_until_complete(
                self._complete(system, user, schema, timeout_ms, schema_name),
            )
        except (TimeoutError, httpx.TimeoutException):
            self._record.input_missing = True
            self._record.output_missing = True
            raise TimeoutError("Inference timed out") from None
        except httpx.HTTPError:
            self._record.input_missing = True
            self._record.output_missing = True
            raise AnalysisFailure(
                "dependency_failure", "Inference provider request failed", dependency="extraction",
            ) from None
        except Exception:
            self._record.input_missing = True
            self._record.output_missing = True
            raise
        finally:
            loop.close()

        if not isinstance(usage, Mapping):
            self._record.input_missing = True
            self._record.output_missing = True
        else:
            input_tokens = _token_count(usage, "prompt_tokens", "input_tokens")
            output_tokens = _token_count(usage, "completion_tokens", "output_tokens")
            if input_tokens is None:
                self._record.input_missing = True
            else:
                self._record.input_tokens += input_tokens
            if output_tokens is None:
                self._record.output_missing = True
            else:
                self._record.output_tokens += output_tokens
        return text

    async def _complete(
        self,
        system: str,
        user: str,
        schema: dict,
        timeout_ms: int,
        schema_name: str,
    ) -> tuple[str, object]:
        seconds = timeout_ms / 1000
        # The schema is sent once in response_format, matching the production provider.
        payload = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": 8192,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema},
            },
        }
        if self.reasoning_effort is not None:
            payload["reasoning_effort"] = self.reasoning_effort
        if self.seed is not None:
            payload["seed"] = self.seed
        async with asyncio.timeout(seconds):
            async with httpx.AsyncClient(
                timeout=seconds, follow_redirects=False, trust_env=False, transport=self.transport,
            ) as client:
                async with client.stream(
                    "POST",
                    self.base_url + "/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Accept-Encoding": "identity",
                    },
                    json=payload,
                ) as response:
                    if response.status_code in {408, 504}:
                        raise TimeoutError("Inference timed out")
                    if response.status_code in {402, 429}:
                        raise AnalysisFailure(
                            "unavailable_dependency",
                            "Inference provider quota or rate limit exceeded",
                            dependency="extraction",
                        )
                    if response.status_code >= 400:
                        raise httpx.HTTPStatusError(
                            "provider request failed", request=response.request, response=response,
                        )
                    raw = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(raw) + len(chunk) > MAX_PAYLOAD_BYTES:
                            raise AnalysisFailure(
                                "dependency_failure", "Inference provider response exceeded size limit",
                                dependency="extraction",
                            )
                        raw.extend(chunk)

        try:
            envelope = json.loads(raw)
            choice, = envelope["choices"]
            message = choice["message"]
            content = message["content"]
            finish = choice["finish_reason"]
            usage = envelope.get("usage")
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            raise AnalysisFailure(
                "dependency_failure", "Inference provider returned an invalid response envelope",
                dependency="extraction",
            ) from None
        if finish != "stop" or not isinstance(content, str) or not content or any(
            message.get(key) for key in ("tool_calls", "function_call", "refusal")
        ):
            raise InvalidCompletion
        return content, usage


def metered_provider_from_env(env: Mapping[str, str]) -> MeteredChatProvider | None:
    """Build a metered provider using the production runtime configuration rules."""

    configured = provider_from_env(env)
    if configured is None:
        return None
    return MeteredChatProvider(
        model=configured.model,
        api_key=configured.api_key,
        base_url=configured.base_url,
        reasoning_effort=configured.reasoning_effort,
        seed=configured.seed,
    )
