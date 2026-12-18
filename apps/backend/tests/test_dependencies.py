from pathlib import Path

import pytest
import z3
from counterspec_contracts import ContractValidationError, Specification, validate_spec

FIXTURES = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "csl"


def test_contract_accepts_reference_fixture():
    spec = validate_spec((FIXTURES / "valid" / "education_grade_rounding.json").read_bytes())
    assert isinstance(spec, Specification)
    assert spec.csl_version == "csl/1"


def test_contract_rejects_malformed_fixture_with_structured_error():
    malformed = (FIXTURES / "invalid" / "unknown_operator.json").read_bytes()
    with pytest.raises(ContractValidationError) as exc:
        validate_spec(malformed)

    rejection = exc.value.to_payload()
    assert rejection["error"] == "contract_validation_failed"
    assert any(
        issue["code"] == "unknown_operator" and issue["path"].endswith(".type")
        for issue in rejection["issues"]
    )


def test_z3_native_library_is_available():
    assert z3.get_version()[0] > 0
