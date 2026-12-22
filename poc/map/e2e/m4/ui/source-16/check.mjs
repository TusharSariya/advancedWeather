import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49513',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort()}return r.continue()});
await p.goto(base+'/?offline=1&forecast=1');
await p.locator('option[value="wind"]').waitFor({state:'attached'});
await p.getByLabel('Explorer panel').selectOption('m4-api');
await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'JPL Horizons API'})});
await entry.locator('summary').click();await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('img',{name:'Selected target azimuth and elevation'}).waitFor();
await p.getByLabel('Selected site').selectOption('whitbourne');
await p.locator('.m4-sky [data-target]').selectOption('moon');
await p.getByText(/Unavailable: unsupported site/).first().waitFor();
assert.equal(await p.locator('[data-plot] circle').count(),0);
await p.locator('.m4-sky [data-target]').selectOption('jupiter');
await p.getByRole('button',{name:'Retained track start'}).press('Enter');
await p.getByRole('img',{name:'Selected target azimuth and elevation'}).waitFor();
await p.getByRole('button',{name:'M3 reference time'}).click();
await p.getByText(/no exact computed sample/).first().waitFor();
assert.equal(await p.locator('[data-plot] circle').count(),0);
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();
await p.getByRole('button',{name:'Inspect local catalogue'}).waitFor();
assert.equal(await p.locator('.m4-sky').count(),0);
assert.equal(external,0);await p.close();
}console.log('PASS sky positions, missing targets and times, keyboard, both widths');}finally{await b.close()}
