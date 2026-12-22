import {chromium} from '../../../web/node_modules/@playwright/test/index.mjs';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49467';
const data=JSON.parse(readFileSync(process.env.OPTICS_TEST_RESPONSE,'utf8'));
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(7000);let external=0;
await page.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():(external++,r.abort()));
let response=structuredClone(data);
await page.route('**/m4_optics/evidence',r=>r.fulfill({json:response}));
await page.goto(base+'/?offline=1&forecast=1');
await page.getByRole('slider',{name:'Provider valid time'}).fill('1');
await page.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('98.975'));
await page.getByLabel('Explorer panel').selectOption('m4-optics');
const read=page.getByRole('button',{name:'Read retained astronomy evidence'});
await read.press('Enter');await page.locator('[data-rendered-cells="63"]').waitFor();
await page.getByRole('button',{name:'Whitbourne · seeing code 1',exact:true}).press('Enter');
await page.getByLabel('Optical map field').selectOption('SkyTransparencyIndex');
await page.getByRole('button',{name:'Whitbourne · transparency code 0',exact:true}).waitFor();
response.rows[1].cells[0].value=null;
await read.press('Enter');await page.locator('[data-rendered-cells="62"]').waitFor();
response.rows[0].points[0].latitude=900;
await read.press('Enter');await page.getByText(/Retained astronomy missing/).waitFor();
assert.equal(await page.locator('[data-rendered-cells]').count(),0);
assert.equal(await page.getByRole('button',{name:'Whitbourne · transparency code 0',exact:true}).count(),0);
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.equal(external,0);
console.log('PASS',width,'native overlays, toggle, masked point and invalid coordinates');await page.close();
}}finally{await browser.close();}
