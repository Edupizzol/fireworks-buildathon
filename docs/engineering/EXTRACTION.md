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

A provider override must support Fireworks-style `response_format: json_schema`,
including in-document recursive references and typed maps. There is no plain
text, JSON-only, or fixture fallback. Keys and requirements go only to the
configured HTTPS provider; send requirements you are allowed to disclose to it.
Without the key or model ID, `/analyze` returns 503. CS-04 is still installed for
submitted CSL. The [test-only fixture app](ANALYSIS_API.md#reproduce-locally-no-credentials)
keeps its separate exact-document allowlist; client input cannot select it.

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
Record only observed sanitized results. The CS-08 implementation session did
not have runtime inference credentials, so live acceptance evidence is pending.
