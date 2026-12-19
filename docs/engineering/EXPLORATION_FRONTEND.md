# CS-11 exploration workbench

Open the frontend, edit the requirement (or load Grade rounding, Checkout, or Overtime / bonus), then select **Analyze requirement**. Presets load text only. Select a candidate explicitly, enter its concrete CSL inputs, and inspect all outputs and the execution trace. Numeric drafts preserve exact integer/fixed-point values; boolean inputs start unset. A complete edit sends `/evaluate` after 200 ms, without calling extraction. **Use witness inputs** fills the form without selecting a candidate.

The workbench reuses the refined CS-06 components from `8691ab2` for source highlighting, witnesses, candidates, equivalence classes and decision branches. The analysis report shows original verified witnesses separately from proven minima. Equivalence is limited to the reported bounds and observables; `UNKNOWN`, unsupported or absent evidence is not proof of agreement. A question's witness comes from the fresh `/clarify` report, not the initial comparison.

**Start clarification** requests a server question. Answers and **Undo last decision** replay the ordered history; the last accepted history stays visible if a request fails. Eliminated candidates cannot be selected. Editing the requirement or running a new analysis clears decisions, selection, inputs and previous results. Aborted or superseded responses cannot restore them.

## Integration boundary

`useExploration` drives the existing `createAnalysisClient` against [CS-09](ANALYSIS_API.md) at `VITE_BACKEND_URL`. The default server health check is not a readiness check for analysis. Production still needs CS-08 extraction, CS-04 semantic-validator wiring, and CS-10 clarification. Structured errors show dependency names, missing facts, or validation issues when present. No provider failure triggers an automatic fixture fallback. Export is not wired.

**Offline fixtures** (`?view=fixtures`) opens the CS-06 snapshot separately, without running analysis. Its generated data comes from committed CSL fixtures/oracles via `scripts/generate_frontend_fixtures.py`. A configured server returning fixture data is independently labelled **Fixture mode (not live)**. The browser integration test routes CS-09 calls to a deterministic, fixture-labelled HTTP adapter; it does not test production extraction or clarification.

## Focused checks

```bash
node --test --test-isolation=none apps/frontend/src/{exploration,prototype}/*.test.ts
make typecheck build
npm run smoke -- tests/e2e/exploration.spec.ts
```
