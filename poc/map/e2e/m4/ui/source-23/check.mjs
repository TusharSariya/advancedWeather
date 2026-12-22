import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49520';
const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(8000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');
await p.getByLabel('Explorer panel').selectOption('m4-aurora');
await p.getByRole('table').waitFor();
assert.equal(await p.locator('.aurora-point').count(),2);
await p.getByRole('button',{name:'Fit OVATION points'}).focus();await p.keyboard.press('Enter');
for(const marker of await p.locator('.aurora-point').all()){const box=await marker.boundingBox();assert.ok(box&&box.x>=0&&box.x+box.width<=width);}
await p.getByRole('button',{name:'St. John’s OVATION intensity 0'}).focus();await p.keyboard.press('Enter');
await p.getByLabel('Readiness UTC').fill('2026-12-22T17:00:00Z');
assert.equal(await p.locator('.aurora-point').count(),0);
await p.getByRole('button',{name:'Read local evidence',exact:true}).click();
await p.getByText('Availability: Target is past at readiness',{exact:true}).waitFor();
assert.equal(await p.getByRole('table').count(),0);
await p.getByLabel('Readiness UTC').fill('2026-12-22T15:10:00Z');
await p.getByRole('button',{name:'Load retained real sample'}).click();
await p.getByRole('table').waitFor();
let release;const gate=new Promise(r=>release=r);let caught;
const started=new Promise(r=>caught=r);
await p.route('**/m4_aurora/evidence?*',async r=>{const response=await r.fetch();caught();await gate;await r.fulfill({response});});
await p.getByRole('button',{name:'Read local evidence',exact:true}).click();await started;
await p.getByLabel('Readiness UTC').fill('2026-12-22T17:00:00Z');release();
await p.waitForTimeout(150);
assert.equal(await p.locator('.aurora-point').count(),0);
assert.equal(await p.getByRole('table').count(),0);
await p.unroute('**/m4_aurora/evidence?*');
await p.route('**/m4_aurora/evidence?*',r=>r.fulfill({status:422,json:{error:'fixture missing'}}));
await p.getByRole('button',{name:'Read local evidence',exact:true}).click();
await p.getByText(/Evidence unavailable. Repair/).waitFor();
assert.equal(await p.locator('.aurora-point').count(),0);
assert.equal(await p.getByRole('table').count(),0);
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
assert.equal(external,0);await p.close();console.log('PASS',width,'retained markers, keyboard, expired readiness, missing response, zero external requests');
}}finally{await b.close();}
