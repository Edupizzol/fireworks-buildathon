import { expect, test } from '@playwright/test';
import prompts from './workflow_cases.json';

for (const domain of ['checkout', 'grade'] as const) {
  test(`${domain}: sampled impact uses the API and stays separate from verification`, async ({ page }) => {
    await page.goto('/');
    await page.getByRole('textbox', { name: 'Requirement' }).fill(prompts[domain]);
    await page.getByRole('button', { name: 'Analyze requirement' }).click();
    const impact = page.getByRole('region', { name: 'Sampled impact' });
    await expect(impact).toContainText('Not a formal Z3 proof or a business forecast');
    await expect(impact).toContainText('independent uniform draws');
    await expect(page.getByRole('heading', { name: 'Where the readings split' })).toBeVisible();
    const seed = domain === 'checkout' ? '3' : '42';
    await impact.getByRole('spinbutton', { name: 'Seed' }).fill(seed);
    const requested: string[] = [];
    page.on('request', request => {
      if (request.method() === 'POST') requested.push(new URL(request.url()).pathname);
    });
    const response = page.waitForResponse('**/simulate');
    await impact.getByRole('button', { name: 'Simulate 1,000 inputs' }).click();
    expect((await response).ok()).toBeTruthy();
    const result = (await (await response).json()).simulation;
    expect(requested).toEqual(['/simulate']);
    expect(result.disagreement_count).toBeGreaterThan(0);
    await expect(impact.getByRole('status')).toContainText(`${result.disagreement_count} of 1,000 inputs disagree`);
    await expect(impact.getByRole('status')).toContainText(`Seed ${seed}`);
    await expect(impact.getByRole('row', { name: domain === 'checkout' ? /free_delivery/ : /passed/ })).toContainText('Flips:');
    await impact.getByText('Sampled disagreements', { exact: true }).click();
    const example = impact.getByRole('button', { name: 'Load sampled input' }).first();
    await expect(example).toBeVisible();
    await example.click();
    await expect(page.getByRole('region', { name: 'Try concrete inputs' }).getByRole('textbox').first()).toHaveValue(
      domain === 'checkout' ? '4375' : (result.examples[0].inputs.grade / 100).toFixed(2),
    );
  });
}
