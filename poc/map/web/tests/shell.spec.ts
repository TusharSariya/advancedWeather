import { test, expect } from "@playwright/test";
test.beforeEach(async ({ page }) => {
  await page.route("**/*", (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
});
for (const width of [320, 1440])
  test(`offline shell ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1");
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
    await expect(page.locator("#timeline")).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.getByRole("button", { name: "02 Whitbourne" }).click();
    await expect(page.locator("#readout")).toContainText("47.42° N, 53.55° W");
    await page.getByRole("button", { name: "Zoom in", exact: true }).click();
    await page.getByRole("button", { name: "Fit island" }).click();
    expect(
      await page.evaluate(() => {
        const m = (window as any).basemap.getMap();
        return [m.getBearing(), m.getPitch(), m.getRenderWorldCopies()];
      }),
    ).toEqual([0, 0, false]);
    await page.evaluate(() => (window as any).basemap.fail());
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "unavailable",
    );
    await page.getByRole("button", { name: "Retry map" }).click();
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
    expect(
      await page.evaluate(() => (window as any).basemap.getGeneration()),
    ).toBe(2);
  });
for (const fail of ["renderer", "timeout"])
  test(`failure ${fail}`, async ({ page }) => {
    await page.goto(`/?offline=1&fail=${fail}`);
    await expect(page.locator("#timeline")).toBeVisible();
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "unavailable",
      { timeout: 12000 },
    );
    expect(
      await page.evaluate(
        async () => (await fetch("/test-manifest.json")).status,
      ),
    ).toBe(200);
  });
test("style network failure", async ({ page }) => {
  await page.route("**/test-style.json", (r) => r.abort());
  await page.goto("/?offline=1");
  await expect(page.locator("#app")).toHaveAttribute(
    "data-map-state",
    "unavailable",
  );
  await expect(page.locator("#readout")).toBeVisible();
});
