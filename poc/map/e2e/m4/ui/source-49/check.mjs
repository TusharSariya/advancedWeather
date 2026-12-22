import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49546',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');
await p.getByRole('slider',{name:'Provider valid time'}).waitFor();await p.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('67.725'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'MODIS snow cover'})});await row.locator('summary').press('Enter');await row.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('button',{name:'Inspect snow requirements'}).press('Enter');await p.getByText('Choose a valid UTC acquisition day.').waitFor();
await p.getByLabel('Requested acquisition day UTC').fill('2026-12-20');await p.getByLabel('Snow context site').selectOption('whitbourne');await p.getByRole('button',{name:'Inspect snow requirements'}).click();await p.getByText(/No qualified Collection 007 observation/).waitFor();
await p.getByLabel('Product edition').selectOption({label:'Legacy collection 061'});await p.getByRole('button',{name:'Inspect snow requirements'}).press('Enter');await p.getByText(/No qualified Legacy collection 061/).waitFor();
assert(await p.getByRole('button',{name:'Show snow layer'}).isDisabled());
assert(!await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth));
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByLabel('Requested acquisition day UTC').count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, dates, editions, unknown retrieval, keyboard, cleanup, offline');await p.close();
}}finally{await b.close();}
