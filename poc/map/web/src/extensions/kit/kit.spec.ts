import { test, expect } from '@playwright/test';
for (const width of [320, 375, 1280]) test(`offline evidence ${width}`, async ({ page }) => {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.setViewportSize({ width, height: 900 });
  await page.goto('/?offline=1');
  const nav = page.getByRole('combobox', { name: 'Explorer panel' });
  await nav.selectOption('kit');
  const shell = page.locator('#extension-shell');
  for (const state of ['simulated','computed','verified','unknown','loading','stale','failed'])
    await expect(shell.locator(`.kit-status[data-evidence="${state}"]`)).toHaveCount(1);
  await expect(shell).toContainText('0 (synthetic value)');
  await expect(shell).toContainText('Unknown — no value available');
  await expect(shell.locator('.kit-time')).toContainText('Active valid time');
  await page.emulateMedia({ forcedColors: 'active', reducedMotion: 'reduce' });
  await shell.locator('.kit-warning').evaluate(el => el.append(' Long label '.repeat(30)));
  await nav.focus();
  await page.keyboard.press('Tab');
  const summary = shell.locator('summary');
  await expect(summary).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(shell.locator('details')).toHaveAttribute('open', '');
  expect(await summary.evaluate(el => getComputedStyle(el).outlineStyle)).toBe('solid');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const a = await nav.boundingBox();
  for (const selector of ['.map-tools', '#timeline', '.marker-st-johns', '.marker-whitbourne']) {
    const b = await page.locator(selector).boundingBox();
    expect(a && b && (a.y + a.height <= b.y || b.y + b.height <= a.y || a.x + a.width <= b.x || b.x + b.width <= a.x)).toBeTruthy();
  }
  await nav.selectOption('');
  await expect(shell.locator('.kit-panel')).toHaveCount(0);
  await nav.selectOption('kit');
  await expect(shell.locator('.kit-panel')).toHaveCount(1);
});
