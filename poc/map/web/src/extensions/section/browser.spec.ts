import { test, expect } from '@playwright/test';
for (const width of [320, 375, 1280]) test(`section ${width}`, async ({ page }) => {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.route('**/api/**', route => route.fulfill({ status: 503, body: 'offline' }));
  await page.setViewportSize({ width, height: 900 }); await page.goto('/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('section');
  const view = page.locator('.section-panel'); await expect(view).toContainText('5.71° at 100 m');
  const height = page.getByLabel('Instrument height above ground (m)');
  await height.fill('2.9'); await height.press('ArrowUp'); await expect(view).toContainText('4.57° at 100 m');
  await page.getByLabel('Ray distance (m)').fill('0'); await expect(view).toContainText('Section unavailable'); await expect(view.locator('svg')).toBeHidden();
  await page.getByLabel('Ray distance (m)').fill('150'); await expect(view).toContainText('4.57°');
  expect(await view.evaluate(el => el.getBoundingClientRect().right <= innerWidth)).toBe(true);
  await page.getByLabel('Explorer panel').selectOption('kit'); await page.getByLabel('Explorer panel').selectOption('section'); await expect(view).toContainText('4.57°');
});
