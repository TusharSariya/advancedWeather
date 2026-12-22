import { test, expect } from "@playwright/test";
for (const width of [320, 375, 1280])
  test(`comparison offline ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      new URL(r.request().url()).origin === "http://127.0.0.1:49274"
        ? r.continue()
        : r.abort(),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1");
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
    await page.getByLabel("Explorer panel").selectOption("weatherdemo");
    await page.getByLabel("Shared site").selectOption("st-johns");
    await expect(page.locator("[data-side=left]")).toContainText("80");
    await expect(page.locator("[data-side=right]")).toContainText("30");
    await expect(page.locator("[data-difference]")).toContainText(
      "50.0 percentage points",
    );
    await page.getByLabel("Shared site").selectOption("whitbourne");
    await expect(page.locator("[data-side=left]")).toContainText("20");
    await page.getByLabel("Shared field").selectOption("cloud_low");
    await expect(page.locator("[data-side=left]")).not.toContainText(
      "Unavailable",
    );
    await page.getByLabel("Shared field").selectOption("wind_east");
    await expect(page.locator("[data-side=left]")).toContainText("m/s");
    if (width < 900) {
      await page.getByLabel("Map scenario").focus();
      await page.keyboard.press("ArrowDown");
    }
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.route("**/fields/slice/B/**", (r) => r.fulfill({ status: 503 }));
    await page.locator("#seek").fill("7");
    await page.locator("#seek").fill("8");
    await expect(page.locator("[data-side=left]")).not.toContainText(
      "Unavailable",
    );
    await expect(page.locator("[data-side=right]")).toContainText(
      "Unavailable",
    );
    await expect(page.locator("[data-difference]")).toContainText(
      "Difference unavailable",
    );
  });

test("combined weather walkthrough and delayed B", async ({ page }) => {
  await page.route("**/*", (r) =>
    new URL(r.request().url()).origin === "http://127.0.0.1:49274"
      ? r.continue()
      : r.abort(),
  );
  await page.setViewportSize({ width: 1280, height: 1000 });
  await page.goto("/?offline=1");
  await expect(page.locator("#app")).toHaveAttribute("data-map-state", "ready");
  await page.getByLabel("Explorer panel").selectOption("weatherdemo");
  await page.getByLabel("Shared site").selectOption("st-johns");
  await expect(page.locator("[data-difference]")).toContainText("50.0");
  await expect(page.locator("[data-weather-split]")).toBeVisible();
  for (const site of ["st-johns", "whitbourne"]) {
    await page.getByLabel("Shared site").selectOption(site);
    for (const field of ["cloud_low", "fog", "wind_east", "wind_north"]) {
      await page.getByLabel("Shared field").selectOption(field);
      await expect(page.locator("[data-side=left]")).not.toContainText(
        "Unavailable",
      );
      await expect(page.locator("[data-side=right]")).not.toContainText(
        "Unavailable",
      );
    }
  }
  await page.getByRole("button", { name: "Zoom in", exact: true }).click();
  await page.getByLabel("Left scenario").selectOption("B");
  await page.getByLabel("Right scenario").selectOption("A");
  await page.getByLabel("Shared field").selectOption("cloud_total");
  await expect(page.locator("[data-side=left]")).toContainText("B:");
  await expect(page.locator("[data-side=right]")).toContainText("A:");
  await page.getByRole("button", { name: "Inspect time and altitude" }).click();
  await expect(
    page.getByText("Simulated profile ready.", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Zoom out", exact: true }).click();
  await expect(
    page.getByText("Simulated profile ready.", { exact: true }),
  ).toBeVisible();
  await page.getByLabel("Explorer panel").selectOption("wind");
  await expect(page.locator("[data-wind-status]")).toContainText("m/s");
  await page.getByRole("button", { name: "Zoom in", exact: true }).click();
  await expect(page.locator("[data-wind-status]")).toContainText("m/s");
  await page.getByLabel("Explorer panel").selectOption("blend");
  await expect(page.locator("[data-blend-reading=cloud_total]")).toContainText(
    "20 %",
  );
  await page.getByRole("button", { name: "Zoom in", exact: true }).click();
  await expect(page.locator("[data-blend-reading=cloud_total]")).toContainText(
    "20 %",
  );
  await page.getByLabel("Explorer panel").selectOption("weatherdemo");
  await page.route("**/fields/slice/B/7/**", async (r) => {
    await new Promise((resolve) => setTimeout(resolve, 500));
    await r.continue();
  });
  await page.route("**/fields/slice/B/8/**", (r) => r.fulfill({ status: 503 }));
  await page.locator("#seek").fill("7");
  await expect(page.locator("[data-difference]")).toContainText("unavailable");
  await page.locator("#seek").fill("8");
  await expect(page.locator("[data-side=left]")).not.toContainText(
    "Unavailable",
  );
  await expect(page.locator("[data-side=right]")).toContainText("Unavailable");
  await expect(page.locator("[data-difference]")).toContainText("unavailable");
  await page.getByLabel("Explorer panel").selectOption("replay");
  await page
    .getByRole("button", { name: "Enter trip mode", exact: true })
    .click();
  await page.getByLabel("Explorer panel").selectOption("weatherdemo");
  await expect(
    page.getByText("Unavailable in M1 replay", { exact: true }),
  ).toBeVisible();
  await expect(page.locator("[data-side=left]")).toContainText("Unavailable");
});
