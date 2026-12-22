import { chromium } from '../../../web/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';
const browser = await chromium.launch({headless:true,channel:'chrome'});
try {
 for (const width of [320,1280]) {
  const page = await browser.newPage({viewport:{width,height:900}});
  let external = 0;
  await page.route('**/*', route => { const u = new URL(route.request().url()); if(u.hostname !== '127.0.0.1') {external++; return route.abort();} return route.continue(); });
  await page.goto('http://127.0.0.1:49578');
  await page.locator('select').filter({has:page.locator('option[value="m4-routes"]')}).selectOption('m4-routes');
  await page.waitForSelector('[data-route-results] article');
  assert.match(await page.locator('[data-route-results]').innerText(), /unknown/);
  external = 0;
  await page.locator('select').filter({has:page.locator('option[value="gate"]')}).selectOption('gate');
  await page.waitForFunction(() => document.querySelector('[data-route-results]')?.textContent.includes('Gate closes'));
  assert.equal(await page.locator('[data-route-results] article').count(),3);
  assert.equal(external,0);
  await page.close();
 }
 console.log('PASS 320/1280 local route comparison, gate exclusion, zero external requests');
} finally {await browser.close();}
