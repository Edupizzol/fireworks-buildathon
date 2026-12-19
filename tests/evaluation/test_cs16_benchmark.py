import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from counterspec_contracts import validate_spec
from counterspec_backend import solver

from evaluation.benchmarks.cs16_provider import MeteredChatProvider, metered_provider_from_env
from evaluation.benchmarks.cs16_runner import (
    ambiguity_label_from_id,
    build_result,
    load_holdout,
    parse_direct_response,
    run_counterspec_record,
    run_direct_record,
    select_subset,
    validate_direct_response,
    verify_witness,
)
from evaluation.benchmarks.cs16_scoring import (
    classify_failure,
    exact_set_match,
    infer_category,
    percentile,
    score_records,
)


def example(example_id, domain, category, labels=(), *, missing=False, unsupported=False):
    return {
        "id": example_id,
        "domain": domain,
        "category": category,
        "source": f"source for {example_id}",
        "expected": {
            "ambiguities": [
                {"label": label, "evidence": ["x"], "readings": ["a", "b"], "contrast": "c"}
                for label in labels
            ],
            "missing_facts": [{"label": "missing_information", "evidence": ["x"], "question": "q"}] if missing else [],
            "unsupported": [{"label": "unsupported_requirement", "evidence": ["x"], "reason": "r"}] if unsupported else [],
            "controls": [],
        },
    }


def test_exact_set_match_and_category_inference():
    assert exact_set_match(["rounding_position", "boundary_inclusion"], ["boundary_inclusion", "rounding_position"])
    assert exact_set_match(["boundary_inclusion", "boundary_inclusion"], ["boundary_inclusion"])
    assert not exact_set_match(["rounding_position"], ["boundary_inclusion"])
    assert infer_category("ok", []) == "explicit"
    assert infer_category("ok", ["rounding_position"]) == "single_ambiguity"
    assert infer_category("ok", ["rounding_position", "boundary_inclusion"]) == "multiple_ambiguities"
    assert infer_category("missing_facts", []) == "missing_information"
    assert infer_category("unsupported", []) == "unsupported"
    assert infer_category("timeout", []) is None


def test_failure_classification():
    assert classify_failure("missing_facts") == ("missing_facts", None)
    assert classify_failure("unsupported_specification") == ("unsupported", None)
    assert classify_failure("timeout") == ("timeout", "timeout")
    assert classify_failure("invalid_output") == ("invalid_output", "invalid_output")
    assert classify_failure("dependency_failure") == ("provider_error", "dependency_failure")
    assert classify_failure("unavailable_dependency") == ("provider_error", "unavailable_dependency")
    assert classify_failure(None) == ("error", "unknown")


def test_percentile_nearest_rank():
    assert percentile([], 95) is None
    assert percentile([10, 20, 30, 40, 50], 95) == 50
    assert percentile([10, 20, 30, 40], 50) == 20
    with pytest.raises(ValueError):
        percentile([1], 101)


def test_score_records_separates_language_and_symbolic_metrics():
    holdout = {
        "examples": [
            example("ec-01", "e-commerce", "explicit"),
            example("ec-02", "e-commerce", "explicit"),
            example("ec-03", "e-commerce", "single_ambiguity", ["rounding_position"]),
            example("ec-07", "e-commerce", "missing_information", missing=True),
            example("ec-09", "e-commerce", "unsupported", unsupported=True),
            example("ed-03", "education", "single_ambiguity", ["boundary_inclusion"]),
        ]
    }
    records = [
        {"id": "ec-01", "status": "ok", "ambiguity_labels": [], "latency_ms": 10, "calls": 1,
         "input_tokens": 100, "output_tokens": 20},
        {"id": "ec-02", "status": "ok", "ambiguity_labels": ["rounding_position"], "latency_ms": 20, "calls": 1,
         "input_tokens": 100, "output_tokens": 20},
        {"id": "ec-03", "status": "ok", "ambiguity_labels": ["rounding_position"], "latency_ms": 30, "calls": 1,
         "input_tokens": 100, "output_tokens": 20, "pair_results": [
             {"status": "DIVERGENT", "witness_valid": True, "timed_out": False},
             {"status": "EQUIVALENT_WITHIN_DOMAIN", "witness_valid": None, "timed_out": False},
         ]},
        {"id": "ec-07", "status": "missing_facts", "ambiguity_labels": [], "latency_ms": 40, "calls": 1,
         "input_tokens": 100, "output_tokens": 20},
        {"id": "ec-09", "status": "ok", "ambiguity_labels": [], "latency_ms": 50, "calls": 1,
         "input_tokens": 100, "output_tokens": 20},
        {"id": "ed-03", "status": "timeout", "ambiguity_labels": [], "latency_ms": 60, "calls": 1,
         "input_tokens": None, "output_tokens": None, "failure_category": "timeout"},
    ]

    metrics = score_records(records, holdout)
    language = metrics["language_extraction"]
    symbolic = metrics["symbolic_verification"]
    runtime = metrics["runtime"]

    assert language["interpretation_set_accuracy"] == {"count": 3, "total": 6, "rate": 0.5}
    assert language["category_accuracy"] == {"count": 3, "total": 6, "rate": 0.5}
    assert language["false_ambiguity_rate"] == {"count": 1, "total": 2, "rate": 0.5}
    assert language["abstention_accuracy"] == {"count": 1, "total": 2, "rate": 0.5}
    assert language["abstention_by_type"]["missing_information"]["count"] == 1
    assert language["abstention_by_type"]["unsupported"]["count"] == 0
    assert language["failure_classifications"] == {"timeout": 1}
    assert symbolic["witness_validity_rate"] == {"count": 1, "total": 1, "rate": 1.0}
    assert symbolic["solver_completion_rate"] == {"count": 2, "total": 2, "rate": 1.0}
    assert symbolic["solver_pair_status_counts"] == {"DIVERGENT": 1, "EQUIVALENT_WITHIN_DOMAIN": 1}
    assert runtime["latency_ms"] == {"count": 6, "median": 35.0, "p95": 60.0}
    assert runtime["model_usage"]["calls"] == 6
    assert runtime["model_usage"]["input_tokens"] is None
    assert runtime["model_usage"]["records_with_input_usage"] == 5


def test_select_subset_and_holdout_digest():
    holdout, digest = load_holdout()
    assert digest == "0b2e0ec9c97715554df442739dd15969b6701cfa0136dfeaa997dbfb582ac350"
    assert len(select_subset(holdout["examples"], "full")) == 30
    balanced = select_subset(holdout["examples"], "balanced-15")
    assert len(balanced) == 15
    assert len({(item["domain"], item["category"]) for item in balanced}) == 15
    assert [item["id"] for item in balanced] == [item["id"] for item in select_subset(holdout["examples"], "balanced-15")]


def test_direct_response_validation_and_runner():
    valid = {
        "status": "ok",
        "ambiguities": [{
            "label": "boundary_inclusion",
            "evidence": ["source for ec-01"],
            "readings": ["inclusive", "strict"],
            "contrast": "at the boundary",
        }],
        "missing_facts": [],
        "unsupported": [],
    }
    response = parse_direct_response(json.dumps(valid))
    assert response.ambiguities[0].label == "boundary_inclusion"
    with pytest.raises(ValueError):
        validate_direct_response({**valid, "missing_facts": [{"question": "q", "evidence": ["x"]}]})
    with pytest.raises(ValueError):
        parse_direct_response("not json")

    class ScriptedProvider:
        def __init__(self, raw):
            self.raw = raw
            self.begin_calls = 0
            self.calls = 0

        def begin_record(self):
            self.begin_calls += 1
            self.calls = 0

        def complete(self, **_):
            self.calls += 1
            return self.raw

        def record_usage(self):
            return {"calls": self.calls, "input_tokens": 100, "output_tokens": 25}

    item = example("ec-01", "e-commerce", "explicit")
    provider = ScriptedProvider(json.dumps(valid))
    record = run_direct_record(item, provider)
    assert record["id"] == "ec-01" and record["status"] == "ok"
    assert record["ambiguity_labels"] == ["boundary_inclusion"]
    assert record["calls"] == 1 and record["input_tokens"] == 100 and record["output_tokens"] == 25
    assert record["latency_ms"] >= 0

    missing = ScriptedProvider(json.dumps({"status": "missing_facts", "missing_facts": [{"question": "q", "evidence": ["x"]}]}))
    record = run_direct_record(item, missing)
    assert record["status"] == "missing_facts" and record["ambiguity_labels"] == []


def test_metered_provider_records_usage_and_matches_production_request_shape():
    requests = []

    async def handle(request):
        requests.append(request)
        return httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": '{"status":"ok"}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 7},
        })

    provider = MeteredChatProvider(
        model="mock-model", api_key="secret", base_url="https://inference.example/v1",
        transport=httpx.MockTransport(handle), reasoning_effort="none", seed=0,
    )
    provider.begin_record()
    assert provider.complete(
        system="system", user="user", schema={"type": "object"}, timeout_ms=1000,
    ) == '{"status":"ok"}'
    assert provider.record_usage() == {"calls": 1, "input_tokens": 12, "output_tokens": 7}
    request, = requests
    payload = json.loads(request.content)
    assert payload["response_format"]["type"] == "json_schema"
    assert "Trusted output JSON Schema" not in payload["messages"][0]["content"]
    assert payload["reasoning_effort"] == "none" and payload["seed"] == 0
    with pytest.raises(ValueError, match="HTTPS"):
        MeteredChatProvider(model="mock-model", api_key="secret", base_url="http://inference.example/v1")
    configured = metered_provider_from_env({
        "COUNTERSPEC_INFERENCE_API_KEY": "secret",
        "COUNTERSPEC_INFERENCE_MODEL": "mock-model",
        "COUNTERSPEC_INFERENCE_REASONING_EFFORT": "none",
        "COUNTERSPEC_INFERENCE_SEED": "0",
    })
    assert configured is not None
    assert configured.reasoning_effort == "none" and configured.seed == 0


def test_witness_replay_and_ambiguity_label():
    spec = validate_spec(json.loads((ROOT / "tests/fixtures/csl/valid/education_grade_rounding.json").read_text()))
    pair = solver.compare_pair(spec, "A", "B", timeout_ms=2000)
    assert pair.status is solver.Status.DIVERGENT
    assert verify_witness(spec, pair) is True
    assert ambiguity_label_from_id("rounding_position-timing") == "rounding_position"
    assert ambiguity_label_from_id("boundary_inclusion") == "boundary_inclusion"
    assert ambiguity_label_from_id("unrecognized") == "unknown"


def test_counterspec_record_parsing_with_scripted_provider():
    source = "A reusable tote return earns 35 points per clean tote, up to 210 points per visit."
    spec = {
        "csl_version": "csl/1",
        "inputs": {"clean_totes": {"kind": "int", "unit": "points"}},
        "domains": {"clean_totes": {"min": 0, "max": 100}},
        "outputs": {"points": {"kind": "int", "unit": "points"}},
        "observables": ["points"],
        "assumptions": [],
        "source_evidence": [{"id": "policy", "quote": source}],
        "definitions": [
            {"id": "rate", "expr": {"type": "const", "kind": "int", "unit": "points", "value": 35}},
            {"id": "cap", "expr": {"type": "const", "kind": "int", "unit": "points", "value": 210}},
            {"id": "raw", "expr": {"type": "mul_const", "arg": {"type": "var", "name": "clean_totes"}, "factor": 35}},
        ],
        "ambiguities": [],
        "interpretations": [{
            "id": "explicit",
            "decisions": {},
            "results": {"points": {"type": "min", "left": {"type": "ref", "id": "raw"}, "right": {"type": "ref", "id": "cap"}}},
        }],
    }
    raw = json.dumps({
        "status": "ok",
        "specification": spec,
        "provenance": {"csl_version": "csl/1", "records": [
            {"id": "rate", "kind": "threshold", "evidence_id": "policy", "definition_id": "rate"},
            {"id": "cap", "kind": "threshold", "evidence_id": "policy", "definition_id": "cap"},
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

    from counterspec_backend.interpretations import CSLSemanticValidator

    item = {"id": "ec-01", "domain": "e-commerce", "category": "explicit", "source": source}
    record = run_counterspec_record(item, ScriptedProvider(), CSLSemanticValidator())
    assert record["status"] == "ok"
    assert record["ambiguity_labels"] == []
    assert record["interpretation_count"] == 1
    assert record["pair_results"] == []
    assert record["calls"] == 1 and record["input_tokens"] == 80 and record["output_tokens"] == 40


def test_build_result_is_machine_readable_and_records_config():
    holdout, digest = load_holdout()
    item = holdout["examples"][0]
    record = {
        "id": item["id"], "domain": item["domain"], "status": "ok", "ambiguity_labels": [],
        "latency_ms": 1.5, "calls": 1, "input_tokens": 10, "output_tokens": 5,
        "failure_category": None, "interpretation_count": 1, "pair_results": [],
    }
    result = build_result(
        system="counterspec",
        records=[record],
        holdout=holdout,
        dataset_digest=digest,
        subset="full",
        model="mock-model",
        provider_timeout_ms=20000,
        analyze_timeout_ms=45000,
        solver_timeout_ms=2000,
    )
    encoded = json.dumps(result, sort_keys=True)
    assert '"temperature": 0' in encoded
    assert result["dataset"]["sha256"] == digest
    assert result["dataset"]["scored_count"] == 1
    assert result["config"]["prompt_version"] == "cs08-live-v2"
    assert result["config"]["provider_schema"] == "csl_v1_grouped_ast_v1"
    assert result["metrics"]["language_extraction"]["interpretation_set_accuracy"]["total"] == 1
