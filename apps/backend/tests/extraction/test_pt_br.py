import json

import pytest

from counterspec_backend.analysis.adapters import AnalysisFailure, Deadline
from counterspec_backend.extraction import LiveExtractor
from counterspec_backend.extraction.pt_br import inspect_pt_br_source, normalize_number
from counterspec_backend.interpretations import CSLSemanticValidator

from test_extraction import ScriptedProvider


@pytest.mark.parametrize("raw,normalized", [
    ("8,4", "8.4"),
    ("12,00", "12.00"),
    ("1.234,56", "1234.56"),
    ("1.234.567", "1234567"),
    ("0,5", "0.5"),
])
def test_pt_br_decimal_comma_normalization(raw, normalized):
    assert normalize_number(raw) == normalized


@pytest.mark.parametrize("raw", ["1,234", "1.234", "1,234.56", "1,23,4", "1,2345678"])
def test_pt_br_ambiguous_separators_are_rejected(raw):
    with pytest.raises(AnalysisFailure) as failure:
        normalize_number(raw)
    assert failure.value.code == "invalid_request"


def test_pt_br_single_currency_and_mixed_currency_rules():
    single = inspect_pt_br_source("Uma compra de R$ 1.234,56 tem taxa de 8,4%.")
    assert single.currencies == frozenset({"BRL"})
    assert [(item.raw, item.normalized) for item in single.numbers] == [
        ("1.234,56", "1234.56"),
        ("8,4", "8.4"),
    ]
    with pytest.raises(AnalysisFailure) as failure:
        inspect_pt_br_source("Cobre R$ 10,00 e também US$ 5,00.")
    assert failure.value.code == "invalid_request"
    assert "currency conversion" in str(failure.value)


def test_pt_br_extractor_preserves_portuguese_spans_and_sends_language():
    text = (
        "Uma `grade` é um decimal de 0,00 a 10,00 pontos, em centésimos, inclusive. "
        "Retorne o booleano `passed` quando a nota for pelo menos 7,00 pontos."
    )
    quote = "quando a nota for pelo menos 7,00 pontos"
    start = text.index(quote)
    draft = {
        "status": "ok",
        "specification": {
            "csl_version": "csl/1",
            "inputs": {"grade": {"kind": "decimal", "unit": "pontos", "scale": 2}},
            "domains": {"grade": {"min": 0, "max": 1000}},
            "outputs": {"passed": {"kind": "bool"}},
            "observables": ["passed"],
            "assumptions": [],
            "source_evidence": [{"id": "policy", "quote": quote}],
            "definitions": [{"id": "cutoff", "expr": {
                "type": "const", "kind": "decimal", "unit": "pontos", "scale": 2, "value": 700,
            }}],
            "ambiguities": [],
            "interpretations": [{"id": "explicit", "decisions": {}, "results": {
                "passed": {"type": "gte", "left": {"type": "var", "name": "grade"}, "right": {"type": "ref", "id": "cutoff"}},
            }}],
        },
        "provenance": {"csl_version": "csl/1", "records": [
            {"id": "threshold", "kind": "threshold", "evidence_id": "policy", "definition_id": "cutoff"},
        ]},
        "missing_facts": [],
    }
    provider = ScriptedProvider(draft)
    result = LiveExtractor(provider, CSLSemanticValidator()).extract(
        text, deadline=Deadline.start(2000), language="pt-BR",
    )
    request, = provider.calls
    payload = json.loads(request["user"])
    assert request["system"].startswith("Translate the requirements")
    assert "Brazilian Portuguese mode" in request["system"]
    assert payload["language"] == "pt-BR"
    assert {"raw": "0,00", "decimal": "0.00"} in payload["decimal_normalization"]
    assert {"raw": "10,00", "decimal": "10.00"} in payload["decimal_normalization"]
    assert {"raw": "7,00", "decimal": "7.00"} in payload["decimal_normalization"]
    spec = json.loads(result.specification_json)
    assert spec["source"] == text
    evidence, = spec["source_evidence"]
    assert (evidence["start"], evidence["end"]) == (start, start + len(quote))
    assert text[evidence["start"]:evidence["end"]] == evidence["quote"]


def test_pt_br_preflight_rejects_without_calling_provider():
    class NeverCalled:
        calls = 0

        def complete(self, **kwargs):
            self.calls += 1
            raise AssertionError("provider should not be called")

    provider = NeverCalled()
    with pytest.raises(AnalysisFailure) as failure:
        LiveExtractor(provider, CSLSemanticValidator()).extract(
            "Cobre R$ 10,00 e também US$ 5,00.", deadline=Deadline.start(2000), language="pt-BR",
        )
    assert failure.value.code == "invalid_request"
    assert provider.calls == 0
