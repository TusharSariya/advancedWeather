import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49499',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');
await p.getByLabel('Explorer panel').selectOption('m4-api');
await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'WeatherNext dissemination'})});await row.locator('summary').click();await row.getByRole('button',{name:'Open source view'}).click();
await p.getByText('No verified WeatherNext 3 run is retained. Selection unavailable.').waitFor();
await p.getByLabel('WN3 window end UTC').fill('2026-12-22T00:00');await p.getByRole('button',{name:'Inspect retained runs'}).press('Enter');await p.getByText('Choose an end after the start. No run selected.').waitFor();
await p.getByLabel('WN3 window end UTC').fill('2026-12-23T03:00');
await p.route('**/m4_api/layers',r=>r.fulfill({status:503,body:'unavailable'}));
await p.getByRole('button',{name:'Inspect retained runs'}).press('Enter');await p.getByText('Local catalogue unavailable. No run selected.').waitFor();
assert.equal(await p.locator('[data-provider-cloud]').count(),1);assert.equal(external,0);assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.close();
}console.log('PASS WeatherNext catalogue, invalid window and retrieval failure at both widths');}finally{await browser.close();}
