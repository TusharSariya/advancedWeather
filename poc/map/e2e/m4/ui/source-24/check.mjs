import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49521',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(8000);let external=0;
 await p.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():(external++,r.abort()));
 await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
 await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
 const item=p.locator('details').filter({has:p.locator('summary').filter({hasText:'NOAA real-time solar wind'})});
 await item.locator('summary').press('Enter');await item.getByRole('button',{name:'Open source view'}).click();
 await p.getByText(/Retained paired measurements/).waitFor();await p.getByLabel('Solar wind measurement').selectOption({index:3});
 await p.getByText(/bz_gsm.*lag to setup/).waitFor();
 assert(await p.locator('svg[aria-label="Retained solar wind time series"] circle').count()>0);
 await p.getByLabel('Solar wind timestamp').press('ArrowDown');
 await p.getByLabel('Solar wind setup UTC').fill('2026-12-23T02:00');await p.getByRole('button',{name:'Read retained measurements'}).press('Enter');
 await p.getByText('No qualified samples within the display age limit.').waitFor();
 assert.equal(await p.locator('svg[aria-label="Retained solar wind time series"] circle').count(),0);
 await p.route('**/m4_aurora/guidance?*',async r=>{await new Promise(resolve=>setTimeout(resolve,100));await r.fulfill({status:422,json:{}});});
 await p.getByRole('button',{name:'Read retained measurements'}).click();await p.getByText(/Local measurements unavailable/).waitFor();
 assert.equal(await p.getByLabel('Solar wind timestamp').count(),0);
 assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.equal(external,0);await p.close();console.log('PASS solar wind',width);
}}finally{await browser.close();}
