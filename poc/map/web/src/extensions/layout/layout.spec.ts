import { test, expect } from '@playwright/test';
for (const [width, height] of [[320,680],[375,812],[1280,900],[667,375],[640,450]]) test(`layout ${width}x${height}`, async ({ page }) => {
 await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
 await page.setViewportSize({width,height});
 await page.goto('/?offline=1');
 await expect(page.locator('#app')).toHaveAttribute('data-map-state','ready');
 await page.getByRole('button',{name:'Fit island'}).click();
 const geometry = await page.evaluate(() => {
  const map=(window as any).basemap.getMap(); const box=map.getContainer().getBoundingClientRect();
  const tip=map.project([-55.5,46.6]);
  return {tip:box.top+tip.y, timeline:document.querySelector('#timeline')!.getBoundingClientRect().top, width:document.documentElement.scrollWidth};
 });
 expect(geometry.tip).toBeLessThan(geometry.timeline);
 expect(geometry.width).toBe(width);
 await page.getByLabel('Explorer panel').selectOption('kit');
 await expect(page.getByText('Reading the evidence')).toBeVisible();
 await page.getByRole('button',{name:'Close feature'}).focus();
 await page.keyboard.press('Escape');
 await expect(page.getByLabel('Explorer panel')).toBeFocused();
 await expect(page.getByLabel('Explorer panel')).toHaveValue('');
 await page.evaluate(() => (window as any).basemap.fail());
 await expect(page.locator('#app')).toHaveAttribute('data-map-state','unavailable');
 await expect(page.locator('#readout')).toBeVisible();
 await page.getByRole('button',{name:'Retry map'}).click();
 await expect(page.locator('#app')).toHaveAttribute('data-map-state','ready');
});
