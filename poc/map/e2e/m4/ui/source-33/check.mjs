import {chromium,expect} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49530',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});let external=0;await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');const clock=p.getByRole('slider',{name:'Provider valid time'});await clock.waitFor();const original=await clock.inputValue();await p.getByLabel('Explorer panel').selectOption('m4-source-33');
for(const site of ['st-johns','whitbourne'])for(const day of ['2026-01-01','2025-01-01'])for(const bearing of [0,359]){
await p.getByLabel('Radiance site').selectOption(site);await p.getByLabel('Observation date UTC').selectOption(day);await p.getByLabel('Radiance bearing from true north').fill(String(bearing));
await expect(p.locator('[data-result]')).toContainText('Sector mean');
const r=await p.request.get(base+'/api/extensions/v1/m4_lighting/sector?'+new URLSearchParams({site,product:'daily',day,bearing:String(bearing)}));assert.equal(r.status(),200);const d=await r.json();
await expect(p.locator('[data-result]')).toContainText('Sector mean '+(d.mean===null?'Unknown':String(d.mean)));
for(const c of [d.cells.find(c=>c.eligible)||d.cells[0],d.cells.find(c=>!c.eligible)||d.cells[0]]){
await p.getByLabel('Inspect native radiance cell').selectOption(String(c.row*49+c.col));await expect(p.locator('[data-cell]')).toContainText('QC '+(c.quality===null?'Unknown':c.quality));await expect(p.locator('[data-cell]')).toContainText('radiance '+(c.radiance===null?'Unknown':c.radiance));}
}
await p.getByLabel('Inspect native radiance cell').focus();await p.keyboard.press('ArrowDown');
await p.route('**/m4_lighting/sector?**',async r=>{await new Promise(resolve=>setTimeout(resolve,300));await r.fulfill({status:422,json:{}});});
await p.getByLabel('Observation date UTC').selectOption('2026-08-01');await expect(p.getByLabel('Inspect native radiance cell')).toHaveCount(0);await p.getByText('Daily radiance unavailable. Values withheld.',{exact:true}).waitFor();
assert.equal(await clock.inputValue(),original);assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.equal(external,0);await p.getByRole('button',{name:'Back to source catalogue'}).click();await p.getByRole('button',{name:'Inspect local catalogue'}).waitFor();console.log(width,'PASS daily native radiance, two dates, two bearings, both sites, keyboard, missing and zero outside traffic');await p.close();
}}finally{await b.close();}
