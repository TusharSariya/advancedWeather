import {test,expect} from '@playwright/test';
test('replay exit keeps town buttons reachable', async ({page}) => {
 await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
 await page.setViewportSize({width:1280,height:800});
 await page.goto('/?offline=1');
 await expect(page.locator('#app')).toHaveAttribute('data-layout-ready','true');
 await page.getByLabel('Explorer panel').selectOption('replay');
 await page.getByRole('button',{name:'Enter trip mode',exact:true}).click();
 await expect(page.locator('.replay-mode-exit')).toBeVisible();
 expect(await page.evaluate(() => {
  const a=document.querySelector('.replay-mode-exit')!.getBoundingClientRect();
  const b=document.querySelector('.sites')!.getBoundingClientRect();
  return a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top;
 })).toBe(false);
 await page.getByRole('button',{name:'02 Whitbourne'}).click();
 await page.locator('.replay-mode-exit').focus();
 await page.keyboard.press('Enter');
 await expect(page.locator('.replay-mode-exit')).toBeHidden();
});

for (const width of [320,375,820,1280]) test(`production keyboard and panels ${width}`, async ({page}) => {
 await page.route('**/*', r => new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort());
 await page.setViewportSize({width,height:width===820?600:800});
 await page.goto('/?offline=1');
 await expect(page.locator('#app')).toHaveAttribute('data-layout-ready','true');
 await page.getByLabel('Explorer panel').selectOption('pins');
 await page.locator('.marker-whitbourne').focus();
 await page.keyboard.press('Enter');
 await expect(page.locator('#extension-shell')).toContainText('Active: Whitbourne');
 await expect(page.locator('#extension-shell')).not.toContainText('Outside coverage');
 await expect(page.locator('#readout')).toContainText('47.42');
 await page.getByLabel('Explorer panel').selectOption('kit');
 await expect.poll(() => page.evaluate(() => {
 const a=document.querySelector('#extension-shell')!.getBoundingClientRect();
 return ['.marker-st-johns','.marker-whitbourne','#timeline','footer'].map(s=>{
 const b=document.querySelector(s)!.getBoundingClientRect();
 return a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top;
 });
 })).toEqual([false,false,false,false]);
 await page.getByLabel('Explorer panel').focus();
 await page.keyboard.press('Tab');
 await expect(page.locator('.kit-disclosure summary')).toBeFocused();
 await page.keyboard.press('Enter');
 await page.keyboard.press('Escape');
 await expect(page.getByLabel('Explorer panel')).toBeFocused();
});
