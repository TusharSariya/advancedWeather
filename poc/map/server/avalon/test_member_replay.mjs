import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {chromium, devices} = await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE));
const base = process.env.AVALON_TEST_URL ?? 'http://127.0.0.1:49701';
const browser = await chromium.launch({channel:'chrome', headless:true});
try {
 for (const [name, options] of [['desktop',{viewport:{width:1280,height:850}}],
  ['phone',devices['iPhone 13']]]) {
  const context = await browser.newContext({...options, geolocation:{latitude:47.601,longitude:-52.701},
   permissions:['geolocation'],serviceWorkers:'block'});
  const requests = [], errors = [], external = [];
  await context.route('**/*', route => {
   const url = new URL(route.request().url());
   if (url.origin !== base) {
    external.push(url.origin);
    return route.abort();
   }
   requests.push([url.pathname, route.request().postDataJSON()]);
   return route.continue();
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(base+'/avalon?replay=members');
  const chooser = page.getByLabel('Retained snapshot');
  const member = page.getByLabel('WeatherNext member');
  const pin = page.getByRole('button',{name:'Pin snapshot'});
  const slider = page.getByRole('slider',{name:'Member forecast time'});
  const clock = page.locator('#member-clock');
  const table = page.getByRole('table',{name:'Paired native point profiles'});
  const original = 'Original retained block';
  await chooser.locator('option').filter({hasText:original}).waitFor({state:'attached'});
  await chooser.selectOption(await chooser.locator('option').filter({hasText:original}).getAttribute('value'));
  const pending = page.waitForResponse(response=>response.url().endsWith('/members/profile'));
  await pin.focus();
  await page.keyboard.press('Enter');
  const initial = await (await pending).json();
  await table.waitFor();
  assert.equal(initial.frames.length,4);
  for (const [offset,time] of [[1,'21:30'],[2,'22:30'],[3,'23:30']]) {
   if (offset!==1) {
    await slider.focus();
    await page.keyboard.press('ArrowRight');
   }
   assert((await clock.textContent()).includes(time),'Incorrect local hour');
   assert.equal(await member.inputValue(),'63');
   const row = table.getByRole('row').nth(offset+1);
   const entries = row.getByRole('cell');
   for (const site of [0,1]) {
    const value = initial.frames[offset].samples[site].value;
    assert(value===Number((await entries.nth(site+1).textContent()).split(' ')[0]),
     'Rendered native value differs from profile');
    const marker = page.locator('#pins .pin').nth(site);
    const markerValue = Number((await marker.locator('b').textContent()).split(' ')[0]);
    assert(Math.abs(markerValue-value)<0.000001,'Marker value differs from profile');
   }
  }
  await page.getByRole('button',{name:'Use my location'}).click();
  await page.getByRole('button',{name:'Locate once'}).click();
  await page.locator('#custom-pin').waitFor();
  assert((await page.locator('#custom-pin b').textContent()).endsWith('fraction'));
  assert.equal(requests.filter(([path])=>path==='/avalon/members/profile').length,1);
  await slider.focus();
  await page.keyboard.press('Home');
  assert((await clock.textContent()).includes('20:30'));
  assert((await table.getByRole('row').nth(1).textContent()).includes('summaries excluded'));
  await page.locator('#reset-point').click();
  if (name==='phone') {
   await page.getByRole('button',{name:'December 22 at 21:30'}).tap();
   assert((await clock.textContent()).includes('21:30'));
  }
  // Inject one rendering-only outage into a copy. The real cache stays read-only.
  const simulated = structuredClone(initial);
  simulated.frames[2].samples[1] = {cellId:4949464,value:null,masked:true,reason:'native_mask'};
  await page.route('**/avalon/members/profile',route=>route.fulfill({json:simulated}));
  await pin.click();
  await table.waitFor();
  await slider.focus();
  await page.keyboard.press('ArrowRight');
  assert((await table.getByRole('row').nth(3).getByRole('cell').nth(2).textContent()).includes('Native cell masked'));
  assert.equal(await page.locator('#pins .pin').nth(1).locator('b').textContent(),'—');
  assert((await page.locator('#pins .pin').nth(0).locator('b').textContent()).endsWith('fraction'));
  await page.unroute('**/avalon/members/profile');
  const expanded = chooser.locator('option').filter({hasText:'360 leads'});
  await chooser.selectOption(await expanded.getAttribute('value'));
  assert.equal(await table.isVisible(),false);
  const expandedPending = page.waitForResponse(response=>response.url().endsWith('/members/profile'));
  await pin.click();
  const full = await (await expandedPending).json();
  await table.waitFor();
  assert.equal(full.frames.length,360);
  assert.equal(full.frames.filter(frame=>frame.samples.every(sample=>!sample.masked)).length,360);
  const fieldControl = page.getByLabel('WeatherNext field');
  const compareExpandedFrame = async (profile, offset) => {
   const frame = profile.frames[offset];
   const local = new Intl.DateTimeFormat('en-CA', {timeZone:'America/St_Johns', month:'short',
    day:'numeric', hour:'2-digit', minute:'2-digit', timeZoneName:'shortOffset', hour12:false})
    .format(new Date(frame.valid));
   assert(await clock.textContent()===local+' · '+frame.valid,'Expanded clock mismatch');
   const row = table.getByRole('row').filter({has:page.locator('[data-replay-hour="'+offset+'"]')});
   const formatter = new Intl.NumberFormat('en-CA',{maximumSignificantDigits:6});
   const unit = profile.units==='1' ? 'fraction' : profile.units;
   for (const [site,sample] of frame.samples.entries()) {
    const cell = row.getByRole('cell').nth(site+1);
    assert(await cell.evaluate(element=>element.firstChild.textContent)===sample.value+' '+unit,
     'Expanded profile differs from the verified API value or units');
    assert(await cell.locator('small').textContent()==='Unmasked','Expanded profile mask mismatch');
    const pinValue = page.locator('#pins .pin').nth(site).locator('b');
    assert(await pinValue.textContent()===formatter.format(sample.value)+' '+unit,
     'Expanded marker differs from the verified API value or units');
   }
  };
  await slider.press('Home');
  for (let hour=0; hour<23; hour++) await slider.press('ArrowRight');
  await compareExpandedFrame(full,23);
  await slider.press('ArrowRight');
  await compareExpandedFrame(full,24);
  await slider.press('End');
  await compareExpandedFrame(full,359);
  assert.equal(await member.inputValue(),'63');

  const fields = await fieldControl.locator('option').evaluateAll(options=>options.map(o=>o.value));
  assert.equal(fields.length,8);
  for (const field of fields.slice(1)) {
   const fieldPending = page.waitForResponse(response=>response.url().endsWith('/members/profile'));
   await fieldControl.selectOption(field);
   const profile = await (await fieldPending).json();
   await table.waitFor();
   assert.equal(profile.field,field);
   await compareExpandedFrame(profile,359);
  }
  await page.getByLabel('Reading').selectOption('mean');
  await page.waitForFunction(()=>document.querySelector('#member-replay-summary').textContent.includes('Local mean'));
  assert.equal(await member.inputValue(),'63');
  const memberRequests=requests.filter(([path])=>path==='/avalon/members/profile');
  for (const [,data] of memberRequests) {
   assert.deepEqual(data.cellIds,[4956673,4949464]);
   assert.equal(Object.keys(data).length,10);
  }
  assert(requests.every(([path])=>!['/profile','/frame','/timeline','/geometry'].some(p=>path===p)));
  assert.equal(errors.length,0,errors.join('\n'));
  assert.equal(external.length,0);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  console.log(name+': original three-hour profile, summary-only and simulated gaps, local GPS selection, and expanded 360 leads passed');
  await context.close();
 }
} finally {
 await browser.close();
}
