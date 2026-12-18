import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatInput, parseInput, parseInputs } from './inputs.ts';

const decimal = { kind: 'decimal', scale: 2, unit: 'grade' } as const;
const int = { kind: 'int', unit: 'count' } as const;
const bool = { kind: 'bool' } as const;
const max = Number.MAX_SAFE_INTEGER;
const domain = { min: -max, max };

test('fixed-point ticks round-trip exactly at both safe limits and for negative subunits', () => {
  for (const [text, ticks] of [['6.97', 697], ['-0.01', -1], ['90071992547409.91', max], ['-90071992547409.91', -max]] as const) {
    assert.equal(parseInput(decimal, domain, text), ticks);
    assert.equal(formatInput(decimal, ticks), text);
  }
  assert.equal(parseInput(decimal, domain, '.7'), 70);
  assert.equal(parseInput(decimal, domain, '-0'), 0);
  assert.equal(parseInput({ ...decimal, scale: 6 }, domain, '0.000001'), 1);
});

test('rejects excess precision, invalid notation and unsafe or out-of-domain values', () => {
  assert.equal(parseInput(decimal, domain, '1.001'), 'precision');
  assert.equal(parseInput(decimal, domain, '90071992547409.92'), 'unsafe_integer');
  assert.equal(parseInput(int, domain, '-9007199254740992'), 'unsafe_integer');
  assert.equal(parseInput(decimal, { min: 0, max: 1000 }, '10.01'), 'out_of_domain');
  for (const text of ['1e3', '1.', '-', '1,2', '1\n', ' 1']) assert.equal(parseInput(decimal, domain, text), 'invalid');
  assert.equal(parseInput(int, domain, '1.0'), 'invalid');
  assert.equal(parseInput(bool, {}, 'false'), 'invalid');
});

test('builds complete assignments from declarations without treating false or zero as missing', () => {
  const spec = { inputs: { amount: int, eligible: bool }, domains: { amount: { min: 0, max: 10 }, eligible: {} } };
  assert.deepEqual(parseInputs(spec, { amount: '0' }), { status: 'blocked', issues: { eligible: 'missing' } });
  assert.deepEqual(parseInputs(spec, { amount: '0', eligible: false }), { status: 'ready', values: { amount: 0, eligible: false } });
});
