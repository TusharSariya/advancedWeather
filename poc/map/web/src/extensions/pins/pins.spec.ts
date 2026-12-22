declare const process: { env: Record<string, string | undefined> };
import { test, expect } from '@playwright/test';
const origin = `http://127.0.0.1:${process.env.PINS_TEST_PORT ?? '49285'}`;
for (const width of [320, 375, 1280]) test(`session privacy and keyboard pins at ${width}`, async ({ page }) => {
 await page.setViewportSize({width,height:900});
 const external: string[] = [], writes: string[] = [];
 await page.route('**/*', route => {
  const req = route.request();
  if (!req.url().startsWith(`${origin}/`)) { external.push(req.url()); return route.abort(); }
  if (req.method() !== 'GET' || /[?&](lat|lon|lng|coordinates)=/.test(req.url())) writes.push(req.url());
  if (req.url().includes('/api/')) return route.fulfill({ status: 503, body: 'Offline fixture: unavailable' });
  return route.continue();
 });
 await page.goto('/?offline=1');
 await page.getByLabel('Explorer panel').selectOption('pins');
 const panel = page.getByRole('region', {name:'Session pins'});
 for (const name of ['St. John’s','Whitbourne','Unsupported test point']) await panel.getByRole('button',{name:`Add ${name}`,exact:true}).click();
 await expect(panel.locator('li')).toHaveCount(3);
 await page.locator('#app').evaluate(el => el.dispatchEvent(new CustomEvent('siteselect', { detail: { id: null } })));
 await expect(panel.getByRole('status')).toHaveText('No pins selected.');
 await expect(panel.locator('li')).toHaveCount(3);
 const select = panel.locator('[data-pin="whitbourne"]');
 await select.focus(); await page.keyboard.press('Enter'); await page.keyboard.press('Enter');
 await expect(panel.locator('li')).toHaveCount(3);
 await panel.getByRole('button',{name:'Remove Whitbourne',exact:true}).click();
 await expect(panel.locator('[data-pin="unsupported"]')).toBeFocused();
 await expect(panel.getByRole('status')).toContainText('Outside coverage');
 const before = await panel.locator('li').count();
 await page.locator('.maplibregl-canvas').scrollIntoViewIfNeeded();
 const point = await page.evaluate(() => {
  for (let y = 100; y < innerHeight; y += 10)
   for (let x = 5; x < innerWidth; x += 10)
    if (document.elementFromPoint(x, y)?.classList.contains('maplibregl-canvas')) return { x, y };
  throw Error('No uncovered map canvas');
 });
 await page.mouse.click(point.x, point.y);
 await expect(panel.locator('li')).toHaveCount(before+1);
 await expect(panel.getByRole('status')).toContainText('Outside coverage');
 await expect(page).toHaveURL(`${origin}/?offline=1`);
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
