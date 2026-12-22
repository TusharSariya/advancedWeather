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

test("phone markers and controls have separate bounds", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 680 });
  await page.goto("/?offline=1");
  await expect(page.locator("#app")).toHaveAttribute("data-map-state", "ready");
  const rects = await page.evaluate(() =>
    Object.fromEntries(
      [
        ".marker-st-johns",
        ".marker-whitbourne",
        ".sites",
        "#readout",
        "#timeline",
        "footer",
        ".map-status",
        ".map-tools",
      ].map((s) => {
        const r = document.querySelector(s)!.getBoundingClientRect();
        return [
          s,
          { left: r.left, right: r.right, top: r.top, bottom: r.bottom },
        ];
      }),
    ),
  );
  const overlap = (a: any, b: any) =>
    a.left < b.right &&
    a.right > b.left &&
    a.top < b.bottom &&
    a.bottom > b.top;
  for (const marker of [".marker-st-johns", ".marker-whitbourne"]) {
    expect(rects[marker].top).toBeGreaterThan(130);
    expect(overlap(rects[marker], rects[".map-tools"])).toBe(false);
    expect(rects[marker].bottom).toBeLessThan(rects[".sites"].top);
    expect(rects[marker].left).toBeGreaterThanOrEqual(0);
    expect(rects[marker].right).toBeLessThanOrEqual(320);
  }
  expect(overlap(rects[".marker-st-johns"], rects[".marker-whitbourne"])).toBe(
    false,
  );
  const panels = [".sites", "#readout", "#timeline", "footer", ".map-status"];
  for (let i = 0; i < panels.length; i++)
    for (let j = i + 1; j < panels.length; j++)
      expect(overlap(rects[panels[i]], rects[panels[j]])).toBe(false);
  await page.getByRole("button", { name: "02 Whitbourne" }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});

test("short desktop fit has finite camera and positive drawable area", async ({
  page,
}) => {
  await page.setViewportSize({ width: 900, height: 320 });
  await page.goto("/?offline=1");
  await expect(page.locator("#app")).toHaveAttribute("data-map-state", "ready");
  await page.getByRole("button", { name: "Fit island" }).click();
  expect(
    await page.evaluate(() => {
      const m = (window as any).basemap.getMap();
      const p = m.getPadding();
      return (
        Number.isFinite(m.getZoom()) &&
        m.getContainer().clientHeight - p.top - p.bottom > 0
      );
    }),
  ).toBe(true);
});
