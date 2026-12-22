import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49545',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort()}return r.continue()});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'ESA WorldCover'})});await entry.locator('summary').press('Enter');await entry.getByRole('button',{name:'Open source view'}).click();
const clock=p.getByRole('slider',{name:'Provider valid time'}),time=await clock.inputValue();
await p.getByText(/Centre: Built-up/).waitFor();
await p.getByRole('button',{name:'Zoom to retained land-cover footprint'}).click();
await p.getByLabel('Land cover site').selectOption('whitbourne');
await p.getByText(/Centre: Grassland/).waitFor();
const bearing=p.getByLabel('Land cover bearing');
await bearing.focus();await bearing.press('End');await p.getByText(/Inspect 21 native cells along 0°/).waitFor();
await p.getByText(/Inspect 21 native cells/).click();await p.getByText(/1000 m:/).waitFor();
await bearing.fill('90');await p.getByText(/Inspect 21 native cells along 90°/).waitFor();
await p.route('**/m4_terrain/worldcover?**',r=>r.fulfill({status:422,body:'{}'}));
await bearing.fill('180');await p.getByText(/WorldCover unavailable:/).waitFor();
assert.equal(await p.getByRole('button',{name:'Zoom to retained land-cover footprint'}).count(),0);
await p.unroute('**/m4_terrain/worldcover?**');
await bearing.fill('0');await p.getByText(/Centre: Grassland/).waitFor();
await p.route('**/m4_terrain/worldcover?**',async r=>{
 const response=await r.fetch();const data=await response.json();
 if(r.request().url().includes('bearing=120'))await new Promise(resolve=>setTimeout(resolve,250));
 await r.fulfill({response,json:data});
});
await bearing.fill('120');await bearing.fill('240');
await p.getByText(/Inspect 21 native cells along 240°/).waitFor();
await p.waitForTimeout(350);
assert.equal(await p.getByText(/Inspect 21 native cells along 120°/).count(),0);
await p.unroute('**/m4_terrain/worldcover?**');
assert.equal(await clock.inputValue(),time);
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await bearing.count(),0);assert.equal(external,0);
console.log('PASS',width,'real classes, catalogue, bearing keyboard, missing tile, cleanup, zero external requests');await p.close();
}}finally{await b.close()}
