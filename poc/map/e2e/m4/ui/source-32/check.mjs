import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49529',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'Overture buildings'})});await entry.locator('summary').press('Enter');await entry.getByRole('button',{name:'Open source view'}).click();
await p.getByLabel('Building site').selectOption('whitbourne');const bearing=p.getByLabel('Requested bearing from true north');await bearing.press('End');await p.getByText('Requested bearing 359°',{exact:false}).waitFor();await bearing.press('Home');await p.getByText('Requested bearing 0°',{exact:false}).waitFor();
assert.equal(await p.getByRole('button',{name:'Show building outlines'}).isDisabled(),true);await p.getByText('Missing footprints do not establish open land.',{exact:false}).waitFor();assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await bearing.count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard bearing wrap, missing geometry, cleanup, zero external requests');await p.close();}}finally{await b.close();}
