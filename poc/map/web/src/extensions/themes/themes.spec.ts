import { test, expect } from '@playwright/test';
const luminance = (hex: string) => {
  const rgb = hex.match(/\w\w/g)!.map(v => parseInt(v, 16) / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
  return rgb[0] * .2126 + rgb[1] * .7152 + rgb[2] * .0722;
};
test('computed palette contrast', () => {
  for (const [bg, text, line, focus] of [['0b141b', 'e4eef3', '95b5c4', 'adffe1'], ['160707', 'ffb2a8', 'e58e84', 'ffc7bd']]) {
    const ratios = [text, line, focus].map(c => (luminance(c) + .05) / (luminance(bg) + .05));
    console.log(bg, ratios); expect(ratios[0]).toBeGreaterThanOrEqual(4.5);
    ratios.slice(1).forEach(r => expect(r).toBeGreaterThanOrEqual(3));
  }
});
for (const width of [320, 375, 1280]) test(`offline themes ${width}`, async ({ page }) => {
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.setViewportSize({ width, height: 900 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/?offline=1');
  await expect(page.locator('#app')).toHaveAttribute('data-map-state', 'ready');
  await page.getByLabel('Explorer panel').selectOption('themes');
  const camera = () => page.evaluate(() => { const m = (window as any).basemap.getMap(); return [m.getCenter(), m.getZoom(), m.getBearing(), m.getPitch()]; });
  const before = await camera();
  const readout = await page.locator('#readout').textContent();
  for (const theme of ['dark', 'red']) {
    await page.getByLabel('Display mode').selectOption(theme);
    expect(await camera()).toEqual(before);
    expect(await page.locator('#readout').textContent()).toEqual(readout);
    await expect(page.locator('footer')).toBeVisible();
    await expect(page.locator('#app')).toHaveAttribute('data-theme', theme);
  }
  await page.getByLabel('Dark schematic fallback', { exact: false }).check();
  await expect(page.locator('.maplibregl-canvas')).toHaveCSS('opacity', '0');
  await page.evaluate(() => (window as any).basemap.fail());
  await page.getByLabel('Display mode').selectOption('dark');
  await expect(page.locator('#app')).toHaveAttribute('data-map-state', 'unavailable');
  await expect(page.locator('footer')).toBeVisible();
  await page.getByLabel('Explorer panel').selectOption('kit');
  await expect(page.locator('#app')).toHaveAttribute('data-theme', 'dark');
  await page.getByLabel('Explorer panel').selectOption('themes');
  await expect(page.getByLabel('Display mode')).toHaveValue('dark');
});
test('red mode covers dynamic emphasized text, marker and popup surfaces', async ({ page }) => {
  await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
  await page.goto('/?offline=1');
  await expect(page.locator('#app')).toHaveAttribute('data-map-state', 'ready');
  await page.getByLabel('Explorer panel').selectOption('themes');
  await page.getByLabel('Display mode').selectOption('red');
  // Simulate loaded readouts and a MapLibre popup without a live scene API.
  await page.evaluate(() => {
    document.querySelector('#readings')!.innerHTML = '<div><strong>St. John’s</strong><span>80% synthetic cloud</span></div>';
    document.querySelector('#valid-time')!.textContent = '22:00 NST · synthetic';
    const popup = document.createElement('div');
    popup.className = 'maplibregl-popup maplibregl-popup-anchor-bottom';
    popup.innerHTML = '<div class="maplibregl-popup-tip"></div><div class="maplibregl-popup-content"><strong>Synthetic popup</strong></div>';
    document.querySelector('#map')!.append(popup);
  });
  for (const selector of ['#readings strong', '#valid-time', '#coordinates', '.intro h1', '.maplibregl-popup-content strong', '.site-marker']) {
    for (const node of await page.locator(selector).all()) await expect(node).toHaveCSS('color', 'rgb(255, 178, 168)');
  }
  for (const selector of ['.site-marker', '.maplibregl-popup-content']) {
    for (const node of await page.locator(selector).all()) await expect(node).toHaveCSS('background-color', 'rgb(22, 7, 7)');
  }
  await expect(page.locator('.maplibregl-popup-tip')).toHaveCSS('border-top-color', 'rgb(22, 7, 7)');
});
