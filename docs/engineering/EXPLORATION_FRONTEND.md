# CS-11 exploration workbench

Open the frontend, edit the requirement (or load Grade rounding, Checkout, or Overtime / bonus), then select **Analyze requirement**. Presets load text only. Select a candidate explicitly, enter its concrete CSL inputs, and inspect all outputs and the execution trace. Numeric drafts preserve exact integer/fixed-point values; boolean inputs start unset. A complete edit sends `/evaluate` after 200 ms, without calling extraction. **Use witness inputs** fills the form without selecting a candidate.

The workbench reuses the refined CS-06 components from #45 for source highlighting, witnesses, candidates, equivalence classes and decision branches. The analysis report shows original verified witnesses separately from proven minima. Equivalence is limited to the reported bounds and observables; `UNKNOWN`, unsupported or absent evidence is not proof of agreement. A question's witness comes from the fresh `/clarify` report, not the initial comparison.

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

Further browser coverage: `tests/e2e/health.spec.ts` and `tests/e2e/prototype.spec.ts` (the CS-06 snapshot at `?view=fixtures`).

## CS-06 visual prototype components

The CS-06 components in `apps/frontend/src/components/` are shared by the live workbench (`App.tsx`) and the offline snapshot (`StaticExamples.tsx`). Components accept typed CSL v1 and CS-09 shapes and do not import fixture data or call the analysis client. Domain wording and optional display-unit metadata live in `apps/frontend/src/fixtures/staticExamples.json`, generated from the committed CSL fixtures and oracles by `scripts/generate_frontend_fixtures.py` (CS-03 replay plus CS-05/CS-29/CS-30 comparison and minimization).

| Component | Props and CS-11 mapping |
| --- | --- |
| `RequirementText` | `source`, `source_evidence`, `ambiguities`; optional `selectedEvidenceId`/`onSelectEvidence` and `presentation`. Spans use Unicode code points. |
| `InterpretationCards` | `specification`, `selectedId`, `onSelect` (wire to `actions.selectCandidate`); optional `comparison`, `viableIds` from `state.acceptedClarification`, `presentation`. |
| `BranchExplorer` | `specification`, `selectedId`, `onSelect`; optional `comparison`, `viableIds`, `presentation`. |
| `CounterexamplePanel` | `specification`, `inputs`, `evaluations`, `differingObservables`, `observables`; optional `minimized`, `equivalentScope`, case controls, `presentation`, `disagreementSummary`. Renders the hero comparison: question, readable inputs, one outcome per interpretation, verdict and case switcher. |
| `ObservableResults` | `specification`, `evaluations` (one or more, e.g. `state.evaluation.result.evaluation` or a witness pair), `selectedId`, `onSelect`, `observables`; optional `presentation`. One table of every output (compared first) by interpretation; raw values stay in cell titles. |
| `ExecutionTrace` | `specification`, `interpretation`, `evaluation`; optional `caseLabel`, `loading`. |
| `ComparisonPanel` | `specification`, `comparison` (adapt with `toComparisonView(state.analysis.result.comparison)`), optional `scopeOptions`, `selectedId`, `onSelectInterpretation`, `stateSamples`, `presentation` (readable interpretation names). Keep fresh clarification comparisons separate. |
| `EvidencePanel` | `specification`; optional `selectedEvidenceId`, `onSelectEvidence`, `onSelectInterpretation`, `presentation`. |
| `AssumptionsPanel` | `assumptions`; optional `limitations` from CS-09 and fixture/oracle `notes`. |

`toComparisonView` in `apps/frontend/src/prototype/comparison.ts` adapts the full CS-09 `Comparison` to the compact workbench view. `formatDisplayValue` and `displayUnit` apply optional `presentation.unitDisplay` metadata without hardcoding units in components. Static mode is labelled in the header, example bar, footer and state samples; `AppHeader` takes `staticExamples` for the snapshot or the server `mode` (rendered with `modeLabel(...)`) for the live workbench. `useBackendHealth` keeps the existing CS-07 health smoke behavior.

### Presentation metadata and layout

The page leads with the disagreement: requirement and detected ambiguities, then the verified input and one outcome per interpretation. Interpretation cards follow. Traces, solver evidence, equivalence classes, decision branches, source evidence and assumptions/oracle notes sit in collapsed native `<details>` sections (`Disclosure`). Icons are inline SVG (`Icon`), always paired with text.

All optional `presentation` fields are display-only and never inferred from field names: `inputLabels`/`outputLabels` (readable field names), `booleanLabels` keyed `inputs.<name>` or `outputs.<name>` (e.g. Pass/Fail with an optional tone), and `counterexample.question`/`counterexample.reasoning` (canonical case only). Without them components fall back to raw CSL names and `true`/`false`. The example tabs deliberately have no transition on the selected state, so the highlight can never lag the panel content (`tests/e2e/prototype.spec.ts` asserts this).
