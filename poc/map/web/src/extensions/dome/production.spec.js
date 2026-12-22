import { test, expect } from '@playwright/test';
for (const width of [320, 375, 1280]) test(`production API dome ${width}`, async ({ page }) => {
  await page.setViewportSize({ width, height: 900 });
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.goto('/?offline=1');
  await page.getByLabel('Explorer panel').selectOption('dome');
  const selector = page.getByLabel('Dome trajectory site');
  await expect(selector).toBeVisible();
  await expect(page.locator('.dome')).toContainText('Choose a supported site');
  await selector.selectOption('st-johns');
  await expect(selector).toHaveValue('st-johns');
  await expect(page.locator('.dome-marker')).toHaveCount(2);
  await expect(page.locator('.dome')).toContainText('2027-01-10T01:30:00Z');
  for (const site of ['st-johns', 'whitbourne']) {
    const response = await page.request.get(`/api/extensions/v1/track/sample?site=${site}&validUTC=2027-01-10T01:30:00Z`);
    const { record } = await response.json();
    const mark = page.locator(`.dome-marker[data-site="${site}"]`);
    expect(Number(await mark.getAttribute('cx'))).toBeCloseTo(170 + 140*(90-record.altitudeDeg)/90*Math.sin(record.azimuthDeg*Math.PI/180), 8);
    expect(Number(await mark.getAttribute('cy'))).toBeCloseTo(170 - 140*(90-record.altitudeDeg)/90*Math.cos(record.azimuthDeg*Math.PI/180), 8);
    expect(await mark.evaluate(el => getComputedStyle(el).fill)).toBe('none');
  }
  await page.getByRole('button', { name: 'whitbourne', exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(selector).toHaveValue('whitbourne');
  await page.locator('#seek').fill('5');
  await page.locator('#seek').dispatchEvent('input');
  await expect(page.locator('.dome-marker')).toHaveCount(0);
  await expect(page.locator('.dome')).toContainText('No exact sample');
  await selector.selectOption('whitbourne');
  await expect(selector).toHaveValue('whitbourne');
  expect(await page.locator('.dome').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
});
