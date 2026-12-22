import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49543',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort()}return r.continue()});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();await p.waitForFunction(()=>document.querySelector('option[value="m4-source-46"]'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'NASA CCMC DONKI'})});await row.locator('summary').press('Enter');await row.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('button',{name:'Inspect arrival coverage'}).press('Enter');await p.getByText('Enter a valid UTC interval ending after its start.').waitFor();
await p.getByLabel('Trip start UTC').fill('2026-12-23T00:00');await p.getByLabel('Trip end UTC').fill('2026-12-23T04:00');await p.getByRole('button',{name:'Inspect arrival coverage'}).click();await p.getByText(/No qualified arrival estimates/).waitFor();
await p.getByLabel('Outlook product').selectOption('Earth Scoreboard predictions');await p.getByText(/Scoreboard response structure/).waitFor();assert.equal(await p.getByText(/No qualified arrival estimates/).count(),0);
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByRole('heading',{name:'CME arrival outlook'}).count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, gaps, invalid interval, cleanup, zero external requests');await p.close();}}finally{await b.close()}
