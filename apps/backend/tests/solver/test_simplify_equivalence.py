from itertools import product
from pathlib import Path

import pytest
from counterspec_contracts import ast, validate_spec

from counterspec_backend import engine, solver
from counterspec_backend.engine import simplify_specification

FIXTURES = Path(__file__).resolve().parents[4] / "tests/fixtures/csl/valid"
NAMES = ("education_grade_rounding", "checkout_discount_shipping", "employment_overtime_weekend")


def _prefix_expr(expr: ast.Expr, prefix: str) -> ast.Expr:
    if isinstance(expr, ast.RefExpr):
        return expr.model_copy(update={"id": prefix + expr.id})
    updates = {}
    for field in ("arg", "left", "right", "condition", "then_expr", "else_expr"):
        child = getattr(expr, field, None)
        if child is not None:
            updates[field] = _prefix_expr(child, prefix)
    return expr.model_copy(update=updates) if updates else expr


def _merged_comparison_spec(original, simplified):
    payload = original.model_dump(mode="json", exclude_none=True)
    payload["definitions"] = [
        {"id": f"orig__{item.id}", "expr": _prefix_expr(item.expr, "orig__").model_dump(mode="json")}
        for item in original.definitions
    ] + [
        {"id": f"simp__{item.id}", "expr": _prefix_expr(item.expr, "simp__").model_dump(mode="json")}
        for item in simplified.definitions
    ]
    payload["ambiguities"] = []
    original_interp, simplified_interp = original.interpretations[0], simplified.interpretations[0]
    payload["interpretations"] = [
        {"id": "original", "decisions": {}, "results": {
            name: _prefix_expr(expr, "orig__").model_dump(mode="json")
            for name, expr in original_interp.results.items()
        }},
        {"id": "simplified", "decisions": {}, "results": {
            name: _prefix_expr(expr, "simp__").model_dump(mode="json")
            for name, expr in simplified_interp.results.items()
        }},
    ]
    return validate_spec(payload)


def _input_grid(spec):
    names = sorted(spec.inputs)
    choices = []
    for name in names:
        decl = spec.inputs[name]
        domain = spec.domains[name]
        if decl.kind == "bool":
            choices.append([False, True])
        else:
            values = {domain.min, domain.min + 1, (domain.min + domain.max) // 2, domain.max - 1, domain.max}
            if name == "grade":
                values.update(value for value in (690, 695, 699, 700, 705) if domain.min <= value <= domain.max)
            choices.append(sorted(values))
    for values in product(*choices):
        yield dict(zip(names, values))


@pytest.mark.parametrize("name", NAMES)
def test_simplified_specification_is_symbolically_equivalent_to_original(name):
    spec = validate_spec((FIXTURES / f"{name}.json").read_text())
    result = simplify_specification(spec)
    merged = _merged_comparison_spec(result.original, result.simplified)
    pair = solver.compare_pair(merged, "original", "simplified", timeout_ms=2_000)
    assert pair.status is solver.Status.EQUIVALENT_WITHIN_DOMAIN


@pytest.mark.parametrize("name", NAMES)
def test_simplified_specification_matches_original_on_concrete_inputs(name):
    spec = validate_spec((FIXTURES / f"{name}.json").read_text())
    result = simplify_specification(spec)
    for interpretation in spec.interpretations:
        for inputs in _input_grid(spec):
            try:
                expected = engine.evaluate(result.original, interpretation.id, inputs).outputs
            except engine.EvaluationError as exc:
                with pytest.raises(engine.EvaluationError) as actual:
                    engine.evaluate(result.simplified, interpretation.id, inputs)
                assert actual.value.issue.code is exc.issue.code
            else:
                actual = engine.evaluate(result.simplified, interpretation.id, inputs).outputs
                assert actual == expected


@pytest.mark.parametrize("name", NAMES)
def test_solver_toggle_does_not_mutate_original_and_preserves_pair_status(name):
    spec = validate_spec((FIXTURES / f"{name}.json").read_text())
    before = spec.model_dump(mode="json", exclude_none=True)
    left, right = (item.id for item in spec.interpretations[:2])
    baseline = solver.compare_pair(spec, left, right, timeout_ms=2_000)
    simplified = solver.compare_pair(spec, left, right, timeout_ms=2_000, simplify=True)
    assert simplified.status is baseline.status
    assert spec.model_dump(mode="json", exclude_none=True) == before
    if simplified.counterexample is not None:
        inputs = dict(simplified.counterexample.inputs)
        a = engine.evaluate(spec, left, inputs).outputs
        b = engine.evaluate(spec, right, inputs).outputs
        assert any(a[observable] != b[observable] for observable in spec.observables)
