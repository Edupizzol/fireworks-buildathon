"""Opt-in end-to-end checks, independently written from CSL fixtures and mock policies."""

import os

import pytest
from counterspec_contracts import validate_provenance_sidecar, validate_spec

from counterspec_backend.api.main import create_app
from counterspec_backend.engine import evaluate

from test_provider import post

pytestmark = pytest.mark.skipif(os.environ.get("COUNTERSPEC_LIVE_SMOKE") != "1",
                                reason="Set COUNTERSPEC_LIVE_SMOKE=1 to call the live inference provider")


@pytest.mark.parametrize("domain,text,boundary,expected", [
    ("checkout", "The input is the payable basket amount, from 0 to 14000 integer USD_cent inclusive. "
     "Return whether locker pickup is free: the basket must be strictly over 4785 USD_cent.",
     [4785, 4786], [False, True]),
    ("education", "A laboratory grade ranges from 0.00 through 12.00 grade points in hundredths, inclusive. "
     "First round it to the nearest tenth, with exact ties rounded away from zero. "
     "Return whether the rounded grade qualifies for a badge: it must be at least 8.4 grade points.",
     [834, 835], [False, True]),
])
def test_live_unseen_requirements(domain, text, boundary, expected):
    for key in ("COUNTERSPEC_INFERENCE_API_KEY", "COUNTERSPEC_INFERENCE_MODEL"):
        if not os.environ.get(key, "").strip():
            pytest.fail(f"Opt-in live verification requires {key}")
    result = post(create_app(), "/analyze", {"text": text})
    if result.status_code != 200:
        # Only public status and error category; never print model output or credentials.
        pytest.fail(f"{domain}: HTTP {result.status_code}, category {result.json().get('error', 'unknown')}")
    data = result.json()
    assert data["mode"] == "live"
    spec = validate_spec(data["specification"])
    assert spec.source == text and spec.source_evidence
    assert all(text[e.start:e.end] == e.quote for e in spec.source_evidence)
    assert data.get("provenance") is not None
    validate_provenance_sidecar(data["provenance"], spec)
    assert not spec.ambiguities and len(spec.interpretations) == 1
    assert len(spec.inputs) == len(spec.observables) == 1
    name, = spec.inputs
    observable, = spec.observables
    actual = [evaluate(spec, spec.interpretations[0].id, {name: value}).outputs[observable].value for value in boundary]
    assert actual == expected
    print(f"{domain}: live CSL v1 accepted; {len(spec.source_evidence)} grounded spans; boundary outputs verified")
