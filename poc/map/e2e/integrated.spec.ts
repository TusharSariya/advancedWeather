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
    await expect(page.getByRole('link', { name: 'Explorer ↗' })).toBeVisible();
    await expect(page.locator('#profile-hours')).toHaveCount(0);
    await page.getByRole('link', { name: 'Jupiter example', exact: true }).click();
    await expect(page).toHaveURL(/\/walkthrough/);
    await page.getByRole('link', { name: 'Failure and sharing example' }).click();
    await expect(page).toHaveURL(/\/sharing-example/);
    await page.getByRole('link', { name: 'Forecast map' }).click();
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
