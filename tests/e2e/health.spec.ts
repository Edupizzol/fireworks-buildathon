import { expect, test } from '@playwright/test';

test('the browser reads health from the running backend', async ({ page }) => {
  const health = page.waitForResponse('**/health');
  await page.goto('/');
  expect((await health).status()).toBe(200);
  await expect(page.getByRole('heading', { name: 'CounterSpec' })).toBeVisible();
  await expect(page.getByRole('status')).toHaveText('Backend is healthy.');
});

test('the status page reports an unavailable backend', async ({ page }) => {
  await page.route('**/health', (route) => route.abort());
  await page.goto('/');
  await expect(page.getByRole('status')).toHaveText(/Backend unavailable/);
});
