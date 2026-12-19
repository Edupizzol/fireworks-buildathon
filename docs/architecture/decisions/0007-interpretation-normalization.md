# 0007: Normalize candidate structure before analysis

- **Status:** Accepted
- **Date:** 2026-12-18

CS-01 bounds the executable envelope, while extraction may propose a larger
pool. CS-04 validates each draft candidate, deduplicates structurally, selects
by stable ID, and then validates the bounded bundle. IDs depend on decisions
and output ASTs, not submitted names. Keep option edges and evidence in the
interpretation graph; do not conflate structural deduplication with CS-05/29
proofs or source interpretation with missing-fact resolution.

CS-09 retains the existing validator protocol and may use the validator's
normalized provenance instead of the original sidecar so links survive alias
removal. The argument and HTTP schemas do not change. The graph stays in-process;
stateless round trips can reconstruct the executable core, not discarded
candidates or their history. The extractor forwards truncation explicitly.
