import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49537',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
await p.waitForFunction(()=>document.querySelector('option[value="m4-source-40"]'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'ECCC marine buoys'})});await entry.locator('summary').press('Enter');await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByLabel('Comparison town').selectOption('whitbourne');
const field=p.getByLabel('Marine measurement');await field.selectOption('Sea temperature');await p.getByText('Sea temperature needs instrument depth',{exact:false}).waitFor();
await field.focus();assert.equal(await field.evaluate(e=>e===document.activeElement),true);
assert.equal(await p.getByRole('button',{name:'Show buoy observation'}).isDisabled(),true);
await p.getByText('Missing wind does not establish calm.',{exact:false}).waitFor();
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await field.count(),0);assert.equal(external,0);
console.log('PASS',width,'catalogue, keyboard, field gaps, cleanup, zero external requests');await p.close();
}}finally{await b.close();}
