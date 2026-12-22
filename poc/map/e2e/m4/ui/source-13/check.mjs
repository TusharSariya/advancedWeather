import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49510';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
 await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
 await p.goto(base+'/?offline=1&forecast=1');
 await p.getByLabel('Explorer panel').selectOption('m4-api');
 await p.getByRole('button',{name:'Inspect local catalogue'}).click();
 const row=p.locator('details').filter({has:p.locator('summary').filter({hasText:'GHCNh'})});
 await row.locator('summary').click();await row.getByRole('button',{name:'Open source view'}).click();
 await p.getByRole('button',{name:'Inspect historical coverage'}).press('Enter');
 await p.getByText('Enter a station identifier using').waitFor();
 await p.getByLabel('Historical station').fill('TEST-STATION');
 await p.getByLabel('Interval end UTC').fill('2026-12-20T00:00');
 await p.getByRole('button',{name:'Inspect historical coverage'}).click();
 await p.getByText('Choose a valid interval ending after its start.').waitFor();
 await p.getByLabel('Interval end UTC').fill('2026-12-22T00:00');
 await p.getByRole('button',{name:'Inspect historical coverage'}).click();
 await p.getByText('No qualified local archive is available for this query.',{exact:false}).waitFor();
 await p.getByLabel('Archive',{exact:true}).selectOption({label:'Legacy full ISD'});
 await p.getByText('Legacy full ISD uses its own visibility field', {exact:false}).waitFor();
 assert.equal(await p.locator('[data-provider-cloud]').count(),1);
 assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await p.getByRole('button',{name:'Back to source catalogue'}).click();
 assert.equal(await p.getByLabel('Historical station').count(),0);assert.equal(external,0);
 await p.close();
}console.log('PASS historical archive navigation, intervals, gaps, keyboard, cleanup and offline at both widths');}finally{await browser.close();}
