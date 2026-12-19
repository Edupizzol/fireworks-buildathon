import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { toComparisonView } from './comparison.ts';
import {
  booleanLabel, displayUnit, differingObservables, fieldLabel, formatDisplayValue, formatDisplayValueWithUnit, formatDomain,
  formatDomainDisplay, formatFieldValue, formatValue, inputValue, numericSpread, sameValue,
} from './format.ts';
import { segmentSource } from './source.ts';
import type { Comparison } from '../exploration/api.ts';
import type { ExamplePresentation, StaticFixtureData } from './types.ts';

const root = new URL('../../../../', import.meta.url);
const staticData = JSON.parse(readFileSync(new URL('apps/frontend/src/fixtures/staticExamples.json', root), 'utf8')) as StaticFixtureData;

test('segmentSource uses Unicode code points and handles overlapping evidence spans', () => {
  const source = 'A😀BC';
  const segments = segmentSource(source, [
    { id: 'first', start: 1, end: 4 },
    { id: 'second', start: 2, end: 5 },
  ]);
  assert.deepEqual(segments, [
    { text: 'A', evidenceIds: [] },
    { text: '😀', evidenceIds: ['first'] },
    { text: 'BC', evidenceIds: ['first', 'second'] },
  ]);
  assert.equal(segments.map(segment => segment.text).join(''), source);
});

test('static example data stays derived from the committed CSL fixtures and oracles', () => {
  assert.deepEqual(staticData.examples.map(example => example.id), ['education', 'checkout', 'employment']);
  for (const example of staticData.examples) {
    const fixture = JSON.parse(readFileSync(
      new URL(`tests/fixtures/csl/valid/${example.id === 'education' ? 'education_grade_rounding' : example.id === 'checkout' ? 'checkout_discount_shipping' : 'employment_overtime_weekend'}.json`, root),
      'utf8',
    )) as { source: string; interpretations: { id: string }[] };
    assert.equal(example.specification.source, fixture.source);
    assert.deepEqual(
      example.specification.interpretations.map(item => item.id),
      fixture.interpretations.map(item => item.id),
    );
    assert.ok(example.cases.some(item => item.isCounterexample));
    assert.ok(example.cases.some(item => item.differingObservables.length > 0));
  }
  assert.ok(staticData.stateSamples.some(sample => sample.status === 'UNKNOWN' && sample.timed_out));
  assert.ok(staticData.stateSamples.some(sample => sample.status === 'UNSUPPORTED'));
});

test('value formatting preserves exact scaled decimals and boolean comparisons', () => {
  assert.equal(formatValue({ kind: 'decimal', value: 700, unit: 'grade', scale: 2 }), '7.00');
  assert.equal(formatValue({ kind: 'bool', value: false }), 'false');
  assert.equal(formatDomain({ kind: 'decimal', unit: 'grade', scale: 2 }, { min: 0, max: 1000 }), '0.00–10.00 grade');
  assert.equal(sameValue({ kind: 'bool', value: true }, { kind: 'bool', value: true }), true);
  assert.equal(sameValue({ kind: 'int', value: 1, unit: 'u' }, { kind: 'int', value: 1, unit: 'u' }), true);
  assert.equal(sameValue({ kind: 'int', value: 1, unit: 'u' }, { kind: 'int', value: 1, unit: 'v' }), false);
  const differing = differingObservables(['passed', 'displayed'], [
    { outputs: { displayed: { kind: 'decimal', value: 700, unit: 'grade', scale: 2 }, passed: { kind: 'bool', value: true } } },
    { outputs: { displayed: { kind: 'decimal', value: 700, unit: 'grade', scale: 2 }, passed: { kind: 'bool', value: false } } },
  ]);
  assert.deepEqual(differing, ['passed']);
});

test('presentation unit metadata formats integer values without hardcoding units in components', () => {
  const presentation: ExamplePresentation = {
    unitDisplay: { USD_cent: { divisor: 100, prefix: '$', decimals: 2 } },
    ambiguityLabels: {}, ambiguityPrompts: {}, optionLabels: {}, interpretationLabels: {},
    counterexample: { label: '', headline: '', detail: '', minimized: false, caseId: '' }, notes: [],
  };
  const value = { kind: 'int', value: 7700, unit: 'USD_cent' } as const;
  assert.equal(formatDisplayValue(value, presentation), '$77.00');
  assert.equal(formatDisplayValue({ ...value, value: -7700 }, presentation), '-$77.00');
  assert.equal(displayUnit(value, presentation), null);
  assert.equal(formatDisplayValueWithUnit(value, presentation), '$77.00');
  assert.equal(formatDisplayValueWithUnit({ kind: 'decimal', value: 700, unit: 'grade', scale: 2 }, presentation), '7.00 grade');
});

test('toComparisonView preserves status, grouping, and witness inputs without full traces', () => {
  const comparison: Comparison = {
    scope_id: 'scope',
    domains: {},
    observables: ['result'],
    pairs: [{
      interpretation_ids: ['A', 'B'],
      status: 'DIVERGENT',
      timed_out: false,
      solver_elapsed_ms: 1.5,
      counterexample: {
        inputs: { x: 1 },
        evaluations: [
          { interpretation_id: 'A', outputs: {}, observables: ['result'], trace: [] },
          { interpretation_id: 'B', outputs: {}, observables: ['result'], trace: [] },
        ],
        differing_observables: ['result'],
      },
      minimization: { outcome: 'OPTIMAL', minimality_proven: true },
    }],
    classes: [{ representative_id: 'A', member_ids: ['A'] }, { representative_id: 'B', member_ids: ['B'] }],
    relationships: [{ interpretation_ids: ['A', 'B'], kind: 'VERIFIED_DIVERGENCE' }],
    unresolved_pairs: [],
  };
  const view = toComparisonView(comparison);
  assert.equal(view.pairs[0].status, 'DIVERGENT');
  assert.deepEqual(view.pairs[0].counterexample_inputs, { x: 1 });
  assert.deepEqual(view.pairs[0].minimization, { outcome: 'OPTIMAL', minimality_proven: true });
  assert.deepEqual(view.classes, comparison.classes);
});

test('readable labels come only from explicit presentation metadata', () => {
  const presentation: ExamplePresentation = {
    unitDisplay: { USD_cent: { divisor: 100, prefix: '$', decimals: 2 } },
    ambiguityLabels: {}, ambiguityPrompts: {}, optionLabels: {}, interpretationLabels: {},
    counterexample: { label: '', headline: '', detail: '', minimized: false, caseId: '' }, notes: [],
    outputLabels: { passed: 'Outcome' },
    booleanLabels: { 'outputs.passed': { true: 'Pass', false: 'Fail', tones: { true: 'positive' } } },
  };
  assert.equal(fieldLabel(presentation, 'outputs', 'passed'), 'Outcome');
  assert.equal(fieldLabel(presentation, 'outputs', 'total'), 'total');
  assert.equal(fieldLabel(presentation, 'inputs', 'passed'), 'passed');
  assert.deepEqual(booleanLabel(presentation, 'outputs', 'passed', true), { label: 'Pass', tone: 'positive' });
  assert.deepEqual(booleanLabel(presentation, 'outputs', 'passed', false), { label: 'Fail', tone: 'neutral' });
  assert.equal(booleanLabel(presentation, 'inputs', 'passed', true), null);
  assert.equal(formatFieldValue({ kind: 'bool', value: false }, presentation, 'outputs', 'passed'), 'Fail');
  assert.equal(formatFieldValue({ kind: 'bool', value: false }, presentation, 'outputs', 'other'), 'false');
  assert.equal(formatFieldValue(inputValue({ kind: 'int', unit: 'USD_cent' }, 11000), presentation, 'inputs', 'subtotal'), '$110.00');
  assert.equal(formatFieldValue(inputValue({ kind: 'decimal', unit: 'grade', scale: 2 }, 699), undefined, 'inputs', 'grade'), '6.99');
  assert.equal(formatDomainDisplay({ kind: 'int', unit: 'USD_cent' }, { min: 0, max: 100000 }, presentation), '$0.00–$1,000.00');
  assert.equal(formatDomainDisplay({ kind: 'int', unit: 'USD_cent' }, { min: 0, max: 100000 }), '0–100000 USD_cent');
});

test('numericSpread reports the largest gap only for compatible numeric values', () => {
  const presentation: ExamplePresentation = {
    unitDisplay: { USD_cent: { divisor: 100, prefix: '$', decimals: 2 } },
    ambiguityLabels: {}, ambiguityPrompts: {}, optionLabels: {}, interpretationLabels: {},
    counterexample: { label: '', headline: '', detail: '', minimized: false, caseId: '' }, notes: [],
  };
  const cents = (value: number) => ({ kind: 'int', value, unit: 'USD_cent' }) as const;
  assert.equal(numericSpread([cents(7700), cents(8700), cents(7920), cents(8920)], presentation), '$12.20');
  assert.equal(numericSpread([cents(7700), cents(7700)], presentation), null);
  assert.equal(numericSpread([cents(7700), { kind: 'int', value: 1, unit: 'other' }], presentation), null);
  assert.equal(numericSpread([{ kind: 'bool', value: true }, { kind: 'bool', value: false }]), null);
  assert.equal(numericSpread([
    { kind: 'decimal', value: 690, unit: 'grade', scale: 2 },
    { kind: 'decimal', value: 700, unit: 'grade', scale: 2 },
  ]), '0.10 grade');
});

test('canonical presentation reasoning only names declared interpretations', () => {
  for (const example of staticData.examples) {
    const ids = new Set(example.specification.interpretations.map(item => item.id));
    for (const id of Object.keys(example.presentation.counterexample.reasoning ?? {})) assert.ok(ids.has(id), id);
    for (const key of Object.keys(example.presentation.booleanLabels ?? {})) {
      const [scope, name] = key.split('.');
      const fields = scope === 'inputs' ? example.specification.inputs : example.specification.outputs;
      assert.equal(fields[name]?.kind, 'bool', key);
    }
  }
});
