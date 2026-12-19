"""Deterministic Brazilian Portuguese numeric and currency preflight (CS-26)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..analysis.adapters import AnalysisFailure

_CURRENCY_CODES = {
    "R$": "BRL",
    "BRL": "BRL",
    "US$": "USD",
    "USD": "USD",
    "$": "USD",
    "EUR": "EUR",
    "€": "EUR",
    "GBP": "GBP",
    "£": "GBP",
}
_NUMBER = re.compile(
    r"(?<![\w])(?P<currency>R\$|US\$|BRL|USD|EUR|GBP|€|£|\$)?\s*"
    r"(?P<number>\d[\d.,]*\d|\d)(?![\w])",
    re.IGNORECASE,
)
_CURRENCY = re.compile(
    r"R\$|US\$|\bBRL\b|\bUSD\b|\bEUR\b|\bGBP\b|€|£|(?<![A-Za-z])\$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class PtBrNumber:
    raw: str
    normalized: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class PtBrInspection:
    currencies: frozenset[str]
    numbers: tuple[PtBrNumber, ...]


def _ambiguous() -> AnalysisFailure:
    return AnalysisFailure(
        "invalid_request",
        "Ambiguous numeric separator; use Brazilian decimal commas and explicit units.",
    )


def normalize_number(raw: str) -> str:
    """Normalize one unambiguous Brazilian number to a canonical decimal string."""

    if "." in raw and "," in raw:
        if raw.rfind(",") < raw.rfind("."):
            raise _ambiguous()
        if not re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,6}", raw):
            raise _ambiguous()
        return raw.replace(".", "").replace(",", ".")
    if "," in raw:
        if raw.count(",") != 1:
            raise _ambiguous()
        whole, fraction = raw.split(",", 1)
        if not whole.isdigit() or not fraction.isdigit() or len(fraction) == 3 or len(fraction) > 6:
            raise _ambiguous()
        return f"{whole}.{fraction}"
    if "." in raw:
        if raw.count(".") == 1 or not re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
            raise _ambiguous()
        return raw.replace(".", "")
    return raw


def inspect_pt_br_source(text: str) -> PtBrInspection:
    """Reject mixed currencies and ambiguous separators before provider inference."""

    currencies = frozenset(
        _CURRENCY_CODES[match.group(0).upper()] for match in _CURRENCY.finditer(text)
    )
    if len(currencies) > 1:
        raise AnalysisFailure(
            "invalid_request",
            "Mixed currencies are not supported; no currency conversion was performed.",
        )

    numbers: list[PtBrNumber] = []
    for match in _NUMBER.finditer(text):
        raw = match.group("number")
        numbers.append(PtBrNumber(raw, normalize_number(raw), match.start("number"), match.end("number")))
    return PtBrInspection(currencies, tuple(numbers))


def numeric_normalizations(inspection: PtBrInspection) -> tuple[dict[str, str], ...]:
    """Return only the source numbers whose Brazilian separator form was normalized."""

    return tuple(
        {"raw": item.raw, "decimal": item.normalized}
        for item in inspection.numbers
        if item.raw != item.normalized
    )
