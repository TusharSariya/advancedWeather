import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || '../../web/node_modules/playwright-core/index.mjs');
const trace = await readFile(new URL(
  '../../../../docs/experiments/avalon/event-geometry/brief-events/trace.json', import.meta.url), 'utf8');
const origin = 'http://127.0.0.1:49712';
const proof = `<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Brief event replay proof</title>
<h1>Brief event replay proof</h1>
<p id="weather"></p>
<button id="observer" type="button">Change occultation observer</button>
<button id="event" type="button">Next replay case</button>
<p role="status"></p>
<script type="module">
  const trace = await fetch('/trace').then(response => response.json());
  const [start, end] = trace.weather_frame_times_utc;
  const time = instant => instant.slice(11);
  const nt = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/St_Johns', hourCycle: 'h23', day: 'numeric', month: 'short',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  });
  document.querySelector('#weather').textContent = 'Weather frames ' + time(start) + ' and ' + time(end);
  const status = document.querySelector('[role=status]');
  const sites = ['st-johns', 'whitbourne'];
  let site = 0;
  let event = 0;
  function render() {
    const simulated = trace.simulated;
    const shadow = simulated.occultation.sites[sites[site]];
    const pass = simulated.illuminated_pass;
    const messages = [
      'Simulated ' + sites[site] + ' · ' + time(shadow.contacts.ingress_utc) + ' to '
        + time(shadow.contacts.egress_utc) + ' · ' + shadow.interval.duration_seconds + ' seconds'
        + ' · ' + nt.format(new Date(shadow.contacts.ingress_utc)) + ' (America/St_Johns)',
      'Simulated pass · rise ' + time(pass.rise_utc) + ' · peak ' + time(pass.culmination_utc)
        + ' · set ' + time(pass.set_utc) + ' · ' + pass.illuminated_intervals.length + ' illuminated intervals',
      'Coarse timing · ' + simulated.coarse_occultation.reason,
      'Stale elements · ' + simulated.stale_pass.stale_data_reasons.join(', '),
      'Retained evidence · ' + trace.retained.occultation.reason + ' · ' + trace.retained.illuminated_pass.reason,
    ];
    status.textContent = messages[event];
  }
  document.querySelector('#observer').addEventListener('click', () => {
    site = (site + 1) % sites.length;
    render();
  });
  document.querySelector('#event').addEventListener('click', () => {
    event = (event + 1) % 5;
    render();
  });
  render();
</script>`;

const browser = await chromium.launch({ headless: true, channel: 'chrome' });
try {
  for (const viewport of [{ width: 1280, height: 900 }, { width: 320, height: 812 }]) {
    const page = await browser.newPage({ viewport, serviceWorkers: 'block' });
    page.setDefaultTimeout(8000);
    const errors = [];
    const external = [];
    page.on('pageerror', error => errors.push(error.message));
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
    await status.getByText(/Simulated st-johns.*01:21:03Z to 01:21:08Z.*5 seconds.*Jan 9.*21:51:03/).waitFor();
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'observer');
    await page.keyboard.press('Space');
    await status.getByText(/Simulated whitbourne.*4 seconds/).waitFor();
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'event');
    for (const expected of [/rise 01:20:15Z.*peak 01:21:00Z.*set 01:21:45Z.*2 illuminated intervals/,
      /Coarse timing.*insufficient-timing-precision/, /Stale elements.*event-window-exceeds-element-age-limit/,
      /Retained evidence.*local-shadow-prediction-unavailable.*local-pass-geometry-unavailable/]) {
      await page.keyboard.press('Enter');
      await status.getByText(expected).waitFor();
    }
    await page.keyboard.press('Enter');
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Enter');
    await status.getByText(/Simulated st-johns.*5 seconds/).waitFor();
    await page.getByText('Weather frames 01:00:00Z and 02:00:00Z', { exact: true }).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(external, []);
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ viewport, keyboard: 'pass', externalAttempts: external.length }));
    await page.close();
  }
} finally {
  await browser.close();
}
