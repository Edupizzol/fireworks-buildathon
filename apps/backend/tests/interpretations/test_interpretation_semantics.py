import json
from copy import deepcopy
from pathlib import Path

import pytest
from counterspec_contracts import (
    EXPR_NODE_TYPES, ErrorCode, iter_expr_nodes, validate_provenance_sidecar, validate_spec,
)

from counterspec_backend.analysis.adapters import AnalysisFailure, Deadline
from counterspec_backend.interpretations import CSLSemanticValidator, build_interpretation_graph

FIXTURES = Path(__file__).resolve().parents[4] / 'tests/fixtures/csl'
EDUCATION = 'education_grade_rounding'
BOOL = {'type': 'const', 'kind': 'bool', 'value': False}
INT = {'type': 'const', 'kind': 'int', 'unit': 'grade', 'value': 7}
DEC = {'type': 'const', 'kind': 'decimal', 'unit': 'grade', 'scale': 2, 'value': 700}


def fixture(name=EDUCATION, directory='valid'):
    return json.loads((FIXTURES / directory / f'{name}.json').read_text())


def validate(spec, provenance=None, timeout=2000):
    return CSLSemanticValidator().validate(spec, provenance=provenance, deadline=Deadline.start(timeout))


def build(draft, **kwargs):
    return build_interpretation_graph(draft, deadline=Deadline.start(2000), **kwargs)


@pytest.mark.parametrize('name,count', [(EDUCATION, 2), ('checkout_discount_shipping', 4),
                                       ('employment_overtime_weekend', 2), ('all_nodes', 1)])
def test_stable_graph_and_types(name, count):
    raw = fixture(name)
    spec = validate_spec(raw)
    result = validate(spec)
    raw['interpretations'].reverse()
    for index, item in enumerate(raw['interpretations']):
        item['id'] = f'other-{index}'
        item['results'] = dict(reversed(list(item['results'].items())))
    assert validate(validate_spec(raw)).specification.to_json() == result.specification.to_json()
    assert validate(result.specification).specification == result.specification
    assert result.specification.source == spec.source
    assert result.specification.source_evidence == spec.source_evidence
    assert result.specification.assumptions == spec.assumptions
    assert len(result.graph.candidates) == count
    assert tuple(item.id for item in result.graph.candidates) == tuple(sorted(
        item.id for item in result.specification.interpretations))
    for branch in result.graph.branches:
        matching = [i.id for i in result.specification.interpretations
                    if i.decisions[branch.ambiguity_id] == branch.option_id]
        assert branch.candidate_ids == tuple(matching)
        assert set(branch.evidence_ids) <= {e.id for e in spec.source_evidence}
    if name == 'all_nodes':
        roots = [d.expr for d in spec.definitions] + list(spec.interpretations[0].results.values())
        assert {node.type for root in roots for node, _ in iter_expr_nodes(root, '$')} == set(EXPR_NODE_TYPES)


@pytest.mark.parametrize('expr', [
    {'type': 'add', 'left': INT, 'right': DEC},
    {'type': 'min', 'left': INT, 'right': {**INT, 'unit': 'hours'}},
    {'type': 'sub', 'left': DEC, 'right': {**DEC, 'scale': 3}},
    {'type': 'neg', 'arg': BOOL},
    {'type': 'xor', 'left': INT, 'right': BOOL},
    {'type': 'and', 'left': BOOL, 'right': {'type': 'not', 'arg': INT}},
    {'type': 'lt', 'left': BOOL, 'right': BOOL},
    {'type': 'eq', 'left': BOOL, 'right': INT},
    {'type': 'ite', 'condition': INT, 'then_expr': DEC, 'else_expr': DEC},
    {'type': 'ite', 'condition': BOOL, 'then_expr': INT, 'else_expr': DEC},
    {'type': 'ite', 'condition': BOOL, 'then_expr': {'type': 'abs', 'arg': BOOL}, 'else_expr': INT},
    {'type': 'div_const', 'arg': INT, 'divisor': 2, 'target_scale': 1, 'mode': 'FLOOR'},
    {'type': 'div_const', 'arg': DEC, 'divisor': 2, 'target_scale': 0, 'mode': 'FLOOR'},
    {'type': 'round', 'arg': BOOL, 'step': 2, 'mode': 'HALF_UP'},
    {'type': 'floor', 'arg': BOOL, 'step': 2},
    {'type': 'ceil', 'arg': BOOL, 'step': 2},
])
def test_unconditional_static_types_in_unused_definition(expr):
    raw = fixture()
    raw['definitions'].append({'id': 'unused', 'expr': expr})
    with pytest.raises(AnalysisFailure) as caught:
        validate(validate_spec(raw))
    assert all(i.code == ErrorCode.INVALID_TYPE and i.path.startswith('$.definitions[2].expr')
               for i in caught.value.issues)


def test_division_produces_target_scale_and_nonobservable_schema_is_checked():
    raw = fixture()
    raw['observables'] = ['passed']
    result = {'type': 'div_const', 'arg': DEC, 'divisor': 2, 'target_scale': 1, 'mode': 'HALF_UP'}
    raw['interpretations'][1]['results']['displayed'] = result
    with pytest.raises(AnalysisFailure) as caught:
        validate(validate_spec(raw))
    issue, = caught.value.issues
    assert issue.code == ErrorCode.INCOMPATIBLE_OUTPUT_SCHEMA
    assert issue.path == '$.interpretations[1].results.displayed'
    raw['outputs']['displayed']['scale'] = 1
    raw['interpretations'][0]['results']['displayed'] = result
    assert len(validate(validate_spec(raw)).specification.interpretations) == 2


@pytest.mark.parametrize('name,code', [
    ('undefined_reference', ErrorCode.UNDEFINED_REFERENCE), ('cyclic_reference', ErrorCode.CYCLIC_REFERENCE),
    ('invalid_domain_reversed', ErrorCode.INVALID_DOMAIN), ('invalid_domain_bool_bounds', ErrorCode.INVALID_DOMAIN),
    ('evidence_quote_mismatch', ErrorCode.EVIDENCE_QUOTE_MISMATCH), ('invalid_evidence_span', ErrorCode.INVALID_SPAN),
    ('zero_divisor', ErrorCode.DIVISION_BY_ZERO), ('invalid_scale', ErrorCode.INVALID_SCALE),
    ('invalid_observable', ErrorCode.INVALID_OBSERVABLE), ('ast_too_deep', ErrorCode.AST_TOO_DEEP),
    ('ast_too_large', ErrorCode.AST_TOO_LARGE),
])
def test_structural_failures_are_returned_as_diagnostics(name, code):
    with pytest.raises(AnalysisFailure) as caught:
        build(fixture(name, 'invalid'))
    assert code in {issue.code for issue in caught.value.issues}


@pytest.mark.parametrize('self_ref', [True, False])
def test_cycles(self_ref):
    raw = fixture()
    raw['definitions'].extend([{'id': 'cycleA', 'expr': {'type': 'ref', 'id': 'cycleA' if self_ref else 'cycleB'}},
                               {'id': 'cycleB', 'expr': {'type': 'ref', 'id': 'cycleA'}}])
    with pytest.raises(AnalysisFailure) as caught:
        build(raw)
    cycles = {i.path for i in caught.value.issues if i.code == ErrorCode.CYCLIC_REFERENCE}
    assert cycles == ({'$.definitions[2].expr'} if self_ref else {'$.definitions[2].expr', '$.definitions[3].expr'})


def sidecar(*records):
    return validate_provenance_sidecar({'csl_version': 'csl/1', 'records': list(records)})


def test_dedup_preserves_aliases_remaps_provenance_and_does_not_prove_equivalence():
    raw = fixture()
    raw['interpretations'].append({**deepcopy(raw['interpretations'][0]), 'id': 'alias'})
    provenance = sidecar(
        {'id': 'first', 'kind': 'threshold', 'evidence_id': 'limit', 'definition_id': 'cutoff'},
        {'id': 'second', 'kind': 'condition', 'evidence_id': 'limit',
         'interpretation_id': 'alias', 'output': 'passed', 'ast_path': [0]},
    )
    result = validate(validate_spec(raw), provenance)
    assert result.graph.duplicate_count == 1
    node, = [n for n in result.graph.candidates if n.original_ids == ('A', 'alias')]
    assert result.provenance.records[1].interpretation_id == node.id
    assert result.provenance.records[0] == provenance.records[0]
    assert len(result.graph.candidates) == 2
    assert validate(result.specification, result.provenance).provenance == result.provenance
    # Different decisions remain different even when all result ASTs are equal.
    raw['interpretations'][1]['results'] = raw['interpretations'][0]['results']
    assert len(build(raw).graph.candidates) == 2


@pytest.mark.parametrize('override,code', [
    ({'evidence_id': 'invented'}, ErrorCode.UNDEFINED_REFERENCE),
    ({'evidence_id': 'rounding'}, ErrorCode.INVALID_PROVENANCE),
    ({'definition_id': 'undefined'}, ErrorCode.UNDEFINED_REFERENCE),
    ({'ast_path': [0]}, ErrorCode.INVALID_PROVENANCE),
])
def test_bad_provenance(override, code):
    provenance = sidecar({'id': 'fact', 'kind': 'threshold', 'evidence_id': 'limit',
                          'definition_id': 'cutoff', **override})
    with pytest.raises(AnalysisFailure) as caught:
        validate(validate_spec(fixture()), provenance)
    assert code in {issue.code for issue in caught.value.issues}


def test_unicode_source_and_explicit_missing_facts():
    raw = fixture()
    raw['source'] = '📝 ' + raw['source']
    for e in raw['source_evidence']:
        e['start'] += 2
        e['end'] += 2
    assert build(raw).specification.source == raw['source']
    with pytest.raises(AnalysisFailure) as caught:
        build(raw, missing_facts=('passing grade',))
    assert (caught.value.code, caught.value.missing_facts, caught.value.issues) == (
        'missing_facts', ('passing grade',), (),
    )


def test_cap_after_dedup_with_validation_of_every_draft_candidate():
    raw = fixture()
    raw['interpretations'] = [
        {'id': f'in-{index}', 'decisions': {'timing': 'round_first'},
         'results': {'displayed': {**DEC, 'value': index % 10}, 'passed': BOOL}}
        for index in range(11)
    ]
    result = build(raw)
    raw['interpretations'].reverse()
    assert build(raw) == result
    assert len(result.graph.candidates) == 8
    assert result.graph.truncated and len(result.graph.omitted_candidate_ids) == 2
    assert result.graph.duplicate_count == 1
    assert 'truncated' in result.limitations[0]
    raw['interpretations'][9]['results']['passed'] = INT
    with pytest.raises(AnalysisFailure) as caught:
        build(raw)
    assert caught.value.issues[0].path == '$.interpretations[9].results.passed'


def test_deadline_and_contract_revalidation():
    spec = validate_spec(fixture())
    with pytest.raises(AnalysisFailure) as expired:
        validate(spec, timeout=0)
    assert expired.value.code == 'timeout'
    safe_evidence = spec.source_evidence[0]
    fabricated = safe_evidence.model_copy(update={'quote': 'forged'})
    with pytest.raises(AnalysisFailure) as caught:
        validate(spec.model_copy(update={'source_evidence': (fabricated, *spec.source_evidence[1:])}))
    assert caught.value.issues[0].code == ErrorCode.EVIDENCE_QUOTE_MISMATCH


def test_rate_and_positional_provenance_are_normalized_to_named_targets():
    raw = fixture('employment_overtime_weekend')
    index = next(index for index, item in enumerate(raw['definitions']) if item['id'] == 'overtime_premium')
    evidence_id = 'overtime_rule'
    record = {'id': 'rate', 'kind': 'rate', 'evidence_id': evidence_id, 'ast_path': [index, 1]}
    result = build(raw, provenance=sidecar(record))
    normalized, = result.provenance.records
    assert normalized.definition_id == 'overtime_premium' and normalized.ast_path == (1,)
    with pytest.raises(AnalysisFailure) as caught:
        build(raw, provenance=sidecar({**record, 'evidence_id': 'weekend_rule'}))
    assert caught.value.issues[0].code == ErrorCode.INVALID_PROVENANCE
