from copy import deepcopy

import pytest
from counterspec_contracts import validate_spec

from counterspec_backend.analysis.adapters import AnalysisFailure, Deadline
from counterspec_backend.extraction import LiveExtractor
from counterspec_backend.interpretations import CSLSemanticValidator

from test_extraction import ScriptedProvider, policy, run


def draft(clause, op, *, reverse=False):
    response = policy(input_id='measurement', domain={'min': 0, 'max': 900}, unit='point',
                      scale=2, cutoff=400, output_id='eligible', clause=clause)
    node = response['specification']['interpretations'][0]['results']['eligible']
    node['type'] = op
    if reverse:
        node['left'], node['right'] = node['right'], node['left']
    return response, node


@pytest.mark.parametrize('word,good,bad,reverse', [
    ('above', 'gt', 'gte', False), ('strictly above', 'lt', 'lte', True),
    ('greater than', 'gt', 'gte', False), ('more than', 'gt', 'gte', False),
    ('exceeds', 'gt', 'gte', False), ('below', 'lt', 'lte', False),
    ('less than', 'gt', 'gte', True), ('at least', 'gte', 'gt', False),
    ('at most', 'lte', 'lt', False), ('no less than', 'gte', 'gt', False),
    ('no more than', 'lte', 'lt', False), ('greater than or equal to', 'gte', 'gt', False),
    ('less than or equal to', 'lte', 'lt', False), ('not greater than', 'lte', 'lt', False),
    ('not less than', 'gte', 'gt', False), ('at or above', 'gte', 'gt', False),
])
def test_exact_boundary_phrase_uses_one_grounded_partition(word, good, bad, reverse):
    text = f'Eligibility applies when the reading is {word} 4.00 points.'
    valid, _ = draft(text, good, reverse=reverse)
    invalid, _ = draft(text, bad, reverse=reverse)
    provider = ScriptedProvider(invalid, valid)
    assert run(provider, text)
    assert '[EXPLICIT_BOUNDARY_CONFLICT]' in provider.calls[1]['system']
    assert text not in provider.calls[1]['system']


def test_complement_and_adjacent_ticks_do_not_change_partition():
    text = 'Eligibility requires a reading greater than 4.00 points.'
    valid, expr = draft(text, 'lte')
    candidate = valid['specification']['interpretations'][0]
    candidate['results']['eligible'] = {'type': 'not', 'arg': expr}
    valid['provenance']['records'][1]['ast_path'] = [0]
    assert run(ScriptedProvider(valid), text)
    # Exact condition link, not invented threshold provenance for a shifted tick.
    valid, expr = draft(text, 'gte')
    valid['specification']['definitions'] = []
    valid['provenance']['records'].pop(0)
    expr['right'] = {'type': 'const', 'kind': 'decimal', 'unit': 'point', 'scale': 2, 'value': 401}
    assert run(ScriptedProvider(valid), text)
    expr['right']['value'] = 400
    with pytest.raises(AnalysisFailure, match='after one repair'):
        run(ScriptedProvider(valid, valid), text)


def test_two_thresholds_keep_independent_relationships_in_compound_expression():
    first = 'Permit work above 4.00 hours.'
    second = 'Permit work at most 6.00 hours.'
    text = first + ' ' + second
    response, expr = draft(first, 'gt')
    spec = response['specification']
    spec['inputs']['measurement']['unit'] = spec['definitions'][0]['expr']['unit'] = 'hour'
    spec['definitions'].append({'id': 'upper', 'expr': {'type': 'const', 'kind': 'decimal', 'unit': 'hour',
                                                         'scale': 2, 'value': 600}})
    spec['source_evidence'].append({'id': 'upper_clause', 'quote': second})
    response['provenance']['records'].append({'id': 'upper_link', 'kind': 'threshold',
                                             'definition_id': 'upper', 'evidence_id': 'upper_clause'})
    spec['interpretations'][0]['results']['eligible'] = {'type': 'and', 'left': expr, 'right': {
        'type': 'lte', 'left': expr['left'], 'right': {'type': 'ref', 'id': 'upper'},
    }}
    assert run(ScriptedProvider(response), text)
    expr['type'] = 'gte'
    with pytest.raises(AnalysisFailure, match='after one repair'):
        run(ScriptedProvider(response, response), text)


def test_explicit_reopener_not_confused_with_settled_threshold():
    clause = 'Eligibility applies above 4.00 points.'
    text = clause + ' It is unspecified whether exactly 4.00 points also qualifies.'
    response, _ = draft(clause, 'gt')
    spec = response['specification']
    spec['source_evidence'].append({'id': 'reopener', 'quote': text.removeprefix(clause + ' ')})
    spec['ambiguities'] = [{'id': 'boundary_inclusion', 'options': ['strict', 'inclusive'],
                            'evidence': ['policy', 'reopener']}]
    left = spec['interpretations'][0]
    left['decisions'] = {'boundary_inclusion': 'strict'}
    right = deepcopy(left)
    right.update(id='inclusive', decisions={'boundary_inclusion': 'inclusive'})
    right['results']['eligible']['type'] = 'gte'
    spec['interpretations'].append(right)
    assert len(validate_spec(run(ScriptedProvider(response), text).specification_json).interpretations) == 2
    spec['source_evidence'].pop()
    spec['ambiguities'][0]['evidence'] = ['policy']
    with pytest.raises(AnalysisFailure, match='after one repair'):
        run(ScriptedProvider(response, response), clause)


def test_portuguese_strict_comparison_keeps_exact_comma_decimal():
    text = 'Conceder o benefício acima de 4,00 pontos.'
    valid, _ = draft(text, 'gt')
    invalid, _ = draft(text, 'gte')
    provider = ScriptedProvider(invalid, valid)
    LiveExtractor(provider, CSLSemanticValidator()).extract(text, language='pt-BR', deadline=Deadline.start(2000))
    assert '[EXPLICIT_BOUNDARY_CONFLICT]' in provider.calls[1]['system']


def test_post_transform_contradiction_cannot_be_returned(monkeypatch):
    from types import SimpleNamespace

    from counterspec_backend import extraction

    text = 'Eligibility requires a reading above 4.00 points.'
    valid, _ = draft(text, 'gt')
    def incorrect(spec, **_):
        body = spec.model_dump(mode='json')
        body['interpretations'][0]['results']['eligible']['type'] = 'gte'
        return SimpleNamespace(candidates=(object(),), specification=validate_spec(body), limitations=())
    monkeypatch.setattr(extraction, 'apply_semantic_transformations', incorrect)
    provider = ScriptedProvider(valid, valid)
    with pytest.raises(AnalysisFailure, match='after one repair'):
        run(provider, text)
    assert len(provider.calls) == 2
    assert '[EXPLICIT_BOUNDARY_CONFLICT]' in provider.calls[1]['system']


def test_cropped_overlapping_quote_cannot_reverse_source_comparison():
    text = 'The reading must be no more than 4.00 points.'
    draft_, _ = draft('more than 4.00 points', 'lte')
    assert run(ScriptedProvider(draft_), text)


def test_shared_numeric_literal_does_not_attach_one_policy_to_two_distinct_checks():
    text = 'The ordinary path applies above 4.00 points; the alternate path applies at least at the cutoff.'
    response, node = draft('The ordinary path applies above 4.00 points', 'gt')
    spec = response['specification']
    response['provenance']['records'].pop()  # Only the literal is anchored, not either comparison.
    spec['inputs']['alternate'] = {'kind': 'bool'}
    spec['domains']['alternate'] = {}
    other = deepcopy(node)
    other['type'] = 'gte'
    spec['interpretations'][0]['results']['eligible'] = {
        'type': 'ite', 'condition': {'type': 'var', 'name': 'alternate'}, 'then_expr': other, 'else_expr': node,
    }
    assert run(ScriptedProvider(response), text)


def test_linked_rate_calculations_keep_conditional_rounding_and_exact_equivalents():
    from counterspec_backend.engine import evaluate

    text = ('Points are integers from 0 through 100. When enabled deduct 12.5% of the points, '
            'rounding the deduction half-up to a whole point before subtraction. Return remaining points.')
    unit = {'kind': 'int', 'unit': 'point'}
    start = {'type': 'var', 'name': 'points'}
    def make(numerator, denominator):
        return {
            'status': 'ok', 'missing_facts': [], 'specification': {
                'csl_version': 'csl/1', 'inputs': {'points': unit, 'enabled': {'kind': 'bool'}},
                'domains': {'points': {'min': 0, 'max': 100}, 'enabled': {}},
                'outputs': {'remaining': unit}, 'observables': ['remaining'], 'assumptions': [],
                'ambiguities': [], 'source_evidence': [{'id': 'rate', 'quote': 'deduct 12.5% of the points'}],
                'definitions': [{'id': 'deduction', 'expr': {'type': 'div_const', 'divisor': denominator,
                    'target_scale': 0, 'mode': 'HALF_UP', 'arg': {'type': 'mul_const', 'factor': numerator,
                                                                  'arg': start}}}],
                'interpretations': [{'id': 'explicit', 'decisions': {}, 'results': {'remaining': {
                    'type': 'ite', 'condition': {'type': 'var', 'name': 'enabled'},
                    'then_expr': {'type': 'sub', 'left': start, 'right': {'type': 'ref', 'id': 'deduction'}},
                    'else_expr': start,
                }}}],
            }, 'provenance': {'csl_version': 'csl/1', 'records': [{
                'id': 'rate_link', 'kind': 'rate', 'definition_id': 'deduction', 'evidence_id': 'rate',
            }]},
        }
    for numerator, denominator in [(1, 8), (125, 1000)]:
        provider = ScriptedProvider(make(1, 100), make(numerator, denominator))
        spec = validate_spec(run(provider, text).specification_json)
        assert '[INVALID_RATE_PROVENANCE]' in provider.calls[1]['system']
        assert [evaluate(spec, spec.interpretations[0].id, {'points': 12, 'enabled': flag})
                .outputs['remaining'].value for flag in (False, True)] == [12, 10]
