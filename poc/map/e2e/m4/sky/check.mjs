import { chromium } from '../../../web/node_modules/playwright-core/index.mjs';
const browser = await chromium.launch({headless:true, channel:"chrome"});
try {
for (const viewport of [{width:1280,height:900},{width:375,height:812}]) {
  const page = await browser.newPage({viewport});
  const remote=[];
  await page.route('**/*', route => {
    if (!route.request().url().startsWith('http://127.0.0.1:49569/')) {remote.push(route.request().url()); return route.abort();}
    return route.continue();
  });
  await page.goto('http://127.0.0.1:49569/?offline=1');
  const nav=page.getByLabel('Explorer panel');
  await nav.selectOption('m4-sky');
  await page.locator('.m4-sky [data-results]').getByText('st-johns: Jupiter', {exact:false}).waitFor();
  const input=page.getByLabel('Date and time (UTC)');
  await input.focus();
  await page.keyboard.press('Tab');
  // Native datetime controls have browser-specific segments; focus the next button explicitly.
  const button=page.getByRole('button',{name:'M3 reference time'});
  await button.focus(); await page.keyboard.press('Enter');
  await page.locator('.m4-sky [data-results]').getByText('st-johns: Unavailable', {exact:false}).waitFor();
  await page.getByRole('button',{name:'Retained track start'}).focus();
  await page.keyboard.press('Enter');
  await page.locator('.m4-sky [data-results]').getByText('whitbourne: Jupiter', {exact:false}).waitFor();
  const box=await input.boundingBox();
  if (!box || box.x<0 || box.x+box.width>viewport.width) throw Error('Input clipped');
  await input.fill('2027-01-10T03:30'); await input.press('Tab');
  await page.waitForFunction(() => document.querySelector('.m4-sky [data-local]').textContent.includes('Jan 10, 2027')); 
  await page.screenshot({path:`/tmp/m4-sky-${viewport.width}.png`});
  console.log(JSON.stringify({viewport,keyboard:'pass',midnight:'pass',remoteAttempts:remote.length}));
  await page.close();
}
} finally {await browser.close();}
