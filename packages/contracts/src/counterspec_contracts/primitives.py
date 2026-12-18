"""Primitive types, units, scales, and exact decimal helpers."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StringConstraints
from pydantic_core import PydanticCustomError

from .errors import ErrorCode
from .limits import (
    MAX_IDENTIFIER_LENGTH,
    MAX_SAFE_INT,
    MAX_SCALE,
    MAX_UNIT_LENGTH,
    MIN_SAFE_INT,
)

PrimitiveKind = Literal["int", "decimal", "bool"]


def check_safe_integer(value: object) -> object:
    # Leave strict type validation to Pydantic; never classify bool as an integer.
    if isinstance(value, int) and not isinstance(value, bool) and not MIN_SAFE_INT <= value <= MAX_SAFE_INT:
        raise PydanticCustomError(
            ErrorCode.OUT_OF_SAFE_INTEGER_RANGE.value,
            f"integer must be within +/-{MAX_SAFE_INT}",
        )
    return value


_SafeRange = BeforeValidator(check_safe_integer)
SafeInt = Annotated[int, Field(strict=True, ge=MIN_SAFE_INT, le=MAX_SAFE_INT), _SafeRange]
NonNegativeSafeInt = Annotated[int, Field(strict=True, ge=0, le=MAX_SAFE_INT), _SafeRange]
Scale = Annotated[int, Field(strict=True, ge=1, le=MAX_SCALE), _SafeRange]
TargetScale = Annotated[int, Field(strict=True, ge=0, le=MAX_SCALE), _SafeRange]
PositiveSafeInt = Annotated[int, Field(strict=True, ge=1, le=MAX_SAFE_INT), _SafeRange]

Identifier = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=1,
        max_length=MAX_IDENTIFIER_LENGTH,
        pattern=r"^[A-Za-z][A-Za-z0-9_.-]*$",
    ),
]

Unit = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=1,
        max_length=MAX_UNIT_LENGTH,
        pattern=r"^[A-Za-z][A-Za-z0-9_./-]*$",
    ),
]

RoundingMode = Literal["HALF_UP", "HALF_EVEN", "FLOOR", "CEIL", "TRUNCATE"]
ROUNDING_MODES: tuple[str, ...] = ("HALF_UP", "HALF_EVEN", "FLOOR", "CEIL", "TRUNCATE")

AssumptionOrigin = Literal["fixture", "source", "user_confirmed"]
ASSUMPTION_ORIGINS: tuple[str, ...] = ("fixture", "source", "user_confirmed")


def format_decimal(ticks: int, scale: int) -> str:
    """Render scaled integer ticks as an exact decimal string.

    This helper exists for display/export. It never uses binary floating point
    and never changes the stored integer ticks.
    """

    if isinstance(ticks, bool) or not isinstance(ticks, int):
        raise TypeError("ticks must be an exact integer")
    if isinstance(scale, bool) or not isinstance(scale, int) or not 1 <= scale <= MAX_SCALE:
        raise ValueError(f"scale must be an integer between 1 and {MAX_SCALE}")
    if ticks < MIN_SAFE_INT or ticks > MAX_SAFE_INT:
        raise ValueError("ticks are outside the JSON safe integer range")

    sign = "-" if ticks < 0 else ""
    digits = str(abs(ticks)).rjust(scale + 1, "0")
    return f"{sign}{digits[:-scale]}.{digits[-scale:]}"


__all__ = [
    "Identifier",
    "NonNegativeSafeInt",
    "PositiveSafeInt",
    "PrimitiveKind",
    "SafeInt",
    "Scale",
    "TargetScale",
    "Unit",
    "ASSUMPTION_ORIGINS",
    "AssumptionOrigin",
    "ROUNDING_MODES",
    "RoundingMode",
    "format_decimal",
]
