"""Strongly typed, domain-independent CSL v1 expression AST.

Every expression node is a frozen Pydantic v2 model and carries a ``type``
discriminator. Nodes are intentionally pure data: no evaluation, no solver,
and no domain-specific behaviour lives here.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator
from pydantic_core import PydanticCustomError

from .errors import ErrorCode
from .limits import MAX_SAFE_INT, MIN_SAFE_INT
from .primitives import (
    Identifier,
    PositiveSafeInt,
    PrimitiveKind,
    RoundingMode,
    SafeInt,
    Scale,
    TargetScale,
    Unit,
)


class _Node(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ConstExpr(_Node):
    type: Literal["const"] = "const"
    kind: PrimitiveKind
    unit: Unit | None = None
    scale: Scale | None = None
    value: SafeInt | StrictBool

    @field_validator("value", mode="before")
    @classmethod
    def _check_value(cls, value: object, info: Any) -> object:
        kind = info.data.get("kind")
        if kind == "bool":
            if not isinstance(value, bool):
                raise PydanticCustomError(
                    ErrorCode.INVALID_TYPE.value,
                    "boolean constants require a JSON boolean value",
                )
            return value
        if kind in {"int", "decimal"}:
            if isinstance(value, bool):
                raise PydanticCustomError(
                    ErrorCode.INVALID_TYPE.value,
                    f"{kind} constants require an exact integer value",
                )
            if not isinstance(value, int):
                raise PydanticCustomError(
                    ErrorCode.INVALID_NUMBER.value,
                    f"{kind} constants require an exact integer value, not {type(value).__name__}",
                )
            if value < MIN_SAFE_INT or value > MAX_SAFE_INT:
                raise PydanticCustomError(
                    ErrorCode.OUT_OF_SAFE_INTEGER_RANGE.value,
                    f"constant value must be within +/-{MAX_SAFE_INT}",
                )
        return value

    @model_validator(mode="after")
    def _check_metadata(self) -> "ConstExpr":
        if self.kind == "bool":
            if self.unit is not None:
                raise PydanticCustomError(ErrorCode.INVALID_UNIT.value, "boolean constants are unitless")
            if self.scale is not None:
                raise PydanticCustomError(ErrorCode.INVALID_SCALE.value, "boolean constants have no scale")
            if not isinstance(self.value, bool):
                raise PydanticCustomError(ErrorCode.INVALID_TYPE.value, "boolean constants require a JSON boolean value")
        else:
            if self.unit is None:
                raise PydanticCustomError(ErrorCode.MISSING_UNIT.value, f"{self.kind} constants require a unit")
            if self.kind == "int":
                if self.scale is not None:
                    raise PydanticCustomError(ErrorCode.INVALID_SCALE.value, "int constants must not declare a scale")
            else:
                if self.scale is None:
                    raise PydanticCustomError(ErrorCode.INVALID_SCALE.value, "decimal constants require a scale")
            if isinstance(self.value, bool) or not isinstance(self.value, int):
                raise PydanticCustomError(ErrorCode.INVALID_TYPE.value, f"{self.kind} constants require an exact integer value")
        return self


class VarExpr(_Node):
    type: Literal["var"] = "var"
    name: Identifier


class RefExpr(_Node):
    type: Literal["ref"] = "ref"
    id: Identifier


class NegExpr(_Node):
    type: Literal["neg"] = "neg"
    arg: "Expr"


class AbsExpr(_Node):
    type: Literal["abs"] = "abs"
    arg: "Expr"


class NotExpr(_Node):
    type: Literal["not"] = "not"
    arg: "Expr"


class MulConstExpr(_Node):
    type: Literal["mul_const"] = "mul_const"
    arg: "Expr"
    factor: SafeInt


class DivConstExpr(_Node):
    type: Literal["div_const"] = "div_const"
    arg: "Expr"
    divisor: PositiveSafeInt
    target_scale: TargetScale
    mode: RoundingMode

    @field_validator("divisor", mode="before")
    @classmethod
    def _check_divisor(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, int):
            return value
        if value == 0:
            raise PydanticCustomError(ErrorCode.DIVISION_BY_ZERO.value, "divisor must be nonzero")
        if value < 0:
            raise PydanticCustomError(ErrorCode.INVALID_DIVISOR.value, "divisor must be a positive integer constant")
        return value


class RoundExpr(_Node):
    type: Literal["round"] = "round"
    arg: "Expr"
    step: PositiveSafeInt
    mode: RoundingMode


class FloorExpr(_Node):
    type: Literal["floor"] = "floor"
    arg: "Expr"
    step: PositiveSafeInt


class CeilExpr(_Node):
    type: Literal["ceil"] = "ceil"
    arg: "Expr"
    step: PositiveSafeInt


class AddExpr(_Node):
    type: Literal["add"] = "add"
    left: "Expr"
    right: "Expr"


class SubExpr(_Node):
    type: Literal["sub"] = "sub"
    left: "Expr"
    right: "Expr"


class MinExpr(_Node):
    type: Literal["min"] = "min"
    left: "Expr"
    right: "Expr"


class MaxExpr(_Node):
    type: Literal["max"] = "max"
    left: "Expr"
    right: "Expr"


class AndExpr(_Node):
    type: Literal["and"] = "and"
    left: "Expr"
    right: "Expr"


class OrExpr(_Node):
    type: Literal["or"] = "or"
    left: "Expr"
    right: "Expr"


class ImpliesExpr(_Node):
    type: Literal["implies"] = "implies"
    left: "Expr"
    right: "Expr"


class XorExpr(_Node):
    type: Literal["xor"] = "xor"
    left: "Expr"
    right: "Expr"


class EqExpr(_Node):
    type: Literal["eq"] = "eq"
    left: "Expr"
    right: "Expr"


class NeqExpr(_Node):
    type: Literal["neq"] = "neq"
    left: "Expr"
    right: "Expr"


class GtExpr(_Node):
    type: Literal["gt"] = "gt"
    left: "Expr"
    right: "Expr"


class GteExpr(_Node):
    type: Literal["gte"] = "gte"
    left: "Expr"
    right: "Expr"


class LtExpr(_Node):
    type: Literal["lt"] = "lt"
    left: "Expr"
    right: "Expr"


class LteExpr(_Node):
    type: Literal["lte"] = "lte"
    left: "Expr"
    right: "Expr"


class IteExpr(_Node):
    type: Literal["ite"] = "ite"
    condition: "Expr"
    then_expr: "Expr"
    else_expr: "Expr"


Expr = Annotated[
    Union[
        ConstExpr,
        VarExpr,
        RefExpr,
        NegExpr,
        AbsExpr,
        NotExpr,
        MulConstExpr,
        DivConstExpr,
        RoundExpr,
        FloorExpr,
        CeilExpr,
        AddExpr,
        SubExpr,
        MinExpr,
        MaxExpr,
        AndExpr,
        OrExpr,
        ImpliesExpr,
        XorExpr,
        EqExpr,
        NeqExpr,
        GtExpr,
        GteExpr,
        LtExpr,
        LteExpr,
        IteExpr,
    ],
    Field(discriminator="type"),
]

EXPR_NODE_TYPES: tuple[str, ...] = (
    "const",
    "var",
    "ref",
    "neg",
    "abs",
    "not",
    "mul_const",
    "div_const",
    "round",
    "floor",
    "ceil",
    "add",
    "sub",
    "min",
    "max",
    "and",
    "or",
    "implies",
    "xor",
    "eq",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
    "ite",
)

_EXPR_MODELS: tuple[type[BaseModel], ...] = (
    ConstExpr,
    VarExpr,
    RefExpr,
    NegExpr,
    AbsExpr,
    NotExpr,
    MulConstExpr,
    DivConstExpr,
    RoundExpr,
    FloorExpr,
    CeilExpr,
    AddExpr,
    SubExpr,
    MinExpr,
    MaxExpr,
    AndExpr,
    OrExpr,
    ImpliesExpr,
    XorExpr,
    EqExpr,
    NeqExpr,
    GtExpr,
    GteExpr,
    LtExpr,
    LteExpr,
    IteExpr,
)

for _model in _EXPR_MODELS:
    _model.model_rebuild(_types_namespace={"Expr": Expr})

__all__ = [
    "AbsExpr",
    "AddExpr",
    "AndExpr",
    "CeilExpr",
    "ConstExpr",
    "DivConstExpr",
    "EqExpr",
    "EXPR_NODE_TYPES",
    "Expr",
    "FloorExpr",
    "GtExpr",
    "GteExpr",
    "IteExpr",
    "ImpliesExpr",
    "LtExpr",
    "LteExpr",
    "MaxExpr",
    "MinExpr",
    "MulConstExpr",
    "NegExpr",
    "NeqExpr",
    "NotExpr",
    "OrExpr",
    "RefExpr",
    "RoundExpr",
    "SubExpr",
    "VarExpr",
    "XorExpr",
]
