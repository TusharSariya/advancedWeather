import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const origin=process.env.BASE_URL||'http://127.0.0.1:49536';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});let external=0;
 await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==origin){external++;return r.abort();}return r.continue();});
 await page.goto(origin+'/?offline=1');await page.getByLabel('Explorer panel').selectOption('m4-observations');
 await page.getByText(/visibility 24.1 km/).waitFor();await page.getByText(/Age at selected time 22 hours/).waitFor();
 await page.getByRole('button',{name:'Inspect ECCC station 8403505'}).focus();await page.keyboard.press('Enter');
 await page.getByLabel('Station reference time UTC').fill('2026-12-22T12:00');await page.getByRole('button',{name:'Inspect station archive',exact:true}).click();await page.getByText(/archive arrived later/).waitFor();assert.equal(await page.getByText(/visibility 24.1 km/).count(),0);
 await page.route('**/m4_observations/archive?*',r=>r.fulfill({status:503,body:'unavailable'}));
 await page.getByRole('button',{name:'Inspect station archive',exact:true}).click();await page.getByText(/Local station evidence unavailable/).waitFor();
 assert.equal(await page.getByRole('button',{name:'Inspect ECCC station 8403505'}).count(),0);assert.equal(external,0);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.close();
}console.log('PASS station map and cutoff failures at 320/1280, zero external requests');}finally{await browser.close();}
