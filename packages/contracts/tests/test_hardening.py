"""Regressions for the independent CS-01 contract review."""

import json
from types import MappingProxyType

import pytest
from jsonschema import Draft202012Validator
from pydantic import TypeAdapter, ValidationError

from counterspec_contracts import (
    MAX_JSON_DEPTH,
    MAX_SAFE_INT,
    ContractValidationError,
    ProvenanceSidecar,
    Specification,
    generate_specification_schema,
    strict_json_loads,
    validate_provenance_sidecar,
    validate_spec,
)
from conftest import INVALID_DIR, VALID_DIR, load_json


@pytest.mark.parametrize("validator", [validate_spec, validate_provenance_sidecar])
@pytest.mark.parametrize(
    ("raw", "code", "detail"),
    [
        (b'{"source":"\xff"}', "invalid_json", "byte_offset"),
        (b'{"source": }', "invalid_json", "column"),
        ('{"n":-' + '9' * 5000 + '}', "out_of_safe_integer_range", "digits"),
        ('[' * 1000 + '0' + ']' * 1000, "resource_limit", "limit"),
        ('{"k":0,"k":1}', "duplicate_json_key", "key"),
        ('{"k":1e1}', "binary_float_literal", "literal"),
    ],
    ids=["utf8", "syntax", "oversized-integer", "nesting", "duplicate", "float"],
)
def test_shared_parse_errors(validator, raw, code, detail):
    with pytest.raises(ContractValidationError) as exc:
        validator(raw)
    issue = exc.value.issues[0]
    assert (issue.code.value, issue.path) == (code, "$")
    assert detail in issue.details


def test_nesting_scan_ignores_escaped_strings():
    payload = load_json(VALID_DIR / "education_grade_rounding.json")
    payload["source"] += '\\"' + '[{' * 100
    assert validate_spec(json.dumps(payload)).source == payload["source"]



def test_json_nesting_boundary():
    raw = '[' * MAX_JSON_DEPTH + '0' + ']' * MAX_JSON_DEPTH
    strict_json_loads(raw)
    with pytest.raises(ContractValidationError, match="resource_limit"):
        strict_json_loads('[' + raw + ']')


@pytest.fixture(scope="module")
def schema_validator():
    schema = generate_specification_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


@pytest.mark.parametrize("map_name", ["inputs", "domains", "outputs", "results", "decisions"])
@pytest.mark.parametrize("bad_key", ["invalid name", "x" * 65, "valid\n"])
def test_schema_and_runtime_reject_invalid_property_names(schema_validator, map_name, bad_key):
    payload = load_json(VALID_DIR / "education_grade_rounding.json")
    mapping = (payload if map_name in payload else payload["interpretations"][0])[map_name]
    mapping[bad_key] = mapping.pop(next(iter(mapping)))
    errors = list(schema_validator.iter_errors(payload))
    assert any(error.validator in {"pattern", "maxLength"} for error in errors)
    with pytest.raises(ContractValidationError) as exc:
        validate_spec(payload)
    assert map_name in exc.value.issues[0].path


@pytest.mark.parametrize(
    ("tag", "missing"), [(None, True), (None, False), ("unknown", False), ("", False), (False, False)]
)
def test_schema_and_runtime_require_supported_discriminator(schema_validator, tag, missing):
    payload = load_json(VALID_DIR / "education_grade_rounding.json")
    expr = payload["definitions"][1]["expr"]
    if missing:
        del expr["type"]
    else:
        expr["type"] = tag
    assert not schema_validator.is_valid(payload)
    with pytest.raises(ContractValidationError) as exc:
        validate_spec(payload)
    issue = exc.value.issues[0]
    assert issue.code.value == ("missing_field" if missing else "unknown_operator")
    assert issue.path == "$.definitions[1].expr.type"


def test_all_schema_node_variants_require_type(schema_validator):
    node_defs = [entry for entry in schema_validator.schema["$defs"].values() if "type" in entry.get("properties", {})]
    assert len(node_defs) == 26
    assert all("type" in entry["required"] for entry in node_defs)


@pytest.mark.parametrize(
    ("fixture", "code"),
    [
        ("undefined_reference.json", "undefined_reference"),
        ("forward_reference.json", "forward_reference"),
        ("invalid_evidence_span.json", "invalid_span"),
    ],
)
def test_ordinary_validation_paths_enforce_structure(fixture, code):
    text = (INVALID_DIR / fixture).read_text(encoding="utf-8")
    payload = json.loads(text)
    for validate in (Specification, Specification.model_validate, TypeAdapter(Specification).validate_python):
        with pytest.raises(ValidationError) as exc:
            if validate is Specification:
                validate(**payload)
            else:
                validate(payload)
        assert code in {error["type"] for error in exc.value.errors()}
    for validate in (Specification.model_validate_json, TypeAdapter(Specification).validate_json):
        with pytest.raises(ValidationError) as exc:
            validate(text)
        assert code in {error["type"] for error in exc.value.errors()}
    for validate in (validate_spec, Specification.from_json):
        with pytest.raises(ContractValidationError) as exc:
            validate(text)
        assert code in {issue.code.value for issue in exc.value.issues}


def test_direct_json_document_methods_use_strict_lexical_parser():
    for document in (Specification, ProvenanceSidecar):
        with pytest.raises(ContractValidationError, match="duplicate_json_key"):
            document.model_validate_json('{"csl_version":"csl/1","csl_version":"csl/1"}')


def test_validated_collections_are_immutable_and_detached():
    raw = load_json(VALID_DIR / "education_grade_rounding.json")
    spec = Specification.model_validate(raw)
    assert validate_spec(MappingProxyType(raw)) == spec
    for mapping in (spec.inputs, spec.outputs, spec.domains, spec.interpretations[0].decisions, spec.interpretations[0].results):
        with pytest.raises(TypeError):
            mapping["injected"] = None
    for sequence in (spec.observables, spec.assumptions, spec.source_evidence, spec.definitions, spec.ambiguities,
                     spec.interpretations, spec.ambiguities[0].options, spec.ambiguities[0].evidence):
        assert isinstance(sequence, tuple)
    with pytest.raises(ValidationError, match="frozen_instance"):
        spec.definitions[0].expr.step = 1
    raw["interpretations"][0]["decisions"].clear()
    raw["definitions"][0]["expr"]["step"] = 1
    assert spec.interpretations[0].decisions == {"timing": "round_first"}
    assert spec.definitions[0].expr.step == 10
    assert spec.validate_contract() == spec


def test_default_mapping_and_provenance_collections_are_immutable():
    payload = load_json(VALID_DIR / "all_nodes.json")
    del payload["interpretations"][0]["decisions"]
    spec = validate_spec(payload)
    with pytest.raises(TypeError):
        spec.interpretations[0].decisions["choice"] = "option"
    sidecar = validate_provenance_sidecar({"csl_version": "csl/1", "records": [
        {"id": "fact", "kind": "rate", "evidence_id": "all", "ast_path": [1]},
    ]}, spec)
    assert isinstance(sidecar.records, tuple)
    assert sidecar.records[0].ast_path == (1,)
    assert validate_provenance_sidecar(sidecar.model_dump_json(), spec) == sidecar


@pytest.mark.parametrize("value", [MAX_SAFE_INT + 1, -MAX_SAFE_INT - 1])
@pytest.mark.parametrize(
    "path",
    [
        ("domains", "subtotal", "min"), ("domains", "subtotal", "max"),
        ("source_evidence", 0, "start"), ("source_evidence", 0, "end"),
        ("definitions", 0, "expr", "value"),
        ("definitions", 3, "expr", "then_expr", "divisor"),
        ("definitions", 3, "expr", "then_expr", "target_scale"),
    ],
)
def test_safe_range_takes_precedence_with_field_path(path, value):
    payload = load_json(VALID_DIR / "checkout_discount_shipping.json")
    parent = payload
    for part in path[:-1]:
        parent = parent[part]
    parent[path[-1]] = value
    for raw in (payload, json.dumps(payload)):
        with pytest.raises(ContractValidationError) as exc:
            validate_spec(raw)
        issue = exc.value.issues[0]
        assert issue.code.value == "out_of_safe_integer_range"
        assert issue.path.endswith(f".{path[-1]}")


def test_provenance_path_indices_also_use_safe_range():
    with pytest.raises(ContractValidationError) as exc:
        validate_provenance_sidecar({"csl_version": "csl/1", "records": [
            {"id": "fact", "kind": "rate", "evidence_id": "all", "ast_path": [-MAX_SAFE_INT - 1]},
        ]})
    assert exc.value.issues[0].code.value == "out_of_safe_integer_range"
    assert exc.value.issues[0].path == "$.records[0].ast_path[0]"


def test_serialization_ignores_mapping_order_not_array_or_operand_order():
    def reverse_maps(value):
        if isinstance(value, dict):
            return {key: reverse_maps(value[key]) for key in reversed(value)}
        if isinstance(value, list):
            return [reverse_maps(item) for item in value]
        return value

    payload = load_json(VALID_DIR / "checkout_discount_shipping.json")
    payload["source"] += " É 😀"
    spec = validate_spec(payload)
    reordered = validate_spec(reverse_maps(payload))
    assert spec == reordered
    for indent in (None, 2):
        canonical = spec.to_json(indent=indent)
        assert canonical == reordered.to_json(indent=indent)
        assert Specification.from_json(canonical).to_json(indent=indent) == canonical
        assert json.loads(canonical) == payload
        assert list(json.loads(canonical)) == sorted(payload)
    payload["interpretations"].reverse()
    assert validate_spec(payload).to_json() != spec.to_json()
    payload["interpretations"].reverse()
    subtraction = payload["definitions"][8]["expr"]
    subtraction["left"], subtraction["right"] = subtraction["right"], subtraction["left"]
    assert validate_spec(payload).to_json() != spec.to_json()
