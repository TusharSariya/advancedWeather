import {chromium} from '../../../web/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:49468';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(8000);let external=0;
 await page.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
 await page.goto(base+'/?offline=1&forecast=1');
 await page.getByLabel('Explorer panel').selectOption('m4-aurora');
 await page.getByRole('button',{name:'Inspect retained guidance'}).press('Enter');
 await page.getByText(/Paired active source measurements 240 shown of 1417/).waitFor();
 await page.getByLabel('Measurement UTC').selectOption('1');
 await page.getByText(/Native wind flags/).waitFor();
 await page.getByText('threeDay · retained guidance',{exact:true}).press('Enter');
 await page.getByText('Three-hour planetary Kp',{exact:true}).waitFor();
 await page.getByText('outlook · retained guidance',{exact:true}).press('Enter');
 await page.getByText('Daily outlook · flux sfu, A index and largest daily Kp',{exact:true}).waitFor();
 await page.getByLabel('Decision cutoff UTC').fill('2026-12-22T17:00:00Z');
 await page.getByRole('button',{name:'Inspect retained guidance'}).press('Enter');
 await page.getByText('threeDay · unavailable',{exact:true}).waitFor();
 assert.equal(await page.getByLabel('Measurement UTC').count(),0);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 assert.equal(external,0);await page.close();console.log('PASS guidance',width);
}}finally{await browser.close();}
