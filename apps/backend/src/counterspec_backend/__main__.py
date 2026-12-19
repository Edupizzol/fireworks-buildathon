"""Container-friendly Uvicorn entry point with a configurable PORT."""

import os

import uvicorn

from .config import ServerSettings


def main() -> None:
    settings = ServerSettings.from_env(os.environ)
    uvicorn.run(
        "counterspec_backend.api.main:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
