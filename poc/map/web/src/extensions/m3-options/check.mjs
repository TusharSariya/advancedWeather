import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const width of [320, 1280]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    await page.route("**/*", (r) =>
      new URL(r.request().url()).hostname === "127.0.0.1"
        ? r.continue()
        : r.abort(),
    );
    await page.goto("http://127.0.0.1:49394/?offline=1&forecast=1");
    await page
      .getByRole("button", { name: "Compare sites", exact: true })
      .click();
    await page.getByText("Compare trip options", { exact: true }).click();
    await page
      .getByText("No supported recommendation:", { exact: false })
      .waitFor();
    assert.equal(await page.locator("[data-trip-option]").count(), 3);
    assert.equal(await page.locator(".m3-selection article").count(), 2);
    await page.getByLabel("Additional wait").selectOption("60");
    await page
      .getByText("No supported recommendation:", { exact: false })
      .waitFor();
    await page.locator('[data-trip-option="Wait then leave"] summary').click();
    assert.match(
      await page.locator('[data-trip-option="Wait then leave"]').innerText(),
      /21:30.*Excluded: before setup/,
    );
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await page
      .getByRole("button", { name: "Re-read local trip evidence" })
      .focus();
    await page.keyboard.press("Enter");
    await page
      .getByText("No supported recommendation:", { exact: false })
      .waitFor();
    console.log("PASS production", width);
    await page.close();
  }
} finally {
  await browser.close();
}
