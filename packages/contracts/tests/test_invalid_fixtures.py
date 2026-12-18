from __future__ import annotations

import json
from pathlib import Path

import pytest

from counterspec_contracts import ContractValidationError, validate_spec
from conftest import INVALID_DIR

MANIFEST = json.loads((INVALID_DIR / "manifest.json").read_text(encoding="utf-8"))
ENTRIES = MANIFEST["fixtures"]


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda entry: entry["file"])
def test_invalid_fixture_fails_with_expected_code(entry: dict) -> None:
    path = INVALID_DIR / entry["file"]
    with pytest.raises(ContractValidationError) as exc_info:
        validate_spec(path.read_text(encoding="utf-8"))

    error = exc_info.value
    codes = [issue.code.value for issue in error.issues]
    assert entry["expected_code"] in codes, (entry["file"], codes, entry["expected_code"])
    assert error.issues
    for issue in error.issues:
        assert issue.path.startswith("$")
        assert issue.message
        assert isinstance(issue.details, dict)

    payload = error.to_payload()
    assert payload["error"] == "contract_validation_failed"
    assert len(payload["issues"]) == len(error.issues)
    json.dumps(payload)


def test_duplicate_json_key_is_rejected_before_model_validation() -> None:
    text = (INVALID_DIR / "duplicate_json_key.json").read_text(encoding="utf-8")
    with pytest.raises(ContractValidationError) as exc_info:
        validate_spec(text)
    issues = exc_info.value.issues
    assert issues[0].code.value == "duplicate_json_key"
    assert "grade" in issues[0].message


def test_manifest_covers_core_rejection_categories() -> None:
    codes = {entry["expected_code"] for entry in ENTRIES}
    expected = {
        "unknown_operator",
        "unknown_field",
        "binary_float_literal",
        "invalid_type",
        "missing_unit",
        "invalid_scale",
        "division_by_zero",
        "invalid_divisor",
        "invalid_step",
        "invalid_domain",
        "duplicate_identifier",
        "undefined_reference",
        "forward_reference",
        "cyclic_reference",
        "duplicate_json_key",
        "invalid_span",
        "evidence_quote_mismatch",
        "unknown_version",
        "missing_field",
        "invalid_observable",
        "invalid_interpretation",
        "resource_limit",
        "ast_too_deep",
        "ast_too_large",
        "invalid_unit",
        "invalid_rounding_mode",
        "out_of_safe_integer_range",
        "invalid_number",
    }
    assert expected <= codes
