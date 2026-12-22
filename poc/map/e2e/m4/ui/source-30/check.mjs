import { chromium } from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49527';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try {for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});let external=0;page.setDefaultTimeout(7000);
 await page.route('**/*',r=>{if(!r.request().url().startsWith(base)){external++;return r.abort();}return r.continue();});
 await page.goto(base+'/?offline=1&forecast=1');
 const nav=page.getByLabel('Explorer panel'); await nav.selectOption('m4-api');await page.getByRole('button',{name:'Inspect local catalogue'}).click();const d=page.locator('details').filter({has:page.locator('summary').filter({hasText:'NRCan HRDEM and LiDAR'})});await d.locator('summary').click();await d.getByRole('button',{name:'Open source view'}).click(); await nav.focus(); await page.keyboard.press('Tab');
 page.setDefaultTimeout(7000);const root=page.locator('.m4-terrain');await root.waitFor();
 for(const town of ['0','1']){await page.getByLabel('Terrain town').selectOption(town);assert.match(await root.innerText(),/Actual clearance unknown/);
 assert.equal(await page.locator('.terrain-bearing').count(),1);await page.locator('.terrain-bearing').click({force:true});
 const slider=page.getByLabel('True north clockwise direction');await slider.evaluate(e=>{if(document.activeElement!==e)throw new Error('Marker must focus bearing');});await slider.fill('359');await slider.focus();await page.keyboard.press('ArrowRight');assert.equal(await root.locator('[data-bearing]').getAttribute('data-bearing'),'0');assert.match(await root.innerText(),/360° \(0° normalized\)/);
 assert.match(await root.innerText(),town==='0'?/CGVD2013/:/No retained valid paired NRCan/);
 for(const fault of ['missing (synthetic check)','stale (synthetic check)']){await page.getByLabel('Terrain evidence mode').selectOption(fault);assert.equal(await root.locator('svg').count(),0);assert.equal(await page.locator('.terrain-bearing').count(),0);assert.match(await root.innerText(),/withheld terrain values/);}
 await page.getByLabel('Terrain evidence mode').selectOption('retained');assert.equal(await root.locator('svg').count(),1);
 }
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.equal(external,0);await nav.selectOption('m4-api');assert.equal(await page.locator('.terrain-bearing').count(),0);await page.close();console.log(`PASS ${width}: towns, wrap, keyboard, gaps, recovery, no overflow, zero external requests`);
}}finally{await browser.close();}
