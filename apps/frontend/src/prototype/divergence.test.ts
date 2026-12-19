import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import type { Evaluation, Pair } from '../exploration/api.ts';
import type { Provenance, Specification } from '../exploration/csl.ts';
import {
  alignTraces, analyzeDivergence, correspondence, describeLocation, nodeAtPath, stepEvidence, witnessChoices,
} from './divergence.ts';
import type { StaticFixtureData } from './types.ts';

const data = JSON.parse(readFileSync(new URL('../fixtures/staticExamples.json', import.meta.url), 'utf8')) as StaticFixtureData;
const example = (id: string) => {
  const found = data.examples.find(item => item.id === id);
  assert.ok(found?.report, `${id} has a full report`);
  return { ...found, report: found.report };
};

test('every fixture report exposes verified original and minimized witnesses with traces', () => {
  for (const item of data.examples) {
    const choices = witnessChoices(item.report!);
    assert.ok(choices.length > 0, item.id);
    for (const choice of choices) {
      assert.ok(choice.original.evaluations.every(evaluation => evaluation.trace.length > 0));
      assert.ok(choice.minimized, `${item.id} ${choice.pair.interpretation_ids.join('/')} is minimized`);
      assert.equal(choice.minimalityProven, true);
    }
  }
});

test('education: first divergence is the comparison input, where rounding order splits', () => {
  const { specification, report } = example('education');
  const [choice] = witnessChoices(report);
  assert.deepEqual(choice.original.inputs, { grade: 696 });
  assert.deepEqual(choice.minimized?.inputs, { grade: 699 });
  for (const witness of [choice.original, choice.minimized!]) {
    const analysis = analyzeDivergence(specification, witness);
    const row = analysis.rows[analysis.firstDivergence!];
    assert.equal(row.key, '/results/passed/left');
    assert.equal(row.status, 'value');
    assert.equal(row.left?.step.op, 'ref');
    assert.equal(row.right?.step.op, 'var');
    assert.equal(row.left?.step.result.value, 700);
    assert.equal(row.right?.step.result.value, witness.inputs.grade);
    assert.equal(analysis.agreedBefore, 2);
    assert.deepEqual(analysis.decisions, [{ ambiguityId: 'timing', left: 'round_first', right: 'compare_first', evidenceIds: ['limit', 'rounding'] }]);
    assert.deepEqual(describeLocation(specification, row.left!.step.path).detail, ['left side']);
  }
});

test('checkout: distinct definitions align structurally despite different trace lengths', () => {
  const { specification, report, presentation } = example('checkout');
  const choice = witnessChoices(report).find(item => item.pair.interpretation_ids.join() === 'additive_before,sequential_before')!;
  const [left, right] = choice.original.evaluations;
  assert.notEqual(left.trace.length, right.trace.length);
  const pairs = correspondence(specification, 'additive_before', 'sequential_before');
  assert.equal(pairs.leftToRight.get('member_discount_additive'), 'member_discount_sequential');
  assert.equal(pairs.leftToRight.has('base_discount'), false, 'shared definitions are not paired');

  const analysis = analyzeDivergence(specification, choice.original);
  const row = analysis.rows[analysis.firstDivergence!];
  assert.equal(row.key, '/paired/member_discount_additive~member_discount_sequential/then_expr/arg');
  assert.equal(row.left?.step.op, 'var');
  assert.equal(row.right?.step.op, 'sub');
  assert.equal(describeLocation(specification, row.left!.step.path, presentation).owner, 'Member discount');
  // Every step of both traces appears exactly once, in each trace's own order.
  for (const side of ['left', 'right'] as const) {
    const indexes = analysis.rows.flatMap(item => item[side] ? [item[side].index] : []);
    assert.deepEqual(indexes, [...indexes].sort((a, b) => a - b));
    assert.equal(indexes.length, choice.original.evaluations[side === 'left' ? 0 : 1].trace.length);
  }
  assert.ok(analysis.rows.some(item => item.status === 'right-only'));
});

const value = (n: number) => ({ kind: 'int', unit: 'u', value: n }) as const;
const step = (path: string, op: string, n: number) => ({ path, op, result: value(n), short_circuit: false, cached: false });
const spec = {
  csl_version: 'csl/1', source: 'x', inputs: { x: { kind: 'int', unit: 'u' } }, domains: {}, observables: ['out'],
  outputs: { out: { kind: 'int', unit: 'u' } }, assumptions: [], source_evidence: [{ id: 'e', start: 0, end: 1, quote: 'x' }],
  definitions: [{ id: 'base', expr: { type: 'var', name: 'x' } }],
  ambiguities: [],
  interpretations: [
    { id: 'L', decisions: {}, results: { out: { type: 'ref', id: 'base' } } },
    { id: 'R', decisions: {}, results: { out: { type: 'add', left: { type: 'ref', id: 'base' }, right: { type: 'const', kind: 'int', unit: 'u', value: 1 } } } },
  ],
} as unknown as Specification;

test('asymmetric traces keep one-sided steps and fall back to the output when nothing earlier differs', () => {
  const left: Evaluation = { interpretation_id: 'L', observables: ['out'], outputs: { out: value(3) }, trace: [
    step('/definitions/0/expr', 'var', 3), step('/interpretations/0/results/out', 'ref', 3)] };
  const right: Evaluation = { interpretation_id: 'R', observables: ['out'], outputs: { out: value(4) }, trace: [
    step('/definitions/0/expr', 'var', 3), step('/interpretations/1/results/out/left', 'ref', 3),
    step('/interpretations/1/results/out/right', 'const', 1), step('/interpretations/1/results/out', 'add', 4)] };
  const rows = alignTraces(spec, left, right);
  assert.deepEqual(rows.map(row => row.status), ['same', 'right-only', 'right-only', 'value']);
  const analysis = analyzeDivergence(spec, { evaluations: [left, right], differing_observables: ['out'] });
  assert.equal(analysis.firstDivergence, 3);
  assert.equal(analysis.agreedBefore, 1);
  assert.equal(nodeAtPath(spec, '/interpretations/1/results/out/right')?.type, 'const');
  assert.equal(nodeAtPath(spec, '/interpretations/9/results/out'), undefined);
});

test('no divergence is reported when the witness outputs agree', () => {
  const left: Evaluation = { interpretation_id: 'L', observables: ['out'], outputs: { out: value(3) }, trace: [step('/definitions/0/expr', 'var', 3)] };
  const analysis = analyzeDivergence(spec, { evaluations: [left, { ...left, interpretation_id: 'R' }], differing_observables: [] });
  assert.equal(analysis.firstDivergence, null);
});

test('step evidence uses only explicit provenance targets', () => {
  const provenance: Provenance = { csl_version: 'csl/1', records: [
    { id: 'p1', kind: 'threshold', evidence_id: 'e', definition_id: 'base' },
    { id: 'p2', kind: 'rate', evidence_id: 'f', interpretation_id: 'R', output: 'out' },
  ] };
  assert.deepEqual(stepEvidence(spec, provenance, '/definitions/0/expr', 'L'), ['e']);
  assert.deepEqual(stepEvidence(spec, provenance, '/interpretations/1/results/out/right', 'R'), ['f']);
  assert.deepEqual(stepEvidence(spec, provenance, '/interpretations/0/results/out', 'L'), []);
  assert.deepEqual(stepEvidence(spec, undefined, '/definitions/0/expr', 'L'), []);
});

test('witness choices omit absent or unreplayed minimization and non-divergent pairs', () => {
  const { report } = example('education');
  const pair = report.pairs[0];
  const pairs: Pair[] = [
    { ...pair, minimization: undefined },
    { ...pair, minimization: { ...pair.minimization!, outcome: 'REPLAY_FAILURE' } },
    { ...pair, minimization: { ...pair.minimization!, outcome: 'TIMEOUT', minimality_proven: false } },
    { interpretation_ids: ['A', 'B'], status: 'UNKNOWN', timed_out: true, solver_elapsed_ms: 1 },
  ];
  const choices = witnessChoices({ pairs });
  assert.equal(choices.length, 3);
  assert.equal(choices[0].minimized, undefined);
  assert.equal(choices[1].minimized, undefined);
  assert.ok(choices[2].minimized);
  assert.equal(choices[2].minimalityProven, false);
});
