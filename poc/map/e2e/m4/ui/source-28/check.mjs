import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49525',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByLabel('Explorer panel').selectOption('m4-api');
await p.locator('option[value="m4-source-28"]').waitFor({state:'attached'});await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'University of Calgary SRS'})});await entry.locator('summary').click();await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('heading',{name:'SRS observatory coverage'}).waitFor();
assert.equal(await p.getByRole('button',{name:'No eligible observatory'}).isDisabled(),true);
await p.getByLabel('Camera comparison site').selectOption('whitbourne');
await p.getByText('Coverage unknown for Whitbourne.',{exact:false}).waitFor();
const control=p.getByLabel('Camera evidence requirement');await control.selectOption('Cloud contamination');await p.getByText('A cloud or moonlight contaminated image',{exact:false}).waitFor();
await control.selectOption('Image rights');await p.getByText('Verify instrument-specific permission',{exact:false}).waitFor();
await control.focus();assert.equal(await control.evaluate(e=>e===document.activeElement),true);await control.press('Tab');
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
assert.equal(await p.locator('[data-provider-cloud]').count(),1);
await p.getByRole('button',{name:'Back to source catalogue'}).click();
assert.equal(await p.getByRole('heading',{name:'SRS observatory coverage'}).count(),0);
assert.equal(external,0);await p.close();console.log('PASS',width,'catalogue, coverage gaps, conditions, keyboard, cleanup and zero external requests');
}}finally{await browser.close();}
