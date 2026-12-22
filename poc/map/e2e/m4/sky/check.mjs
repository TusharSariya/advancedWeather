import { chromium } from '../../../web/node_modules/playwright-core/index.mjs';
const base=process.env.BASE_URL || "http://127.0.0.1:49469";
const browser = await chromium.launch({headless:true, channel:"chrome", args:["--enable-unsafe-swiftshader"]});
try {
for (const viewport of [{width:1280,height:900},{width:320,height:812}]) {
  const page = await browser.newPage({viewport});
  page.setDefaultTimeout(7000);
  const remote=[];
  await page.route('**/*', route => {
    if (!route.request().url().startsWith(base+'/')) {remote.push(route.request().url()); return route.abort();}
    return route.continue();
  });
  await page.goto(base+'/?offline=1&forecast=1');
  const nav=page.getByLabel('Explorer panel');
  await nav.selectOption('m4-sky');
  await page.locator('.m4-sky [data-results]').getByText('st-johns: Jupiter', {exact:false}).waitFor();
  const input=page.getByLabel('Date and time (UTC)');
  const summary=page.locator('.m4-sky summary');
  const before=await page.locator('.m4-sky [data-plot]').innerHTML();
  const instant=await input.inputValue();
  await summary.press('Enter');
  await page.getByText('Independent IERS precision is unknown.',{exact:false}).waitFor();
  if(await input.inputValue()!==instant || await page.locator('.m4-sky [data-plot]').innerHTML()!==before)throw Error('Disclosure changed geometry');
  await summary.press('Enter');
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
  await page.locator('.m4-sky [data-target]').selectOption('moon');
  await page.locator('.m4-sky [data-results]').getByText('st-johns: Unavailable',{exact:false}).waitFor();
  await summary.press('Enter');
  if(await page.locator('.m4-sky [data-plot] svg').count())throw Error('Unsupported target acquired a plot');
  if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('Overflow');
  await input.fill('2026-12-23T01:00'); await input.press('Tab');
  await page.locator('.m4-sky [data-results]').getByText('st-johns: Moon azimuth 133.273', {exact:false}).waitFor();
  await page.locator('.m4-sky [data-target]').selectOption('sun');
  await page.locator('.m4-sky [data-results]').getByText('st-johns: Sun azimuth 295.794', {exact:false}).waitFor();
  const cy=Number(await page.locator('.m4-sky circle').getAttribute('cy'));
  if(cy<95||cy>165)throw Error('Negative altitude clipped');
  if(remote.length)throw Error('External requests');
  await page.screenshot({path:`/tmp/m4-sky-${viewport.width}.png`});
  console.log(JSON.stringify({viewport,keyboard:'pass',midnight:'pass',remoteAttempts:remote.length}));
  await page.close();
}
} finally {await browser.close();}
