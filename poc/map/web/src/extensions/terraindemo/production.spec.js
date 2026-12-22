import { test, expect } from "@playwright/test";
import { rolldown } from "rolldown";
let terrainEvidence;
test.beforeAll(async () => {
  const bundle = await rolldown({
    input: new URL("./model.ts", import.meta.url).pathname,
  });
  const { output } = await bundle.generate({ format: "esm" });
  ({ terrainEvidence } = await import(
    "data:text/javascript;base64," +
      Buffer.from(output[0].code).toString("base64")
  ));
  await bundle.close();
});
import comparison from "../../../../../../docs/experiments/21-horizon-mask/coarse-comparison.json" with { type: "json" };
test("all 22 retained comparisons and conservative gaps", () => {
  expect(comparison.rows).toHaveLength(22);
  for (const r of comparison.rows) {
    const site = r.site === "stjohns" ? "st-johns" : r.site;
    const e = terrainEvidence(site, r.utc);
    expect(e.margin).toBeCloseTo(r.centre_margin_deg, 8);
    expect(e.pair.left.bearing).toBe(r.bracket_left_deg);
    expect(e.pair.right.bearing).toBe(r.bracket_right_deg);
    expect(e.actualClearance).toBe("unknown");
    expect(e.heightCompatibility).toBe("unverified");
    expect(terrainEvidence(site, r.utc, 3).margin).toBe(e.margin);
  }
  const utc = "2027-01-10T01:30:00Z";
  for (const site of ["st-johns", "whitbourne"]) {
    expect(terrainEvidence(site, utc, 1, true).margin).toBeNull();
    expect(terrainEvidence(site, utc, 1, true).section.status).toBe("unknown");
    expect(terrainEvidence(site, utc, 1).section.highest.angleDeg).toBeCloseTo(
      5.710593,
      5,
    );
    expect(terrainEvidence(site, utc, 3).section.highest.angleDeg).toBeCloseTo(
      4.573921,
      5,
    );
    expect(terrainEvidence(site, "2027-01-10T01:45:00Z").margin).toBeNull();
  }
  expect(terrainEvidence("other", utc).margin).toBeNull();
  expect(terrainEvidence("st-johns", null).margin).toBeNull();
  expect(
    terrainEvidence("st-johns", utc, 1, false, [], "other").margin,
  ).toBeNull();
});
for (const width of [320, 375, 1280])
  test(`production terrain ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.route("**/*", (route) =>
      new URL(route.request().url()).hostname === "127.0.0.1"
        ? route.continue()
        : route.abort(),
    );
    await page.goto("/?offline=1");
    await page.getByLabel("Explorer panel").selectOption("terraindemo");
    const view = page.locator(".terraindemo");
    for (const site of ["st-johns", "whitbourne"]) {
      await page.getByLabel("Terrain site", { exact: true }).selectOption(site);
      await expect(view.locator("[data-output]")).toContainText(
        site === "st-johns" ? "95.842" : "95.137",
      );
      await expect(view.locator("[data-synthetic]")).toContainText("5.711");
      const h = page.getByLabel("Synthetic instrument height");
      await h.focus();
      await page.keyboard.press("ArrowUp");
      await page.keyboard.press("ArrowUp");
      await h.blur();
      await expect(view.locator("[data-synthetic]")).toContainText("4.574");
      expect(await view.locator("[data-mesh] polyline").count()).toBe(2);
      expect(await view.locator("[data-section] polyline").count()).toBe(1);
      await page.getByLabel("Hide east sector").focus();
      await page.keyboard.press("Space");
      await expect(view.locator("[data-output]")).toContainText(
        "margin unknown",
      );
      await expect(view.locator("[data-synthetic]")).toContainText(
        "Actual clearance unknown",
      );
      await page.getByLabel("Hide east sector").uncheck();
      await h.fill("1");
      await h.blur();
      await page.getByLabel("Directional glare", { exact: true }).uncheck();
      await expect(view.locator("[data-output]")).not.toContainText(
        "glare warning",
      );
    }
    await page.locator("#seek").fill("7");
    await page.locator("#seek").dispatchEvent("input");
    await expect(view.locator("[data-output]")).toContainText("margin unknown");
    await expect(view.locator(".dome-marker")).toHaveCount(0);
    await page.route("**/api/extensions/v1/track/sample?*", async (route) => {
      const url = new URL(route.request().url());
      if (
        Date.parse(url.searchParams.get("validUTC")) ===
        Date.parse("2027-01-10T01:30:00Z")
      )
        await route.fulfill({
          json: {
            status: "unavailable",
            reason: "Withheld sample",
            record: null,
          },
        });
      else await route.continue();
    });
    await page.locator("#seek").fill("6");
    await page.locator("#seek").dispatchEvent("input");
    await expect(view.locator("[data-output]")).toContainText("margin unknown");
    await expect(view.locator(".dome-marker")).toHaveCount(0);
    await expect
      .poll(
        async () =>
          (
            (await view.locator("[data-trajectory]").getAttribute("d")).match(
              /M/g,
            ) || []
          ).length,
      )
      .toBe(2);
    expect(await view.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
      true,
    );
  });
