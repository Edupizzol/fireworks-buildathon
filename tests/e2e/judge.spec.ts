import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import prompts from './workflow_cases.json';

// CS-19: the opening screen and first-visit path. Screenshots go outside Playwright's cleared output folder
// only when CS19_SCREENSHOT_DIR is set; otherwise they stay in test-results/.
const shots = process.env.CS19_SCREENSHOT_DIR?.trim() || 'test-results/cs-19';
mkdirSync(shots, { recursive: true });

async function expectNoHorizontalOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
}

const viewports = [
  { name: 'desktop', width: 1366, height: 768 },
  { name: 'mobile', width: 390, height: 844 },
] as const;

for (const viewport of viewports) {
  test.describe(viewport.name, () => {
    test.use({ viewport: { width: viewport.width, height: viewport.height } });

    test(`opening shows requirement, competing readings and conflicting outcomes (${viewport.name})`, async ({ page }) => {
      const analyses: string[] = [];
      page.on('request', request => { if (request.url().endsWith('/analyze')) analyses.push(request.url()); });
      await page.goto('/');
      const requirement = page.getByRole('textbox', { name: 'Requirement' });
      await expect(requirement).toBeInViewport();
      // The precomputed preset result is labelled as offline and never triggers or replaces a live analysis.
      const preview = page.getByRole('region', { name: 'Verified offline result for this preset' });
      await expect(preview).toContainText('not a live analysis');
      await expect(page.locator('.mode-badge')).toHaveText('Analysis workbench');
      const counterexample = preview.getByRole('region', { name: 'Verified counterexample' });
      await expect(counterexample.getByRole('heading', { name: 'A student receives 6.99. Do they pass?' })).toBeVisible();
      await expect(counterexample.locator('.outcome').filter({ hasText: 'Round first' })).toContainText('Pass');
      await expect(counterexample.locator('.outcome').filter({ hasText: 'Compare first' })).toContainText('Fail');
      if (viewport.name === 'desktop') await expect(counterexample.locator('.outcome-value').last()).toBeInViewport();
      else await expect(counterexample.locator('.outcome-value').first()).toBeInViewport({ ratio: 0.5 });
      await expectNoHorizontalOverflow(page);
      await page.screenshot({ path: join(shots, `opening-${viewport.name}.png`) });

      await page.getByRole('button', { name: 'Checkout', exact: true }).click();
      await expect(counterexample.getByRole('heading', { name: 'A member orders $110.00. What do they pay?' })).toBeVisible();
      await requirement.fill('Refunds are issued within 14 days.');
      await expect(preview).toHaveCount(0);
      await expect(page.getByRole('heading', { name: 'Find where readings of your requirement disagree' })).toBeVisible();
      expect(analyses).toEqual([]);

      await page.getByRole('button', { name: 'Grade rounding' }).click();
      await page.getByRole('link', { name: 'Open the full verified example' }).click();
      await expect(page.locator('.mode-badge')).toHaveText('Static example mode (not live)');
      await expect(page.getByRole('tab', { name: /Education/ })).toHaveAttribute('aria-selected', 'true');
      await expectNoHorizontalOverflow(page);
      await page.screenshot({ path: join(shots, `education-offline-${viewport.name}.png`) });
    });

    test(`keyboard path and long input stay usable (${viewport.name})`, async ({ page }) => {
      await page.goto('/');
      await page.keyboard.press('Tab');
      await expect(page.getByRole('link', { name: 'Skip to requirement' })).toBeFocused();
      await page.keyboard.press('Tab');
      await expect(page.getByRole('textbox', { name: 'Requirement' })).toBeFocused();
      await page.keyboard.press('Tab');
      const grade = page.getByRole('button', { name: 'Grade rounding' });
      await expect(grade).toBeFocused();
      expect(await grade.evaluate(element => getComputedStyle(element).outlineStyle)).not.toBe('none');
      await page.keyboard.press('Tab');
      await page.keyboard.press('Enter');
      await expect(page.getByRole('button', { name: 'Checkout', exact: true })).toHaveAttribute('aria-pressed', 'true');

      const identifier = `basket_${'subtotal_including_member_discount_and_regional_tax_'.repeat(8)}value`;
      const long = `${'When a customer with an active membership places an order, '.repeat(12)}apply ${identifier}.`;
      await page.getByRole('textbox', { name: 'Requirement' }).fill(long);
      await page.getByRole('button', { name: 'Analyze requirement' }).click();
      await expect(page.getByRole('alert')).toContainText('Unsupported specification');
      await expect(page.getByRole('button', { name: 'Retry analysis' })).toBeVisible();
      await expectNoHorizontalOverflow(page);
    });

    test(`live checkout uses readable labels and surfaces next steps (${viewport.name})`, async ({ page }) => {
      await page.goto('/');
      await page.getByRole('textbox', { name: 'Requirement' }).fill(prompts.checkout);
      await page.getByRole('button', { name: 'Analyze requirement' }).click();
      await expect(page.locator('.mode-badge')).toHaveText('Fixture mode (not live)');
      await expect(page.getByRole('region', { name: 'Verified offline result for this preset' })).toHaveCount(0);
      const counterexample = page.getByRole('region', { name: 'Verified counterexample' });
      await expect(counterexample.getByRole('heading')).toHaveText('At Subtotal $43.75, the readings disagree');
      await expect(counterexample).toContainText('Solver witness');
      await expect(counterexample.locator('.outcome').filter({ hasText: 'Inclusive' })).toContainText('Yes');
      await expect(counterexample.locator('.outcome').filter({ hasText: 'Strict' })).toContainText('No');
      // Raw CSL values remain one click away.
      await page.getByText('All witness outputs', { exact: true }).click();
      await expect(page.locator('[data-observable="free_delivery"]')).toContainText('free_delivery');
      await expectNoHorizontalOverflow(page);
      await page.screenshot({ path: join(shots, `checkout-live-${viewport.name}.png`) });

      const explorer = page.getByRole('region', { name: 'Where the readings split' });
      await expect(explorer).toContainText('The solver witness shown above');
      await explorer.screenshot({ path: join(shots, `counterexample-${viewport.name}.png`) });

      const next = page.getByRole('navigation', { name: 'Next steps' });
      await next.getByRole('link', { name: 'Simulate impact' }).click();
      const impact = page.getByRole('region', { name: 'Sampled impact' });
      await expect(impact.getByRole('heading', { name: 'Sampled impact' })).toBeInViewport();
      await impact.getByRole('spinbutton', { name: 'Seed' }).fill('3');
      await impact.getByRole('button', { name: 'Simulate 1,000 inputs' }).click();
      await expect(impact.getByRole('status')).toContainText('inputs disagree');
      await expectNoHorizontalOverflow(page);
      await impact.screenshot({ path: join(shots, `impact-${viewport.name}.png`) });

      await next.getByRole('link', { name: 'Clarify intent' }).click();
      await expect(page.getByRole('button', { name: 'Start clarification' })).toBeInViewport();
      await expect(page.getByText('Resolve the requirement before exporting acceptance tests.')).toBeVisible();
    });
  });
}
