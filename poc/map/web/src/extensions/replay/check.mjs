import { chromium } from '@playwright/test';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const retained = JSON.parse(readFileSync(new URL('../../../../../../docs/experiments/jupiter-trip-replay/expected.json', import.meta.url)));
const payload = {version:1, scene:'jupiter-trip-m1', retained};
assert.deepEqual(retained.trace.options.map(o=>o.usable_minutes), [20,20,5]);
const browser = await chromium.launch({channel:'chrome', headless:true});
try {
 for (const width of [320,375,1280]) {
 const page = await browser.newPage({viewport:{width,height:900}});
 await page.route('**/*', route => {
 const url = new URL(route.request().url());
 if(url.hostname !== '127.0.0.1') return route.abort();
 if(url.pathname === '/api/extensions/v1/replay') return route.fulfill({json:payload});
 return route.continue();
 });
 await page.goto('http://127.0.0.1:49290/?offline=1');
 await page.getByLabel('Explorer panel').selectOption('replay');
 await page.getByRole('button',{name:'Enter trip mode'}).click();
 await page.waitForFunction(()=>document.querySelector('#app').dataset.replayMode==='active');
 assert.equal(await page.locator('#timeline').isVisible(),false);
 assert.equal(await page.locator('#readout').isVisible(),false);
 await page.getByRole('button',{name:'Exit trip mode'}).focus();
 await page.keyboard.press('Enter');
 assert.equal(await page.locator('#timeline').isVisible(),true);
 const result = await page.evaluate(async()=>{
 const {validateReplay}=await import('/src/extensions/replay/trace.ts');
 const rejected=[];
 for(const value of [{version:2},{version:1,scene:'wrong'},{version:1,scene:'jupiter-trip-m1'}]){
 try {validateReplay(value); rejected.push(false);}catch{rejected.push(true);}
 }
 return rejected;
 });
 assert.deepEqual(result,[true,true,true]);
 await page.close();
 }
 console.log('PASS: 20/20/5; offline mode entry/keyboard exit; restored visibility; invalid version/scene/trace; 320/375/1280');
} finally {await browser.close();}
