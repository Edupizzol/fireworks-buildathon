# Ambiguity taxonomy and annotation guide (CS-02)

Annotate a **decision**, not an entire document. An ambiguity needs at least two
supported readings of the same wording, holding known facts fixed. Identify an
input or situation where the readings could matter; this is not a solver proof.
Quote the smallest sufficient spans verbatim (all relevant clauses, including
exceptions); offsets in CSL are Unicode code points, end exclusive. Explain how
each reading follows from those clauses. Reject readings that contradict any
explicit wording. Do not manufacture alternatives by changing a number, unit,
comparator, rounding mode, or policy that the source fixes.

The taxonomy has nine categories: six ambiguity labels and three control or
abstention labels. A `missing_information` entry has no competing readings; an
`unsupported_requirement` is outside the CSL v1 capability boundary; an
`explicit_requirement` is settled and must not be presented as a competing
choice.

| Label | Definition (include when) | Exclude when | Example |
| --- | --- | --- | --- |
| `boundary_inclusion` | A stated cutoff whose equality case has two defensible readings. | The source fixes strictness (`over`/`more than` vs `at least`/`minimum`). | “Eligible at the 40-hour cutoff” leaves 40 open; “over 40 hours” excludes 40 and “at least 40” includes it. |
| `operation_ordering` | Two operations or checks whose relative order is not fixed. | The text fixes the order (“after all discounts”), or the issue is quantization (use `rounding_position`). | Checkout can assess shipping on the subtotal before or after discounts; “after all discounts” settles it. |
| `rounding_position` | Quantize before vs after a specified calculation or check. | The comparison basis is fixed, or the only open question is tie-breaking mode (not another position). | Compare raw vs displayed grade to the pass mark; an unstated tie-breaking mode is not another position. |
| `percentage_composition` | Add percentages on a common basis vs apply the second rate to an adjusted basis. | The source fixes the basis or one of the rates; do not vary explicitly given rates. | Weekend premium on base pay vs overtime-adjusted pay. |
| `boolean_grouping` | Two plausible scopes of the same connectives. | The text explicitly parenthesizes or otherwise fixes the grouping. | “A or B and C” may mean `(A or B) and C` or `A or (B and C)` in prose. |
| `rule_precedence` | Overlapping rules prescribe conflicting outcomes and either could override. | An explicit override clause settles priority (“even during promotions”). | If an active promotion waives shipping but remote delivery requires a surcharge, ask which wins for remote promotional orders. |
| `missing_information` | Execution needs a fact the source does not supply. | The fact is derivable, the issue is competing readings of stated wording, or the behavior is outside CSL v1. | “Apply the weekend bonus” without a rate: ask for the rate; do not propose guessed rates. |
| `explicit_requirement` | Wording or authoritative clarification settles the decision (including explicit controls). | The wording leaves a genuine competing reading; do not force this label over an ambiguity. | “Minimum grade of 7.0” includes 7.0 for the grade being compared; rounding position can still be ambiguous. |
| `unsupported_requirement` | The requested behavior cannot be represented faithfully in bounded, pure CSL v1. | The behavior is representable but under-specified (`missing_information`) or has competing readings (an ambiguity). | Fetching a live exchange rate is not a rounding ambiguity or a missing numeric literal; supply a separate supported requirement before formalizing. |

An **assumption** is separately recorded context with its origin (fixture,
source, or user confirmation), not evidence of ambiguity and not permission to
fill a missing fact. Fixture bounds and rounding conventions may be fixed for
reproducible math without implying that a live user chose them. An explicit
source rule may be repeated in fixture assumptions; classify it from the text.

## CS-01 fixture cross-check

The three CS-01 fixtures are the reference semantics for the development
examples that reuse them. Their source text is reused by path in
[`ambiguity_taxonomy.json`](../../evaluation/datasets/dev/ambiguity_taxonomy.json);
the mathematical fixtures and oracles are unchanged.

| CS-01 fixture | Fixture decision (options) | Taxonomy label | Development example |
| --- | --- | --- | --- |
| `checkout_discount_shipping.json` | `stacking` (`additive` / `sequential`) | `percentage_composition` | `shop-stack` |
| `checkout_discount_shipping.json` | `shipping_timing` (`before_discounts` / `after_discounts`) | `operation_ordering` | `shop-order` |
| `checkout_discount_shipping.json` | “over $100” (fixture assumption `strict_threshold` repeats the source rule) | `explicit_requirement` | `shop-over` |
| `education_grade_rounding.json` | `timing` (`round_first` / `compare_first`) | `rounding_position` | `edu-round` |
| `education_grade_rounding.json` | “minimum grade of 7.0” | `explicit_requirement` | `edu-min` |
| `employment_overtime_weekend.json` | `weekend_basis` (`base_pay` / `pay_including_overtime`) | `percentage_composition` | `work-basis` |
| `employment_overtime_weekend.json` | “50% premium” | `explicit_requirement` | `work-rate-fixed` |

Fixture-only conventions remain assumptions, not taxonomy labels: for example,
`separate_floor` and `shipping_basis` in checkout, `ties` in education, and
`floor_each` in employment. The development domain name `checkout` corresponds
to the issue’s e-commerce checkout reference domain; the CS-14 holdout uses
`e-commerce`.

## Development data and review

[Worked annotations](../../evaluation/datasets/dev/ambiguity_taxonomy.json) are
public development material only. They contain 16 examples across `checkout`,
`education`, and `employment`: 7 ambiguity examples covering all six ambiguity
labels, plus 3 `explicit_requirement` controls, 3 `missing_information`
controls, and 3 `unsupported_requirement` controls. Each ambiguity example has
two competing readings; each control has no competing readings; every evidence
quote is verbatim. Additional synthetic examples and controls are not policy
advice.

Do not copy or paraphrase these into CS-14's held-out set, use holdout feedback
to revise them, or train on the holdout. Mechanical overlap tests do not detect
paraphrases: curate independently.

## Human cross-review checklist (CS-02, Eduardo)

Status: **pending**. Automated checks below pass; the human cross-review against
the three CS-01 fixtures and the manual boundary-case review remain open.

- [ ] **Taxonomy coverage.** Confirm the table above covers all nine required
  categories with definitions, inclusion/exclusion rules, and examples: six
  ambiguity labels (`boundary_inclusion`, `operation_ordering`,
  `rounding_position`, `percentage_composition`, `boolean_grouping`,
  `rule_precedence`) and three control/abstention labels (`explicit_requirement`,
  `missing_information`, `unsupported_requirement`).
- [ ] **Checkout fixture.** Confirm `stacking` maps to `percentage_composition`
  (`shop-stack`), `shipping_timing` maps to `operation_ordering` (`shop-order`),
  and “over $100” is `explicit_requirement` (`shop-over`). Confirm fixture-only
  conventions (`separate_floor`, `shipping_basis`) remain assumptions.
- [ ] **Education fixture.** Confirm `timing` maps to `rounding_position`
  (`edu-round`), “minimum grade of 7.0” is `explicit_requirement` (`edu-min`),
  and the tie-breaking convention (`ties`) is an assumption.
- [ ] **Employment fixture.** Confirm `weekend_basis` maps to
  `percentage_composition` (`work-basis`), the fixed 50% overtime rate is
  `explicit_requirement` (`work-rate-fixed`), and `floor_each` is an assumption.
- [ ] **Boundary cases.** Confirm explicit strictness (“over $100”), explicit
  inclusivity (“minimum grade of 7.0”), and an open cutoff (“at the 40-hour
  cutoff”, `work-cutoff`) are classified consistently and no explicit wording is
  contradicted to manufacture a reading.
- [ ] **Development controls.** Confirm the 16 development examples have 3
  domains, 3 `explicit_requirement` controls, 3 `missing_information` controls,
  and 3 `unsupported_requirement` controls; each control has no competing
  readings; every evidence quote is verbatim; and fixture-only conventions
  remain assumptions.
- [ ] **Split hygiene.** Confirm the development examples do not copy or
  paraphrase the CS-14 holdout. Mechanical exact/normalized overlap checks pass;
  paraphrase separation requires human curation.
- [ ] **Sign-off.** Record reviewer, date, and any corrections in this section or
  issue #2. If development data changes, rerun the deterministic commands in the
  verification record below.

## Verification record (2026-12-20)

Observed from the repository root:

| Command | Observed result |
| --- | --- |
| `(cd evaluation/datasets/holdout && sha256sum -c SHA256SUMS)` | `holdout.json: OK` |
| `.venv/bin/python -m pytest -q apps/backend/tests/interpretations/test_taxonomy.py` | `2 passed in 0.08s` |
| `.venv/bin/python -m pytest -q tests/evaluation/test_holdout.py apps/backend/tests/interpretations/test_taxonomy.py` | `11 passed in 0.13s` |
| `UV_CACHE_DIR=/tmp/cs07-uv-cache uv run --locked --offline --package counterspec-backend pytest -q apps/backend/tests/interpretations/test_taxonomy.py tests/evaluation/test_holdout.py` | `11 passed in 0.15s` |

Read-only audit confirmed the development dataset has 16 examples, all nine
labels, and 3 domains; the three CS-01 fixtures map to the development examples
as shown above; and the frozen holdout has 30 examples, 10 per domain and 2 per
category per domain, with SHA-256
`0b2e0ec9c97715554df442739dd15969b6701cfa0136dfeaa997dbfb582ac350` matching
`SHA256SUMS` and [EVALUATION.md](../engineering/EVALUATION.md). Automated checks
verify structure, evidence occurrence, label coverage, and exact/normalized
overlap; they do not establish semantic soundness or human sign-off. Human
cross-review remains pending.
