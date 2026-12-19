import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from counterspec_backend.interpretations import CSLSemanticValidator
from evaluation.benchmarks.cs26_pt_br import load_pairs, run_one


def test_pt_br_paired_dataset_is_complete_and_separate():
    dataset, digest = load_pairs()
    assert digest == "6ae0f5b63d40ba29b1d147c614e577852924ab0b0ade483e760f83e72aa6692c"
    assert dataset["split"] == "pt_br_paired"
    assert len(dataset["pairs"]) == 6
    assert {pair["domain"] for pair in dataset["pairs"]} == {"checkout", "education", "delivery"}
    assert all(pair["en"] != pair["pt"] for pair in dataset["pairs"])


def test_pt_br_runner_preserves_spans_with_scripted_provider():
    dataset, _ = load_pairs()
    pair = next(item for item in dataset["pairs"] if item["id"] == "pt-03")
    source = pair["pt"]
    quote = "quando a nota for pelo menos 7,00 pontos de nota"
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

    class ScriptedProvider:
        def __init__(self):
            self.calls = 0

        def begin_record(self):
            self.calls = 0

        def complete(self, **_):
            self.calls += 1
            return json.dumps(draft)

        def record_usage(self):
            return {"calls": self.calls, "input_tokens": 80, "output_tokens": 40}

    record = run_one(
        ScriptedProvider(), CSLSemanticValidator(), source, "pt-BR",
        provider_timeout_ms=2_000, analyze_timeout_ms=2_000, solver_timeout_ms=2_000,
    )
    assert record["status"] == "ok"
    assert record["span_preserved"] is True
    assert record["ambiguity_labels"] == []
    assert record["inferred_category"] == "explicit"
    assert record["calls"] == 1
