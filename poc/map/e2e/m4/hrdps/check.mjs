import {chromium} from '../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const origin=process.env.BASE_URL||'http://127.0.0.1:49462';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try {for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(7000);let external=0;
 await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==origin){external++;return r.abort();}return r.continue();});
 await page.goto(origin+'/?offline=1&forecast=1');
 await page.getByRole('button',{name:'Compare sites',exact:true}).waitFor();
 await page.getByLabel('Explorer panel').selectOption('m4-hrdps');
 const time=page.getByLabel('HRDPS valid hour'),field=page.getByLabel('HRDPS weather field');
 await time.selectOption('2026-12-23T01:00:00Z');
 await page.getByRole('cell',{name:'98.975 %',exact:true}).waitFor();
 await field.selectOption('WIND');
 await page.getByText(/Regional native samples/).waitFor();
 if(process.env.SCREENSHOT_DIR)await page.screenshot({path:process.env.SCREENSHOT_DIR+'/hrdps-'+width+'.png'});
 await page.getByRole('cell',{name:'7.290 m/s',exact:true}).waitFor();
 assert.equal(await page.locator('[data-hrdps-marker]').count(),2);
 for(const hour of ['00','01','02']){
  await time.selectOption('2026-12-23T'+hour+':00:00Z');
  await page.getByRole('table').waitFor();
 }
 await time.selectOption('2026-12-23T03:00:00Z');
 await page.getByText(/Unavailable: qualified local/).waitFor();
 assert.equal(await page.locator('[data-hrdps-marker]').count(),0);
 await field.selectOption('TCDC');
 await page.getByRole('cell',{name:'90.725 %',exact:true}).waitFor();
 await page.locator('[data-hrdps-marker=stjohns]').focus();await page.keyboard.press('Enter');
 await field.selectOption('TMP');

 await page.getByText(/Unavailable: qualified local/).waitFor();
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await time.selectOption('2026-12-23T01:00:00Z');
 await page.getByRole('table').waitFor();
 let release;
 const held=new Promise(resolve=>{release=resolve});
 await page.route('**/m4_api/cache/area?*',async route=>{const response=await route.fetch();await held;await route.fulfill({response}).catch(()=>{});});
 await field.selectOption('WIND');
 await page.getByLabel('Explorer panel').selectOption('m4-api');
 release();
 await page.waitForTimeout(150);
 assert.equal(await page.locator('[data-hrdps-marker]').count(),0);
 assert.equal(external,0);await page.close();
 console.log('PASS HRDPS clock, markers, cloud, weather gaps and keyboard',width);
}}finally{await browser.close();}
