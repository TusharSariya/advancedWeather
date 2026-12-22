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
  await page.locator('[data-fault-enable]').check();
  await page.waitForFunction(() => !document.querySelector('[data-fault-status]')?.textContent.includes('Displayed: none'));
  await page.waitForFunction(() => /Cloud [0-9.]+%/.test(document.querySelector('[data-fault-point]')?.textContent ?? ''));
  await page.locator('[data-fault-enable]').uncheck();
  await page.locator('[data-fault-preset]').selectOption('timeout');
  await page.locator('[data-fault-enable]').focus(); await page.keyboard.press('Space');
  await page.waitForFunction(() => document.querySelector('[data-fault-trace]')?.textContent.includes('Simulated timeout'));
  assert.match(await page.locator('[data-fault-status]').textContent(), /Displayed: none/);
  await page.locator('#seek').fill('7');
  await page.waitForFunction(() => document.querySelector('[data-fault-point]')?.textContent.includes('01:45:00'));
  assert.match(await page.locator('[data-fault-point]').textContent(), /Cloud [0-9.]+%/);
  await page.locator('[data-fault-preset]').selectOption('out-of-order');
  await page.waitForTimeout(300);
  await page.locator('#seek').fill('8');
  await page.locator('[data-fault-preset]').selectOption('recovery');
  await page.waitForFunction(() => {const t=document.querySelector('[data-fault-status]')?.textContent ?? ''; return t.includes('02:00:00') && !t.includes('Displayed: none');});
  const displayed=await page.locator('[data-fault-status]').textContent();
  await page.locator('[data-fault-flush]').click();
  await page.waitForTimeout(100);
  assert.equal(await page.locator('[data-fault-status]').textContent(),displayed);
  await page.locator('[data-fault-reset]').click();
  assert.equal(await page.locator('[data-fault-enable]').isChecked(),false);
  const box=await page.locator('[data-fault-enable]').boundingBox(); assert.ok(box && box.x>=0 && box.x+box.width<=width);
  await page.close();
 }
 console.log('PASS real application panel: 320/375/1280, disabled default, keyboard enable, timeout trace, reset, external hosts blocked');
} finally {await browser.close();}
