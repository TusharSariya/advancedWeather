import { test, expect } from '@playwright/test';
test('retained profile and failure semantics', async ({ page }) => {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto('/?offline=1');
  const result = await page.evaluate(async () => {
    const modulePath = '/src/extensions/horizon/model.ts';
    const m: typeof import('./model') = await import(modulePath);
    const p = m.getProfile('st-johns')!;
    const w = m.getProfile('whitbourne')!;
    const missing = m.normalize([{ A: -180, H_hor: 4.2 }, { A: 180, H_hor: 4.2 }]);
    let conflict = false;
    try { m.normalize([{ A: -180, H_hor: 1 }, { A: 180, H_hor: 2 }]); } catch { conflict = true; }
    return { count: p.samples.length, north: p.samples[0].altitude, spacing: p.samples.every((s, i) => s.bearing === i * 7.5), wrap: m.samplePair(p, 359)!.right.bearing, western: m.getProfile('western-alternative'), missing: missing[1].altitude, pair: m.samplePair({ ...p, samples: missing }, 10), datum: p.datum, longitude: w.longitude, conflict, stale: m.getComparison('whitbourne', null), otherTarget: m.getComparison('st-johns', '2027-01-10T00:00:00Z', 'synthetic'), jupiter: m.getComparison('st-johns', '2027-01-10T00:00:00Z', 'jupiter') !== null, defaultReference: m.getComparison('st-johns', '2027-01-10T00:00:00Z', null) !== null };
  });
  expect(result).toEqual({ count: 48, north: 4.2, spacing: true, wrap: 0, western: null, missing: null, pair: null, datum: 'unknown', longitude: -53.55, conflict: true, stale: null, otherTarget: null, jupiter: true, defaultReference: true });
});
for (const width of [320, 375, 1280]) test(`actual panel ${width}`, async ({ page }) => {
  await page.setViewportSize({ width, height: 900 });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto('/?offline=1');
  await page.locator('#extension-shell select').selectOption('horizon');
  await expect(page.locator('.horizon-view')).toContainText('Unknown horizon');
  await page.locator('[data-site="st-johns"]').click();
  await expect(page.locator('.horizon-view tbody tr')).toHaveCount(48);
  await expect(page.locator('.horizon-view')).toContainText('47.56°, -52.71°');
  await page.locator('[data-site="whitbourne"]').click();
  await expect(page.locator('.horizon-view')).toContainText('47.42°, -53.55°');
  await expect(page.locator('.horizon-view svg')).toBeVisible();
  await page.screenshot({ path: `/tmp/horizon-top-${width}.png` });
  await page.locator('.horizon-table').focus();
  await page.keyboard.press('ArrowDown');
  expect(await page.locator('.horizon-view').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.screenshot({ path: `/tmp/horizon-${width}.png` });
  await page.locator('#extension-shell select').selectOption('kit');
  await expect(page.locator('.horizon-view')).toHaveCount(0);
});
