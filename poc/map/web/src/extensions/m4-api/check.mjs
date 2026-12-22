import {chromium} from '@playwright/test';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try {
for(const width of [320,1280]) {
 const page=await browser.newPage({viewport:{width,height:900}});
 let external=0;
 await page.route('**/*',r=> {if(!r.request().url().startsWith('http://127.0.0.1:49559')) {external++;return r.abort();} return r.continue();});
 await page.goto('http://127.0.0.1:49559/?offline=1');
 await page.locator('select').filter({has:page.locator('option[value="m4-api"]')}).selectOption('m4-api');
 await page.getByRole('button',{name:'Inspect local catalogue',exact:true}).click();
 await page.getByText(/Campaign requests\/reservations:|Campaign ledger unavailable/).waitFor();
 assert.equal(external,0);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 await page.close();
}
console.log('PASS phone/desktop catalogue offline');
} finally {await browser.close();}
