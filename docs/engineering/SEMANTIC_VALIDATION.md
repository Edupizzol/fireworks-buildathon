# CSL semantic validation and interpretation graph (CS-04)

Use `counterspec_backend.interpretations.CSLSemanticValidator()` as the CS-09
`semantic_validator` adapter. It validates an immutable `Specification` and
returns a `SemanticResult` (a `ValidatedSpecification` with a Python-only
`graph`). Failures use `AnalysisFailure` with CSL diagnostic codes and paths.
No solver or interpreter runs during validation.

- CS-01 checks local invariants (including zero divisors), bounded domains,
  reference existence/order/cycles, budgets, exact Unicode spans, and evidence
  references. CS-04 type-checks every definition and every output, including
  non-observable outputs, lazy operands and unreachable branches. Runtime
  numerical safety and equivalence remain with CS-03/05/29.
- Each candidate ID hashes canonical decisions and complete output ASTs, excluding
  the submitted ID. Map ordering, candidate ordering and renaming the submitted
  IDs do not change the selected candidates. IDs identify structure, not the
  source, input domain, authorization, or a comparison proof. Different
  decisions or ASTs remain separate; no algebraic rewrites are attempted.
- The graph has one node per retained candidate (with sorted submitted aliases)
  and one branch per declared ambiguity/option (with evidence IDs and edges to
  retained candidates, possibly none). Read evidence, assumptions, decisions
  and ASTs from the normalized specification. Duplicate count and IDs omitted
  by truncation are explicit graph metadata. Never treat an empty branch or a
  truncated result as exhaustion of all possible natural-language readings.

## Drafts and the wire boundary

Use `build_interpretation_graph(decoded_draft, *, deadline, provenance=None,
missing_facts=())` within the extractor before serializing CSL. Apply strict CSL
JSON decoding and extraction byte limits before calling it with provider data.
It checks at most 64 draft candidates, validates all of them (including ones
that will be omitted), deduplicates by decisions and output ASTs, retains up to
8 by stable ID, and checks the final combined bundle against CS-01's resource
budgets. The caller must carry `limitations` and normalized provenance forward
in `Extraction`; CS-09 cannot infer earlier truncation from a bounded bundle.
Oversized final wire envelopes remain invalid. Supply known absent facts as
`missing_facts`; the boundary rejects these rather than treating guesses as
assumptions, evidence or branches. The validator cannot discover omitted facts
from a well-formed AST; eliciting and grounding natural-language choices belongs
to extraction and review under the [taxonomy](../product/AMBIGUITY_TAXONOMY.md).

## Sidecar grounding

Exact source evidence is checked against its original span, and CS-09 compares
extracted `source` with the submitted text. A provenance record selects one
named root (definition or candidate/output), plus an optional path of zero-based
child indices: `arg`, `left/right`, or `condition/then/else` in that order. For
path-only records the first index selects a root from definitions in declared
order, then candidates in submitted order with each candidate's outputs sorted
by name. Path-only links are converted to named links before reordering. Paths
do not traverse `ref`; the final selected expression can be dereferenced for
checking a fact. Candidate links are rewritten to stable IDs, including links
from aliases. Links on omitted candidates are not emitted.

Threshold links verify an exact numeric constant against an explicit number
(including `$` to `USD_cent`); percentage rates verify a `ratio` constant or
`div_const(mul_const(...))` against an explicit percentage. Unsupported numeric
spellings or encodings are rejected as `invalid_provenance`. Unit, condition and
assumption links are checked for source/target integrity, not arbitrary prose
entailment. Neither a matching quote nor a matching number proves the author's
intent; provide precise spans and independently review the translation.
