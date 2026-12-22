import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const origin=process.env.BASE_URL||'http://127.0.0.1:49507';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(7000);let external=0;
await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==origin){external++;return r.abort();}return r.continue();});
await page.goto(origin+'/?offline=1&forecast=1');
await page.getByRole('button',{name:'Compare sites',exact:true}).waitFor();
await page.getByLabel('Explorer panel').selectOption('m4-api');await page.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=page.locator('details').filter({has:page.locator('summary').filter({hasText:'CAMS composition'})});await row.locator('summary').click();await row.getByRole('button',{name:'Open source view'}).click();
await page.getByRole('heading',{name:'CAMS aerosol optical depth',exact:true}).waitFor();
await page.getByLabel('Aerosol component').selectOption('Dust');await page.getByLabel('Requested wavelength').selectOption('Other wavelength — unqualified');
await page.getByText('This wavelength has no qualified local field.',{exact:false}).waitFor();assert.equal(await page.getByRole('button',{name:'Show aerosol layer'}).isDisabled(),true);
await page.getByLabel('Aerosol site').selectOption('Whitbourne');await page.getByText(/Requested dust at .* for Whitbourne/).waitFor();
await page.getByLabel('Requested wavelength').selectOption('550 nm');assert.equal(await page.getByRole('button',{name:'Show aerosol layer'}).isDisabled(),true);
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await page.getByRole('button',{name:'Open optical conditions'}).focus();await page.keyboard.press('Enter');await page.getByLabel('Optical source').waitFor();
assert.equal(await page.getByRole('heading',{name:'CAMS aerosol optical depth',exact:true}).count(),0);assert.equal(external,0);await page.close();console.log('PASS CAMS selections, unavailable gating, cleanup and keyboard',width);
}}finally{await browser.close();}
