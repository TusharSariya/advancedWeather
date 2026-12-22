import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49539';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(10000);let external=0;
 await page.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():(external++,r.abort()));
 await page.goto(base+'/?offline=1&forecast=1');await page.getByRole('slider',{name:'Provider valid time'}).waitFor();
 await page.getByLabel('Explorer panel').selectOption('m4-api');await page.getByRole('button',{name:'Inspect local catalogue'}).click();
 const item=page.locator('details').filter({has:page.locator('summary').filter({hasText:'NOAA GOES open data archive'})});
 await item.locator('summary').press('Enter');await item.getByRole('button',{name:'Open source view'}).press('Enter');
 const picker=page.getByLabel('Archive scan interval');await page.waitForFunction(()=>document.querySelector('[aria-label="Archive scan interval"]')?.options.length===3);
 const value=await picker.locator('option').nth(2).getAttribute('value');assert.match(value,/2026-12-22T03/);
 await picker.selectOption(value);assert.equal(await page.getByRole('button',{name:/Open .* scan/}).count(),3);
 await page.getByRole('button',{name:'Open HT scan'}).press('Enter');await page.getByLabel('Satellite product').waitFor();
 await page.waitForFunction(v=>document.querySelector('[aria-label="Satellite product"]')?.selectedOptions[0]?.textContent===v+' · HT',value);
 await page.getByLabel('Explorer panel').selectOption('m4-source-42');await picker.waitFor();
 const d=await(await page.request.get(base+'/api/extensions/v1/m4_satellite/evidence')).json();d.objects=d.objects.filter(p=>!(p.field==='HT'&&p.metadata.time_coverage_start===value));
 await page.route('**/m4_satellite/evidence',r=>r.fulfill({json:d}));await page.getByRole('button',{name:'Read local archive'}).click();await page.waitForFunction(v=>Array.from(document.querySelector('[aria-label="Archive scan interval"]').options).some(o=>o.value===v&&o.textContent.includes('2/3')),value);
 await picker.selectOption(value);assert(await page.getByRole('button',{name:'Open HT scan'}).isDisabled());assert(await page.getByRole('button',{name:'Open CMI scan'}).isEnabled());
 d.objects.find(p=>p.field==='CMI'&&p.metadata.time_coverage_start===value).source=d.objects.find(p=>p.field==='ACM'&&p.metadata.time_coverage_start===value).source;
 await page.getByRole('button',{name:'Read local archive'}).click();await page.waitForTimeout(150);await picker.selectOption(value);assert(await page.getByRole('button',{name:'Open CMI scan'}).isDisabled());assert(await page.getByRole('button',{name:'Open ACM scan'}).isEnabled());
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.equal(external,0);await page.close();console.log(width,'exact archive handoff and missing product passed');
}}finally{await browser.close();}
