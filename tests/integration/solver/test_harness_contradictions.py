"""Self-checks proving the CS-17 harness fails visibly on semantic contradictions."""

from __future__ import annotations

from dataclasses import replace

import pytest
import z3

from counterspec_backend.solver import Status
from counterspec_backend.solver import _compare as comparison

from deterministic_cases import DETERMINISTIC_CASES
from differential_support import verify_spec

CASES = dict(DETERMINISTIC_CASES)


def test_harness_fails_on_symbolic_concrete_contradiction(monkeypatch):
    spec = CASES["gt_vs_gte"]
    original = comparison.Compiler.outputs

    def corrupt(self, interpretation):
        outputs = original(self, interpretation)
        old = outputs["result"]
        outputs["result"] = replace(old, value=z3.Not(old.value))
        return outputs

    monkeypatch.setattr(comparison.Compiler, "outputs", corrupt)
    with pytest.raises(AssertionError):
        verify_spec(spec)


def test_harness_fails_on_false_equivalence(monkeypatch):
    spec = CASES["gt_vs_gte"]
    original = comparison.compare_pair

    def forge(spec, left, right, *, timeout_ms=2_000):
        result = original(spec, left, right, timeout_ms=timeout_ms)
        return replace(result, status=Status.EQUIVALENT_WITHIN_DOMAIN, counterexample=None)

    monkeypatch.setattr(comparison, "compare_pair", forge)
    with pytest.raises(AssertionError, match="contradicts exhaustive oracle"):
        verify_spec(spec)


def test_harness_fails_on_false_divergence(monkeypatch):
    spec = CASES["neg_vs_sub_zero"]
    original = comparison.compare_pair

    def forge(spec, left, right, *, timeout_ms=2_000):
        result = original(spec, left, right, timeout_ms=timeout_ms)
        return replace(result, status=Status.DIVERGENT, counterexample=None)

    monkeypatch.setattr(comparison, "compare_pair", forge)
    with pytest.raises(AssertionError):
        verify_spec(spec)
