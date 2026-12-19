import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from counterspec_backend.interpretations import CSLSemanticValidator

from evaluation.benchmarks.cs16_runner import load_holdout, run_counterspec_record
from evaluation.benchmarks.cs34_unseen import build_unseen_result, load_unseen


def test_unseen_dataset_is_separate_and_well_formed():
    dataset, digest = load_unseen()
    holdout, _ = load_holdout()
    assert digest == "8305d0269c2c30fe96ddaa6b5ec0cef684fa7a1f532068ce52d2dc1ad9ba44f5"
    assert dataset["split"] == "unseen_probe"
    assert len(dataset["examples"]) == 8
    assert {item["domain"] for item in dataset["examples"]} == {
        "subscription-billing", "loyalty-points", "delivery-fees", "inventory-thresholds",
    }
    assert not ({item["source"] for item in dataset["examples"]} & {item["source"] for item in holdout["examples"]})
    assert all(item["expected"]["controls"] is not None for item in dataset["examples"])


def test_unseen_result_is_sanitized_and_scored():
    dataset, digest = load_unseen()
    records = [
        {
            "id": "inv-01",
            "domain": "inventory-thresholds",
            "status": "ok",
            "ambiguity_labels": [],
            "latency_ms": 12.0,
            "calls": 1,
            "input_tokens": 100,
            "output_tokens": 20,
            "failure_category": None,
            "interpretation_count": 1,
            "pair_results": [],
        },
        {
            "id": "del-02",
            "domain": "delivery-fees",
            "status": "missing_facts",
            "ambiguity_labels": [],
            "latency_ms": 8.0,
            "calls": 1,
            "input_tokens": 90,
            "output_tokens": 10,
            "failure_category": None,
            "interpretation_count": 0,
            "pair_results": [],
        },
    ]
    result = build_unseen_result(
        records=records,
        dataset=dataset,
        dataset_digest=digest,
        model="mock-model",
        provider_timeout_ms=20_000,
        analyze_timeout_ms=45_000,
        solver_timeout_ms=2_000,
        reasoning_effort="none",
        seed=0,
    )
    encoded = json.dumps(result, sort_keys=True)
    assert result["benchmark"] == "cs34_unseen"
    assert result["dataset"]["example_count"] == 8
    assert result["dataset"]["scored_count"] == 2
    assert result["config"]["prompt_version"] == "cs08-live-v2"
    assert result["config"]["reasoning_effort"] == "none"
    assert result["summary"]["ok_records"] == 1
    assert result["summary"]["abstention_records"] == 1
    assert '"prompt"' not in encoded and '"completion"' not in encoded and '"source"' not in encoded


def test_unseen_runner_records_a_valid_inventory_case_without_live_calls():
    dataset, _ = load_unseen()
    example = next(item for item in dataset["examples"] if item["id"] == "inv-01")
    source = example["source"]
    spec = {
        "csl_version": "csl/1",
        "inputs": {"stock": {"kind": "int", "unit": "units"}},
        "domains": {"stock": {"min": 0, "max": 500}},
        "outputs": {"reorder": {"kind": "bool"}},
        "observables": ["reorder"],
        "assumptions": [],
        "source_evidence": [{"id": "policy", "quote": "stock is strictly below 25 units"}],
        "definitions": [{"id": "cutoff", "expr": {"type": "const", "kind": "int", "unit": "units", "value": 25}}],
        "ambiguities": [],
        "interpretations": [{
            "id": "explicit",
            "decisions": {},
            "results": {"reorder": {"type": "lt", "left": {"type": "var", "name": "stock"}, "right": {"type": "ref", "id": "cutoff"}}},
        }],
    }
    raw = json.dumps({
        "status": "ok",
        "specification": spec,
        "provenance": {"csl_version": "csl/1", "records": [
            {"id": "threshold", "kind": "threshold", "evidence_id": "policy", "definition_id": "cutoff"},
        ]},
        "missing_facts": [],
    })

    class ScriptedProvider:
        def __init__(self):
            self.calls = 0

        def begin_record(self):
            self.calls = 0

        def complete(self, **_):
            self.calls += 1
            return raw

        def record_usage(self):
            return {"calls": self.calls, "input_tokens": 80, "output_tokens": 40}

    record = run_counterspec_record(example, ScriptedProvider(), CSLSemanticValidator())
    assert record["status"] == "ok"
    assert record["ambiguity_labels"] == []
    assert record["interpretation_count"] == 1
    assert record["calls"] == 1
