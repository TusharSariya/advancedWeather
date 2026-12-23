import assert from 'node:assert/strict';

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || '../../web/node_modules/playwright-core/index.mjs');
const origin = process.env.BASE_URL || 'http://127.0.0.1:49708';
const browser = await chromium.launch({headless: true, channel: 'chrome'});
async function press(page, control, key = 'Enter') {
  await control.focus();
  await page.keyboard.press(key);
}

async function expectStatus(panel, text) {
  await panel.getByRole('status').getByText(text, {exact: typeof text === 'string'}).waitFor();
}

async function expectText(panel, text) {
  await panel.locator('dl').getByText(text, {exact: typeof text === 'string'}).waitFor();
}

try {
  for (const viewport of [{width: 1280, height: 900}, {width: 320, height: 812}]) {
    const page = await browser.newPage({viewport});
    page.setDefaultTimeout(10_000);
    const external = [];
    const allowed = ['site', 'event', 'evidence', 'selected', 'cutoff', 'setup'];
    const observed = [];
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) {
        external.push(url.href);
        return route.abort();
      }
      if (url.pathname === '/avalon/events') observed.push(url.searchParams);
      return route.continue();
    });
    await page.goto(origin + '/avalon');
    const forecast = page.locator('input[aria-label="Forecast time"]');
    await forecast.waitFor({state: 'attached'});
    const original = await forecast.inputValue();
    const clock = await forecast.getAttribute('aria-valuetext');
    const menu = page.locator('.avalon-more summary');
    await press(page, menu);
    await page.locator('#sky-open').waitFor();
    await press(page, page.locator('#sky-open'));
    const dialog = page.getByRole('dialog');
    const panel = dialog.locator('#dated-events');
    const summary = panel.locator('summary');
    await press(page, summary, 'Space');
    assert.ok(await panel.evaluate(element => element.open));

    const observer = panel.getByLabel('Event observer');
    const event = panel.getByLabel('Event type');
    const evidence = panel.getByLabel('Event evidence');
    const selected = panel.getByLabel('Event date and time (UTC)');
    const cutoff = panel.getByLabel('Event decision cutoff (UTC)');
    const setup = panel.getByLabel('Event setup complete (UTC, optional)');
    const preset = panel.getByRole('button', {name: 'Use catalogue date'});
    const show = panel.getByRole('button', {name: 'Show dated event'});
    await page.keyboard.press('Tab');
    assert.equal(await observer.evaluate(element => element === document.activeElement), true);
    await press(page, preset);
    await expectText(panel, /108\.1°/);
    await expectText(panel, /2027-01-10T02:30:00Z.*Jan 9, 2027.*23:00:00/);
    await press(page, observer, 'w');
    await press(page, show);
    await expectText(panel, /107\.3°/);

    await selected.fill('2026-12-23T01:00');
    await press(page, show);
    await expectStatus(panel, /No exact sample/);
    assert.equal(await panel.getByText(/107\.3°/).count(), 0);

    await press(page, evidence, 's');
    async function choose(name) {
      await press(page, event, name[0].toLowerCase());
      assert.equal(await event.locator('option:checked').textContent(), name);
      await press(page, preset);
    }

    await choose('Solar eclipse');
    await expectStatus(panel, /Simulation.*Solar eclipse.*Whitbourne.*partial only/);
    await expectText(panel, 'C1');
    await expectText(panel, 'C4');
    assert.equal(await panel.getByText('C2', {exact: true}).count(), 0);
    await choose('Lunar eclipse');
    await expectText(panel, /23 s/);

    await choose('Aurora');
    await expectText(panel, /12\.55° altitude/);
    await expectText(panel, /14\.72° altitude/);
    await setup.fill('2027-01-10T23:10');
    await press(page, show);
    await expectStatus(panel, /expired before setup/);
    assert.equal(await panel.getByText(/12\.55° altitude/).count(), 0);
    await cutoff.fill('2027-01-10T21:10');
    await press(page, show);
    await expectText(panel, 'Documented at setup');
    await expectText(panel, 'late');
    await choose('Catalogue field');
    await expectText(panel, '1.20° × 0.60°');
    await choose('Meteor radiant');
    await expectText(panel, 'Ideal zenithal hourly rate');
    await choose('Comet');
    await expectText(panel, /fixture-comet/);

    await press(page, observer, 's');
    await choose('Occultation');
    await expectText(panel, '5 s');
    await expectText(panel, /01:21:03Z.*21:51:03/);
    await choose('Illuminated pass');
    await expectText(panel, /01:20:15Z.*21:50:15 \(America\/St_Johns\)$/);
    await press(page, observer, 'w');
    await press(page, show);
    await expectStatus(panel, /observer or frame mismatch/);
    assert.equal(await panel.getByText(/01:20:15Z/).count(), 0);
    await press(page, evidence, 'r');
    await press(page, preset);
    await expectStatus(panel, /Retained sources.*element set.*unavailable/);

    await choose('Aurora');
    const requireRetainedAurora = process.env.EXPECT_RETAINED_AURORA === '1';
    await expectStatus(panel, requireRetainedAurora ? /unverified forecast/ : /unverified forecast|No qualified edition/);
    if (requireRetainedAurora || await panel.getByText('Native grid intensity', {exact: true}).count()) {
      await panel.locator('dt').getByText('Native grid intensity', {exact: true}).locator('+ dd').getByText('0', {exact: true}).waitFor();
    }

    for (const query of observed) {
      assert.ok([...query.keys()].every(key => allowed.includes(key)));
      assert.match(query.get('site'), /^(st-johns|whitbourne)$/);
    }
    assert.ok(observed.length >= 16);
    assert.ok(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth));
    await page.keyboard.press('Escape');
    await dialog.waitFor({state: 'hidden'});
    await page.waitForFunction(() => document.activeElement?.matches('.avalon-more summary'));
    assert.equal(await forecast.inputValue(), original);
    assert.equal(await forecast.getAttribute('aria-valuetext'), clock);
    assert.deepEqual(external, []);
    console.log(JSON.stringify({viewport, keyboard: 'pass', forecastPreserved: true,
      eventRequests: observed.length, externalAttempts: external.length}));
    await page.close();
  }
} finally {
  await browser.close();
}
