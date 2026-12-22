import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49538',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('67.725'));
await p.waitForFunction(()=>document.querySelector('option[value="m4-source-41"]'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'ERA5 reanalysis'})});await row.locator('summary').press('Enter');await row.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('button',{name:'Read retained history'}).press('Enter');await p.getByText(/St. John’s · .* cloud fraction/).waitFor();
await p.getByLabel('Analysis statistic').selectOption('Same-hour example baseline');await p.getByText(/10 samples/).first().waitFor();
await p.getByLabel('Analysis statistic').selectOption('Monthly climatology');await p.getByText(/Monthly climatology unavailable/).waitFor();
await p.getByLabel('Analysis statistic').selectOption('Individual historical hour');await p.getByLabel('Requested UTC hour').fill('2020-01-01T00:00');await p.getByText(/No exact retained/).waitFor();
await p.route('**/m4_alternatives/history',r=>r.fulfill({status:503,body:'missing'}));await p.getByRole('button',{name:'Read retained history'}).click();await p.getByText(/Historical data unavailable/).waitFor();
assert.equal(await p.getByRole('slider',{name:'Provider valid time'}).inputValue(),'0');
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByRole('heading',{name:'ERA5 historical climate'}).count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, statistics, adverse baseline, cleanup, zero external requests');await p.close();
}}finally{await b.close();}
