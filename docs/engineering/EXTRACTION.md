# CS-08 live extraction

Export these **server-side** variables before `make backend`. `.env.example` is a
reference, not sourced automatically. Use an inference credential issued for
this runtime, never a Nexus coding-agent credential or a `VITE_` variable. Do
not commit a key or put it in a command-line argument, logs, or evidence.

| Variable | Value |
| --- | --- |
| `COUNTERSPEC_INFERENCE_API_KEY` | Dedicated runtime inference key (required). |
| `COUNTERSPEC_INFERENCE_MODEL` | Model ID available to your inference account, with recursive JSON Schema structured output support (required). |
| `COUNTERSPEC_INFERENCE_BASE_URL` | Optional HTTPS Chat Completions base URL; default `https://api.fireworks.ai/inference/v1`. The adapter appends `/chat/completions`. |
| `COUNTERSPEC_INFERENCE_REASONING_EFFORT` | Optional provider reasoning effort (`none`, `minimal`, `low`, `medium`, `high`, `xhigh`, or `max`). For Fireworks reasoning models, `none` keeps extraction within the 20-second call budget; `low`/`high` may require a provider-specific budget. |
| `COUNTERSPEC_INFERENCE_SEED` | Optional integer seed (0–2147483647) forwarded to the provider for reproducible sampling. |

A provider override must support Fireworks-style `response_format: json_schema`,
including in-document recursive references and typed maps. There is no plain
text, JSON-only, or fixture fallback. Keys and requirements go only to the
configured HTTPS provider; send requirements you are allowed to disclose to it.
Without the key or model ID, `/analyze` returns 503. CS-04 is still installed for
submitted CSL. The [test-only fixture app](ANALYSIS_API.md#reproduce-locally-no-credentials)
keeps its separate exact-document allowlist; client input cannot select it.

The provider-facing schema groups the 26 CSL AST operators by required-field
shape into one recursive 10-way `CslExpr` union (about 11.5 KB compact JSON)
instead of repeating a 26-way recursive `oneOf` at every operand (about 45 KB,
which Fireworks-compatible structured-output compilers can reject as an
expansion limit). Each branch keeps its operator enum, required fields, and
closed object shape. The schema is sent once in `response_format`, not duplicated
in the system prompt. Per-operator field associations, exact AST validation, type
and scale compatibility, grounding, and CS-04 semantic checks remain authoritative
on the server before any CSL reaches the engine.

## Validation and limits

- CS-08 derives the inference schema from CS-01, keeping the CSL AST and bounded
  candidate set. It computes Unicode span offsets on the server from unique
  verbatim quotes and inserts the original text rather than trusting a model
  echo. CS-01 validates the whole document and CS-04 verifies types and supplied
  provenance, including named numeric literals. Only validated CSL data reaches
  CS-09, which revalidates it before calling the solver.
- CS-02 distinguishes competing readings from explicit rules, unsupported rules
  and missing facts. The prompt forbids filling in missing facts. The adapter
  enforces evidence, source-only assumptions, CS-02 ambiguity categories and
  option coverage. No tools or executable model code are accepted. The user's
  text stays in a separate JSON message; repair does not interpolate previous
  model output or untrusted diagnostics into system instructions.
- `/analyze` with inference configured has a 45-second total budget and a
  20-second wall-clock cap per inference call (including reads). Invalid or
  truncated model output can trigger one fresh structured repair within that
  budget; provider transport errors, timeouts and valid missing/unsupported
  classifications do not retry. Public failures omit provider response bodies.
- Grounding checks reject invented quotes and invalid supported numeric claims;
  they cannot prove that an LLM understood natural-language intent, recognized
  all missing parameters, or found every plausible interpretation. Inspect the
  evidence and candidate behavior before relying on the extracted specification.

## Focused tests

```bash
uv run --locked --package counterspec-backend pytest -q \
  apps/backend/tests/extraction apps/backend/tests/integration/test_analysis.py \
  apps/backend/tests/test_health.py
```

## Optional live verification (not run by default)

In a private terminal, set your model ID, read a dedicated inference key without
echoing it, and run the two synthetic, non-fixture prompts through the production
application factory. Replace `YOUR_MODEL_ID` with an accessible compatible model.
Bash example:

```bash
export COUNTERSPEC_INFERENCE_MODEL='YOUR_MODEL_ID'
read -rs -p 'Runtime inference key: ' COUNTERSPEC_INFERENCE_API_KEY; printf '\n'
export COUNTERSPEC_INFERENCE_API_KEY
# Optional: export COUNTERSPEC_INFERENCE_BASE_URL='https://your-provider.example/v1'
COUNTERSPEC_LIVE_SMOKE=1 uv run --locked --package counterspec-backend pytest -q -s \
  apps/backend/tests/extraction/test_live_provider.py
unset COUNTERSPEC_INFERENCE_API_KEY
```

A successful run prints one sanitized line per domain (live CSL accepted,
number of grounded spans, and boundary behavior verified), plus `2 passed`.
Record only observed sanitized results.

### Live verification evidence (2026-12-19)

- Model: `accounts/fireworks/models/deepseek-v4p1-flash`; `temperature=0`,
  `COUNTERSPEC_INFERENCE_REASONING_EFFORT=none`, `COUNTERSPEC_INFERENCE_SEED=0`.
- Command: `COUNTERSPEC_LIVE_SMOKE=1 uv run --locked --package counterspec-backend pytest -q -s apps/backend/tests/extraction/test_live_provider.py`.
- Observed (repeated twice): checkout and education both returned live CSL v1
  with grounded spans and verified boundary outputs; `2 passed` in 8.27 s and
  12.01 s. Raw completions and credentials were not printed or stored.
- Limitation: the live run uses the provider's non-reasoning mode for latency
  and reproducibility. Other models or reasoning modes may need different
  timeouts or settings; the server still enforces the same strict validation and
  fail-closed behavior.

## Brazilian Portuguese opt-in (CS-26)

The production `/analyze` endpoint accepts an optional `language` field (`"en"` default or `"pt-BR"`). The workbench exposes the same opt-in as **Português (experimental)**; English behavior is unchanged.

- `pt-BR` uses a Portuguese-specific extraction prompt that preserves verbatim Portuguese evidence quotes and original Unicode offsets.
- A deterministic preflight normalizes Brazilian decimal commas and thousands dots to canonical decimal strings before inference. Ambiguous separators (for example `1,234`, `1.234`, or mixed US-style `1,234.56`) are rejected with HTTP 422 `invalid_request` without calling the provider.
- Mixed currencies (for example `R$` and `US$` in the same requirement) are rejected with HTTP 422 `invalid_request`; no currency conversion is performed. A single currency/unit is passed through explicitly (`BRL_cent` for `R$` amounts, `USD_cent` for `US$` amounts, or the stated unit for other quantities).
- The prompt requires exact integer ticks without floating point (for example `8,4` at scale 1 is `84`; `1.234,56` at scale 2 is `123456`).

Live paired evaluation (2026-12-19): six Portuguese/English pairs across checkout, education, and delivery were run with the local Fireworks configuration. Both languages achieved 6/6 interpretation-set matches, 6/6 status and ambiguity-label agreement, and exact source-span preservation on all five successful extractions per language; the missing-fact pair correctly abstained in both languages. No mismatches were observed. The result is recorded in [`evaluation/results/cs26_pt_br.json`](../../evaluation/results/cs26_pt_br.json) and documented in [EVALUATION.md](EVALUATION.md#cs-26-brazilian-portuguese-paired-evaluation). The opt-in remains explicit because the paired set is small and does not establish general Portuguese quality.
