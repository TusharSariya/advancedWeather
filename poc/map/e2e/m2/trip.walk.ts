import {
  test,
  expect,
} from "../../web/node_modules/@playwright/test/index.mjs";
import { computeTrip } from "../../web/src/extensions/tripdemo/model";
import { BASELINE } from "../../web/src/extensions/timeline/model";
test("computation", () => {
  expect(computeTrip(BASELINE).map((r) => r.usableMinutes)).toEqual([
    20, 20, 5,
  ]);
  expect(computeTrip({ ...BASELINE, delay: 15 })[1].usableMinutes).toBe(5);
});
for (const width of [320, 375, 1280])
  test(`handoff ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      new URL(r.request().url()).origin ===
      new URL(test.info().project.use.baseURL!).origin
        ? r.continue()
        : r.abort(),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1");
    const explorer = page.getByRole("combobox", { name: "Explorer panel" });
    if (width === 1280) {
      await expect(explorer).toBeVisible();
      await expect(page.locator("option[value=sitedemo]")).toHaveCount(1);
      for (
        let tabs = 0;
        tabs < 40 &&
        !(await explorer.evaluate((el) => el === document.activeElement));
        tabs++
      )
        await page.keyboard.press("Tab");
      await expect(explorer).toBeFocused();
      for (
        let attempts = 0;
        attempts < 40 && (await explorer.inputValue()) !== "sitedemo";
        attempts++
      )
        await page.keyboard.press("s");
      await expect(explorer).toHaveValue("sitedemo");
      await page.keyboard.press("Tab");
      await expect(
        page.getByRole("button", { name: "Add St. John’s", exact: true }),
      ).toBeFocused();
      await page.keyboard.press("Enter");
      await page.keyboard.press("Tab");
      await expect(
        page.getByRole("button", { name: "Add Whitbourne", exact: true }),
      ).toBeFocused();
      await page.keyboard.press("Enter");
    } else {
      await explorer.selectOption("sitedemo");
      await page
        .getByRole("button", { name: "Add St. John’s", exact: true })
        .click();
      await page
        .getByRole("button", { name: "Add Whitbourne", exact: true })
        .click();
    }
    await page.locator('.compare-panel tr[data-frame="9"] button').click();
    const prior = await page.locator("#seek").inputValue();
    expect(prior).toBe("9");
    await expect(page.locator(".compare-panel [role=status]")).toContainText(
      "2027-01-10T02:15:00Z",
    );
    await page.getByRole("button", { name: "Preview trip switch" }).focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    const root = page.locator(".tripdemo"),
      now = root.locator("[data-option=leave-now]");
    await expect(now).toContainText("20 usable minutes");
    await expect(now).toContainText("0 extra minutes");
    await expect(root.locator("[data-option=leave-later]")).toContainText(
      "Goal missed",
    );
    await expect(root.locator("h2")).toBeFocused();
    await root.getByRole("combobox").selectOption("delay");
    await expect(now).toContainText("5 usable minutes");
    await root.getByRole("button", { name: "Reset trip" }).click();
    await expect(now).toContainText("20 usable minutes");
    expect(
      await root.evaluate((e) => e.scrollWidth <= e.clientWidth),
    ).toBeTruthy();
    await root.getByRole("button", { name: "Return to map" }).click();
    await expect(page.locator("#seek")).toHaveValue(prior);
    await expect(
      page.getByRole("button", { name: "Preview trip switch" }),
    ).toBeFocused();
    await page.route("**/api/extensions/v1/replay?**", async (r) => {
      const response = await r.fetch();
      const data = await response.json();
      data.target = "venus";
      await r.fulfill({ json: data });
    });
    await page
      .getByRole("combobox", { name: "Explorer panel" })
      .selectOption("tripdemo");
    await expect(root).toContainText("missing or invalid");
    await expect(root.locator("article")).toHaveCount(0);
    await page
      .getByRole("combobox", { name: "Explorer panel" })
      .selectOption("sitedemo");
  });
