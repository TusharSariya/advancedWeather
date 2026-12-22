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
await p.getByRole('button',{name:'Inspect historical request'}).press('Enter');await p.getByText(/No qualified hourly sample/).waitFor();
await p.getByLabel('Analysis statistic').selectOption('Monthly climatology');await p.getByRole('button',{name:'Inspect historical request'}).click();await p.getByText(/Requested monthly baseline 1991–2020/).waitFor();
await p.getByLabel('Baseline first year').fill('2021');await p.getByRole('button',{name:'Inspect historical request'}).click();await p.getByText(/Select ordered baseline years/).waitFor();
assert.equal(await p.getByRole('slider',{name:'Provider valid time'}).inputValue(),'0');
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByRole('heading',{name:'ERA5 historical climate'}).count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, statistics, adverse baseline, cleanup, zero external requests');await p.close();
}}finally{await b.close();}
