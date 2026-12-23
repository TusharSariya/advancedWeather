import assert from 'node:assert/strict';

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || '../../web/node_modules/playwright-core/index.mjs');
const origin = process.env.BASE_URL || 'http://127.0.0.1:49708';
const retainedMoon = process.env.EXPECT_RETAINED_MOON === '1';
const browser = await chromium.launch({headless: true, channel: 'chrome'});

try {
  for (const viewport of [{width: 1280, height: 900}, {width: 320, height: 812}]) {
    const page = await browser.newPage({viewport});
    page.setDefaultTimeout(8000);
    const external = [];
    await page.route('**/*', route => {
      const url = route.request().url();
      if (new URL(url).origin === origin) return route.continue();
      external.push(url);
      return route.abort();
    });
    await page.goto(origin + '/avalon');
    const forecast = page.locator('input[aria-label="Forecast time"]');
    await forecast.waitFor({state: 'attached'});
    const original = await forecast.inputValue();
    const clock = await forecast.getAttribute('aria-valuetext');
    const menu = page.locator('.avalon-more summary');
    await menu.focus();
    await page.keyboard.press('Enter');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'sky-open');
    await page.keyboard.press('Enter');
    const dialog = page.getByRole('dialog');
    const result = dialog.getByRole('status');
    await result.getByText(/Jan 9, 2027.*23:00.*108.1°/).waitFor();
    assert.equal(await dialog.locator('tbody tr').count(), 11);
    const site = dialog.getByLabel('Illustrative observer');
    await site.focus();
    await page.keyboard.press('w');
    await result.getByText(/Whitbourne.*107.3°/).waitFor();
    const dec = dialog.getByRole('button', {name: 'December 22 at 21:30'});
    await dec.focus();
    await page.keyboard.press('Enter');
    await result.getByText(/Dec 22, 2026.*21:30.*No exact sample/).waitFor();
    assert.equal(await dialog.locator('tbody tr').count(), 0);

    await dialog.getByLabel('Target').focus();
    await page.keyboard.press('m');
    await dialog.getByLabel('View').focus();
    await page.keyboard.press('e');
    if (retainedMoon) {
      await result.getByText(/Eligible replay.*Whitbourne.*Moon.*131.7°/).waitFor();
      assert.equal(await dialog.locator('tbody tr').count(), 4);
    } else {
      await result.getByText(/Moon.*°|missing, expired or invalid/).waitFor();
    }
    await dialog.getByText('Feature transit: unavailable.', {exact: false}).waitFor();
    assert.ok(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth));
    await page.keyboard.press('Escape');
    await dialog.waitFor({state: 'hidden'});
    await page.waitForFunction(() => document.activeElement?.matches('.avalon-more summary'));
    assert.equal(await forecast.inputValue(), original);
    assert.equal(await forecast.getAttribute('aria-valuetext'), clock);
    assert.deepEqual(external, []);
    console.log(JSON.stringify({viewport, keyboard: 'pass', forecastPreserved: true,
      januaryCleared: true, retainedMoonRequired: retainedMoon, externalAttempts: external.length}));
    await page.close();
  }
} finally {
  await browser.close();
}
