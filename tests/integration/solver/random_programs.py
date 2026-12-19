"""Deterministic seeded CSL v1 program generator for CS-17 differential testing."""

from __future__ import annotations

import random
from dataclasses import dataclass

from counterspec_contracts import ROUNDING_MODES, Specification

from differential_support import (
    BOOL_DECL,
    INT_DECL,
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
    not_,
    round_,
    unary,
    var,
)

DECIMAL_SCALES = (1, 2, 3, 4)


@dataclass(frozen=True, slots=True)
class Profile:
    name: str
    numeric_var: str
    input_scale: int | None
    constants_by_scale: dict[int | None, tuple[int, ...]]
    inputs: dict[str, dict[str, object]]
    domains: dict[str, dict[str, int]]


INT_PROFILE = Profile(
    name="int",
    numeric_var="x",
    input_scale=None,
    constants_by_scale={None: (-12, -8, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 8, 12)},
    inputs={"x": INT_DECL, "flag": BOOL_DECL},
    domains={"x": {"min": -10, "max": 10}, "flag": {}},
)

DECIMAL_PROFILE = Profile(
    name="decimal",
    numeric_var="d",
    input_scale=2,
    constants_by_scale={
        1: (-12, -8, -5, -2, -1, 0, 1, 2, 5, 8, 12),
        2: (-120, -80, -50, -20, -10, -5, 0, 5, 10, 20, 50, 80, 120),
        3: (-1200, -800, -500, -200, -100, -50, 0, 50, 100, 200, 500, 800, 1200),
        4: (-12000, -8000, -5000, -2000, -1000, -500, 0, 500, 1000, 2000, 5000, 8000, 12000),
    },
    inputs={"d": dec_decl(2), "flag": BOOL_DECL},
    domains={"d": {"min": -10, "max": 10}, "flag": {}},
)

PROFILES = (INT_PROFILE, DECIMAL_PROFILE)


def _decl_for_scale(scale: int | None) -> dict[str, object]:
    return INT_DECL if scale is None else dec_decl(scale)


class ProgramGenerator:
    """Generate small, well-typed, multi-operator CSL v1 specs from a fixed seed."""

    def __init__(self, seed: int, profile: Profile):
        self.rng = random.Random(seed)
        self.profile = profile

    def _scales(self) -> tuple[int | None, ...]:
        return (None,) if self.profile.name == "int" else DECIMAL_SCALES

    def _num_leaf(self, scale: int | None, num_refs: tuple[tuple[str, int | None], ...]) -> dict[str, object]:
        choices = ["const"]
        if scale == self.profile.input_scale:
            choices.append("var")
        matching = [name for name, ref_scale in num_refs if ref_scale == scale]
        if matching:
            choices.append("ref")
        pick = self.rng.choice(choices)
        if pick == "var":
            return var(self.profile.numeric_var)
        if pick == "const":
            return const(self.rng.choice(self.profile.constants_by_scale[scale]), _decl_for_scale(scale))
        return {"type": "ref", "id": self.rng.choice(matching)}

    def _bool_leaf(self, bool_refs: tuple[str, ...]) -> dict[str, object]:
        choices = ["flag", "const"] + (["ref"] if bool_refs else [])
        pick = self.rng.choice(choices)
        if pick == "flag":
            return var("flag")
        if pick == "const":
            return const_bool(self.rng.choice((False, True)))
        return {"type": "ref", "id": self.rng.choice(bool_refs)}

    def num_expr(
        self,
        scale: int | None,
        depth: int,
        num_refs: tuple[tuple[str, int | None], ...] = (),
        bool_refs: tuple[str, ...] = (),
    ) -> dict[str, object]:
        if depth <= 0 or self.rng.random() < 0.3:
            return self._num_leaf(scale, num_refs)
        op = self.rng.choice([
            "add", "sub", "min", "max", "neg", "abs", "mul_const", "div_const",
            "round", "floor", "ceil", "ite",
        ])
        if op in {"add", "sub", "min", "max"}:
            return binary(
                op,
                self.num_expr(scale, depth - 1, num_refs, bool_refs),
                self.num_expr(scale, depth - 1, num_refs, bool_refs),
            )
        if op in {"neg", "abs"}:
            return unary(op, self.num_expr(scale, depth - 1, num_refs, bool_refs))
        if op == "mul_const":
            return mul_const(
                self.num_expr(scale, depth - 1, num_refs, bool_refs),
                self.rng.choice((-3, -2, -1, 0, 1, 2, 3)),
            )
        if op == "div_const":
            if scale is None:
                return div_const(
                    self.num_expr(None, depth - 1, num_refs, bool_refs),
                    self.rng.randint(1, 10), 0, self.rng.choice(ROUNDING_MODES),
                )
            source_scale = self.rng.choice(DECIMAL_SCALES)
            return div_const(
                self.num_expr(source_scale, depth - 1, num_refs, bool_refs),
                self.rng.randint(1, 10), scale, self.rng.choice(ROUNDING_MODES),
            )
        if op == "round":
            return round_(
                self.num_expr(scale, depth - 1, num_refs, bool_refs),
                self.rng.choice((1, 2, 4, 5, 10)),
                self.rng.choice(ROUNDING_MODES),
            )
        if op == "floor":
            return floor_(
                self.num_expr(scale, depth - 1, num_refs, bool_refs),
                self.rng.choice((1, 2, 4, 5, 10)),
            )
        if op == "ceil":
            return ceil_(
                self.num_expr(scale, depth - 1, num_refs, bool_refs),
                self.rng.choice((1, 2, 4, 5, 10)),
            )
        return ite(
            self.bool_expr(depth - 1, num_refs, bool_refs),
            self.num_expr(scale, depth - 1, num_refs, bool_refs),
            self.num_expr(scale, depth - 1, num_refs, bool_refs),
        )

    def bool_expr(
        self,
        depth: int,
        num_refs: tuple[tuple[str, int | None], ...] = (),
        bool_refs: tuple[str, ...] = (),
    ) -> dict[str, object]:
        if depth <= 0 or self.rng.random() < 0.3:
            return self._bool_leaf(bool_refs)
        op = self.rng.choice([
            "and", "or", "implies", "xor", "not", "eq", "neq",
            "gt", "gte", "lt", "lte", "ite",
        ])
        if op in {"and", "or", "implies", "xor"}:
            return binary(
                op,
                self.bool_expr(depth - 1, num_refs, bool_refs),
                self.bool_expr(depth - 1, num_refs, bool_refs),
            )
        if op == "not":
            return not_(self.bool_expr(depth - 1, num_refs, bool_refs))
        if op in {"eq", "neq"}:
            if self.rng.random() < 0.5:
                return binary(
                    op,
                    self.bool_expr(depth - 1, num_refs, bool_refs),
                    self.bool_expr(depth - 1, num_refs, bool_refs),
                )
            common_scale = self.rng.choice(self._scales())
            return binary(
                op,
                self.num_expr(common_scale, depth - 1, num_refs, bool_refs),
                self.num_expr(common_scale, depth - 1, num_refs, bool_refs),
            )
        if op in {"gt", "gte", "lt", "lte"}:
            common_scale = self.rng.choice(self._scales())
            return binary(
                op,
                self.num_expr(common_scale, depth - 1, num_refs, bool_refs),
                self.num_expr(common_scale, depth - 1, num_refs, bool_refs),
            )
        return ite(
            self.bool_expr(depth - 1, num_refs, bool_refs),
            self.bool_expr(depth - 1, num_refs, bool_refs),
            self.bool_expr(depth - 1, num_refs, bool_refs),
        )

    def generate(self) -> Specification:
        definitions: list[tuple[str, dict[str, object]]] = []
        num_refs: list[tuple[str, int | None]] = []
        bool_refs: list[str] = []
        for index in range(self.rng.randint(0, 2)):
            name = f"def{index}"
            if self.rng.random() < 0.4:
                expr = self.bool_expr(1, tuple(num_refs), tuple(bool_refs))
                bool_refs.append(name)
            else:
                scale = self.rng.choice(self._scales())
                expr = self.num_expr(scale, 1, tuple(num_refs), tuple(bool_refs))
                num_refs.append((name, scale))
            definitions.append((name, expr))

        if self.rng.random() < 0.35:
            left = self.bool_expr(2, tuple(num_refs), tuple(bool_refs))
            right = self.bool_expr(2, tuple(num_refs), tuple(bool_refs))
            output = BOOL_DECL
        else:
            scale = self.rng.choice(self._scales())
            left = self.num_expr(scale, 2, tuple(num_refs), tuple(bool_refs))
            right = self.num_expr(scale, 2, tuple(num_refs), tuple(bool_refs))
            output = _decl_for_scale(scale)

        # Occasionally construct B as an algebraic rewrite of A to exercise
        # equivalence proofs on random multi-operator ASTs.
        if self.rng.random() < 0.25:
            if output.get("kind") == "bool":
                rewrite = self.rng.choice(("and_true", "or_false", "double_not", "ite_true"))
                if rewrite == "and_true":
                    right = binary("and", left, const_bool(True))
                elif rewrite == "or_false":
                    right = binary("or", left, const_bool(False))
                elif rewrite == "double_not":
                    right = not_(not_(left))
                else:
                    right = ite(const_bool(True), left, const_bool(False))
            else:
                zero = const(0, output)
                rewrite = self.rng.choice(("add_zero", "mul_one", "double_neg", "ite_true"))
                if rewrite == "add_zero":
                    right = binary("add", left, zero)
                elif rewrite == "mul_one":
                    right = mul_const(left, 1)
                elif rewrite == "double_neg":
                    right = unary("neg", unary("neg", left))
                else:
                    right = ite(const_bool(True), left, zero)

        if self.rng.random() < 0.25:
            aux_scale = self.rng.choice(self._scales())
            extra_a = self.num_expr(aux_scale, 1, tuple(num_refs), tuple(bool_refs))
            extra_b = self.num_expr(aux_scale, 1, tuple(num_refs), tuple(bool_refs))
            outputs = {"result": output, "aux": _decl_for_scale(aux_scale)}
            observables = ["result", "aux"] if self.rng.random() < 0.5 else ["result"]
            results = [
                ("A", {"result": left, "aux": extra_a}),
                ("B", {"result": right, "aux": extra_b}),
            ]
        else:
            outputs = {"result": output}
            observables = ["result"]
            results = [("A", {"result": left}), ("B", {"result": right})]

        return make_spec(
            inputs=self.profile.inputs,
            domains=self.profile.domains,
            outputs=outputs,
            observables=observables,
            results=results,
            definitions=definitions,
        )


def generate_programs(
    count: int, *, base_seed: int = 17_000,
) -> tuple[tuple[str, Specification], ...]:
    programs = []
    for index in range(count):
        profile = PROFILES[index % len(PROFILES)]
        seed = base_seed + index
        programs.append((f"seed-{seed}-{profile.name}", ProgramGenerator(seed, profile).generate()))
    return tuple(programs)
