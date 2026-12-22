import { test, expect } from '@playwright/test';
for (const width of [320,1280]) test(`method evidence at ${width}`, async ({page})=>{
 await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.continue():r.abort());
 await page.route('**/api/**',r=>r.fulfill({status:503,body:'offline'}));
 await page.setViewportSize({width,height:900}); await page.goto('/?offline=1');
 await page.getByLabel('Explorer panel').selectOption('m3-observing');
 const p=page.locator('.observing-panel');
 await expect(p).toContainText('0.8');
 for(const method of ['camera','telescope','visual']) {await page.getByLabel('Observing method').selectOption(method); await expect(p).toContainText('Method guidance: unknown'); await expect(p).toContainText('2026-12-22T22:00:00-03:30'); await expect(p.getByLabel('Illustrative town')).toHaveValue('stjohns');}
 await page.getByLabel('Remove target track').check(); await expect(p).toContainText('missing track'); await expect(p).toContainText('0.8');
 await page.getByLabel('Unsupported seeing feed').check(); await expect(p).toContainText('unsupported source');
 await page.getByLabel('Delay setup').check(); await expect(p).toContainText('coverage expired before setup completion'); await expect(p).toContainText('2026-12-22T23:10:00-03:30'); await expect(p).toContainText('2026-12-23T01:30:00Z (point only; no duration)');
 expect(await p.evaluate(e=>e.scrollWidth<=e.clientWidth)).toBe(true);
 await page.getByLabel('Observing method').focus(); await expect(page.getByLabel('Observing method')).toBeFocused();
});
