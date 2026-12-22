import {chromium,expect} from '../../../web/node_modules/@playwright/test/index.mjs';
const base=process.env.BASE_URL||'http://127.0.0.1:49471',browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
const p=await browser.newPage({viewport:{width,height:900}});let external=0;
await p.route('**/*',r=>{if(new URL(r.request().url()).origin!==base){external++;return r.abort();}return r.continue();});
await p.goto(base+'/?offline=1&forecast=1');await p.getByRole('slider',{name:'Provider valid time'}).waitFor();await p.getByLabel('Explorer panel').selectOption('m4-lighting');
for(const site of ['st-johns','whitbourne']){await p.getByLabel('Lighting site').selectOption(site);await expect(p.getByLabel('Inspect lighting pixel')).toBeVisible();await p.getByLabel('Lighting bearing').focus();await p.keyboard.press('End');await p.getByText(/Bearing 359°/).waitFor();await p.keyboard.press('Home');}
await p.getByLabel('Lighting product').selectOption('annual');await p.getByText(/ANNUAL_V22/).waitFor();await p.getByRole('button',{name:'Zoom to lighting sample'}).click();await p.getByLabel('Lighting product').selectOption('daily');await p.getByText(/VNP46A2/).waitFor();
await p.route('**/m4_lighting/sector?**',r=>r.fulfill({status:422,json:{}}));await p.getByLabel('Source date').selectOption('2025-01-01');await p.getByText('Lighting unavailable',{exact:true}).waitFor();if(external)throw Error('external');await p.close();console.log(width,'PASS real daily sectors, keyboard, unavailable');
}}finally{await browser.close();}
