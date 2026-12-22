import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49526',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
await p.waitForFunction(()=>Array.from(document.querySelectorAll('option')).some(o=>o.value==='m4-source-29'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:/^Aurorasaurus ·/})});await row.locator('summary').click();await row.getByRole('button',{name:'Open source view'}).click();
await p.getByText('Unavailable. No permitted aggregate reports are retained.').waitFor();
const select=p.getByLabel('Requested report interval');await select.focus();await select.press('ArrowDown');await select.press('ArrowDown');await select.press('Enter');await select.selectOption('6');await p.locator('[data-window]').filter({hasText:'search window only'}).waitFor();
assert.equal(await select.inputValue(),'6');assert.equal(await p.locator('#extension-shell dd').filter({hasText:'Unknown'}).count(),4);
assert.equal(await p.getByRole('button',{name:'Show community layer'}).isDisabled(),true);
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await select.count(),0);assert.equal(external,0);
console.log('PASS',width,'catalogue, interval keyboard, unknown counts, withheld layer, cleanup, zero external requests');await p.close();
}}finally{await browser.close();}
