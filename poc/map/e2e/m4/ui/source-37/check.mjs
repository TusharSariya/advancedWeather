import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49534',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort()}return r.continue()});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
await p.waitForFunction(()=>Array.from(document.querySelectorAll('option')).some(o=>o.value==='m4-source-37'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'Parks Canada'})});await row.locator('summary').press('Enter');await row.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('button',{name:'Inspect visit interval'}).press('Enter');await p.getByText('Choose a valid exit after arrival.').waitFor();
await p.getByLabel('Arrival UTC').fill('2027-01-10T22:00');await p.getByLabel('Exit UTC').fill('2027-01-11T06:00');await p.getByLabel('Viewing candidate').selectOption('Visitor Centre');
await p.getByRole('button',{name:'Inspect visit interval'}).press('Enter');await p.getByText(/Access unresolved through return/).waitFor();
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByRole('heading',{name:'Terra Nova access evidence'}).count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, invalid interval, unknown night access, cleanup, zero external requests');await p.close();
}}finally{await b.close()}
