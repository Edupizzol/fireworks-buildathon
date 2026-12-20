import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import prompts from './workflow_cases.json';

// CS-19: the opening screen and first-visit path, against the deterministic fixture-labelled adapter
// (tests/e2e/workflow_app.py). Screenshots go outside Playwright's cleared output folder only when
// CS19_SCREENSHOT_DIR is set; otherwise they stay in test-results/.
const shots = process.env.CS19_SCREENSHOT_DIR?.trim() || 'test-results/cs-19';
mkdirSync(shots, { recursive: true });

const MISSING = 'Return free_delivery when the basket qualifies; the cutoff is not specified.';
const OUTAGE = 'Synthetic provider outage.';
const SINGLE = 'An inventory `stock` is an integer number of units from 0 to 500 units inclusive. '
  + 'Return the Boolean `reorder` when stock is strictly below 25 units.';
const EDUCATION_FIXTURE = 'Students pass with a minimum grade of 7.0. Grades are rounded to one decimal place.';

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

    test(`opening loads the primary demo and keeps the offline worked example separate (${viewport.name})`, async ({ page }) => {
      const analyses: string[] = [];
      page.on('request', request => { if (request.url().endsWith('/analyze')) analyses.push(request.url()); });
      await page.goto('/');
      const requirement = page.getByRole('textbox', { name: 'Requirement' });
      await expect(requirement).toBeInViewport();
      // The default live preset is the documented, rehearsed checkout requirement.
      await expect(requirement).toHaveValue(prompts.checkout);
      await expect(page.getByRole('button', { name: 'Free-delivery cutoff' })).toHaveAttribute('aria-pressed', 'true');
      await expect(page.locator('.mode-badge')).toHaveText('Analysis workbench');

      // The precomputed panel is a different requirement, quoted in full, and never presented as this preset's result.
      await expect(page.getByRole('region', { name: 'Verified offline result for this preset' })).toHaveCount(0);
      const worked = page.getByRole('region', { name: 'Worked example · a different requirement' });
      await expect(worked).toContainText('It is not a result for the requirement above');
      await expect(worked.locator('q')).toHaveText(EDUCATION_FIXTURE);
      const counterexample = worked.getByRole('region', { name: 'Verified counterexample' });
      await expect(counterexample.getByRole('heading', { name: 'A student receives 6.99. Do they pass?' })).toBeVisible();
      await expect(counterexample.locator('.outcome').filter({ hasText: 'Round first' })).toContainText('Pass');
      await expect(counterexample.locator('.outcome').filter({ hasText: 'Compare first' })).toContainText('Fail');
      if (viewport.name === 'desktop') await expect(counterexample.locator('.outcome-value').last()).toBeInViewport();
      await expect(page.getByRole('button', { name: 'Analyze requirement' })).toBeInViewport();
      // The whole demo requirement fits in the editor, including the clause that makes it ambiguous.
      expect(await requirement.evaluate(element => element.scrollHeight <= element.clientHeight + 1)).toBe(true);
      await expectNoHorizontalOverflow(page);
      await page.screenshot({ path: join(shots, `opening-${viewport.name}.png`) });

      await page.getByRole('button', { name: 'Pass mark with rounding' }).click();
      await expect(requirement).toHaveValue(prompts.grade);
      await expect(worked).toBeVisible();
      // Only text that matches a committed fixture exactly is labelled as that preset's offline result.
      await requirement.fill(EDUCATION_FIXTURE);
      await expect(page.getByRole('region', { name: 'Verified offline result for this preset' })).toContainText('not a live analysis');
      await requirement.fill('Refunds are issued within 14 days.');
      await expect(worked).toBeVisible();
      expect(analyses).toEqual([]);

      await page.getByRole('link', { name: 'Open the full worked example' }).click();
      await expect(page.locator('.mode-badge')).toHaveText('Static example mode (not live)');
      await expect(page.getByRole('tab', { name: /Education/ })).toHaveAttribute('aria-selected', 'true');
      await expectNoHorizontalOverflow(page);
      await page.goto('/');
      await page.getByRole('link', { name: 'Offline worked examples' }).click();
      await expect(page.locator('.mode-badge')).toHaveText('Static example mode (not live)');
    });

    test(`keyboard path, missing facts and long input stay usable (${viewport.name})`, async ({ page }) => {
      await page.goto('/');
      await page.keyboard.press('Tab');
      await expect(page.getByRole('link', { name: 'Skip to requirement' })).toBeFocused();
      await page.keyboard.press('Tab');
      const requirement = page.getByRole('textbox', { name: 'Requirement' });
      await expect(requirement).toBeFocused();
      await page.keyboard.press('Tab');
      const checkout = page.getByRole('button', { name: 'Free-delivery cutoff' });
      await expect(checkout).toBeFocused();
      expect(await checkout.evaluate(element => getComputedStyle(element).outlineStyle)).not.toBe('none');
      await page.keyboard.press('Tab');
      await page.keyboard.press('Enter');
      await expect(page.getByRole('button', { name: 'Pass mark with rounding' })).toHaveAttribute('aria-pressed', 'true');

      // Missing facts: amber status, the backend question verbatim, and a keyboard route back to the editor.
      await requirement.fill(MISSING);
      await page.getByRole('button', { name: 'Analyze requirement' }).focus();
      await page.keyboard.press('Enter');
      const needed = page.getByRole('status').filter({ hasText: 'A few details are needed' });
      await expect(needed).toContainText('What is the checkout cutoff?');
      await expect(page.getByRole('button', { name: 'Retry analysis' })).toHaveCount(0);
      await needed.getByRole('button', { name: 'Edit requirement' }).focus();
      await page.keyboard.press('Enter');
      await expect(requirement).toBeFocused();

      const identifier = `basket_${'subtotal_including_member_discount_and_regional_tax_'.repeat(8)}value`;
      const long = `${'When a customer with an active membership places an order, '.repeat(12)}apply ${identifier}.`;
      await requirement.fill(long);
      await page.getByRole('button', { name: 'Analyze requirement' }).click();
      await expect(page.getByRole('alert')).toContainText('Unsupported specification');
      await expect(page.getByRole('button', { name: 'Retry analysis' })).toBeVisible();
      await expectNoHorizontalOverflow(page);
    });

    test(`missing information and provider failure look different (${viewport.name})`, async ({ page }) => {
      await page.goto('/');
      const requirement = page.getByRole('textbox', { name: 'Requirement' });
      await requirement.fill(MISSING);
      await page.getByRole('button', { name: 'Analyze requirement' }).click();
      const needed = page.locator('.missing-facts');
      await expect(needed.getByRole('heading', { name: 'A few details are needed' })).toBeVisible();
      await expect(needed).toContainText('Add the answer to your requirement and analyze again.');
      await expect(page.getByRole('alert')).toHaveCount(0);
      await expect(page.getByText('Ambiguous:', { exact: false })).toHaveCount(0);
      // Editing is the next step: the worked example steps aside but stays one link away.
      await expect(page.getByRole('region', { name: 'Worked example · a different requirement' })).toHaveCount(0);
      await expect(page.getByRole('link', { name: 'Offline worked examples' })).toBeVisible();
      const amber = await needed.evaluate(element => getComputedStyle(element).borderTopColor);
      await expect(needed).toBeInViewport();
      await expectNoHorizontalOverflow(page);
      await page.screenshot({ path: join(shots, `missing-information-${viewport.name}.png`) });

      await requirement.fill(OUTAGE);
      await page.getByRole('button', { name: 'Analyze requirement' }).click();
      const failure = page.locator('.request-notice');
      await expect(failure.getByRole('alert')).toContainText('Provider or dependency error');
      await expect(failure.getByRole('button', { name: 'Retry analysis' })).toBeVisible();
      await expect(needed).toHaveCount(0);
      expect(await failure.evaluate(element => getComputedStyle(element).borderTopColor)).not.toBe(amber);
    });

    test(`one extracted reading is not shown as agreement (${viewport.name})`, async ({ page }) => {
      await page.goto('/');
      await page.getByRole('textbox', { name: 'Requirement' }).fill(SINGLE);
      await page.getByRole('button', { name: 'Analyze requirement' }).click();
      await expect(page.locator('.mode-badge')).toHaveText('Fixture mode (not live)');
      const single = page.getByRole('region', { name: 'One interpretation found' });
      await expect(single).toContainText('no competing reading to compare');
      await expect(single).toContainText('does not prove the requirement is unambiguous, complete or correct');
      await expect(page.getByText('No verified counterexample reported')).toHaveCount(0);
      await expect(page.getByText('No disagreement within the compared domain')).toHaveCount(0);
      await expect(page.getByRole('region', { name: 'Where the readings split' })).toHaveCount(0);
      await expect(page.getByRole('region', { name: 'Worked example · a different requirement' })).toHaveCount(0);
      await expect(single.getByRole('heading', { name: 'One interpretation found' })).toBeFocused();
      await expect(single).toBeInViewport();
      await expect(page.getByText('wording behind each ambiguity')).toHaveCount(0);
      await expect(page.getByText('Fixture mode (not live) · wording behind the reading')).toBeVisible();
      await expectNoHorizontalOverflow(page);
      await page.screenshot({ path: join(shots, `single-interpretation-${viewport.name}.png`) });

      // Inspecting, evaluating, clarifying and exporting stay available where the backend permits it.
      await page.getByRole('navigation', { name: 'Next steps' }).getByRole('link', { name: 'Clarify intent' }).click();
      await page.getByRole('button', { name: 'Start clarification' }).click();
      await expect(page.getByRole('button', { name: 'Confirm and download ZIP' })).toBeEnabled();
    });

    test(`primary checkout demo reads end to end (${viewport.name})`, async ({ page }) => {
      await page.goto('/');
      // No typing: the default preset is the demo requirement.
      await page.getByRole('button', { name: 'Analyze requirement' }).click();
      await expect(page.locator('.mode-badge')).toHaveText('Fixture mode (not live)');
      await expect(page.getByRole('region', { name: 'Worked example · a different requirement' })).toHaveCount(0);
      const counterexample = page.getByRole('region', { name: 'Verified counterexample' });
      await expect(counterexample.getByRole('heading')).toHaveText('At Subtotal $43.75, the readings disagree');
      await expect(counterexample).toContainText('Solver witness');
      await expect(counterexample.locator('.outcome').filter({ hasText: 'Inclusive' })).toContainText('Yes');
      await expect(counterexample.locator('.outcome').filter({ hasText: 'Strict' })).toContainText('No');
      // Without any manual scroll, the verdict is on screen and focus lands on it (mobile included).
      await expect(counterexample.getByRole('heading')).toBeFocused();
      await expect(counterexample.locator('.outcome-value').last()).toBeInViewport();
      if (viewport.name === 'desktop') await expect(page.locator('.source-highlight').first()).toBeInViewport();
      await expectNoHorizontalOverflow(page);
      await page.screenshot({ path: join(shots, `checkout-comparison-${viewport.name}.png`) });
      // Raw CSL values remain one click away.
      await page.getByText('All witness outputs', { exact: true }).click();
      await expect(page.locator('[data-observable="free_delivery"]')).toContainText('free_delivery');
      await page.getByText('All witness outputs', { exact: true }).click();

      const explorer = page.getByRole('region', { name: 'Where the readings split' });
      await expect(explorer).toContainText('The solver witness shown above');
      await explorer.screenshot({ path: join(shots, `checkout-split-${viewport.name}.png`) });

      const next = page.getByRole('navigation', { name: 'Next steps' });
      await next.getByRole('link', { name: 'Simulate impact' }).click();
      const impact = page.getByRole('region', { name: 'Sampled impact' });
      await expect(impact.getByRole('heading', { name: 'Sampled impact' })).toBeInViewport();

      await next.getByRole('link', { name: 'Clarify intent' }).click();
      await expect(page.getByRole('button', { name: 'Start clarification' })).toBeInViewport();
      await expect(page.getByText('Resolve the requirement before exporting acceptance tests.')).toBeVisible();
      await page.getByRole('button', { name: 'Start clarification' }).click();
      const options = page.getByRole('group', { name: 'Clarification options' });
      // Readable option labels; the raw IDs are unchanged and still what the request sends.
      await expect(options.getByRole('button', { name: 'Strict', exact: true })).toHaveAttribute('data-option', 'strict');
      const clarification = page.getByRole('region', { name: 'Clarification' });
      await expectNoHorizontalOverflow(page);
      await clarification.screenshot({ path: join(shots, `clarification-${viewport.name}.png`) });

      await options.getByRole('button', { name: 'Strict', exact: true }).click();
      await expect(clarification).toContainText('Boundary inclusion: Strict');
      const confirm = page.getByRole('button', { name: 'Confirm and download ZIP' });
      await expect(confirm).toBeEnabled();
      const download = page.waitForEvent('download');
      await confirm.click();
      expect((await download).suggestedFilename()).toBe('counterspec-acceptance.zip');
      await expect(clarification.getByRole('status')).toContainText('Acceptance ZIP sent to your browser');
      await clarification.locator('.export-block').scrollIntoViewIfNeeded();
      await expectNoHorizontalOverflow(page);
      await clarification.screenshot({ path: join(shots, `acceptance-export-${viewport.name}.png`) });
    });
  });
}
