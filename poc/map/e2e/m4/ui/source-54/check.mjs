import {chromium} from '../../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49551';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{
for(const width of [320,1280]){
 const p=await browser.newPage({viewport:{width,height:900}});let external=0;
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
 await p.getByRole('button',{name:'Inspect local catalogue'}).click();
 await p.getByText(/Campaign requests/).waitFor();
 const entry=p.locator('details').filter({has:p.locator('summary').filter({hasText:'HRDPS and GRIB2'})});
 await entry.locator('summary').click();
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
