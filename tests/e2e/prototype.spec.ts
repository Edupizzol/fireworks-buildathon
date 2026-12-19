import { expect, test } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/');
});

test('education example opens with the 6.99 pass/fail divergence', async ({ page }) => {
  await expect(page.getByRole('heading', { name: 'CounterSpec' })).toBeVisible();
  await expect(page.locator('.mode-badge').filter({ hasText: 'Static example mode' })).toBeVisible();
  await expect(page.getByRole('tab', { name: /Education/ })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('.requirement-text').getByText('Students pass with a minimum grade of 7.0.')).toBeVisible();
  await expect(page.getByRole('button', { name: /Highlighted evidence/ }).first()).toBeVisible();

  const interpretations = page.getByRole('region', { name: 'Interpretations' });
  await expect(interpretations.getByRole('button', { name: /Round first/ })).toBeVisible();
  await expect(interpretations.getByRole('button', { name: /Compare first/ })).toBeVisible();

  const counterexample = page.getByRole('region', { name: 'Shared counterexample' });
  await expect(counterexample.getByText('A student with grade 6.99 can pass or fail depending on rounding order.')).toBeVisible();
  await expect(counterexample.locator('.input-chip').filter({ hasText: 'grade' })).toContainText('6.99');
  const diffRow = counterexample.locator('.diff-row').filter({ hasText: 'passed' });
  await expect(diffRow).toContainText('Differs');
  await expect(diffRow).toContainText('A');
  await expect(diffRow).toContainText('true');
  await expect(diffRow).toContainText('B');
  await expect(diffRow).toContainText('false');

  const results = page.getByRole('region', { name: 'Observable results' });
  await expect(results.locator('.observable-block').filter({ hasText: 'displayed' })).toContainText('Agrees');
  await expect(results.locator('.observable-block').filter({ hasText: 'passed' })).toContainText('Differs');

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(overflow).toBe(false);
});

test('switches across all three domain examples and keeps generic output rendering', async ({ page }) => {
  await page.getByRole('tab', { name: /Checkout/ }).click();
  await expect(page.locator('.requirement-text').getByText('Members get an extra 10% off.')).toBeVisible();
  const interpretations = page.getByRole('region', { name: 'Interpretations' });
  await expect(interpretations.getByRole('button')).toHaveCount(4);
  await expect(interpretations.getByRole('button', { name: /Additive · before/ })).toBeVisible();
  const counterexample = page.getByRole('region', { name: 'Shared counterexample' });
  await expect(counterexample.getByText('The same $110.00 member order totals $77.00, $87.00, $79.20, or $89.20.')).toBeVisible();
  await expect(counterexample.locator('.diff-row').filter({ hasText: 'total' })).toContainText('$77.00');
  await expect(counterexample.locator('.diff-row').filter({ hasText: 'total' })).toContainText('$89.20');
  const results = page.getByRole('region', { name: 'Observable results' });
  await expect(results.locator('.result-cell')).toHaveCount(4);

  await page.getByRole('tab', { name: /Employment/ }).click();
  await expect(page.locator('.requirement-text').getByText('An overtime hour earns a 50% premium.')).toBeVisible();
  await expect(interpretations.getByRole('button')).toHaveCount(2);
  await expect(counterexample.getByText('The same hour pays $34.00 or $36.00 depending on the weekend premium basis.')).toBeVisible();
  await expect(counterexample.locator('.diff-row').filter({ hasText: 'total_pay' })).toContainText('$34.00');
  await expect(counterexample.locator('.diff-row').filter({ hasText: 'total_pay' })).toContainText('$36.00');
});

test('keyboard navigation, interpretation selection, evidence and case inspection work', async ({ page }) => {
  const educationTab = page.getByRole('tab', { name: /Education/ });
  const checkoutTab = page.getByRole('tab', { name: /Checkout/ });
  await educationTab.focus();
  await page.keyboard.press('ArrowRight');
  await expect(checkoutTab).toBeFocused();
  await expect(checkoutTab).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('ArrowLeft');
  await expect(educationTab).toBeFocused();

  const interpretations = page.getByRole('region', { name: 'Interpretations' });
  const compareFirst = interpretations.getByRole('button', { name: /Compare first/ });
  await compareFirst.focus();
  await page.keyboard.press('Enter');
  await expect(compareFirst).toHaveAttribute('aria-pressed', 'true');
  const trace = page.getByRole('region', { name: 'Execution trace' });
  await expect(trace).toContainText('B · 6.99');
  await expect(trace).toContainText('Step-by-step trace');
  await trace.getByText('Output expressions (2)').click();
  await expect(trace).toContainText('(var(grade) >= ref(cutoff))');

  const highlight = page.getByRole('button', { name: /Highlighted evidence/ }).first();
  await highlight.click();
  await expect(page.locator('.evidence-callout')).toContainText('Students pass with a minimum grade of 7.0.');
  await expect(page.locator('.evidence-callout')).toContainText('Rounding timing');

  const counterexample = page.getByRole('region', { name: 'Shared counterexample' });
  await counterexample.getByRole('button', { name: /6\.94/ }).click();
  await expect(counterexample.getByText('All interpretations produce the same compared values at this input.')).toBeVisible();
  await expect(counterexample.locator('.diff-row')).toHaveCount(0);
  await counterexample.getByRole('button', { name: /6\.99/ }).click();
  await expect(counterexample.locator('.diff-row').filter({ hasText: 'passed' })).toBeVisible();
});

test('equivalent scope and UNKNOWN/UNSUPPORTED state samples render clearly', async ({ page }) => {
  const comparison = page.getByRole('region', { name: 'Comparison & equivalence' });
  await comparison.getByRole('button', { name: /Displayed grade only/ }).click();
  await expect(comparison.getByText('Equivalent within domain')).toBeVisible();
  await expect(comparison.getByText('Equivalent group')).toBeVisible();
  await expect(comparison.getByText('no disagreement within domain')).toBeVisible();
  const counterexample = page.getByRole('region', { name: 'Shared counterexample' });
  await expect(counterexample.getByText('No counterexample in the active scope')).toBeVisible();
  await expect(counterexample.getByText('Equivalent scope')).toBeVisible();

  await expect(comparison.getByText('Other pair outcomes')).toBeVisible();
  await expect(comparison.getByText('Static UI samples — not live analysis')).toBeVisible();
  await expect(comparison.locator('.state-sample').filter({ hasText: 'timed out' })).toContainText('UNKNOWN');
  await expect(comparison.locator('.state-sample').filter({ hasText: 'UNKNOWN' })).toContainText('timed out');
  await expect(comparison.locator('.state-sample').filter({ hasText: 'Unsupported' })).toContainText('no counterexample is claimed');
});

test('mobile viewport remains usable without horizontal page overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'CounterSpec' })).toBeVisible();
  await expect(page.getByRole('tab', { name: /Education/ })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Shared counterexample' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Interpretations' })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(overflow).toBe(false);
});
