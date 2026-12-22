import { chromium } from '../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'chrome'});
try {
for(const width of [320,1280]) {
const page=await browser.newPage({viewport:{width,height:900}});let external=0;
await page.route('**/*',r=>{if(!r.request().url().startsWith('http://127.0.0.1:49565')){external++;return r.abort();}return r.continue();});
await page.goto('http://127.0.0.1:49565/?offline=1');
await page.locator('select').filter({has:page.locator('option[value="m4-observations"]')}).selectOption('m4-observations');
await page.getByText(/visibility 24.1 km/).waitFor();
assert.equal(await page.getByRole('img',{name:'Station location relative to St. John’s and Whitbourne'}).count(),1);
assert.equal(external,0);await page.close();
}
console.log('PASS station archive at 320/1280; zero external requests');
} finally {await browser.close();}
