import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const origin=process.env.BASE_URL||'http://127.0.0.1:49536';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});let external=0;
 await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==origin){external++;return r.abort();}return r.continue();});
 await page.goto(origin+'/?offline=1&forecast=1');await page.getByRole('slider',{name:'Provider valid time'}).fill('1');await page.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('98.975'));await page.getByLabel('Explorer panel').selectOption('m4-observations');
 await page.getByText(/visibility 24.1 km/).waitFor();await page.getByText(/Age at selected time 22 hours/).waitFor();
 assert.equal(await page.getByRole('img',{name:'Station location relative to St. John’s and Whitbourne'}).count(),1);await page.getByRole('button',{name:'Inspect ECCC station 8403505'}).focus();await page.keyboard.press('Enter');
 await page.getByLabel('Station reference time UTC').fill('2026-12-22T12:00');await page.getByRole('button',{name:'Inspect station archive',exact:true}).click();await page.getByText(/archive arrived later/).waitFor();assert.equal(await page.getByText(/visibility 24.1 km/).count(),0);
 await page.getByLabel('Station reference time UTC').fill('2026-12-23T01:00');
 const real=await (await page.request.get(origin+'/api/extensions/v1/m4_observations/archive')).json();
 for(const mode of ['missing','malformed','date']){
  const data=structuredClone(real);if(mode==='missing'){data.stations[0].temperatureC=null;data.stations[0].visibilityKm=null;}if(mode==='malformed')data.stations[0].temperatureC='wrong';if(mode==='date')data.stations[0].validUtc='wrong';
  const handler=r=>r.fulfill({json:data});await page.route('**/m4_observations/archive?*',handler);await page.getByRole('button',{name:'Inspect station archive',exact:true}).click();
  if(mode==='missing')await page.getByText('Unknown °C · visibility unknown km',{exact:true}).waitFor();else{await page.getByText(/Local station evidence unavailable/).waitFor();assert.equal(await page.getByRole('button',{name:'Inspect ECCC station 8403505'}).count(),0);}
  await page.unroute('**/m4_observations/archive?*',handler);
 }
 await page.route('**/m4_observations/archive?*',r=>r.fulfill({status:503,body:'unavailable'}));
 await page.getByRole('button',{name:'Inspect station archive',exact:true}).click();await page.getByText(/Local station evidence unavailable/).waitFor();
 assert.equal(await page.getByRole('button',{name:'Inspect ECCC station 8403505'}).count(),0);assert.equal(external,0);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.close();
}console.log('PASS station map and cutoff failures at 320/1280, zero external requests');}finally{await browser.close();}
