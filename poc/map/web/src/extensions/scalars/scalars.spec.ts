import {test,expect} from '@playwright/test';
for(const width of [320,375,1280]) test(`real scalar panel ${width}`,async({page})=>{
 await page.route('**/*',r=>new URL(r.request().url()).origin==='http://127.0.0.1:49270'?r.continue():r.abort());
 await page.setViewportSize({width,height:900});
 await page.goto('/?offline=1');
 await expect(page.locator('#app')).toHaveAttribute('data-map-state','ready');
 await page.getByLabel('Explorer panel').selectOption('scalars');
 await page.getByRole('button',{name:'Select St. John’s',exact:true}).click();
 const select=page.locator('[data-scalars-layer]');
 for(const field of ['temperature','dew_point','relative_humidity','precipitation','smoke','aerosol_optical_depth','transparency','seeing']){
 await select.selectOption(field);
 await expect(page.locator('[data-scalars-status]')).toContainText('st-johns');
 await expect(page.locator('[data-scalars-status]')).not.toContainText('unavailable');
 await expect(page.locator('[data-scalars-legend]')).toContainText('Unknown');
 }
 await select.focus(); await page.keyboard.press('ArrowUp'); await page.keyboard.press('Enter');
 await expect(select).toBeFocused();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.route('**/fields/slice/**',r=>r.fulfill({status:503}));
 await select.selectOption('temperature');
 await expect(page.locator('[data-scalars-status]')).toContainText('Data unavailable');
 await page.getByLabel('Explorer panel').selectOption('');
 await expect(select).toHaveCount(0);
 await page.getByLabel('Explorer panel').selectOption('replay');
 await page.getByRole('button',{name:'Enter trip mode',exact:true}).click();
 await page.getByLabel('Explorer panel').selectOption('scalars');
 await expect(page.locator('[data-scalars-status]')).toContainText('Unavailable in M1 replay');
});
