import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49542',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();await p.waitForFunction(()=>document.querySelector('option[value="m4-source-45"]'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'CelesTrak GP'})});await entry.locator('summary').press('Enter');await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByLabel('NORAD catalogue identifier').fill('123456');await p.getByRole('button',{name:'Inspect pass readiness'}).press('Enter');await p.getByText(/Requested object 123456/).waitFor();
assert.equal(await p.getByRole('button',{name:'Show predicted pass'}).isDisabled(),true);
await p.getByLabel('Exposure duration in seconds').fill('0');await p.getByRole('button',{name:'Inspect pass readiness'}).click();await p.getByText('Enter an exposure between 1 and 3600 seconds.').waitFor();
await p.getByLabel('NORAD catalogue identifier').fill('bad');await p.getByRole('button',{name:'Inspect pass readiness'}).click();await p.getByText('Enter a positive catalogue identifier without truncating its digits.').waitFor();
await p.getByLabel('Observer town').selectOption('whitbourne');assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByLabel('NORAD catalogue identifier').count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, identifier and exposure validation, missing elements, cleanup, zero external requests');await p.close();
}}finally{await b.close();}
