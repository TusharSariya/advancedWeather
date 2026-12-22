import {chromium} from '@playwright/test';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'chrome',headless:true});
try {
 for(const width of [320,375,1280]) {
  const page=await browser.newPage({viewport:{width,height:900}});
  await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.continue():r.abort());
  await page.goto('http://127.0.0.1:49291/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('timeline');
  await page.getByRole('button',{name:'Apply sandbox'}).waitFor();
  await page.waitForFunction(()=>document.querySelector('.timeline-results')?.textContent.includes('20 usable minutes'));
  assert.ok((await page.locator('.timeline-results').innerText()).includes('22:15'));
  await page.getByLabel('Return deadline (UTC)').fill('2027-01-10T02:55:00Z');
  await page.getByRole('button',{name:'Apply sandbox'}).focus();await page.keyboard.press('Enter');
  assert.ok((await page.locator('.timeline-results').innerText()).includes('Latest observing end Jan 9, 22:00'));
  await page.getByRole('button',{name:'Restore frozen baseline'}).click();
  assert.equal(await page.getByLabel('Return deadline (UTC)').inputValue(),'2027-01-10T04:30:00Z');
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.close();
 }
 console.log('Real production API and built UI passed offline at 320/375/1280');
} finally {await browser.close();}
