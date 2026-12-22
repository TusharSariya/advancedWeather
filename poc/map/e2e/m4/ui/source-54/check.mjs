import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49551';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{
for(const width of [320,1280]){
 const p=await browser.newPage({viewport:{width,height:900}});p.setDefaultTimeout(7000);let external=0;
 await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
 await p.goto(base+'/?offline=1&forecast=1');
 const slider=p.getByRole('slider',{name:'Provider valid time'});
 await slider.fill('1');
 await p.waitForFunction(()=>document.querySelector('.m3-cloud')?.textContent.includes('98.975'));
 const canvas=p.locator('[data-provider-cloud]');
 const bounds=await canvas.boundingBox();
 await p.getByLabel('Explorer panel').selectOption('m4-api');
 assert.equal(await canvas.count(),1);
 assert.equal(await slider.inputValue(),'1');
 await slider.waitFor({state:'visible'});
 await p.evaluate(() => {
   const option=document.querySelector('option[value="m4-hrdps"]');
   window.__sourceOption=option; option.remove();
   for(const n of ['15','38','53']) {
     const o=document.createElement('option');o.value='m4-source-'+n;
     document.querySelector('select[aria-label="Explorer panel"]').append(o);
   }
 });
 await p.getByLabel('Filter sources').fill('HRDPS');
 await p.getByRole('button',{name:'Inspect local catalogue'}).click();
 await p.getByText(/Campaign requests/).waitFor();
 const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'HRDPS and GRIB2'})});
 await entry.locator('summary').press('Enter');
 assert.equal(await entry.getByRole('button',{name:'Open source view'}).count(),0);
 assert.equal(await p.locator('details').filter({has:p.locator('summary').filter({hasText:'ECMWF open IFS'})}).isVisible(),false);
 await p.evaluate(()=>document.querySelector('select[aria-label="Explorer panel"]').append(window.__sourceOption));
 await entry.getByRole('button',{name:'Open source view'}).waitFor();
 assert.equal(await entry.getAttribute('open'),'');
 assert.equal(await p.getByLabel('Filter sources').inputValue(),'HRDPS');
 await p.getByLabel('Filter sources').fill('');
 for(const label of ['Local instrumentation','Local observing measurements','Personal trip and setup log']) {
   const privateEntry=p.locator('details').filter({has:p.locator('summary').filter({hasText:label})});
   assert.equal(await privateEntry.getByRole('button',{name:'Open source view'}).count(),0);
 }
 await p.evaluate(()=>window.__sourceOption.remove());
 await p.waitForFunction(()=>![...document.querySelectorAll('details')].find(d=>d.querySelector('summary')?.textContent.includes('HRDPS and GRIB2'))?.querySelector('button'));
 await p.evaluate(()=>document.querySelector('select[aria-label="Explorer panel"]').append(window.__sourceOption));
 await entry.getByRole('button',{name:'Open source view'}).waitFor();
 await entry.getByRole('button',{name:'Open source view'}).click();
 assert.equal(await p.getByLabel('Explorer panel').inputValue(),'m4-hrdps');
 assert.equal(await canvas.count(),1);
 await p.getByRole('button',{name:'Forecast',exact:true}).click();
 assert.equal(await slider.inputValue(),'1');
 assert.equal(await canvas.count(),1);
 assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await p.getByRole('button',{name:'Compare sites',exact:true}).click();
 await p.getByLabel('Explorer panel').selectOption('m4-api');
 await slider.waitFor({state:'visible'});
 await p.getByRole('button',{name:'Forecast',exact:true}).click();
 await p.getByRole('button',{name:'Back to Forecast'}).click();
 await p.getByRole('button',{name:'Back to explorer',exact:true}).click();
 assert.equal(await canvas.count(),0);
 await p.goto(base+'/?offline=1');
 await p.getByLabel('Explorer panel').selectOption('m4-api');
 await p.locator('[data-provider-cloud]').waitFor();
 await slider.waitFor({state:'visible'});
 assert.equal(external,0);
 console.log('PASS',width,'retained frame, clock, canvas, catalogue and explicit exit',bounds.width);
 await p.close();
}
}finally{await browser.close();}
