import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49541',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('67.725'));
await p.waitForFunction(()=>document.querySelector('option[value="m4-source-44"]'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'International Occultation Timing Association'})});await row.locator('summary').press('Enter');await row.getByRole('button',{name:'Open source view'}).click();
await p.getByLabel('Prediction site').selectOption('whitbourne');await p.getByText('Coverage unknown for Whitbourne.',{exact:false}).waitFor();
const detail=p.getByLabel('Inspect prediction detail');await detail.focus();await detail.press('ArrowDown');await detail.press('Enter');await detail.selectOption('Timing interval');await p.getByText('Timing requires the event convention',{exact:false}).waitFor();await detail.selectOption('Prediction revision');await p.getByText('Revision time, first publication',{exact:false}).waitFor();
assert.equal(await p.getByRole('button',{name:'Show predicted path'}).isDisabled(),true);await p.getByRole('slider',{name:'Provider valid time'}).waitFor();assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await detail.count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, missing prediction, site, cleanup, zero external requests');await p.close();
}}finally{await b.close();}
