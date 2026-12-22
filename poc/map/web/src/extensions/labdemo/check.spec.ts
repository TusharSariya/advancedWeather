import { test, expect } from "@playwright/test";
for (const width of [320, 375, 1280])
  test(`walkthrough ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      new URL(r.request().url()).hostname === "127.0.0.1"
        ? r.continue()
        : r.abort(),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1&lab=1");
    const explorer = page.getByRole("combobox", { name: "Explorer panel" });
    await explorer.selectOption("labdemo");
    const step = page.locator("[data-lab-step]");
    const trace = page.locator("[data-lab-trace]");
    for (const name of [
      "fog",
      "front",
      "conflict",
      "delay",
      "blocked",
      "receipt",
      "outage",
    ]) {
      await page.locator("[data-lab-preset]").selectOption(name);
      const runs: string[] = [];
      for (let i = 0; i < 2; i++) {
        await page.locator("[data-lab-reset]").click();
        await step.focus();
        await page.keyboard.press("Enter");
        await expect(trace).not.toBeEmpty();
        await expect(step).toBeEnabled();
        await step.click();
        await expect
          .poll(async () => JSON.parse(await trace.innerText()).length)
          .toBe(2);
        await expect(step).toBeDisabled();
        runs.push(await trace.innerText());
      }
      expect(runs[0]).toBe(runs[1]);
      if (name === "delay")
        expect(
          JSON.parse(runs[1])[1].result.some(
            (r: { minutes: number }) => r.minutes === 5,
          ),
        ).toBe(true);
      const events = JSON.parse(runs[1]);
      if (name === "fog") {
        expect(events[0].result.fog).toBe(true);
        expect(events[1].result.fog).toBe(false);
      }
      if (name === "front")
        expect(events[1].result.leading).toBe(events[0].result.leading + 1);
      if (name === "conflict")
        expect(events[0].result.a).not.toBe(events[0].result.b);
      if (name === "blocked")
        expect(
          events[0].result.find(
            (r: { option: string }) => r.option === "leave-now",
          ).minutes,
        ).toBe(0);
      if (name === "receipt") {
        expect(events[1].result.original.selected).toBe("earlier");
        expect(events[1].result.later.selected).toBe("replacement");
      }
      if (name === "outage") {
        expect(events[0].result.displayed).toBe(false);
        expect(events[1].result.displayed).toBe(true);
        expect(events[1].result.requestedFrame).toBe(
          events[0].result.requestedFrame + 1,
        );
      }
      expect(runs[0]).not.toMatch(/latitude|longitude|token|password/);
    }
    await page.locator("[data-lab-mode]").selectOption("trip");
    await step.click();
    await page.locator("[data-lab-mode]").selectOption("weather");
    await expect(trace).toBeEmpty();
    await page.locator("[data-lab-pause]").click();
    await expect(page.locator("[data-lab-status]")).toContainText("Paused");
    expect(
      await page
        .locator("[data-labdemo]")
        .evaluate((e) => e.scrollWidth <= e.clientWidth),
    ).toBe(true);
    await explorer.selectOption("");
    await expect(page.locator("[data-labdemo]")).toHaveCount(0);
    await page.goto("/?offline=1");
    await expect(page.locator("option[value=labdemo]")).toHaveCount(0);
  });

test("pending trip is cancelled and invalid retained input stays unavailable", async ({
  page,
}) => {
  await page.route("**/*", (r) =>
    new URL(r.request().url()).hostname === "127.0.0.1"
      ? r.continue()
      : r.abort(),
  );
  await page.goto("/?offline=1&lab=1");
  await page
    .getByRole("combobox", { name: "Explorer panel" })
    .selectOption("labdemo");
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let requested!: () => void;
  const started = new Promise<void>((resolve) => {
    requested = resolve;
  });
  await page.route("**/api/extensions/v1/replay?*", async (route) => {
    requested();
    await held;
    await route.fulfill({ json: { version: 9 } }).catch(() => {});
  });
  await page.locator("[data-lab-preset]").selectOption("delay");
  await page.locator("[data-lab-step]").click();
  await started;
  await page.locator("[data-lab-mode]").selectOption("weather");
  release();
  await expect(page.locator("[data-lab-trace]")).toBeEmpty();
  await page.locator("[data-lab-preset]").selectOption("delay");
  await page.locator("[data-lab-step]").click();
  await expect(page.locator("[data-lab-status]")).toContainText(
    "Reset required",
  );
  await expect(page.locator("[data-lab-step]")).toBeDisabled();
  await expect(page.locator("[data-lab-trace]")).toBeEmpty();
});

test("completed keyboard step can Escape and restores clock", async ({
  page,
}) => {
  await page.route("**/*", (r) =>
    new URL(r.request().url()).hostname === "127.0.0.1"
      ? r.continue()
      : r.abort(),
  );
  await page.goto("/?offline=1&lab=1");
  const slider = page.getByRole("slider", { name: "Scene time" });
  await expect(slider).toHaveValue("6");
  await page
    .getByRole("combobox", { name: "Explorer panel" })
    .selectOption("labdemo");
  await page.locator("[data-lab-preset]").selectOption("delay");
  await page.locator("[data-lab-step]").click();
  await expect(page.locator("[data-lab-status]")).toContainText("complete");
  await page.locator("[data-lab-step]").click();
  await expect(page.locator("[data-lab-reset]")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.locator("[data-labdemo]")).toHaveCount(0);
  await expect(slider).toHaveValue("6");
  await expect(slider).toBeVisible();
});
