"""Deployment settings read from server-side environment variables."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_MAX_CONCURRENT_REQUESTS = 4
MAX_CONCURRENT_REQUESTS = 64
DEFAULT_MAX_PROVIDER_CALLS = 100
MAX_PROVIDER_CALLS = 10_000


def _bounded_int(env: Mapping[str, str], name: str, default: int, minimum: int, maximum: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw, 10)
    except ValueError:
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}") from None
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}")
    return value


@dataclass(frozen=True, slots=True)
class DeploymentSettings:
    max_concurrent_requests: int
    max_provider_calls: int

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> DeploymentSettings:
        return cls(
            max_concurrent_requests=_bounded_int(
                env, "COUNTERSPEC_MAX_CONCURRENT_REQUESTS",
                DEFAULT_MAX_CONCURRENT_REQUESTS, 1, MAX_CONCURRENT_REQUESTS,
            ),
            max_provider_calls=_bounded_int(
                env, "COUNTERSPEC_MAX_PROVIDER_CALLS",
                DEFAULT_MAX_PROVIDER_CALLS, 1, MAX_PROVIDER_CALLS,
            ),
        )


@dataclass(frozen=True, slots=True)
class ServerSettings:
    host: str
    port: int

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> ServerSettings:
        host = env.get("HOST", "").strip() or DEFAULT_HOST
        port = _bounded_int(env, "PORT", DEFAULT_PORT, 1, 65535)
        return cls(host, port)
