import {chromium, expect} from '../../../../web/node_modules/@playwright/test/index.mjs';
const base=(process.env.BASE_URL || 'http://127.0.0.1:49506').replace(/\/$/,'');
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--enable-unsafe-swiftshader']});
let external=0;
try {
  for (const width of [320,1280]) {
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(7000);
    await page.route('**/*',route=>new URL(route.request().url()).origin===new URL(base).origin ? route.continue() : (external++,route.abort()));
    await page.goto(`${base}/?offline=1&forecast=1`);
    const nav=page.getByLabel('Explorer panel');
    await expect(nav.locator('option[value="m4-source-09"]')).toHaveCount(1);
    const open=async()=>{
      await nav.selectOption('m4-api');
      await page.getByRole('button',{name:'Inspect local catalogue',exact:true}).click();
      const row=page.locator('details').filter({has:page.locator('summary').filter({hasText:/^SatWeave ·/})});
      await row.locator('summary').click();
      await row.getByRole('button',{name:'Open source view',exact:true}).click();
    };
    await open();
    const panel=page.getByRole('region',{name:'SatWeave archive inspector'});
    await expect(panel).toBeVisible();
    const status=panel.getByRole('status');
    await expect(status).toHaveText('Choose an archive date to inspect coverage.');
    const forecast=await panel.getByText(/^(Separate forecast valid time:|Forecast time:)/).textContent();
    await panel.getByLabel('Archive date (UTC)',{exact:true}).fill('2025-01-01');
    await expect(status).toContainText('no qualified SatWeave archive record');
    const slider=panel.getByLabel('Archive half-hour (UTC)',{exact:true});
    await slider.focus();await page.keyboard.press('ArrowRight');
    await expect(slider).toHaveAttribute('aria-valuetext','00:30 UTC');
    await expect(panel.getByText(/^Request:/)).toContainText('2025-01-01T00:30:00Z');
    await expect(panel.getByText(/^Request:/)).toContainText('America/St_Johns');
    await panel.getByLabel('Archive date (UTC)',{exact:true}).fill('2026-01-01');
    await expect(status).toContainText('Gap: outside');
    await panel.getByLabel('Archive date (UTC)',{exact:true}).fill('2015-12-31');
    await expect(status).toContainText('Gap: outside');
    await panel.getByLabel('Archive date (UTC)',{exact:true}).fill('2025-12-31');
    await panel.getByLabel('Named band',{exact:true}).fill('<img src=x>');
    await expect(status).toContainText('enter a native named band');
    await expect(panel.locator('img')).toHaveCount(0);
    await expect(panel.getByText(/^(Separate forecast valid time:|Forecast time:)/)).toHaveText(forecast);
    if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw Error(`Page overflow ${width}`);
    if(await panel.evaluate(e=>e.scrollWidth>e.clientWidth)) throw Error(`Panel overflow ${width}`);
    await panel.getByRole('button',{name:'Back to source catalogue'}).focus();await page.keyboard.press('Enter');
    await expect(panel).toHaveCount(0);
    await open();
    await expect(panel.getByLabel('Archive date (UTC)',{exact:true})).toHaveValue('');
    await expect(panel.getByRole('status')).toHaveText('Choose an archive date to inspect coverage.');
    await page.close();
    console.log(`PASS ${width}: catalogue, keyboard half-hour, missing record, archive gaps, invalid band, clock separation, cleanup, overflow`);
  }
  if(external) throw Error(`Unexpected external requests: ${external}`);
  console.log('PASS zero external requests; no SatWeave provider reads');
} finally {await browser.close();}
