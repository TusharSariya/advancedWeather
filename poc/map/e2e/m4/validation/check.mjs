import { chromium } from '../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const browser = await chromium.launch({channel: 'chrome'});
try {
  for (const width of [320, 1280]) {
    const page = await browser.newPage({viewport: {width, height: 900}});
    let external = 0;
    await page.route('**/*', route => {
      if (new URL(route.request().url()).origin !== 'http://127.0.0.1:49573') { external++; return route.abort(); }
      return route.continue();
    });
    await page.goto('http://127.0.0.1:49573');
    await page.getByRole('button', {name:'Read local validation'}).click();
    await page.waitForFunction(() => document.querySelector('pre')?.textContent.includes('Paired slots: 1'));
    assert.match(await page.locator('pre').textContent(), /visual COAST-A: unknown/);
    const response = await page.request.get('http://127.0.0.1:49573/api/extensions/v1/m4_validation/quality?SEEDED_PRIVATE_MARKER');
    assert.equal(response.status(), 400);
    assert(! (await response.text()).includes('SEEDED_PRIVATE_MARKER'));
    assert.equal(external, 0);
    await page.close();
  }
  console.log('PASS: real local API and built component at 320/1280; no external requests; private query rejected');
} finally { await browser.close(); }
