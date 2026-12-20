# Evaluation Guide

## CS-14 frozen holdout

- Status: v1 frozen on 2026-12-19 before CS-16 benchmark execution. Eduardo approved the holdout without requesting corrections in commit `68fdd16` and completed a separate [retrospective six-example review](#retrospective-human-review-2026-12-20) on 2026-12-20. Neither review changed the freeze.
- SHA-256: `0b2e0ec9c97715554df442739dd15969b6701cfa0136dfeaa997dbfb582ac350`
- Artifact: [`holdout.json`](../../evaluation/datasets/holdout/holdout.json), 30 original synthetic English specifications. There are 10 per domain (e-commerce, education, employment) and exactly two per category within each domain. These are test policies, not policy or legal advice.

The [CS-02 worked examples](../../evaluation/datasets/dev/ambiguity_taxonomy.json) are development-only. The overlap check reads each JSON dataset under `evaluation/datasets/dev/`, using inline `source` or resolving its `fixture` under `tests/fixtures/csl/valid/`. It compares full prompts both verbatim and after Unicode NFKC normalization, case folding, replacing non-alphanumeric characters with separators, and collapsing whitespace. This detects exact and mechanically normalized overlap, not paraphrases; the holdout scenarios were authored separately. Do not use holdout sources or labels in prompts, few-shot examples, application fixtures, training, tuning, or development smoke tests. CS-16 should send only `source` to the system under test and keep gold with the scorer.

### Label schema

[`holdout.schema.json`](../../evaluation/datasets/holdout/holdout.schema.json) defines the dataset format, not a CSL or API payload. The envelope is `schema_version: 1`, `split: "holdout"`, and `examples`. Each record has a stable `id`, `domain`, `category`, English `source` and `expected` annotations. Each annotation has a CS-02 [taxonomy label](../product/AMBIGUITY_TAXONOMY.md) and one or more verbatim, uniquely locatable `evidence` phrases. For a missing fact, quote the text that makes the unspecified fact necessary, not the missing value. Quote offsets, if needed, are zero-based Unicode code points with an exclusive end.

| `expected` field | Meaning |
| --- | --- |
| `ambiguities` | One item per unresolved decision. `label` is one of `boundary_inclusion`, `operation_ordering`, `rounding_position`, `percentage_composition`, `boolean_grouping`, `rule_precedence`. `readings` give defensible behavioral alternatives; `contrast` gives a situation with different observable outcomes. These are authored examples, not solver proofs or full Cartesian products. |
| `missing_facts` | `missing_information` with a `question` for the absent fact. Do not invent a value or score guesses as readings. |
| `unsupported` | `unsupported_requirement` with a `reason` identifying the CSL v1 capability boundary. Being outside CSL is not itself ambiguous or under-specified. |
| `controls` | `explicit_requirement` with the settled `behavior` that must not be presented as a competing choice. A record can have controls alongside unresolved issues. |

Categories stratify records, not decisions: `explicit` has only controls; `single_ambiguity` has one ambiguity; `multiple_ambiguities` has at least two. `missing_information` and `unsupported` have entries in their respective arrays instead of competing readings. All records have controls. Automated checks validate shape, split hygiene and evidence occurrence, not whether an interpretation is semantically sound.

### Retrospective human review (2026-12-20)

**Reviewer:** Eduardo Jesus Dal Pizzol. This review is separate from the 2026-12-19 approval without requested corrections (commit `68fdd16`). The reviewer recorded the annotations below before the reference answer key was revealed **during this session**, but had previously seen the dataset, and CS-16 had already run. This is a retrospective cross-check, not a blind annotation study, prospective validation, or an inter-annotator reliability estimate. It does not establish that the pre-benchmark inter-annotator review specified in issue #14 occurred.

The frozen [`review_sample.json`](../../evaluation/datasets/holdout/review_sample.json) contains six specifications, two per domain, and covers all five primary categories. The reviewer supplied primary categories, ambiguity labels where applicable, and brief explanations rather than exhaustive clause-level annotations of explicit controls, evidence, readings, and contrasts.

#### Original human annotations (before reference comparison)

| Review ID | Primary category | Ambiguity labels | Explanation |
| --- | --- | --- | --- |
| R01 | `multiple_ambiguities` | `boundary_inclusion`, `boolean_grouping` | The prototype/briefing/pass condition admits competing boolean groupings. Exactly six absences has unspecified referral behavior. |
| R02 | `explicit` | — | 35 points per clean tote, capped at 210 per visit. Dirty totes contribute nothing and do not count toward the cap. |
| R03 | `single_ambiguity` | `operation_ordering` | Applying the minimum before the credit produces 17 minutes; applying it after the credit produces 20 minutes. |
| R04 | `unsupported` | — | Stateful scheduled external actions and repeated reminders until case closure are outside the supported pure calculation fragment. |
| R05 | `missing_information` | — | The department rate is missing and cannot be determined from the requirement. |
| R06 | `single_ambiguity` | `rule_precedence` | The reviewer identified conflicting pilot and safety-watch rules but did not identify rounding_position. |

#### Verified comparison with the frozen reference

Codex joined the original annotations to [`review_key.json`](../../evaluation/datasets/holdout/review_key.json) by review ID and checked each explanation against the full `expected` annotations in [`holdout.json`](../../evaluation/datasets/holdout/holdout.json) by dataset ID. Before disposition, primary categories agreed on **5/6** and exact ambiguity-only label sets agreed on **5/6**. For the latter measure, cases with no ambiguity labels on either side count as matching empty sets (R02, R04, R05). Across the six examples, the reviewer identified **4 of 5** reference ambiguity labels and introduced **zero** additional incorrect ambiguity labels. R06 was the only mismatch on either reported measure. The ambiguity-only comparison excludes `explicit_requirement`, `missing_information`, and `unsupported_requirement` annotations, including repeated entries in the key. It is not full taxonomy agreement or a score for recovery of all reference decisions, evidence, or readings.

| Review ID / dataset ID | Comparison with the full expected annotations |
| --- | --- |
| R01 / `ed-05` | Both labels match. The reference contrasts requiring a pass only for the briefing route versus for both routes (a prototype submitter without a briefing or pass distinguishes them), and referring at exactly six absences versus only above six. The human note flags both decisions but does not record the separate control that studio placement cannot waive referral. |
| R02 / `ec-01` | The explanation covers both explicit controls: award 35 points per clean tote up to 210 per visit, and exclude dirty totes even on mixed visits. No ambiguity is expected. |
| R03 / `em-04` | The ordering and joint-shift contrast match: `max(26, 20) - 9 = 17` versus `max(26 - 9, 20) = 20`. The note does not address the solo-shift control (no credit, so 26 minutes). |
| R04 / `em-09` | The explanation captures both unsupported behaviors, which the reference annotates separately: opening an external personnel case and running a timed messaging workflow until closure. The note recognizes closure but does not enumerate the settled inclusive four-acknowledgment trigger or the fixed 48-hour reminder interval. |
| R05 / `ed-07` | The missing rate matches the reference question, which asks for both amount and currency per qualifying project. The note does not record the explicit cap of three qualifying projects per student. |
| R06 / `ec-05` | The pilot/safety-watch conflict matches `rule_precedence`: for a seller in both groups with a triggered warning (e.g., at 10%), the banner could be hidden or shown. The note misses `rounding_position` and does not enumerate the controls: ties round upward, 8% is inclusive on the chosen comparison basis, and the visibility rules apply only after a warning triggers. |

**R06 disposition:** Retain the reference `multiple_ambiguities` classification and both reference labels. A 7.6% return rate rounds to 8%, so comparing the rounded rate triggers a warning; comparing the raw rate does not, even if the displayed rate is rounded. That unresolved comparison timing is separate from precedence between the two visibility rules. The original human `single_ambiguity` annotation and `rule_precedence` label remain as recorded above.

No correction to the frozen artifacts or historical CS-16 results is warranted. If a future review requests a correction, record the reason and old/new SHA-256, update the corpus, review artifacts, checksum and pinned hash together, rerun validation, and commit a new frozen version. Keep historical results tied to v1; do not silently overwrite v1, revise the reference in response to benchmark output, or present a re-score as if a correction preceded the run. A genuinely blind review would require a fresh, previously unexposed sample and an independent reviewer.

### Evaluation rubric and metric definitions for CS-16

Use the first completed system outcome per specification under a predeclared runner configuration (including retries and timeout). Include failures and timeouts in the denominators; report their counts separately. Fix the output-to-annotation mapping before the run. A structured missing-facts or unsupported outcome should be scored as such; no partial CSL is required for those cases.

- **Category accuracy:** number of the 30 records with the correct predicted category divided by 30. Infer the category from distinct reported ambiguity decisions (0, 1, or 2+), or from an explicit missing-information or unsupported outcome. A failed, contradictory or unclassifiable result is incorrect, not `explicit`. Also report per-domain accuracy over 10 and per-category accuracy over six.
- **Issue precision, recall and F1:** score ambiguities, missing facts and unsupported requirements; exclude controls. Within each record, match predictions and gold one-to-one, maximizing matches subject to the same taxonomy label and same underlying decision, missing fact or unsupported capability. Paraphrases count; a label alone does not. Each match is a TP; unmatched predictions (including duplicates) are FP and unmatched gold entries are FN. Failed results contribute no predictions. Sum counts across all records for micro precision `TP/(TP+FP)`, recall `TP/(TP+FN)`, and F1 `2TP/(2TP+FP+FN)`. Report counts and fractions; use N/A for a zero denominator. A record can have several separate issues of one type.
- **Grounding rate:** issue TPs with evidence divided by all issue TPs, where a pass requires verbatim source spans from the same input covering the clauses that justify the matched issue and not omitting a material qualifier or exception. Exact gold quote boundaries are not required. Missing or fabricated evidence fails. Report N/A if there are no issue TPs.
- **Reading recovery:** gold ambiguity decisions for which a matched prediction supplies all annotated behaviors (allow semantic equivalents) and no source-contradicting or invented alternative, divided by all gold ambiguities. Compare observable outcomes on the contrast situation, holding all known facts and other decisions fixed; the example contrast alone is not sufficient if a reading contradicts the specification elsewhere. A missed ambiguity fails.
- **Control violation rate:** number of gold controls that a prediction treats as undecided or contradicts in a claimed interpretation, divided by all gold controls. Count each control at most once, even across several predictions. Silence and failed outputs are not violations; this is a false-ambiguity/contradiction measure, not a recall measure, and should be reported alongside category and issue metrics.

Use decision-level human judgment for semantic matches and log the per-spec decisions so scores can be reproduced. The rubric distinguishes syntactic grounding from semantic faithfulness; an exact substring is not by itself support. With only two records per domain/category cell, treat subgroup counts as descriptive, not population estimates. The examples are synthetic, limited to English and the recorded decision patterns, and not a private holdout against systems that have seen the public repository. Baseline models, runtime settings and measured results are recorded in the CS-16 section below under `evaluation/benchmarks/` and `evaluation/results/`.

### Verify the freeze

From the repository root after the normal [development setup](DEVELOPMENT.md):

```bash
(cd evaluation/datasets/holdout && sha256sum -c SHA256SUMS)
.venv/bin/python -m pytest -q tests/evaluation/test_holdout.py
```

The digest is over the **exact checked-in UTF-8 bytes** of `holdout.json`, including the final LF. Do not hash a reserialized JSON value. The file includes sources and gold, both pinned by the digest. The focused test checks the digest against both the manifest and this guide and verifies that the sample and key agree with the frozen corpus. To regenerate the manifest only for an approved correction under the re-freeze policy above, run `(cd evaluation/datasets/holdout && sha256sum holdout.json > SHA256SUMS)` and update the pinned hash in this guide. These checks never invoke a provider or benchmark.

### Verification record (2026-12-20)

Observed from the repository root:

| Command | Observed result |
| --- | --- |
| `(cd evaluation/datasets/holdout && sha256sum -c SHA256SUMS)` | `holdout.json: OK` |
| `.venv/bin/python -m pytest -q tests/evaluation/test_holdout.py` | `9 passed in 0.12s` |
| `.venv/bin/python -m pytest -q tests/evaluation/test_holdout.py apps/backend/tests/interpretations/test_taxonomy.py` | `11 passed in 0.13s` |
| `UV_CACHE_DIR=/tmp/cs07-uv-cache uv run --locked --offline --package counterspec-backend pytest -q apps/backend/tests/interpretations/test_taxonomy.py tests/evaluation/test_holdout.py` | `11 passed in 0.15s` |
| `UV_CACHE_DIR=/tmp/cs07-uv-cache uv run --locked --offline --package counterspec-backend pytest -q tests/evaluation/test_cs16_benchmark.py` | `10 passed in 0.34s` |

For the 2026-12-20 retrospective review, the checksum again returned `holdout.json: OK`, and `.venv/bin/python -m pytest -q tests/evaluation/test_holdout.py tests/evaluation/test_cs16_benchmark.py` returned `19 passed in 0.40s`. No live benchmark or provider calls were made.

Read-only audit confirmed: 30 examples; 10 per domain (`e-commerce`, `education`, `employment`); 2 per category within each domain (6 per category overall); unique IDs; JSON Schema Draft 2020-12 validation; verbatim, uniquely locatable evidence; zero exact and normalized development overlap; `review_sample.json` and `review_key.json` contain 6 entries (2 per domain, covering all five categories) and match the frozen corpus; and the SHA-256 above matches `SHA256SUMS` and this guide. These checks do not judge semantic soundness or human labels.

Automation note: `tests/evaluation/test_holdout.py` is not part of `make check` or the application CI workflow; run it explicitly with the command above. `apps/backend/tests/interpretations/test_taxonomy.py` runs as part of `make test-backend`.

## CS-16 benchmark harness

- Status: harness, deterministic scoring, and a full 30-example live run completed on 2026-12-19. Sanitized results are under [`evaluation/results/`](../../evaluation/results/). See [Live benchmark run](#live-benchmark-run-2026-12-19).
- Runner: [`cs16_runner.py`](../../evaluation/benchmarks/cs16_runner.py)
- Deterministic scoring: [`cs16_scoring.py`](../../evaluation/benchmarks/cs16_scoring.py)
- Tests: [`test_cs16_benchmark.py`](../../tests/evaluation/test_cs16_benchmark.py)

The runner sends only each holdout record's `source` to the system under test. The default run uses all 30 frozen examples. If credits require a smaller run, `--subset balanced-15` predeclares one deterministic example for each of the 15 domain/category cells and records the exact subset size in the output; never extrapolate from it.

### Reproducible command

```bash
export COUNTERSPEC_INFERENCE_MODEL='YOUR_MODEL_ID'
read -rs -p 'Runtime inference key: ' COUNTERSPEC_INFERENCE_API_KEY; printf '\n'
export COUNTERSPEC_INFERENCE_API_KEY
# Optional for Fireworks reasoning models: export COUNTERSPEC_INFERENCE_REASONING_EFFORT=none
# Optional reproducibility: export COUNTERSPEC_INFERENCE_SEED=0
uv run --locked --package counterspec-backend python evaluation/benchmarks/cs16_runner.py --system both --subset full
unset COUNTERSPEC_INFERENCE_API_KEY
```

The run writes sanitized machine-readable results under `evaluation/results/`:

- `cs16_counterspec.json` and `cs16_direct.json` for the two systems;
- `cs16_summary.json` with both systems and their metrics.

With `--subset balanced-15`, the filenames include the `_balanced-15` suffix. Each result records the model identifier, `temperature=0`, `max_tokens=8192`, prompt version, timeouts, retry cap, dataset SHA-256, subset, per-record status/labels/timings and aggregate metrics. Raw prompts, model completions, credentials, and private evidence are not written.

### Metric definitions and separation

Language-understanding metrics are reported under `metrics.language_extraction`:

- **Interpretation-set accuracy:** exact match of predicted category and distinct ambiguity-label set against gold, over the scored records.
- **Category accuracy:** exact category match over the scored records.
- **False ambiguity rate:** gold `explicit` records where the system reports an ambiguity or abstains, over gold `explicit` records.
- **Abstention accuracy:** correct `missing_facts` or `unsupported` outcome over gold missing-information and unsupported records, with per-type denominators.
- **Failure classifications:** counts of structured non-abstention failure categories and status counts.

Symbolic verification metrics are reported separately under `metrics.symbolic_verification`:

- **Witness validity rate:** divergent solver pairs whose witness was independently replayed through the concrete engine and still changed an observable, over all divergent pairs.
- **Solver completion rate:** pair results in `DIVERGENT` or `EQUIVALENT_WITHIN_DOMAIN`, over all attempted pairs.

Runtime metrics under `metrics.runtime` report latency median/p95, call count, and input/output token totals with explicit usage denominators. The direct baseline has no solver witnesses or solver pairs, so those symbolic metrics are reported as `null` denominators (`0` total) rather than inferred.

Run the deterministic checks with:

```bash
uv run --locked --package counterspec-backend pytest -q tests/evaluation/test_cs16_benchmark.py
```

The holdout is public, not a private benchmark, and no prompts are tuned on holdout failures. Live results are recorded below from an actual run; they are descriptive for this synthetic corpus, not a population estimate.

### Live benchmark run (2026-12-19)

- **Model:** `accounts/fireworks/models/deepseek-v4p1-flash`.
- **Settings:** `temperature=0`, `max_tokens=8192`, `COUNTERSPEC_INFERENCE_REASONING_EFFORT=none`, `COUNTERSPEC_INFERENCE_SEED=0`, `provider_timeout_ms=20000`, `analyze_timeout_ms=45000`, `solver_timeout_ms=2000`, CounterSpec `max_attempts=2`, direct baseline `max_attempts=1`.
- **Prompt/schema versions:** CounterSpec `cs08-live-v2` with provider schema `csl_v1_grouped_ast_v1`; direct baseline `cs16-direct-v1` with schema `cs16_direct_annotation`.
- **Dataset:** frozen CS-14 holdout, `--subset full`, 30 examples, SHA-256 `0b2e0ec9c97715554df442739dd15969b6701cfa0136dfeaa997dbfb582ac350`.
- **Command:** `uv run --locked --package counterspec-backend python evaluation/benchmarks/cs16_runner.py --system both --subset full`.
- **Artifacts:** [`cs16_counterspec.json`](../../evaluation/results/cs16_counterspec.json), [`cs16_direct.json`](../../evaluation/results/cs16_direct.json), [`cs16_summary.json`](../../evaluation/results/cs16_summary.json).

| Metric | CounterSpec | Direct baseline |
| --- | --- | --- |
| Interpretation-set accuracy | 15/30 (0.500) | 4/30 (0.133) |
| Category accuracy | 15/30 (0.500) | 7/30 (0.233) |
| False ambiguity rate on explicit records (lower is better) | 5/6 (0.833) | 6/6 (1.000) |
| Abstention accuracy (all) | 11/12 (0.917) | 2/12 (0.167) |
| Missing-information abstention | 5/6 (0.833) | 1/6 (0.167) |
| Unsupported abstention | 6/6 (1.000) | 1/6 (0.167) |
| Witness validity on divergent pairs | 11/11 (1.000) | N/A (0 pairs) |
| Solver completion on attempted pairs | 11/11 (1.000) | N/A (0 pairs) |
| Latency median / p95 | 3653.18 ms / 11527.74 ms | 2400.22 ms / 3490.23 ms |
| Provider calls | 41 | 30 |
| Input / output tokens | `null` (29/30 records had usage; one timeout) | 27646 / 7437 |

**Failure breakdown.** CounterSpec statuses were `ok: 5`, `missing_facts: 7`, `unsupported: 8`, `provider_error: 9` (`dependency_failure`), and `timeout: 1`. The direct baseline had `ok: 28`, `missing_facts: 1`, and `unsupported: 1`, with no provider failures or timeouts. All failed CounterSpec records remain in the language denominators, and only the 5 validated `ok` specs produced the 11 divergent solver pairs.

**Interpretation and limitations.** Under this fixed configuration, CounterSpec scored higher than the direct baseline on interpretation-set accuracy, category accuracy, and abstention, and every divergent solver pair produced a witness that passed independent concrete replay. CounterSpec also had 10/30 provider errors or timeouts, which materially lowered its language metrics and limited symbolic coverage to 11 pairs; these results are descriptive for this public synthetic holdout, not a population estimate or a universal claim. The deterministic scorer covers label-set/category accuracy, abstention, solver completion, witness validity, latency, and usage. It does not automatically compute the rubric's human-adjudicated issue precision/recall/F1, grounding rate, reading recovery, or control violation rate, and those are not claimed here. No prompts were tuned on holdout failures, and no raw prompts, completions, or credentials are stored.

## CS-34 unseen-domain generalization probes

- **Status:** eight synthetic probes across four domains outside the primary demo set were frozen and evaluated on 2026-12-19. Results are separate from the frozen CS-14/CS-16 holdout and do not modify the core engine.
- **Dataset:** [`unseen.json`](../../evaluation/datasets/unseen/unseen.json), SHA-256 `8305d0269c2c30fe96ddaa6b5ec0cef684fa7a1f532068ce52d2dc1ad9ba44f5`. Two probes each for subscription billing, loyalty points, delivery fees, and inventory thresholds.
- **Runner:** [`cs34_unseen.py`](../../evaluation/benchmarks/cs34_unseen.py)
- **Output:** [`cs34_unseen.json`](../../evaluation/results/cs34_unseen.json)
- **Configuration:** `accounts/fireworks/models/deepseek-v4p1-flash`, `temperature=0`, `COUNTERSPEC_INFERENCE_REASONING_EFFORT=none`, `COUNTERSPEC_INFERENCE_SEED=0`, prompt `cs08-live-v2`, provider schema `csl_v1_grouped_ast_v1`, timeouts 20 s / 45 s / 2 s.
- **Command:** `uv run --locked --package counterspec-backend python evaluation/benchmarks/cs34_unseen.py`.

| Metric | Observed |
| --- | --- |
| Interpretation-set accuracy | 7/8 (0.875) |
| Category accuracy | 7/8 (0.875) |
| False ambiguity rate on explicit probes | 1/4 (0.25) |
| Abstention accuracy (missing fact + unsupported) | 2/2 (1.000) |
| Witness validity on divergent pairs | 2/2 (1.000) |
| Solver completion on attempted pairs | 2/2 (1.000) |
| Status counts | `ok: 5`, `missing_facts: 1`, `unsupported: 1`, `provider_error: 1` |
| Latency median / p95 | 3357.89 ms / 7555.06 ms |
| Provider calls / tokens | 10 calls; 55,348 input tokens, 3,060 output tokens |

**What was supported.** The unmodified pipeline handled the subscription boundary probe (`boundary_inclusion`), loyalty rounding-position probe (`rounding_position`), explicit delivery and inventory rules, the missing free-delivery cutoff (correct `missing_facts` status; taxonomy label `missing_information`), and the external supplier-price lookup (correct `unsupported` status; taxonomy label `unsupported_requirement`). Both generated ambiguity pairs produced solver witnesses that passed independent concrete replay.

**Limitations and failure.** The loyalty explicit probe (`loy-01`) ended as a provider failure after the bounded repair attempt; the other three explicit probes passed. The false-ambiguity count of 1/4 reflects that provider failure, not a manufactured ambiguity on a successful extraction. The probe set is small and synthetic, so these results are descriptive, not a population estimate. The unsupported supplier-API/string-SKU probe documents an intentional CSL v1 expressiveness boundary: the language is bounded pure data and does not fetch external data or convert string product codes into numeric inputs. No engine changes or holdout tuning were performed.

## CS-28 independent coding-agent implementation comparison

- **Status:** experiment completed on 2026-12-19 with two fresh sub-agent sessions given the same ambiguous service-bill prompt and ordinary examples (`amount=20 → 18`, `amount=50 → 45`). No generated code was executed.
- **Prompt:** “A service bill `amount` is an integer from 0 to 100 USD_cent inclusive. A cap of 50 USD_cent applies to the bill, and a 10% discount applies to the bill. The policy does not say whether the discount applies before or after the cap. Return the total fee in USD_cent.”
- **Review and encoding:** both sessions independently chose discount-then-cap and half-up rounding. Their logic was manually reviewed and encoded into a CSL v1 specification over the probe domain 0..100 USD_cent; the generated Python was not run.
- **Runner:** [`cs28_coding_agents.py`](../../evaluation/benchmarks/cs28_coding_agents.py)
- **Output:** [`cs28_coding_agents.json`](../../evaluation/results/cs28_coding_agents.json)
- **Command:** `uv run --locked --package counterspec-backend python evaluation/benchmarks/cs28_coding_agents.py`.

| Comparison | Solver result |
| --- | --- |
| Session A vs session B | `EQUIVALENT_WITHIN_DOMAIN` (both discount-then-cap) |
| Session A vs alternative cap-then-discount | `DIVERGENT` at `amount=52`: 47 vs 45 USD_cent; witness replayed successfully |
| Ordinary examples | 20 → 18 and 50 → 45 for all three encodings |

**Finding.** The two independent fresh sessions agreed with each other; no divergence between their implementations was observed. Their shared reading differs from the alternative cap-then-discount reading at the solver witness `amount=52`. Agreement is reported as the observed result and is not presented as evidence of divergence. No holdout data or engine changes were used.

## CS-26 Brazilian Portuguese paired evaluation

- **Status:** six paired Portuguese/English cases across checkout, education, and delivery were evaluated on 2026-12-19 through the production `/analyze` path with `language: "pt-BR"` and `language: "en"`.
- **Dataset:** [`paired.json`](../../evaluation/datasets/pt/paired.json), SHA-256 `6ae0f5b63d40ba29b1d147c614e577852924ab0b0ade483e760f83e72aa6692c`.
- **Runner:** [`cs26_pt_br.py`](../../evaluation/benchmarks/cs26_pt_br.py)
- **Output:** [`cs26_pt_br.json`](../../evaluation/results/cs26_pt_br.json)
- **Command:** `uv run --locked --package counterspec-backend python evaluation/benchmarks/cs26_pt_br.py`.

| Metric | Portuguese | English |
| --- | --- | --- |
| Interpretation-set match vs expected | 6/6 | 6/6 |
| Status counts | `ok: 5`, `missing_facts: 1` | `ok: 5`, `missing_facts: 1` |
| Source spans preserved (successful extractions) | 5/5 | 5/5 |
| Status agreement across pair | 6/6 | 6/6 |
| Ambiguity-label agreement across pair | 6/6 | 6/6 |

**Result and limitations.** No paired mismatches were observed. Both ambiguity pairs (`boundary_inclusion` and `rounding_position`) produced divergent solver pairs whose witnesses passed independent concrete replay in both languages. The missing-fact pair correctly abstained in both languages. The preflight rejects mixed currencies and ambiguous numeric separators before provider inference; no currency conversion is performed. This is a small synthetic paired set, so it does not establish general Portuguese extraction quality; the feature remains opt-in and English remains the default. See [EXTRACTION.md](EXTRACTION.md#brazilian-portuguese-opt-in-cs-26).

## CS-15 synthetic impact

After analyzing a requirement in the workbench, select A and B in **Sampled impact** and run 1,000 synthetic draws. The seed defaults to `42` and is editable. The chart and count describe that sample only. Expand **Sampled disagreements** to inspect the first distinct cases and load one into the concrete input explorer. This panel never changes solver findings, clarification, or export eligibility.

Measured with seed `42` on the canonical CSL fixtures (1,000 draws each):

| Fixture and pair (A → B) | Disagreement | Observed impact |
| --- | --- | --- |
| Checkout: `additive_before` → `additive_after` | 34 / 1,000 (3.4%) | `total`: +34,000 USD cents summed, +34 cents per draw on average, 1,000 cents largest absolute deviation |
| Education: `A` → `B` | 7 / 1,000 (0.7%) | `passed`: 7 true → false, 0 false → true; `displayed`: no differences |

The five-row hand check uses grade ticks `700, 697, 700, 697, 694` (seed `0`, bounds `694..700`, with B returning the raw grade as `displayed`). Differences in `displayed` are `0, −0.03, 0, −0.03, +0.04`: 3/5 rows disagree, total −0.02 grade points, mean −0.004, largest absolute deviation 0.04. Two pass outcomes flip true → false.

Inputs are independent uniform draws with replacement, not production data or a model of actual baskets or grades. Rare events can be missed and small domains can produce duplicates. These frequencies are sampled descriptions, not Z3 proofs, domain-wide safety guarantees, or revenue/business forecasts. See the [API contract](../architecture/CONTRACTS.md#synthetic-impact-cs-15) for limits and wire types.

Focused checks from the repository root:

```bash
.venv/bin/python -m pytest -q apps/backend/tests/impact apps/backend/tests/integration/test_impact.py apps/backend/tests/test_deployment.py::test_compiled_frontend_is_served_same_origin_with_spa_fallback
make typecheck build
npm run smoke -- impact.spec.ts
```

## Prompt-version boundary (2026-12-20)

The production reliability corrections introduced `cs08-live-v3`, `cs08-live-v4`, and `cs08-live-v5`. The recorded CS-16,
CS-26 and CS-34 artifacts describe their historical v2-family configurations, not
this candidate. The historical runner commands/configuration above should be
reproduced from the corresponding historical revision, not by writing new
outputs over the checked-in results. No holdout prompt was used to tune v3, v4, or v5 and
no new benchmark score is claimed. The [bounded live diagnostic](EXTRACTION.md#current-verification-and-release-gate)
is separate, with remaining failures and limitations recorded explicitly.
