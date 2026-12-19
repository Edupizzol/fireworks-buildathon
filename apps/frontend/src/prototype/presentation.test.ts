import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { Specification } from '../exploration/csl.ts';
import { formatDisplayValue, formatDomainDisplay, formatFieldValue } from './format.ts';
import { currencyDisplay, derivePresentation, humanize, interpretationNames } from './presentation.ts';

const spec = {
  csl_version: 'csl/1', source: 'x',
  inputs: { subtotal: { kind: 'int', unit: 'USD_cent' }, grade: { kind: 'decimal', unit: 'grade', scale: 2 } },
  domains: { subtotal: { min: 0, max: 12740 }, grade: { min: 0, max: 1200 } },
  outputs: { free_delivery: { kind: 'bool' }, fee: { kind: 'int', unit: 'EUR_cent' } },
  observables: ['free_delivery'], assumptions: [], source_evidence: [], definitions: [],
  ambiguities: [{ id: 'boundary_inclusion', options: ['strict', 'inclusive'], evidence: [] }],
  interpretations: [
    { id: 'candidate-imebyhcioirzgaoaq3x', decisions: { boundary_inclusion: 'inclusive' }, results: {} },
    { id: 'candidate-mryhpn5atsds3f7m5la', decisions: { boundary_inclusion: 'strict' }, results: {} },
  ],
} as unknown as Specification;

test('humanize turns CSL identifiers into words without domain vocabulary', () => {
  assert.equal(humanize('free_delivery'), 'Free delivery');
  assert.equal(humanize('maxRetryCount'), 'Max retry count');
  assert.equal(humanize('USD_total'), 'USD total');
  assert.equal(humanize('round_first'), 'Round first');
  assert.equal(humanize('___'), '___');
});

test('currencyDisplay only formats ISO 4217 minor-unit cents', () => {
  assert.deepEqual(currencyDisplay('USD_cent'), { divisor: 100, decimals: 2, prefix: '$' });
  assert.deepEqual(currencyDisplay('EUR_cent'), { divisor: 100, decimals: 2, prefix: '€' });
  assert.equal(currencyDisplay('JPY_cent'), null); // yen has no minor unit, so the CSL unit is kept
  assert.equal(currencyDisplay('grade'), null);
  assert.equal(currencyDisplay('usd_cent'), null);
});

test('derived presentation keeps exact values and stays domain-independent', () => {
  const presentation = derivePresentation(spec);
  const names = interpretationNames(spec);
  assert.deepEqual(Object.values(names), ['Inclusive', 'Strict']);
  assert.equal(presentation.outputLabels?.free_delivery, 'Free delivery');
  assert.equal(presentation.optionLabels['boundary_inclusion.strict'], 'Strict');
  assert.equal(formatDisplayValue({ kind: 'int', unit: 'USD_cent', value: 4375 }, presentation), '$43.75');
  assert.equal(formatDisplayValue({ kind: 'int', unit: 'USD_cent', value: -5 }, presentation), '-$0.05');
  assert.equal(formatDisplayValue({ kind: 'int', unit: 'EUR_cent', value: 123456 }, presentation), '€1,234.56');
  assert.equal(formatDisplayValue({ kind: 'decimal', unit: 'grade', scale: 2, value: 699 }, presentation), '6.99');
  assert.equal(formatDomainDisplay(spec.inputs.subtotal, spec.domains.subtotal, presentation), '$0.00–$127.40');
  assert.equal(formatFieldValue({ kind: 'bool', value: true }, presentation, 'outputs', 'free_delivery'), 'Yes');
  assert.equal(formatFieldValue({ kind: 'bool', value: false }, presentation, 'outputs', 'free_delivery'), 'No');
});

test('interpretation names fall back to position when decisions do not distinguish them', () => {
  const same = { ...spec, interpretations: spec.interpretations.map(item => ({ ...item, decisions: {} })) } as Specification;
  assert.deepEqual(Object.values(interpretationNames(same)), ['Interpretation 1', 'Interpretation 2']);
});
