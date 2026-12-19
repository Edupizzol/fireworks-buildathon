# Ambiguity taxonomy and annotation guide (CS-02)

Annotate a **decision**, not an entire document. An ambiguity needs at least two
supported readings of the same wording, holding known facts fixed. Identify an
input or situation where the readings could matter; this is not a solver proof.
Quote the smallest sufficient spans verbatim (all relevant clauses, including
exceptions); offsets in CSL are Unicode code points, end exclusive. Explain how
each reading follows from those clauses. Reject readings that contradict any
explicit wording. Do not manufacture alternatives by changing a number, unit,
comparator, rounding mode, or policy that the source fixes.

| Label | Include | Exclude / example |
| --- | --- | --- |
| `boundary_inclusion` | A stated cutoff whose equality case has two defensible readings. | “Eligible at the 40-hour cutoff” leaves the endpoint open; “over 40 hours” excludes 40 and “at least 40” includes it. |
| `operation_ordering` | Two operations or checks whose relative order is not fixed. | Checkout can assess shipping on the subtotal before or after discounts; “after all discounts” settles it. Use the more specific rounding label when quantization is the operation at issue. |
| `rounding_position` | Quantize before vs after a specified calculation or check. | Compare raw vs displayed grade to the pass mark; an unstated tie-breaking mode is not another position. |
| `percentage_composition` | Add percentages on a common basis vs apply the second rate to an adjusted basis. | Weekend premium on base pay vs overtime-adjusted pay. Do not vary the explicitly given rates. |
| `boolean_grouping` | Two plausible scopes of the same connectives. | “A or B and C” may mean `(A or B) and C` or `A or (B and C)` in prose; do not split an explicitly parenthesized condition. |
| `rule_precedence` | Overlapping rules prescribe conflicting outcomes and either could override. | If an active promotion waives shipping but remote delivery requires a surcharge, ask which wins for remote promotional orders; “even during promotions” settles precedence. |
| `missing_information` | Execution needs a fact the source does not supply. | “Apply the weekend bonus” without a rate: ask for the rate, do not propose guessed rates. |
| `explicit_requirement` | Wording or authoritative clarification settles the decision. | “Minimum grade of 7.0” includes 7.0 for the grade being compared; rounding position can still be ambiguous. |
| `unsupported_requirement` | The requested behavior cannot be represented faithfully in bounded, pure CSL v1. | Fetching a live exchange rate is not a rounding ambiguity or a missing numeric literal; supply a separate supported requirement before formalizing. |

An **assumption** is separately recorded context with its origin (fixture,
source, or user confirmation), not evidence of ambiguity and not permission to
fill a missing fact. Fixture bounds and rounding conventions may be fixed for
reproducible math without implying that a live user chose them. An explicit
source rule may be repeated in fixture assumptions; classify it from the text.

## Development data and review

[Worked annotations](../../evaluation/datasets/dev/ambiguity_taxonomy.json) are
public development material only. The three CS-01 references reuse exact source
text by path; their mathematical fixtures/oracles are unchanged. Additional
controls are synthetic and not policy advice. Do not copy or paraphrase these
into CS-14's held-out set, use holdout feedback to revise them, or train on the
holdout. Mechanical overlap tests do not detect paraphrases: curate independently.

Review checklist (human sign-off pending): compare all three CS-01 fixtures;
check strict “over” versus inclusive “minimum,” grade rounding before/after
comparison, shipping basis versus percentage stacking, and the weekend premium
basis versus the missing-rate control. Check that each negative control creates
no competing candidates and that fixture-only conventions remain assumptions.
