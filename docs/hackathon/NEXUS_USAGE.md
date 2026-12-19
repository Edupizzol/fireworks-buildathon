# Nexus Usage Log

This document records public-safe evidence of Nexus usage by each contributor during the Fireworks Ultra-fast Buildathon 2026.

## Public Safety Rules

Never include any of the following in this document or anywhere in the repository:

- Sensitive dashboard screenshots
- API keys, tokens, or credentials
- Private prompts containing sensitive data
- Account identifiers or personal contact information
- Account billing details, payment methods, invoices, or actual charges (public-safe aggregate telemetry estimates must be clearly labeled as estimates)

## Usage Entries

### CS-01 CSL v1 contract implementation

- **Contributor:** `Edupizzol`
- **Development Task:** CS-01 — define the CSL v1 contract, typed AST, validation, JSON Schemas, fixtures, tests, and documentation.
- **Coding Agent Used:** Codex (AI coding assistant) with Nexus Auto routing.
- **Nexus Configuration:** Provider: Fireworks; Routing: Nexus Auto; Session label: `Implement CS-01 for CounterSpec`. Verified model families: DeepSeek V4.1 Flash Ultra-fast (62 requests) and GPT-6.2 Sol (4 requests). The telemetry records request counts by model family and does not establish specific responsibilities for either model.
- **Relevant Issues or Commits:** CS-01 (#1); commit `e04990b`.
- **Measured Improvements:** Verified session telemetry for the original CS-01 session snapshot: 66 total requests; 217,196 input tokens; 145,306 output tokens; 7,840,599 cached tokens read. Estimated session cost: $0.1816 (telemetry estimate only; not an actual charge or invoice). No causal productivity improvement was measured.
- **Limitations:** Telemetry corresponds to the original CS-01 session snapshot before this documentation-only follow-up. Future Nexus usage must be verified through external Nexus telemetry rather than inferred from the coding agent's self-identification. Private evidence, credentials, account identifiers, and billing details remain outside the repository.

### CS-07 application builds and CI

- **Contributor:** `Edupizzol`
- **Development Task:** CS-07 (#7) — scaffold the runnable applications and verify locked builds and tests locally.
- **Coding Agent Used:** Codex CLI.
- **Nexus Configuration:** Fireworks Nexus Auto, as reported by the technical lead who launched the session. Actual usage and routing are pending external telemetry verification.
- **Measured Improvements:** Not measured.
- **Limitations:** No routing, model distribution, token count, or cost is inferred. Private telemetry stays outside the repository.

### CS-03 reference interpreter (verification pending)

- **Contributor:** `Edupizzol`
- **Development Task:** CS-03 (#3) — implement, document, and test independent CSL v1 concrete replay.
- **Coding Agent Used:** Codex (AI coding assistant).
- **Nexus Configuration:** Session routing and token figures are pending external telemetry verification by the technical lead. No Nexus usage is asserted from the assistant's identity or configuration.
- **Measured Improvements:** Not measured.

### Entry Template

```markdown
### <Short Task Title>

- **Contributor:** <GitHub handle or name>
- **Development Task:** <Brief description of the engineering task>
- **Coding Agent Used:** <Agent name and interface>
- **Nexus Configuration:** <Public-safe summary of model/routing/tool configuration>
- **Relevant Issues or Commits:** <#issue, PR, or commit hashes>
- **Measured Improvements:** <Observed, factual improvements; state if not quantitatively measured>
- **Limitations:** <Issues, workarounds, or constraints encountered>
```

### CS-29 equivalence classes (verification pending)

- **Development Task:** CS-29 (#29) — scope-bound comparison evidence and Union-Find grouping.
- **Coding Agent Used:** Codex (AI coding assistant).
- **Nexus Configuration:** Routing and usage are pending external telemetry verification. No Nexus usage, token counts, cost or productivity figures are asserted.

### CS-09 stateless analysis API infrastructure (verification pending)

- **Development Task:** CS-09 (#9) independent API infrastructure, engine orchestration, and integration testing.
- **Nexus Configuration:** Routing and usage pending external telemetry verification. No telemetry measurements are asserted.

### CS-06 static interpretation prototype (verification pending)

- **Contributor:** `Edupizzol`
- **Development Task:** CS-06 (#6) — static React + TypeScript workbench prototype over verified CSL fixture data.
- **Coding Agent Used:** Codex (AI coding assistant).
- **Nexus Configuration:** Session routing and token figures are pending external telemetry verification. No Nexus usage, token counts, cost or productivity figures are asserted.
- **Relevant Issues or Commits:** CS-06 (#6); local feature branch `feat/6-interpretation-prototype`.
- **Measured Improvements:** Not measured.
- **Limitations:** Static fixture snapshot only; live extraction and analysis API wiring remain CS-11.
