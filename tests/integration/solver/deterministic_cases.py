from counterspec_contracts import MAX_SAFE_INT, MIN_SAFE_INT, Specification

from differential_support import (
    BOOL_DECL,
    INT_DECL,
    abs_,
    binary,
    ceil_,
    const,
    const_bool,
    dec_decl,
    div_const,
    floor_,
    ite,
    make_spec,
    mul_const,
    neg,
    not_,
    pair_spec,
    ref,
    round_,
    var,
)


def add(left, right):
    return binary("add", left, right)


def sub(left, right):
    return binary("sub", left, right)


def min_(left, right):
    return binary("min", left, right)


def max_(left, right):
    return binary("max", left, right)


def and_(left, right):
    return binary("and", left, right)


def or_(left, right):
    return binary("or", left, right)


def implies(left, right):
    return binary("implies", left, right)


def xor(left, right):
    return binary("xor", left, right)


def eq(left, right):
    return binary("eq", left, right)


def neq(left, right):
    return binary("neq", left, right)


def gt(left, right):
    return binary("gt", left, right)


def gte(left, right):
    return binary("gte", left, right)


def lt(left, right):
    return binary("lt", left, right)


def lte(left, right):
    return binary("lte", left, right)


def _int_profile(
    x_bounds: tuple[int, int] = (-5, 5),
    *,
    y_bounds: tuple[int, int] | None = None,
    flag: bool = True,
    other: bool = False,
) -> tuple[dict[str, dict[str, object]], dict[str, dict[str, int]]]:
    inputs: dict[str, dict[str, object]] = {"x": INT_DECL}
    domains: dict[str, dict[str, int]] = {"x": {"min": x_bounds[0], "max": x_bounds[1]}}
    if y_bounds is not None:
        inputs["y"] = INT_DECL
        domains["y"] = {"min": y_bounds[0], "max": y_bounds[1]}
    if flag:
        inputs["flag"] = BOOL_DECL
        domains["flag"] = {}
    if other:
        inputs["other"] = BOOL_DECL
        domains["other"] = {}
    return inputs, domains


def _decimal_profile(
    bounds: tuple[int, int] = (-10, 10), *, scale: int = 2, flag: bool = True,
) -> tuple[dict[str, dict[str, object]], dict[str, dict[str, int]]]:
    inputs: dict[str, dict[str, object]] = {"d": dec_decl(scale)}
    domains: dict[str, dict[str, int]] = {"d": {"min": bounds[0], "max": bounds[1]}}
    if flag:
        inputs["flag"] = BOOL_DECL
        domains["flag"] = {}
    return inputs, domains


def _pair(
    left: dict[str, object],
    right: dict[str, object],
    *,
    x_bounds: tuple[int, int] = (-5, 5),
    y_bounds: tuple[int, int] | None = None,
    output: dict[str, object] = INT_DECL,
    flag: bool = True,
    other: bool = False,
    definitions: tuple[tuple[str, dict[str, object]], ...] = (),
) -> Specification:
    inputs, domains = _int_profile(x_bounds, y_bounds=y_bounds, flag=flag, other=other)
    return pair_spec(left, right, inputs=inputs, domains=domains, output=output, definitions=definitions)


def _bool_pair(
    left: dict[str, object],
    right: dict[str, object],
    *,
    other: bool = False,
    x_bounds: tuple[int, int] | None = None,
    definitions: tuple[tuple[str, dict[str, object]], ...] = (),
) -> Specification:
    if x_bounds is None:
        inputs: dict[str, dict[str, object]] = {"flag": BOOL_DECL}
        domains: dict[str, dict[str, int]] = {"flag": {}}
        if other:
            inputs["other"] = BOOL_DECL
            domains["other"] = {}
    else:
        inputs, domains = _int_profile(x_bounds, flag=True, other=other)
    return pair_spec(left, right, inputs=inputs, domains=domains, output=BOOL_DECL, definitions=definitions)


def _decimal_pair(
    left: dict[str, object],
    right: dict[str, object],
    *,
    bounds: tuple[int, int] = (-10, 10),
    scale: int = 2,
    output: dict[str, object] | None = None,
    definitions: tuple[tuple[str, dict[str, object]], ...] = (),
) -> Specification:
    inputs, domains = _decimal_profile(bounds, scale=scale)
    return pair_spec(
        left, right, inputs=inputs, domains=domains,
        output=output or dec_decl(scale), definitions=definitions,
    )


X = var("x")
Y = var("y")
FLAG = var("flag")
OTHER = var("other")
D = var("d")
ZERO = const(0)
ONE = const(1)
TRUE = const_bool(True)
FALSE = const_bool(False)
M = MAX_SAFE_INT


def _build_cases() -> tuple[tuple[str, Specification], ...]:
    cases: list[tuple[str, Specification]] = []

    # Arithmetic, unary numeric operations, and negative values.
    cases.append(("neg_vs_sub_zero", _pair(neg(X), sub(ZERO, X))))
    cases.append(("abs_neg_equivalence", _pair(abs_(neg(X)), abs_(X))))
    cases.append(("mul_const_vs_add", _pair(mul_const(X, 2), add(X, X))))
    cases.append(("mul_const_zero", _pair(mul_const(X, 0), ZERO)))
    cases.append(("mul_const_negative_equiv", _pair(mul_const(X, -3), neg(mul_const(X, 3)))))
    cases.append((
        "add_sub_multi_operator",
        _pair(
            add(sub(mul_const(X, 2), Y), ONE),
            sub(add(X, X), sub(Y, ONE)),
            x_bounds=(-4, 4), y_bounds=(-2, 2),
        ),
    ))
    cases.append((
        "min_vs_ite_lte",
        _pair(min_(X, Y), ite(lte(X, Y), X, Y), x_bounds=(-4, 4), y_bounds=(-2, 2)),
    ))
    cases.append((
        "max_vs_ite_gte",
        _pair(max_(X, Y), ite(gte(X, Y), X, Y), x_bounds=(-4, 4), y_bounds=(-2, 2)),
    ))
    cases.append(("abs_vs_ite_lt", _pair(abs_(X), ite(lt(X, ZERO), neg(X), X))))

    # All five rounding modes, tie boundaries, and negative values.
    cases.append((
        "round_half_up_vs_half_even",
        _pair(round_(X, 10, "HALF_UP"), round_(X, 10, "HALF_EVEN"), x_bounds=(-15, 15)),
    ))
    cases.append((
        "round_floor_vs_truncate",
        _pair(round_(X, 10, "FLOOR"), round_(X, 10, "TRUNCATE"), x_bounds=(-15, 15)),
    ))
    cases.append((
        "floor_vs_round_floor",
        _pair(floor_(X, 10), round_(X, 10, "FLOOR"), x_bounds=(-15, 15)),
    ))
    cases.append((
        "ceil_vs_round_ceil",
        _pair(ceil_(X, 10), round_(X, 10, "CEIL"), x_bounds=(-15, 15)),
    ))
    cases.append((
        "floor_vs_ceil",
        _pair(floor_(X, 4), ceil_(X, 4), x_bounds=(-10, 10)),
    ))
    cases.append((
        "round_step_four_ties",
        _pair(round_(X, 4, "HALF_UP"), round_(X, 4, "HALF_EVEN"), x_bounds=(-10, 10)),
    ))
    cases.append((
        "div_const_int_modes",
        _pair(div_const(X, 2, 0, "HALF_UP"), div_const(X, 2, 0, "HALF_EVEN"), x_bounds=(-15, 15)),
    ))
    cases.append((
        "div_const_int_floor_vs_truncate",
        _pair(div_const(X, 3, 0, "FLOOR"), div_const(X, 3, 0, "TRUNCATE"), x_bounds=(-15, 15)),
    ))
    cases.append((
        "decimal_rounding_position",
        _decimal_pair(
            add(div_const(D, 2, 1, "HALF_UP"), const(1, dec_decl(1))),
            div_const(add(D, const(2, dec_decl(2))), 2, 1, "HALF_UP"),
            bounds=(-20, 20), scale=2, output=dec_decl(1),
        ),
    ))
    cases.append((
        "div_const_decimal_scale_down_modes",
        _decimal_pair(
            div_const(D, 2, 1, "HALF_UP"),
            div_const(D, 2, 1, "FLOOR"),
            bounds=(-20, 20), scale=2, output=dec_decl(1),
        ),
    ))
    cases.append((
        "div_const_decimal_scale_up_equiv",
        _decimal_pair(
            div_const(D, 2, 4, "HALF_EVEN"),
            div_const(div_const(D, 1, 4, "FLOOR"), 2, 4, "FLOOR"),
            bounds=(-10, 10), scale=2, output=dec_decl(4),
        ),
    ))
    cases.append((
        "div_const_scale_roundtrip",
        _decimal_pair(
            div_const(mul_const(D, 2), 2, 2, "HALF_EVEN"),
            D,
            bounds=(-10, 10), scale=2,
        ),
    ))

    # Strict/non-strict comparisons, boolean compositions, and conditionals.
    cases.append(("gt_vs_gte", _bool_pair(gt(X, ZERO), gte(X, ZERO), x_bounds=(-5, 5))))
    cases.append(("lt_vs_lte", _bool_pair(lt(X, ZERO), lte(X, ZERO), x_bounds=(-5, 5))))
    cases.append(("gt_vs_not_lte", _bool_pair(gt(X, ZERO), not_(lte(X, ZERO)), x_bounds=(-5, 5))))
    cases.append((
        "gte_vs_gt_or_eq",
        _bool_pair(gte(X, ZERO), or_(gt(X, ZERO), eq(X, ZERO)), x_bounds=(-5, 5)),
    ))
    cases.append((
        "implies_vs_or_not",
        _bool_pair(implies(FLAG, OTHER), or_(not_(FLAG), OTHER), other=True),
    ))
    cases.append((
        "demorgan_not_and",
        _bool_pair(not_(and_(FLAG, OTHER)), or_(not_(FLAG), not_(OTHER)), other=True),
    ))
    cases.append((
        "xor_vs_neq_bool",
        _bool_pair(xor(FLAG, OTHER), neq(FLAG, OTHER), other=True),
    ))
    cases.append((
        "xor_vs_neq_bool_const",
        _bool_pair(xor(FLAG, TRUE), neq(FLAG, TRUE)),
    ))
    cases.append((
        "and_vs_or_bool",
        _bool_pair(and_(FLAG, OTHER), or_(FLAG, OTHER), other=True),
    ))
    cases.append(("not_vs_identity_bool", _bool_pair(not_(FLAG), FLAG)))
    cases.append((
        "boolean_multi_composition_equiv",
        _bool_pair(
            implies(and_(FLAG, OTHER), gt(X, ZERO)),
            or_(not_(FLAG), or_(not_(OTHER), gt(X, ZERO))),
            other=True, x_bounds=(-5, 5),
        ),
    ))
    cases.append((
        "ite_boolean_equiv",
        _bool_pair(ite(FLAG, OTHER, not_(OTHER)), eq(FLAG, OTHER), other=True),
    ))
    cases.append((
        "ite_numeric_conditional",
        _pair(ite(gt(X, ZERO), mul_const(X, 2), X), mul_const(X, 2)),
    ))

    # Shared definitions and reference memoization.
    cases.append((
        "shared_definition_refs_equiv",
        _pair(
            ref("scaled"),
            add(add(X, Y), add(X, Y)),
            x_bounds=(-3, 3), y_bounds=(-2, 2),
            definitions=(
                ("base", add(X, Y)),
                ("scaled", mul_const(ref("base"), 2)),
            ),
        ),
    ))
    cases.append((
        "definition_ite_memo_divergent",
        _pair(
            add(ref("safe"), ref("safe")),
            mul_const(abs_(X), 2),
            x_bounds=(-3, 3),
            definitions=(("safe", ite(FLAG, X, neg(X))),),
        ),
    ))
    cases.append((
        "definition_round_equiv",
        _pair(
            ref("shared"),
            round_(X, 4, "HALF_EVEN"),
            x_bounds=(-10, 10),
            definitions=(("shared", round_(X, 4, "HALF_EVEN")),),
        ),
    ))

    # Decimal comparisons and arithmetic.
    cases.append((
        "decimal_compare_strict_nonstrict",
        _decimal_pair(
            gt(D, const(0, dec_decl(2))),
            gte(D, const(0, dec_decl(2))),
            bounds=(-10, 10), scale=2, output=BOOL_DECL,
        ),
    ))
    cases.append((
        "decimal_eq_vs_neq",
        _decimal_pair(
            eq(D, const(0, dec_decl(2))),
            neq(D, const(0, dec_decl(2))),
            bounds=(-10, 10), scale=2, output=BOOL_DECL,
        ),
    ))
    cases.append((
        "decimal_neg_abs_min_max",
        _decimal_pair(
            min_(abs_(neg(D)), max_(D, const(0, dec_decl(2)))),
            abs_(D),
            bounds=(-10, 10), scale=2,
        ),
    ))

    # Multiple observables and multiple interpretations.
    multi_inputs, multi_domains = _int_profile((-5, 5))
    cases.append((
        "multiple_observables_divergent",
        make_spec(
            inputs=multi_inputs,
            domains=multi_domains,
            outputs={"total": INT_DECL, "passed": BOOL_DECL},
            observables=["total", "passed"],
            results=[
                ("A", {"total": add(X, ONE), "passed": gte(X, ZERO)}),
                ("B", {"total": add(X, ONE), "passed": gt(X, ZERO)}),
            ],
        ),
    ))
    cases.append((
        "multiple_observables_unobserved_difference",
        make_spec(
            inputs=multi_inputs,
            domains=multi_domains,
            outputs={"visible": INT_DECL, "hidden": INT_DECL},
            observables=["visible"],
            results=[
                ("A", {"visible": X, "hidden": X}),
                ("B", {"visible": X, "hidden": add(X, ONE)}),
            ],
        ),
    ))
    cases.append((
        "multi_interpretation_pairs",
        make_spec(
            inputs=_int_profile((-3, 3))[0],
            domains=_int_profile((-3, 3))[1],
            outputs={"result": INT_DECL},
            observables=["result"],
            results=[
                ("A", {"result": add(X, ZERO)}),
                ("B", {"result": X}),
                ("C", {"result": add(X, ONE)}),
            ],
        ),
    ))

    # Path-sensitive overflow and safety agreement.
    cases.append((
        "path_sensitive_ite_safe",
        _pair(ite(FALSE, add(const(M), ONE), X), X),
    ))
    cases.append((
        "path_sensitive_and_safe",
        _bool_pair(and_(FALSE, gt(add(const(M), ONE), ZERO)), FALSE),
    ))
    cases.append((
        "path_sensitive_or_safe",
        _bool_pair(or_(TRUE, gt(add(const(M), ONE), ZERO)), TRUE),
    ))
    cases.append((
        "implies_eager_unsafe",
        _bool_pair(implies(FALSE, gt(add(const(M), ONE), ZERO)), FALSE),
    ))
    cases.append((
        "xor_eager_unsafe",
        _bool_pair(xor(TRUE, gt(add(const(M), ONE), ZERO)), FALSE),
    ))
    cases.append((
        "ite_unsafe_condition",
        _pair(ite(gt(add(const(M), ONE), ZERO), ONE, ZERO), ZERO),
    ))
    cases.append((
        "ite_unsafe_arm",
        _pair(ite(FLAG, ONE, add(const(M), ONE)), ONE),
    ))
    cases.append((
        "overflow_partial_domain",
        _pair(add(const(M), X), const(M), x_bounds=(0, 2)),
    ))
    cases.append((
        "unobserved_output_unsafe",
        make_spec(
            inputs=_int_profile((-2, 2))[0],
            domains=_int_profile((-2, 2))[1],
            outputs={"result": INT_DECL, "aux": INT_DECL},
            observables=["result"],
            results=[
                ("A", {"result": X, "aux": add(const(M), ONE)}),
                ("B", {"result": X, "aux": ZERO}),
            ],
        ),
    ))
    cases.append((
        "single_point_domain",
        _pair(add(X, ONE), const(4), x_bounds=(3, 3)),
    ))

    # Safe integer boundary values and scale 1..6 endpoints.
    cases.append((
        "min_safe_int_neg_abs_safe",
        _pair(
            neg(abs_(neg(X))),
            X,
            x_bounds=(MIN_SAFE_INT, MIN_SAFE_INT),
            flag=False,
        ),
    ))
    cases.append((
        "min_safe_int_underflow_unsafe",
        _pair(
            sub(X, ONE),
            X,
            x_bounds=(MIN_SAFE_INT, MIN_SAFE_INT),
            flag=False,
        ),
    ))
    cases.append((
        "decimal_scale_1_to_2_ties",
        _decimal_pair(
            div_const(D, 4, 2, "HALF_UP"),
            div_const(D, 4, 2, "HALF_EVEN"),
            bounds=(-12, 12), scale=1, output=dec_decl(2),
        ),
    ))
    cases.append((
        "decimal_scale_6_to_5_ties",
        _decimal_pair(
            div_const(D, 2, 5, "HALF_UP"),
            div_const(D, 2, 5, "HALF_EVEN"),
            bounds=(-10, 10), scale=6, output=dec_decl(5),
        ),
    ))
    cases.append((
        "decimal_scale_1_to_6_equiv",
        _decimal_pair(
            div_const(D, 2, 6, "HALF_UP"),
            div_const(div_const(D, 1, 6, "FLOOR"), 2, 6, "FLOOR"),
            bounds=(-12, 12), scale=1, output=dec_decl(6),
        ),
    ))

    return tuple(cases)


DETERMINISTIC_CASES: tuple[tuple[str, Specification], ...] = _build_cases()
