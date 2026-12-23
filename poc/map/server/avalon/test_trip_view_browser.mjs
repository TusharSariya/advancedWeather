import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {mkdirSync} from "node:fs";
import {join, resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";

const origin = process.env.BASE_URL;
const path = "/avalon/trip-preferences";
const valid = "2026-12-23T00:00:00+00:00";
const immutableRead = `
import hashlib, json, sqlite3, sys
from pathlib import Path

with sqlite3.connect(Path(sys.argv[1]).resolve().as_uri() + '?mode=ro&immutable=1', uri=True) as db:
    raw, receipt, digest, body = db.execute("""
        SELECT key, receipt, digest, payload FROM objects WHERE source='wx654-frames' AND valid=?
        AND json_extract(key, '$.member')='wn' AND json_extract(key, '$.field')='cloud'
        AND receipt<='2026-12-22T23:30:00+00:00'
        ORDER BY json_extract(key, '$.initialization') DESC, receipt DESC, key LIMIT 1
    """, (sys.argv[2],)).fetchone()
assert hashlib.sha256(body).hexdigest() == digest
key, frame = json.loads(raw), json.loads(body)
cell = next(cell for cell in frame['cells'] if cell['index'] == frame['sites']['whitbourne'])
print(json.dumps(dict(cell=cell, units=frame['units'], key=key, receipt=receipt, digest=digest)))
`;

test("the trip replay API allows only the fixed same-origin GET", {skip: !origin}, async () => {
    const [query, crossSite, wrongOrigin, write] = await Promise.all([
        fetch(origin + path + "?site=home"),
        fetch(origin + path, {headers: {"Sec-Fetch-Site": "cross-site"}}),
        fetch(origin + path, {headers: {Origin: "https://example.invalid"}}),
        fetch(origin + path, {method: "POST"}),
    ]);
    assert.deepEqual([query.status, crossSite.status, wrongOrigin.status, write.status], [400, 403, 400, 405]);
});

async function activate(control) {
    await control.focus();
    await control.press("Enter");
}

async function capture(page, viewport, output, preset) {
    const clip = await page.locator(".trip-preference-view").evaluate(panel => {
        panel.scrollIntoView({block: "start", behavior: "instant"});
        const rect = panel.getBoundingClientRect();
        const article = panel.closest("article").getBoundingClientRect();
        const y = Math.max(0, rect.top, article.top);
        return {x: rect.left, y, width: rect.width, height: Math.min(rect.bottom, innerHeight) - y};
    });
    await page.screenshot({path: join(output, `${preset}-${viewport.width}.png`), clip});
}

test("Trip works from the keyboard on desktop and phone with external requests blocked", {skip: !origin}, async t => {
    const module = process.env.PLAYWRIGHT_MODULE ?? "poc/map/web/node_modules/playwright-core/index.mjs";
    const {chromium} = await import(pathToFileURL(resolve(module)));
    const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE});
    const output = process.env.TRIP_SCREENSHOTS;
    if (output) mkdirSync(output, {recursive: true});
    const raw = process.env.AVALON_RETAINED_CACHE ? JSON.parse(execFileSync("python3", [
        "-B", "-c", immutableRead, process.env.AVALON_RETAINED_CACHE, valid,
    ], {encoding: "utf8"})) : null;
    try {
        for (const viewport of [{width: 1366, height: 826}, {width: 320, height: 680}]) {
            await t.test(`${viewport.width}px`, async st => {
                const context = await browser.newContext({viewport, serviceWorkers: "block"});
                try {
                    const requests = [];
                    await context.route("**/*", route => {
                        const url = new URL(route.request().url());
                        requests.push(url);
                        return url.origin === origin ? route.continue() : route.abort();
                    });
                    const page = await context.newPage();
                    page.setDefaultTimeout(15_000);
                    const errors = [];
                    await page.addInitScript(() => {
                        const originalNow = Date.now.bind(Date);
                        Date.now = () => originalNow() + (window.testTripTimeOffset ?? 0);
                    });
                    page.on("pageerror", error => errors.push(error.message));
                    const incoming = page.waitForResponse(response => new URL(response.url()).pathname === path);
                    await page.goto(origin + "/avalon?variant=C");
                    const response = await incoming;
                    assert.equal(response.headers()["cache-control"], "no-store");
                    const payload = await response.json();
                    assert.match(payload.snapshotId, /^[0-9a-f]{64}$/);
                    const panel = page.locator(".trip-preference-view");
                    const finding = panel.locator("#trip-preference-result");
                    await finding.getByText(/Nearby leads/).waitFor();
                    const cards = panel.locator(".trip-preference-card");
                    await cards.filter({has: page.getByRole("heading", {name: "Nearby after 15 min wait", exact: true})})
                        .getByText(/fail \(5 to 5 continuous min/).waitFor();
                    const forecast = page.getByRole("slider", {name: "Forecast time"});
                    const oldForecast = await forecast.inputValue();
                    const originChoice = page.getByLabel("Trip origin source");
                    const oldOrigin = await originChoice.inputValue();
                    const oldSelection = await page.evaluate(() => JSON.stringify(window.AvalonSelection.current()));

                    const quick = panel.getByRole("button", {name: "Quick", exact: true});
                    const long = panel.getByRole("button", {name: "Long", exact: true});
                    const goal = panel.getByLabel("Goal scale (min)");
                    await long.focus();
                    await long.press("Tab");
                    assert.equal(await goal.evaluate(el => el === document.activeElement), true);
                    await goal.press("ArrowUp");
                    assert.equal(await quick.getAttribute("aria-pressed"), "false");
                    await goal.fill("");
                    await finding.getByText(/Enter a valid value/).waitFor();
                    assert.equal(await cards.count(), 0);
                    await activate(quick);
                    await finding.getByText(/Nearby leads/).waitFor();
                    if (output) await capture(page, viewport, output, "quick");
                    await activate(long);
                    await finding.getByText(/Farther leads/).waitFor();
                    assert.equal(await long.getAttribute("aria-pressed"), "true");
                    await cards.filter({has: page.getByRole("heading", {name: "Farther", exact: true})})
                        .getByText(/Net score: 0.482/).waitFor();
                    if (output) await capture(page, viewport, output, "long");

                    const timing = await panel.evaluate(section => {
                        const controls = [...section.querySelectorAll("fieldset button")];
                        const elapsed = [];
                        for (let i = 0; i < 30; i++) {
                            const started = performance.now();
                            controls[i % 2].click();
                            const expected = i % 2 === 0 ? "Nearby leads" : "Farther leads";
                            if (!section.querySelector("#trip-preference-result").textContent.includes(expected)) {
                                throw Error("Preset edit did not synchronously update results");
                            }
                            elapsed.push(performance.now() - started);
                        }
                        elapsed.sort((a, b) => a - b);
                        return {n: elapsed.length, medianMs: elapsed[15], p95Ms: elapsed[28], maxMs: elapsed[29]};
                    });
                    st.diagnostic(JSON.stringify(timing));
                    await activate(panel.getByText("Decision and source evidence", {exact: true}));
                    await panel.getByText(new RegExp(payload.snapshotId)).waitFor();

                    if (raw) {
                        const cloud = payload.retainedCloud;
                        assert.deepEqual([cloud.value, cloud.units, cloud.lat, cloud.lon, cloud.cellId],
                            [raw.cell.value, raw.units, raw.cell.lat, raw.cell.lon, raw.cell.index]);
                        assert.deepEqual([cloud.valid, cloud.initialization, cloud.revision, cloud.release,
                            cloud.completeReceipt, cloud.digest],
                        [raw.key.valid, raw.key.initialization, raw.key.revision, raw.key.release, raw.receipt, raw.digest]);
                        assert.equal(cloud.status, raw.cell.value == null ? "masked" : "available");
                        await activate(panel.getByText("Retained weather context", {exact: true}));
                        await panel.locator("#trip-retained-cloud-value").getByText(raw.cell.value == null ? /Masked/ :
                            new RegExp(raw.cell.value.toFixed(1).replace(".", "\\.") + "%")).waitFor();
                        if (viewport.width > 320) {
                            await page.evaluate(expires => {
                                window.testTripTimeOffset = expires * 1000 - Date.now() - 250;
                                window.dispatchEvent(new Event("pageshow"));
                            }, payload.retainedCloud.expires);
                            await panel.getByText("The fixed Whitbourne cloud frame is unavailable.").waitFor();
                        }
                    }

                    const navigation = page.locator("nav");
                    await activate(navigation.getByRole("button", {name: "Compare", exact: true}));
                    await page.getByRole("heading", {name: "Compare places"}).waitFor();
                    const comparison = page.getByRole("combobox", {name: "Comparison town", exact: true});
                    if (await comparison.locator("option").count() > 1) {
                        const other = await comparison.locator("option:not(:checked)").first().getAttribute("value");
                        await comparison.selectOption(other);
                    }
                    const oldComparison = await comparison.inputValue();
                    if (raw && viewport.width === 320) await page.evaluate(expires => {
                        window.testTripTimeOffset = expires * 1000 - Date.now();
                    }, payload.retainedCloud.expires);
                    await activate(navigation.getByRole("button", {name: "Trip", exact: true}));
                    await finding.getByText(/Farther leads/).waitFor();
                    assert.equal(await long.getAttribute("aria-pressed"), "true");
                    if (raw) {
                        assert.equal(await panel.locator("#trip-retained-cloud-value").count(), 0);
                        await panel.getByText("The fixed Whitbourne cloud frame is unavailable.").waitFor();
                    }
                    await activate(navigation.getByRole("button", {name: "Compare", exact: true}));
                    assert.equal(await comparison.inputValue(), oldComparison);
                    await activate(navigation.getByRole("button", {name: "Trip", exact: true}));
                    assert.equal(await originChoice.inputValue(), oldOrigin);
                    assert.equal(await forecast.inputValue(), oldForecast);
                    assert.equal(await page.evaluate(() => JSON.stringify(window.AvalonSelection.current())), oldSelection);
                    assert.equal(requests.filter(url => url.pathname === path).length, 1);
                    assert.ok(requests.every(url => url.origin === origin));
                    assert.deepEqual(errors, []);
                    assert.ok(await panel.evaluate(element => element.getBoundingClientRect().right <= innerWidth));
                } finally {
                    await context.close();
                }
            });
        }
    } finally {
        await browser.close();
    }
});
