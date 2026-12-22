import { chromium } from '../../../web/node_modules/playwright-core/index.mjs';
import assert from 'node:assert/strict';
const browser=await chromium.launch({headless:true,channel:'chrome'});
try {
 for(const width of [320,1280]) {
  const page=await browser.newPage({viewport:{width,height:900}});
  let external=0;
  await page.route('**/*',route=>{if(new URL(route.request().url()).hostname!=='127.0.0.1'){external++;return route.abort();}return route.continue();});
  await page.goto('http://127.0.0.1:49577/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('m4-optics');
  await page.getByRole('button',{name:'Read retained astronomy evidence'}).click();
  await page.getByText('St. John’s: raw code 2 (native cell 578860)',{exact:true}).waitFor();
  await page.getByText('Whitbourne: raw code 1 (native cell 573155)',{exact:true}).waitFor();
  await page.getByLabel('Optical source').selectOption('cams');
  await page.getByText('Blocked: licence and authenticated acquisition not qualified',{exact:true}).waitFor();
  assert.equal(await page.getByRole('button',{name:'Read retained astronomy evidence'}).isVisible(),false);
  assert.equal(await page.getByText('St. John’s: raw code 2 (native cell 578860)',{exact:true}).count(),0);
  await page.getByLabel('Optical source').selectOption('astronomy');
  await page.route('**/m4_optics/evidence',route=>route.fulfill({status:404,contentType:'application/json',body:'{}'}));
  await page.getByRole('button',{name:'Read retained astronomy evidence'}).click();
  await page.getByText('Retained astronomy missing, expired or unqualified. No provider refresh performed.',{exact:true}).waitFor();
  assert.equal(await page.getByText('St. John’s: raw code 2 (native cell 578860)',{exact:true}).count(),0);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  assert.equal(external,0);
  await page.close();
 }
 console.log('PASS optics real cached browser interaction at 320/1280; zero external requests');
}finally{await browser.close();}
