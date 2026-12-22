import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49528',required=process.env.REQUIRE_MRDEM==='1';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(10000);let external=0;
 await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
 await page.goto(base+'/?offline=1&forecast=1');
 await page.waitForFunction(()=>Array.from(document.querySelectorAll('option')).some(o=>o.value==='m4-source-31'));
 const timeSlider=page.getByRole('slider',{name:'Provider valid time'});await timeSlider.waitFor({state:'visible'});const originalTime=await timeSlider.inputValue();
 await page.getByLabel('Explorer panel').selectOption('m4-api');
 await page.getByRole('button',{name:'Inspect local catalogue'}).click();
 const row=page.locator('details').filter({has:page.locator('summary').filter({hasText:'NRCan MRDEM'})});
 await row.locator('summary').click();await row.getByRole('button',{name:'Open source view'}).click();
 const mode=page.getByLabel('Terrain comparison'),site=page.getByLabel('Regional terrain site'),bearing=page.getByLabel('Regional bearing (degrees true)');
 for(const town of ['st-johns','whitbourne']){
  await site.selectOption(town);
  const response=await page.request.get(base+`/api/extensions/v1/m4_terrain/mrdem?site=${town}&bearing=0`);
  if(required)assert.equal(response.ok(),true,'Real retained MRDEM is required');
  if(response.ok()){
   const value=await response.json();assert.equal(value.sourceRequests,0);assert.equal(value.resolutionMetres,30);
   await page.getByText(`Retained ${value.source} at`,{exact:false}).waitFor();
   await page.getByText(`Centre elevation: ${value.center.elevationM===null?'Unavailable ('+value.center.mask+')':value.center.elevationM+' m '+value.datum}`,{exact:false}).waitFor();
   await mode.selectOption('Sector profile');await page.getByRole('heading',{name:'Retained terrain profile at 0° true'}).waitFor();
   await page.getByText(`Inspect ${value.ray.length} retained profile samples`,{exact:true}).click();
   for(const cell of value.ray)await page.getByText(`${cell.distanceM} m: ${cell.elevationM??'unavailable'} ${cell.elevationM===null?'':'m'}; ${cell.mask};`,{exact:false}).waitFor();
   assert.equal(await page.getByRole('button',{name:'Show regional terrain footprint'}).isDisabled(),false);
   await page.getByRole('button',{name:'Show regional terrain footprint'}).click();
   await mode.selectOption('High-resolution transition');await page.getByText('500 m regional sample:',{exact:false}).waitFor();assert.match(await page.getByText('500 m regional sample:',{exact:false}).innerText(),/outside retained fine terrain coverage\./);
   const repeat=await (await page.request.get(response.url())).json();assert.deepEqual(repeat,value);
  }else{
   await page.getByText('Retained MRDEM record missing, expired or malformed.',{exact:false}).waitFor();
   assert.equal(await page.getByRole('button',{name:'Show regional terrain footprint'}).isDisabled(),true);
  }
 }
 if(required){
  // Synthetic failure derived from the retained response: all elevations withheld as void.
  await page.route('**/api/extensions/v1/m4_terrain/mrdem?**',async r=>{const response=await r.fetch();const value=await response.json();value.center={...value.center,elevationM:null,mask:'void'};value.ray=value.ray.map(c=>({...c,elevationM:null,mask:'void'}));await r.fulfill({json:value});});
  await bearing.fill('90');await page.getByText('Centre elevation: Unavailable (void)',{exact:false}).waitFor();await mode.selectOption('Sector profile');await page.getByText('Sector profile unavailable: no valid retained elevations.').waitFor();
  await page.unroute('**/api/extensions/v1/m4_terrain/mrdem?**');
 }
 await mode.focus();await mode.press('Home');await mode.press('ArrowDown');await mode.press('Enter');
 await mode.selectOption('High-resolution transition');
 await bearing.fill('361');await page.getByText('Unavailable: bearing must be between 0 and 360 degrees.').waitFor();
 assert.equal(await page.getByText('Centre elevation:',{exact:false}).count(),0);
 // Failure fixture only: delayed local error must clear values and cannot restore an old site's data.
 await page.route('**/api/extensions/v1/m4_terrain/mrdem?**',async r=>{await new Promise(done=>setTimeout(done,150));await r.fulfill({status:422,contentType:'application/json',body:'{"error":"synthetic missing-record check"}'}).catch(()=>{});});
 await bearing.fill('0');await page.getByText('Reading retained regional terrain…').waitFor();
 assert.equal(await page.getByText('Centre elevation:',{exact:false}).count(),0);
 await site.selectOption('st-johns');await page.getByText('Unavailable at St. John’s.',{exact:false}).waitFor();
 assert.equal(await page.getByRole('button',{name:'Show regional terrain footprint'}).isDisabled(),true);
 await timeSlider.waitFor({state:'visible'});assert.equal(await timeSlider.inputValue(),originalTime);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await page.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await mode.count(),0);
 assert.equal(external,0);console.log('PASS',width,required?'retained MRDEM':'available or honest missing MRDEM','catalogue, keyboard, invalid bearing, delayed missing response, cleanup, zero browser external requests');await page.close();
}}finally{await browser.close();}
