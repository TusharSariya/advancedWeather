import { test, expect } from '@playwright/test';
for (const width of [320, 375, 1280]) test(`session privacy and keyboard pins at ${width}`, async ({ page }) => {
 await page.setViewportSize({width,height:900});
 const external: string[] = [], writes: string[] = [];
 await page.route('**/*', route => {
  const req = route.request();
  if (!req.url().startsWith('http://127.0.0.1:49285/')) { external.push(req.url()); return route.abort(); }
  if (req.method() !== 'GET' || /[?&](lat|lon|lng|coordinates)=/.test(req.url())) writes.push(req.url());
  if (req.url().includes('/api/')) return route.fulfill({ status: 503, body: 'Offline fixture: unavailable' });
  return route.continue();
 });
 await page.goto('/?offline=1');
 await page.getByLabel('Explorer panel').selectOption('pins');
 const panel = page.getByRole('region', {name:'Session pins'});
 for (const name of ['St. John’s','Whitbourne','Unsupported test point']) await panel.getByRole('button',{name:`Add ${name}`,exact:true}).click();
 await expect(panel.locator('li')).toHaveCount(3);
 const select = panel.locator('[data-pin="whitbourne"]');
 await select.focus(); await page.keyboard.press('Enter'); await page.keyboard.press('Enter');
 await expect(panel.locator('li')).toHaveCount(3);
 await panel.getByRole('button',{name:'Remove Whitbourne',exact:true}).click();
 await expect(panel.locator('[data-pin="unsupported"]')).toBeFocused();
 await expect(panel.getByRole('status')).toContainText('Outside coverage');
 const before = await panel.locator('li').count();
 await page.locator('.maplibregl-canvas').click({position:{x:5,y:450},force:true});
 await expect(panel.locator('li')).toHaveCount(before+1);
 await expect(panel.getByRole('status')).toContainText('Outside coverage');
 await expect(page).toHaveURL('http://127.0.0.1:49285/?offline=1');
 expect(await page.evaluate(() => [localStorage.length,sessionStorage.length])).toEqual([0,0]);
 expect(external).toEqual([]); expect(writes).toEqual([]);
 expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
 await page.reload(); await page.getByLabel('Explorer panel').selectOption('pins');
 await expect(panel.locator('li')).toHaveCount(0);
 await panel.getByRole('button',{name:'Add St. John’s',exact:true}).click();
 await panel.getByRole('button',{name:'Clear pins',exact:true}).click();
 await expect(panel.getByRole('button',{name:'Add St. John’s',exact:true})).toBeFocused();
 await expect(panel.getByRole('status')).toHaveText('No pins selected.');
});
