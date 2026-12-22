import { chromium } from '../../../web/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL??'http://127.0.0.1:49465';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try {
for(const width of [320,1280]) {
const page=await browser.newPage({viewport:{width,height:900}});let external=0;
await page.route('**/*',r=>{if(!r.request().url().startsWith(base)){external++;return r.abort();}return r.continue();});
await page.goto(base+'/?offline=1&forecast=1');
await page.locator('select').filter({has:page.locator('option[value="m4-observations"]')}).selectOption('m4-observations');
await page.locator('.station-evidence').getByText(/visibility 24.1 km/).first().waitFor();
await page.getByRole('heading',{name:'Hourly temperature history'}).waitFor();
await page.getByRole('button',{name:'Earlier 24 hours'}).press('Enter');
await page.getByRole('button',{name:'Later 24 hours'}).waitFor();
await page.getByText('Hourly values and native quality flags').click();
assert.equal(await page.locator('.station-evidence [data-history] details').first().locator('p').count(),24);
await page.getByRole('button',{name:'Later 24 hours'}).click();
await page.getByLabel('Station reference time UTC').fill('2020-01-01T00:00');
await page.getByRole('button',{name:'Inspect station archive'}).click();
await page.getByText(/Unavailable at this reference time/).waitFor();
assert.equal(await page.getByRole('heading',{name:'Hourly temperature history'}).count(),0);
await page.getByLabel('Station reference time UTC').fill('2026-12-23T01:00');
await page.getByRole('button',{name:'Inspect station archive'}).click();
await page.getByRole('heading',{name:'Hourly temperature history'}).waitFor();
assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
assert.equal(await page.getByRole('img',{name:'Station location relative to St. John’s and Whitbourne'}).count(),1);
assert.equal(external,0);await page.close();
}
console.log('PASS station archive at 320/1280; zero external requests');
} finally {await browser.close();}
