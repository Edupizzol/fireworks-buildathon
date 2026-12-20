"""Exact lexical hints for generation; never supply facts or mutate a draft."""

from counterspec_contracts import MAX_SAFE_INT, MAX_SCALE

from ..interpretations._provenance import NUMBER, _candidate_fractions, _money

_MAX_HINTS = 32


def numeric_notation(source: str) -> list[dict]:
    """Describe only unambiguous percentages and major-unit currency literals.

    Offsets refer to the untouched user text. No policy role, association with a
    rule, rounding choice, or value for ambiguous notation is inferred here.
    """
    hints: list[dict] = []
    for match in NUMBER.finditer(source):
        raw = match['number']
        if len(raw) > 48:
            continue
        if sign := match['currency_sign']:
            if raw.startswith(('+', '-')):
                continue
            raw = sign + raw
        readings = set(_candidate_fractions(raw))
        if len(readings) != 1:
            continue
        value, = readings
        code, minor = _money(match, source)
        hint: dict = {'span': match.span()}
        if match['percent'] and code is None:
            rate = value / 100
            if max(abs(rate.numerator), rate.denominator) > MAX_SAFE_INT:
                continue
            hint.update(kind='percent', numerator=rate.numerator, denominator=rate.denominator)
            for scale in range(2, MAX_SCALE + 1):
                ticks = rate * 10**scale
                if ticks.denominator == 1 and abs(ticks.numerator) <= MAX_SAFE_INT:
                    hint.update(ratio_ticks=ticks.numerator, ratio_scale=scale)
                    break
        elif match['currency'] and code and not minor and not match['percent']:
            cents = value * 100
            if cents.denominator != 1 or abs(cents.numerator) > MAX_SAFE_INT:
                continue
            hint.update(kind='currency', unit=f'{code}_cent', minor_ticks=cents.numerator)
        else:
            continue
        hints.append(hint)
        if len(hints) == _MAX_HINTS:
            break
    return hints
