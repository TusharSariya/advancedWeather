import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49524',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort()}return r.continue()});
await p.goto(base+'/?offline=1&forecast=1');
const nav=p.getByLabel('Explorer panel');await nav.selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'NASA OMNIWeb'})});await entry.locator('summary').click();await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByText('HRO time tags',{exact:false}).waitFor();
const button=p.getByRole('button',{name:'Inspect historical interval'});await button.focus();await button.press('Enter');await p.getByRole('status').filter({hasText:'Unavailable for HRO one minute'}).waitFor();
const clock=await p.getByRole('slider',{name:'Provider valid time'}).inputValue();
await p.getByLabel('Product resolution').selectOption({label:'LRO hourly'});await p.getByText('Hourly LRO is a separate product.',{exact:false}).waitFor();
await p.getByLabel('Interval end UTC').fill('2026-12-19T00:00');await button.click();await p.getByText('Choose a valid interval ending after its start.').waitFor();
assert.equal(await p.getByRole('slider',{name:'Provider valid time'}).inputValue(),clock);
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByRole('heading',{name:'Historical solar wind'}).count(),0);
assert.equal(external,0);console.log('PASS',width,'catalogue, interval, resolution, keyboard, forecast preservation, cleanup and zero external requests');await p.close();
}}finally{await browser.close()}
