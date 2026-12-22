import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49549',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
await p.waitForFunction(()=>document.querySelector('option[value="m4-source-52"]'));
await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'Provincial highway cameras'})});await row.locator('summary').press('Enter');await row.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('heading',{name:'Road camera coverage'}).waitFor();await p.getByLabel('Trip leg').selectOption('Return');await p.getByText('Return camera coverage unknown. No image or camera record is loaded.').waitFor();
const detail=p.getByLabel('Evidence requirement');await detail.focus();await detail.press('ArrowDown');await detail.press('Enter');await detail.selectOption('Frame time and age');await p.getByText(/Frame time must be independently evidenced/).waitFor();await detail.selectOption('Permission and offline status');await p.getByText(/Access and redistribution permissions remain unverified/).waitFor();
assert.equal(await p.getByRole('button',{name:'Show camera locations'}).isDisabled(),true);assert.equal(await p.locator('#extension-shell img').count(),0);assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await detail.count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, missing metadata, permission, no images, cleanup, offline');await p.close();
}}finally{await browser.close();}
