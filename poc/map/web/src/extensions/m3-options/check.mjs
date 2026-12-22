import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const width of [320, 1280]) {
    const page = await browser.newPage({
      viewport: { width, height: width === 320 ? 720 : 900 },
    });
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
    const box = await page.locator(".m3-options > summary").boundingBox();
    assert(
      box && box.y >= 0 && box.y < 400,
      "Trip disclosure scrolls into view",
    );
    const selector = await page.getByLabel("Explorer panel").boundingBox();
    assert(
      box && selector && box.y >= selector.y + selector.height,
      "Summary stays below the sticky explorer selector",
    );
    assert(
      await page.locator(".m3-options > summary").evaluate((summary) => {
        const rect = summary.getBoundingClientRect();
        const hit = document.elementFromPoint(
          rect.x + rect.width / 2,
          rect.y + rect.height / 2,
        );
        return hit === summary || (hit !== null && summary.contains(hit));
      }),
      "Summary center is hit-testable after opening",
    );
    // Raw pointer clicks do not auto-scroll to conceal an occlusion regression.
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    assert.equal(
      await page.locator(".m3-options").evaluate((node) => node.open),
      false,
    );
    await page.locator(".m3-options > summary").click();
    await page
      .getByText("No supported recommendation:", { exact: false })
      .waitFor();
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
