import { createRequire } from "node:module";
import assert from "node:assert/strict";
const require = createRequire(
  new URL("../../../web/package.json", import.meta.url),
);
const { chromium } = require("playwright");
const origin = "http://127.0.0.1:49395";
const browser = await chromium.launch({ channel: "chrome", headless: true });
let firstWidthBytes;
try {
  for (const width of [320, 1280]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    let external = 0,
      count = 0,
      bytes = 0,
      mode = "baseline",
      release,
      held,
      completed = 0,
      finished = 0;
    await page.route("**/*", async (r) => {
      if (new URL(r.request().url()).origin !== origin) {
        external++;
        return r.abort();
      }
      return r.continue();
    });
    await page.goto(origin + "/?offline=1&forecast=1");
    await page
      .getByRole("button", { name: "Compare sites", exact: true })
      .click();
    await page.locator(".m3-selection article").first().waitFor();
    const independent = await page
      .locator(".m3-selection article")
      .allTextContents();
    await page.route("**/m3_packages/*/area?*", async (r) => {
      count++;
      try {
        const current = mode;
        const url = new URL(r.request().url());
        if (
          current === "missing" &&
          url.searchParams.get("validUtc") === "2026-12-23T01:00:00Z"
        ) {
          url.searchParams.set("validUtc", "2026-12-23T04:00:00Z");
          const missing = await r.fetch({ url: url.href });
          assert.equal(missing.status(), 404);
          const body = await missing.body();
          bytes += body.length;
          await r.fulfill({ response: missing });
          return;
        }
        const response = await r.fetch();
        const data = await response.json();
        bytes += Buffer.byteLength(JSON.stringify(data));
        if (current === "late") {
          await new Promise((resolve) => {
            const old = release;
            release = () => {
              old?.();
              resolve();
            };
            held++;
          });
        }

        if (current === "stale") data.generation--;
        if (current === "digest")
          data.provenance.originalSha256 = "0".repeat(64);
        if (current === "revision")
          data.provenance.revision = "synthetic-conflict";
        if (current === "source")
          data.provenance.source = "synthetic-wrong-source";
        if (current === "null") for (const c of data.cells) c.value = null;
        if (
          [
            "DUPLICATE_MEMBER",
            "RIGHTS_DENIED",
            "TRANSFER_DENIED",
            "unknown",
          ].includes(current)
        ) {
          await r.fulfill({
            json: {
              error: {
                code: current,
                message: "/private/SYNTHETIC_SECRET/forecast.bin",
              },
            },
          });
          return;
        }
        await r.fulfill({ json: data });
        if (current === "late") completed++;
      } finally {
        finished++;
      }
    });
    const status = page.locator('.m3-options [aria-live="polite"]');
    const cards = page.locator("[data-trip-option]");
    async function keyboardRead() {
      await page
        .getByRole("button", { name: "Re-read local trip evidence" })
        .focus();
      await page.keyboard.press("Enter");
    }
    async function finishReads(expected) {
      for (let i = 0; finished < expected && i < 500; i++)
        await page.waitForTimeout(10);
      assert.equal(finished, expected, "all route handlers completed");
    }
    async function settle(expected) {
      await finishReads(expected);
      await page.waitForTimeout(350);
      assert.equal(count, expected, "hidden retry or fallback");
      assert.equal(external, 0);
      assert.deepEqual(
        await page.locator(".m3-selection article").allTextContents(),
        independent,
      );
      assert.equal(
        (await page.locator("[data-provider-cloud]").count()) > 0,
        true,
      );
      assert(
        !(await page.locator("body").innerText()).includes("SYNTHETIC_SECRET"),
      );
    }
    async function baseline() {
      mode = "baseline";
      const n = count;
      await keyboardRead();
      await cards.nth(2).waitFor();
      await settle(n + 4);
      assert.match(await status.innerText(), /No supported recommendation/);
    }
    await page.getByText("Compare trip options", { exact: true }).focus();
    await page.keyboard.press("Enter");
    await cards.nth(2).waitFor();
    await settle(4);
    for (const [fault, message] of [
      ["missing", "Frame unavailable"],
      ["stale", "Stale evidence"],
      ["digest", "Checksum changed"],
      ["revision", "Competing revisions"],
      ["source", "Stale evidence"],
      ["DUPLICATE_MEMBER", "Duplicate member"],
      ["RIGHTS_DENIED", "Rights denied"],
      ["TRANSFER_DENIED", "Transfer budget exhausted"],
      ["unknown", "Frame unavailable"],
    ]) {
      await baseline();
      mode = fault;
      const n = count;
      await keyboardRead();
      await page.waitForFunction(
        (t) =>
          document
            .querySelector(".m3-options [aria-live]")
            .textContent.includes(t),
        message,
      );
      assert.equal(await cards.count(), 0);
      assert.match(
        await status.innerText(),
        /Re-read local trip evidence after repair/,
      );
      await settle(n + 4);
      await baseline();
      console.log(
        JSON.stringify({ width, fault, requests: 12, result: "pass" }),
      );
    }
    await baseline();
    mode = "late";
    held = 0;
    const n = count;
    await keyboardRead();
    await page.waitForFunction(() =>
      document
        .querySelector(".m3-options [aria-live]")
        .textContent.includes("Reading"),
    );
    for (let i = 0; held < 4 && i < 500; i++) await page.waitForTimeout(10);
    assert.equal(held, 4);
    assert.equal(await cards.count(), 0);
    mode = "RIGHTS_DENIED";
    await keyboardRead();
    await page.waitForFunction(() =>
      document
        .querySelector(".m3-options [aria-live]")
        .textContent.includes("Rights denied"),
    );
    release();
    for (let i = 0; completed < 4 && i < 500; i++)
      await page.waitForTimeout(10);
    assert.equal(completed, 4);
    await settle(n + 8);
    assert.equal(await cards.count(), 0);
    assert.match(await status.innerText(), /Rights denied/);
    await baseline();
    mode = "null";
    await keyboardRead();
    await cards.nth(2).waitFor();
    assert.match(await cards.first().textContent(), /cloud unknown/);
    assert.doesNotMatch(await cards.first().textContent(), /0% total cloud/);
    mode = "missing";
    await keyboardRead();
    await page.waitForFunction(() =>
      document
        .querySelector(".m3-options [aria-live]")
        .textContent.includes("Frame unavailable"),
    );
    assert.equal(await cards.count(), 0);
    await settle(count);
    mode = "null";
    await keyboardRead();
    await cards.nth(2).waitFor();
    assert.match(await cards.first().textContent(), /cloud unknown/);
    assert.doesNotMatch(await cards.first().textContent(), /0% total cloud/);
    await baseline();
    await finishReads(144);
    assert.equal(count, 144);
    if (firstWidthBytes === undefined) firstWidthBytes = bytes;
    else
      assert.equal(
        bytes,
        firstWidthBytes,
        "identical response-byte totals across widths",
      );
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    console.log(
      JSON.stringify({
        width,
        requests: count,
        retainedResponseBytes: bytes,
        external,
        late: "pass",
        maskedUnknownRecovery: "pass",
      }),
    );
    await page.close();
  }
} finally {
  await browser.close();
}
