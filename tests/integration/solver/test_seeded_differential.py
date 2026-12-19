"""Deterministic seeded differential sweep for CS-17."""

from __future__ import annotations

from counterspec_contracts import EXPR_NODE_TYPES, ROUNDING_MODES

from differential_support import expression_coverage, summarize, unknown_results, verify_spec
from random_programs import generate_programs

SEEDED_PROGRAM_COUNT = 64
SEEDED_BASE_SEED = 17_000


def test_seeded_generator_is_deterministic():
    first = generate_programs(8, base_seed=SEEDED_BASE_SEED)
    second = generate_programs(8, base_seed=SEEDED_BASE_SEED)
    assert [name for name, _ in first] == [name for name, _ in second]
    assert [spec.to_json() for _, spec in first] == [spec.to_json() for _, spec in second]


def test_seeded_sweep_triangulates_with_zero_unknown():
    programs = generate_programs(SEEDED_PROGRAM_COUNT, base_seed=SEEDED_BASE_SEED)
    observations = []
    for name, spec in programs:
        exhaustive, results = verify_spec(spec)
        assert unknown_results(results) == (), f"{name} produced UNKNOWN"
        observations.append((exhaustive, results))

    metrics = summarize(observations)
    assert metrics.programs == SEEDED_PROGRAM_COUNT
    assert metrics.unknown == 0
    assert metrics.witness_replays == metrics.divergent
    assert metrics.divergent > 0
    assert metrics.equivalent > 0

    operators, modes = expression_coverage(spec for _, spec in programs)
    assert operators == frozenset(EXPR_NODE_TYPES)
    assert modes == frozenset(ROUNDING_MODES)
