# AI Assistance Disclosure

Team HackatonBug uses AI coding assistants transparently during the Fireworks Ultra-fast Buildathon 2026. All AI-assisted work is reviewed and verified by human contributors before acceptance.

## Disclosure Principles

- Record actual AI tool usage accurately by task and scope.
- Distinguish clearly between standard AI coding assistants and Nexus-powered workflows.
- Do not claim Nexus was used for tasks where it was not used.
- Keep all disclosures public-safe (no credentials, private tokens, or account identifiers).
- Verify Nexus usage through external telemetry; do not infer it from a coding agent's self-identification.
- Label estimated session costs as estimates, not actual charges or invoices.

## Recorded AI Contributions

| Scope | Assistant / Tool | Nexus Used | Summary of Actual Contribution | Human Oversight |
| --- | --- | --- | --- | --- |
| Repository initialization | Gemini | No | Created initial repository directory structure, documentation templates, multi-agent instruction files (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`), GitHub issue and PR templates, repository hygiene CI workflow, and GitHub labels. | Specification provided and execution verified by `Edupizzol`. |
| CS-01 CSL v1 contract | Codex (AI coding assistant) via Nexus Auto | Yes | Implemented the versioned Pydantic v2 CSL v1 models, strict JSON validation, structured error taxonomy, deterministic JSON Schema generation, valid/invalid fixtures, oracles, tests, and contract documentation. Verified Nexus telemetry is recorded in [NEXUS_USAGE.md](NEXUS_USAGE.md): 66 requests across DeepSeek V4.1 Flash Ultra-fast (62) and GPT-6.2 Sol (4), 217,196 input tokens, 145,306 output tokens, and 7,840,599 cached tokens read; estimated session cost $0.1816 (not an actual charge). Individual model responsibilities were not attributed. | Pending human review and verification by `Edupizzol`; automated test results are recorded in the CS-01 delivery report. |

> Correction (2026-12-17): The initial CS-01 row stated that Nexus was not used. External Nexus CLI telemetry subsequently verified Nexus Auto routing through Fireworks for the original CS-01 session associated with commit `e04990b` (measurements correspond to the session snapshot before this documentation-only follow-up). The row and [NEXUS_USAGE.md](NEXUS_USAGE.md) have been corrected. Future Nexus usage must be verified through external telemetry rather than inferred from the coding agent's self-identification.

## Ongoing Log

Add new rows to the table above (or append task entries below) as development progresses.

- **CS-01 contract hardening:** Codex assisted with the review fixes, regression tests, and contract documentation. Nexus routing for this follow-up has not been independently verified; the original session snapshot is unchanged.
- **CS-07 builds and application CI:** Codex CLI assisted with the FastAPI and React/Vite foundations, locked workspaces, local commands, tests, CI, and developer documentation. The technical lead reports launching the session with Fireworks Nexus Auto configured; actual routing and usage are pending external verification by the lead. No productivity or cost measurement is claimed.
- **CS-03 reference interpreter:** Codex inspected the merged contracts and issue, implemented the concrete evaluator and traces, added oracle and adversarial tests, and ran repository verification. Session routing and token figures are pending external telemetry verification by the technical lead; human review is pending.
- **CS-05 symbolic solver:** Codex read live issue #5 and the merged CSL/CS-03 implementation, implemented the independent Z3 encoding and replay checks, added fixture and adversarial tests, and ran repository checks. Human review and external Nexus telemetry verification are pending; no routing, token totals, cost or productivity figures are asserted.
- **CS-29 equivalence classes:** Codex verified issue dependencies, implemented scoped comparison evidence and Union-Find grouping, wrote fixture and regression tests, and ran local checks. Human review and external Nexus telemetry verification are pending; no routing, token, cost or productivity figures are asserted.
- **CS-30 counterexample minimization:** Codex read issue #30 and the existing CSL, interpreter, solver and grouping code, implemented bounded witness optimization and proof/replay handling, added exhaustive and fixture tests, and ran local verification. Human review and external Nexus telemetry verification are pending; no routing, token, cost or productivity figures are asserted.
- **CS-09 independent API infrastructure:** Codex read issue #9 and the dependency issues, wired the stateless FastAPI routes and existing engines behind explicit adapter interfaces, wrote fixture integration tests and handoff docs, and ran local verification. Human review and external Nexus telemetry verification are pending; no routing, usage, cost or productivity figures are asserted.
- **CS-11 nonvisual exploration:** Codex read issue #11 and the CS-09 contracts, implemented the typed frontend client, exploration state and exact CSL input handling, and added focused tests and a handoff guide. Human review and external Nexus telemetry verification are pending; no routing, usage, cost or productivity figures are asserted.
- **CS-02 ambiguity taxonomy:** Codex drafted the annotation guide, worked development examples and split checks, and compared the annotations against the CS-01 fixtures. Human review and external Nexus telemetry verification are pending.
- **CS-04 semantic validation:** Codex implemented static CSL checks, evidence/provenance validation, deterministic graph construction, and the CS-09 adapter handoff; added targeted tests and documentation. Human review and external Nexus telemetry verification are pending.
- **CS-06 static interpretation prototype:** Codex CLI read issue #6, the CSL fixtures/oracles and the CS-11 frontend guide; implemented the static React/Vite workbench components, generated verified example data from the CS-03/CS-05 solver stack, added frontend smoke tests, captured verification screenshots, and ran typecheck, build and focused smoke checks. Session routing and token figures are pending external telemetry verification; no Nexus usage, token counts, cost or productivity figures are asserted. Human review is pending.
- **CS-06 UI/UX refinement:** Claude Code (Claude Opus 5.5) used the Impeccable design skill (outside Nexus) to restructure the static prototype's visual hierarchy: disagreement-first hero, progressive disclosure of technical panels, readable labels from explicit fixture presentation metadata, a fix for the example-tab highlight lagging behind content (CSS transition), and updated unit and Playwright tests and screenshots. It ran frontend typecheck, build, unit tests and the Playwright smoke suite locally. Nexus was not used for this session; no token, cost or productivity figures are asserted. Human review is pending.
- **CS-11 workbench integration:** Codex reused the CS-06 prototype and visual refinement (#45), wired the existing CS-09 client/state to the interface, and added deterministic browser coverage. Human review and external Nexus telemetry verification are pending; no routing, usage, cost or productivity figures are asserted.
- **CS-11 merge with CS-06 (#45):** Claude Code (Claude Opus 5.5), used outside Nexus, resolved the merge conflicts between the CS-11 branch and `main`. It kept the CS-11 integration together with the merged CS-06 visual work, reconciled the frontend guide and these disclosures, ran frontend typecheck, build and focused unit tests, and fixed a mobile header overflow caught by the Playwright smoke suite, which then passed locally. No token, cost or productivity figures are asserted. Human review is pending.
