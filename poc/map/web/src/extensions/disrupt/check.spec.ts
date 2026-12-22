import { test, expect } from "@playwright/test";
for (const width of [320, 375, 1280])
  test(`independent overrides ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      new URL(r.request().url()).hostname === "127.0.0.1"
        ? r.continue()
        : r.abort(),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1&lab=1");
    const explorer = page.getByRole("combobox", { name: "Explorer panel" });
    await explorer.selectOption("disrupt");
    const root = page.locator(".disrupt"),
      now = root.locator("[data-option=leave-now]");
    await expect(now).toContainText("20 → 20");
    await root.getByRole("checkbox").focus();
    await page.keyboard.press("Space");
    await expect(now).toContainText("20 → 5");
    await root.getByRole("button").focus();
    await page.keyboard.press("Enter");
    await root.getByRole("combobox").focus();
    await root.getByRole("combobox").selectOption("blocked");
    await expect(now).toContainText("20 → 0");
    await root.getByRole("checkbox").focus();
    await page.keyboard.press("Space");
    await expect(now).toContainText("20 → 0");
    await root.getByRole("combobox").focus();
    await root.getByRole("combobox").selectOption("unknown");
    await expect(now).toContainText("20 → Unknown");
    await expect(root.locator("[data-option=home]")).toContainText("20 → 20");
    await root.getByRole("button").focus();
    await page.keyboard.press("Enter");
    await expect(now).toContainText("20 → 20");
    expect(await root.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(
      true,
    );
    await explorer.selectOption("tripdemo");
    await expect(root).toHaveCount(0);
    await explorer.selectOption("disrupt");
    await expect(now).toContainText("20 → 20");
    await page.route("**/api/extensions/v1/replay?*", (r) =>
      r.fulfill({ json: { version: 9 } }),
    );
    await explorer.selectOption("tripdemo");
    await explorer.selectOption("disrupt");
    await expect(root.getByRole("status")).toContainText("unavailable");
    await expect(root.locator("article")).toHaveCount(0);
    await page.goto("/?offline=1");
    await expect(page.locator("option[value=disrupt]")).toHaveCount(0);
  });
