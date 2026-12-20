import { execFileSync } from 'node:child_process';
import { performance } from 'node:perf_hooks';
import { expect, test, type Response } from '@playwright/test';
import type { AnalyzeResponse, ClarifyResponse } from '../../apps/frontend/src/exploration/api.ts';
import prompts from './workflow_cases.json';

const live = process.env.COUNTERSPEC_WORKFLOW_LIVE === '1';
const publicErrors = new Set(['missing_facts', 'unsupported_specification', 'unavailable_dependency', 'dependency_failure',
  'timeout', 'invalid_specification', 'unresolved_specification']);

async function requireOk(response: Response) {
  if (response.ok()) return response;
  const code = (await response.json().catch(() => null))?.error;
  throw new Error(`HTTP ${response.status()}, category ${publicErrors.has(code) ? code : 'unknown'}`);
}

for (const domain of ['checkout', 'grade'] as const) {
  test(`${domain}: clarify, confirm, download and execute acceptance suite`, async ({ page }, info) => {
    test.setTimeout(live ? 100_000 : 35_000);
    const start = performance.now();
    let stage = 'analysis';
    let safeHttpError = '';
    async function checked(response: Response) {
      try { return await requireOk(response); } catch (error) {
        safeHttpError = error instanceof Error ? error.message : '';
        throw error;
      }
    }
    try {
      const exports: string[] = [];
      page.on('request', request => {
        if (new URL(request.url()).pathname === '/export') exports.push(request.method());
      });
      await page.goto('/');
      await page.getByRole('textbox', { name: 'Requirement' }).fill(prompts[domain]);
      const analyze = page.waitForResponse('**/analyze', { timeout: live ? 55_000 : 10_000 });
      const analyzeStart = performance.now();
      await page.getByRole('button', { name: 'Analyze requirement' }).click();
      const analysis: AnalyzeResponse = await (await checked(await analyze)).json();
      const analysisMs = Math.round(performance.now() - analyzeStart);
      expect(analysis.mode).toBe(live ? 'live' : 'fixture');
      expect(analysis.specification.source).toBe(prompts[domain]);
      expect(analysis.specification.source_evidence.length).toBeGreaterThan(0);
      await expect(page.locator('.mode-badge')).toHaveText(live ? 'Live' : 'Fixture mode (not live)');
      await expect(page.getByRole('heading', { name: 'Where the readings split' })).toBeVisible();
      const confirm = page.getByRole('button', { name: 'Confirm and download ZIP' });
      await expect(confirm).toHaveCount(0);

      stage = 'clarification';
      const questionResponse = page.waitForResponse('**/clarify');
      await page.getByRole('button', { name: 'Start clarification' }).click();
      const questionResult: ClarifyResponse = await (await checked(await questionResponse)).json();
      const { question, status } = questionResult.clarification;
      expect(status).toBe('QUESTION');
      expect(question?.witness_pair).toBeDefined();
      await expect(confirm).toHaveCount(0);
      await expect(page.getByText('Resolve the requirement before exporting acceptance tests.')).toBeVisible();
      const pair = questionResult.comparison.pairs.find(pair => pair.interpretation_ids.every(id => question!.witness_pair!.includes(id)));
      expect(pair?.status).toBe('DIVERGENT');
      const witness = pair!.counterexample!;
      // Identify the intended reading at the verified witness, without depending on provider-chosen IDs.
      const input = domain === 'checkout' ? witness.inputs.subtotal : witness.inputs.grade;
      const output = domain === 'checkout' ? 'free_delivery' : 'passed';
      expect(typeof input).toBe('number');
      const value = input as number;
      if (domain === 'checkout') expect(value).toBe(4375);
      else { expect(value).toBeGreaterThanOrEqual(835); expect(value).toBeLessThan(840); }
      expect(witness.differing_observables).toContain(output);
      const intended = witness.evaluations.filter(evaluation => evaluation.outputs[output]?.value === (domain === 'grade'));
      expect(intended).toHaveLength(1);
      const id = intended[0].interpretation_id;
      const option = analysis.specification.interpretations.find(candidate => candidate.id === id)!.decisions[question!.ambiguity_id];
      const resolveResponse = page.waitForResponse('**/clarify');
      // Buttons show readable option labels; the raw option ID stays on data-option and is what gets sent.
      await page.getByRole('group', { name: 'Clarification options' }).locator(`button[data-option="${option}"]`).click();
      const resolved: ClarifyResponse = await (await checked(await resolveResponse)).json();
      expect(resolved.clarification.viable_ids).toEqual([id]);
      await expect(confirm).toBeEnabled();
      expect(exports).toEqual([]); // Neither selecting an answer nor resolving it triggers an export.

      stage = 'download';
      if (!live && domain === 'checkout') {
        await page.route('**/export', route => route.continue({
          postData: { ...route.request().postDataJSON(), answers: [] },
        }), { times: 1 });
        await confirm.click();
        await expect(page.getByRole('alert')).toContainText('Unresolved specification');
        await page.route('**/export', route => route.abort(), { times: 1 });
        await confirm.click();
        await expect(page.getByRole('alert')).toContainText('Could not retrieve the acceptance ZIP.');
        await page.route('**/export', route => route.fulfill({ json: {} }), { times: 1 });
        await confirm.click();
        await expect(page.getByRole('alert')).toContainText('The server did not return an acceptance ZIP.');
      }
      const request = page.waitForRequest('**/export');
      const response = page.waitForResponse('**/export');
      const download = page.waitForEvent('download');
      await confirm.click();
      const sent = await request;
      await checked(await response);
      expect(sent.method()).toBe('POST');
      expect(sent.headers().accept).toBe('application/zip');
      expect(sent.postDataJSON()).toEqual({ specification: analysis.specification, interpretation_id: id,
        answers: resolved.clarification.history.map(step => step.answer) });
      const file = await download;
      expect(file.suggestedFilename()).toBe('counterspec-acceptance.zip');
      const archive = info.outputPath(file.suggestedFilename());
      await file.saveAs(archive);
      expect(await file.failure()).toBeNull();

      stage = 'exported pytest';
      const evidence = execFileSync('uv', ['run', '--locked', '--no-sync', '--package', 'counterspec-backend', 'python',
        'tests/e2e/verify_workflow_zip.py', domain, archive, id], { encoding: 'utf8', timeout: 30_000 });
      console.log(evidence.trim());
      if (live) console.log(`${domain}: live analysis=${analysisMs} ms, full workflow=${Math.round(performance.now() - start)} ms`);
    } catch (error) {
      if (!live) throw error;
      // Only report a fixed stage and allowlisted HTTP error; do not print provider payloads.
      throw new Error(`${domain}: live ${stage} failed after ${Math.round(performance.now() - start)} ms${safeHttpError ? ` (${safeHttpError})` : ''}. No fixture substitution.`);
    }
  });
}

test('missing facts and provider failures do not produce exportable results', async ({ page }) => {
  test.skip(live, 'Deterministic provider error scenarios only');
  await page.goto('/');
  const requirement = page.getByRole('textbox', { name: 'Requirement' });
  await requirement.fill('Return free_delivery when the basket qualifies; the cutoff is not specified.');
  await page.getByRole('button', { name: 'Analyze requirement' }).click();
  // Missing facts are a request for input (status), not an infrastructure failure (alert).
  const needed = page.getByRole('status').filter({ hasText: 'A few details are needed' });
  await expect(needed).toContainText('What is the checkout cutoff?');
  await expect(needed).toContainText('Fixture mode (not live)');
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Confirm and download ZIP' })).toHaveCount(0);

  await requirement.fill('Synthetic provider outage.');
  await page.getByRole('button', { name: 'Analyze requirement' }).click();
  await expect(page.getByRole('alert')).toContainText('Provider or dependency error');
  await expect(page.getByRole('alert')).toContainText('Fixture mode (not live)');
  await expect(needed).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Confirm and download ZIP' })).toHaveCount(0);
});
