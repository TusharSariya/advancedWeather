import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49532',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();await p.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('67.725'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'NL511'})});await row.locator('summary').press('Enter');await row.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('button',{name:'Inspect road evidence'}).press('Enter');await p.getByText('Choose an end after the leg start.').waitFor();
await p.locator('[data-start]').fill('2027-01-10T00:00');await p.locator('[data-end]').fill('2027-01-10T02:00');await p.getByRole('button',{name:'Inspect road evidence'}).click();await p.getByText(/Outbound requested/).waitFor();
await p.locator('[data-leg]').selectOption('Return');await p.getByText('Select the leg interval. Road status remains unknown.').waitFor();await p.getByRole('button',{name:'Inspect road evidence'}).click();await p.getByText(/Return requested/).waitFor();
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.locator('[data-leg]').count(),0);assert.equal(external,0);console.log('PASS',width,'legs, intervals, missing feed, keyboard, cleanup, zero external requests');await p.close();}}finally{await b.close();}
