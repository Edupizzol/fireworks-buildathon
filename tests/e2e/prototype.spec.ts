import { expect, test, type Page } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/?view=fixtures');
});

async function openDetails(page: Page, title: string) {
  const section = page.locator('details.detail-section').filter({ has: page.locator('summary', { hasText: title }) });
  if (!(await section.evaluate(element => (element as HTMLDetailsElement).open))) {
    await section.locator('summary').click();
  }
  return section;
}

test('education example opens with the 6.99 pass/fail divergence above the fold', async ({ page }) => {
  await expect(page.getByRole('heading', { name: 'CounterSpec' })).toBeVisible();
  await expect(page.locator('.mode-badge').filter({ hasText: 'Static example mode' })).toBeVisible();
  await expect(page.getByRole('tab', { name: /Education/ })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('.requirement-text').getByText('Students pass with a minimum grade of 7.0.')).toBeVisible();
  await expect(page.getByRole('button', { name: /Highlighted evidence/ }).first()).toBeVisible();
  await expect(page.getByRole('button', { name: /Ambiguous: Rounding timing/ })).toBeVisible();

  const interpretations = page.getByRole('region', { name: 'Possible interpretations' });
  await expect(interpretations.getByRole('button', { name: /Round first/ })).toBeVisible();
  await expect(interpretations.getByRole('button', { name: /Compare first/ })).toBeVisible();

  const counterexample = page.getByRole('region', { name: 'Verified counterexample' });
  const question = counterexample.getByRole('heading', { name: 'A student receives 6.99. Do they pass?' });
  await expect(question).toBeInViewport();
  await expect(counterexample.locator('.input-chip').filter({ hasText: 'Grade' })).toContainText('6.99');
  const roundFirst = counterexample.locator('.outcome').filter({ hasText: 'Round first' });
  const compareFirst = counterexample.locator('.outcome').filter({ hasText: 'Compare first' });
  await expect(roundFirst).toContainText('6.99 → 7.0');
  await expect(roundFirst).toContainText('Pass');
  await expect(compareFirst).toContainText('6.99 < 7.0');
  await expect(compareFirst).toContainText('Fail');
  await expect(compareFirst.locator('.outcome-value')).toBeInViewport();
  await expect(counterexample.locator('.verdict')).toContainText('Outcome differs');

  // Raw boolean values and the agrees/differs breakdown stay available in the technical details.
  const results = await openDetails(page, 'All results');
  await expect(results.locator('[data-observable="displayed"]')).toContainText('Agrees');
  await expect(results.locator('[data-observable="passed"]')).toContainText('Differs');
  await expect(results.locator('[data-observable="passed"]')).toContainText('true');
  await expect(results.locator('[data-observable="passed"]')).toContainText('false');

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(overflow).toBe(false);
});

test('switches across all three domain examples and keeps generic output rendering', async ({ page }) => {
  await page.getByRole('tab', { name: /Checkout/ }).click();
  await expect(page.locator('.requirement-text').getByText('Members get an extra 10% off.')).toBeVisible();
  const interpretations = page.getByRole('region', { name: 'Possible interpretations' });
  await expect(interpretations.getByRole('button')).toHaveCount(4);
  await expect(interpretations.getByRole('button', { name: /Additive · before/ })).toBeVisible();
  const counterexample = page.getByRole('region', { name: 'Verified counterexample' });
  await expect(counterexample.getByRole('heading', { name: 'A member orders $110.00. What do they pay?' })).toBeVisible();
  await expect(counterexample.locator('.input-chip').filter({ hasText: 'Subtotal' })).toContainText('$110.00');
  await expect(counterexample.locator('.outcome')).toHaveCount(4);
  await expect(counterexample.locator('.outcome').filter({ hasText: 'Additive · before' })).toContainText('$77.00');
  await expect(counterexample.locator('.outcome').filter({ hasText: 'Sequential · after' })).toContainText('$89.20');
  await expect(counterexample.locator('.verdict')).toContainText('differs by up to $12.20');
  const results = await openDetails(page, 'All results');
  await expect(results.locator('tbody tr')).toHaveCount(5);
  await expect(results.locator('[data-observable="total"] td')).toHaveCount(4);

  await page.getByRole('tab', { name: /Employment/ }).click();
  await expect(page.locator('.requirement-text').getByText('An overtime hour earns a 50% premium.')).toBeVisible();
  await expect(interpretations.getByRole('button')).toHaveCount(2);
  await expect(counterexample.locator('.outcome').filter({ hasText: 'Weekend on base' })).toContainText('$34.00');
  await expect(counterexample.locator('.outcome').filter({ hasText: 'overtime-inclusive' })).toContainText('$36.00');
});

test('active tab always matches the displayed example, including immediately after a switch', async ({ page }) => {
  for (const [tab, text] of [
    ['Checkout', 'Members get an extra 10% off.'],
    ['Employment', 'An overtime hour earns a 50% premium.'],
    ['Education', 'Students pass with a minimum grade of 7.0.'],
  ] as const) {
    await page.getByRole('tab', { name: new RegExp(tab) }).click();
    const state = await page.evaluate(() => {
      const tabs = [...document.querySelectorAll<HTMLElement>('[role="tab"]')];
      const panel = document.querySelector<HTMLElement>('[role="tabpanel"]');
      return {
        selected: tabs.filter(item => item.getAttribute('aria-selected') === 'true').map(item => item.id),
        styled: tabs.filter(item => item.classList.contains('is-active')).map(item => item.id),
        backgrounds: tabs.map(item => getComputedStyle(item).backgroundColor),
        labelledBy: panel?.getAttribute('aria-labelledby'),
      };
    });
    expect(state.selected).toEqual([`example-tab-${tab.toLowerCase()}`]);
    expect(state.styled).toEqual(state.selected);
    expect(state.labelledBy).toBe(state.selected[0]);
    // No mid-transition highlight: exactly one tab carries the active background.
    expect(new Set(state.backgrounds).size).toBe(2);
    await expect(page.locator('.requirement-text')).toContainText(text);
  }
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

  const interpretations = page.getByRole('region', { name: 'Possible interpretations' });
  const compareFirst = interpretations.getByRole('button', { name: /Compare first/ });
  await compareFirst.focus();
  await page.keyboard.press('Enter');
  await expect(compareFirst).toHaveAttribute('aria-pressed', 'true');
  const traceSection = await openDetails(page, 'Execution trace');
  await expect(traceSection.locator('summary')).toContainText('Compare first · 6.99');
  const trace = page.getByRole('region', { name: 'Execution trace' });
  await expect(trace).toContainText('B · 6.99');
  await expect(trace).toContainText('Step-by-step trace');
  await expect(trace).toContainText('Output expressions (2)');
  await expect(trace).toContainText('(var(grade) >= ref(cutoff))');

  const highlight = page.getByRole('button', { name: /Highlighted evidence/ }).first();
  await highlight.click();
  await expect(page.locator('.evidence-callout')).toContainText('Students pass with a minimum grade of 7.0.');
  await expect(page.locator('.evidence-callout')).toContainText('Rounding timing');
  await highlight.click();
  await expect(page.locator('.evidence-callout')).toHaveCount(0);

  const counterexample = page.getByRole('region', { name: 'Verified counterexample' });
  await counterexample.getByRole('button', { name: /6\.94/ }).click();
  await expect(counterexample.getByText('All interpretations produce the same compared values at this input.')).toBeVisible();
  await expect(counterexample.locator('.verdict--agrees')).toContainText('Same result');
  await expect(counterexample.locator('.outcome.is-different')).toHaveCount(0);
  await counterexample.getByRole('button', { name: /6\.99/ }).click();
  await expect(counterexample.locator('.verdict--differs')).toContainText('Outcome differs');
});

test('equivalent scope and UNKNOWN/UNSUPPORTED state samples render clearly', async ({ page }) => {
  await openDetails(page, 'Solver verification and equivalence');
  const comparison = page.getByRole('region', { name: 'Comparison & equivalence' });
  await comparison.getByRole('button', { name: /Displayed grade only/ }).click();
  await expect(comparison.getByText('Equivalent within domain')).toBeVisible();
  await expect(comparison.getByText('Equivalent group')).toBeVisible();
  await expect(comparison.getByText('no disagreement within domain')).toBeVisible();
  const counterexample = page.getByRole('region', { name: 'Verified counterexample' });
  await expect(counterexample.getByText('No counterexample in the active scope')).toBeVisible();
  await expect(counterexample.getByText('Equivalent scope')).toBeVisible();

  await expect(comparison.getByText('Other pair outcomes')).toBeVisible();
  await expect(comparison.getByText('Static UI samples — not live analysis')).toBeVisible();
  await expect(comparison.locator('.state-sample').filter({ hasText: 'timed out' })).toContainText('Unknown');
  await expect(comparison.locator('.state-sample').filter({ hasText: 'Unknown' })).toContainText('timed out');
  await expect(comparison.locator('.state-sample').filter({ hasText: 'Unsupported' })).toContainText('no counterexample is claimed');
});

test('technical details start collapsed and open with the keyboard', async ({ page }) => {
  const sections = page.locator('details.detail-section');
  await expect(sections).toHaveCount(6);
  for (const open of await sections.evaluateAll(items => items.map(item => (item as HTMLDetailsElement).open))) {
    expect(open).toBe(false);
  }
  const summary = page.locator('details.detail-section summary', { hasText: 'Source evidence' });
  await summary.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('region', { name: 'Source evidence' })).toBeVisible();
});

test('mobile viewport shows the disagreement without horizontal page overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/?view=fixtures');
  await expect(page.getByRole('heading', { name: 'CounterSpec' })).toBeVisible();
  await expect(page.getByRole('tab', { name: /Education/ })).toBeVisible();
  const counterexample = page.getByRole('region', { name: 'Verified counterexample' });
  await expect(counterexample.locator('.outcome-value').last()).toBeInViewport();
  await expect(page.getByRole('region', { name: 'Possible interpretations' })).toBeAttached();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(overflow).toBe(false);
});
