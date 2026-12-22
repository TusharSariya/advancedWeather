import { chromium } from '../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49470';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try {for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});let external=0;
 await page.route('**/*',r=>{if(!r.request().url().startsWith(base)){external++;return r.abort();}return r.continue();});
 await page.goto(base+'/?offline=1&forecast=1');
 await page.getByRole('slider',{name:'Provider valid time'}).waitFor();
 const nav=page.getByLabel('Explorer panel'); await nav.selectOption('m4-terrain'); await nav.focus(); await page.keyboard.press('Tab');
 const root=page.locator('.m4-terrain');await root.waitFor();
 for(const town of ['0','1']){await page.getByLabel('Terrain town').selectOption(town);assert.match(await root.innerText(),/Actual clearance unknown/);
 const slider=page.getByLabel('True north clockwise direction');await slider.fill('359');await slider.focus();await page.keyboard.press('ArrowRight');await root.locator(':scope[data-sector="0,7.5"]').waitFor();assert.match(await root.innerText(),/360° \(0° normalized\)/);
 assert.match(await root.innerText(),town==='0'?/CGVD2013/:/No retained valid paired NRCan/);
 for(const fault of ['missing (synthetic check)','stale (synthetic check)']){await page.getByLabel('Terrain evidence mode').selectOption(fault);assert.equal(await root.locator('svg').count(),0);assert.match(await root.innerText(),/withheld terrain values/);}
 await page.getByLabel('Terrain evidence mode').selectOption('retained');assert.equal(await root.locator('svg').count(),1);
 }
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.equal(external,0);await page.close();console.log(`PASS ${width}: towns, wrap, keyboard, gaps, recovery, no overflow, zero external requests`);
}}finally{await browser.close();}
