import {
  test,
  expect,
} from "../../web/node_modules/@playwright/test/index.mjs";
for (const width of [320, 375, 1280])
  test(`cross-view and map recovery ${width}`, async ({ page }, info) => {
    let malformedHits = 0;
    const warnings: string[] = [];
    page.on("console", (m) => {
      if (m.type() === "warning") warnings.push(m.text());
    });
    const denied: string[] = [];
    const local: string[] = [];
    await page.route("**/*", (r) => {
      const url = r.request().url();
      if (new URL(url).origin === "http://127.0.0.1:49303") {
        local.push(url);
        return r.continue();
      }
      denied.push(url);
      return r.abort();
    });
    // Replace one optional module at its actual discovery boundary.
    await page.route("**/extensions/light/index.ts*", (r) => {
      malformedHits++;
      return r.fulfill({
        contentType: "application/javascript",
        body: 'export default {id:"light",version:999};',
      });
    });
    await page.setViewportSize({ width, height: 1000 });
    await page.goto("/?offline=1&lab=1");
    await expect(page.locator("#readings")).toContainText("Cloud 80%");
    await expect(page.locator("#readings")).toContainText("Cloud 20%");
    await expect.poll(() => malformedHits).toBe(1);
    await expect
      .poll(() => warnings.join(" "))
      .toContain("Optional extension unavailable");
    const explorer = page.getByLabel("Explorer panel");
    for (const theme of ["dark", "red"]) {
      await explorer.selectOption("themes");
      await page.getByLabel("Display mode").selectOption(theme);
      await expect(page.locator("#app")).toHaveAttribute("data-theme", theme);
    }
    await explorer.selectOption("weatherdemo");
    await page.getByLabel("Shared site").selectOption("st-johns");
    await expect(page.locator("[data-difference]")).toContainText("50.0");
    await explorer.selectOption("skydemo");
    await expect(page.locator(".skydemo")).toContainText("95.842");
    await page
      .getByLabel("Sky demonstration target")
      .selectOption("sirius-demo");
    await expect(page.locator(".skydemo")).toContainText("Simulated: Invented");
    await page.getByLabel("Sky demonstration target").selectOption("jupiter");
    await explorer.selectOption("terraindemo");
    await expect(page.locator("[data-output]")).toContainText("95.842");
    await expect(page.locator("[data-synthetic]")).toContainText("5.711");
    await expect(page.locator("[data-synthetic]")).toContainText(
      "Actual clearance unknown",
    );
    await explorer.selectOption("sitedemo");
    await page
      .getByRole("button", { name: "Add St. John’s", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Add Whitbourne", exact: true })
      .click();
    await expect(
      page.locator('.compare-panel tr[data-frame="6"]'),
    ).toContainText("60 pp");
    await page.locator('.compare-panel tr[data-frame="14"] button').click();
    await expect(page.locator("#seek")).toHaveValue("14");
    await expect(page.locator(".compare-panel [role=status]")).toContainText(
      "Jan 10",
    );
    await page.evaluate(() => (window as any).basemap.fail());
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "unavailable",
    );
    await expect(page.locator("#readings")).toContainText("Cloud 0%");
    await expect(page.locator("#readings")).toContainText("Cloud 70%");
    await page.getByRole("button", { name: "Retry map" }).click();
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
    await expect(page.locator("#seek")).toHaveValue("14");
    await expect(page.locator("#readings")).toContainText("Cloud 0%");
    await expect(page.locator("#readings")).toContainText("Cloud 70%");
    expect(denied).toEqual([]);
    await info.attach("network.json", {
      body: JSON.stringify({ local, denied }, null, 2),
      contentType: "application/json",
    });
  });
