import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49515';
const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
 await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
 await p.goto(base+'/?offline=1&forecast=1');
 await p.getByLabel('Explorer panel').selectOption('m4-api');
 await p.getByRole('button',{name:'Inspect local catalogue'}).click();
 const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'NASA eclipse catalogs'})});
 await entry.locator('summary').click();await entry.getByRole('button',{name:'Open source view'}).click();
 await p.getByRole('heading',{name:'Eclipse path and contacts'}).waitFor();
 assert.equal(await p.getByRole('button',{name:'Show verified eclipse path'}).isDisabled(),true);
 await p.getByLabel('Eclipse site').selectOption('Whitbourne');
 await p.getByLabel('Contact type').focus();await p.getByLabel('Contact type').selectOption('Second contact');
 assert.match(await p.locator('[role=status]').filter({hasText:'SVS 5123'}).textContent(),/Whitbourne · Second contact unavailable/);
 await p.getByLabel('Eclipse reference').selectOption('Other event');
 await p.getByText('Other event unavailable.',{exact:false}).waitFor();
 await p.getByLabel('Eclipse reference').selectOption('April 2024 SVS archive');
 await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
 assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await p.getByRole('button',{name:'Back to source catalogue'}).focus();await p.getByRole('button',{name:'Back to source catalogue'}).press('Enter');
 assert.equal(await p.getByRole('heading',{name:'Eclipse path and contacts'}).count(),0);
 assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, missing contacts and events, forecast preservation, cleanup, zero external requests');await p.close();
}}finally{await b.close();}
