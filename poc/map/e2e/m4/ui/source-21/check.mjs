import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49518',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort()}return r.continue()});
await p.goto(base+'/?offline=1&forecast=1');await p.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('67.725'));const nav=p.getByLabel('Explorer panel');await nav.selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'International Meteor Organization'})});await entry.locator('summary').press('Enter');await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('heading',{name:'Meteor shower calendar',exact:true}).waitFor();assert.equal(await p.getByRole('button',{name:'Show shower window'}).isDisabled(),true);
const ed=p.getByLabel('Requested calendar edition');await ed.focus();await ed.press('ArrowDown');await ed.press('Enter');await ed.selectOption('2026');await p.getByText('This edition has no qualified',{exact:false}).waitFor();
await ed.selectOption('2027');await p.getByText('The 2027 publication was identified',{exact:false}).waitFor();
await p.getByRole('slider',{name:'Provider valid time'}).press('End');
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await p.getByRole('button',{name:'Back to source catalogue'}).click();
assert.equal(await p.getByRole('heading',{name:'Meteor shower calendar',exact:true}).count(),0);assert.equal(external,0);await p.close();console.log('PASS',width,'catalogue, edition gaps, keyboard, forecast clock, cleanup, zero external requests');
}}finally{await browser.close()}
