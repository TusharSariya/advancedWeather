import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49519',b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByLabel('Explorer panel').selectOption('m4-api');
await p.getByRole('button',{name:'Inspect local catalogue'}).click();
const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'Minor Planet Center'})});
await row.locator('summary').click();await row.getByRole('button',{name:'Open source view'}).click();
await p.getByRole('heading',{name:'Minor planet orbit context'}).waitFor();
const field=p.getByLabel('Object designation');await field.fill('<invalid>');await p.getByRole('button',{name:'Inspect orbit readiness'}).press('Enter');
await p.getByText('Enter a designation using',{exact:false}).waitFor();
await field.fill('433');await p.getByRole('button',{name:'Inspect orbit readiness'}).press('Enter');
await p.getByText('433 has no qualified',{exact:false}).waitFor();
await field.fill('1');assert.equal(await p.getByText('433 has no qualified',{exact:false}).count(),0);
await p.getByLabel('Observer site',{exact:true}).selectOption('whitbourne');
assert.equal(await p.getByLabel('Retained solution').isDisabled(),true);
await p.getByRole('slider',{name:'Provider valid time'}).waitFor();
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.getByRole('button',{name:'Back to source catalogue'}).click();
assert.equal(await field.count(),0);assert.equal(external,0);console.log('PASS',width,'catalogue, keyboard, absent solution, invalid designation, cleanup, zero external requests');await p.close();
}}finally{await b.close();}
