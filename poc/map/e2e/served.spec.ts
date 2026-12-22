import { test, expect } from "../web/node_modules/@playwright/test/index.mjs";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
test.beforeEach(async ({ page }) => {
  await page.route("**/*", (route) =>
    new URL(route.request().url()).origin === "http://127.0.0.1:48320"
      ? route.continue()
      : route.abort(),
  );
});
test("canonical manifest and every generated frame through actual API", async ({
  request,
}) => {
  const response = await request.get("/api/v1/scenes/newfoundland-evening");
  const manifest = await response.json();
  expect(manifest).toEqual(
    JSON.parse(readFileSync("poc/map/scene/output/manifest.json", "utf8")),
  );
  for (const frame of manifest.frames) {
    const response = await request.get(frame.url);
    expect(response.status()).toBe(200);
    expect(
      createHash("sha256")
        .update(await response.body())
        .digest("hex"),
    ).toBe(frame.sha256);
  }
});
for (const width of [320, 375, 1280])
  test(`served composition ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1");
    await expect(page.locator("#readings")).toContainText("Cloud 80%");
    await expect(page.locator("#readings")).toContainText("Cloud 20%");
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
    const slider = page.getByRole("slider", { name: "Scene time" });
    await slider.focus();
    await page.keyboard.press("End");
    await expect(slider).toHaveAttribute("aria-valuetext", /01:00 NST/);
    await slider.fill("6");
    await expect(page.locator("#readings")).toContainText("Cloud 80%");
    await page.getByRole("button", { name: "Layers & opacity" }).click();
    for (const label of ["Cloud fraction", "Fog flag"])
      await page.getByLabel(label, { exact: true }).uncheck();
    for (const label of ["Cloud fraction", "Fog flag"])
      await page.getByLabel(label, { exact: true }).check();
    await page.keyboard.press("Escape");
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  });
test("basemap unavailable at startup, seek and recover", async ({ page }) => {
  await page.route("**/test-style.json", (r) => r.abort());
  await page.goto("/?offline=1");
  await expect(page.locator("#app")).toHaveAttribute(
    "data-map-state",
    "unavailable",
  );
  await expect(page.locator("#readings")).toContainText("Cloud 80%");
  await page.getByRole("slider", { name: "Scene time" }).fill("7");
  await expect(page.locator("#valid-time")).toContainText("22:15");
  await page.unroute("**/test-style.json");
  await page.getByRole("button", { name: "Retry map" }).click();
  await expect(page.locator("#app")).toHaveAttribute("data-map-state", "ready");
  await expect(page.locator("#valid-time")).toContainText("22:15");
});
test("failed frame and recovery", async ({ page }) => {
  await page.goto("/?offline=1");
  await expect(page.locator("#readings")).toContainText("Cloud 80%");
  await expect(page.locator("#app")).toHaveAttribute("data-map-state", "ready");
  await page.route("**/frames/12", (r) =>
    r.fulfill({ status: 503, json: { error: { code: "INVALID_FRAME" } } }),
  );
  await page.getByRole("slider", { name: "Scene time" }).fill("12");
  await expect(page.locator("#weather-status")).toContainText(
    "Weather unavailable",
  );
  await page.unroute("**/frames/12");
  await page.getByRole("button", { name: "Retry weather" }).click();
  await expect(page.locator("#valid-time")).toContainText("23:30");
});
test("reverse completion and corruption cannot replace valid selection", async ({
  page,
}) => {
  await page.goto("/?offline=1");
  await expect(page.locator("#readings")).toContainText("Cloud 80%");
  let release!: () => void;
  const wait = new Promise<void>((r) => (release = r));
  await page.route("**/frames/12", async (r) => {
    const response = await r.fetch();
    await wait;
    await r.fulfill({ response });
  });
  const slider = page.getByRole("slider", { name: "Scene time" });
  await slider.fill("12");
  await slider.fill("15");
  await expect(page.locator("#valid-time")).toContainText("00:15");
  release();
  await page.waitForTimeout(200);
  await expect(page.locator("#valid-time")).toContainText("00:15");
  await page.route("**/frames/9", async (r) => {
    const response = await r.fetch();
    const body = await response.body();
    body[50] ^= 1;
    await r.fulfill({ response, body });
  });
  await slider.fill("9");
  await expect(page.locator("#weather-status")).toContainText(
    "Weather unavailable",
  );
  await page.unroute("**/frames/9");
  await page.getByRole("button", { name: "Retry weather" }).click();
  await expect(page.locator("#valid-time")).toContainText("22:45");
});
test("autoplay stops at 18 and keyboard steps backward across midnight", async ({
  page,
}) => {
  await page.goto("/?offline=1");
  await expect(page.locator("#readings")).toContainText("Cloud 80%");
  const slider = page.getByRole("slider", { name: "Scene time" });
  await slider.fill("17");
  await expect(page.locator("#valid-time")).toContainText("00:45");
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect(slider).toHaveValue("18");
  await expect(
    page.getByRole("button", { name: "Play", exact: true }),
  ).toBeVisible();
  await slider.fill("14");
  await slider.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(page.locator("#valid-time")).toContainText("23:45");
  await slider.fill("6");
  await expect(page.locator("#readings")).toContainText("Cloud 80%");
});
