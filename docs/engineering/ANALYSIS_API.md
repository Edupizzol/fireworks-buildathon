# CS-09 API handoff

The [HTTP contract](../architecture/CONTRACTS.md#15-stateless-analysis-http-api-cs-09-infrastructure) describes the independent API slice. The [adapter definitions](../../apps/backend/src/counterspec_backend/analysis/adapters.py) are synchronous, run in a worker thread, and do not import FastAPI. No user session is stored. Wire an `Adapters(...)` instance via the `get_adapters` dependency in `counterspec_backend.api.analysis` (the production factory installs CS-04, CS-10 and CS-12, plus CS-08 when configured; tests can use a FastAPI dependency override). Do not switch adapters in response to a client field.

## Integration points

All methods receive the same `Deadline` for a request. Use `deadline.require_time()` immediately before expensive work; pass its remaining milliseconds into provider calls, retries and any other blocking operation. Raise `AnalysisFailure` with a public-safe code/message and, where appropriate, structured `issues` or `missing_facts`. `TimeoutError` maps to HTTP 504. Expected provider outages should be mapped to `unavailable_dependency` or `dependency_failure` with `dependency="extraction"`, not leaked as raw SDK exceptions.

- **CS-08:** `Extractor.extract(text: str, *, deadline: Deadline) -> Extraction`. Return exact-source `specification_json: str | bytes`, optional raw `provenance_json`, and optional `limitations`. The API runs strict CSL decoding and calls CS-04; do not coerce wire JSON before its duplicate-key and numeric checks. No fixture substitution. For unsupported language or absent facts raise `unsupported_specification` or `missing_facts`; do not return guesses.
- **CS-04:** Set `semantic_validator=CSLSemanticValidator()` from `counterspec_backend.interpretations` when composing adapters. Its `validate` method implements the existing protocol, returns stable candidate IDs and normalizes optional provenance links, and can revalidate the executable spec without the sidecar. CS-09 preserves normalized provenance on `/analyze`; clients use IDs returned in the normalized spec for later requests. For >8 candidates, CS-08 must use the [pre-envelope builder](SEMANTIC_VALIDATION.md#drafts-and-the-wire-boundary) and forward its limitations before returning extractor JSON. The separately configured fixture allowlist is unchanged.
- **CS-10:** `Clarifier.clarify(evidence: EquivalencePartition, answers: tuple[Answer, ...], *, deadline: Deadline) -> Clarification`. `evidence.specification` is normalized, and the partition includes fresh CS-05 proof results in `relationship.comparisons`; unresolved relationships may have no proof. Replay and validate each proposed answer in order, including whether it selects a still-open declared branch; do not trust history from the client as resolved. Return viable IDs, authoritative decision history, and only a grounded supported question; `question.witness_pair`, when present, must name a viable pair with a fresh verified witness. Report `INCONCLUSIVE` when evidence does not establish resolution. No state is required for undo.
- **CS-12:** `Exporter.export(specification: Specification, interpretation_id: str, witness_inputs: tuple[Mapping[str, int | bool], ...], *, deadline: Deadline) -> ExportBundle`. Receive a validated single-candidate spec whose normalized decision metadata is preserved, and fresh verified witness assignments involving that candidate (may be empty). Generate boundary and nominal cases as needed, compute all declared expected outputs with CS-03 and emit pytest via a fixed, data-only template. The API checks structured case expectations again through the interpreter; it neither templates nor runs your code.

## Reproduce locally (no credentials)

Default server (`make backend`): `GET /health` returns `{"status":"ok"}`. A valid `/analyze` request returns HTTP 503, `error: "unavailable_dependency"`, `dependency: "extraction"`, `mode: "live"`. There are no live inference calls without configuration. The production semantic validator is available regardless. For live setup see [CS-08 extraction](EXTRACTION.md).

For the explicit **test-only** server, from the repository root (stop the default backend first):

```bash
uv run --locked --package counterspec-backend uvicorn \
  --app-dir apps/backend/tests/integration analysis_fixtures:create_fixture_app \
  --factory --host 127.0.0.1 --port 8000
```

In another terminal (requires `jq`):

```bash
fixture=tests/fixtures/csl/valid/education_grade_rounding.json
jq '{text: .source, minimize: true}' "$fixture" |
  curl -fsS http://127.0.0.1:8000/analyze -H 'Content-Type: application/json' --data-binary @- > /tmp/counterspec-analysis.json
jq '{mode, pair: (.comparison.pairs[0] | {status, grade: .minimization.selected.inputs.grade})}' /tmp/counterspec-analysis.json
# {"mode":"fixture","pair":{"status":"DIVERGENT","grade":699}}

for id in A B; do
  jq --arg id "$id" '{specification, interpretation_id: $id, inputs:{grade:699}}' /tmp/counterspec-analysis.json |
    curl -fsS http://127.0.0.1:8000/evaluate -H 'Content-Type: application/json' --data-binary @- |
    jq '{id: .evaluation.interpretation_id, passed: .evaluation.outputs.passed.value}'
done
# {"id":"A","passed":true}
# {"id":"B","passed":false}

jq '{specification: (.specification | .observables = ["displayed"])}' /tmp/counterspec-analysis.json |
  curl -fsS http://127.0.0.1:8000/compare -H 'Content-Type: application/json' --data-binary @- |
  jq '{status: .comparison.pairs[0].status, classes: .comparison.classes}'
# {"status":"EQUIVALENT_WITHIN_DOMAIN","classes":[{"representative_id":"A","member_ids":["A","B"]}]}
```

The fixture app matches only exact committed requirement text and an allowlist of canonical specs (including fixed education displayed-only and explicit controls); editing a CSL expression makes it ineligible. Checkout and employment use the same commands with their fixture paths and input names. Clarification and export remain unavailable in this demo. `make test-backend` runs the integration tests in the existing backend CI job.

## Download and run a resolved export (CS-12)

Send `POST /export` with the normalized `specification`, the explicitly confirmed
`interpretation_id`, and the ordered `answers` from clarification. The default
response is JSON. To download, send the same request with `Accept: application/zip`:

```bash
curl -fsS http://127.0.0.1:8000/export -H 'Content-Type: application/json' \
  -H 'Accept: application/zip' --data-binary @confirmed-request.json -o counterspec-acceptance.zip
```

Unzip it and provide `implementation.py` with `evaluate(inputs)` as documented
in `README.txt`. Run `python -m pytest test_acceptance.py` there with pytest
installed. No CounterSpec package or service is required to run the suite.

CS-09 revalidates CSL, replays CS-10 when answers are supplied, and forwards
fresh verified witnesses for the selected candidate. CS-12 deduplicates inputs
and adds midpoint/boolean cases plus bounded probes at domain edges and around
recognizable constant comparisons and rounding grids. These probes are not
exhaustive and may miss boundaries of composed expressions. A confirmed spec
may have no witness, and tiny domains may not yield distinct cases of each kind.
All expected values come from CS-03 and CS-09 checks them again. Known missing
facts reported at extraction or validation block export; the exporter does not
infer missing natural-language facts from a hand-authored, valid CSL program.
The full CSL is authoritative if the plain-text summary is truncated.

Focused verification (the existing backend CI job also collects these tests):

```bash
.venv/bin/python -m pytest -q -o faulthandler_timeout=8 \
  apps/backend/tests/integration/test_export.py apps/backend/tests/integration/test_analysis.py -k 'export or openapi'
```
