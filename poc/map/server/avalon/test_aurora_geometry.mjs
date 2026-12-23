import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || '../../web/node_modules/playwright-core/index.mjs');
const simulation = JSON.parse(execFileSync('uv', [
  'run', '--offline', '--with', 'fastapi==0.115.12', 'python', '-B',
  '-m', 'avalon.test_aurora_geometry', '--simulation',
], { encoding: 'utf8', env: { ...process.env, PYTHONPATH: 'poc/map/server' } }));
const origin = 'http://127.0.0.1:49710';
const html = `<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Simulated aurora directions</title><h1>Simulated aurora directions</h1>
${Object.entries(simulation).map(([label, view]) => `
<details><summary>${label === 'departure' ? 'Departure' : 'Reassessment'}</summary>
<p>Site ${view.site.id}. Revision ${view.forecast.edition.revision}.</p>
<p>Setup ${view.setup_local}. ${view.forecast_at_setup ? 'Forecast covers setup.' : 'Forecast expired before setup.'}</p>
<ul>${view.sectors.map(ray => `<li>${ray.label}, ${ray.compass_sector},
${ray.altitude_deg.toFixed(2)}° altitude. Angular uncertainty unknown.</li>`).join('')}</ul>
</details>`).join('')}`;

const browser = await chromium.launch({channel: 'chrome', headless: true});
try {
  for (const viewport of [{width: 1280, height: 900}, {width: 320, height: 812}]) {
    const page = await browser.newPage({viewport});
    const external = [];
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) {
        external.push(url.href);
        return route.abort();
      }
      return route.fulfill({contentType: 'text/html', body: html});
    });
    await page.goto(origin);
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.textContent), 'Departure');
    await page.keyboard.press('Enter');
    assert.equal(await page.getByText('Forecast expired before setup.', {exact: false}).isVisible(), true);
    const directions = await page.locator('details[open] li').allTextContents();
    assert.deepEqual(directions.map(label => Number(label.split(' ')[0])), [110, 200, 230]);
    assert.equal(directions.every(label => label.includes('Angular uncertainty unknown.')), true);
    await page.keyboard.press('Space');
    assert.equal(await page.locator('details[open]').count(), 0);
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.textContent), 'Reassessment');
    await page.keyboard.press('Enter');
    assert.equal(await page.getByText('Revision late.', {exact: false}).isVisible(), true);
    assert.equal(await page.getByText('Forecast covers setup.', {exact: false}).isVisible(), true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.deepEqual(external, []);
    console.log(JSON.stringify({viewport, keyboard: 'pass', externalAttempts: external.length}));
    await page.close();
  }
} finally {
  await browser.close();
}
