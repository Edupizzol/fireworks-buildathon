# CS-11 nonvisual handoff for Heitor

Import `useExploration` from `apps/frontend/src/exploration/useExploration.ts`. It returns `{ state, actions }`. Keep options stable; use `actions.setText(text)` for edits and presets, then `actions.analyze()` to submit the exact text. The default requests witness minimization; pass `false` to skip it. Any text change clears analysis, inputs, selection and clarification, and aborts old work. CS-06 provides static visual components under `apps/frontend/src/components/`; live API wiring remains CS-11.

- **Candidates and inputs:** Read `state.analysis.result.specification` when ready. Derive controls from `inputs` and `domains`. Use `selectCandidate(id | null)` and `setInput(name, string | boolean | undefined)` (`undefined` clears the field). Use text drafts for numeric controls, not `valueAsNumber`. `state.inputs` exposes field issues or exact wire values. Valid, complete edits debounce 200 ms by default before `/evaluate`; selection and `loadInputs(witness.inputs)` evaluate immediately if a candidate is explicitly selected. `formatInput(declaration, value)` renders ticks exactly. Evaluation includes every output and its trace.
- **Clarification:** `startClarification()` requests the first question, `answer(optionId)` submits the offered option, and `undo()` replays history minus its last answer. Render the last server-accepted history, viable IDs and question from `state.acceptedClarification`; `state.clarification` tracks the current request. Disable answer/undo while clarification is loading. Elimination clears selection without choosing a replacement, even if one candidate remains.
- **Evidence and states:** Keep the analysis comparison and the fresh clarification comparison separate; the latter may omit minimization. Render original `counterexample` and `minimization.selected` separately. Only use the latter when minimality is proven. Classes are bounded by the report's domains/observables; separate classes do not prove divergence and equivalence does not imply intent resolution. `source_evidence` spans use Unicode code points (e.g. slice `Array.from(source)`, not the UTF-16 string). Provenance is preserved alongside the spec.
- **Errors and fixtures:** Each request has `idle`, `loading`, `ready` and `error` states. Call `retry('analysis' | 'evaluation' | 'clarification')` on a failed request. Keep pair `UNKNOWN` and `timed_out` distinct from transport/request errors; show server `missing_facts`, `issues` and unavailable `dependency` when present. Use `modeLabel` from `api.ts` for the server's mode, including **Fixture mode (not live)**, and surface `limitations`. There is no automatic fixture fallback.

`createAnalysisClient` in `api.ts` exposes all typed [CS-09 routes](ANALYSIS_API.md) with optional `AbortSignal`, using `VITE_BACKEND_URL` by default. Tests or an explicit fixture server may inject a client; production analysis still needs extraction and semantic-validation adapters, and clarification needs CS-10. Inspect/compare are available directly; export is typed only, with no download integration.

Focused checks: `node --test --test-isolation=none apps/frontend/src/exploration/*.test.ts` and `make typecheck build`. Browser coverage lives in `tests/e2e/health.spec.ts` and `tests/e2e/prototype.spec.ts`.

## CS-06 visual prototype components

The static CS-06 workbench lives in `apps/frontend/src/components/`. Components accept typed CSL v1 and CS-09 shapes and do not import fixture data or call the analysis client. Domain wording and optional display-unit metadata live in `apps/frontend/src/fixtures/staticExamples.json`, generated from the committed CSL fixtures and oracles by `scripts/generate_frontend_fixtures.py` (CS-03 replay plus CS-05/CS-29/CS-30 comparison and minimization).

| Component | Props and CS-11 mapping |
| --- | --- |
| `RequirementText` | `source`, `source_evidence`, `ambiguities`; optional `selectedEvidenceId`/`onSelectEvidence` and `presentation`. Spans use Unicode code points. |
| `InterpretationCards` | `specification`, `selectedId`, `onSelect` (wire to `actions.selectCandidate`); optional `comparison`, `viableIds` from `state.acceptedClarification`, `presentation`. |
| `BranchExplorer` | `specification`, `selectedId`, `onSelect`; optional `comparison`, `presentation`. |
| `CounterexamplePanel` | `specification`, `inputs`, `evaluations`, `differingObservables`, `observables`; optional `minimized`, `equivalentScope`, case controls, `presentation`, `disagreementSummary`. Renders the hero comparison: question, readable inputs, one outcome per interpretation, verdict and case switcher. |
| `ObservableResults` | `specification`, `evaluations` (one or more, e.g. `state.evaluation.result.evaluation` or a witness pair), `selectedId`, `onSelect`, `observables`; optional `presentation`. One table of every output (compared first) by interpretation; raw values stay in cell titles. |
| `ExecutionTrace` | `specification`, `interpretation`, `evaluation`; optional `caseLabel`, `loading`. |
| `ComparisonPanel` | `specification`, `comparison` (adapt with `toComparisonView(state.analysis.result.comparison)`), optional `scopeOptions`, `selectedId`, `onSelectInterpretation`, `stateSamples`, `presentation` (readable interpretation names). Keep fresh clarification comparisons separate. |
| `EvidencePanel` | `specification`; optional `selectedEvidenceId`, `onSelectEvidence`, `onSelectInterpretation`, `presentation`. |
| `AssumptionsPanel` | `assumptions`; optional `limitations` from CS-09 and fixture/oracle `notes`. |

`toComparisonView` in `apps/frontend/src/prototype/comparison.ts` adapts the full CS-09 `Comparison` to the compact workbench view. `formatDisplayValue` and `displayUnit` apply optional `presentation.unitDisplay` metadata without hardcoding units in components. Static mode is labelled in the header, example bar, footer and state samples; live CS-11 wiring should pass `modeLabel(...)` and server `limitations` instead of the static labels. `useBackendHealth` keeps the existing CS-07 health smoke behavior.

### Presentation metadata and layout

The page leads with the disagreement: requirement and detected ambiguities, then the verified input and one outcome per interpretation. Interpretation cards follow. Traces, solver evidence, equivalence classes, decision branches, source evidence and assumptions/oracle notes sit in collapsed native `<details>` sections (`Disclosure`). Icons are inline SVG (`Icon`), always paired with text.

All optional `presentation` fields are display-only and never inferred from field names: `inputLabels`/`outputLabels` (readable field names), `booleanLabels` keyed `inputs.<name>` or `outputs.<name>` (e.g. Pass/Fail with an optional tone), and `counterexample.question`/`counterexample.reasoning` (canonical case only). Without them components fall back to raw CSL names and `true`/`false`. The example tabs deliberately have no transition on the selected state, so the highlight can never lag the panel content (`tests/e2e/prototype.spec.ts` asserts this).
