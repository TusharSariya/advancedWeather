import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49516';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');
const nav=p.getByLabel('Explorer panel');await nav.selectOption('m4-api');
const slider=p.getByRole('slider',{name:'Provider valid time'});await slider.waitFor();const before=await slider.inputValue();
await p.waitForFunction(()=>Array.from(document.querySelectorAll('option')).some(e=>e.value==='m4-source-19'));
await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'NASA shadow geometry'})});
await entry.locator('summary').click();await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('heading',{name:'Eclipse shadow uncertainty',exact:true}).waitFor();
const select=p.getByLabel('Shadow assumption');await select.focus();await select.press('o');await select.press('Tab');await select.selectOption('Observer elevation');
assert.match(await p.locator('#extension-shell').innerText(),/vertical reference/);
await select.selectOption('Lunar limb');assert.match(await p.locator('#extension-shell').innerText(),/topography/);
await select.selectOption('Path edge');assert.match(await p.locator('#extension-shell').innerText(),/conceptual/);
assert.equal(await slider.inputValue(),before);
assert.equal(await p.getByRole('link',{name:'NASA shadow geometry explanation'}).getAttribute('href'),'https://svs.gsfc.nasa.gov/5366/');
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await select.evaluate(e=>{e.add(new Option('Unavailable','missing'));e.value='missing';e.dispatchEvent(new Event('change'));});
await p.getByText('Reference unavailable. Precise edge claims remain withheld.',{exact:true}).waitFor();
await p.getByRole('button',{name:'Back to source catalogue'}).click();
assert.equal(await p.getByLabel('Shadow assumption').count(),0);assert.equal(external,0);
console.log('PASS',width,'catalogue, keyboard, assumptions, missing reference, preserved clock, cleanup, zero external requests');await p.close();
}}finally{await browser.close();}
