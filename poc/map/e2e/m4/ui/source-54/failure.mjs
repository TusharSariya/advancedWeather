import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49551';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try {for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});
 page.setDefaultTimeout(8000);
 let external=0,styles=0;
 await page.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():(external++,r.abort()));
 await page.route('**/test-style.json',r=>{styles++;return r.fulfill({status:503,body:'Controlled style failure'});});
 await page.goto(base+'/?offline=1&forecast=1');
 await page.waitForFunction(()=>document.querySelector('#app')?.dataset.mapState==='unavailable');
 const slider=page.getByRole('slider',{name:'Provider valid time'});
 await slider.fill('1');
 await page.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('98.975'));
 assert.equal(await page.locator('[data-provider-cloud]').count(),0);
 for(const panel of ['m4-api','m4-observations','m4-hrdps']){
  await page.getByLabel('Explorer panel').selectOption(panel);
  assert.equal(await slider.inputValue(),'1');
  assert.equal(await page.locator('[data-provider-cloud]').count(),0);
  assert.equal(await page.locator('#app').getAttribute('data-map-state'),'unavailable');
 }
 await page.getByRole('button',{name:'Forecast',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('98.975'));
 assert.match(await page.locator('.m3-cloud').innerText(),/HRDPS/);
 for(const name of ['OpenFreeMap','© OpenMapTiles','© OpenStreetMap'])assert.equal(await page.getByRole('link',{name,exact:true}).count(),1);
 assert.equal(styles,1);
 assert.equal(external,0);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 console.log('PASS',width,'failed local style, one style attempt, provider clock/readout and attribution preserved, unavailable canvas withheld');
 await page.close();
}}finally{await browser.close();}
