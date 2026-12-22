import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49540',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
await p.waitForFunction(()=>document.querySelector('option[value="m4-source-43"]'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'ESA Gaia DR3'})});await row.locator('summary').press('Enter');await row.getByRole('button',{name:'Open source view'}).click();
const id=p.getByLabel('DR3 source identifier'),epoch=p.getByLabel('Requested Julian epoch'),inspect=p.getByRole('button',{name:'Inspect local star readiness'});
await id.fill('9007199254740993');await inspect.focus();await inspect.press('Enter');await p.getByText(/Unavailable for DR3 9007199254740993/).waitFor();
await epoch.fill('2027');await p.getByLabel('Photometric band').selectOption('RP');await inspect.click();await p.getByText(/requested epoch 2027 in RP/).waitFor();
await epoch.fill('2300');await inspect.click();await p.getByText('Enter a Julian epoch from 1800 to 2200.').waitFor();
await id.fill('abc');await inspect.click();await p.getByText('Enter an identifier of 1–20 decimal digits.').waitFor();
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await id.count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, exact identifier, epoch, keyboard, unavailable evidence, cleanup and offline');await p.close();
}}finally{await b.close();}
