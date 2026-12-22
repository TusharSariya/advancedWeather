import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49523',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
 await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
 await p.goto(base+'/?offline=1&forecast=1');await p.getByLabel('Explorer panel').selectOption('m4-api');await p.getByRole('button',{name:'Inspect local catalogue'}).click();
 const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:"NRCan St. John's observatory"})});
 await entry.locator('summary').click();await entry.getByRole('button',{name:'Open source view'}).click();
 await p.getByRole('heading',{name:'STJ magnetic context'}).waitFor();
 await p.getByLabel('Comparison town').selectOption('whitbourne');await p.getByText(/Approximate straight-line distance/).waitFor();
 const s=p.getByLabel('Magnetic series');await s.focus();await s.selectOption({label:'Forecast'});await p.getByText(/Forecast requires issue time/).waitFor();
 await p.getByRole('button',{name:'Locate STJ metadata'}).click();await p.getByRole('button',{name:'STJ · metadata only'}).click();assert.equal(await s.evaluate(e=>e===document.activeElement),true);
 assert.equal(await p.locator('[data-provider-cloud]').count(),1);assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await p.getByRole('button',{name:'Back to source catalogue'}).click();assert.equal(await p.getByRole('button',{name:'STJ · metadata only'}).count(),0);assert.equal(external,0);
 console.log('PASS',width,'metadata marker, towns, missing series, keyboard, cleanup, zero external requests');await p.close();
}}finally{await b.close();}
