import {
  test,
  expect,
} from "../../web/node_modules/@playwright/test/index.mjs";
for (const width of [320, 375, 1280])
  test(`walkthrough ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      new URL(r.request().url()).origin ===
      new URL(test.info().project.use.baseURL!).origin
        ? r.continue()
        : r.abort(),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1&lab=1");
    const explorer = page.getByRole("combobox", { name: "Explorer panel" });
    await explorer.selectOption("labdemo");
    const step = page.locator("[data-lab-step]");
    const trace = page.locator("[data-lab-trace]");
    for (const name of ["delay"]) {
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
      const events = JSON.parse(runs[1]);
      expect(
        events.map(
          (event: { result: { option: string; minutes: number }[] }) =>
            event.result.find((row) => row.option === "leave-now")?.minutes,
        ),
      ).toEqual([20, 5]);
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
