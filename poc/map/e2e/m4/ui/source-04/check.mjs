import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49501';
const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await b.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let outside=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){outside++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');
await p.getByRole('slider',{name:'Provider valid time'}).fill('1');
await p.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('98.975'));
await p.getByLabel('Explorer panel').selectOption('m4-optics');
const read=p.getByRole('button',{name:'Read retained astronomy evidence'});
await read.click();
await p.getByText('St. John’s: raw code 2 (native cell 578860)',{exact:true}).waitFor();
await p.getByRole('button',{name:'Whitbourne · seeing code 1',exact:true}).press('Enter');
await p.getByRole('slider',{name:'Provider valid time'}).fill('2');
await read.click();await p.getByText(/Astronomy unavailable at the selected hour/).waitFor();
assert.equal(await p.getByRole('button',{name:'Whitbourne · seeing code 1',exact:true}).count(),0);
await p.getByRole('slider',{name:'Provider valid time'}).fill('1');
let release;await p.route('**/m4_optics/evidence',async r=>{const response=await r.fetch();await new Promise(v=>release=v);await r.fulfill({response});});
await read.click();await p.waitForFunction(()=>document.body.textContent.includes('Reading local cache'));
while(!release)await new Promise(r=>setTimeout(r,10));
await p.getByLabel('Optical source').selectOption('cams');release();
await p.waitForTimeout(100);
assert.equal(await p.getByText('St. John’s: raw code 2 (native cell 578860)',{exact:true}).count(),0);
assert.equal(outside,0);assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await p.close();
}console.log('PASS RDPS selected hour, raw codes, markers and delayed source switching at 320/1280');}finally{await b.close();}
