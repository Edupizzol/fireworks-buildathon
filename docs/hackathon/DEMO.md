# Demo Plan

> Status: script and technical rehearsals completed on 2026-12-19. Final human narration and recording remain with the submitting builder.

## Format and rules

- The official submission guide asks for a human-narrated video explaining the problem, showing a real input and result, and describing one specific Nexus-assisted development task. It recommends aiming for **4 minutes**, with recording stopping at **5 minutes**.
- The human builder must speak; AI-generated voiceovers or videos are not eligible. Keep the short **60–90 second cut** below as the primary cut requested by issue #22, with a **45–60 second fallback**. The [4-minute outline](#four-minute-extended-outline) extends the same material to the official guide.
- Record only the working application and sanitized terminal output. Never show API keys, `.env` files, raw provider diagnostics, private dashboard captures, or account identifiers.
- If the provider fails during recording, show the failure and clearly label the following deterministic sequence as **“Verified replay — not live”**. Never present replay as live inference.

## Opening hook (0:00–0:15)

**Narration:** “This is the same requirement, the same cart, and the same price. One implementation gives free delivery; the other does not. CounterSpec finds that disagreement, asks one question, and exports a test that proves it.”

**Screen:** the CounterSpec workbench with the requirement field visible.

## Primary 60–90 second cut

### 1. The disputed cart (0:15–0:35)

**Action:** the workbench opens with this requirement already loaded as the default **Free-delivery cutoff** preset (or paste it), then select **Analyze requirement**:

```text
The basket total `subtotal` is an integer number of USD cents from 0 to 12740 inclusive. Return the Boolean `free_delivery` for baskets over 4375 USD cents; the checkout policy does not say whether exactly 4375 also qualifies.
```

**Show:** the live badge, the highlighted ambiguity, and the verified witness at **Subtotal $43.75**. Before analysis, the panel below the editor is a separately labelled offline worked example for a different requirement; do not describe it as the checkout result. Point to the two outcomes: **Inclusive → Yes** and **Strict → No**.

**Narration:** “At forty-three dollars and seventy-five cents, one reading includes the boundary and gives free delivery. The other excludes it. The solver found this exact input and replayed both readings.”

### 2. Clarify intent (0:35–0:55)

**Action:** select **Start clarification**, then choose the reading where exactly $43.75 **does not** receive free delivery (the strict/exclusive reading). Show that the clarification is resolved and that export was blocked before the answer.

**Narration:** “The policy never says whether equality qualifies. CounterSpec does not guess: it asks, records the answer, and keeps the decision reversible.”

### 3. Export and prove the failure (0:55–1:15)

**Action:** select **Confirm and download ZIP**. In a sanitized terminal, run the exported acceptance suite against a correct implementation and a wrong implementation:

```bash
uv run --locked --package counterspec-backend python tests/e2e/verify_workflow_zip.py \
  checkout /path/to/counterspec-acceptance.zip <confirmed-interpretation-id>
```

**Show:** the output line `checkout: exported pytest correct=pass wrong=fail (witness)`.

**Narration:** “The downloaded Pytest suite passes on the corrected implementation and fails on the wrong one at the exact witness. That is the acceptance test, not a screenshot of a result.”

### 4. Nexus contribution and close (1:15–1:30)

**Show:** the public-safe CS-01 entry in [NEXUS_USAGE.md](NEXUS_USAGE.md) or a sanitized slide with the same facts.

**Narration:** “The CSL v1 contract was implemented in a Nexus-assisted session. The verified telemetry records 66 requests across DeepSeek V4.1 Flash Ultra-fast and GPT-6.2 Sol, with an estimated session cost of eighteen cents—an estimate, not an invoice. CounterSpec keeps the language-understanding step separate from the symbolic proof and the concrete replay.”

**Close:** “Same requirement, same input, different outcomes—and a test that shows exactly where they diverge.”

## 45–60 second fallback

Use the same checkout requirement, but switch to deterministic replay if the live provider is unavailable.

1. **0:00–0:10:** show the workbench and state the problem.
2. **0:10–0:25:** load the checkout requirement, show the two outcomes at **$43.75**.
3. **0:25–0:40:** start clarification, choose the strict reading, and show export becomes enabled.
4. **0:40–0:60:** download the ZIP, run `verify_workflow_zip.py`, show `correct=pass wrong=fail (witness)`, and close with the one-sentence Nexus contribution.

**Required on-screen label for fallback:** `Verified replay — not live` (the application itself also shows `Fixture mode (not live)` when deterministic mode is active).

## Provider-failure rehearsal path

Run the deterministic workflow so the failure and missing-fact controls are exercised without a provider:

```bash
npm run smoke -- workflow.spec.ts
```

If a live recording hits a provider error, keep the error visible for one or two seconds (never show provider response bodies), then say: “The provider failed. I am switching to the verified deterministic replay; this is not live inference.” Continue with the fallback sequence.

## Four-minute extended outline

Use this when recording to the official guide’s 4-minute recommendation:

- **0:00–0:30 — Hook:** the disputed $43.75 cart and the two outcomes.
- **0:30–1:15 — Problem:** ambiguous natural-language policy, silent implementation divergence, and why a screenshot or a prompt-only answer is insufficient.
- **1:15–2:45 — Live product demo:** checkout analysis, witness, clarification, ZIP export, and failing/passing Pytest; then briefly show the grade-rounding example or the sampled-impact panel.
- **2:45–3:30 — How CounterSpec works:** grounded extraction → CSL v1 → Z3 comparison → independent concrete replay → clarification → exported acceptance test. Mention the explicit boundary: language understanding is separate from the symbolic proof.
- **3:30–4:00 — Nexus contribution, measured evidence, and limitations:** verified CS-01 Nexus telemetry, the CS-16 benchmark caveat (CounterSpec had 10/30 provider errors/timeouts in the fixed run), and the fact that CSL v1 is intentionally bounded. Include: “My favorite feature about Fireworks Nexus is…” if following the submission guide.

## Rehearsal evidence

Observed on 2026-12-19 with the local runtime configuration (`accounts/fireworks/models/deepseek-v4p1-flash`, `temperature=0`, `COUNTERSPEC_INFERENCE_REASONING_EFFORT=none`, `COUNTERSPEC_INFERENCE_SEED=0`):

| Rehearsal | Command | Observed result |
| --- | --- | --- |
| Live checkout + grade | `COUNTERSPEC_WORKFLOW_LIVE=1 npm run smoke -- workflow.spec.ts` | checkout `live analysis=5100 ms, full workflow=9066 ms`; grade `live analysis=3944 ms, full workflow=7220 ms`; both `exported pytest correct=pass wrong=fail (witness)`; 2 passed, 1 skipped (23.4 s). |
| Deterministic + provider failure | `npm run smoke -- workflow.spec.ts` | checkout 5.4 s, grade 4.1 s, missing-fact/provider-failure control 821 ms; 3 passed (15.9 s). |
| Sanitized screen capture | `CS19_SCREENSHOT_DIR=/tmp/counterspec-demo-screens npm run smoke -- judge.spec.ts` | 6 passed (19.5 s); screenshots were written outside the repository and show the fixture-mode label. Do not commit raw captures. |

The live rehearsal and the deterministic rehearsal both used the same checkout prompt and produced the same witness boundary. No credentials, raw completions, or private provider diagnostics were printed or stored.

## Human recording checklist

1. Load the runtime environment in a private terminal without echoing it:
   ```bash
   set -a; . ~/.config/counterspec/runtime.env; set +a
   ```
2. Start the backend and frontend in separate terminals with `make backend` and `make frontend`, then open `http://127.0.0.1:5173`.
3. Confirm the default **Free-delivery cutoff** preset holds the checkout requirement above, analyze it, and confirm the badge reads **Live**.
4. Follow the 60–90 second sequence (or the 4-minute outline) with your own voice. Do not use an AI voiceover.
5. For the exported test, keep the terminal scrolled so only the `verify_workflow_zip.py` command and the sanitized `correct=pass wrong=fail` line are visible.
6. If the live provider fails, show the failure, label the next sequence **Verified replay — not live**, and continue with the fallback.
7. Record a backup of the 45–60 second fallback and keep the raw file private. Deliver both recordings and this script to the submitting builder privately; do not upload them to GitHub.

## Eduardo verification checklist

- [ ] Script matches the current working build and the checkout witness at $43.75.
- [ ] The video shows a real input and real result; any replay footage is visibly and verbally labelled.
- [ ] The Nexus statement matches the verified entry in [NEXUS_USAGE.md](NEXUS_USAGE.md) and does not overclaim savings or productivity.
- [ ] No credentials, account identifiers, private dashboard captures, or raw provider diagnostics appear on screen.
- [ ] Duration fits the chosen cut and the official recording limit; the backup recording is delivered privately.
