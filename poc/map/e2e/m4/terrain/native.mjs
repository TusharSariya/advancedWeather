import { chromium } from '../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49470';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});let external=0,fail=false;const errors=[];page.on('pageerror',error=>errors.push(String(error)));
 await page.route('**/*',route=>{const url=route.request().url();if(!url.startsWith(base)){external++;return route.abort();}if(fail&&/m4_terrain\/(hrdem|mrdem|buildings)/.test(url))return route.fulfill({status:422,body:'{}'});return route.continue();});
 await page.goto(base+'/?offline=1&forecast=1');await page.getByRole('slider',{name:'Provider valid time'}).waitFor();await page.getByLabel('Explorer panel').selectOption('m4-terrain');
 const root=page.locator('.m4-terrain');
 const fine=root.locator('section').filter({has:page.getByRole('heading',{name:'HRDEM fine terrain and surface',exact:true})});
 const medium=root.locator('section').filter({has:page.getByRole('heading',{name:'MRDEM terrain section',exact:true})});
 const structures=root.locator('section').filter({has:page.getByRole('heading',{name:'Overture building footprints',exact:true})});
 for(const [town,site] of [['0','st-johns'],['1','whitbourne']]){
 await page.getByLabel('Terrain town').selectOption(town);
 for(const [kind,section] of [['hrdem',fine],['mrdem',medium]]){
  const response=await page.request.get(`${base}/api/extensions/v1/m4_terrain/${kind}?site=${site}&bearing=0`);assert.equal(response.status(),200);const data=await response.json();
  await section.getByText(new RegExp(`Centre elevation: ${data.center.elevationM.toFixed(2)}`)).waitFor();
  assert.match(await section.innerText(),new RegExp(`Surface: ${data.center.surfaceElevationM.toFixed(2)}`));
  await section.getByText('Inspect 21 terrain samples').click();assert.match(await section.innerText(),/1000 m along bearing/);
  if(kind==='hrdem')assert.match(await section.innerText(),/unavailable \(outside\)/);
  await section.getByRole('button').click();
 }
 const response=await page.request.get(`${base}/api/extensions/v1/m4_terrain/buildings?site=${site}&bearing=0`);const data=await response.json();
 await structures.getByText(new RegExp(`${data.buildings.features.length} retained footprints`)).waitFor();
 await structures.getByText('Inspect retained building heights and contacts').click();assert.match(await structures.innerText(),/Microsoft ML estimated/);assert.match(await structures.innerText(),/height unknown \(missing\)/);assert.match(await structures.innerText(),/extent 4096/);
 const direction=page.getByLabel('True north clockwise direction');await direction.fill('359');await direction.focus();await page.keyboard.press('ArrowRight');await root.locator(':scope[data-sector="0,7.5"]').waitFor();await fine.getByText(/Centre elevation:/).waitFor();
 fail=true;await direction.fill('90');for(const section of [fine,medium,structures]){await section.getByText(/Unavailable: retained data/).waitFor();assert.equal(await section.getByRole('button').count(),0);}
 fail=false;await direction.fill('0');await fine.getByText(/Centre elevation:/).waitFor();await medium.getByText(/Centre elevation:/).waitFor();await structures.getByText(/retained footprints/).waitFor();
 }
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.equal(external,0);assert.deepEqual(errors,[]);await page.close();console.log(`PASS native terrain ${width}: real DTM/DSM and building fields, both towns, bounds, gaps, keyboard wrap, failure clearing/recovery, zero external requests`);
}}finally{await browser.close();}
