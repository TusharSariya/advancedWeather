import {chromium} from '@playwright/test';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'chrome',headless:true});
try {
 for(const width of [320,375,1280]) {
  const page=await browser.newPage({viewport:{width,height:900}});
  await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.continue():r.abort());
  await page.goto('http://127.0.0.1:49292/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('route');
  await page.getByText('Journey unavailable.',{exact:false}).waitFor();
  await page.route('**/api/extensions/v1/replay?**',r=>r.fulfill({json:{version:1,scene:'jupiter-trip-m1',retained:{trace:{synthetic:true,options:[{},{},{}]}}}}));
  await page.getByLabel('Explorer panel').selectOption('timeline');
  await page.getByRole('button',{name:'Apply sandbox'}).waitFor({state:'visible'});
  await page.waitForFunction(()=>document.querySelector('.timeline-results')?.textContent.includes('20 usable minutes'));
  await page.getByLabel('Explorer panel').selectOption('route');
  assert.match(await page.locator('.route-results').innerText(),/21:00 · dry/);
  assert.match(await page.locator('.route-results').innerText(),/21:15 · fog/);
  await page.getByLabel('Remove later waypoint sample').focus(); await page.keyboard.press('Space');
  assert.match(await page.locator('.route-results').innerText(),/21:15 · unknown/);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.getByRole('button',{name:'M1 trip mode · Exit'}).click();
  assert.equal(await page.locator('.route-results').innerText(),'');
  await page.close();
 }
 console.log('Real application route UI: 320/375/1280, keyboard, missing sample and mode exit passed');
} finally {await browser.close();}
