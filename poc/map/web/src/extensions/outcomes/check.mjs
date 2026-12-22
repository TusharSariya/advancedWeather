import {chromium} from '@playwright/test';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'chrome',headless:true});
try {
 for(const width of [320,375,1280]) {
  const page=await browser.newPage({viewport:{width,height:900}});
  await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.continue():r.abort());
  await page.goto('http://127.0.0.1:49294/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('outcomes');
  await page.locator('[data-option="leave-later"]').waitFor();
  assert.match(await page.locator('[data-option="leave-later"]').innerText(),/-15/);
  const select=page.getByLabel('Counterfactual');await select.selectOption('home-cloudy');
  assert.equal(await select.inputValue(),'home-cloudy');
  assert.match(await page.locator('[data-option="leave-now"]').innerText(),/20\s+20/);
  await select.selectOption('unobserved');assert.match(await page.locator('[data-option="leave-now"]').innerText(),/Unknown/);
  assert.match(await page.locator('.outcome-results').innerText(),/43 joint successes, 24 rescues, 9 losses, 24 joint failures/);
  await page.getByRole('button',{name:'Edit shared timeline'}).focus();await page.keyboard.press('Enter');
  await page.getByLabel('Setup minutes at both sites').fill('100');
  await page.getByRole('button',{name:'Apply sandbox'}).click();
  await page.getByLabel('Explorer panel').selectOption('outcomes');
  await page.locator('[data-option="leave-now"]').waitFor();
  assert.match(await page.locator('[data-option="leave-now"]').innerText(),/Goal missed/);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.close();
 }
 const page=await browser.newPage();
 await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'?r.continue():r.abort());
 await page.route('**/api/extensions/v1/replay?*',r=>r.fulfill({status:503,body:'unavailable'}));
 await page.goto('http://127.0.0.1:49294/?offline=1');await page.getByLabel('Explorer panel').selectOption('outcomes');
 await page.getByText('Retained evidence unavailable or invalid. No comparison displayed.').waitFor();
 assert.equal(await page.locator('.outcome-results').innerText(),'');
 console.log('Production UI/API offline, keyboard, shared timeline, responsive and error checks passed');
} finally {await browser.close();}
