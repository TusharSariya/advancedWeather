import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
const manifest = JSON.parse(readFileSync("src/frames/contract.json", "utf8"));
const frames = Array.from({ length: 19 }, (_, i) =>
  execFileSync("python3", [
    "-c",
    `import sys;sys.path.insert(0,'../scene');from generate import frame;sys.stdout.buffer.write(frame(${i}))`,
  ]),
);
test.beforeEach(async ({ page }) => {
  await page.route("**/*", (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
  await page.route("**/api/v1/scenes/newfoundland-evening", (route) =>
    route.fulfill({ json: manifest }),
  );
  await page.route("**/api/v1/scenes/*/frames/*", (route) => {
    const index = +route.request().url().split("/").pop();
    return route.fulfill({
      body: frames[index],
      headers: {
        "Content-Type": "application/octet-stream",
        "X-Scene-Id": manifest.scene_id,
        "X-Frame-Index": String(index),
        "X-Valid-UTC": manifest.frames[index].valid_utc,
      },
    });
  });
});
for (const width of [320, 375, 1280])
  test(`controls and map failure ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1&fail=renderer");
    await expect(page.locator("#readings")).toContainText("Cloud 80%");
    await expect(page.locator("#valid-time")).toContainText("22:00");
    await page.getByRole("button", { name: "02 Whitbourne" }).click();
    await expect(page.locator("#coordinates")).toContainText("47.42° N");
    const opener = page.getByRole("button", { name: "Layers & opacity" });
    await opener.focus();
    await page.keyboard.press("Enter");
    await page.getByLabel("Cloud opacity").fill("20");
    await expect(page.locator("#readings")).toContainText("Cloud 80%");
    await page.getByLabel("Cloud fraction", { exact: true }).uncheck();
    await page.getByLabel("Fog flag", { exact: true }).check();
    await page.getByLabel("Fog flag", { exact: true }).uncheck();
    await page.getByLabel("Cloud fraction", { exact: true }).check();
    await page.keyboard.press("Escape");
    await expect(opener).toBeFocused();
    const slider = page.getByRole("slider", { name: "Scene time" });
    await slider.focus();
    await page.keyboard.press("End");
    await expect(page.locator("#valid-time")).toContainText("Jan 10, 2027");
    await expect(slider).toHaveAttribute("aria-valuetext", /01:00 NST/);
    await page.getByRole("button", { name: "Play", exact: true }).click();
    await expect(
      page.getByRole("button", { name: "Play", exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Fit island" }).click();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({ path: `/tmp/255-${width}.png`, fullPage: true });
  });
test("pending seek, failure and recovery", async ({ page }) => {
  await page.goto("/?offline=1&fail=renderer");
  await expect(page.locator("#readings")).toContainText("Cloud 80%");
  await page.route("**/frames/12", (route) => route.abort());
  await page.getByRole("slider", { name: "Scene time" }).fill("12");
  await expect(page.locator("#weather-status")).toContainText(
    "Weather unavailable",
  );
  await expect(page.locator("#readings")).not.toContainText("80%");
  await page.unroute("**/frames/12");
  await page.getByRole("button", { name: "Retry weather" }).click();
  await expect(page.locator("#valid-time")).toContainText("23:30");
});

test("malformed manifest blocks frame fetch and recovers", async ({ page }) => {
  let count = 0;
  page.on("request", (r) => {
    if (r.url().includes("/api/v1/scenes/newfoundland-evening-v1/frames/"))
      count++;
  });
  await page.route("**/api/v1/scenes/newfoundland-evening", (r) =>
    r.fulfill({ json: {} }),
  );
  await page.goto("/?offline=1&fail=renderer");
  await expect(page.locator("#weather-status")).toContainText(
    "Scene unavailable",
  );
  expect(count).toBe(0);
  await page.getByRole("button", { name: "02 Whitbourne" }).click();
  await expect(page.locator("#weather-status")).toContainText(
    "Scene unavailable",
  );
  await expect(
    page.getByRole("button", { name: "Retry weather" }),
  ).toBeVisible();
  await page.unroute("**/api/v1/scenes/newfoundland-evening");
  await page.route("**/api/v1/scenes/newfoundland-evening", (r) =>
    r.fulfill({ json: manifest }),
  );
  await page.getByRole("button", { name: "Retry weather" }).click();
  await expect(page.locator("#readings")).toContainText("Cloud 80%");
});

test("pending seek retains committed time and render failure retains text", async ({
  page,
}) => {
  await page.goto("/?offline=1&fail=renderer");
  await expect(page.locator("#readings")).toContainText("Cloud 80%");
  let release;
  const wait = new Promise((resolve) => {
    release = resolve;
  });
  await page.route("**/frames/12", async (route) => {
    await wait;
    await route.fallback();
  });
  await page.getByRole("slider", { name: "Scene time" }).fill("12");
  await expect(page.locator("#weather-status")).toContainText("23:30");
  await expect(page.locator("#valid-time")).toContainText("22:00");
  release();
  await expect(page.locator("#valid-time")).toContainText("23:30");
  await page.evaluate(() =>
    window.controls.clock.setRenderer({
      instance: {},
      hide() {},
      prepare() {
        return Promise.reject(Error("fixture"));
      },
      reveal() {},
    }),
  );
  await expect(page.locator("#weather-status")).toContainText(
    "overlay unavailable",
  );
  await expect(page.locator("#valid-time")).toContainText("23:30");
  await expect(page.locator("#readings")).not.toContainText(
    "Weather unavailable",
  );
});
