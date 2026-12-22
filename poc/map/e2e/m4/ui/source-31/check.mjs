import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49528',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(7000);let external=0;
await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await page.goto(base+'/?offline=1&forecast=1');
await page.waitForFunction(()=>Array.from(document.querySelectorAll('option')).some(o=>o.value==='m4-source-31'));
await page.getByLabel('Explorer panel').selectOption('m4-api');
await page.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=page.locator('details').filter({has:page.locator('summary').filter({hasText:'NRCan MRDEM'})});
await row.locator('summary').click();await row.getByRole('button',{name:'Open source view'}).click();
await page.getByLabel('Regional terrain site').selectOption('whitbourne');
await page.getByText('Unavailable at Whitbourne.',{exact:false}).waitFor();
const mode=page.getByLabel('Terrain comparison');await mode.focus();await mode.press('ArrowDown');await mode.press('Enter');await mode.selectOption('Sector horizon');
await page.getByText('Sector profile unavailable.',{exact:false}).waitFor();
assert.equal(await page.getByRole('button',{name:'Show regional terrain layer'}).isDisabled(),true);
await mode.selectOption('High-resolution transition');await page.getByText('Regional fallback remains unavailable.',{exact:false}).waitFor();
await page.getByRole('slider',{name:'Provider valid time'}).waitFor({state:'visible'});
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await page.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await mode.count(),0);
assert.equal(external,0);console.log('PASS',width,'catalogue, site, keyboard, missing coverage, cleanup, zero external requests');await page.close();
}}finally{await browser.close();}
