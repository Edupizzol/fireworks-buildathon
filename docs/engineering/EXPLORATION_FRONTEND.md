# CS-11 exploration workbench

Open the frontend, edit the requirement (or load **Free-delivery cutoff**, the default, or **Pass mark with rounding**), then select **Analyze requirement**. Presets load text only and never call the backend. They are the exact requirements rehearsed live in [DEMO.md](../hackathon/DEMO.md) (`tests/e2e/workflow_cases.json`); `exploration/presets.test.ts` keeps them byte-identical. The richer grade, checkout and employment fixtures stay under **Offline worked examples** (`?view=fixtures`). Select a candidate explicitly, enter its concrete CSL inputs, and inspect all outputs and the execution trace. Numeric drafts preserve exact integer/fixed-point values; boolean inputs start unset. A complete edit sends `/evaluate` after 200 ms, without calling extraction. **Use witness inputs** fills the form without selecting a candidate.

The workbench reuses the refined CS-06 components from #45 for source highlighting, witnesses, candidates, equivalence classes and decision branches. The analysis report shows original verified witnesses separately from proven minima. Equivalence is limited to the reported bounds and observables; `UNKNOWN`, unsupported or absent evidence is not proof of agreement. A question's witness comes from the fresh `/clarify` report, not the initial comparison.

**Start clarification** requests a server question. Answers and **Undo last decision** replay the ordered history; the last accepted history stays visible if a request fails. Eliminated candidates cannot be selected. Editing the requirement or running a new analysis clears decisions, selection, inputs and previous results. Aborted or superseded responses cannot restore them.

## CS-19 opening screen

The workbench opens with the requirement editor, the default checkout demo requirement, the presets and **Analyze requirement** at the top. No live preset has a committed fixture, so before any analysis the page shows the education fixture in a panel titled **Worked example · a different requirement**. The panel quotes that fixture's own requirement and says it is precomputed offline, not a result for the requirement above. Only text that matches a committed fixture exactly is labelled **Verified offline result for this preset**. The panel is loaded on demand (`components/OpeningPreview.tsx`), never calls the backend, and disappears when an analysis returns. It is never shown as a live response: a failed analysis keeps it visible, still labelled, beside the error. After a missing-information response it is hidden, because editing is the next step; **Offline worked examples** still links to it. When an analysis returns, focus moves to the result heading (the solver-witness verdict or **One interpretation found**). The page scrolls, instantly, only if that result block does not fit in the viewport, which is the usual case at 390x844.

**Result states.** Each state is presented differently:

- **Missing information** (`missing_facts`): an amber **A few details are needed** panel (`role="status"`). It lists every backend question verbatim and has an **Edit requirement** button that focuses the editor. It offers no retry, because the same text would stop again, and it never presents missing facts as ambiguities.
- **Provider, timeout and infrastructure failures**: the rose `role="alert"` notice with **Retry analysis**.
- **One interpretation found**: exactly one extracted reading and no pairs to compare. The panel says no competing reading was available and that this does not prove the requirement is unambiguous, complete or correct. Inspecting, evaluating, clarification and export remain available where the backend allows them. The source strip reads "wording behind the reading", with neutral rather than amber underlines, because amber marks ambiguity.
- **No disagreement within the compared domain** (every pair proven equivalent) and **No verified counterexample reported** (unknown or unsupported comparisons) are unchanged.

Live results get readable labels from `prototype/presentation.ts`, derived only from CSL structure and naming conventions: snake_case or camelCase names become words, interpretations are named after their decisions (or numbered when decisions don't distinguish them), `<ISO 4217>_cent` integer units display as currency when the runtime knows the currency has two minor digits, and live booleans display as Yes/No. Committed fixtures keep their authored presentation. Raw CSL names and exact values remain visible in **All witness outputs** (raw `true`/`false` and `code` names), in tooltips, in input help text (`int · 0–12740 USD_cent ($0.00–$127.40)`), in traces, and under **Technical details**. Clarification option buttons show the readable option label, with the raw option ID kept in `data-option` and a tooltip; the raw ID is what the request sends. Typed input labels keep their raw variable IDs.

The live hero is the solver witness, labelled **Solver witness**. **Where the readings split** replays that same witness. **Try concrete inputs** is labelled as independent of it, and **Use witness inputs** only copies its values. In the offline snapshot, the hero shows the selected verified example input, while the explorer is labelled as an independent solver witness that does not follow that input. A **Next** row links to clarification (with undo), sampled impact, your own inputs, and acceptance-test export.

## Integration boundary

`useExploration` drives the existing `createAnalysisClient` against [CS-09](ANALYSIS_API.md) at `VITE_BACKEND_URL`. The default server health check is not a readiness check for analysis. Production ships CS-04 semantic validation and CS-10 clarification; configure CS-08 to start from natural-language text. Structured errors show dependency names, missing facts, or validation issues when present. No provider failure triggers an automatic fixture fallback. Frontend export and download integration is deferred to CS-13.

**Offline fixtures** (`?view=fixtures`) opens the CS-06 snapshot separately, without running analysis. Its generated data comes from committed CSL fixtures/oracles via `scripts/generate_frontend_fixtures.py`. A configured server returning fixture data is independently labelled **Fixture mode (not live)**. The browser integration test routes CS-09 calls to a deterministic, fixture-labelled HTTP adapter; it does not test production extraction or clarification.

## Focused checks

```bash
node --test --test-isolation=none apps/frontend/src/{exploration,prototype,components}/*.test.ts
make typecheck build
npm run smoke -- tests/e2e/exploration.spec.ts tests/e2e/counterexample.spec.ts tests/e2e/judge.spec.ts
```

Further browser coverage: `tests/e2e/health.spec.ts` and `tests/e2e/prototype.spec.ts` (the CS-06 snapshot at `?view=fixtures`). `tests/e2e/counterexample.spec.ts` covers the CS-33 explorer on education and checkout at 1366x768 and 390x844 and saves review screenshots to `test-results/cs-33/`. `tests/e2e/judge.spec.ts` covers, at both viewports, the CS-19 opening screen (default preset, offline/live separation), the keyboard path including **Edit requirement**, missing-information versus provider-failure presentation, the single-interpretation state, long input, and the primary checkout path from analysis through clarification and ZIP export. It runs against the deterministic, fixture-labelled adapter in `tests/e2e/workflow_app.py`, which now also returns one explicit single-reading inventory requirement. It writes screenshots to `CS19_SCREENSHOT_DIR` when set; otherwise they go to `test-results/cs-19/`, which Playwright clears on each run. Component tests render TSX through Vite's SSR loader and `react-dom/server`, so no extra test dependency is needed.

## CS-33 divergence explorer

**Where the readings split** (`DivergenceExplorer`) appears below the hero in both the live workbench and the offline snapshot whenever a divergent pair has a verified witness. It shows the shared input, the outputs of both interpretations, the first difference, and a step navigator over both CS-03 traces. Everything it displays comes from the CS-09 `Comparison` (`pair.counterexample`, `pair.minimization.selected`), the CSL specification and an optional provenance sidecar. It never computes values of its own.

- **Alignment** (`prototype/divergence.ts`) matches steps by expression location, never by position. Shared definitions match by JSON pointer and outputs by name plus relative path. Distinct definitions used at the same structural position (for example `member_discount_additive` and `member_discount_sequential`) are paired by walking both output expressions in parallel and following references. A definition is paired at most once, and only if the other reading never uses it. Steps that only one reading evaluates are kept as one-sided rows, so traces of different lengths stay complete and in their own order.
- **First difference** is the first aligned step, in the dependency cone of an output that differs, where both readings evaluate the same location to different values. If no such step exists, it falls back to the first non-matching step in that cone. The explanation states only facts: matching steps before the split, the two values and operations, the formula at that CSL node, and the ambiguity decisions on which the interpretations differ, together with their evidence quotes. It does not make causal claims beyond the AST structure.
- **Evidence**: decision quotes and any provenance records that target a step through `definition_id` or `interpretation_id` + `output` share one selection with the requirement highlights. `ast_path` targets are not interpreted.
- **Witness switch**: appears only when CS-30 replayed a minimized witness (any outcome except `REPLAY_FAILURE`). It is labelled "Proven minimum" only when `minimality_proven` is true. In the live workbench the hero, the witness select and the explorer share one selection, and a new analysis resets it.
- **Keyboard**: the aligned steps form a listbox (arrow keys, Home, End). The stepper buttons, the step filter ("Steps behind the difference" or "All steps") and the witness switch are native buttons.
- **Fixture data**: `scripts/generate_frontend_fixtures.py` now also writes each example's full CS-09 report (`report`) next to the compact `comparison` summary. Solver timings vary between runs; the witnesses do not.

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

### Confirm and export acceptance tests (CS-13)

Resolve the clarification, then review the remaining candidate and click **Confirm and download ZIP**. Picking a reading to explore or answering the last question never starts a download. If multiple equivalent candidates remain, select one explicitly; equivalence over only a subset of outputs is not enough to export. Editing the requirement or changing clarification cancels pending downloads. The browser sends the normalized specification, confirmed ID and accepted answer history to `POST /export` with `Accept: application/zip`; the server revalidates and replays the decision before returning the archive. If a download fails, resolve any reported blocker or click the confirmation button again to retry.

Missing facts must be supplied in the requirement and analyzed again. Provider errors do not trigger a fallback. **Offline fixtures** is a separate, deliberately selected static view, not a live result. See the [CS-13 workflow checks](TESTING.md#cs-13-browser-workflow) for the explicitly labelled deterministic browser mode and live smoke command.
