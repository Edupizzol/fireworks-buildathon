from __future__ import annotations

import pytest

from counterspec_contracts import (
    ASSUMPTION_ORIGINS,
    MAX_SAFE_INT,
    MIN_SAFE_INT,
    ROUNDING_MODES,
    format_decimal,
)


@pytest.mark.parametrize(
    ("ticks", "scale", "expected"),
    [
        (697, 2, "6.97"),
        (700, 2, "7.00"),
        (5, 2, "0.05"),
        (0, 2, "0.00"),
        (-5, 2, "-0.05"),
        (-697, 2, "-6.97"),
        (1, 6, "0.000001"),
        (-1, 6, "-0.000001"),
    ],
)
def test_format_decimal_is_exact(ticks: int, scale: int, expected: str) -> None:
    assert format_decimal(ticks, scale) == expected


def test_format_decimal_rejects_invalid_inputs() -> None:
    with pytest.raises(TypeError):
        format_decimal(True, 2)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        format_decimal(1.5, 2)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        format_decimal(1, 0)
    with pytest.raises(ValueError):
        format_decimal(1, 7)
    with pytest.raises(ValueError):
        format_decimal(MAX_SAFE_INT + 1, 2)
    with pytest.raises(ValueError):
        format_decimal(MIN_SAFE_INT - 1, 2)


def test_contract_constant_sets() -> None:
    assert ROUNDING_MODES == ("HALF_UP", "HALF_EVEN", "FLOOR", "CEIL", "TRUNCATE")
    assert ASSUMPTION_ORIGINS == ("fixture", "source", "user_confirmed")
    assert MAX_SAFE_INT == (1 << 53) - 1
    assert MIN_SAFE_INT == -MAX_SAFE_INT
