from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES_ROOT = REPO_ROOT / "tests" / "fixtures" / "csl"
VALID_DIR = FIXTURES_ROOT / "valid"
INVALID_DIR = FIXTURES_ROOT / "invalid"
ORACLES_DIR = FIXTURES_ROOT / "oracles"
SCHEMA_DIR = REPO_ROOT / "packages" / "contracts" / "schemas"


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def fixtures_root() -> Path:
    return FIXTURES_ROOT


@pytest.fixture(scope="session")
def valid_dir() -> Path:
    return VALID_DIR


@pytest.fixture(scope="session")
def invalid_dir() -> Path:
    return INVALID_DIR


@pytest.fixture(scope="session")
def oracles_dir() -> Path:
    return ORACLES_DIR


@pytest.fixture(scope="session")
def schema_dir() -> Path:
    return SCHEMA_DIR


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
