import { expect, test } from '@playwright/test';
import type { Answer, Comparison, Pair } from '../../apps/frontend/src/exploration/api.ts';
import type { InputValues } from '../../apps/frontend/src/exploration/csl.ts';
import { examples } from '../../apps/frontend/src/fixtures/index.ts';
import type { StaticExample } from '../../apps/frontend/src/prototype/types.ts';
import { differingObservables } from '../../apps/frontend/src/prototype/format.ts';

const fixture = { mode: 'fixture', limitations: ['Deterministic browser test adapter.'] } as const;

// Use only committed concrete evaluations: never present an invented output as a replay.
function fixtureComparison(example: StaticExample): Comparison {
  const report = example.comparison;
  const pairs = report.pairs.map((pair): Pair => {
    const { interpretation_ids, solver_elapsed_ms } = pair;
    if (example.id === 'employment') return { interpretation_ids, solver_elapsed_ms: 0, status: 'UNKNOWN', timed_out: true };
    const original = { interpretation_ids, solver_elapsed_ms, status: pair.status, timed_out: pair.timed_out };
    const [left, right] = interpretation_ids;
    for (const item of example.cases) {
      const evaluations = [item.evaluations[left], item.evaluations[right]] as const;
      const differing = differingObservables(report.observables, evaluations);
      if (pair.status === 'DIVERGENT' && differing.length) {
        return { ...original, counterexample: { inputs: item.inputs, evaluations, differing_observables: differing } };
      }
    }
    return pair.status === 'DIVERGENT' ? { interpretation_ids, solver_elapsed_ms, status: 'UNKNOWN', timed_out: false } : original;
  });
  const unresolved = pairs.filter(pair => pair.status === 'UNKNOWN').map(pair => pair.interpretation_ids);
  return { ...report, pairs, unresolved_pairs: unresolved, relationships: report.relationships.map(item =>
    unresolved.some(ids => ids[0] === item.interpretation_ids[0] && ids[1] === item.interpretation_ids[1])
      ? { ...item, kind: 'UNRESOLVED' } : item) };
}

function sameInputs(expected: InputValues, inputs: InputValues) {
  return Object.keys(expected).length === Object.keys(inputs).length &&
    Object.entries(expected).every(([name, value]) => inputs[name] === value);
}

test('editable workbench reuses validated CSL, replays decisions and labels fixture outcomes', async ({ page }) => {
  let analyses = 0;
  const evaluations: InputValues[] = [];
  const histories: (readonly Answer[])[] = [];
  let failClarify = false;
  let failEvaluate = false;
  await page.route(/\/(analyze|evaluate|clarify)$/, async route => {
    const body = route.request().postDataJSON();
    const path = new URL(route.request().url()).pathname;
    const example = examples.find(item => item.specification.source === (path === '/analyze' ? body.text : body.specification.source));
    const respond = (json: object, status = 200) => route.fulfill({ status, json, headers: { 'Access-Control-Allow-Origin': '*' } });
    const error = (status: number, code: string, message: string, missing_facts: string[] = []) =>
      respond({ mode: fixture.mode, error: code, message, issues: [], missing_facts }, status);
    if (path === '/analyze') {
      analyses++;
      const equivalent = examples[0].alternateScopes[0];
      if (body.text === `${examples[0].specification.source} Compare displayed grades only.`) {
        return respond({ ...fixture, comparison: equivalent.comparison, specification: {
          ...examples[0].specification, source: body.text, observables: equivalent.observables,
        } });
      }
      if (body.text === 'missing') return error(422, 'missing_facts', 'A grade limit is needed.', ['Minimum grade']);
      if (body.text === 'timeout') return error(504, 'timeout', 'Provider exceeded its deadline.');
    }
    if (!example) return error(422, 'unsupported_specification', 'No fixture for this text.');
    const specification = example.specification;
    if (path === '/analyze') return respond({ ...fixture, specification, comparison: fixtureComparison(example) });
    expect(body.specification).toEqual(specification);
    if (path === '/evaluate') {
      evaluations.push(body.inputs);
      if (failEvaluate) { failEvaluate = false; return error(502, 'dependency_failure', 'Evaluation unavailable.'); }
      const evaluation = example.cases.find(item => sameInputs(item.inputs, body.inputs))?.evaluations[body.interpretation_id];
      return evaluation ? respond({ ...fixture, domains: specification.domains, evaluation }) : error(422, 'invalid_input', 'No recorded case.');
    }
    const answers: readonly Answer[] = body.answers;
    histories.push(answers);
    if (failClarify) { failClarify = false; return error(502, 'dependency_failure', 'Test adapter failed once.'); }
    const ambiguity = specification.ambiguities[0];
    const answer = answers[0];
    const viable = specification.interpretations.filter(item => !answer || item.decisions[answer.ambiguity_id] === answer.option_id);
    const viable_ids = viable.map(item => item.id);
    return respond({ ...fixture, comparison: fixtureComparison(example), clarification: {
      status: answer ? 'RESOLVED' : 'QUESTION', viable_ids, limitations: [],
      history: answer ? [{ answer, remaining_ids: viable_ids,
        eliminated_ids: specification.interpretations.map(item => item.id).filter(id => !viable_ids.includes(id)), rationale: 'Matches the chosen option.' }] : [],
      question: answer ? undefined : { ambiguity_id: ambiguity.id, prompt: 'Which interpretation matches your intent?', options: ambiguity.options,
        witness_pair: example.comparison.pairs[0].interpretation_ids },
    } });
  });

  await page.goto('/');
  const requirement = page.getByRole('textbox', { name: 'Requirement' });
  const analyze = page.getByRole('button', { name: 'Analyze requirement' });
  // Fixture texts are not live presets; type them, as a visitor pasting a requirement would.
  const source = (id: string) => examples.find(item => item.id === id)!.specification.source;
  await requirement.fill(source('education'));
  await analyze.click();
  await expect(page.locator('.mode-badge')).toHaveText('Fixture mode (not live)');
  await page.getByRole('button', { name: /Highlighted evidence/ }).first().click();
  await expect(page.locator('.requirement-text [aria-pressed=true]').first()).toBeVisible();
  const candidate = page.getByRole('button', { name: /^Round first/ }).first();
  await expect(candidate).toHaveAttribute('aria-pressed', 'false');
  await page.getByRole('button', { name: 'Use witness inputs' }).click();
  const grade = page.getByRole('textbox', { name: 'grade', exact: true });
  await expect(grade).toHaveValue('6.95');
  expect(evaluations).toHaveLength(0);
  await candidate.click();
  await expect(page.getByText('Fixture mode (not live) · Concrete evaluation')).toBeVisible();
  failEvaluate = true;
  await grade.fill('6.9');
  await grade.fill('6.99');
  await expect(page.getByRole('alert')).toContainText('Evaluation unavailable');
  await page.getByRole('button', { name: 'Retry evaluation' }).click();
  await expect(page.getByText('Fixture mode (not live) · Concrete evaluation')).toBeVisible();
  expect(evaluations).toEqual([{ grade: 695 }, { grade: 699 }, { grade: 699 }]);
  expect(analyses).toBe(1);

  await page.getByRole('button', { name: 'Start clarification' }).click();
  await expect(page.getByText('Which interpretation matches your intent?')).toBeVisible();
  failClarify = true;
  await page.locator('button[data-option="compare_first"]').click();
  await expect(page.getByRole('alert')).toContainText('Provider or dependency error');
  await page.getByRole('button', { name: 'Retry clarification' }).click();
  await expect(page.getByText('Matches the chosen option.', { exact: false })).toBeVisible();
  await expect(candidate).toBeDisabled();
  await expect(page.getByRole('button', { name: /^Compare first/ }).first()).toHaveAttribute('aria-pressed', 'false');
  await page.getByRole('button', { name: 'Undo last decision' }).click();
  await expect(candidate).toBeEnabled();
  expect(histories).toEqual([[], [{ ambiguity_id: 'timing', option_id: 'compare_first' }], [{ ambiguity_id: 'timing', option_id: 'compare_first' }], []]);
  // An accepted history (not just a question) must disappear when source changes.
  await page.locator('button[data-option="round_first"]').click();
  await expect(page.getByRole('button', { name: 'Undo last decision' })).toBeVisible();
  await requirement.fill(source('checkout'));
  await expect(page.getByRole('button', { name: 'Undo last decision' })).toHaveCount(0);
  await analyze.click();
  await expect(page.getByRole('textbox', { name: 'subtotal' })).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'member' })).toHaveValue('');
  const witness = page.getByRole('combobox', { name: 'Verified witness' });
  await witness.selectOption({ index: 1 });
  await expect(witness).toHaveValue('1');
  await page.getByText('Decision branches', { exact: true }).click();
  const branches = page.getByRole('region', { name: 'Branching decisions' });
  const branch = branches.getByRole('button').first();
  await branch.click();
  await expect(branch).toHaveAttribute('aria-pressed', 'true');

  await requirement.fill(source('employment'));
  await analyze.click();
  await expect(page.getByRole('heading', { name: 'No verified counterexample reported' })).toBeVisible();
  await page.getByText('Solver verification and equivalence', { exact: true }).click();
  await expect(page.locator('[data-status="UNKNOWN"]')).toContainText('timed out');
  await expect(page.getByLabel('Equivalence classes')).toBeVisible();
  await requirement.fill('missing');
  await analyze.click();
  await expect(page.getByRole('status').filter({ hasText: 'A few details are needed' })).toContainText('Minimum grade');
  await expect(page.getByRole('button', { name: 'Retry analysis' })).toHaveCount(0);
  for (const [text, title] of [['timeout', 'Request timed out'], ['other', 'Unsupported specification']]) {
    await requirement.fill(text);
    await analyze.click();
    await expect(page.getByRole('alert')).toContainText(title);
    await expect(page.getByRole('button', { name: 'Retry analysis' })).toBeVisible();
  }
  await requirement.fill(`${examples[0].specification.source} Compare displayed grades only.`);
  await analyze.click();
  await expect(page.getByRole('heading', { name: 'No disagreement within the compared domain' })).toBeVisible();
  await page.getByRole('link', { name: 'Offline worked examples' }).click();
  await expect(page.locator('.mode-badge')).toHaveText('Static example mode (not live)');
});
