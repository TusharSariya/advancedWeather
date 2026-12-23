import assert from 'node:assert/strict';

const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || '../../web/node_modules/playwright-core/index.mjs');
const origin = process.env.BASE_URL || 'http://127.0.0.1:49722';
const browser = await chromium.launch({channel: 'chrome', headless: true});

async function enter(page, locator) {
  await locator.focus();
  await page.keyboard.press('Enter');
}

try {
  for (const viewport of [{width: 1280, height: 900}, {width: 320, height: 812}]) {
    const page = await browser.newPage({viewport});
    const external = [];
    const replayQueries = [];
    const privateRequests = [];
    page.setDefaultTimeout(8000);
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) {
        external.push(url.href);
        return route.abort();
      }
      if (/-53\.522321|47\.418765/.test(url.href + (route.request().postData() ?? ''))) privateRequests.push(url.pathname);
      if (url.pathname === '/avalon/directional-replay') replayQueries.push(url.search);
      return route.continue();
    });
    await page.goto(origin + '/avalon');
    const forecast = page.getByRole('slider', {name: 'Forecast time'});
    const forecastValue = await forecast.inputValue();
    const menu = page.locator('.avalon-more summary');
    await enter(page, menu);
    for (let i = 0; i < 3; i++) await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'sky-open');
    await page.keyboard.press('Enter');

    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Illustrative observer').focus();
    await page.keyboard.press('w');
    const sky = dialog.getByRole('region', {name: 'Directional method replay'});
    const skyResponse = page.waitForResponse(res => res.url().endsWith('/avalon/directional-replay?scenario=bank'));
    await sky.getByLabel('Directional evidence').focus();
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'direction-sky-run');
    await page.keyboard.press('Enter');
    const skyTrace = await (await skyResponse).json();
    await sky.getByRole('status').getByText(/Simulated outcomes/).waitFor();
    await sky.getByRole('heading', {name: /Jan 9, 2027.*20:30.*8.4°.*78.7°/}).waitFor();
    await sky.getByRole('heading', {name: /Jan 9, 2027.*22:00.*23.6°.*95.1°/}).waitFor();
    assert.equal(await sky.getByText(/fail.*Opaque cloud/).count(), 3);
    await sky.getByText(/Visual · pass.*contrast 0.6/).waitFor();
    await sky.getByText(/Camera · unknown.*Uninterrupted exposure/).waitFor();
    await sky.getByText(/Telescope · unknown.*Qualified seeing/).waitFor();
    await sky.getByText(/Terrain clear · Overhead transmission 1 · Target path transmission 0/).waitFor();
    await enter(page, sky.getByText('Cell path and optical depth').first());
    await sky.getByText(/bank.*10110|bank.*10,110/).first().waitFor();
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));

    const scenario = sky.getByLabel('Directional evidence');
    await scenario.selectOption('masked-bank');
    assert.equal(await sky.getByText(/fail.*Opaque cloud/).count(), 0);
    await enter(page, sky.getByRole('button', {name: 'Run directional replay'}));
    await sky.getByText(/Target path transmission unknown/).first().waitFor();
    await enter(page, sky.getByText('Cell path and optical depth').first());
    await sky.getByText(/bank.*Masked native cell/).first().waitFor();
    await scenario.selectOption('late-receipt');
    await enter(page, sky.getByRole('button', {name: 'Run directional replay'}));
    await sky.getByText(/Visual · unknown.*Cloud transmission/).first().waitFor();
    await enter(page, sky.getByText('Source and UTC timing').first());
    await sky.getByText(/Complete receipt 2027-01-09T23:45:00Z/).first().waitFor();

    await scenario.selectOption('retained');
    await enter(page, sky.getByRole('button', {name: 'Run directional replay'}));
    await sky.getByRole('status').getByText(/Retained weather context/).waitFor();
    if (process.env.DIRECTION_RETAINED === '1') {
      await sky.getByRole('heading', {name: /Dec 23, 2026.*02:30.*51.7°.*145.5°/}).waitFor();
      await sky.getByText(/HRDPS overhead total cloud 62.35%.*2494042.*47 bearing intervals/).waitFor();
      await enter(page, sky.getByText('HRDPS cells along bearing'));
      await sky.getByText(/Native cell 2478842.*100,000 surface m.*57.025%/).waitFor();
    }
    await dialog.getByLabel('Target').selectOption('moon');
    await sky.getByText('Choose Whitbourne and Jupiter to run this replay.').waitFor();
    assert.equal(await sky.getByText('Source and UTC timing').count(), 0);
    await page.keyboard.press('Escape');
    await dialog.waitFor({state: 'hidden'});
    await page.waitForFunction(() => document.activeElement?.matches('.avalon-more summary'));
    assert.equal(await forecast.inputValue(), forecastValue);

    await enter(page, page.getByRole('button', {name: 'Trip', exact: true}));
    const trip = page.getByRole('region', {name: 'Directional method replay'});
    await page.getByLabel('Destination', {exact: true}).selectOption('whitbourne');

    // A device fix is local and may be set as a Trip origin. Only the scenario
    // token leaves the page when inspecting the fixed Whitbourne destination.
    await page.evaluate(() => AvalonSelection.selectDevice([-53.522321, 47.418765], {accuracyM: 23, fixTimeUtc: '2026-12-23T01:00:00Z'}));
    await page.getByLabel('Trip origin source').selectOption('inspected');
    await enter(page, page.getByRole('button', {name: 'Set origin'}));
    const bankResponse = page.waitForResponse(url => url.url().endsWith('/avalon/directional-replay?scenario=bank'));
    await enter(page, trip.getByRole('button', {name: 'Run directional replay'}));
    const tripTrace = await (await bankResponse).json();
    assert.equal(tripTrace.version, 'avalon-directional-replay/v1');
    assert.deepEqual(tripTrace, skyTrace);
    assert.equal(tripTrace.rows[0].methods[0].key.site, 'whitbourne');
    await trip.getByText(/Visual · pass/).waitFor();
    await page.evaluate(() => {
      const model = document.querySelector('#default');
      model.value = 'hr';
      model.dispatchEvent(new Event('change'));
    });
    assert.equal(await trip.getByText(/Visual · pass/).count(), 0);
    await enter(page, trip.getByRole('button', {name: 'Run directional replay'}));
    await trip.getByText(/Visual · pass/).waitFor();
    await page.getByLabel('Destination', {exact: true}).selectOption('');
    await trip.getByText(/Choose Whitbourne as the Trip destination/).waitFor();
    assert.equal(await trip.getByText(/Visual · pass/).count(), 0);
    assert.deepEqual(replayQueries, [
      '?scenario=bank', '?scenario=masked-bank', '?scenario=late-receipt', '?scenario=retained',
      '?scenario=bank', '?scenario=bank',
    ]);
    assert.deepEqual(external, []);
    assert.deepEqual(privateRequests, []);
    console.log(JSON.stringify({viewport, keyboard: 'pass', trip: 'pass', focusRestored: true,
      externalAttempts: external.length, privateCoordinatesSent: false}));
    await page.close();
  }
} finally {
  await browser.close();
}
