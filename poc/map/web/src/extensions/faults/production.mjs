import { chromium } from '@playwright/test';
import assert from 'node:assert/strict';
const browser = await chromium.launch({channel:'chrome',headless:true});
try {
  const page = await browser.newPage();
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  const requests=[];
  page.on('request', request => requests.push(new URL(request.url()).pathname));
  await page.goto('http://127.0.0.1:8000/?offline=1');
  await page.getByLabel('Explorer panel').waitFor();
  // Wait for all asynchronously discovered extensions before asserting absence.
  await page.waitForLoadState('networkidle');
  assert.equal(await page.locator('option[value="faults"]').count(),0);
  assert.equal(await page.locator('[data-fault-enable], [data-fault-preset], [data-fault-retry], [data-fault-reset]').count(),0);
  assert.equal(requests.some(path=>path.startsWith('/api/') && path.includes('fault')),false);
  for (const path of ['/api/extensions/v1/faults', '/api/extensions/v1/faults/reset']) {
    const response = await page.request.get('http://127.0.0.1:8000'+path);
    assert.equal(response.status(),404);
  }
  console.log('PASS production: no fault panel, controls, fault API requests or registered fault routes');
} finally { await browser.close(); }
