import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49544',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort()}return r.continue()});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'Aurorasaurus historical CSV'})});await row.locator('summary').press('Enter');await row.getByRole('button',{name:'Open source view'}).click();
const start=p.getByLabel('Interval start UTC'),end=p.getByLabel('Interval end UTC'),inspect=p.getByRole('button',{name:'Inspect historical interval'});
await start.fill('2024-05-11T00:00');await end.fill('2024-05-12T00:00');await inspect.press('Enter');await p.getByText(/No qualified aggregate is available/).waitFor();
await end.fill('2024-05-10T00:00');await inspect.click();await p.getByText('Choose a valid interval ending after its start.').waitFor();
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await start.count(),0);assert.equal(external,0);
console.log('PASS',width,'catalogue, keyboard, missing aggregate, reversed interval, cleanup, zero external requests');await p.close();
}}finally{await b.close();}
