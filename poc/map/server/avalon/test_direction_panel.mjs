import assert from 'node:assert/strict';

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || '../../web/node_modules/playwright-core/index.mjs');
const origin = process.env.BASE_URL || 'http://127.0.0.1:49718';
const retained = process.env.DIRECTION_RETAINED === '1';
const browser = await chromium.launch({headless: true, channel: 'chrome'});
const december = '2026-12-23T06:00:00Z';

try {
  for (const viewport of [{width: 1280, height: 900}, {width: 320, height: 812}]) {
    const page = await browser.newPage({viewport});
    const external = [];
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) {
        external.push(url.origin);
        return route.abort();
      }
      if (!retained && url.pathname === '/avalon/direction' && url.searchParams.get('selected') === december) {
        return route.fulfill({json: {
          horizon: {
            valid_utc: december, status: 'unknown', gaps: ['missing_terrain_sector'],
            position: {azimuth_deg: 145.518, altitude_deg: 51.66, source: 'Synthetic ray'},
          },
          cloud: {
            model: 'HRDPS', status: 'available', grid_version: 'synthetic',
            overhead: {cell_id: 1, cloud_percent: 62.35, gap: null},
            cells: Array.from({length: 18}, (_, i) => ({
              cell_id: i === 17 ? null : i + 1,
              gap: i === 17 ? 'outside_grid' : i === 16 ? 'masked_cell' : null,
              start_m: i * 2000, end_m: (i + 1) * 2000, cloud_percent: 62.35,
            })),
            evidence: {initialization: 'synthetic', receipt: 'synthetic', expires: 2e9},
          },
          effective_weather_cutoff_utc: december,
        }});
      }
      return route.continue();
    });
    await page.goto(origin + '/avalon');
    const forecast = page.getByRole('slider', {name: 'Forecast time'});
    const original = await forecast.inputValue();
    const menu = page.locator('.avalon-more summary');
    await menu.focus();
    await page.keyboard.press('Enter');
    for (let i = 0; i < 3; i++) await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'sky-open');
    await page.keyboard.press('Enter');

    const dialog = page.getByRole('dialog');
    const compare = dialog.getByRole('button', {name: 'Compare terrain and cloud'});
    const panel = dialog.getByRole('region', {name: 'Horizon and directional cloud'});
    const status = panel.getByRole('status');
    await compare.focus();
    await page.keyboard.press('Enter');
    await status.getByText(/Jan 9, 2027.*NASA\/JPL Horizons/).waitFor();
    assert.equal(await panel.getByRole('list').count(), 0);

    await dialog.getByLabel('Illustrative observer').focus();
    await page.keyboard.press('w');
    await panel.waitFor({state: 'hidden'});
    await dialog.getByRole('button', {name: 'December 23 at 02:30'}).focus();
    await page.keyboard.press('Enter');
    await compare.focus();
    await page.keyboard.press('Enter');
    await status.getByText(/Dec 23, 2026.*02:30.*145.52°.*Terrain unknown.*Cloud interception is unknown/).waitFor();
    await panel.getByText(/Overhead.*62.35%/).waitFor();
    const strip = panel.getByRole('list', {name: /ordered by distance/});
    assert.equal(await strip.getByRole('listitem').count(), retained ? 47 : 18);
    if (!retained) {
      await strip.getByText(/Masked native cell/).waitFor();
      await strip.getByText(/Coverage gap.*Outside the retained grid/).waitFor();
    }
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'direction-cells');
    await page.keyboard.press('ArrowRight');
    await page.waitForFunction(() => document.querySelector('#direction-cells').scrollLeft > 0);
    assert.ok(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth));
    await page.keyboard.press('Escape');
    await dialog.waitFor({state: 'hidden'});
    await page.waitForFunction(() => document.activeElement?.matches('.avalon-more summary'));
    assert.equal(await forecast.inputValue(), original);
    assert.deepEqual(external, []);
    console.log(JSON.stringify({viewport, keyboard: 'pass', forecastPreserved: true,
      januaryCloudWithheld: true, retained, externalAttempts: external.length}));
    await page.close();
  }
} finally {
  await browser.close();
}
