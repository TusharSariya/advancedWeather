import { test, expect } from "@playwright/test";
for (const width of [320, 375, 1280])
  test(`relief ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      new URL(r.request().url()).hostname === "127.0.0.1"
        ? r.continue()
        : r.abort(),
    );
    await page.route("**/api/**", (r) =>
      r.fulfill({ status: 503, body: "offline" }),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1");
    await page.getByLabel("Explorer panel").selectOption("relief");
    const panel = page.locator(".relief-panel");
    await expect(panel).toContainText("5.71° at 100 m");
    const before = await panel
      .locator("polygon")
      .first()
      .getAttribute("points");
    await page.getByLabel("Camera rotation (°)").focus();
    await page.getByLabel("Camera rotation (°)").press("ArrowRight");
    await page.getByLabel("Visual exaggeration").selectOption("3");
    expect(
      await panel.locator("polygon").first().getAttribute("points"),
    ).not.toBe(before);
    await expect(panel).toContainText("5.71° at 100 m");
    await page.getByLabel("Selected bearing (°)").fill("90");
    await expect(panel).toContainText("5.71° at 100 m");
    await page.getByLabel("Selected bearing (°)").fill("0");
    const faces = await panel.locator("polygon").count();
    await page.getByLabel("Remove elevation strips").check();
    expect(await panel.locator("polygon").count()).toBeLessThan(faces);
    await page.getByLabel("Disable graphics").check();
    await expect(panel.locator("svg")).toBeHidden();
    await expect(panel).toContainText("unknown (no bridging)");
    await page.getByRole("button", { name: "Reset camera" }).click();
    await expect(page.getByLabel("Visual exaggeration")).toHaveValue("1");
    expect(
      await panel.evaluate(
        (el) => el.getBoundingClientRect().right <= innerWidth,
      ),
    ).toBe(true);
    await page.getByLabel("Explorer panel").selectOption("section");
    await page.getByLabel("Instrument height above ground (m)").fill("3");
    await page.getByLabel("Explorer panel").selectOption("relief");
    await expect(panel).toContainText("4.57°");
  });
