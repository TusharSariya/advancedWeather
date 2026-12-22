import {chromium} from '../../../web/node_modules/@playwright/test/index.mjs';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49463';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});
 let external=0;
 await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
 if(process.env.IFS_TEST_RESPONSE)await page.route('**/m4_alternatives/replay',r=>r.fulfill({json:JSON.parse(readFileSync(process.env.IFS_TEST_RESPONSE,'utf8'))}));
 await page.goto(base+'/?offline=1&forecast=1');
 await page.getByRole('slider',{name:'Provider valid time'}).waitFor();
 await page.getByLabel('Explorer panel').selectOption('m4-alternatives');
 await page.getByText('IFS − HRDPS +32.275 percentage points',{exact:true}).waitFor();
 await page.getByText(/221 native/).waitFor();
 await page.getByText('IFS − HRDPS +4.500 percentage points',{exact:true}).waitFor();
 await page.getByLabel('Comparison valid time').selectOption('2026-12-23T01:00:00Z');
 await page.getByText('HRDPS 98.975%',{exact:true}).waitFor();
 assert.equal(await page.getByText(/IFS − HRDPS/).count(),0);
 await page.getByLabel('Comparison valid time').selectOption('2026-12-23T00:00:00Z');
 await page.getByText('IFS − HRDPS +32.275 percentage points',{exact:true}).waitFor();
 await page.getByLabel('Comparison model').selectOption('ifs');
 assert.equal(await page.getByText('HRDPS 67.725%',{exact:true}).count(),0);
 await page.getByRole('button',{name:'St. John’s IFS native point',exact:true}).focus();
 await page.evaluate(()=>document.querySelector('#app').addEventListener('selectionchange',e=>{window.testSite=e.detail.site;}));
 await page.keyboard.press('Enter');
 assert.equal(await page.evaluate(()=>window.testSite),'st-johns');
 await page.getByLabel('Comparison model').selectOption('pair');
 for(const town of ['St. John’s','Whitbourne']){
  const a=await page.getByRole('button',{name:town+' IFS native point',exact:true}).boundingBox();
  const b=await page.getByRole('button',{name:town+' HRDPS native point',exact:true}).boundingBox();
  assert.ok(a&&b);
  assert.ok(a.x+a.width<=b.x||b.x+b.width<=a.x||a.y+a.height<=b.y||b.y+b.height<=a.y,town+' labels overlap');
 }
 await page.route('**/m4_alternatives/replay',r=>r.fulfill({json:{status:'missing',points:[]}}));
 await page.getByRole('button',{name:'Read retained local IFS capture'}).click();
 await page.getByText('Local IFS evidence unavailable. No replacement was fetched.',{exact:true}).waitFor();
 assert.equal(await page.getByText('IFS 100.0% cloud',{exact:true}).count(),0);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await page.route('**/m4_alternatives/replay',async r=>{const data=process.env.IFS_TEST_RESPONSE?JSON.parse(readFileSync(process.env.IFS_TEST_RESPONSE,'utf8')):await (await r.fetch()).json();data.initialization='2026-12-21T00:00:00Z';await r.fulfill({json:data});});
 await page.getByRole('button',{name:'Read retained local IFS capture'}).click();
 await page.getByText('IFS unavailable at this hour. HRDPS remains independently available.',{exact:true}).waitFor();
 assert.equal(await page.getByText(/IFS − HRDPS/).count(),0);
 assert.equal(external,0);
 console.log('PASS',width,'real values, time, model, map keyboard, missing, zero external');
 await page.close();
}}finally{await browser.close();}
