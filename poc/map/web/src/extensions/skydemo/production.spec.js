import { test, expect } from '@playwright/test';
for (const width of [320, 375, 1280]) test(`integrated sky ${width}`, async ({ page }) => {
  await page.setViewportSize({ width, height: 900 });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto('/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('skydemo');
  const view = page.locator('.skydemo');
  await page.getByLabel('Sky demonstration site').selectOption('st-johns');
  await expect(view).toContainText('95.842'); await expect(view).toContainText('24.141');
  await expect(view).toContainText('95.137'); await expect(view).toContainText('23.589');
  await page.getByLabel('Sky demonstration site').selectOption('whitbourne');
  await expect(page.locator('#seek')).toHaveValue('6');
  await expect(view).toContainText('Simulated Sun/Moon');
  await expect(page.getByRole('button', { name: /^Rise/ })).toContainText('2027-01-09');
  await expect(page.getByRole('button', { name: /^Set ·/ })).toContainText('2027-01-10');
  for (const [name, frame] of [[/^Rise/, '2'], [/^Meridian/, '10']]) {
    await page.getByRole('button', { name }).focus(); await page.keyboard.press('Enter');
    await expect(page.locator('#seek')).toHaveValue(frame);
  }
  await page.getByRole('button', { name: /^Set ·/ }).focus(); await page.keyboard.press('Enter');
  await expect(page.locator('#seek')).toHaveValue('16');
  await expect(view).toContainText('00:30:00');
  for (const site of ['st-johns', 'whitbourne']) {
    const response = await page.request.get(`/api/extensions/v1/track/sample?site=${site}&validUTC=2027-01-10T04:00:00Z`);
    const { record } = await response.json();
    await expect(view).toContainText(record.azimuthDeg.toFixed(3));
    await expect(view).toContainText(record.altitudeDeg.toFixed(3));
  }
  await page.getByLabel('Event evidence example').selectOption('missing');
  await expect(view).toContainText('missing crossing bracket');
  await expect(page.getByRole('button', { name: /^Rise/ })).toBeDisabled();
  await page.getByLabel('Event evidence example').selectOption('outside');
  await expect(page.getByRole('button', { name: /^Meridian/ })).toBeDisabled();
  await expect(view).toContainText('Outside window');
  await page.getByLabel('Sky demonstration target').selectOption('sirius-demo');
  await expect(view).toContainText('Simulated: Invented');
  await page.getByLabel('Sky demonstration target').selectOption('jupiter');
  await page.route('**/api/extensions/v1/track/sample?*', async route => {
    const url = new URL(route.request().url());
    if (Date.parse(url.searchParams.get('validUTC')) === Date.parse('2027-01-10T01:30:00Z'))
      await route.fulfill({ json: { status: 'unavailable', reason: 'Withheld sample fixture', record: null } });
    else await route.continue();
  });
  await page.locator('#seek').fill('6'); await page.locator('#seek').dispatchEvent('input');
  await expect(view.locator('.dome-marker')).toHaveCount(0);
  await expect(view).toContainText('No exact sample');
  const path = await view.locator('.dome-track').getAttribute('d');
  expect((path.match(/M/g) ?? []).length).toBe(2);
  await page.locator('#seek').fill('15'); await page.locator('#seek').dispatchEvent('input');
  await expect(view).toContainText('Sun/Moon unavailable');
  expect(await view.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
});
