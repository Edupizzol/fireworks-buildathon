"""Exhaustive small-domain differential tests across CS-03, CS-05, and enumeration."""

from __future__ import annotations

import pytest

from counterspec_backend.solver import Status
from counterspec_contracts import EXPR_NODE_TYPES, ROUNDING_MODES

from deterministic_cases import DETERMINISTIC_CASES
from differential_support import (
    expression_coverage,
    summarize,
    unknown_results,
    verify_spec,
)

CASES = dict(DETERMINISTIC_CASES)


def test_deterministic_pairs_triangulate_with_zero_unknown():
    observations = []
    for name, spec in DETERMINISTIC_CASES:
        exhaustive, results = verify_spec(spec)
        assert unknown_results(results) == (), f"{name} produced UNKNOWN"
        observations.append((exhaustive, results))

    metrics = summarize(observations)
    assert len(DETERMINISTIC_CASES) >= 20
    assert metrics.programs == len(DETERMINISTIC_CASES)
    assert metrics.pairs == metrics.divergent + metrics.equivalent + metrics.unsafe + metrics.unknown
    assert metrics.unknown == 0
    assert metrics.witness_replays == metrics.divergent
    assert metrics.divergent > 0
    assert metrics.equivalent > 0
    assert metrics.unsafe > 0

    operators, modes = expression_coverage(spec for _, spec in DETERMINISTIC_CASES)
    assert operators == frozenset(EXPR_NODE_TYPES)
    assert modes == frozenset(ROUNDING_MODES)


def _x_values(exhaustive, pair=("A", "B")):
    return sorted({
        int(dict(exhaustive.input_by_key[key])["x"])
        for key in exhaustive.disagreements[pair]
    })


def _d_values(exhaustive, pair=("A", "B")):
    return sorted({
        int(dict(exhaustive.input_by_key[key])["d"])
        for key in exhaustive.disagreements[pair]
    })


def test_rounding_tie_disagreement_sets():
    exhaustive, results = verify_spec(CASES["round_half_up_vs_half_even"])
    result = results[0]
    assert result.status is Status.DIVERGENT
    assert _x_values(exhaustive) == [-5, 5]
    assert result.counterexample is not None
    assert result.counterexample.inputs["x"] in (-5, 5)

    exhaustive, results = verify_spec(CASES["round_step_four_ties"])
    assert results[0].status is Status.DIVERGENT
    assert _x_values(exhaustive) == [-10, -2, 2, 10]

    exhaustive, results = verify_spec(CASES["round_floor_vs_truncate"])
    assert results[0].status is Status.DIVERGENT
    assert _x_values(exhaustive) == [
        -15, -14, -13, -12, -11, -9, -8, -7, -6, -5, -4, -3, -2, -1,
    ]


def test_decimal_scale_disagreement_sets():
    exhaustive, results = verify_spec(CASES["div_const_decimal_scale_down_modes"])
    assert results[0].status is Status.DIVERGENT
    assert _d_values(exhaustive) == [
        -9, -8, -7, -6, -5, -4, -3, -2, -1, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19,
    ]

    exhaustive, results = verify_spec(CASES["decimal_scale_1_to_2_ties"])
    assert results[0].status is Status.DIVERGENT
    assert _d_values(exhaustive) == [-9, -5, -1, 1, 5, 9]

    exhaustive, results = verify_spec(CASES["decimal_scale_6_to_5_ties"])
    assert results[0].status is Status.DIVERGENT
    assert _d_values(exhaustive) == [-10, 10]


@pytest.mark.parametrize("name", ["gt_vs_gte", "lt_vs_lte"])
def test_strict_nonstrict_boundary_disagreement(name):
    exhaustive, results = verify_spec(CASES[name])
    assert results[0].status is Status.DIVERGENT
    assert _x_values(exhaustive) == [0]


def test_multiple_observables_and_unobserved_differences():
    exhaustive, results = verify_spec(CASES["multiple_observables_divergent"])
    result = results[0]
    assert result.status is Status.DIVERGENT
    assert result.counterexample is not None
    assert result.counterexample.differing_observables == ("passed",)
    assert _x_values(exhaustive) == [0]

    exhaustive, results = verify_spec(CASES["multiple_observables_unobserved_difference"])
    assert results[0].status is Status.EQUIVALENT_WITHIN_DOMAIN
    assert exhaustive.disagreements[("A", "B")] == frozenset()
    # Concrete outputs still differ on the unobserved output.
    sample = next(iter(exhaustive.concrete_outputs.values()))
    assert sample["A"]["hidden"] != sample["B"]["hidden"]


def test_multi_interpretation_pair_statuses():
    _, results = verify_spec(CASES["multi_interpretation_pairs"])
    statuses = {tuple(sorted(result.interpretation_ids)): result.status for result in results}
    assert statuses == {
        ("A", "B"): Status.EQUIVALENT_WITHIN_DOMAIN,
        ("A", "C"): Status.DIVERGENT,
        ("B", "C"): Status.DIVERGENT,
    }
    assert len(results) == 3


@pytest.mark.parametrize("name,expected", [
    ("path_sensitive_ite_safe", Status.EQUIVALENT_WITHIN_DOMAIN),
    ("path_sensitive_and_safe", Status.EQUIVALENT_WITHIN_DOMAIN),
    ("path_sensitive_or_safe", Status.EQUIVALENT_WITHIN_DOMAIN),
    ("implies_eager_unsafe", Status.UNSAFE_EVALUATION),
    ("xor_eager_unsafe", Status.UNSAFE_EVALUATION),
    ("ite_unsafe_condition", Status.UNSAFE_EVALUATION),
    ("ite_unsafe_arm", Status.UNSAFE_EVALUATION),
    ("overflow_partial_domain", Status.UNSAFE_EVALUATION),
    ("unobserved_output_unsafe", Status.UNSAFE_EVALUATION),
    ("min_safe_int_neg_abs_safe", Status.EQUIVALENT_WITHIN_DOMAIN),
    ("min_safe_int_underflow_unsafe", Status.UNSAFE_EVALUATION),
])
def test_path_sensitive_and_boundary_safety(name, expected):
    exhaustive, results = verify_spec(CASES[name])
    assert all(result.status is expected for result in results)
    if expected is Status.UNSAFE_EVALUATION:
        assert exhaustive.unsafe_inputs
        assert all(result.counterexample is None for result in results)
    else:
        assert not exhaustive.unsafe_inputs
