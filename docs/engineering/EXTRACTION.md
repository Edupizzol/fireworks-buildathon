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

## Live reliability correction (2026-12-20)

`cs08-live-v3` uses the existing bounded grouped CSL language. Its provider-schema
help text and extraction instructions now distinguish integer minor units, decimal
ticks, exact ratios and arithmetic operator fields. In particular, a threshold or
fee link must select the cited numeric literal, not a comparison, conditional, or
computed balance. `HALF_UP`, `round` steps in ticks, and `div_const` target scales
are unchanged. Exact money evidence can validate either supported major or minor
units where the magnitude agrees; types and units must still match inside the AST.
No conversion is done in execution. The UI still formats integer `_cent` values
as currency and shows major-unit decimals as plain scaled values with their unit.

The extractor deliberately retains the gate requiring a verified `threshold` or
`rate` root link for **every named non-boolean numeric literal**. Neither names,
values, nor reuse through references can prove that a literal is structural in all
contexts. Generate justified arithmetic identities inline, and cite business
constants even when their value is zero. This is not proof of all facts in a
program: inline literals, bounds, and source-to-program intent still require review.

The prompt separates missing facts from competing readings of known rules and
requires coverage across feasible candidate combinations. Live extraction no longer
adds broader CS-31 AST rewrites: a nested conditional or a matching word in a
quote can change an explicitly stated rule. It retains only the existing boundary
supplement for a single comparator and no provider ambiguities, with the existing
strict-wording guard. The standalone transformation API still defaults to all
rules. All candidates remain subject to `/analyze` semantic validation.
The solver can verify disagreement or equivalence, not whether all readings were
recovered or whether a reading reflects author intent.

Invalid drafts get at most one fresh structured repair with a fixed stage code and
server-authored instructions. The original requirement is retained, and repair is
told to preserve defensible readings; prior drafts, model identifiers, paths and
exception text are not sent back. Internal `counterspec_backend.extraction` logs
report the prompt version, stage, category, optional stable CSL issue code, elapsed
milliseconds, attempt/repair/retry state, completion status, and whether the attempt
was final. Successful/abstention attempts log at INFO and rejected attempts at
WARNING. The public HTTP error envelope, deadlines, token and payload limits,
and provider and concurrency budgets did not change.

### Current verification and release gate

Isolated `/analyze` calls used the deployment's Python/dependencies and runtime
configuration with source overlaid from the worktree. The serving Docker process
was not changed. Model: `accounts/fireworks/models/deepseek-v4p1-flash`,
`temperature=0`, `reasoning_effort=none`, `seed=0`, 8,192 tokens, 20 s per
call and 45 s per analysis. A shared locked counter reserved two calls before
each analysis. Fifteen calls were used; the final single slot could not safely
fund another initial-plus-repair analysis.

| Build under test | Synthetic case | HTTP / elapsed | Calls | Observation |
| --- | --- | --- | ---: | --- |
| v2 prompt on diagnostic overlay | Education smoke | 200 / total not captured | 1 | Accepted (2,907 ms attempt); boundary-report helper failed after the request. |
| v3 development probe 1 | Unseen checkout | 502 / 18,884 ms | 2 | Numeric provenance, then provenance target. No candidates. |
| v3 development probe 1 | Checkout smoke | 200 / 5,064 ms | 2 | Target rejection then accepted. One explicit candidate; 4,785 → false, 4,786 → true. |
| v3 development probe 1 | Education smoke | 200 / 5,862 ms | 2 | Numeric provenance rejection then accepted. One explicit candidate; 834 → false, 835 → true. |
| v3 development probe 1 | Primary demo | 200 / total not captured | 2 | Target rejection then accepted (3,126 and 4,935 ms attempts); witness-report helper failed after the request. |
| v3 development probe 2 | Unseen checkout | 502 / 17,221 ms | 2 | Both attempts linked thresholds/fees to computed expressions. No candidates. |
| v3 development probe 2 | Primary demo | 502 / 5,471 ms | 2 | Invalid provenance target, then numeric evidence mismatch. No candidates. |
| v3 development probe 2 | Education smoke | 200 / 4,625 ms | 2 | First threshold link did not substantiate its result-root target; repair returned one explicit candidate with the right boundary outputs (834 → false, 835 → true). |

The original education 502 did not reproduce with the old prompt in this session.
The later education provenance failure is independent of currency: a grade
threshold link must select the exact grade literal. No grade scale, rounding,
or comparison error was detected in the accepted education probes. No complete
live witness report was captured. The final, more specific threshold-target
instruction and diagnostic have deterministic regression coverage but were **not
live-retested**. The complex checkout and primary demo are not cleared for live
release. Employment, explicit and missing-information live controls were deferred
at the shared call limit; deterministic controls cover these API paths.

Re-run the private checkout and education smoke command above on the **current
checkout** (not an older Docker image); add `-o log_cli=true --log-cli-level=INFO`
to pytest to inspect sanitized attempt outcomes. Independently verify the demo
witness at the cutoff and check the unseen checkout's extracted units, rounded
amounts, candidate choices and concrete replays. `make check` is the offline
release suite; its Playwright workflows exercise clarification and downloaded
acceptance suites with clearly labeled deterministic input, not live inference.

Final deterministic run: `make check` passed (154 contract, 480 backend,
79 differential, and 26 Chromium tests; 2 opt-in live tests skipped, 0 failed,
0 timed out). Schema drift, TypeScript typecheck and production build passed.
The isolated mocked provider tests previously stalled under the command sandbox;
the same assertions passed in an isolated run outside that sandbox and in the
full backend suite. The earlier implementation run that removed all heuristic
supplementation failed the existing isolated-cutoff test; the production
boundary-only supplement preserves that test without changing its assertions.

## Follow-up: numeric generation and presentation QA (2026-12-20)

The baseline run loaded all 46 backend/contract Python source files from an
archive of `dedb54a4cc65baf0618c9a26454094ed469e20db` and verified their SHA-256
manifest in the isolated container process. The modified runs likewise verified
47 overlaid source files before creating the production app. The existing serving
process and its credentials were not inspected or changed. The reporting helper
first passed four deterministic HTTP examples (two successful witness replays,
a missing-information response and an infrastructure failure), with no live calls.
The runtime configuration remained the same as above. A separate cumulative,
locked ledger reserved both possible calls before each request.

| Source | Case | HTTP / ms | Calls | First attempt → final outcome |
| --- | --- | --- | ---: | --- |
| `dedb54a` | Primary demo | 200 / 3,188 | 1 | Accepted |
| `dedb54a` | Unseen checkout | 502 / 19,107 | 2 | Invalid rate provenance → invalid scale |
| `dedb54a` | Education smoke | 200 / 3,098 | 1 | Accepted |
| `dedb54a` | Primary demo repeat | 200 / 3,025 | 1 | Accepted |
| `dedb54a` | Unseen checkout diagnostic repeat | 502 / 13,656 | 2 | Invalid numeric and rate provenance → invalid ambiguity coverage |
| v4 draft before grammar constraints | Unseen checkout | 502 / 16,763 | 2 | Invalid scale → invalid scale |
| v4 draft before grammar constraints | Primary demo | 200 / 3,299 | 1 | Accepted |
| v4 draft before grammar constraints | Education smoke | 200 / 2,744 | 1 | Accepted |
| v4 with grammar constraints | Unseen checkout | 200 / 31,586 | 2 | Invalid ambiguity coverage → accepted structurally; **incorrect policy** |
| v4 with grammar constraints | Primary demo | 200 / 3,467 | 1 | Accepted |
| v4 with grammar constraints | Education smoke | 200 / 3,231 | 1 | Accepted |

Every primary demo success included two quote-grounded boundary readings. The
witness was 4,375 cents in every run: inclusive → true, strict → false. Both
readings returned false at 4,374 and true at 4,376. The helper replayed each
witness through the concrete interpreter independently of the API's witness
serialization. Education consistently returned one explicit candidate with 834 →
false, 835 → true, and 840 → true in hundredth-grade ticks.

The detailed checkout rejection showed a 20,000-cent cutoff linked to a quote
that only states the 0–100,000-cent domain. The 15% and 10% records targeted
`div_const(mul_const(integer ratio numeral, 1), 100)` at integer scale zero:
its multiplier is 1/100, and those constant quotients evaluate to zero. Neither
is a valid fact with an otherwise correct target. **There is no automatic
provenance retargeting**: selecting a different literal, subexpression or quote
would not correct those values and could incorrectly legitimize an invalid draft.

`cs08-live-v4` supplies bounded, exact lexical conversions for unambiguous
percentage and major-unit currency tokens in the existing user message. They
carry source offsets, no inferred business roles, and never affect the validator
or rewrite an AST. The provider-only grouped grammar constrains `kind`, `unit`,
`scale` and literal value together. The shared CSL schema is unchanged. Repair
can now report up to two additional distinct, allowlisted validation categories
alongside the primary category. It still never interpolates messages, paths, or
model data. The v3 restrictions on candidate transformations were not changed.

The v4 checkout repair produced eight candidates and 27 divergent pairs with
matching concrete replays (one other pair was equivalent). This is **not** a
semantic pass. It invented inclusive alternatives for explicit “above” rules:
an inclusive candidate charged 17,000 cents on a non-premium 20,000-cent order
instead of 20,000. At 22,000 cents for a premium customer, the distinct outputs
were 16,500, 16,830 and **20,130** cents; the last result is inconsistent with
the stated discounts and fee, and the set omitted the expected 18,000 and
18,330 cents for the before/after eligibility readings with paid shipping. At
17,501 cents for a premium customer, all eight candidates returned 15,751; none
represented charging shipping if eligibility uses the post-discount amount.
These are model-extraction quality failures, not solver replay failures. The
repair took 19,861 ms, close to the per-call limit.

Total additional runtime calls: 15 of 16. The remaining slot could not reserve
both attempts, so no further request was sent. The primary demo reproduced in
this session; rehearse it on the deployment and retain the explicitly labeled
replay if live service fails. Do not clear general live extraction for release
based on the checkout's 200 response or the primary demo alone. No benchmark
was rerun or attributed to v4.

Final `make check`: 154 contract, 484 backend, 79 differential, and 26
Chromium tests passed; 2 opt-in live tests skipped; 0 failed or timed out.
The CSL schema drift check, TypeScript typecheck, and production build passed.

## Source consistency gate (2026-12-20)

`cs08-live-v5` adds a fail-closed check for directly grounded scalar equality
partitions. It runs after strict type and provenance validation and again after
live boundary supplementation. The guard uses the comparator phrase and number
in the relevant evidence span, not a requirement-wide comparator keyword. It
checks a named threshold's isolated reachable comparison, an exact condition
provenance target, or a uniquely associated comparison under a declared boundary
choice. Reversed operands and complements preserve the same partition; explicit
condition links can also be checked against equivalent adjacent integer ticks
(including fixed-point ticks). Longest phrases take precedence, so “no more
than” is not read as “more than,” even if a provider truncates the quote. A
cutoff-specific ambiguity clause can reopen equality. The check covers a small
English and Brazilian Portuguese vocabulary and abstains when a phrase, unit,
attachment, or reuse is unresolved. `EXPLICIT_BOUNDARY_CONFLICT` rejects the
whole draft and can use the existing single repair; no candidate is dropped to
force success and no comparator is rewritten.

This is a contradiction check, not a fidelity proof. It does not establish the
truth polarity of a compound output, interpret arbitrary negation or exceptions,
recover omitted rules, or certify all normalized/algebraic comparisons. Some
conflicts evade it when the evidence or AST does not permit a unique attachment.
Conversely, scoped prose, uncommon word senses, or unrecognized exceptions can
produce a controlled rejection; investigate any such cases before broadening the
lexicon. Rate provenance still checks the exact linked ratio or multiplier,
not every place the rate ought to apply. No new general arithmetic checker was
added: without a source-to-expression link for the operation, base, rounding and
eligibility, a formula check would reject legitimate equivalent programs or
bless a wrong business rule. The prompt now emphasizes fixed predicates, correct
fee branches, and valid decision coverage over filling the candidate cap.

### Investigation and live gate

The v4 accepted checkout's `boundary_inclusion` choices cited the two explicit
“above” clauses. Those choices came from the provider's repair completion:
the deterministic supplement never runs on a candidate set already containing
ambiguities. Previous logs retain witnesses, decision labels and concrete totals,
not the accepted program AST or its trace. At $220 premium, $201.30 equals
$220.00 minus the $18.70 premium deduction on $187.00; it also equals $168.30
plus the $33.00 first deduction. The same discrepancy equals the 15% deduction
at $230 and $1,000. This fingerprints a missing or re-added first deduction in
the payable amount, not a one-cent rounding difference or the stated $15 fee,
but does not distinguish the exact faulty node. The observed candidates did not
produce the independent paid-shipping totals $180.00 and $183.30 for that order;
all returned free shipping at $175.01 premium where a post-discount basis would
charge shipping. The precise AST cause for the v4 omission is not recoverable.
No inspected v4 grammar rule blocks a valid program for those calculations: its
new constraints cover local declaration and literal metadata, not rate order,
shipping predicates or operators.

| Source | Case | HTTP / ms | Calls | Outcome |
| --- | --- | --- | ---: | --- |
| v5 pre-final | Unseen checkout | 502 / 16,791 | 2 | Ambiguity coverage → ambiguity coverage |
| v5 pre-final | Primary demo | 200 / 2,716 | 1 | Two grounded readings, replay matched at 4,375 cents |
| v5 pre-final | Education | 200 / 2,498 | 1 | One reading, 834 false / 835 true |
| v5 pre-final | Employment | 200 / 3,510 | 1 | Two readings, replay matched at 46 hours and on-call: 49 vs 45 hours |
| v5 pre-final | Explicit boundary | 200 / 2,136 | 1 | One reading, 20 false / 21 true |
| v5 pre-final | Ambiguous boundary | 200 / 3,570 | 1 | Two readings, replay matched at 26 items: false vs true |
| v5 pre-final | Unseen checkout repeat | 502 / 19,216 | 2 | Invalid rate → invalid threshold provenance |
| v5 pre-final | Primary demo repeat | 200 / 3,352 | 1 | Same demo witness, independent replay matched |
| v5 final | Unseen checkout | 502 / 20,330 | 2 | Ambiguity coverage → ambiguity coverage |
| v5 final | Primary demo | 200 / 2,740 | 1 | Same demo witness, independent replay matched |
| v5 final | Unseen checkout repeat | 502 / 23,807 | 2 | Ambiguity coverage → invalid rate provenance |

The final v5 checkout produced **no accepted candidate set**, so there is no
accepted boundary grid to report. In the isolated diagnostic only, executable
rejected drafts at $220 premium showed $33.00 deducted first, then either
$22.00 from the original base (net $165.00) or $18.70 from the remaining base
(net $168.30), then a zero shipping fee. Several nominally different candidates
executed the same path. An additional rejected draft had inclusive predicates
but linked 15 and 10 as integer ratios, not 0.15 and 0.10. These diagnostics
were not returned by `/analyze`, and their failure happened before the new
boundary gate; live coverage does not demonstrate a rejection by that gate.
Deterministic tests exercise the gate and the precise repair code directly.

The source-overlay manifest verified all backend/contract Python files and the
reporter passed four deterministic HTTP checks before live calls. The provider
configuration and budgets were unchanged. The separate cumulative ledger used
15 of 16 authorized calls; one remaining call could not reserve both attempts
for final education. No holdout or historical benchmark was used or changed.
Prefer v5 for its bounded guard and controlled rejection; restrict the live
release to rehearsed, reviewed cases. The primary demo passed, but general
semantic reliability is not cleared.

For QA, the independently calculated totals (cents) for the named original vs
adjusted discount bases and pre- vs post-discount shipping checks are below.
They are reference expectations, not live observations or required candidate counts.

| Subtotal (cents) | Non-premium | Premium |
| ---: | --- | --- |
| 17,500 | 19,000 | 17,250 |
| 17,501 | 17,501 | 15,751 or 17,251 |
| 20,000 | 20,000 | 18,000 |
| 20,001 | 17,001 or 18,501 | 15,001, 15,301, 16,501 or 16,801 |
| 22,000 | 18,700 | 16,500, 16,830, 18,000 or 18,330 |

Final `make check`: 154 contract, 508 backend, 79 differential and 26 Chromium
tests passed; 2 opt-in live tests skipped; 0 failed or timed out. CSL schema
drift, TypeScript typecheck and the production build all passed.
