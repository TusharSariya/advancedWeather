// Use an already installed playwright-core, with no network installation.
const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath:
      process.env.CHROME_PATH ||
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    headless: true,
  });
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } });
  await page.goto("file://" + __dirname + "/index.html");
  assert.deepEqual(await page.locator(".number").allTextContents(), [
    "20 usable minutes",
    "20 usable minutes",
    "5 usable minutes",
  ]);
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
    true,
  );
  await page.keyboard.press("Tab");
  assert.equal(
    await page.locator(":focus").textContent(),
    "Skip to comparison",
  );
  await page.keyboard.press("Tab");
  assert.equal(await page.locator(":focus").getAttribute("id"), "access");
  await page.keyboard.press("Space");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await page.selectOption("#access", "unknown");
  assert.match(
    await page.locator(".card").nth(1).innerText(),
    /Confirmation required/,
  );
  await page.selectOption("#access", "closed");
  assert.match(await page.locator(".card").nth(1).innerText(), /Ineligible/);
  await page.selectOption("#access", "open");
  await page.selectOption("#deadline", "early");
  assert.deepEqual(await page.locator(".number").allTextContents(), [
    "20 usable minutes",
    "0 usable minutes",
    "0 usable minutes",
  ]);
  for (const access of ["open", "unknown", "closed"])
    for (const deadline of ["normal", "early"]) {
      await page.selectOption("#access", access);
      await page.selectOption("#deadline", deadline);
      const advice = await page.locator("#advice").textContent(),
        status = await page.locator("#status").textContent();
      assert.match(status, /Home.*20|Home and leaving now each have 20/);
      if (access === "closed") {
        assert.match(advice, /closed/);
        assert.match(status, /Both departure options are ineligible/);
      } else if (access === "unknown") {
        assert.match(advice, /confirmation/);
        assert.match(status, /Both departure options require confirmation/);
      } else if (deadline === "early") {
        assert.match(advice, /return deadline/);
        assert.match(status, /zero usable minutes/);
      } else {
        assert.match(advice, /same observing time/);
        assert.match(status, /Leaving later has five minutes and fails/);
      }
      const rows = await page.locator("#overview tr").allTextContents();
      assert.equal(rows.length, 3);
      assert.match(rows[0], /20 min/);
      assert.match(
        rows[1],
        access === "open"
          ? deadline === "early"
            ? /0 min/
            : /20 min/
          : /Unconfirmed/,
      );
      assert.match(
        rows[2],
        access === "open"
          ? deadline === "early"
            ? /0 min/
            : /5 min/
          : /Unconfirmed/,
      );
      if (access !== "open")
        assert.doesNotMatch(status, /further 15-minute outbound delay/);
      if (deadline === "early") assert.match(status, /23:25 return deadline/);
    }
  await page.locator("#aurora summary").focus();
  await page.keyboard.press("Enter");
  assert.equal(await page.locator("#aurora").getAttribute("open"), "");
  assert.match(await page.locator("#aurora").innerText(), /70 minutes/);
  await page.setViewportSize({ width: 320, height: 812 });
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
    true,
  );
  await page.setViewportSize({ width: 1280, height: 900 });
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
    true,
  );
  const fs = require("node:fs");
  const path = require("node:path");
  const trace = path.join(__dirname, "../jupiter-trip-replay/expected.json");
  const t = JSON.parse(fs.readFileSync(trace)).trace;
  assert.deepEqual(
    t.options.map((o) => o.usable_minutes),
    [20, 20, 5],
  );
  assert.equal(t.cases.early_return.usable_minutes, 0);
  assert.equal(t.cases.drive_delay.usable_minutes, 5);
  console.log("PASS required replay trace parity");
  await browser.close();
  console.log(
    "PASS 320/375/1280px, keyboard, 20/20/5, access, deadline and aurora",
  );
})();
