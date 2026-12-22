import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49509';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(7000);let external=0;
 await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
 await page.goto(base+'/?offline=1&forecast=1');
 const nav=page.getByLabel('Explorer panel');
 await nav.selectOption('m4-api');await page.getByRole('button',{name:'Inspect local catalogue',exact:true}).click();
 const entry=page.locator('details').filter({has:page.locator('summary').filter({hasText:'Aviation Weather Center'})});await entry.locator('summary').click();await entry.getByRole('button',{name:'Open source view'}).click();
 await page.getByText(/Unavailable · No retained native report/).waitFor();
 const select=page.getByLabel('Aviation report type');await select.focus();await page.keyboard.press('t');await page.keyboard.press('Tab');await select.selectOption({label:'TAF forecast'});await page.getByText(/TAF describes a forecast/).waitFor();
 assert.equal(await page.getByText('METAR observed visibility and ceiling',{exact:true}).count(),1);
 await page.route('**/m4_observations/evidence',r=>r.fulfill({status:503,body:'unavailable'}));
 await page.getByRole('button',{name:'Inspect retained aviation evidence'}).click();await page.getByText(/Local aviation evidence unavailable/).waitFor();
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await page.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await page.getByLabel('Aviation report type').count(),0);
 assert.equal(await page.getByRole('slider',{name:'Provider valid time'}).count(),1);assert.equal(external,0);await page.close();
}console.log('PASS aviation catalogue, report roles, failure, keyboard and cleanup at 320/1280; zero external requests');}finally{await browser.close();}
