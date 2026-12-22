import { chromium } from '../../../poc/map/web/node_modules/@playwright/test/index.mjs';
import { readFile } from 'node:fs/promises';
const browser=await chromium.launch({channel:'chrome'});
try {
 for(const width of [320,1280]){
  const page=await browser.newPage({viewport:{width,height:900}});
  let requests=0;
  await page.route('**/*',r=>{requests++;return r.abort();});
  await page.setContent(await readFile(new URL('./example.html',import.meta.url),'utf8'));
  for(const name of ['Loading and retry example','Refreshed decision example','Public summary fields']){
   const summary=page.getByText(name,{exact:true});
   await summary.focus();await page.keyboard.press('Enter');
   if(!await summary.evaluate(e=>e.parentElement.open))throw Error('keyboard disclosure');
  }
  if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('overflow');
  if(requests)throw Error('network');
  await page.close();
 }
 console.log('PASS phone and desktop keyboard, layout, zero requests');
} finally {await browser.close();}
