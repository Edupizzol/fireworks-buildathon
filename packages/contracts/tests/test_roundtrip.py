from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from counterspec_contracts import (
    EXPR_NODE_TYPES,
    ROUNDING_MODES,
    Specification,
    iter_expr_nodes,
    validate_spec,
)
from conftest import VALID_DIR


@pytest.mark.parametrize("fixture_path", sorted(VALID_DIR.glob("*.json")), ids=lambda p: p.name)
def test_valid_fixture_round_trips_stably(fixture_path: Path) -> None:
    original_text = fixture_path.read_text(encoding="utf-8")
    original_json = json.loads(original_text)

    spec = validate_spec(original_text)
    dumped = spec.to_json()
    reparsed = validate_spec(dumped)

    assert spec == reparsed
    assert dumped == reparsed.to_json()
    assert json.loads(dumped) == original_json


@pytest.mark.parametrize("fixture_path", sorted(VALID_DIR.glob("*.json")), ids=lambda p: p.name)
def test_specification_from_json_matches_validate_spec(fixture_path: Path) -> None:
    text = fixture_path.read_text(encoding="utf-8")
    assert Specification.from_json(text) == validate_spec(text)


def test_all_nodes_fixture_covers_every_node_type_and_rounding_mode() -> None:
    spec = validate_spec((VALID_DIR / "all_nodes.json").read_text(encoding="utf-8"))
    node_types: set[str] = set()
    modes: set[str] = set()

    expressions = [definition.expr for definition in spec.definitions]
    for interpretation in spec.interpretations:
        expressions.extend(interpretation.results.values())

    for expression in expressions:
        for node, _ in iter_expr_nodes(expression, "$"):
            node_types.add(node.type)
            mode = getattr(node, "mode", None)
            if mode is not None:
                modes.add(mode)

    assert set(EXPR_NODE_TYPES) <= node_types
    assert set(ROUNDING_MODES) <= modes


def test_unicode_evidence_round_trip_preserves_code_point_offsets() -> None:
    education = json.loads((VALID_DIR / "education_grade_rounding.json").read_text(encoding="utf-8"))
    prefix = "Préfixe 😀 "
    quote = "Students pass with a minimum grade of 7.0."
    source = prefix + quote + " Grades are rounded to one decimal place."
    payload = copy.deepcopy(education)
    payload["source"] = source
    payload["source_evidence"] = [
        {
            "id": "limit",
            "start": len(prefix),
            "end": len(prefix) + len(quote),
            "quote": quote,
        }
    ]
    payload["ambiguities"][0]["evidence"] = ["limit"]
    payload["assumptions"] = []

    spec = validate_spec(json.dumps(payload, ensure_ascii=False))
    reparsed = validate_spec(spec.to_json())
    evidence = reparsed.source_evidence[0]

    assert evidence.start == len(prefix)
    assert evidence.end == len(prefix) + len(quote)
    assert reparsed.source[evidence.start : evidence.end] == quote
    assert len(prefix.encode("utf-8")) != len(prefix)
