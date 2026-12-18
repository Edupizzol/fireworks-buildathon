from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from counterspec_contracts import (
    ContractValidationError,
    ErrorCode,
    validate_provenance_sidecar,
    validate_spec,
)
from conftest import VALID_DIR

EDU_TEXT = (VALID_DIR / "education_grade_rounding.json").read_text(encoding="utf-8")
EDU = json.loads(EDU_TEXT)
CHECKOUT = json.loads((VALID_DIR / "checkout_discount_shipping.json").read_text(encoding="utf-8"))


def _education() -> dict[str, Any]:
    return copy.deepcopy(EDU)


def _codes(payload: dict[str, Any] | str) -> list[str]:
    with pytest.raises(ContractValidationError) as exc_info:
        validate_spec(payload)
    return [issue.code.value for issue in exc_info.value.issues]


def _const_int(unit: str = "USD_cent", value: int = 1) -> dict[str, Any]:
    return {"type": "const", "kind": "int", "unit": unit, "value": value}


def _minimal_spec(result_expr: dict[str, Any], definitions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "csl_version": "csl/1",
        "source": "Minimal fixture.",
        "inputs": {"amount": {"kind": "int", "unit": "USD_cent"}},
        "domains": {"amount": {"min": 0, "max": 100}},
        "outputs": {"result": {"kind": "int", "unit": "USD_cent"}},
        "observables": ["result"],
        "assumptions": [],
        "source_evidence": [],
        "definitions": definitions or [],
        "ambiguities": [],
        "interpretations": [{"id": "A", "decisions": {}, "results": {"result": result_expr}}],
    }


def _ref_chain_spec(definition_count: int) -> dict[str, Any]:
    definitions = [{"id": "d0", "expr": _const_int()}]
    for index in range(1, definition_count):
        definitions.append({"id": f"d{index}", "expr": {"type": "ref", "id": f"d{index - 1}"}})
    return _minimal_spec({"type": "ref", "id": f"d{definition_count - 1}"}, definitions)


def _balanced_add_tree(leaves: int) -> dict[str, Any]:
    if leaves == 1:
        return {"type": "var", "name": "amount"}
    left_leaves = leaves // 2
    right_leaves = leaves - left_leaves
    return {
        "type": "add",
        "left": _balanced_add_tree(left_leaves),
        "right": _balanced_add_tree(right_leaves),
    }


def test_boolean_is_not_an_integer_in_numeric_positions() -> None:
    payload = _education()
    payload["domains"]["grade"]["min"] = True
    assert "invalid_type" in _codes(json.dumps(payload))

    payload = _education()
    payload["definitions"][1]["expr"]["value"] = True
    assert "invalid_type" in _codes(json.dumps(payload))

    payload = _minimal_spec(
        {
            "type": "mul_const",
            "arg": {"type": "var", "name": "amount"},
            "factor": True,
        }
    )
    assert "invalid_type" in _codes(json.dumps(payload))


@pytest.mark.parametrize("literal", ["1000.0", "1e3", "NaN", "Infinity", "-Infinity"])
def test_binary_float_and_nonfinite_json_literals_are_rejected(literal: str) -> None:
    text = EDU_TEXT.replace('"max": 1000', f'"max": {literal}', 1)
    assert "binary_float_literal" in _codes(text)


def test_numeric_strings_are_rejected_without_coercion() -> None:
    payload = _education()
    payload["definitions"][1]["expr"]["value"] = "700"
    assert "invalid_number" in _codes(json.dumps(payload))

    payload = _education()
    payload["domains"]["grade"]["max"] = "1000"
    assert "invalid_number" in _codes(json.dumps(payload))


def test_safe_integer_range_is_enforced() -> None:
    payload = _education()
    payload["definitions"][1]["expr"]["value"] = 1 << 53
    assert "out_of_safe_integer_range" in _codes(json.dumps(payload))

    payload = _minimal_spec(
        {
            "type": "mul_const",
            "arg": {"type": "var", "name": "amount"},
            "factor": -(1 << 53),
        }
    )
    assert "out_of_safe_integer_range" in _codes(json.dumps(payload))


def test_unknown_version_operator_and_field_are_structured() -> None:
    payload = _education()
    payload["csl_version"] = "csl/2"
    assert "unknown_version" in _codes(json.dumps(payload))

    payload = _education()
    payload["interpretations"][0]["results"]["passed"] = {"type": "modulo"}
    assert "unknown_operator" in _codes(json.dumps(payload))

    payload = _education()
    payload["unexpected"] = True
    assert "unknown_field" in _codes(json.dumps(payload))


def test_missing_required_metadata_is_structured() -> None:
    payload = _education()
    del payload["observables"]
    assert "missing_field" in _codes(json.dumps(payload))

    payload = _education()
    del payload["inputs"]["grade"]["unit"]
    assert "missing_unit" in _codes(json.dumps(payload))

    payload = _education()
    del payload["definitions"][1]["expr"]["scale"]
    assert "invalid_scale" in _codes(json.dumps(payload))


def test_unit_scale_and_rounding_mode_invariants() -> None:
    payload = _education()
    payload["inputs"]["grade"]["unit"] = "bad unit"
    assert "invalid_unit" in _codes(json.dumps(payload))

    payload = _education()
    payload["inputs"]["grade"]["scale"] = 7
    assert "invalid_scale" in _codes(json.dumps(payload))

    payload = _education()
    payload["inputs"]["grade"]["scale"] = 0
    assert "invalid_scale" in _codes(json.dumps(payload))

    payload = _education()
    payload["definitions"][0]["expr"]["mode"] = "HALF_DOWN"
    assert "invalid_rounding_mode" in _codes(json.dumps(payload))

    payload = copy.deepcopy(CHECKOUT)
    payload["inputs"]["member"]["unit"] = "flag"
    assert "invalid_unit" in _codes(json.dumps(payload))

    payload = copy.deepcopy(CHECKOUT)
    payload["inputs"]["subtotal"]["scale"] = 2
    assert "invalid_scale" in _codes(json.dumps(payload))


def test_divisor_and_step_validation() -> None:
    payload = copy.deepcopy(CHECKOUT)
    payload["definitions"][3]["expr"]["then_expr"]["divisor"] = 0
    assert "division_by_zero" in _codes(json.dumps(payload))

    payload = copy.deepcopy(CHECKOUT)
    payload["definitions"][3]["expr"]["then_expr"]["divisor"] = -5
    assert "invalid_divisor" in _codes(json.dumps(payload))

    payload = _education()
    payload["definitions"][0]["expr"]["step"] = 0
    assert "invalid_step" in _codes(json.dumps(payload))

    payload = _education()
    payload["definitions"][0]["expr"]["step"] = -10
    assert "invalid_step" in _codes(json.dumps(payload))


def test_domain_validation() -> None:
    payload = _education()
    payload["domains"]["grade"] = {"min": 1000, "max": 0}
    assert "invalid_domain" in _codes(json.dumps(payload))

    payload = _education()
    payload["domains"]["grade"] = {"min": 0}
    assert "invalid_domain" in _codes(json.dumps(payload))

    payload = copy.deepcopy(CHECKOUT)
    payload["domains"]["member"] = {"min": 0, "max": 1}
    assert "invalid_domain" in _codes(json.dumps(payload))

    payload = copy.deepcopy(CHECKOUT)
    payload["domains"]["extra"] = {"min": 0, "max": 1}
    assert "invalid_domain" in _codes(json.dumps(payload))

    payload = _education()
    payload["domains"]["grade"] = {"min": 5, "max": 5}
    validate_spec(json.dumps(payload))


def test_unicode_evidence_offsets_and_span_rejections() -> None:
    payload = _education()
    prefix = "Préfixe 😀 "
    quote = "Students pass with a minimum grade of 7.0."
    payload["source"] = prefix + quote + " Grades are rounded to one decimal place."
    payload["source_evidence"] = [
        {
            "id": "limit",
            "start": len(prefix),
            "end": len(prefix) + len(quote),
            "quote": quote,
        }
    ]
    payload["ambiguities"][0]["evidence"] = ["limit"]
    validate_spec(json.dumps(payload, ensure_ascii=False))

    # A UTF-8 byte offset is not a code point offset and must fail.
    byte_payload = copy.deepcopy(payload)
    byte_start = len(prefix.encode("utf-8"))
    byte_payload["source_evidence"][0]["start"] = byte_start
    byte_payload["source_evidence"][0]["end"] = byte_start + len(quote.encode("utf-8"))
    assert "evidence_quote_mismatch" in _codes(json.dumps(byte_payload, ensure_ascii=False))

    out_of_bounds = _education()
    out_of_bounds["source_evidence"][0]["end"] = len(out_of_bounds["source"]) + 1
    assert "invalid_span" in _codes(json.dumps(out_of_bounds))

    reversed_span = _education()
    reversed_span["source_evidence"][0]["start"] = 10
    reversed_span["source_evidence"][0]["end"] = 5
    assert "invalid_span" in _codes(json.dumps(reversed_span))

    empty_quote = _education()
    empty_quote["source_evidence"][0]["quote"] = ""
    assert "invalid_span" in _codes(json.dumps(empty_quote))


def test_duplicate_ids_and_reference_integrity() -> None:
    payload = _education()
    payload["definitions"].append(copy.deepcopy(payload["definitions"][0]))
    assert "duplicate_identifier" in _codes(json.dumps(payload))

    payload = _education()
    payload["source_evidence"].append(copy.deepcopy(payload["source_evidence"][0]))
    assert "duplicate_identifier" in _codes(json.dumps(payload))

    payload = _education()
    payload["interpretations"][0]["results"]["passed"]["left"] = {"type": "ref", "id": "missing"}
    assert "undefined_reference" in _codes(json.dumps(payload))

    payload = _education()
    payload["definitions"][0]["expr"]["arg"] = {"type": "var", "name": "missing"}
    assert "undefined_input" in _codes(json.dumps(payload))

    payload = _education()
    payload["ambiguities"][0]["evidence"] = ["missing"]
    assert "undefined_reference" in _codes(json.dumps(payload))


def test_forward_and_cyclic_references_are_rejected() -> None:
    payload = _minimal_spec(
        {"type": "ref", "id": "first"},
        [
            {"id": "first", "expr": {"type": "ref", "id": "second"}},
            {"id": "second", "expr": _const_int()},
        ],
    )
    assert "forward_reference" in _codes(json.dumps(payload))

    payload = _minimal_spec(
        {"type": "ref", "id": "a"},
        [
            {"id": "a", "expr": {"type": "ref", "id": "b"}},
            {"id": "b", "expr": {"type": "ref", "id": "a"}},
        ],
    )
    assert "cyclic_reference" in _codes(json.dumps(payload))

    payload = _minimal_spec(
        {"type": "ref", "id": "a"},
        [{"id": "a", "expr": {"type": "ref", "id": "a"}}],
    )
    assert "cyclic_reference" in _codes(json.dumps(payload))


def test_interpretation_decisions_and_results_are_complete() -> None:
    payload = _education()
    payload["interpretations"][0]["decisions"] = {}
    assert "invalid_interpretation" in _codes(json.dumps(payload))

    payload = _education()
    payload["interpretations"][0]["decisions"]["extra"] = "x"
    assert "invalid_interpretation" in _codes(json.dumps(payload))

    payload = _education()
    payload["interpretations"][0]["decisions"]["timing"] = "nope"
    assert "invalid_interpretation" in _codes(json.dumps(payload))

    payload = _education()
    del payload["interpretations"][0]["results"]["passed"]
    assert "invalid_interpretation" in _codes(json.dumps(payload))

    payload = _education()
    payload["interpretations"][0]["results"]["extra"] = _const_int()
    assert "invalid_interpretation" in _codes(json.dumps(payload))


def test_observable_selection_validation() -> None:
    payload = _education()
    payload["observables"] = ["displayed", "displayed"]
    assert "invalid_observable" in _codes(json.dumps(payload))

    payload = _education()
    payload["observables"] = ["missing"]
    assert "invalid_observable" in _codes(json.dumps(payload))


def test_resource_limits() -> None:
    # Inputs
    payload = _education()
    for index in range(8):
        name = f"extra_{index}"
        payload["inputs"][name] = {"kind": "int", "unit": "USD_cent"}
        payload["domains"][name] = {"min": 0, "max": 1}
    assert "resource_limit" in _codes(json.dumps(payload))

    # Outputs
    payload = _education()
    for index in range(8):
        payload["outputs"][f"extra_{index}"] = {"kind": "int", "unit": "USD_cent"}
        payload["interpretations"][0]["results"][f"extra_{index}"] = _const_int()
        payload["interpretations"][1]["results"][f"extra_{index}"] = _const_int()
    assert "resource_limit" in _codes(json.dumps(payload))

    # Interpretations
    payload = _education()
    for index in range(8):
        payload["interpretations"].append(copy.deepcopy(payload["interpretations"][0]))
        payload["interpretations"][-1]["id"] = f"extra_{index}"
    assert "resource_limit" in _codes(json.dumps(payload))

    # Ambiguities
    payload = _education()
    for index in range(8):
        payload["ambiguities"].append(
            {"id": f"extra_{index}", "options": ["a", "b"], "evidence": ["limit"]}
        )
        for interpretation in payload["interpretations"]:
            interpretation["decisions"][f"extra_{index}"] = "a"
    assert "resource_limit" in _codes(json.dumps(payload))

    # Precision scale
    payload = _education()
    payload["inputs"]["grade"]["scale"] = 7
    assert "invalid_scale" in _codes(json.dumps(payload))


def test_ast_depth_limit_includes_references() -> None:
    validate_spec(json.dumps(_ref_chain_spec(23)))  # depth 24
    assert "ast_too_deep" in _codes(json.dumps(_ref_chain_spec(24)))  # depth 25


def test_ast_node_count_limit() -> None:
    tree_255 = _balanced_add_tree(128)
    expr_256 = {"type": "neg", "arg": tree_255}
    expr_257 = {"type": "neg", "arg": expr_256}
    validate_spec(json.dumps(_minimal_spec(expr_256)))
    assert "ast_too_large" in _codes(json.dumps(_minimal_spec(expr_257)))


def test_provenance_sidecar_validation() -> None:
    spec = validate_spec(EDU_TEXT)
    sidecar_payload = {
        "csl_version": "csl/1",
        "records": [
            {
                "id": "threshold_provenance",
                "kind": "threshold",
                "evidence_id": "limit",
                "definition_id": "cutoff",
                "note": "The 7.0 threshold comes from the pass rule.",
            }
        ],
    }
    sidecar = validate_provenance_sidecar(json.dumps(sidecar_payload), spec)
    assert sidecar.records[0].definition_id == "cutoff"

    bad = copy.deepcopy(sidecar_payload)
    bad["records"][0]["evidence_id"] = "missing"
    with pytest.raises(ContractValidationError) as exc_info:
        validate_provenance_sidecar(json.dumps(bad), spec)
    assert "undefined_reference" in [issue.code.value for issue in exc_info.value.issues]

    bad = copy.deepcopy(sidecar_payload)
    bad["records"][0]["interpretation_id"] = "A"
    bad["records"][0]["output"] = "passed"
    validate_provenance_sidecar(json.dumps(bad), spec)

    bad = copy.deepcopy(sidecar_payload)
    bad["records"][0]["interpretation_id"] = "A"
    bad["records"][0]["output"] = "missing"
    with pytest.raises(ContractValidationError) as exc_info:
        validate_provenance_sidecar(json.dumps(bad), spec)
    assert "undefined_reference" in [issue.code.value for issue in exc_info.value.issues]

    invalid_target = {
        "csl_version": "csl/1",
        "records": [{"id": "x", "kind": "unit", "evidence_id": "limit"}],
    }
    with pytest.raises(ContractValidationError) as exc_info:
        validate_provenance_sidecar(json.dumps(invalid_target))
    assert "invalid_provenance" in [issue.code.value for issue in exc_info.value.issues]

    duplicate_ids = {
        "csl_version": "csl/1",
        "records": [
            {"id": "x", "kind": "unit", "evidence_id": "limit", "definition_id": "cutoff"},
            {"id": "x", "kind": "unit", "evidence_id": "limit", "definition_id": "cutoff"},
        ],
    }
    with pytest.raises(ContractValidationError) as exc_info:
        validate_provenance_sidecar(json.dumps(duplicate_ids))
    assert "duplicate_identifier" in [issue.code.value for issue in exc_info.value.issues]


def test_error_code_enum_contains_semantic_reserved_codes() -> None:
    assert ErrorCode.INCOMPATIBLE_OUTPUT_SCHEMA.value == "incompatible_output_schema"
    assert ErrorCode.INVALID_TYPE.value == "invalid_type"
