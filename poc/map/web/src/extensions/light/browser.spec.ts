import { test, expect } from '@playwright/test';
for (const width of [320, 375, 1280]) test(`light UI ${width}`, async ({ page }) => {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.route('**/api/**', route => route.fulfill({status:503, body:'Offline fixture transport unavailable'}));
  await page.setViewportSize({ width, height: 900 });
  await page.goto('/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('light');
  const view = page.locator('.light-panel');
  await expect(view).toContainText('Light context unavailable');
  await expect(view.locator('tbody tr')).toHaveCount(0);
  // Exercise the real runtime API with a valid fixture time, independently of frame transport.
  await page.evaluate(async () => {
    const { extensions } = await import(/* @vite-ignore */ String('/src/main.ts'));
    (await extensions).select({ validUTC: '2027-01-10T00:00:00Z', frameStatus: 'ready' });
  });
  const site = page.getByLabel('Light illustrative site');
  await site.focus(); await expect(site).toBeFocused(); await site.selectOption('st-johns');
  await expect(site).toHaveValue('st-johns');
  await expect(view).toContainText('75% illuminated · Below horizon');
  await expect(view.locator('tbody tr')).toHaveCount(10);
  await page.getByLabel('Missing evidence example').selectOption('moon');
  await expect(view).toContainText('75% illuminated · Unknown');
  await expect(view.locator('tbody tr').first().locator('td').nth(2)).toHaveText('Unknown / 80');
  await page.getByLabel('Missing evidence example').selectOption('sun');
  await expect(view).toContainText('twilight unknown');
  await expect(view.locator('tbody tr').first().locator('td').nth(1)).toHaveText('Unknown / 270');
  await page.evaluate(async () => { const { extensions } = await import(/* @vite-ignore */ String('/src/main.ts')); (await extensions).select({site:'whitbourne'}); });
  await expect(site).toHaveValue('whitbourne');
  expect(await view.evaluate(el => el.getBoundingClientRect().right <= innerWidth)).toBe(true);
  await page.evaluate(async () => { const { extensions } = await import(/* @vite-ignore */ String('/src/main.ts')); (await extensions).select({site:'unsupported'}); });
  await expect(view).toContainText('Light context unavailable');
  await expect(view.locator('tbody tr')).toHaveCount(0);
});
