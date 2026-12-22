import {chromium} from '@playwright/test';
import assert from 'node:assert/strict';
const browser = await chromium.launch({channel:'chrome',headless:true});
try {
 for (const width of [320,375,1280]) {
  const page = await browser.newPage({viewport:{width,height:900}});
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto('http://127.0.0.1:49298/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('faults');
  await page.locator('[data-fault-enable]').waitFor({state:'visible'});
  assert.equal(await page.locator('[data-fault-enable]').isChecked(),false);
  await page.locator('[data-fault-preset]').selectOption('timeout');
  await page.locator('[data-fault-enable]').focus(); await page.keyboard.press('Space');
  await page.waitForFunction(() => document.querySelector('[data-fault-trace]')?.textContent.includes('Simulated timeout'));
  await page.locator('[data-fault-reset]').click();
  assert.equal(await page.locator('[data-fault-enable]').isChecked(),false);
  const box=await page.locator('[data-fault-enable]').boundingBox(); assert.ok(box && box.x>=0 && box.x+box.width<=width);
  await page.close();
 }
 console.log('PASS real application panel: 320/375/1280, disabled default, keyboard enable, timeout trace, reset, external hosts blocked');
} finally {await browser.close();}
