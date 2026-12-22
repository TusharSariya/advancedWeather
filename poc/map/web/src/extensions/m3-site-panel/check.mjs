import { chromium } from '../../../node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--enable-unsafe-swiftshader']});
try { for(const width of [320,1280]) {
 const page=await browser.newPage({viewport:{width,height:900}});
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
 await page.goto('http://127.0.0.1:48384/?offline=1');
 await page.getByLabel('Explorer panel',{exact:true}).selectOption('m3-site-panel');
 const panel=page.locator('.m3-site-panel'); await panel.waitFor();
 const before=await panel.locator('p').nth(1).textContent();
 await page.getByLabel('Evidence location',{exact:true}).selectOption('whitbourne');
 await page.getByLabel('True heading',{exact:true}).selectOption('180');
 assert.equal(await panel.locator('p').nth(1).textContent(),before);
 await page.getByLabel('Synthetic failure',{exact:true}).selectOption('expired permission + missing terrain');
 assert.match(await panel.textContent(),/Permission expired: hold. Terrain sector missing/);
 await page.getByLabel('Evidence location',{exact:true}).selectOption('displaced-pin');
 assert.match(await panel.textContent(),/Unsupported displaced pin/);
 assert.ok(await panel.evaluate(e=>e.scrollWidth<=e.clientWidth));
 await panel.locator('summary').first().focus(); await page.keyboard.press('Enter');
 assert.equal(await panel.locator('details').first().getAttribute('open'),'');
 console.log(`${width}: source/time preserved, gaps and dual warning visible, keyboard record access, no panel overflow`);
 await page.close();
 }} finally {await browser.close();}
