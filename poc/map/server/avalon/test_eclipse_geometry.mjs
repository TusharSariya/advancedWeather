import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || '../../web/node_modules/playwright-core/index.mjs');
const trace = await readFile(new URL(
  '../../../../docs/experiments/avalon/event-geometry/eclipses/trace.json', import.meta.url), 'utf8');
const origin = 'http://127.0.0.1:49709';
const proof = `<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Eclipse replay proof</title>
<button id="site" type="button">Change observer</button>
<button id="event" type="button">Next event</button>
<p role="status"></p>
<script type="module">
  const { simulated, retained } = await fetch('/trace').then(response => response.json());
  const site = document.querySelector('#site');
  const event = document.querySelector('#event');
  const status = document.querySelector('[role="status"]');
  const events = ['solar', 'lunar', 'retained'];
  let observer = 'st-johns';
  let eventIndex = 0;
  function show() {
    const kind = events[eventIndex];
    if (kind === 'retained') {
      const data = retained[observer];
      status.textContent = data.source + ' lunar altitude ' + data.selected.altitude_deg.toFixed(1)
        + '° at ' + data.selected.valid_utc + '. Eclipse phases unavailable.';
      return;
    }
    const data = simulated[observer][kind];
    status.textContent = data.status;
    if (data.support?.full_c2_c3) {
      status.textContent += ' · C2 ' + data.contacts.C2 + ' · C3 ' + data.contacts.C3
        + ' · ' + data.support.central.duration_seconds + ' seconds';
    } else if (data.mathematical_horizon && data.mathematical_horizon !== data.status) {
      status.textContent += ' · ' + data.mathematical_horizon;
    }
  }
  site.addEventListener('click', () => {
    observer = observer === 'st-johns' ? 'whitbourne' : 'st-johns';
    show();
  });
  event.addEventListener('click', () => {
    eventIndex = (eventIndex + 1) % events.length;
    show();
  });
  show();
</script>`;

const browser = await chromium.launch({ headless: true, channel: 'chrome' });
try {
  for (const viewport of [{ width: 1280, height: 900 }, { width: 320, height: 812 }]) {
    const page = await browser.newPage({ viewport, serviceWorkers: 'block' });
    page.setDefaultTimeout(8000);
    page.on('pageerror', error => console.error(error));
    const external = [];
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) {
        external.push(url.origin);
        return route.abort();
      }
      if (url.pathname === '/') return route.fulfill({ contentType: 'text/html', body: proof });
      if (url.pathname === '/trace') return route.fulfill({ contentType: 'application/json', body: trace });
      return route.abort();
    });
    await page.goto(origin);
    const status = page.getByRole('status');
    await status.getByText(/central.*18:01:00Z.*18:03:00Z.*120 seconds/).waitFor();
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'site');
    await page.keyboard.press('Enter');
    await status.getByText('partial-only', { exact: true }).waitFor();
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'event');
    await page.keyboard.press('Enter');
    await status.getByText('resolved · crosses-horizon', { exact: true }).waitFor();
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Enter');
    await status.getByText('below-horizon', { exact: true }).waitFor();
    await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    await status.getByText(/NASA\/JPL Horizons lunar altitude 63.5°.*Eclipse phases unavailable/).waitFor();
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Enter');
    await status.getByText(/NASA\/JPL Horizons lunar altitude 63.2°.*Eclipse phases unavailable/).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(external, []);
    console.log(JSON.stringify({ viewport, keyboard: 'pass', externalAttempts: external.length }));
    await page.close();
  }
} finally {
  await browser.close();
}
