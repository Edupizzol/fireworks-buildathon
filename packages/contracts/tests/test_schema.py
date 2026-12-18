from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from counterspec_contracts import (
    EXPR_NODE_TYPES,
    ROUNDING_MODES,
    generate_provenance_schema,
    generate_specification_schema,
    render_schema,
)
from conftest import SCHEMA_DIR, VALID_DIR


def _collect_enum_values(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        enum = value.get("enum")
        if isinstance(enum, list):
            found.update(item for item in enum if isinstance(item, str))
        for child in value.values():
            found.update(_collect_enum_values(child))
    elif isinstance(value, list):
        for child in value:
            found.update(_collect_enum_values(child))
    return found


def test_specification_schema_is_deterministic() -> None:
    first = render_schema(generate_specification_schema())
    second = render_schema(generate_specification_schema())
    assert first == second


def test_provenance_schema_is_deterministic() -> None:
    first = render_schema(generate_provenance_schema())
    second = render_schema(generate_provenance_schema())
    assert first == second


def test_committed_schemas_match_generated_output() -> None:
    spec_schema = SCHEMA_DIR / "csl-v1.schema.json"
    provenance_schema = SCHEMA_DIR / "csl-v1-provenance.schema.json"
    assert spec_schema.read_text(encoding="utf-8") == render_schema(generate_specification_schema())
    assert provenance_schema.read_text(encoding="utf-8") == render_schema(generate_provenance_schema())


def test_schema_covers_all_ast_nodes_and_rounding_modes() -> None:
    schema = generate_specification_schema()
    defs = schema["$defs"]

    found_node_types: set[str] = set()
    for model in defs.values():
        if not isinstance(model, dict):
            continue
        properties = model.get("properties", {})
        type_property = properties.get("type", {})
        if isinstance(type_property, dict) and "const" in type_property:
            found_node_types.add(type_property["const"])

    assert set(EXPR_NODE_TYPES) <= found_node_types
    assert schema["properties"]["csl_version"]["const"] == "csl/1"
    assert set(ROUNDING_MODES) <= _collect_enum_values(schema)
    assert schema["additionalProperties"] is False
    assert defs["ConstExpr"]["additionalProperties"] is False


def test_valid_fixtures_validate_against_json_schema() -> None:
    schema = generate_specification_schema()
    validator = Draft202012Validator(schema)
    for path in sorted(VALID_DIR.glob("*.json")):
        validator.validate(json.loads(path.read_text(encoding="utf-8")))


def test_shape_invalid_fixture_fails_json_schema() -> None:
    schema = generate_specification_schema()
    validator = Draft202012Validator(schema)
    payload = json.loads((VALID_DIR / "education_grade_rounding.json").read_text(encoding="utf-8"))
    payload["inputs"]["grade"]["unexpected"] = True
    errors = list(validator.iter_errors(payload))
    assert errors


def test_committed_schema_files_are_valid_json() -> None:
    for name in ("csl-v1.schema.json", "csl-v1-provenance.schema.json"):
        json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))
