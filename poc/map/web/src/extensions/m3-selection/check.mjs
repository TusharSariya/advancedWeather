import { chromium } from "@playwright/test";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  channel: "chrome",
  args: ["--enable-unsafe-swiftshader"],
});
try {
  for (const width of [320, 1280]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    let external = 0;
    await page.route("**/*", (route) => {
      if (!route.request().url().startsWith("http://127.0.0.1:49393")) {
        external++;
        return route.abort();
      }
      return route.continue();
    });
    await page.goto("http://127.0.0.1:49393/?offline=1&forecast=1");
    await page
      .getByRole("button", { name: "Compare sites", exact: true })
      .waitFor();
    const slider = page.getByRole("slider", { name: "Provider valid time" });
    for (let i = 0; i < 4; i++) {
      await slider.fill(String(i));
      await page.waitForFunction(() =>
        document
          .querySelector(".m3-cloud")
          ?.textContent.includes("native cell"),
      );
      await page.waitForTimeout(150);
      const readings = await page
        .locator(".m3-cloud > div > p")
        .allTextContents();
      await page
        .getByRole("button", { name: "Compare sites", exact: true })
        .focus();
      await page.keyboard.press("Enter");
      await page.locator(".m3-selection article").first().waitFor();
      assert.equal(await page.locator(".m3-selection article").count(), 2);
      for (const value of await page
        .locator(".m3-selection article strong")
        .allTextContents())
        assert(
          readings.some((s) => s.includes(value)),
          value,
        );
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth > innerWidth,
        ),
        false,
      );
      await page
        .getByRole("button", { name: "Back to Forecast" })
        .press("Enter");
      assert.equal(await slider.inputValue(), String(i));
    }
    await page
      .getByRole("button", { name: "Back to explorer", exact: true })
      .click();
    assert.equal(await page.locator(".m3-cloud").count(), 0);
    await page.getByRole("button", { name: "Forecast", exact: true }).click();
    assert.equal(await slider.inputValue(), "3");
    assert.equal(external, 0);
    console.log(
      `${width}px: four native hours, two town values, keyboard round trips, restored hour, M2 exit, zero external requests PASS`,
    );
    await page.close();
  }
} finally {
  await browser.close();
}
