import { test, expect } from '@playwright/test';
import { createTargetAdapter, filterTargets } from './catalogue';
const selection = { scene:'s', scenario:'s', source:'s', site:'st-johns', target:'sirius-demo', cutoff:'2027-01-10T00:00:00Z', validUTC:'2027-01-10T01:30:00Z', frameStatus:'ready', generation:1 };
test('computed Jupiter retains validated provenance', async () => {
  const record = { site:'st-johns', target:'jupiter', validUTC:selection.validUTC, azimuthDeg:90, altitudeDeg:30, convention:'true-north-clockwise;topocentric;AIRLESS', evidence:'computed', cadenceSeconds:1800, assumedElevationM:50, attribution:'NASA/JPL Horizons', sourceVersion:'test double', model:'test double', releaseUTC:null, availableUTC:null, receivedUTC:'2026-01-01T00:00:00Z' };
  const adapter = createTargetAdapter((async () => new Response(JSON.stringify({status:'ready',reason:null,record}))) as typeof fetch);
  const r = await adapter.load({...selection,target:'jupiter'},new AbortController().signal);
  expect(r.data.record).toEqual(record);
});
test('adapter preserves selection and separates synthetic and computed', async () => {
  let calls = 0;
  const adapter = createTargetAdapter((async () => { calls++; throw Error('offline'); }) as typeof fetch);
  for (const target of ['saturn-demo','sirius-demo','m31-demo','jupiter-demo']) {
    const s = { ...selection, target };
    const r = await adapter.load(s, new AbortController().signal);
    expect(r.selection).toEqual(s); expect(r.data.record?.target).toBe(target);
    expect(r.data.record?.evidence).toBe('simulated');
  }
  for (const patch of [{ site:'unsupported' }, { validUTC:'2027-01-10T01:15:00Z' }, { target:'unknown' }, {validUTC:null}]) {
    const r = await adapter.load({...selection,...patch}, new AbortController().signal);
    expect(r.data.status).toBe('unavailable'); expect(r.data.record).toBeNull();
  }
  expect(calls).toBe(0);
  await expect(adapter.load({...selection,target:'jupiter'}, new AbortController().signal)).rejects.toThrow('offline');
  expect(calls).toBe(1); expect(filterTargets('Jupiter','all')).toHaveLength(2);
});
for (const width of [320,375,1280]) test(`real application keyboard catalogue ${width}`, async ({page}) => {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.setViewportSize({width,height:900});
  await page.goto('/?offline=1');
  await page.getByRole('combobox',{name:'Explorer panel'}).selectOption('targets');
  const search = page.getByRole('searchbox',{name:'Search name or ID'});
  await search.fill('Jupiter');
  await expect(page.locator('[data-target]')).toHaveCount(2);
  await search.fill('no-match'); await expect(page.locator('.targets-results')).toContainText('No matching');
  await search.fill('');
  const before = await page.locator('.targets-time').innerText();
  for (const target of ['jupiter','saturn-demo','sirius-demo','m31-demo','jupiter-demo']) {
    const button = page.locator(`[data-target="${target}"]`);
    await button.focus(); await page.keyboard.press('Enter');
    await expect(button).toBeFocused();
    await expect(page.locator(`[data-target="${target}"]`)).toHaveAttribute('aria-pressed','true');
    expect((await page.locator('.targets-time').innerText()).split(' · Target:')[0]).toBe(before.split(' · Target:')[0]);
    await expect(page.locator('.targets-info')).toContainText('No coordinates');
    await expect(page.locator('.targets-info')).toContainText(target === 'jupiter' ? 'computed' : 'simulated');
  }
  await page.getByLabel('Object class').selectOption('star');
  await expect(page.locator('[data-target]')).toHaveCount(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByRole('combobox',{name:'Explorer panel'}).selectOption('');
  await expect(page.locator('.targets-panel')).toHaveCount(0);
});
