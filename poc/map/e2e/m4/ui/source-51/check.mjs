import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49548',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
await p.waitForFunction(()=>document.querySelector('option[value="m4-source-51"]'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'Google Routes traffic-aware estimates'})});await entry.locator('summary').press('Enter');await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('button',{name:'Inspect comparison requirements'}).press('Enter');await p.getByText('Choose a valid departure in UTC.').waitFor();
await p.getByLabel('Departure UTC').fill('2026-12-23T01:00');await p.getByLabel('Direction',{exact:true}).selectOption({index:1});await p.getByRole('button',{name:'Inspect comparison requirements'}).press('Enter');await p.getByText(/Requested Whitbourne to St. John’s/).waitFor();
assert(await p.getByRole('button',{name:'Show traffic estimate'}).isDisabled());await p.getByRole('slider',{name:'Provider valid time'}).fill('1');await p.getByRole('button',{name:'Use forecast time'}).press('Enter');assert.equal(await p.getByLabel('Departure UTC').inputValue(),'2026-12-23T01:00');
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByLabel('Departure UTC').count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, departure, denied estimate, clock, cleanup, zero external requests');await p.close();}}finally{await b.close();}
