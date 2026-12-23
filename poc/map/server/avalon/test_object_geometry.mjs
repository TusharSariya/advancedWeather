import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const trace = JSON.parse(await readFile(new URL(
  '../../../../docs/experiments/avalon/event-geometry/objects/simulated-trace.json',
  import.meta.url,
), 'utf8'));
const {chromium} = await import(process.env.PLAYWRIGHT_MODULE ||
  '../../web/node_modules/playwright-core/index.mjs');
const url = 'http://127.0.0.1:49711/';
const html = `<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>dialog { width: min(24rem, 80vw); overflow-wrap: anywhere }
label, output, button { display: block; margin: 0.5rem }</style>
<title>Object geometry simulation</title>
<button id="open">Sky positions simulation</button>
<dialog aria-labelledby="heading">
  <h1 id="heading">Sky positions simulation</h1>
  <fieldset><legend>Observer</legend>
    <label><input type="radio" name="site" value="st-johns" checked> St. John's</label>
    <label><input type="radio" name="site" value="whitbourne"> Whitbourne</label>
  </fieldset>
  <fieldset><legend>Target</legend>
    <label><input type="radio" name="target" value="fixture-field" checked> Field</label>
    <label><input type="radio" name="target" value="fixture-shower"> Radiant</label>
    <label><input type="radio" name="target" value="fixture-comet"> Comet</label>
    <label><input type="radio" name="target" value="gap"> Out of activity window</label>
  </fieldset>
  <output role="status"></output>
  <form method="dialog"><button>Close</button></form>
</dialog>
<script>
const trace = ${JSON.stringify(trace)};
const dialog = document.querySelector('dialog');
const opener = document.querySelector('#open');
const output = document.querySelector('output');
const local = new Intl.DateTimeFormat('en-CA', {timeZone: 'America/St_Johns',
  dateStyle: 'medium', timeStyle: 'short', hourCycle: 'h23'});
function render() {
  const site = dialog.querySelector('input[name=site]:checked');
  const target = dialog.querySelector('input[name=target]:checked');
  const row = trace.views[site.value][target.value];
  if (!row) {
    output.textContent = trace.checks.out_of_activity;
    return;
  }
  const [point] = row.points;
  output.textContent = [row.identity.name, row.identity.id, site.labels[0].textContent.trim(),
    local.format(new Date(point.valid_utc)), point.azimuth_deg.toFixed(1) + '° true azimuth',
    point.altitude_deg.toFixed(1) + '° airless altitude', row.provenance.source,
    row.provenance.uncertainty].join(' · ');
}
opener.onclick = () => { dialog.showModal(); render(); };
dialog.onclose = () => opener.focus();
dialog.onchange = render;
</script>
</html>`;

const browser = await chromium.launch({headless: true, channel: 'chrome'});
try {
  for (const viewport of [{width: 1280, height: 900}, {width: 320, height: 812}]) {
    const page = await browser.newPage({viewport, serviceWorkers: 'block'});
    page.setDefaultTimeout(5000);
    const blocked = [];
    await page.route('**/*', route => {
      if (route.request().url() === url) return route.fulfill({contentType: 'text/html', body: html});
      blocked.push(route.request().url());
      return route.abort();
    });
    await page.goto(url);
    const opener = page.getByRole('button', {name: 'Sky positions simulation'});
    await page.keyboard.press('Tab');
    assert.ok(await opener.evaluate(node => node === document.activeElement));
    await page.keyboard.press('Enter');
    const dialog = page.getByRole('dialog');
    const status = dialog.getByRole('status');
    await status.getByText(/fixture-field.*John's.*Invented #711 input.*±0.5°/).waitFor();
    assert.ok(await dialog.getByRole('radio', {name: "St. John's"}).evaluate(node => node === document.activeElement));
    await page.keyboard.press('ArrowDown');
    await status.getByText(/fixture-field.*Whitbourne/).waitFor();
    await page.keyboard.press('Tab');
    await page.keyboard.press('ArrowDown');
    await status.getByText(/fixture-shower.*Whitbourne/).waitFor();
    await page.keyboard.press('ArrowDown');
    await status.getByText(/fixture-comet.*Whitbourne/).waitFor();
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('ArrowUp');
    await status.getByText(/fixture-comet.*John's/).waitFor();
    await page.keyboard.press('Tab');
    await page.keyboard.press('ArrowDown');
    await status.getByText('Selected instant is outside supported coverage.').waitFor();
    assert.ok(await dialog.evaluate(node => node.scrollWidth <= node.clientWidth));
    await page.keyboard.press('Escape');
    await dialog.waitFor({state: 'hidden'});
    await page.waitForFunction(() => document.activeElement?.id === 'open');
    assert.deepEqual(blocked, []);
    console.log(JSON.stringify({viewport, simulationKeyboard: 'pass', externalAttempts: blocked.length}));
    await page.close();
  }
} finally {
  await browser.close();
}
