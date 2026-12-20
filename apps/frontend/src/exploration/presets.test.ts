import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { presets, workedExampleId } from './presets.ts';

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const rehearsed = read('../../../../tests/e2e/workflow_cases.json');
const examples: { id: string; specification: { source: string } }[] = read('../fixtures/staticExamples.json').examples;

test('default preset is the documented primary checkout demo, byte for byte', () => {
  assert.equal(presets[0].id, 'checkout');
  assert.equal(presets[0].text, rehearsed.checkout);
  assert.match(presets[0].text, /4375 USD cents/);
});

test('every preset is a rehearsed requirement with a unique, descriptive name', () => {
  for (const preset of presets) assert.equal(preset.text, rehearsed[preset.id]);
  assert.equal(new Set(presets.map(preset => preset.label)).size, presets.length);
});

test('no live preset shares its text with an offline fixture, so no fixture result can stand in for it', () => {
  const sources = new Set(examples.map(example => example.specification.source));
  for (const preset of presets) assert.ok(!sources.has(preset.text));
  assert.ok(examples.some(example => example.id === workedExampleId));
});
