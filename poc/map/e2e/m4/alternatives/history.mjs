import {chromium} from '../../../web/node_modules/@playwright/test/index.mjs';
const base=process.env.BASE_URL||'http://127.0.0.1:49463';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try{for(const width of [320,1280]){
 const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(10000);
 let external=0;await page.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():(external++,r.abort()));
 await page.goto(base+'/?offline=1&forecast=1');
 await page.getByLabel('Explorer panel').selectOption('m4-alternatives');
 await page.getByText('ERA5 historical reanalysis',{exact:true}).press('Enter');
 await page.getByRole('button',{name:'Read retained ERA5 history'}).press('Enter');
 await page.getByText(/99 native cells/).waitFor();
 await page.getByLabel('ERA5 historical hour').selectOption('2025-12-23T03:00:00Z');
 await page.getByLabel('ERA5 historical field').selectOption('4');
 await page.getByText(/temperature_2m · K/).waitFor();
 if(external||await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('external or overflow');
 await page.route('**/m4_alternatives/history',async r=>{
  const d=await (await r.fetch()).json();
  for(const f of d.frames)f.cells[49].values=f.cells[49].values.map(()=>null);
  await r.fulfill({json:d});
 });
 await page.getByRole('button',{name:'Read retained ERA5 history'}).press('Enter');
 await page.getByText(/Regional centre unknown/).waitFor();
 await page.getByText(/Newfoundland time/).waitFor();
 await page.route('**/m4_alternatives/history',r=>r.fulfill({json:{status:'unavailable',frames:[]}}));
 await page.getByRole('button',{name:'Read retained ERA5 history'}).press('Enter');
 await page.getByText('ERA5 history unavailable.',{exact:true}).waitFor();
 console.log('PASS ERA5',width);await page.close();
}}finally{await browser.close();}
