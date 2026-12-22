import { chromium } from '../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49470';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});let external=0,fail=false;
 await page.route('**/*',r=>{if(!r.request().url().startsWith(base)){external++;return r.abort();}if(fail&&r.request().url().includes('/m4_terrain/worldcover'))return r.fulfill({status:422,body:'{}'});return r.continue();});
 await page.goto(base+'/?offline=1&forecast=1');await page.getByRole('slider',{name:'Provider valid time'}).waitFor();await page.getByLabel('Explorer panel').selectOption('m4-terrain');
 const root=page.locator('.m4-terrain');
 for(const [town,label] of [['0','Built-up'],['1','Grassland']]){
 await page.getByLabel('Terrain town').selectOption(town);await root.getByText(new RegExp('Centre: '+label)).waitFor();
 await root.getByRole('button',{name:'Zoom to retained land-cover footprint'}).click();
 await root.getByText(/Inspect 21 native cells/).click();assert.match(await root.innerText(),/1000 m:/);
 assert.match(await root.innerText(),/annual edition 2021/);assert.match(await root.innerText(),/availability mask 1/);assert.match(await root.innerText(),/not classification confidence/);
 await page.getByLabel('True north clockwise direction').fill('360');await root.getByText(/Inspect 21 native cells along 0°/).waitFor();
 fail=true;await page.getByLabel('True north clockwise direction').fill('90');await root.getByText(/WorldCover unavailable:/).waitFor();assert.equal(await root.getByRole('button',{name:'Zoom to retained land-cover footprint'}).count(),0);
 fail=false;await page.getByLabel('True north clockwise direction').fill('0');await root.getByText(new RegExp('Centre: '+label)).waitFor();
 }
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.equal(external,0);await page.close();console.log(`PASS WorldCover ${width}: real town classes, bearing wrap, native footprint zoom, missing recovery, zero external requests`);
}}finally{await browser.close();}
