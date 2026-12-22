import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49521',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort()}return r.continue()});
await p.goto(base+'/?offline=1&forecast=1');await p.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('67.725'));await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'NOAA real-time solar wind'})});await entry.locator('summary').press('Enter');await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByLabel('Solar wind measurement').selectOption({index:3});await p.getByText(/Unknown frame prevents plotting/).waitFor();
const input=p.getByLabel('Solar wind setup UTC');await input.fill('');await p.getByRole('button',{name:'Inspect measurement availability'}).press('Enter');await p.getByText('Choose a valid UTC setup instant.').waitFor();
await input.fill('2026-12-22T16:00');await p.getByRole('button',{name:'Inspect measurement availability'}).click();await p.getByText(/lag remain unknown/).waitFor();
assert.equal(await p.locator('[data-provider-cloud]').count(),1);assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByLabel('Solar wind measurement').count(),0);assert.equal(external,0);await p.close();console.log('PASS',width,'catalogue, missing sample, invalid time, keyboard, cleanup, offline');
}}finally{await b.close()}
