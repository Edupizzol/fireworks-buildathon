"""Hypothesis strategies for bounded well-typed CSL v1 differential programs."""

from __future__ import annotations

from hypothesis import strategies as st

from counterspec_contracts import MAX_SAFE_INT, MIN_SAFE_INT, ROUNDING_MODES, Specification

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
    round_,
    unary,
    var,
)
from random_programs import DECIMAL_SCALES, PROFILES, Profile, _decl_for_scale

INT_SCALES: tuple[int | None, ...] = (None,)


def _scales(profile: Profile) -> tuple[int | None, ...]:
    return INT_SCALES if profile.name == "int" else DECIMAL_SCALES


def _num_leaf_strategy(profile: Profile, scale: int | None, num_refs: tuple[tuple[str, int | None], ...]):
    constants = profile.constants_by_scale[scale]
    choices = [
        st.sampled_from(constants).map(lambda value, s=scale: const(value, _decl_for_scale(s))),
    ]
    if scale == profile.input_scale:
        choices.append(st.just(var(profile.numeric_var)))
    matching = [name for name, ref_scale in num_refs if ref_scale == scale]
    if matching:
        choices.append(st.sampled_from(matching).map(lambda name: {"type": "ref", "id": name}))
    return st.one_of(choices)


def _bool_leaf_strategy(bool_refs: tuple[str, ...]):
    choices = [
        st.just(var("flag")),
        st.booleans().map(const_bool),
    ]
    if bool_refs:
        choices.append(st.sampled_from(bool_refs).map(lambda name: {"type": "ref", "id": name}))
    return st.one_of(choices)


@st.composite
def _num_expr(
    draw, profile: Profile, scale: int | None,
    num_refs: tuple[tuple[str, int | None], ...], bool_refs: tuple[str, ...], depth: int,
):
    if depth <= 0:
        return draw(_num_leaf_strategy(profile, scale, num_refs))
    choice = draw(st.integers(0, 12))
    if choice == 0:
        return draw(_num_leaf_strategy(profile, scale, num_refs))
    if choice in (1, 2, 3, 4):
        op = {1: "add", 2: "sub", 3: "min", 4: "max"}[choice]
        return binary(
            op,
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
        )
    if choice in (5, 6):
        op = "neg" if choice == 5 else "abs"
        return unary(op, draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)))
    if choice == 7:
        return mul_const(
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
            draw(st.sampled_from((-3, -2, -1, 0, 1, 2, 3))),
        )
    if choice == 8:
        if scale is None:
            arg = draw(_num_expr(profile, None, num_refs, bool_refs, depth - 1))
            return div_const(arg, draw(st.integers(1, 10)), 0, draw(st.sampled_from(ROUNDING_MODES)))
        source_scale = draw(st.sampled_from(DECIMAL_SCALES))
        arg = draw(_num_expr(profile, source_scale, num_refs, bool_refs, depth - 1))
        return div_const(
            arg, draw(st.integers(1, 10)), scale, draw(st.sampled_from(ROUNDING_MODES)),
        )
    if choice == 9:
        return round_(
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
            draw(st.sampled_from((1, 2, 4, 5, 10))),
            draw(st.sampled_from(ROUNDING_MODES)),
        )
    if choice in (10, 11):
        op = "floor" if choice == 10 else "ceil"
        arg = draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1))
        step = draw(st.sampled_from((1, 2, 4, 5, 10)))
        return floor_(arg, step) if op == "floor" else ceil_(arg, step)
    return ite(
        draw(_bool_expr(profile, num_refs, bool_refs, depth - 1)),
        draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
        draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
    )


@st.composite
def _bool_expr(
    draw, profile: Profile,
    num_refs: tuple[tuple[str, int | None], ...], bool_refs: tuple[str, ...], depth: int,
):
    if depth <= 0:
        return draw(_bool_leaf_strategy(bool_refs))
    choice = draw(st.integers(0, 11))
    if choice == 0:
        return draw(_bool_leaf_strategy(bool_refs))
    if choice in (1, 2, 3, 4):
        op = {1: "and", 2: "or", 3: "implies", 4: "xor"}[choice]
        return binary(
            op,
            draw(_bool_expr(profile, num_refs, bool_refs, depth - 1)),
            draw(_bool_expr(profile, num_refs, bool_refs, depth - 1)),
        )
    if choice == 5:
        return not_(draw(_bool_expr(profile, num_refs, bool_refs, depth - 1)))
    if choice in (6, 7):
        op = "eq" if choice == 6 else "neq"
        if draw(st.booleans()):
            return binary(
                op,
                draw(_bool_expr(profile, num_refs, bool_refs, depth - 1)),
                draw(_bool_expr(profile, num_refs, bool_refs, depth - 1)),
            )
        scale = draw(st.sampled_from(_scales(profile)))
        return binary(
            op,
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
        )
    if choice in (8, 9, 10):
        op = {8: "gt", 9: "gte", 10: "lt"}[choice]
        scale = draw(st.sampled_from(_scales(profile)))
        return binary(
            op,
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
        )
    if choice == 11:
        scale = draw(st.sampled_from(_scales(profile)))
        return binary(
            "lte",
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
            draw(_num_expr(profile, scale, num_refs, bool_refs, depth - 1)),
        )
    return ite(
        draw(_bool_expr(profile, num_refs, bool_refs, depth - 1)),
        draw(_bool_expr(profile, num_refs, bool_refs, depth - 1)),
        draw(_bool_expr(profile, num_refs, bool_refs, depth - 1)),
    )


def _rewrite(scale: int | None, expr: dict[str, object]) -> st.SearchStrategy[dict[str, object]]:
    zero = const(0, _decl_for_scale(scale))
    return st.sampled_from(("add_zero", "sub_zero", "mul_one", "double_neg", "ite_true", "min_self")).map(
        lambda rewrite: {
            "add_zero": binary("add", expr, zero),
            "sub_zero": binary("sub", expr, zero),
            "mul_one": mul_const(expr, 1),
            "double_neg": unary("neg", unary("neg", expr)),
            "ite_true": ite(const_bool(True), expr, zero),
            "min_self": binary("min", expr, expr),
        }[rewrite]
    )


def _bool_rewrite(expr: dict[str, object]) -> st.SearchStrategy[dict[str, object]]:
    return st.sampled_from(("and_true", "or_false", "double_not", "ite_true")).map(
        lambda rewrite: {
            "and_true": binary("and", expr, const_bool(True)),
            "or_false": binary("or", expr, const_bool(False)),
            "double_not": not_(not_(expr)),
            "ite_true": ite(const_bool(True), expr, const_bool(False)),
        }[rewrite]
    )


@st.composite
def _spec_for_profile(draw, profile: Profile) -> Specification:
    num_refs: list[tuple[str, int | None]] = []
    bool_refs: list[str] = []
    definitions: list[tuple[str, dict[str, object]]] = []
    for index in range(draw(st.integers(0, 2))):
        name = f"def{index}"
        if draw(st.booleans()):
            expr = draw(_bool_expr(profile, tuple(num_refs), tuple(bool_refs), 1))
            bool_refs.append(name)
        else:
            scale = draw(st.sampled_from(_scales(profile)))
            expr = draw(_num_expr(profile, scale, tuple(num_refs), tuple(bool_refs), 1))
            num_refs.append((name, scale))
        definitions.append((name, expr))

    if draw(st.booleans()):
        left = draw(_bool_expr(profile, tuple(num_refs), tuple(bool_refs), 2))
        right = draw(_bool_expr(profile, tuple(num_refs), tuple(bool_refs), 2))
        output = BOOL_DECL
        if draw(st.integers(0, 3)) == 0:
            right = draw(_bool_rewrite(left))
    else:
        scale = draw(st.sampled_from(_scales(profile)))
        left = draw(_num_expr(profile, scale, tuple(num_refs), tuple(bool_refs), 2))
        right = draw(_num_expr(profile, scale, tuple(num_refs), tuple(bool_refs), 2))
        output = _decl_for_scale(scale)
        if draw(st.integers(0, 3)) == 0:
            right = draw(_rewrite(scale, left))

    if draw(st.integers(0, 3)) == 0:
        aux_scale = draw(st.sampled_from(_scales(profile)))
        aux_a = draw(_num_expr(profile, aux_scale, tuple(num_refs), tuple(bool_refs), 1))
        aux_b = draw(_num_expr(profile, aux_scale, tuple(num_refs), tuple(bool_refs), 1))
        outputs = {"result": output, "aux": _decl_for_scale(aux_scale)}
        observables = ["result", "aux"] if draw(st.booleans()) else ["result"]
        results = [
            ("A", {"result": left, "aux": aux_a}),
            ("B", {"result": right, "aux": aux_b}),
        ]
    else:
        outputs = {"result": output}
        observables = ["result"]
        results = [("A", {"result": left}), ("B", {"result": right})]

    return make_spec(
        inputs=profile.inputs,
        domains=profile.domains,
        outputs=outputs,
        observables=observables,
        results=results,
        definitions=definitions,
    )


@st.composite
def differential_spec(draw) -> Specification:
    profile = draw(st.sampled_from(PROFILES))
    return draw(_spec_for_profile(profile))


@st.composite
def equivalent_numeric_spec(draw) -> Specification:
    profile = draw(st.sampled_from(PROFILES))
    scale = draw(st.sampled_from(_scales(profile)))
    expr = draw(_num_expr(profile, scale, (), (), 2))
    other = draw(_rewrite(scale, expr))
    return make_spec(
        inputs=profile.inputs,
        domains=profile.domains,
        outputs={"result": _decl_for_scale(scale)},
        observables=["result"],
        results=[("A", {"result": expr}), ("B", {"result": other})],
    )


@st.composite
def overflow_safety_spec(draw) -> Specification:
    big = draw(st.sampled_from((
        MAX_SAFE_INT, MIN_SAFE_INT, MAX_SAFE_INT - 1, MIN_SAFE_INT + 1, MAX_SAFE_INT // 2,
    )))
    operation = draw(st.sampled_from((
        "add_big_x", "sub_x_big", "mul_big", "neg_big", "abs_big",
        "round_big", "floor_big", "ceil_big", "ite_flag_big", "safe_ite",
    )))
    x = var("x")
    big_const = const(big)
    if operation == "add_big_x":
        left, right = binary("add", big_const, x), x
    elif operation == "sub_x_big":
        left, right = binary("sub", x, big_const), x
    elif operation == "mul_big":
        left = mul_const(big_const, draw(st.sampled_from((-2, -1, 1, 2))))
        right = const(0)
    elif operation == "neg_big":
        left, right = neg(big_const), const(0)
    elif operation == "abs_big":
        left, right = abs_(big_const), const(0)
    elif operation == "round_big":
        left = round_(
            big_const, draw(st.sampled_from((2, 3, 10))), draw(st.sampled_from(ROUNDING_MODES)),
        )
        right = const(0)
    elif operation == "floor_big":
        left, right = floor_(big_const, 2), const(0)
    elif operation == "ceil_big":
        left, right = ceil_(big_const, 2), const(0)
    elif operation == "ite_flag_big":
        left, right = ite(var("flag"), x, big_const), x
    else:
        left = ite(const_bool(True), big_const, binary("add", big_const, const(1)))
        right = big_const
    return pair_spec(
        left, right,
        inputs={"x": INT_DECL, "flag": BOOL_DECL},
        domains={"x": {"min": -2, "max": 2}, "flag": {}},
        output=INT_DECL,
    )
