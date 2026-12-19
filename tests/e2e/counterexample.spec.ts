import { expect, test, type Page } from '@playwright/test';
import { examples } from '../../apps/frontend/src/fixtures/index.ts';

// The adapter returns the committed CS-09 report (CS-05 witnesses, CS-30 minimization, CS-03 traces)
// generated from CSL fixtures, explicitly labelled as fixture mode. Nothing is invented here.
async function analyzeFixture(page: Page, id: 'education' | 'checkout') {
  const example = examples.find(item => item.id === id)!;
  await page.route(/\/analyze$/, route => route.fulfill({
    headers: { 'Access-Control-Allow-Origin': '*' },
    json: { mode: 'fixture', limitations: ['Committed CS-09 report served by the browser test adapter.'],
      specification: example.specification, comparison: example.report },
  }));
  await page.goto('/');
  await page.getByRole('textbox', { name: 'Requirement' }).fill(example.specification.source);
  await page.getByRole('button', { name: 'Analyze requirement' }).click();
  await expect(page.locator('.mode-badge')).toHaveText('Fixture mode (not live)');
  return page.getByRole('region', { name: 'Where the readings split' });
}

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

    test(`education: divergence, synchronized steps, evidence and witness switching (${viewport.name})`, async ({ page }) => {
      const explorer = await analyzeFixture(page, 'education');
      const split = explorer.getByRole('region', { name: /First difference/ });
      await expect(split.getByRole('heading')).toHaveText('First difference: Passed › left side');
      await expect(split).toContainText('7.00 grade');
      await expect(split).toContainText('6.96 grade');
      await expect(explorer.getByLabel('Shared witness inputs')).toContainText('6.96');

      // The first-difference row starts selected and both readings' steps are shown together.
      const steps = explorer.getByRole('listbox', { name: /Aligned execution steps/ });
      await expect(steps.getByRole('option', { selected: true })).toContainText('First difference');
      await expect(explorer.getByText('Step 3 of 6')).toBeVisible();
      await steps.focus();
      await page.keyboard.press('Home');
      await expect(explorer.getByText('Step 1 of 6')).toBeVisible();
      await expect(explorer.getByLabel('Selected step')).toContainText('Same step, same value');
      await page.keyboard.press('ArrowDown');
      await expect(explorer.getByText('Step 2 of 6')).toBeVisible();
      await explorer.getByRole('button', { name: 'Jump to first difference' }).click();
      await expect(explorer.getByLabel('Selected step')).toContainText('Different values · first difference');
      await explorer.getByRole('button', { name: 'All steps (7)' }).click();
      await expect(steps.getByRole('option')).toHaveCount(7);

      // Linked source evidence highlights the requirement wording.
      await split.getByRole('button', { name: /Grades are rounded to one decimal place/ }).click();
      await expect(page.locator('.requirement-text [aria-pressed=true]')).toContainText('Grades are rounded');
      await expectNoHorizontalOverflow(page);
      await explorer.screenshot({ path: (`test-results/cs-33/education-original-${viewport.name}.png`) });

      // Switch to the CS-30 minimized witness: inputs, traces and the hero update together.
      await explorer.getByRole('button', { name: /Proven minimum/ }).click();
      await expect(explorer.getByLabel('Shared witness inputs')).toContainText('6.99');
      await expect(explorer.getByLabel('Shared witness inputs')).toContainText('was 6.96');
      await expect(split).toContainText('6.99 grade');
      await expect(page.getByLabel('Counterexample inputs')).toContainText('6.99');
      await explorer.getByRole('button', { name: 'Original witness' }).click();
      await expect(page.getByLabel('Counterexample inputs')).toContainText('6.96');
      await explorer.getByRole('button', { name: /Proven minimum/ }).click();
      await expectNoHorizontalOverflow(page);
      await page.screenshot({ path: (`test-results/cs-33/education-minimized-${viewport.name}-page.png`), fullPage: true });
    });

    test(`checkout: asymmetric traces align on the member discount (${viewport.name})`, async ({ page }) => {
      const explorer = await analyzeFixture(page, 'checkout');
      await expect(explorer.getByRole('region', { name: /First difference/ }).getByRole('heading'))
        .toHaveText(/First difference: free shipping before \/ free shipping after additive › left side/);
      await page.getByRole('combobox', { name: 'Verified witness' }).selectOption({ label: 'Additive · Before discounts vs Sequential · Before discounts' });
      const split = explorer.getByRole('region', { name: /First difference/ });
      await expect(split.getByRole('heading')).toHaveText('First difference: Member discount › if true › operand');
      await expect(explorer.getByText('34 evaluated steps')).toBeVisible();
      await expect(explorer.getByText('32 evaluated steps')).toBeVisible();
      await explorer.getByRole('button', { name: 'All steps (34)' }).click();
      await expect(explorer.locator('.aligned-step--right-only').first()).toBeVisible();
      await expect(explorer.getByLabel('Selected step')).toContainText(/Step \d+ of 32/);
      await expectNoHorizontalOverflow(page);
      await explorer.screenshot({ path: (`test-results/cs-33/checkout-original-${viewport.name}.png`) });
      await explorer.getByRole('button', { name: /Proven minimum/ }).click();
      await expect(explorer.getByLabel('Shared witness inputs')).toContainText('was $100.04');
      await explorer.screenshot({ path: (`test-results/cs-33/checkout-minimized-${viewport.name}.png`) });
    });
  });
}

test('offline fixture view shows the explorer with presentation labels', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/?view=fixtures');
  await expect(page.locator('.mode-badge')).toHaveText('Static example mode (not live)');
  const explorer = page.getByRole('region', { name: 'Where the readings split' });
  await page.getByRole('tab', { name: /Checkout/ }).click();
  await explorer.getByRole('combobox', { name: 'Compare' }).selectOption({ label: 'Additive · before vs Sequential · before' });
  await expect(explorer.getByRole('region', { name: /First difference/ }).getByRole('heading'))
    .toHaveText('First difference: Member discount › if true › operand');
  await expect(explorer.getByRole('region', { name: /First difference/ })).toContainText('$100.04');
  await explorer.screenshot({ path: ('test-results/cs-33/checkout-fixture-view-desktop.png') });
});
