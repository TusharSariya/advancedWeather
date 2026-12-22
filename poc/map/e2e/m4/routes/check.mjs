import { chromium } from '../../../web/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';
const browser = await chromium.launch({headless:true,channel:'chrome',args:['--enable-unsafe-swiftshader']});
try {
 for (const width of [320,1280]) {
  const page = await browser.newPage({viewport:{width,height:900}});
  let external = 0;
  await page.route('**/*', route => { const u = new URL(route.request().url()); if(u.hostname !== '127.0.0.1') {external++; return route.abort();} return route.continue(); });
  await page.goto((process.env.BASE_URL||'http://127.0.0.1:49472')+'/?offline=1&forecast=1');
  await page.locator('select').filter({has:page.locator('option[value="m4-routes"]')}).selectOption('m4-routes');
  await page.waitForSelector('[data-route-results] article');
  assert.match(await page.locator('[data-route-results]').innerText(), /unknown/);
  await page.locator('select').filter({has:page.locator('option[value="gate"]')}).selectOption('gate');
  await page.waitForFunction(() => document.querySelector('[data-route-results]')?.textContent.includes('Gate closes'));
  assert.equal(await page.locator('[data-route-results] article').count(),3);
  await page.getByRole('slider',{name:'Provider valid time'}).fill('2');
  await page.waitForFunction(()=>document.querySelector('[data-trip-decision]')?.dataset.tripDecision === '2026-12-23T02:00:00+00:00');
  assert.match(await page.locator('[data-route-results]').innerText(),/Outside the retained 2027 building season/);
  await page.getByRole('button',{name:'Compare constraints',exact:true}).press('Enter');
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  assert.equal(external,0);
  await page.close();
 }
 console.log('PASS 320/1280 local route comparison, gate exclusion, zero external requests');
} finally {await browser.close();}
