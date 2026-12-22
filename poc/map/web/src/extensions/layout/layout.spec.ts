import { test, expect } from '@playwright/test';
for (const [width, height] of [[320,680],[375,812],[1280,900],[1280,800],[820,600],[667,375],[640,450]]) test(`layout ${width}x${height}`, async ({ page }) => {
 await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
 await page.setViewportSize({width,height});
 await page.goto('/?offline=1');
 await expect(page.locator('#app')).toHaveAttribute('data-map-state','ready');
 await expect(page.locator('#app')).toHaveAttribute('data-layout-ready', 'true');
 await page.getByRole('button',{name:'Fit island'}).click();
 const geometry = await page.evaluate(() => {
  const map=(window as any).basemap.getMap(); const box=map.getContainer().getBoundingClientRect();
  const tip=map.project([-55.5,46.6]);
  return {tip:box.top+tip.y, timeline:document.querySelector('#timeline')!.getBoundingClientRect().top, width:document.documentElement.scrollWidth};
 });
 expect(geometry.tip).toBeLessThan(geometry.timeline);
 expect(geometry.width).toBe(width);
 await page.locator('.marker-whitbourne').focus();
 await page.keyboard.press('Enter');
 await expect(page.locator('#readout')).not.toContainText('Outside coverage');
 await page.getByLabel('Explorer panel').selectOption('kit');
 await expect(page.getByText('Reading the evidence')).toBeVisible();
 await expect.poll(() => page.evaluate(() => {
  const panel = document.querySelector('#extension-shell')!.getBoundingClientRect();
  return ['.marker-st-johns', '.marker-whitbourne', '#timeline', 'footer'].map(selector => {
   const r = document.querySelector(selector)!.getBoundingClientRect();
   return panel.left < r.right && panel.right > r.left && panel.top < r.bottom && panel.bottom > r.top;
  });
 })).toEqual([false, false, false, false]);
 // Traverse actual long-panel controls with the keyboard; disclosure must scroll
 // into view and activate without a pointer or dismissing the panel.
 await page.getByLabel('Explorer panel').focus();
 await page.keyboard.press('Tab');
 await expect(page.locator('.kit-disclosure summary')).toBeFocused();
 await page.keyboard.press('Enter');
 await expect(page.locator('.kit-disclosure')).toHaveAttribute('open', '');
 const camera = await page.evaluate(() => {
  const map = (window as any).basemap.getMap();
  map.jumpTo({center: [-55, 48], zoom: 6});
  return [map.getCenter().lng, map.getCenter().lat, map.getZoom()];
 });
 await page.evaluate(() => { document.querySelector<HTMLElement>('#timeline')!.hidden = true; });
 if (width > 1000) {
  await expect(page.locator('#timeline')).toBeHidden();
  await expect.poll(() => page.evaluate(() => {
   const panel = document.querySelector<HTMLElement>('#extension-shell')!;
   const footer = document.querySelector('footer')!.getBoundingClientRect();
   const expected = Math.max(80, Math.min(innerHeight, footer.top) - panel.getBoundingClientRect().top - 12);
   return Math.abs(parseFloat(getComputedStyle(panel).maxHeight) - expected);
  })).toBeLessThan(1);
  await expect.poll(() => page.locator('#extension-shell').evaluate(el => el.getBoundingClientRect().height)).toBeGreaterThan(200);
 }
 await page.waitForTimeout(100);
 expect(await page.evaluate(() => { const m=(window as any).basemap.getMap(); return [m.getCenter().lng,m.getCenter().lat,m.getZoom()]; })).toEqual(camera);
 await page.evaluate(() => { document.querySelector<HTMLElement>('#timeline')!.hidden = false; });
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

for (const width of [1001, 1024, 1280, 1440]) {
 for (const theme of ['original', 'red']) {
  test(`long panel retry ${width} ${theme}`, async ({page}) => {
   await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
   await page.setViewportSize({width, height:1000});
   await page.goto('/?offline=1');
   await expect(page.locator('#app')).toHaveAttribute('data-layout-ready','true');
   await page.getByLabel('Explorer panel').selectOption('themes');
   await page.getByLabel('Display mode').selectOption(theme);
   await page.getByLabel('Explorer panel').selectOption('tripdemo');
   await expect.poll(() => page.evaluate(() => {
    const panel = document.querySelector('#extension-shell')!.getBoundingClientRect();
    return ['.marker-st-johns', '.marker-whitbourne', '#timeline'].map(selector => {
     const r = document.querySelector(selector)!.getBoundingClientRect();
     return panel.left < r.right && panel.right > r.left && panel.top < r.bottom && panel.bottom > r.top;
    });
   })).toEqual([false, false, false]);
   await page.evaluate(() => (window as any).basemap.fail());
   await expect(page.locator('.map-status')).toBeVisible();
   expect(await page.evaluate(() => {
    const a = document.querySelector('.map-status')!.getBoundingClientRect();
    const b = document.querySelector('#extension-shell')!.getBoundingClientRect();
    return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
   })).toBe(false);
   const retry = page.getByRole('button',{name:'Retry map',exact:true});
   await expect(retry).toBeVisible();
   expect(await retry.evaluate(button => {
    const r=button.getBoundingClientRect();
    return button.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
   })).toBe(true);
   // No force: this must pass the browser's pointer hit-test with the panel open.
   await retry.click();
   await expect(page.locator('#app')).toHaveAttribute('data-map-state','ready');
   await expect(page.getByLabel('Explorer panel')).toHaveValue('tripdemo');
   await page.evaluate(() => (window as any).basemap.fail());
   await retry.focus();
   await expect(retry).toBeFocused();
   await page.keyboard.press('Enter');
   await expect(page.locator('#app')).toHaveAttribute('data-map-state','ready');
   await expect(page.locator('#timeline')).toBeVisible();
  });
 }
}
