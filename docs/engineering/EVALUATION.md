# Evaluation Guide

## CS-14 frozen holdout

- Status: v1 frozen on 2026-12-19; independent human cross-check and disagreement resolution **pending**. No predictions or benchmark results have been generated. Do not start CS-16 until the review is recorded and any corrections are re-frozen.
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

### Blind review and re-freeze gate

1. Give Eduardo (or an independent reviewer who has not seen the gold) **only** [`review_sample.json`](../../evaluation/datasets/holdout/review_sample.json) and the taxonomy/rubric. It contains six plain specifications in mixed order, two per domain, with opaque IDs. Do not open or share the key or full dataset with the reviewer before they submit their independent judgments.
2. For each review ID, have the reviewer record a category and per-decision labels, verbatim evidence, alternatives and a contrast where applicable, missing facts, unsupported reasons, and settled controls. Save the independent record before unblinding. Report the sample size, pre-adjudication category matches out of six, and decision-level disagreements; do not infer agreement from the authored gold.
3. After submission, join with [`review_key.json`](../../evaluation/datasets/holdout/review_key.json) by review ID for the expected category and label list (including repetitions), then use its dataset ID to inspect full `expected` annotations. Discuss disagreements and log their dispositions here, including reviewer, date, original and adjudicated labels or rationale, and any unresolved cases. **Review summary: pending; no human labels, agreement measurements, or resolutions recorded.**
4. If any correction is needed, document why and record the previous and replacement hashes. Update the corpus and review artifacts together, regenerate the checksum and update the pinned hash above, rerun validation, and commit the corrected freeze **before running CS-16 or inspecting any predictions**. Do not revise gold in response to benchmark output. If gold has been exposed to a prospective reviewer, use an independent reviewer or a fresh blind sample before adjudication.

### Evaluation rubric and metric definitions for CS-16

Use the first completed system outcome per specification under a predeclared runner configuration (including retries and timeout). Include failures and timeouts in the denominators; report their counts separately. Fix the output-to-annotation mapping before the run. A structured missing-facts or unsupported outcome should be scored as such; no partial CSL is required for those cases.

- **Category accuracy:** number of the 30 records with the correct predicted category divided by 30. Infer the category from distinct reported ambiguity decisions (0, 1, or 2+), or from an explicit missing-information or unsupported outcome. A failed, contradictory or unclassifiable result is incorrect, not `explicit`. Also report per-domain accuracy over 10 and per-category accuracy over six.
- **Issue precision, recall and F1:** score ambiguities, missing facts and unsupported requirements; exclude controls. Within each record, match predictions and gold one-to-one, maximizing matches subject to the same taxonomy label and same underlying decision, missing fact or unsupported capability. Paraphrases count; a label alone does not. Each match is a TP; unmatched predictions (including duplicates) are FP and unmatched gold entries are FN. Failed results contribute no predictions. Sum counts across all records for micro precision `TP/(TP+FP)`, recall `TP/(TP+FN)`, and F1 `2TP/(2TP+FP+FN)`. Report counts and fractions; use N/A for a zero denominator. A record can have several separate issues of one type.
- **Grounding rate:** issue TPs with evidence divided by all issue TPs, where a pass requires verbatim source spans from the same input covering the clauses that justify the matched issue and not omitting a material qualifier or exception. Exact gold quote boundaries are not required. Missing or fabricated evidence fails. Report N/A if there are no issue TPs.
- **Reading recovery:** gold ambiguity decisions for which a matched prediction supplies all annotated behaviors (allow semantic equivalents) and no source-contradicting or invented alternative, divided by all gold ambiguities. Compare observable outcomes on the contrast situation, holding all known facts and other decisions fixed; the example contrast alone is not sufficient if a reading contradicts the specification elsewhere. A missed ambiguity fails.
- **Control violation rate:** number of gold controls that a prediction treats as undecided or contradicts in a claimed interpretation, divided by all gold controls. Count each control at most once, even across several predictions. Silence and failed outputs are not violations; this is a false-ambiguity/contradiction measure, not a recall measure, and should be reported alongside category and issue metrics.

Use decision-level human judgment for semantic matches and log the per-spec decisions so scores can be reproduced. The rubric distinguishes syntactic grounding from semantic faithfulness; an exact substring is not by itself support. With only two records per domain/category cell, treat subgroup counts as descriptive, not population estimates. The examples are synthetic, limited to English and the recorded decision patterns, and not a private holdout against systems that have seen the public repository. Baseline/models, runtime settings and measured results belong to CS-16 under `evaluation/benchmarks/` and `evaluation/results/`; none are claimed here.

### Verify the freeze

From the repository root after the normal [development setup](DEVELOPMENT.md):

```bash
(cd evaluation/datasets/holdout && sha256sum -c SHA256SUMS)
.venv/bin/python -m pytest -q tests/evaluation/test_holdout.py
```

The digest is over the **exact checked-in UTF-8 bytes** of `holdout.json`, including the final LF. Do not hash a reserialized JSON value. The file includes sources and gold, both pinned by the digest. The focused test checks the digest against both the manifest and this guide and verifies that the sample and key agree with the frozen corpus. To regenerate the manifest only for an approved pre-benchmark correction, run `(cd evaluation/datasets/holdout && sha256sum holdout.json > SHA256SUMS)` and follow the re-freeze gate above. These checks never invoke a provider or benchmark.
