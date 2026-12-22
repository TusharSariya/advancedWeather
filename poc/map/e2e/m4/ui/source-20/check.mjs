import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49517',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(7000);let external=0;
await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await page.goto(base+'/?offline=1&forecast=1');await page.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('67.725'));await page.getByRole('slider',{name:'Provider valid time'}).waitFor({state:'visible'});const panel=page.getByLabel('Explorer panel');await panel.selectOption('m4-api');await page.getByRole('button',{name:'Inspect local catalogue'}).click();
await page.getByText(/Campaign requests/).waitFor();
const row=page.locator('details').filter({has:page.locator('summary').filter({hasText:'SIMBAD'})});await row.locator('summary').focus();await row.locator('summary').press('Enter');await row.locator('button').waitFor({state:'visible'});await row.getByRole('button',{name:'Open source view'}).click();
const query=page.getByLabel('Object name or alias');await query.fill('Vega');await query.press('Enter');await page.getByText('No qualified local result for “Vega”.',{exact:false}).waitFor();
assert.equal(await page.getByRole('button',{name:'Select catalogue target'}).isDisabled(),true);
await query.fill('<img src=x onerror=alert(1)>');await query.press('Enter');assert.equal(await page.locator('#extension-shell img').count(),0);
await query.fill(' ');await query.press('Enter');await page.getByText('Enter a nonempty object name or alias.').waitFor();
await page.getByRole('slider',{name:'Provider valid time'}).waitFor({state:'visible'});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await page.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await query.count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue keyboard, missing names, safe text, cleanup, forecast, zero external requests');await page.close();
}}finally{await browser.close();}
