import json
from copy import deepcopy

from counterspec_backend.extraction._numeric_notation import numeric_notation

from test_extraction import ScriptedProvider, policy, run


def test_hints_preserve_exact_money_and_rate_notation_and_original_spans():
    text = 'Minimum $2,375.50; rebate 12.5%; surcharge 0,5%; offset -€0.01.'
    hints = numeric_notation(text)
    assert [text[a:b].strip() for a, b in (item['span'] for item in hints)] == [
        '$2,375.50', '12.5%', '0,5%', '-€0.01',
    ]
    assert [{k: v for k, v in r.items() if k != 'span'} for r in hints] == [
        {'kind': 'currency', 'unit': 'USD_cent', 'minor_ticks': 237550},
        {'kind': 'percent', 'numerator': 1, 'denominator': 8, 'ratio_ticks': 125, 'ratio_scale': 3},
        {'kind': 'percent', 'numerator': 1, 'denominator': 200, 'ratio_ticks': 5, 'ratio_scale': 3},
        {'kind': 'currency', 'unit': 'EUR_cent', 'minor_ticks': -1},
    ]


def test_hints_do_not_guess_ambiguous_decimal_groups_units_or_fractional_cents():
    assert numeric_notation('1,000%; $1.234; $0.001; 400 USD cents; 2 grade points') == []
    assert len(numeric_notation('1%; ' * 100)) == 32
    hint, = numeric_notation('0.00001%')
    assert hint['numerator'] == 1 and hint['denominator'] == 10_000_000
    assert 'ratio_ticks' not in hint  # No approximation outside representable scale.


def test_repair_reports_both_invalid_numeric_relations_without_rebinding_them():
    text = 'Volumes range from $0.00 to $100.00. Qualify at $12.00. Stated rate: 15%.'
    good = policy(input_id='amount', domain={'min': 0, 'max': 10000}, unit='USD', scale=2,
                  cutoff=1200, output_id='qualified', clause='Qualify at $12.00.')
    spec = good['specification']
    spec['definitions'].append({'id': 'rate', 'expr': {'type': 'const', 'kind': 'decimal', 'unit': 'ratio',
                                                        'scale': 2, 'value': 15}})
    spec['source_evidence'].append({'id': 'rate_evidence', 'quote': 'Stated rate: 15%.'})
    good['provenance']['records'].append({'id': 'rate_link', 'kind': 'rate', 'evidence_id': 'rate_evidence',
                                         'definition_id': 'rate'})
    bad = deepcopy(good)
    bad['specification']['source_evidence'][0]['quote'] = 'Volumes range from $0.00 to $100.00.'
    bad['specification']['definitions'][-1]['expr'] = {
        'type': 'div_const', 'target_scale': 0, 'mode': 'HALF_UP', 'divisor': 100,
        'arg': {'type': 'mul_const', 'factor': 1, 'arg': {'type': 'const', 'kind': 'int', 'unit': 'ratio', 'value': 15}},
    }
    provider = ScriptedProvider(bad, good)
    run(provider, text)
    initial, repair = provider.calls
    assert initial['user'] == repair['user']
    assert json.loads(initial['user']) == {'requirements': text, 'numeric_notation': json.loads(
        json.dumps(numeric_notation(text)))}
    assert '[INVALID_NUMERIC_PROVENANCE]' in repair['system']
    assert '[INVALID_RATE_PROVENANCE]' in repair['system']
    assert text not in repair['system'] and 'rate_evidence' not in repair['system']


def test_provider_grammar_constrains_kind_metadata_without_changing_shared_schema():
    from counterspec_contracts.schema import generate_specification_schema

    from counterspec_backend.extraction import _response_schema

    shared = generate_specification_schema()['$defs']
    assert 'anyOf' not in shared['InputDecl'] and 'anyOf' not in shared['ConstExpr']
    grammar = _response_schema()['$defs']
    branches = grammar['CslExpr']['oneOf']
    const = next(b for b in branches if b['properties']['type']['enum'] == ['const'])
    for obj in (grammar['InputDecl'], grammar['OutputDecl'], const):
        kinds = {constraint['properties']['kind']['enum'][0]: constraint for constraint in obj['anyOf']}
        assert kinds['int']['properties']['scale'] == {'type': 'null'}
        assert kinds['bool']['properties']['scale'] == kinds['bool']['properties']['unit'] == {'type': 'null'}
        assert set(kinds['decimal']['required']) == {'kind', 'scale', 'unit'}
        assert kinds['decimal']['properties']['scale']['minimum'] == 1
        if obj is const:
            assert kinds['int']['properties']['value']['type'] == kinds['decimal']['properties']['value']['type'] == 'integer'
            assert kinds['bool']['properties']['value']['type'] == 'boolean'
