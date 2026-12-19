import json
from pathlib import Path

import pytest
from counterspec_contracts import validate_spec

from counterspec_backend.analysis.adapters import Deadline
from counterspec_backend.extraction import LiveExtractor
from counterspec_backend.interpretations import (
    CSLSemanticValidator,
    TransformationResult,
    apply_semantic_transformations,
)


def build_spec(*, source, evidence_quotes, inputs, domains, outputs, observables, definitions, interpretations):
    return validate_spec({
        "csl_version": "csl/1",
        "source": source,
        "inputs": inputs,
        "domains": domains,
        "outputs": outputs,
        "observables": observables,
        "assumptions": [],
        "source_evidence": [
            {
                "id": f"e{index}",
                "start": source.find(quote),
                "end": source.find(quote) + len(quote),
                "quote": quote,
            }
            for index, quote in enumerate(evidence_quotes, start=1)
        ],
        "definitions": definitions,
        "ambiguities": [],
        "interpretations": interpretations,
    })


def bool_const(value):
    return {"type": "const", "kind": "bool", "value": value}


def boundary_spec(source="Use 18 kg as the lightweight cutoff for a solo lift: lighter parcels qualify and heavier parcels do not."):
    return build_spec(
        source=source,
        evidence_quotes=[source],
        inputs={"weight": {"kind": "int", "unit": "kg"}},
        domains={"weight": {"min": 0, "max": 100}},
        outputs={"solo": {"kind": "bool"}},
        observables=["solo"],
        definitions=[{"id": "cutoff", "expr": {"type": "const", "kind": "int", "unit": "kg", "value": 18}}],
        interpretations=[{
            "id": "base",
            "decisions": {},
            "results": {
                "solo": {
                    "type": "lt",
                    "left": {"type": "var", "name": "weight"},
                    "right": {"type": "ref", "id": "cutoff"},
                },
            },
        }],
    )


def rounding_spec(source="Grades are rounded to one decimal place."):
    return build_spec(
        source=source,
        evidence_quotes=[source],
        inputs={"grade": {"kind": "decimal", "unit": "grade", "scale": 2}},
        domains={"grade": {"min": 0, "max": 1000}},
        outputs={"passed": {"kind": "bool"}},
        observables=["passed"],
        definitions=[
            {"id": "shown", "expr": {"type": "round", "arg": {"type": "var", "name": "grade"}, "step": 10, "mode": "HALF_UP"}},
            {"id": "cutoff", "expr": {"type": "const", "kind": "decimal", "unit": "grade", "scale": 2, "value": 700}},
        ],
        interpretations=[{
            "id": "base",
            "decisions": {},
            "results": {
                "passed": {
                    "type": "gte",
                    "left": {"type": "ref", "id": "shown"},
                    "right": {"type": "ref", "id": "cutoff"},
                },
            },
        }],
    )


def percentage_spec(source="Weekend hours earn an extra 20%."):
    return build_spec(
        source=source,
        evidence_quotes=[source],
        inputs={
            "base_pay": {"kind": "int", "unit": "USD_cent"},
            "overtime": {"kind": "bool"},
        },
        domains={
            "base_pay": {"min": 1, "max": 10000},
            "overtime": {},
        },
        outputs={"total": {"kind": "int", "unit": "USD_cent"}},
        observables=["total"],
        definitions=[
            {"id": "zero", "expr": {"type": "const", "kind": "int", "unit": "USD_cent", "value": 0}},
            {
                "id": "overtime_premium",
                "expr": {
                    "type": "ite",
                    "condition": {"type": "var", "name": "overtime"},
                    "then_expr": {
                        "type": "div_const",
                        "arg": {"type": "mul_const", "arg": {"type": "var", "name": "base_pay"}, "factor": 50},
                        "divisor": 100,
                        "target_scale": 0,
                        "mode": "FLOOR",
                    },
                    "else_expr": {"type": "ref", "id": "zero"},
                },
            },
            {
                "id": "weekend_base",
                "expr": {
                    "type": "div_const",
                    "arg": {"type": "mul_const", "arg": {"type": "var", "name": "base_pay"}, "factor": 20},
                    "divisor": 100,
                    "target_scale": 0,
                    "mode": "FLOOR",
                },
            },
            {
                "id": "weekend_adjusted",
                "expr": {
                    "type": "div_const",
                    "arg": {
                        "type": "mul_const",
                        "arg": {
                            "type": "add",
                            "left": {"type": "var", "name": "base_pay"},
                            "right": {"type": "ref", "id": "overtime_premium"},
                        },
                        "factor": 20,
                    },
                    "divisor": 100,
                    "target_scale": 0,
                    "mode": "FLOOR",
                },
            },
        ],
        interpretations=[{
            "id": "base",
            "decisions": {},
            "results": {"total": {"type": "ref", "id": "weekend_base"}},
        }],
    )


def boolean_spec(source="Approve when a or b and c."):
    return build_spec(
        source=source,
        evidence_quotes=[source],
        inputs={"a": {"kind": "bool"}, "b": {"kind": "bool"}, "c": {"kind": "bool"}},
        domains={"a": {}, "b": {}, "c": {}},
        outputs={"result": {"kind": "bool"}},
        observables=["result"],
        definitions=[],
        interpretations=[{
            "id": "base",
            "decisions": {},
            "results": {
                "result": {
                    "type": "and",
                    "left": {"type": "or", "left": {"type": "var", "name": "a"}, "right": {"type": "var", "name": "b"}},
                    "right": {"type": "var", "name": "c"},
                },
            },
        }],
    )


def precedence_spec(source="Pilot sellers get the banner hidden; safety-watch sellers get the banner shown."):
    return build_spec(
        source=source,
        evidence_quotes=[source],
        inputs={"pilot": {"kind": "bool"}, "safety": {"kind": "bool"}},
        domains={"pilot": {}, "safety": {}},
        outputs={"banner": {"kind": "bool"}},
        observables=["banner"],
        definitions=[],
        interpretations=[{
            "id": "base",
            "decisions": {},
            "results": {
                "banner": {
                    "type": "ite",
                    "condition": {"type": "var", "name": "pilot"},
                    "then_expr": bool_const(False),
                    "else_expr": {
                        "type": "ite",
                        "condition": {"type": "var", "name": "safety"},
                        "then_expr": bool_const(True),
                        "else_expr": bool_const(False),
                    },
                },
            },
        }],
    )


def operation_spec(source="Add a fixed 7 minutes for setup. The maximum session allocation is 31 minutes."):
    return build_spec(
        source=source,
        evidence_quotes=[source],
        inputs={"minutes": {"kind": "int", "unit": "minutes"}},
        domains={"minutes": {"min": 0, "max": 100}},
        outputs={"allocation": {"kind": "int", "unit": "minutes"}},
        observables=["allocation"],
        definitions=[
            {"id": "setup", "expr": {"type": "const", "kind": "int", "unit": "minutes", "value": 7}},
            {"id": "cap", "expr": {"type": "const", "kind": "int", "unit": "minutes", "value": 31}},
            {
                "id": "raw",
                "expr": {
                    "type": "add",
                    "left": {"type": "var", "name": "minutes"},
                    "right": {"type": "ref", "id": "setup"},
                },
            },
        ],
        interpretations=[{
            "id": "base",
            "decisions": {},
            "results": {
                "allocation": {
                    "type": "min",
                    "left": {"type": "ref", "id": "raw"},
                    "right": {"type": "ref", "id": "cap"},
                },
            },
        }],
    )


def combined_spec():
    first = "Use 18 kg as the lightweight cutoff for a solo lift: lighter parcels qualify and heavier parcels do not."
    second = "Add a fixed 7 minutes for setup. The allocation is limited to 31 minutes."
    source = f"{first} {second}"
    return build_spec(
        source=source,
        evidence_quotes=[first, second],
        inputs={
            "weight": {"kind": "int", "unit": "kg"},
            "minutes": {"kind": "int", "unit": "minutes"},
        },
        domains={
            "weight": {"min": 0, "max": 100},
            "minutes": {"min": 0, "max": 100},
        },
        outputs={
            "solo": {"kind": "bool"},
            "allocation": {"kind": "int", "unit": "minutes"},
        },
        observables=["solo", "allocation"],
        definitions=[
            {"id": "cutoff", "expr": {"type": "const", "kind": "int", "unit": "kg", "value": 18}},
            {"id": "setup", "expr": {"type": "const", "kind": "int", "unit": "minutes", "value": 7}},
            {"id": "cap", "expr": {"type": "const", "kind": "int", "unit": "minutes", "value": 31}},
            {
                "id": "raw",
                "expr": {
                    "type": "add",
                    "left": {"type": "var", "name": "minutes"},
                    "right": {"type": "ref", "id": "setup"},
                },
            },
        ],
        interpretations=[{
            "id": "base",
            "decisions": {},
            "results": {
                "solo": {
                    "type": "lt",
                    "left": {"type": "var", "name": "weight"},
                    "right": {"type": "ref", "id": "cutoff"},
                },
                "allocation": {
                    "type": "min",
                    "left": {"type": "ref", "id": "raw"},
                    "right": {"type": "ref", "id": "cap"},
                },
            },
        }],
    )


def validate_with_cs04(result: TransformationResult):
    validated = CSLSemanticValidator().validate(
        result.specification, provenance=None, deadline=Deadline.start(2000),
    )
    assert validated.specification.source == result.specification.source
    return validated


@pytest.mark.parametrize("builder,category", [
    (boundary_spec, "boundary_inclusion"),
    (rounding_spec, "rounding_position"),
    (percentage_spec, "percentage_composition"),
    (boolean_spec, "boolean_grouping"),
    (precedence_spec, "rule_precedence"),
    (operation_spec, "operation_ordering"),
])
def test_each_rule_generates_a_valid_evidence_backed_candidate(builder, category):
    original = builder()
    result = apply_semantic_transformations(original)
    candidate, = [item for item in result.candidates if item.category == category]
    assert candidate.evidence_ids
    assert candidate.description
    assert candidate.option_id == "alternative"
    assert candidate.ambiguity_id.startswith(category)
    assert candidate.interpretation_id in {item.id for item in result.specification.interpretations}
    assert result.specification.interpretations[0].results == original.interpretations[0].results
    assert result.specification.definitions[:len(original.definitions)] == original.definitions
    validate_with_cs04(result)


def test_rounding_moves_comparison_to_raw_value():
    result = apply_semantic_transformations(rounding_spec())
    assert result.candidates
    candidate = result.specification.interpretations[-1]
    passed = candidate.results["passed"]
    assert passed.type == "gte"
    assert passed.left.type == "var" and passed.left.name == "grade"


def test_percentage_rebases_to_adjusted_definition():
    result = apply_semantic_transformations(percentage_spec())
    candidate = result.specification.interpretations[-1]
    total = candidate.results["total"]
    assert total.type == "ref"
    definition = next(item for item in result.specification.definitions if item.id == total.id)
    inner = definition.expr.arg.arg
    assert inner.type == "add"


def test_boolean_grouping_changes_scope():
    result = apply_semantic_transformations(boolean_spec())
    candidate = result.specification.interpretations[-1]
    assert candidate.results["result"].type == "or"


def test_rule_precedence_reverses_nested_ite():
    result = apply_semantic_transformations(precedence_spec())
    candidate = result.specification.interpretations[-1]
    banner = candidate.results["banner"]
    assert banner.type == "ite" and banner.condition.name == "safety"
    assert banner.else_expr.condition.name == "pilot"


def test_operation_ordering_swaps_cap_and_addition():
    result = apply_semantic_transformations(operation_spec())
    candidate = result.specification.interpretations[-1]
    allocation = candidate.results["allocation"]
    assert allocation.type == "add"
    assert allocation.left.type == "min"


@pytest.mark.parametrize("spec", [
    boundary_spec("Orders over 18 kg do not qualify."),
    rounding_spec("Round at the end before comparing the grade."),
    rounding_spec(
        "First round it to the nearest tenth, with exact ties rounded away from zero. "
        "Return whether the rounded grade qualifies for a badge: it must be at least 8.4 grade points."
    ),
    percentage_spec("Apply the 20% uplift on the base pay."),
    boolean_spec("Both a and b, or c."),
    precedence_spec("Pilot rules must take precedence and override safety rules."),
    operation_spec("Deduct the credit before applying the cap."),
])
def test_explicit_wording_blocks_spurious_transformations(spec):
    result = apply_semantic_transformations(spec)
    assert result.candidates == ()
    assert result.specification == spec


def test_explicit_rounding_wording_blocks_even_when_evidence_omits_it():
    source = (
        "First round it to the nearest tenth, with exact ties rounded away from zero. "
        "Return whether the rounded grade qualifies for a badge: it must be at least 8.4 grade points."
    )
    spec = rounding_spec(source)
    payload = spec.model_dump(mode="json", exclude_none=True)
    quote = "First round it to the nearest tenth, with exact ties rounded away from zero."
    payload["source_evidence"] = [{
        "id": "e1", "start": source.find(quote), "end": source.find(quote) + len(quote), "quote": quote,
    }]
    spec = validate_spec(payload)
    result = apply_semantic_transformations(spec)
    assert result.candidates == ()
    assert result.specification == spec


def test_existing_equivalent_interpretation_is_deduplicated():
    original = boundary_spec()
    payload = original.model_dump(mode="json", exclude_none=True)
    payload["interpretations"].append({
        "id": "already_inclusive",
        "decisions": {},
        "results": {
            "solo": {
                "type": "lte",
                "left": {"type": "var", "name": "weight"},
                "right": {"type": "ref", "id": "cutoff"},
            },
        },
    })
    with_existing = validate_spec(payload)
    result = apply_semantic_transformations(with_existing)
    assert result.candidates == ()


def test_candidate_cap_truncates_with_metadata():
    original = combined_spec()
    result = apply_semantic_transformations(original, max_candidates=2)
    assert result.truncated is True
    assert result.omitted_count == 1
    assert len(result.specification.interpretations) == 2
    assert result.limitations and "truncated" in result.limitations[0]
    validate_with_cs04(result)

    full = apply_semantic_transformations(original)
    assert not full.truncated
    assert len(full.candidates) == 2
    validate_with_cs04(full)


def test_transformations_preserve_original_ast_and_add_metadata():
    original = combined_spec()
    result = apply_semantic_transformations(original)
    assert result.specification.definitions[:len(original.definitions)] == original.definitions
    assert result.specification.interpretations[0].results == original.interpretations[0].results
    assert result.specification.interpretations[0].id == "base"
    assert all(item.evidence_ids for item in result.candidates)
    assert all(item.description for item in result.candidates)
    assert json.dumps(result.specification.model_dump(mode="json"), sort_keys=True)


@pytest.mark.parametrize("name", [
    "checkout_discount_shipping",
    "education_grade_rounding",
    "employment_overtime_weekend",
])
def test_reference_fixtures_remain_valid_and_preserve_original_ast(name):
    fixture = Path(__file__).resolve().parents[4] / "tests/fixtures/csl/valid" / f"{name}.json"
    original = validate_spec(json.loads(fixture.read_text(encoding="utf-8")))
    result = apply_semantic_transformations(original)
    validate_with_cs04(result)
    assert result.specification.definitions[:len(original.definitions)] == original.definitions
    assert [item.results for item in result.specification.interpretations[:len(original.interpretations)]] == [
        item.results for item in original.interpretations
    ]
    evidence_ids = {item.id for item in original.source_evidence}
    assert all(set(item.evidence_ids) <= evidence_ids for item in result.candidates)


def test_live_extractor_applies_transformations_without_mutating_source():
    source = "Use 18 kg as the lightweight cutoff for a solo lift: lighter parcels qualify and heavier parcels do not."
    draft = {
        "status": "ok",
        "specification": {
            "csl_version": "csl/1",
            "inputs": {"weight": {"kind": "int", "unit": "kg"}},
            "domains": {"weight": {"min": 0, "max": 100}},
            "outputs": {"solo": {"kind": "bool"}},
            "observables": ["solo"],
            "assumptions": [],
            "source_evidence": [{"id": "policy", "quote": source}],
            "definitions": [
                {"id": "cutoff", "expr": {"type": "const", "kind": "int", "unit": "kg", "value": 18}},
            ],
            "ambiguities": [],
            "interpretations": [{
                "id": "base",
                "decisions": {},
                "results": {
                    "solo": {
                        "type": "lt",
                        "left": {"type": "var", "name": "weight"},
                        "right": {"type": "ref", "id": "cutoff"},
                    },
                },
            }],
        },
        "provenance": {"csl_version": "csl/1", "records": [
            {"id": "threshold", "kind": "threshold", "evidence_id": "policy", "definition_id": "cutoff"},
        ]},
        "missing_facts": [],
    }

    class ScriptedProvider:
        def complete(self, **_):
            return json.dumps(draft)

    extracted = LiveExtractor(ScriptedProvider(), CSLSemanticValidator()).extract(
        source, deadline=Deadline.start(2000),
    )
    spec = validate_spec(extracted.specification_json)
    assert spec.source == source
    assert len(spec.interpretations) == 2
    ambiguity, = spec.ambiguities
    assert ambiguity.id.startswith("boundary_inclusion")
    assert {item.results["solo"].type for item in spec.interpretations} == {"lt", "lte"}


def test_definition_cloning_preserves_original_and_rewrites_candidate():
    source = "Use 18 kg as the lightweight cutoff for a solo lift: lighter parcels qualify and heavier parcels do not."
    original = build_spec(
        source=source,
        evidence_quotes=[source],
        inputs={"weight": {"kind": "int", "unit": "kg"}},
        domains={"weight": {"min": 0, "max": 100}},
        outputs={"solo": {"kind": "bool"}},
        observables=["solo"],
        definitions=[
            {"id": "cutoff", "expr": {"type": "const", "kind": "int", "unit": "kg", "value": 18}},
            {
                "id": "eligible",
                "expr": {
                    "type": "lt",
                    "left": {"type": "var", "name": "weight"},
                    "right": {"type": "ref", "id": "cutoff"},
                },
            },
        ],
        interpretations=[{
            "id": "base",
            "decisions": {},
            "results": {"solo": {"type": "ref", "id": "eligible"}},
        }],
    )
    result = apply_semantic_transformations(original)
    candidate = result.specification.interpretations[-1]
    solo_ref = candidate.results["solo"]
    assert solo_ref.type == "ref" and solo_ref.id != "eligible"
    new_definition = next(item for item in result.specification.definitions if item.id == solo_ref.id)
    assert new_definition.expr.type == "lte"
    original_definition = next(item for item in result.specification.definitions if item.id == "eligible")
    assert original_definition.expr.type == "lt"
    validate_with_cs04(result)
