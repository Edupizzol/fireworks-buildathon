import asyncio
from dataclasses import replace
from threading import Event

import httpx
import pytest

from counterspec_backend import engine, solver
from counterspec_backend.analysis import adapters, service
from counterspec_backend.api.analysis import get_adapters
from counterspec_backend.api.main import create_app

from analysis_fixtures import DOCUMENTS, DOMAINS, EDUCATION, DISPLAYED, EXPLICIT, FixtureValidator, fixture_adapters


def post(path, payload=None, *, deps=None, **kwargs):
    app = create_app()
    if deps is not None:
        app.dependency_overrides[get_adapters] = lambda: deps
    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            if payload is not None:
                kwargs["json"] = payload
            return await client.post(path, **kwargs)
    return asyncio.run(request())


def bundle(spec=EDUCATION, **fields):
    return {"specification": spec.model_dump(mode="json", exclude_none=True), **fields}


@pytest.mark.parametrize("name", DOMAINS)
def test_fixture_analysis_replays_all_witnesses(name):
    spec = DOCUMENTS[name]
    response = post("/analyze", {"text": spec.source}, deps=fixture_adapters())
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["mode"] == "fixture"
    assert data["specification"] == bundle(spec)["specification"]
    report = data["comparison"]
    assert report["domains"] == dict(data["specification"]["domains"])
    assert report["observables"] == list(spec.observables)
    n = len(spec.interpretations)
    assert len(report["pairs"]) == n * (n - 1) // 2
    for pair in report["pairs"]:
        assert pair["status"] == "DIVERGENT", pair
        witness = pair["counterexample"]
        for i, interpretation_id in enumerate(pair["interpretation_ids"]):
            run = engine.evaluate(spec, interpretation_id, witness["inputs"])
            assert witness["evaluations"][i]["outputs"] == run.to_payload()["outputs"]
            assert witness["evaluations"][i]["trace"]
        assert witness["differing_observables"]


def test_inspection_and_699_concrete_evaluation_are_stateless_and_never_extract():
    class ForbiddenExtractor:
        def extract(self, *args, **kwargs):
            pytest.fail("concrete requests must not extract")

    app = create_app()
    deps = replace(fixture_adapters(), extractor=ForbiddenExtractor())
    app.dependency_overrides[get_adapters] = lambda: deps

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            inspect = (await client.post("/interpretations/inspect", json=bundle(interpretation_id="A"))).json()
            assert inspect["source_evidence"][0]["id"] == "limit"
            assert inspect["interpretation"]["id"] == "A"
            outputs = []
            for interpretation, grade in [("A", 699), ("B", 699), ("A", 690), ("A", 699)]:
                result = await client.post("/evaluate", json=bundle(interpretation_id=interpretation, inputs={"grade": grade}))
                assert result.status_code == 200, result.text
                outputs.append(result.json()["evaluation"]["outputs"])
            assert outputs[0] == outputs[3]
            assert outputs[0]["displayed"] == outputs[1]["displayed"] == {"value": 700, "kind": "decimal", "unit": "grade", "scale": 2}
            assert [item["passed"]["value"] for item in outputs] == [True, False, False, True]
    asyncio.run(run())


def test_equivalence_and_explicit_specification():
    merged = post("/compare", bundle(DISPLAYED, interpretation_ids=["B", "A"]), deps=fixture_adapters()).json()["comparison"]
    assert merged["pairs"][0]["interpretation_ids"] == ["B", "A"]
    assert merged["pairs"][0]["status"] == "EQUIVALENT_WITHIN_DOMAIN"
    assert merged["classes"] == [{"representative_id": "A", "member_ids": ["A", "B"]}]
    assert merged["relationships"] == [{"interpretation_ids": ["A", "B"], "kind": "DIRECT_EQUIVALENCE"}]
    assert "counterexample" not in merged["pairs"][0]
    single = post("/compare", bundle(EXPLICIT), deps=fixture_adapters()).json()["comparison"]
    assert single["pairs"] == []
    assert single["classes"][0]["member_ids"] == ["A"]


def test_optional_minimization_and_fallback(monkeypatch):
    def comparison(minimize):
        response = post("/compare", bundle(minimize=minimize), deps=fixture_adapters())
        assert response.status_code == 200, response.text
        return response.json()["comparison"]["pairs"][0]

    assert "minimization" not in comparison(False)
    optimal = comparison(True)
    assert optimal["minimization"]["minimality_proven"] is True
    assert optimal["minimization"]["selected"]["inputs"] == {"grade": 699}
    assert optimal["counterexample"]["differing_observables"] == ["passed"]
    real_minimize = solver.minimize_counterexample
    from counterspec_backend.solver import _minimize

    ticks = iter((0, 2_000_000, 2_000_000))
    monkeypatch.setattr(_minimize, "monotonic_ns", lambda: next(ticks))
    monkeypatch.setattr(solver, "minimize_counterexample", lambda spec, pair, **kwargs: real_minimize(spec, pair, timeout_ms=1))
    fallback = comparison(True)
    assert fallback["minimization"]["outcome"] == "TIMEOUT"
    assert not fallback["minimization"]["minimality_proven"]
    assert "selected" not in fallback["minimization"]
    assert fallback["counterexample"]["inputs"]["grade"] in range(695, 700)


@pytest.mark.parametrize(("path", "payload", "dependency"), [
    ("/analyze", {"text": EDUCATION.source}, "extraction"),
    ("/export", bundle(interpretation_id="A"), "export"),
])
def test_unconfigured_production_dependencies_are_unavailable(path, payload, dependency, monkeypatch):
    monkeypatch.delenv("COUNTERSPEC_INFERENCE_API_KEY", raising=False)
    result = post(path, payload)
    assert result.status_code == 503
    assert result.json()["error"] == "unavailable_dependency"
    assert result.json()["dependency"] == dependency
    assert result.json()["mode"] == "live"


def test_analyze_never_invokes_extractor_without_semantic_adapter():
    class Extractor:
        def extract(self, *args, **kwargs):
            pytest.fail("analyze cannot use extraction without semantic validation")

    response = post("/analyze", {"text": EDUCATION.source}, deps=adapters.Adapters(extractor=Extractor()))
    assert response.status_code == 503
    assert response.json()["dependency"] == "semantic_validation"


@pytest.mark.parametrize(("body", "code"), [
    (b'{"specification":{"source":"a","source":"b"}}', "duplicate_json_key"),
    (br'{"specification":{"\ud800":1,"\ud800":2}}', "duplicate_json_key"),
    (b'{"specification":{"n":1e2}}', "binary_float_literal"),
    (b'{"specification":{"n":NaN}}', "binary_float_literal"),
    (b'{"specification":{"n":90071992547409920}}', "out_of_safe_integer_range"),
    (b'{"specification":' + b'[' * 64, "resource_limit"),
    (b'{"specification":"\xff"}', "invalid_json"),
])
def test_raw_request_json_diagnostics(body, code):
    response = post("/compare", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 422, response.text
    assert response.json()["issues"][0]["code"] == code


def test_payload_cap_counts_streamed_bytes_without_content_length():
    async def body():
        yield b" " * service.MAX_PAYLOAD_BYTES
        yield b" "
    assert post("/analyze", content=body(), headers={"Content-Type": "application/json"}).status_code == 413
    assert post("/analyze", content=b"{}", headers={"Content-Type": "text/plain"}).status_code == 415


@pytest.mark.parametrize(("path", "payload", "code"), [
    ("/analyze", {"text": "x" * 10_001}, "invalid_request"),
    ("/analyze", {"text": "  "}, "invalid_request"),
    ("/analyze", {"text": "never seen before"}, "unsupported_specification"),
    ("/analyze", {"text": EDUCATION.source, "mode": "fixture"}, "invalid_request"),
    ("/evaluate", bundle(interpretation_id="A", inputs={}), "invalid_input"),
    ("/evaluate", bundle(interpretation_id="A", inputs={"grade": True}), "invalid_input"),
    ("/evaluate", bundle(interpretation_id="A", inputs={"grade": 1001}), "invalid_input"),
    ("/compare", bundle(interpretation_ids=["A", "A"]), "invalid_interpretation"),
    ("/compare", bundle(interpretation_ids=["A", "C"]), "invalid_interpretation"),
    ("/compare", bundle(counterexample={"inputs": {"grade": 620}}), "invalid_request"),
    ("/clarify", bundle(comparison={"scope_id": "fabricated", "status": "DIVERGENT"}), "invalid_request"),
    ("/export", bundle(interpretation_id="A", resolved=True), "invalid_request"),
])
def test_invalid_input_and_untrusted_evidence(path, payload, code):
    result = post(path, payload, deps=fixture_adapters())
    assert result.status_code == 422, result.text
    assert result.json()["error"] == code


def test_candidate_limit_and_precise_numeric_diagnostic():
    bad = bundle()
    bad["specification"]["interpretations"] *= 5
    result = post("/compare", bad, deps=fixture_adapters())
    assert result.json()["error"] == "invalid_specification"
    assert result.json()["issues"][0]["code"] == "resource_limit"
    bad = bundle()
    bad["specification"]["domains"]["grade"]["max"] = 9007199254740992
    issue = post("/compare", bad, deps=fixture_adapters()).json()["issues"][0]
    assert issue["code"] == "out_of_safe_integer_range"
    assert issue["path"].endswith("domains.grade.max")


def test_mutated_spec_cannot_bypass_fixture_allowlist_or_live_semantics(monkeypatch):
    changed = bundle(interpretation_id="A", inputs={"grade": 699})
    changed["specification"]["definitions"][1]["expr"]["value"] = 650
    monkeypatch.setattr(engine, "evaluate", lambda *args, **kwargs: pytest.fail("untrusted input reached engine"))
    response = post("/evaluate", changed, deps=fixture_adapters())
    assert response.json()["error"] == "unsupported_specification"
    changed["specification"]["outputs"]["passed"] = {"kind": "int", "unit": "grade"}
    assert post("/evaluate", changed).json()["error"] == "invalid_specification"


def test_missing_facts_and_extraction_timeout():
    class Missing:
        def extract(self, text, *, deadline):
            assert deadline.remaining_ms() > 0
            if text == "missing rate":
                raise adapters.AnalysisFailure("missing_facts", "Required fact missing", missing_facts=("rate",))
            raise TimeoutError()
    deps = replace(fixture_adapters(), extractor=Missing())
    assert post("/analyze", {"text": "missing rate"}, deps=deps).json()["missing_facts"] == ["rate"]
    result = post("/analyze", {"text": "slow"}, deps=deps)
    assert result.status_code == 504 and result.json()["error"] == "timeout"


def test_adapter_output_gets_raw_validation_and_exact_source_check():
    class BadExtractor:
        def extract(self, text, *, deadline):
            if text == "mismatch":
                return adapters.Extraction(EDUCATION.to_json())
            return adapters.Extraction('{"csl_version":"csl/1","csl_version":"csl/1"}')
    deps = replace(fixture_adapters(), extractor=BadExtractor())
    assert post("/analyze", {"text": "duplicate"}, deps=deps).json()["issues"][0]["code"] == "duplicate_json_key"
    assert post("/analyze", {"text": "mismatch"}, deps=deps).json()["error"] == "invalid_specification"


@pytest.mark.parametrize("status", [solver.Status.UNKNOWN, solver.Status.EMPTY_DOMAIN, solver.Status.UNSAFE_EVALUATION, solver.Status.UNSUPPORTED])
def test_distinct_inconclusive_pair_outcomes(monkeypatch, status):
    real_compare = solver.compare_pair
    def compare(*args, **kwargs):
        verified = real_compare(*args, **kwargs)
        return replace(verified, status=status, reason="controlled solver outcome", counterexample=None)
    monkeypatch.setattr(solver, "compare_pair", compare)
    report = post("/compare", bundle(), deps=fixture_adapters()).json()["comparison"]
    assert report["pairs"][0]["status"] == status
    assert not report["pairs"][0]["timed_out"]
    assert "counterexample" not in report["pairs"][0]
    assert report["unresolved_pairs"] == [["A", "B"]]


def test_real_replay_failure_never_leaks_witness(monkeypatch):
    original = engine.evaluate
    def mismatching_run(spec, interpretation, values):
        run = original(spec, interpretation, values)
        return replace(run, outputs={**run.outputs, "passed": engine.Value("bool", False)})
    monkeypatch.setattr(engine, "evaluate", mismatching_run)
    report = post("/compare", bundle(minimize=True), deps=fixture_adapters()).json()["comparison"]
    pair = report["pairs"][0]
    assert pair["status"] == "REPLAY_FAILURE"
    assert {"counterexample", "minimization"}.isdisjoint(pair)
    assert report["unresolved_pairs"] == [["A", "B"]]


def test_shared_deadline_covers_validation_comparison_and_optimization(monkeypatch):
    clock = 0
    monkeypatch.setattr(adapters, "monotonic_ns", lambda: clock * 1_000_000)
    monkeypatch.setattr(service, "DEFAULT_TIMEOUT_MS", 100)
    budgets = []
    real_compare = solver.compare_pair

    class Validation(FixtureValidator):
        def validate(self, *args, **kwargs):
            nonlocal clock
            clock += 25
            return super().validate(*args, **kwargs)

    def compare(*args, timeout_ms):
        nonlocal clock
        budgets.append(timeout_ms)
        result = real_compare(*args, timeout_ms=2000)
        clock += 30
        return result

    monkeypatch.setattr(solver, "compare_pair", compare)
    monkeypatch.setattr(solver, "minimize_counterexample", lambda *a, **kw: pytest.fail("budget exhausted"))
    deps = replace(fixture_adapters(), semantic_validator=Validation())
    report = post("/compare", bundle(DOCUMENTS[DOMAINS[1]], minimize=True), deps=deps).json()["comparison"]
    assert budgets == [75, 45, 15]
    assert [p["status"] for p in report["pairs"]] == ["DIVERGENT"] * 2 + ["UNKNOWN"] * 4
    assert [p["timed_out"] for p in report["pairs"]] == [False] * 2 + [True] * 4
    assert report["pairs"][0]["minimization"]["outcome"] == "TIMEOUT"
    assert report["pairs"][0]["counterexample"]


def test_minimization_receives_remaining_budget(monkeypatch):
    clock = 0
    monkeypatch.setattr(adapters, "monotonic_ns", lambda: clock * 1_000_000)
    monkeypatch.setattr(service, "DEFAULT_TIMEOUT_MS", 100)
    compare, minimize = solver.compare_pair, solver.minimize_counterexample

    def comparison(*args, timeout_ms):
        nonlocal clock
        assert timeout_ms == 100
        clock += 66
        return compare(*args, timeout_ms=2000)

    def optimization(*args, timeout_ms):
        assert timeout_ms == 34
        return minimize(*args, timeout_ms=2000)

    monkeypatch.setattr(solver, "compare_pair", comparison)
    monkeypatch.setattr(solver, "minimize_counterexample", optimization)
    assert post("/compare", bundle(minimize=True), deps=fixture_adapters()).status_code == 200


def test_sync_solver_does_not_block_health(monkeypatch):
    entered, release = Event(), Event()
    compare = solver.compare_pair

    def blocking(*args, **kwargs):
        entered.set()
        assert release.wait(1), "solver blocked health"
        return compare(*args, **kwargs)
    monkeypatch.setattr(solver, "compare_pair", blocking)
    app = create_app()
    app.dependency_overrides[get_adapters] = fixture_adapters

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            pending = asyncio.create_task(client.post("/compare", json=bundle()))
            try:
                assert await asyncio.to_thread(entered.wait, 1)
                assert (await client.get("/health")).json() == {"status": "ok"}
            finally:
                release.set()
                assert (await pending).status_code == 200
    asyncio.run(run())


def test_clarification_receives_recomputed_evidence_export_blocks_unresolved():
    class Clarifier:
        def clarify(self, evidence, answers, *, deadline):
            assert deadline.remaining_ms() > 0 and not answers
            if len(evidence.specification.interpretations) == 1:
                return adapters.Clarification(status="RESOLVED", viable_ids=("A",))
            relationship, = evidence.relationships
            assert relationship.kind == solver.RelationshipKind.VERIFIED_DIVERGENCE
            assert relationship.comparisons[0].counterexample.inputs["grade"] in range(695, 700)
            return adapters.Clarification(status="INCONCLUSIVE", viable_ids=("A", "B"))

    class Exporter:
        def export(self, specification, interpretation_id, witness_inputs, *, deadline):
            assert [item.id for item in specification.interpretations] == [interpretation_id] == ["A"]
            assert not witness_inputs  # Explicit control has no divergence to export.
            raise adapters.AnalysisFailure("unavailable_dependency", "No test generator installed", dependency="export")

    deps = replace(fixture_adapters(), clarifier=Clarifier(), exporter=Exporter())
    for spec, state in [(EDUCATION, "INCONCLUSIVE"), (EXPLICIT, "RESOLVED")]:
        response = post("/clarify", bundle(spec), deps=deps)
        assert response.status_code == 200, response.text
        assert response.json()["clarification"]["status"] == state
    for spec in (EDUCATION, DISPLAYED):
        assert post("/export", bundle(spec, interpretation_id="A"), deps=deps).json()["error"] == "unresolved_specification"
    assert post("/export", bundle(EXPLICIT, interpretation_id="A"), deps=deps).status_code == 503


def test_openapi_describes_typed_requests_responses_and_cors():
    schema = create_app().openapi()
    expected = {
        "/analyze": ("AnalyzeRequest", "AnalyzeResponse"), "/compare": ("CompareRequest", "CompareResponse"),
        "/interpretations/inspect": ("InspectRequest", "InspectResponse"), "/evaluate": ("EvaluateRequest", "EvaluateResponse"),
        "/clarify": ("ClarifyRequest", "ClarifyResponse"), "/export": ("ExportRequest", "ExportResponse"),
    }
    assert schema["paths"].keys() == {"/health", *expected}
    for path, (request, result) in expected.items():
        operation = schema["paths"][path]["post"]
        assert operation["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith(f"/{request}")
        for code, model in [("200", result), ("413", "ErrorResponse"), ("422", "ErrorResponse"), ("503", "ErrorResponse")]:
            assert operation["responses"][code]["content"]["application/json"]["schema"]["$ref"].endswith(f"/{model}")
    assert schema["components"]["schemas"]["Pair"]["properties"]["counterexample"]["anyOf"][0]["$ref"].endswith("/Witness")

    app = create_app()
    async def preflight():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.options("/compare", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    response = asyncio.run(preflight())
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"


def test_semantic_adapter_remaps_provenance_and_round_trips_stable_ids():
    from counterspec_backend.interpretations import CSLSemanticValidator

    class FixedExtractor:
        def extract(self, text, *, deadline):
            deadline.require_time()
            return adapters.Extraction(EDUCATION.to_json(), provenance_json='''{
                "csl_version": "csl/1", "records": [{"id": "cutoff_link", "kind": "threshold",
                "evidence_id": "limit", "interpretation_id": "A", "output": "passed", "ast_path": [1]}]
            }''')

    deps = adapters.Adapters(extractor=FixedExtractor(), semantic_validator=CSLSemanticValidator())
    response = post('/analyze', {'text': EDUCATION.source}, deps=deps)
    assert response.status_code == 200, response.text
    body = response.json()
    stable_id = body['provenance']['records'][0]['interpretation_id']
    assert stable_id.startswith('candidate-')
    evaluated = post('/evaluate', {'specification': body['specification'],
                                   'interpretation_id': stable_id, 'inputs': {'grade': 699}}, deps=deps)
    assert evaluated.status_code == 200, evaluated.text
    assert evaluated.json()['evaluation']['outputs']['passed']['value'] is True


def test_production_checkout_clarification_witness_history_and_exact_undo():
    spec = DOCUMENTS["checkout_discount_shipping"]
    answers = []
    prior = []
    selected = {}
    for ambiguity in ("shipping_timing", "stacking"):
        response = post("/clarify", bundle(spec, answers=answers))
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["mode"] == "live"
        state = data["clarification"]
        prior.append(state)
        assert state["status"] == "QUESTION"
        question = state["question"]
        assert question["ambiguity_id"] == ambiguity
        pair = next(p for p in data["comparison"]["pairs"]
                    if set(p["interpretation_ids"]) == set(question["witness_pair"]))
        assert pair["status"] == "DIVERGENT"
        witness = pair["counterexample"]
        runs = witness["evaluations"]
        assert "total" in witness["differing_observables"]
        assert runs[0]["outputs"]["total"] != runs[1]["outputs"]["total"]
        option = question["options"][0]
        selected[ambiguity] = option
        answers.append({"ambiguity_id": ambiguity, "option_id": option})

    data = post("/clarify", bundle(spec, answers=answers)).json()
    state = data["clarification"]
    assert state["status"] == "RESOLVED" and len(state["viable_ids"]) == 1
    for i, decision in enumerate(state["history"]):
        expected_remaining = (*prior, state)[i + 1]["viable_ids"]
        assert decision["answer"] == answers[i] and decision["rationale"]
        assert decision["remaining_ids"] == expected_remaining
        assert decision["eliminated_ids"] == sorted(set(prior[i]["viable_ids"]) - set(expected_remaining))
    normalized = service.Analysis(create_app().state.adapters, adapters.Deadline.start(2000)).validate(spec).specification
    chosen, = [item for item in normalized.interpretations if item.id in state["viable_ids"]]
    assert chosen.decisions == selected
    for length in (1, 0):
        undo = post("/clarify", bundle(spec, answers=answers[:length])).json()["clarification"]
        assert undo == prior[length]


@pytest.mark.parametrize(("spec", "expected"), [(EXPLICIT, 1), (DISPLAYED, 2)])
def test_production_clarification_resolves_behavior_without_choosing_intent(spec, expected):
    response = post("/clarify", bundle(spec))
    assert response.status_code == 200, response.text
    state = response.json()["clarification"]
    assert state["status"] == "RESOLVED" and len(state["viable_ids"]) == expected
    assert not state["history"] and "question" not in state


def test_clarification_propagates_semantic_missing_facts(monkeypatch):
    from counterspec_backend.interpretations import build_interpretation_graph

    class MissingFacts:
        def validate(self, spec, *, provenance, deadline):
            return build_interpretation_graph(spec.model_dump(mode="json"), deadline=deadline,
                                              missing_facts=("What is the passing grade?",))

    monkeypatch.setattr(solver, "compare_pair", lambda *a, **k: pytest.fail("must not compare missing facts"))
    deps = replace(create_app().state.adapters, semantic_validator=MissingFacts())
    response = post("/clarify", bundle(), deps=deps)
    assert response.status_code == 422
    assert response.json()["error"] == "missing_facts"
    assert response.json()["missing_facts"] == ["What is the passing grade?"]


def test_clarification_reports_unknown_after_comparison_budget_exhaustion(monkeypatch):
    clock = 0
    monkeypatch.setattr(adapters, "monotonic_ns", lambda: clock * 1_000_000)
    compare = solver.compare_pair
    budgets = []

    def exhaust(*args, timeout_ms):
        nonlocal clock
        budgets.append(timeout_ms)
        result = compare(*args)
        clock += timeout_ms
        return replace(result, status=solver.Status.UNKNOWN, reason="budget exhausted",
                       timed_out=True, counterexample=None)

    monkeypatch.setattr(solver, "compare_pair", exhaust)
    response = post("/clarify", bundle(DOCUMENTS["checkout_discount_shipping"]))
    assert response.status_code == 200, response.text
    assert budgets == [service.DEFAULT_TIMEOUT_MS - service.CLARIFICATION_RESERVE_MS]
    data = response.json()
    assert data["clarification"]["status"] == "INCONCLUSIVE"
    assert len(data["clarification"]["viable_ids"]) == 4
    assert len(data["comparison"]["unresolved_pairs"]) == 6
    assert all(pair["status"] == "UNKNOWN" and pair["timed_out"] and "counterexample" not in pair
               for pair in data["comparison"]["pairs"])
