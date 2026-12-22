import {chromium} from '../../../web/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}}),external=[];
 page.setDefaultTimeout(10000);
 await page.route('**/*',r=>{const u=new URL(r.request().url());if(!['127.0.0.1','localhost'].includes(u.hostname)){external.push(u.href);return r.abort();}return r.continue();});
 await page.goto((process.env.BASE_URL||'http://127.0.0.1:49466')+'/?offline=1&forecast=1');
 await page.locator('select').filter({has:page.locator('option[value="m4-satellite"]')}).selectOption('m4-satellite');
 await page.getByRole('button',{name:'Read retained scans'}).click();
 await page.getByText('Nine retained products',{exact:false}).waitFor();
 await page.locator('[data-rendered-cells="25"]').waitFor();
 assert.equal(await page.getByLabel('Satellite product').locator('option').count(),9);
 await page.getByLabel('Satellite assumed height').selectOption({index:4});
 await page.getByText('Flat 10° eastward observer ray 11.34 km.',{exact:false}).waitFor();
 await page.getByLabel('Satellite motion horizon').selectOption({index:3});
 await page.getByText('120 minutes motion unavailable.',{exact:false}).waitFor();
 await page.getByRole('button',{name:'Fit native samples'}).press('Enter');
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.route('**/m4_satellite/evidence',async r=>{await new Promise(resolve=>setTimeout(resolve,150));await r.fulfill({status:422,contentType:'application/json',body:'{}'});});
 await page.getByRole('button',{name:'Read retained scans'}).click();
 await page.getByText('Satellite data unavailable or expired.',{exact:false}).waitFor();
 assert.equal(await page.getByLabel('Satellite product').locator('option').count(),0);
 assert.equal(external.length,0);
 console.log(width,'passed native product, sensitivity, motion gap, expired response and layout');
 await page.close();
}}finally{await browser.close();}
