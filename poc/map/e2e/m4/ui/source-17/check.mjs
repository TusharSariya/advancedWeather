import { chromium, expect } from '../../../../web/node_modules/@playwright/test/index.mjs';
const base = process.env.BASE_URL || 'http://127.0.0.1:49514';
const browser = await chromium.launch({channel:'chrome',headless:true});
try {
 for (const width of [320,1280]) {
  const page = await browser.newPage({viewport:{width,height:900}}); page.setDefaultTimeout(7000);
  let external=0;
  await page.route('**/*', route => {if (new URL(route.request().url()).origin !== new URL(base).origin) {external++; return route.abort();} return route.continue();});
  await page.goto(base+'/?offline=1&forecast=1');
  async function open() {
   await page.getByLabel('Explorer panel',{exact:true}).selectOption('m4-api');
   await page.getByRole('button',{name:'Inspect local catalogue',exact:true}).click();
   const details=page.locator('details').filter({has:page.locator('summary').filter({hasText:'Horizons manual and Astropy IERS integration'})});
   await details.locator('summary').click();
   await details.getByRole('button',{name:'Open source view',exact:true}).focus(); await page.keyboard.press('Enter');
  }
  await open(); const panel=page.locator('.m4-source-17'); const status=panel.locator('[data-result]');
  await expect(status).toContainText('elevation 8.979°');
  await expect(status).toContainText('America/St_Johns');
  await panel.getByRole('button',{name:'Retained track start',exact:true}).click(); await expect(status).toContainText('Local cache reused');
  await panel.locator('summary').click(); await expect(panel).toContainText('Independent correction precision: unknown');
  await expect(panel.getByRole('link',{name:'Horizons reference manual',exact:true})).toHaveAttribute('href','https://ssd.jpl.nasa.gov/horizons/manual.html');
  await panel.getByLabel('Illustrative observer').selectOption('whitbourne'); await expect(status).toContainText('Jupiter: azimuth');
  const input=panel.getByLabel('Position instant (UTC)');
  await input.fill('2027-01-10T00:15'); await input.dispatchEvent('change'); await expect(status).toContainText('no exact retained sample');
  await input.fill(''); await input.dispatchEvent('change'); await expect(status).toHaveText('Select a valid UTC instant.');
  await page.route('**/m4_sky/sample?**',route=>route.fulfill({status:503,body:'missing'}));
  await panel.getByRole('button',{name:'Retained track start',exact:true}).click(); await expect(status).toContainText('Previous values cleared');
  await page.unroute('**/m4_sky/sample?**');
  await panel.getByRole('button',{name:'Retained track start',exact:true}).click(); await expect(status).toContainText('Jupiter: azimuth');
  await page.route('**/m4_sky/sample?**',async route=>{await new Promise(r=>setTimeout(r,200)); await route.fulfill({json:{status:'ready',record:{site:'wrong'}}});});
  await input.fill('2027-01-10T00:30'); await input.dispatchEvent('change'); await expect(status).toHaveText('Loading retained position…');
  await expect(status).toContainText('Previous values cleared');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await panel.getByRole('button',{name:'Source catalogue',exact:true}).click(); await expect(panel).toHaveCount(0);
  await page.unroute('**/m4_sky/sample?**'); await open(); await expect(page.locator('.m4-source-17 [data-result]')).toContainText('Jupiter: azimuth');
  expect(external).toBe(0); await page.close(); console.log(`PASS ${width}px: retained values, keyboard catalogue, missing/mismatched/delayed input, cleanup, zero external requests`);
 }
} finally {await browser.close();}
