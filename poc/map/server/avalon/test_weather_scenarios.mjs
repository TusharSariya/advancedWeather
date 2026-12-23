import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const path = process.env.PLAYWRIGHT_MODULE || 'poc/map/web/node_modules/playwright-core/index.mjs';
const {chromium, devices} = await import(pathToFileURL(resolve(path)));
const origin = process.env.BASE_URL || 'http://127.0.0.1:49725';
const browser = await chromium.launch({channel: 'chrome', headless: true});

async function enter(page, control) {
  await control.focus();
  await page.keyboard.press('Enter');
}

try {
  for (const [name, options] of [
    ['desktop', {viewport: {width: 1280, height: 850}}],
    ['phone', devices['iPhone 13']],
  ]) {
    const context = await browser.newContext({...options, serviceWorkers: 'block'});
    const external = [], queries = [], errors = [], privateRequests = [];
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) {
        external.push(url.origin);
        return route.abort();
      }
      if (/-53\.522321|47\.418765/.test(url.href + (route.request().postData() ?? ''))) privateRequests.push(url.pathname);
      if (url.pathname === '/avalon/weather-scenarios') queries.push(url.search);
      return route.continue();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + '/avalon');
    const button = text => page.getByRole('button', {name: text, exact: true});
    await page.getByRole('slider', {name: 'Forecast time'}).waitFor();
    await page.evaluate(() => AvalonSelection.selectDevice([-53.522321, 47.418765], {
      accuracyM: 23, fixTimeUtc: '2026-12-23T01:00:00Z',
    }));
    await enter(page, button('Compare'));
    const open = button('Compare forecast scenarios');
    const dialog = page.getByRole('dialog', {name: 'Total cloud scenarios'});
    const evidence = dialog.getByLabel('Replay evidence');
    await enter(page, open);
    await dialog.waitFor();
    assert.equal(await evidence.evaluate(el => el === document.activeElement), true);
    async function run(key) {
      const pending = page.waitForResponse(res => res.url().endsWith('/avalon/weather-scenarios?case=' + key));
      await page.keyboard.press('Tab');
      const control = dialog.getByRole('button', {name: 'Run cloud replay'});
      assert.equal(await control.evaluate(el => el === document.activeElement), true);
      await page.keyboard.press('Enter');
      const response = await pending;
      assert.equal(response.ok(), true);
      await dialog.getByRole('status').getByText(/forecast replay · Newfoundland local time/).waitFor();
      return response.json();
    }
    await evidence.selectOption('baseline');
    const baseline = await run('baseline');
    assert.deepEqual(baseline.calculation.paths.map(path => path.weight), [.5, .25, .25]);
    assert.equal(await dialog.getByText(/Missing weight 25%/).count(), 1);
    await dialog.getByText('Inspect fixed scenario paths').focus();
    await page.keyboard.press('Enter');
    const paths = dialog.getByLabel('Scenario path');
    await paths.focus();
    await paths.selectOption('2');
    await dialog.getByText(/Masked native cell · synthetic_bitmap_zero/).waitFor();
    for (const selector of ['#weather-scenarios', 'body']) {
      assert.equal(await page.locator(selector).evaluate(el => el.scrollWidth <= el.clientWidth + 1), true);
    }
    await page.keyboard.press('Escape');
    await dialog.waitFor({state: 'hidden'});
    await page.waitForFunction(() => document.activeElement?.id === "weather-scenario-open");

    await enter(page, button('Map'));
    await enter(page, page.getByRole('button', {name: /^Layers \(/}));
    const wind = page.getByLabel('Wind model', {exact: true});
    const cloud = page.getByLabel('Cloud cover model', {exact: true});
    const originalCloud = await cloud.inputValue();
    assert.equal(await wind.inputValue(), 'wn');
    const windFrame = page.waitForResponse(res => {
      const url = new URL(res.url());
      return url.pathname === '/frame' && url.searchParams.get('field') === 'wind'
        && url.searchParams.get('model') === 'hr';
    });
    await wind.focus();
    await wind.selectOption('hr');
    assert.equal(await wind.inputValue(), 'hr');
    assert.equal(await cloud.inputValue(), originalCloud);
    assert.equal((await windFrame).ok(), true);
    await enter(page, page.getByRole('button', {name: 'Close layers'}));
    await enter(page, button('Compare'));
    await enter(page, open);
    assert.deepEqual(await run('baseline'), baseline);

    await evidence.focus();
    await evidence.selectOption('summary');
    await run('summary');
    await dialog.getByText(/ensemble mean · 52.5% total cloud/).first().waitFor();
    await dialog.getByText(/No member comparison is possible/).waitFor();
    assert.equal(await dialog.getByLabel('Scenario path').count(), 0);

    await evidence.focus();
    await evidence.selectOption('retained');
    const retained = await run('retained');
    assert.equal(retained.sourceRequests, 0);
    await enter(page, dialog.getByText('Earlier HRDPS #462 window and time gaps'));
    await dialog.getByText('00:00 UTC · #462 crop only. No WeatherNext 3 member hour.').waitFor();
    if (process.env.SCENARIO_RETAINED === '1') {
      assert.equal(retained.calculation.paths.length, 65);
      const stJohns = dialog.locator('.scenario-hour').first();
      await stJohns.getByRole('heading', {name: /Dec 22, 2026.*21:30/i}).waitFor();
      await stJohns.getByText(/WeatherNext 3.*64 of 64 members/).waitFor();
      await stJohns.getByText('HRDPS deterministic · 82.475% total cloud').waitFor();
      await stJohns.getByText('Clear-weight difference between models · 0 percentage points').waitFor();
      await enter(page, dialog.getByText('HRDPS source and native grid'));
      await dialog.getByText(/cell 2552475 · centre/).waitFor();
    }
    await page.keyboard.press('Escape');
    await dialog.waitFor({state: 'hidden'});
    await enter(page, button('Trip'));
    await page.getByRole('heading', {name: 'Observing window'}).waitFor();
    assert.deepEqual(queries, ['?case=baseline', '?case=baseline', '?case=summary', '?case=retained']);
    assert.deepEqual(external, []);
    assert.deepEqual(privateRequests, []);
    assert.deepEqual(errors, []);
    console.log(`${name}: keyboard, wind override, private point, local replay and Trip passed; zero external requests`);
    await context.close();
  }
} finally {
  await browser.close();
}
