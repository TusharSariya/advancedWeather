import { test, expect } from "@playwright/test";
for (const width of [320, 375, 1280])
  test(`offline composition ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      new URL(r.request().url()).origin === "http://127.0.0.1:49273"
        ? r.continue()
        : r.abort(),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1");
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
    await page.getByLabel("Explorer panel").selectOption("blend");
    await page
      .getByRole("button", { name: "Select St. John’s", exact: true })
      .click();
    await expect(
      page.locator("[data-blend-reading=cloud_total]"),
    ).toContainText("80 %");
    await expect(page.locator("[data-blend-reading=fog]")).toContainText(
      "Present",
    );
    await expect(page.locator("[data-blend-reading=wind]")).toContainText(
      "m/s",
    );
    await page.getByLabel("Total cloud opacity").fill("0");
    await expect(
      page.locator("[data-blend-reading=cloud_total]"),
    ).toContainText("80 % · Hidden (0%)");
    for (const name of ["Total cloud", "Fog", "Wind speed"])
      await page.getByLabel(`Show ${name}`, { exact: true }).uncheck();
    await expect(page.locator("[data-blend-reading=fog]")).toContainText(
      "Hidden (off)",
    );
    await page.getByRole("button", { name: "Reset blend" }).click();
    await expect(
      page.locator("[data-blend-reading=cloud_total]"),
    ).toContainText("Visible (50%)");
    await page.getByLabel("Total cloud opacity").focus();
    await page.keyboard.press("ArrowRight");
    await expect(page.getByLabel("Total cloud opacity")).toHaveValue("51");
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.locator("#seek").fill("7");
    await page.locator("#seek").fill("8");
    await expect(page.locator("[data-blend-status]")).toContainText("02:00:00");
    await expect(
      page.locator("[data-blend-reading=cloud_total]"),
    ).not.toContainText("Loading");
    await page.locator("#seek").fill("6");
    await expect(
      page.locator("[data-blend-reading=cloud_total]"),
    ).toContainText("80 %");
    await page.screenshot({ path: test.info().outputPath("blend.png") });
    await page.getByLabel("Explorer panel").selectOption("");
    await page.route("**/fields/slice/**/fog?*", (r) =>
      r.fulfill({ status: 503 }),
    );
    await page.getByLabel("Explorer panel").selectOption("blend");
    await expect(page.locator("[data-blend-reading=fog]")).toContainText(
      "Missing slice",
    );
    await expect(
      page.locator("[data-blend-reading=cloud_total]"),
    ).toContainText("80 %");
    await page.getByLabel("Explorer panel").selectOption("replay");
    await page
      .getByRole("button", { name: "Enter trip mode", exact: true })
      .click();
    await page.getByLabel("Explorer panel").selectOption("blend");
    await expect(
      page.locator("[data-blend-reading=cloud_total]"),
    ).toContainText("Unavailable in M1 replay");
  });
