from pathlib import Path

import pytest
from counterspec_contracts import validate_spec

from counterspec_backend import engine, solver
from counterspec_backend.analysis.adapters import Adapters
from counterspec_backend.interpretations import CSLSemanticValidator

from test_analysis import post

FIXTURES = Path(__file__).resolve().parents[4] / "tests/fixtures/csl/valid"


def payload(name="education_grade_rounding"):
    spec = validate_spec((FIXTURES / f"{name}.json").read_bytes())
    return {
        "specification": spec.model_dump(mode="json", exclude_none=True),
        "interpretation_ids": [item.id for item in spec.interpretations[:2]],
    }


@pytest.mark.parametrize(("name", "count"), [("checkout_discount_shipping", 34), ("education_grade_rounding", 7)])
def test_production_api_measured_fixture(name, count, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("simulation must not invoke inference, solving, or export")

    monkeypatch.setattr(solver, "compare_pair", forbidden)
    class Forbidden:
        extract = export = forbidden

    deps = Adapters(semantic_validator=CSLSemanticValidator(), extractor=Forbidden(), exporter=Forbidden())
    body = payload(name)
    response = post("/simulate", body, deps=deps)
    assert response.status_code == 200, response.text
    assert post("/simulate", body, deps=deps).content == response.content
    data = response.json()
    assert "not a Z3 proof or a business forecast" in data["limitations"][0]
    report = data["simulation"]
    assert report["sample_count"] == 1000 and report["seed"] == 42
    assert report["distribution"] == "independent_uniform_with_replacement_v1"
    assert report["disagreement_count"] == count
    spec = validate_spec(body["specification"])
    for example in report["examples"]:
        for index, id in enumerate(body["interpretation_ids"]):
            executed = engine.evaluate(spec, id, example["inputs"])
            assert example["outputs"][index] == {key: executed.outputs[key].to_payload() for key in spec.observables}
    if name.startswith("education"):
        assert report["observables"]["passed"] == {"kind": "bool", "disagreements": 7, "false_to_true": 0, "true_to_false": 7}
    else:
        assert report["observables"]["total"]["signed_total"] == "34000"


def test_invalid_domain_and_request_bounds():
    body = payload()
    for fields in ({"seed": -1}, {"seed": True}, {"sample_count": 1001}):
        response = post("/simulate", {**body, **fields})
        assert (response.status_code, response.json()["error"]) == (422, "invalid_request")
    response = post("/simulate", {**body, "interpretation_ids": ["A", "absent"]})
    assert (response.status_code, response.json()["error"]) == (422, "invalid_interpretation")
    body["specification"]["domains"]["grade"] = {"min": 8, "max": 7}
    response = post("/simulate", body)
    assert (response.status_code, response.json()["error"]) == (422, "invalid_specification")
    assert response.json()["issues"][0]["code"] == "invalid_domain"


def test_unsafe_draw_is_not_skipped_and_aggregates_can_exceed_safe_range():
    body = payload()
    maximum = 2**53 - 1
    first, second = body["specification"]["interpretations"]
    first["results"]["displayed"] = {"type": "const", "kind": "decimal", "scale": 2, "unit": "grade", "value": -maximum}
    second["results"]["displayed"] = {**first["results"]["displayed"], "value": maximum}
    response = post("/simulate", {**body, "sample_count": 3})
    assert response.status_code == 200, response.text
    summary = response.json()["simulation"]["observables"]["displayed"]
    assert summary["signed_total"] == "540431955284459.46"
    assert summary["largest_absolute_deviation"] == "180143985094819.82"
    second["results"]["displayed"] = {"type": "mul_const", "arg": second["results"]["displayed"], "factor": 2}
    response = post("/simulate", body)
    assert (response.status_code, response.json()["error"]) == (422, "unsafe_evaluation")
    assert "simulation" not in response.json()
