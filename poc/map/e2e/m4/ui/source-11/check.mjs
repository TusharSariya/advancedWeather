import {chromium,expect} from '../../../../web/node_modules/@playwright/test/index.mjs';
const base=process.env.BASE_URL||'http://127.0.0.1:49508';
const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
try {for(const width of [320,1280]) {
 const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(7000);let external=0;
 await page.route('**/*',route=>{if(new URL(route.request().url()).origin!==new URL(base).origin){external++;return route.abort();}return route.continue();});
 await page.goto(base+'/?offline=1&forecast=1');
 await page.getByLabel('Explorer panel').selectOption('m4-api');await page.getByRole('button',{name:'Inspect local catalogue'}).click();
 const source=page.locator('details').filter({has:page.locator('summary').filter({hasText:'ECCC FireWork'})});
 await source.locator('summary').click();await source.getByRole('button',{name:'Open source view'}).click();
 await expect(page.getByRole('heading',{name:'FireWork smoke guidance'})).toBeVisible();
 await expect(page.locator('option[value="current"]')).toBeDisabled();
 await page.getByLabel('Smoke field').selectOption({label:'Column smoke / optical depth'});
 await expect(page.getByText('Column smoke and optical depth require', {exact:false})).toBeVisible();
 await page.getByRole('button',{name:'Inspect cached source status'}).focus();await page.keyboard.press('Enter');
 await expect(page.getByRole('status').filter({hasText:'Retained catalogue status'})).toBeVisible();
 await page.route('**/api/extensions/v1/m4_api/layers',r=>r.fulfill({status:503,body:'unavailable'}));
 await page.getByRole('button',{name:'Inspect cached source status'}).click();await expect(page.getByText('Local catalogue unavailable.',{exact:false})).toBeVisible();
 if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))throw Error('overflow');
 await page.getByRole('button',{name:'Back to source catalogue'}).click();await expect(page.getByRole('heading',{name:'FireWork smoke guidance'})).toHaveCount(0);
 if(external)throw Error('external requests');await page.close();console.log(`PASS ${width} keyboard, unavailable, cleanup, offline`);
}}finally{await browser.close();}
