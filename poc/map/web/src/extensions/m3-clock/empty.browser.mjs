import { chromium } from "playwright-core";
import assert from "node:assert/strict";
const origin = process.env.CLOCK_TEST_ORIGIN ?? "http://127.0.0.1:8372";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  let requests = 0;
  await page.route("**/*", (r) => {
    const url = new URL(r.request().url());
    if (url.pathname.endsWith("/catalogue")) requests++;
    return url.origin === origin ? r.continue() : r.abort();
  });
  await page.goto(`${origin}/?offline=1&forecast=1`);
  await page
    .getByText("Configure M3_STORE", { exact: false })
    .first()
    .waitFor();
  assert.doesNotMatch(
    await page.locator("body").innerText(),
    /Connecting to local forecast|NaN/,
  );
  assert.equal(
    await page.getByRole("button", { name: "▶ Play", exact: true }).count(),
    0,
  );
  assert.equal(
    await page.getByRole("slider", { name: "Provider valid time" }).count(),
    0,
  );
  await page
    .getByRole("button", { name: "Compare sites", exact: true })
    .click();
  assert.equal(
    await page
      .getByRole("button", { name: "Retry selected local frame", exact: true })
      .count(),
    0,
  );
  assert.doesNotMatch(
    await page.locator("body").innerText(),
    /NaN|Invalid Date/,
  );
  assert.deepEqual(errors, []);
  assert.equal(requests, 1);
  console.log(
    "PASS: missing local store, clock controls, Compare sites, no automatic retries or page errors",
  );
} finally {
  await browser.close();
}
