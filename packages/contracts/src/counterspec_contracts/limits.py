"""Explicit resource limits for the CSL v1 contract.

These are conservative starting budgets for the first release. They are part of
the contract so that every consumer enforces the same bounds.
"""

from __future__ import annotations

MAX_INPUTS = 8
MAX_OUTPUTS = 8
MAX_INTERPRETATIONS = 8
MAX_AMBIGUITIES = 8
MAX_ASSUMPTIONS = 32
MAX_EVIDENCE = 64
MAX_DEFINITIONS = 128
MAX_EXPR_NODES = 256
MAX_EXPR_DEPTH = 24
MAX_JSON_DEPTH = 64
MAX_SCALE = 6
MAX_SOURCE_LENGTH = 10_000
MAX_TEXT_LENGTH = 2_000
MAX_IDENTIFIER_LENGTH = 64
MAX_UNIT_LENGTH = 64
MAX_PROVENANCE_RECORDS = 256

# JSON safe integer range: values outside this range cannot be represented
# exactly by all JSON consumers (notably JavaScript numbers).
MAX_SAFE_INT = (1 << 53) - 1
MIN_SAFE_INT = -MAX_SAFE_INT
