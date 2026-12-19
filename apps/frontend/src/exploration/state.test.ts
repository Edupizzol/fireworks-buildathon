import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { AnalysisApiError, createAnalysisClient, modeLabel } from './api.ts';
import type { AnalyzeResponse, ClarifyResponse, EvaluateResponse, AnalysisClient, Answer } from './api.ts';
import type { Specification } from './csl.ts';
import { createExplorationStore } from './state.ts';

const specification = JSON.parse(readFileSync(new URL(
  '../../../../tests/fixtures/csl/valid/education_grade_rounding.json', import.meta.url), 'utf8')) as Specification;
const analysis: AnalyzeResponse = {
  specification, mode: 'fixture', limitations: ['Fixture adapter'],
  comparison: {
    scope_id: 'education', domains: specification.domains, observables: specification.observables,
    pairs: [{ interpretation_ids: ['A', 'B'], status: 'UNKNOWN', timed_out: true, solver_elapsed_ms: 2000 }],
    classes: [{ representative_id: 'A', member_ids: ['A'] }, { representative_id: 'B', member_ids: ['B'] }],
    relationships: [{ interpretation_ids: ['A', 'B'], kind: 'UNRESOLVED' }], unresolved_pairs: [['A', 'B']],
  },
};
const evaluation: EvaluateResponse = {
  mode: 'fixture', limitations: [], domains: specification.domains,
  evaluation: { interpretation_id: 'A', outputs: { passed: { kind: 'bool', value: false } }, observables: ['passed'],
    trace: [{ path: '$.passed', op: 'gte', result: { kind: 'bool', value: false }, cached: false, short_circuit: false }] },
};
const choice: Answer = { ambiguity_id: 'rounding_order', option_id: 'compare_first' };
const question: ClarifyResponse = {
  mode: 'fixture', limitations: [], comparison: analysis.comparison,
  clarification: { status: 'QUESTION', viable_ids: ['A', 'B'], history: [], limitations: [],
    question: { ambiguity_id: choice.ambiguity_id, prompt: 'Round before comparing?', options: ['round_first', choice.option_id] } },
};
const resolved: ClarifyResponse = { ...question, clarification: {
  status: 'RESOLVED', viable_ids: ['B'], limitations: [],
  history: [{ answer: choice, remaining_ids: ['B'], eliminated_ids: ['A'], rationale: 'Confirmed order' }],
} };
const flush = async () => { await Promise.resolve(); };

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((ok, fail) => { resolve = ok; reject = fail; });
  return { promise, resolve, reject };
}
function setup(overrides: Partial<AnalysisClient> = {}, debounceMs = 200) {
  return createExplorationStore({
    analyze: async () => analysis, evaluate: async () => evaluation, clarify: async () => question,
    downloadExport: async () => { throw new Error('Unexpected export'); }, ...overrides,
  }, { initialText: specification.source, debounceMs });
}

test('clarification preserves accepted history on failure, retries the proposal and replays undo', async () => {
  const calls: (readonly Answer[])[] = [];
  const store = setup({ clarify: async ({ answers = [] }) => {
    calls.push(answers);
    if (calls.length === 2) throw new AnalysisApiError({ error: 'timeout', message: 'Deadline exhausted' });
    return answers.length ? resolved : question;
  } });
  store.analyze();
  assert.equal(store.getSnapshot().analysis.status, 'loading');
  await flush();
  assert.deepEqual(store.getSnapshot().analysis, { status: 'ready', result: analysis });
  assert.equal(modeLabel(analysis.mode), 'Fixture mode (not live)');
  assert.equal(store.getSnapshot().selectedId, null);
  store.selectCandidate('A');
  store.startClarification();
  await flush();
  store.answer(choice.option_id);
  await flush();
  assert.equal(store.getSnapshot().clarification.status, 'error');
  assert.equal(store.getSnapshot().acceptedClarification, question);
  store.retry('clarification');
  await flush();
  assert.equal(store.getSnapshot().acceptedClarification, resolved);
  assert.equal(store.getSnapshot().selectedId, null); // No automatic selection of B.
  store.selectCandidate('A');
  assert.equal(store.getSnapshot().selectedId, null);
  store.undo();
  await flush();
  assert.deepEqual(calls, [[], [choice], [choice], []]);
  assert.equal(store.getSnapshot().acceptedClarification, question);
  store.answer(choice.option_id);
  await flush();
  assert.equal(store.getSnapshot().acceptedClarification, resolved);
  store.setText(`${specification.source} `);
  assert.equal(store.getSnapshot().acceptedClarification, null);
  assert.equal(store.getSnapshot().analysis.status, 'idle');
});

test('text edits discard stale analysis and in-flight clarification even if transport ignores abort', async () => {
  const oldAnalysis = deferred<AnalyzeResponse>();
  const oldClarification = deferred<ClarifyResponse>();
  let calls = 0;
  let analysisSignal: AbortSignal | undefined;
  const store = setup({
    analyze: ({ text }, signal) => {
      if (!calls++) { analysisSignal = signal; return oldAnalysis.promise; }
      return Promise.resolve({ ...analysis, specification: { ...specification, source: text } });
    },
    clarify: () => oldClarification.promise,
  });
  store.analyze();
  store.setText('New text');
  assert.equal(analysisSignal?.aborted, true);
  store.analyze();
  await flush();
  const current = store.getSnapshot().analysis;
  oldAnalysis.resolve(analysis);
  await flush();
  assert.equal(store.getSnapshot().analysis, current);
  store.startClarification();
  store.setText('Newer text');
  oldClarification.resolve(resolved);
  await flush();
  assert.equal(store.getSnapshot().analysis.status, 'idle');
  assert.equal(store.getSnapshot().clarification.status, 'idle');
  assert.equal(store.getSnapshot().acceptedClarification, null);
});

test('debounces drafts, reuses the specification, and ignores stale success and failure', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const requests: Parameters<AnalysisClient['evaluate']>[] = [];
  const runs = Array.from({ length: 3 }, () => deferred<EvaluateResponse>());
  let extractions = 0;
  const store = setup({
    analyze: async () => { extractions++; return analysis; },
    evaluate: (...args) => { requests.push(args); return runs[requests.length - 1].promise; },
  });
  store.analyze();
  await flush();
  store.setInput('grade', '6.9');
  t.mock.timers.tick(200);
  assert.equal(requests.length, 0); // No candidate selected.
  store.selectCandidate('A');
  store.setInput('grade', '6.96');
  t.mock.timers.tick(199);
  store.setInput('grade', '6.97');
  t.mock.timers.tick(199);
  assert.equal(requests.length, 1);
  assert.equal(requests[0][1]?.aborted, true);
  t.mock.timers.tick(1);
  assert.deepEqual(requests[1][0].inputs, { grade: 697 });
  assert.equal(requests[1][0].specification, specification);
  store.selectCandidate('B');
  const latest = { ...evaluation, evaluation: { ...evaluation.evaluation, interpretation_id: 'B' } };
  runs[2].resolve(latest);
  await flush();
  runs[0].resolve(evaluation);
  runs[1].reject(new Error('stale failure'));
  await flush();
  assert.deepEqual(store.getSnapshot().evaluation, { status: 'ready', result: latest });
  store.setInput('grade', '6.999');
  assert.deepEqual(store.getSnapshot().inputs, { status: 'blocked', issues: { grade: 'precision' } });
  assert.equal(store.getSnapshot().evaluation.status, 'idle');
  t.mock.timers.tick(200);
  assert.equal(requests.length, 3);
  assert.equal(extractions, 1);
});

test('client preserves structured CS-09 errors and retry does not switch to fixtures', async () => {
  const failure = { error: 'unavailable_dependency', dependency: 'extraction', mode: 'live',
    message: 'Extractor not configured', issues: [], missing_facts: [] };
  let calls = 0;
  const client = createAnalysisClient({ baseUrl: 'http://example.test', fetcher: async (url, init) => {
    assert.equal(String(url), 'http://example.test/analyze');
    assert.equal(init?.method, 'POST');
    assert.deepEqual(JSON.parse(String(init?.body)), { text: specification.source, minimize: false, language: 'en' });
    return ++calls === 1 ? Response.json(failure, { status: 503 }) : Response.json(analysis);
  } });
  const store = createExplorationStore(client, { initialText: specification.source });
  store.analyze(false);
  await new Promise<void>(resolve => setImmediate(resolve));
  assert.deepEqual(store.getSnapshot().analysis, { status: 'error', error: failure });
  assert.equal(calls, 1);
  store.retry('analysis');
  await new Promise<void>(resolve => setImmediate(resolve));
  assert.deepEqual(store.getSnapshot().analysis, { status: 'ready', result: analysis });
});

test('opt-in Portuguese language is sent with analysis and resets stale results', async () => {
  const requests: unknown[] = [];
  const store = setup({ analyze: async (body) => { requests.push(body); return analysis; } });
  store.analyze();
  await flush();
  store.setLanguage('pt-BR');
  assert.equal(store.getSnapshot().language, 'pt-BR');
  assert.equal(store.getSnapshot().analysis.status, 'idle');
  store.analyze();
  await flush();
  assert.deepEqual(requests, [
    { text: specification.source, minimize: true, language: 'en' },
    { text: specification.source, minimize: true, language: 'pt-BR' },
  ]);
});

test('loading a verified witness preserves both versions and never selects a candidate', async () => {
  const counterexample = {
    inputs: { grade: 697 }, evaluations: [evaluation.evaluation, { ...evaluation.evaluation, interpretation_id: 'B' }] as const,
    differing_observables: ['passed'],
  };
  const selected = { ...counterexample, inputs: { grade: 699 } };
  const verified: AnalyzeResponse = { ...analysis, comparison: {
    ...analysis.comparison, unresolved_pairs: [], relationships: [{ interpretation_ids: ['A', 'B'], kind: 'VERIFIED_DIVERGENCE' }],
    pairs: [{ interpretation_ids: ['A', 'B'], status: 'DIVERGENT', timed_out: false, solver_elapsed_ms: 1,
      counterexample, minimization: { outcome: 'OPTIMAL', minimality_proven: true, selected } }],
  } };
  let attempts = 0;
  const store = setup({ analyze: async () => verified, evaluate: async ({ inputs }) => {
    assert.deepEqual(inputs, selected.inputs);
    if (++attempts === 1) throw new AnalysisApiError({ error: 'timeout', message: 'Deadline exhausted' });
    return evaluation;
  } });
  store.analyze();
  await flush();
  store.loadInputs(selected.inputs);
  assert.equal(store.getSnapshot().selectedId, null);
  assert.deepEqual(store.getSnapshot().drafts, { grade: '6.99' });
  assert.equal(attempts, 0);
  store.selectCandidate('A');
  await flush();
  assert.equal(store.getSnapshot().evaluation.status, 'error');
  store.retry('evaluation');
  await flush();
  assert.deepEqual(store.getSnapshot().evaluation, { status: 'ready', result: evaluation });
  assert.deepEqual(store.getSnapshot().analysis, { status: 'ready', result: verified });
});

test('export requires explicit confirmation of a viable reading and ignores a stale ZIP after undo', async () => {
  const archive = deferred<Blob>();
  const requests: Parameters<AnalysisClient['downloadExport']>[] = [];
  const store = setup({
    clarify: async ({ answers }) => answers?.length ? resolved : question,
    downloadExport: (...args) => { requests.push(args); return archive.promise; },
  });
  const save = () => assert.fail('Stale archive must not be downloaded');
  store.analyze();
  await flush();
  store.startClarification();
  await flush();
  store.confirmExport('B', save);
  store.answer(choice.option_id);
  await flush();
  store.confirmExport('A', save);
  assert.equal(requests.length, 0);
  store.confirmExport('B', save);
  store.confirmExport('B', save);
  assert.equal(requests.length, 1);
  assert.deepEqual(requests[0][0], { specification, interpretation_id: 'B', answers: [choice] });
  store.undo();
  assert.equal(requests[0][1]?.aborted, true);
  archive.resolve(new Blob());
  await flush();
  assert.equal(store.getSnapshot().download.status, 'idle');
});
