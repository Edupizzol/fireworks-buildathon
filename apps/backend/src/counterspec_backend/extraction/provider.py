"""Server-side structured inference; the provider never receives tools or executes CSL."""

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from threading import Lock
from typing import Protocol

import httpx

from ..analysis.adapters import AnalysisFailure
from ..analysis.service import MAX_PAYLOAD_BYTES

DEFAULT_BASE_URL = "https://api.fireworks.ai/inference/v1"
REASONING_EFFORTS = frozenset({"none", "minimal", "low", "medium", "high", "xhigh", "max"})


class StructuredProvider(Protocol):
    def complete(self, *, system: str, user: str, schema: dict, timeout_ms: int) -> str:
        """Return raw model text within the supplied wall-clock budget, without retries."""
        ...


class InvalidCompletion(Exception):
    """Inference completed, but the model did not return a complete text document."""


class ProviderQuotaExceeded(Exception):
    """The provider rejected the request for quota or rate-limit reasons."""


def _failure() -> AnalysisFailure:
    return AnalysisFailure("dependency_failure", "Inference provider request failed", dependency="extraction")


def _quota_failure() -> AnalysisFailure:
    return AnalysisFailure(
        "unavailable_dependency", "Inference provider quota or rate limit exceeded", dependency="extraction",
    )


@dataclass(frozen=True, slots=True)
class ChatCompletionsProvider:
    model: str
    api_key: str = field(repr=False)
    base_url: str = DEFAULT_BASE_URL
    transport: httpx.AsyncBaseTransport | None = field(default=None, repr=False)
    reasoning_effort: str | None = None
    seed: int | None = None

    def complete(self, *, system: str, user: str, schema: dict, timeout_ms: int) -> str:
        # Called synchronously on a CS-09 worker thread. Close rather than join
        # the event loop's DNS executor, so stalled DNS cannot extend the call.
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(self._complete(system, user, schema, timeout_ms))
        except (TimeoutError, httpx.TimeoutException):
            raise TimeoutError("Inference timed out") from None
        except ProviderQuotaExceeded:
            raise _quota_failure() from None
        except (httpx.HTTPError, ValueError, RecursionError):
            raise _failure() from None
        finally:
            loop.close()

    async def _complete(self, system: str, user: str, schema: dict, timeout_ms: int) -> str:
        seconds = timeout_ms / 1000
        # The schema is sent once in response_format. Duplicating it in the
        # system prompt inflated input tokens and reasoning latency on Fireworks.
        async with asyncio.timeout(seconds):
            async with httpx.AsyncClient(
                timeout=seconds, follow_redirects=False, trust_env=False, transport=self.transport,
            ) as client:
                payload = {
                    "model": self.model, "temperature": 0, "max_tokens": 8192,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "response_format": {"type": "json_schema", "json_schema": {
                        "name": "csl_v1_extraction", "schema": schema,
                    }},
                }
                if self.reasoning_effort is not None:
                    payload["reasoning_effort"] = self.reasoning_effort
                if self.seed is not None:
                    payload["seed"] = self.seed
                async with client.stream(
                    "POST", self.base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Accept-Encoding": "identity"},
                    json=payload,
                ) as response:
                    if response.status_code in {408, 504}:
                        raise TimeoutError("Inference timed out")
                    if response.status_code in {402, 429}:
                        raise ProviderQuotaExceeded
                    response.raise_for_status()
                    raw = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(raw) + len(chunk) > MAX_PAYLOAD_BYTES:
                            raise _failure()
                        raw.extend(chunk)
            # Provider metadata can contain floats (e.g. latency); only model
            # content goes through the strict CSL decoder.
            envelope = json.loads(raw)
            try:
                choice, = envelope["choices"]
                message = choice["message"]
                content = message["content"]
                finish = choice["finish_reason"]
            except (KeyError, TypeError, ValueError):
                raise _failure() from None
            if finish != "stop" or not isinstance(content, str) or not content or any(
                message.get(key) for key in ("tool_calls", "function_call", "refusal")
            ):
                raise InvalidCompletion
            return content


def provider_from_env(env: Mapping[str, str]) -> ChatCompletionsProvider | None:
    key = env.get("COUNTERSPEC_INFERENCE_API_KEY", "").strip()
    model = env.get("COUNTERSPEC_INFERENCE_MODEL", "").strip()
    if not key or not model:
        return None
    base_url = env.get("COUNTERSPEC_INFERENCE_BASE_URL", DEFAULT_BASE_URL).strip()
    try:
        url = httpx.URL(base_url)
    except (httpx.InvalidURL, ValueError):
        raise ValueError("COUNTERSPEC_INFERENCE_BASE_URL must be an HTTPS base URL") from None
    # Do not send credentials over plaintext, embed them in URLs, or follow redirects.
    if url.scheme != "https" or not url.host or url.userinfo or url.query or url.fragment:
        raise ValueError("COUNTERSPEC_INFERENCE_BASE_URL must be an HTTPS base URL")
    effort = env.get("COUNTERSPEC_INFERENCE_REASONING_EFFORT", "").strip().lower()
    if effort and effort not in REASONING_EFFORTS:
        raise ValueError(
            "COUNTERSPEC_INFERENCE_REASONING_EFFORT must be one of: " + ", ".join(sorted(REASONING_EFFORTS)),
        )
    raw_seed = env.get("COUNTERSPEC_INFERENCE_SEED", "").strip()
    seed = None
    if raw_seed:
        try:
            seed = int(raw_seed)
        except ValueError:
            raise ValueError("COUNTERSPEC_INFERENCE_SEED must be an integer") from None
        if not 0 <= seed <= 2**31 - 1:
            raise ValueError("COUNTERSPEC_INFERENCE_SEED must be between 0 and 2147483647")
    return ChatCompletionsProvider(model, key, str(url), reasoning_effort=effort or None, seed=seed)


class ProviderBudget:
    """Process-lifetime cap on billable provider calls."""

    def __init__(self, max_calls: int) -> None:
        if max_calls < 1:
            raise ValueError("Provider call budget must be positive")
        self.max_calls = max_calls
        self._calls = 0
        self._lock = Lock()

    @property
    def calls(self) -> int:
        with self._lock:
            return self._calls

    def consume(self) -> bool:
        with self._lock:
            if self._calls >= self.max_calls:
                return False
            self._calls += 1
            return True


@dataclass(frozen=True, slots=True)
class BudgetedProvider:
    provider: StructuredProvider
    budget: ProviderBudget

    def complete(self, *, system: str, user: str, schema: dict, timeout_ms: int) -> str:
        if not self.budget.consume():
            raise AnalysisFailure(
                "unavailable_dependency", "Inference provider call budget exhausted", dependency="extraction",
            )
        return self.provider.complete(system=system, user=user, schema=schema, timeout_ms=timeout_ms)
