"""Exercise the production export gate, artifacts and standalone consumer."""

import json
import os
import subprocess
import sys
from dataclasses import replace
from io import BytesIO
from zipfile import ZipFile

import pytest
from counterspec_contracts import Specification, validate_spec

from counterspec_backend.analysis import adapters
from counterspec_backend.api.main import create_app
from counterspec_backend.export import AcceptanceExporter

from analysis_fixtures import DOCUMENTS, EDUCATION, EXPLICIT
from test_analysis import bundle, post

_CHECKOUT = '''\
def evaluate(inputs):
    subtotal, member = inputs["subtotal"], inputs["member"]
    base = subtotal // 5 if subtotal > 10000 else 0
    extra = subtotal // 10 if member else 0
    discount = base + extra
    net = subtotal - discount
    shipping = 0 if subtotal > 10000 else 1000
    return dict(total=net + shipping, discount=discount, base_discount=base,
                member_discount=extra, shipping=shipping)
'''
_EDUCATION = '''\
def evaluate(inputs):
    raw = inputs["grade"]
    shown = ((raw + 5) // 10) * 10
    return dict(displayed=shown, passed=shown >= 700)
'''


def choice(spec, decisions):
    answers = [{"ambiguity_id": key, "option_id": value} for key, value in decisions.items()]
    response = post("/clarify", bundle(spec, answers=answers))
    assert response.status_code == 200, response.text
    state = response.json()["clarification"]
    assert state["status"] == "RESOLVED"
    selected, = state["viable_ids"]
    return bundle(spec, interpretation_id=selected, answers=answers)


@pytest.mark.parametrize(("name", "decisions", "correct", "wrong", "variable", "edges"), [
    ("checkout_discount_shipping", {"stacking": "additive", "shipping_timing": "before_discounts"},
     _CHECKOUT, _CHECKOUT.replace("shipping = 0 if subtotal", "shipping = 0 if net"), "subtotal", {9999, 10000, 10001}),
    ("education_grade_rounding", {"timing": "round_first"},
     _EDUCATION, _EDUCATION.replace("passed=shown", "passed=raw"), "grade", {694, 695, 696, 699, 700, 701}),
])
def test_download_runs_against_correct_and_wrong_implementations(tmp_path, name, decisions, correct, wrong, variable, edges):
    request = choice(DOCUMENTS[name], decisions)
    response = post("/export", request)
    assert response.status_code == 200, response.text
    payload = response.json()
    golden = payload["bundle"]
    assert {case["id"].split("-")[0] for case in golden["cases"]} == {"witness", "boundary", "nominal"}
    assert edges <= {case["inputs"][variable] for case in golden["cases"]}

    download = post("/export", request, headers={"Accept": "application/zip"})
    assert download.status_code == 200, download.text
    assert download.headers["content-type"] == "application/zip"
    assert download.headers["content-disposition"] == 'attachment; filename="counterspec-acceptance.zip"'
    with ZipFile(BytesIO(download.content)) as archive:
        assert set(archive.namelist()) == {
            "README.txt", "clarified-spec.txt", "specification.json", "cases.json", "test_acceptance.py",
        }
        resolved = Specification.from_json(archive.read("specification.json"))
        assert resolved.model_dump(mode="json", exclude_none=True) == payload["specification"]
        assert len(resolved.interpretations) == 1 and resolved.interpretations[0].decisions == decisions
        assert json.loads(archive.read("cases.json")) == golden["cases"]
        assert archive.read("test_acceptance.py").decode() == golden["pytest_source"]
        assert golden["summary"] in archive.read("clarified-spec.txt").decode()
        readme = archive.read("README.txt").decode()
        assert golden["signature"] in readme and golden["precision_notes"] in readme
        archive.extractall(tmp_path)

    for source, return_code in ((correct, 0), (wrong, 1)):
        (tmp_path / "implementation.py").write_text(source)
        run = subprocess.run(
            [sys.executable, "-I", "-B", "-m", "pytest", "-c", os.devnull, "-q", "test_acceptance.py"],
            cwd=tmp_path, env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": "", "PYTEST_PLUGINS": ""},
            capture_output=True, text=True, timeout=20,
        )
        assert run.returncode == return_code, run.stdout + run.stderr
        if return_code:
            assert "FAILED" in run.stdout and "witness-" in run.stdout


def test_employment_and_adversarial_metadata_are_data():
    raw = bundle(DOCUMENTS["employment_overtime_weekend"])["specification"]
    attack = '''\n"'\\\r\n'''
    attack += "__import__('pathlib').Path('unexpected').touch()\n# ☃"
    raw["source"] += attack
    raw["assumptions"][0]["text"] = attack
    # CSL keys need not be Python identifiers; use a dictionary at the target boundary.
    raw["outputs"]["total-pay"] = raw["outputs"].pop("total_pay")
    raw["observables"] = ["total-pay"]
    for candidate in raw["interpretations"]:
        candidate["results"]["total-pay"] = candidate["results"].pop("total_pay")
    spec = validate_spec(raw)
    request = choice(spec, {"weekend_basis": "base_pay"})
    response = post("/export", request)
    assert response.status_code == 200, response.text
    artifact = response.json()["bundle"]
    assert attack in artifact["summary"] and attack not in artifact["pytest_source"]
    assert "__import__" not in artifact["pytest_source"]
    compile(artifact["pytest_source"], "test_acceptance.py", "exec")
    assert any(case["inputs"]["overtime"] and case["inputs"]["weekend"] for case in artifact["cases"])
    assert set(artifact["cases"][0]["expected"]) == {"total-pay", "overtime_premium", "weekend_premium"}


def test_export_blocks_unresolved_unconfirmed_and_missing_facts():
    confirmed = choice(EDUCATION, {"timing": "round_first"})
    other = choice(EDUCATION, {"timing": "compare_first"})["interpretation_id"]
    for request in ({**confirmed, "answers": []}, {**confirmed, "interpretation_id": other}):
        response = post("/export", request, headers={"Accept": "application/zip"})
        assert response.status_code == 409 and response.json()["error"] == "unresolved_specification"
    response = post("/export", bundle(EXPLICIT))
    assert response.status_code == 422 and response.json()["error"] == "invalid_request"

    class MissingFacts:
        def validate(self, spec, *, provenance, deadline):
            raise adapters.AnalysisFailure("missing_facts", "Required fact missing", missing_facts=("Passing grade?",))

    deps = replace(create_app().state.adapters, semantic_validator=MissingFacts())
    response = post("/export", confirmed, deps=deps)
    assert response.status_code == 422
    assert response.json()["error"] == "missing_facts"
    assert response.json()["missing_facts"] == ["Passing grade?"]

    with pytest.raises(adapters.AnalysisFailure, match="single confirmed interpretation"):
        AcceptanceExporter().export(EDUCATION, "A", (), deadline=adapters.Deadline.start(2000))
