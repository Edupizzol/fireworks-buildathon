import pytest
from counterspec_contracts import ConstExpr

from counterspec_backend.interpretations._provenance import _matches_literal


@pytest.mark.parametrize('quote,unit,ticks,scale,match', [
    ('$200.00', 'USD_cent', 20000, None, True),
    ('$200.00', 'USD', 20000, 2, True),
    ('$200.00', 'USD_cent', 20000, 2, False),
    ('$200.00', 'USD_cent', 200, None, False),
    ('$200.00', 'USD', 20000, None, False),
    ('$200.00', 'BRL_cent', 20000, None, False),
    ('$200.00', 'ratio', 200, 2, False),
    ('$0.01', 'USD_cent', 1, None, True),
    ('$1,000.00', 'USD_cent', 100000, None, True),
    ('$0', 'USD_cent', 0, None, True),
    ('$-0.01', 'USD_cent', -1, None, True),
    ('-$0.01', 'USD_cent', -1, None, True),
    ('-$-0.01', 'USD_cent', 1, None, False),
    ('R$ -1.234,56', 'BRL', -123456, 2, True),
    ('€3.20', 'EUR_cent', 320, None, True),
    ('GBP 0.30', 'GBP', 30, 2, True),
    ('20000 USD_cent', 'USD', 20000, 2, True),
    ('20000 USD cents', 'BRL_cent', 20000, None, False),
    ('200 USD', 'USD_cent', 200, None, False),
    ('0.5%', 'ratio', 5, 3, False),
])
def test_exact_threshold_evidence(quote, unit, ticks, scale, match):
    assert _matches_literal('threshold', quote, ConstExpr(
        type='const', kind='int' if scale is None else 'decimal', unit=unit, value=ticks, scale=scale,
    )) is match


@pytest.mark.parametrize('quote,ticks,scale', [('15%', 15, 2), ('10%', 10, 2), ('12.5%', 125, 3),
                                             ('0,5%', 5, 3), ('100%', 100, 2), ('-0.5%', -5, 3)])
def test_percentage_evidence_needs_exact_dimensionless_ratio(quote, ticks, scale):
    ratio = ConstExpr(type='const', kind='decimal', unit='ratio', value=ticks, scale=scale)
    assert _matches_literal('rate', quote, ratio)
    assert not _matches_literal('rate', quote, ratio.model_copy(update={'value': ticks + 1}))
    assert not _matches_literal('rate', quote, ratio.model_copy(update={'unit': 'USD'}))
    assert not _matches_literal('threshold', quote, ratio)
