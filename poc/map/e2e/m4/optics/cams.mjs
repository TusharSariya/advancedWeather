import {chromium} from '../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49467',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(9000);let external=0;
await p.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():(external++,r.abort()));
await p.goto(base+'/?offline=1&forecast=1');const clock=p.getByRole('slider',{name:'Provider valid time'});await clock.fill('0');
await p.getByLabel('Explorer panel').selectOption('m4-optics');
await p.getByRole('button',{name:'Read retained CAMS'}).press('Enter');
await p.locator('[data-cams-cells="48"]').waitFor();
await p.getByLabel('CAMS aerosol band').selectOption({index:1});
await clock.fill('1');await p.getByText('CAMS unavailable at this forecast hour. Retained hours are 00 and 03 UTC.',{exact:true}).waitFor();
assert.equal(await p.locator('[data-cams-cells]').count(),0);
await clock.fill('3');await p.locator('[data-cams-cells="48"]').waitFor();
await p.route('**/m4_optics/cams',r=>r.fulfill({status:404,json:{frames:[]}}));
await p.getByRole('button',{name:'Read retained CAMS'}).press('Enter');
await p.getByText('CAMS unavailable or invalid. No provider request.',{exact:true}).waitFor();
assert.equal(external,0);assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
console.log(width,'CAMS native grid, band, missing hour and unavailable checks pass');await p.close();
}}finally{await browser.close();}
