import { test, expect } from "../web/node_modules/@playwright/test/index.mjs";
for (const width of [390, 1366]) {
  test(`integrated offline navigation at ${width}px`, async ({ page, context, baseURL }) => {
    await page.setViewportSize({ width, height: 900 });
    const outside: string[] = [];
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== new URL(baseURL!).origin) {
        outside.push(url.origin);
        return route.abort();
      }
      return route.continue();
    });
    await page.goto('/avalon');
    await page.locator('.avalon-more summary').click();
    await expect(page.getByRole('link', { name: 'Explorer ↗' })).toBeVisible();
    await expect(page.locator('#profile-hours')).toHaveCount(0);
    await page.getByRole('link', { name: 'Jupiter example', exact: true }).click();
    await expect(page).toHaveURL(/\/walkthrough/);
    await page.getByRole('link', { name: 'Failure and sharing example' }).click();
    await expect(page).toHaveURL(/\/sharing-example/);
    await page.getByRole('link', { name: 'Forecast map' }).click();
    await page.locator('.avalon-more summary').click();
    // The explorer link opens a separate tab and shares the same app origin.
    const opened = page.waitForEvent('popup');
    await page.getByRole('link', { name: 'Explorer ↗' }).click();
    const explorer = await opened;
    await explorer.waitForLoadState();
    await expect(explorer).toHaveURL(/\/explorer\?offline=1/);
    await explorer.getByRole('link', { name: 'Forecast map' }).click();
    await expect(explorer).toHaveURL(/\/avalon/);
    expect(outside).toEqual([]);
  });
}

for (const width of [390, 1366]) {
  test(`neutral scrubber preserves controls and graphs at ${width}px`, async ({ page, context, baseURL }) => {
    await page.setViewportSize({ width, height: 900 });
    await context.route('**/*', route => new URL(route.request().url()).origin === new URL(baseURL!).origin ? route.continue() : route.abort());
    const times = Array.from({length: 49}, (_, i) => new Date(Date.UTC(2026, 11, 23, i)).toISOString().replace('.000Z', 'Z'));
    await page.route('**/timeline', route => route.fulfill({json: {start: times[0], end: times[48], anchor: times[0], records: []}}));
    await page.route('**/frame?**', route => route.fulfill({json: {why: 'Synthetic navigation test'}}));
    await page.route('**/profile?**', route => {
      const params = new URL(route.request().url()).searchParams;
      return route.fulfill({json: {model: params.get('model'), field: params.get('field'), expires: Date.now()/1000+3600, frames: times.map((valid, i) => ({valid, values: [50+i, 60+i]}))}});
    });
    await page.goto('/avalon');
    const slider = page.getByRole('slider', {name: 'Forecast time', exact: true});
    await expect(slider).toBeVisible();
    await expect(page.locator('.profile-bands, .profile-ticks i')).toHaveCount(0);
    expect(await page.locator('.profile-ticks').evaluate(el => {
      const rail = getComputedStyle(el, '::before');
      return {height: rail.height, color: rail.backgroundColor};
    })).toEqual({height: '3px', color: 'rgb(140, 147, 153)'});
    expect((await slider.boundingBox())!.height).toBeGreaterThanOrEqual(28);
    await page.getByRole('button',{name:'Expand forecast graphs',exact:true}).click();
    await expect(page.locator('.profile-dates span').first()).toBeVisible();
    await expect(page.locator('.profile-lines polyline').first()).toBeVisible();
    await slider.focus();
    await page.keyboard.press('Home');
    await expect(slider).toHaveValue('0');
    await page.keyboard.press('ArrowRight');
    await expect(slider).toHaveValue('1');
    await page.keyboard.press('PageUp');
    await expect(slider).toHaveValue('25');
    await page.keyboard.press('End');
    await expect(slider).toHaveValue('48');
    const rect = (await slider.boundingBox())!;
    await page.mouse.click(rect.x + rect.width/2, rect.y + rect.height/2);
    await expect(slider).not.toHaveValue('48');
    await expect(page.locator('.profile-lines polyline').first()).toBeVisible();
  });
}
