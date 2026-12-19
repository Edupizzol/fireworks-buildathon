"""Hypothesis property-based differential tests for CS-17."""

from __future__ import annotations

from hypothesis import HealthCheck, given, settings

from counterspec_backend.solver import Status

from differential_support import unknown_results, verify_spec
from hypothesis_strategies import (
    differential_spec,
    equivalent_numeric_spec,
    overflow_safety_spec,
)

COMMON_SETTINGS = dict(
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)


@settings(max_examples=60, **COMMON_SETTINGS)
@given(spec=differential_spec())
def test_hypothesis_random_programs_match_exhaustive_oracle(spec):
    _, results = verify_spec(spec)
    assert unknown_results(results) == ()


@settings(max_examples=40, **COMMON_SETTINGS)
@given(spec=equivalent_numeric_spec())
def test_hypothesis_equivalent_transforms(spec):
    exhaustive, results = verify_spec(spec)
    assert not exhaustive.unsafe_inputs
    assert unknown_results(results) == ()
    assert all(result.status is Status.EQUIVALENT_WITHIN_DOMAIN for result in results)
    assert all(not keys for keys in exhaustive.disagreements.values())


@settings(max_examples=40, **COMMON_SETTINGS)
@given(spec=overflow_safety_spec())
def test_hypothesis_overflow_safety_agrees(spec):
    exhaustive, results = verify_spec(spec)
    assert exhaustive.domain_size == 10
    assert unknown_results(results) == ()
