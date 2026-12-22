import { test, expect } from "@playwright/test";
for (const width of [320, 375, 1280])
  test(`real cloud panel ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      new URL(r.request().url()).origin === "http://127.0.0.1:49269"
        ? r.continue()
        : r.abort(),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1");
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
    await page.getByLabel("Explorer panel").selectOption("cloud");
    await page
      .getByRole("button", { name: "Select St. John’s", exact: true })
      .click();
    for (const [field, value] of [
      ["cloud_low", "60 %"],
      ["cloud_middle", "50 %"],
      ["cloud_high", "10 %"],
      ["cloud_total", "80 %"],
      ["fog", "Present"],
    ]) {
      await page.locator("[data-cloud-layer]").selectOption(field);
      await expect(page.locator("[data-cloud-status]")).toContainText(value);
    }
    await page.getByRole("button", { name: "Zoom in", exact: true }).click();
    await expect(page.locator("[data-cloud-status]")).toContainText("Present");
    await page.screenshot({ path: test.info().outputPath("fog-zoom.png") });
    await page.locator("[data-cloud-mask]").check();
    await page.locator("[data-cloud-layer]").selectOption("cloud_middle");
    await expect(page.locator("[data-cloud-status]")).toContainText("Unknown");
    await expect(page.locator("[data-cloud-legend]")).toContainText("Unknown");
    await page.locator("[data-cloud-layer]").selectOption("cloud_total");
    await expect(page.locator("[data-cloud-status]")).toContainText("80 %");
    await page.locator("[data-cloud-layer]").selectOption("visibility");
    await expect(page.locator("[data-cloud-status]")).toContainText("km");
    await page.route("**/fields/slice/**", (r) => r.fulfill({ status: 503 }));
    await page.locator("[data-cloud-layer]").selectOption("cloud_low");
    await expect(page.locator("[data-cloud-status]")).toContainText(
      "Data unavailable",
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.getByLabel("Explorer panel").selectOption("");
    await expect(page.locator("[data-cloud-status]")).toHaveCount(0);
    await page.getByLabel("Explorer panel").selectOption("replay");
    await page
      .getByRole("button", { name: "Enter trip mode", exact: true })
      .click();
    await page.getByLabel("Explorer panel").selectOption("cloud");
    await expect(page.locator("[data-cloud-status]")).toContainText(
      "Unavailable in M1 replay",
    );
  });
