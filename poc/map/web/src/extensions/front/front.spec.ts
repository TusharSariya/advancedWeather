import { test, expect } from "@playwright/test";
for (const width of [320, 375, 1280])
  test(`front ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      ["http://127.0.0.1:49297", "http://127.0.0.1:50297"].includes(
        new URL(r.request().url()).origin,
      )
        ? r.continue()
        : r.abort(),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1&lab=1");
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
    await expect(page.locator('option[value="wind"]')).toHaveCount(1);
    await page.getByLabel("Explorer panel").selectOption("front");
    await expect(page.locator(".front")).toContainText("supported");
    await page.getByLabel("Front site").selectOption("st-johns");
    const report = async () =>
      JSON.parse((await page.locator(".front").getAttribute("data-report"))!);
    await expect(page.locator(".front")).toContainText("Difference 50");
    expect((await report()).leading).toEqual([226, 226]);
    await page.getByLabel("Coastal fog").focus();
    await page.keyboard.press("Space");
    await expect(page.locator(".front")).toContainText("fog on");
    expect((await report()).changes).toEqual([]);
    await page.getByLabel("Hold B at frame 6").check();
    await expect(page.locator(".front")).toHaveAttribute(
      "data-report",
      /"heldB":true/,
    );
    await page.locator("#seek").fill("7");
    await expect(page.locator(".front")).toContainText("Frame 7");
    expect((await report()).leading).toEqual([227, 226]);
    expect((await report()).changes.length).toBeGreaterThan(0);
    await page.getByLabel("Drop B for this step").check();
    await expect(page.locator(".front")).toContainText(
      "Difference unavailable",
    );
    let release!: () => void;
    const pending = new Promise<void>((r) => (release = r));
    await page.route("**/fields/slice/A/8/**", async (r) => {
      await pending;
      await r.continue().catch(() => {});
    });
    await page.locator("#seek").fill("8");
    await expect(page.locator(".front")).toContainText("Loading");
    await page
      .getByRole("button", { name: "Reset front", exact: true })
      .click();
    release();
    await expect(page.locator(".front")).not.toContainText("Frame 8");
    await page.getByLabel("Front site").selectOption("Select site");
    await expect(page.locator(".front")).toContainText("supported");
    await expect(page.locator(".front")).not.toHaveAttribute("data-report");
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.goto("http://127.0.0.1:50297/?offline=1&lab=1");
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
    await expect(page.locator('option[value="front"]')).toHaveCount(0);
  });

test("invalid frame and exact cell diff", async () => {
  const { leadingColumn, changes } = await import("./model");
  for (const frame of [-1, 19, NaN, 6.5])
    expect(() => leadingColumn(frame)).toThrow("Unsupported frame");
  const raster = {
    values: new Float32Array(65536),
    validity: new Uint8Array(65536),
  } as any;
  const next = {
    ...raster,
    values: raster.values.slice(),
    validity: raster.validity.slice(),
  };
  next.values[198 * 256 + 234] = 80;
  next.validity[198 * 256 + 234] = 1;
  expect(changes(raster, next, "A")).toEqual([
    { scenario: "A", member: "a", c: 234, r: 198, before: null, after: 80 },
  ]);
});
