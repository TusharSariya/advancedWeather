import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";
import {defaultV4Settings, SETTINGS_STORAGE_KEY} from "./v4_settings.mjs";

const modulePath = process.env.PLAYWRIGHT_MODULE ?? "poc/map/web/node_modules/playwright-core/index.mjs";
const {chromium, devices} = await import(pathToFileURL(resolve(modulePath)));
const origin = "http://avalon-settings.test";
const fixture = `<!doctype html><html lang="en"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Offline Trip settings test</title><main></main><output id="ranking"></output><script type="module">
import {mountV4Settings} from "./v4_settings.mjs";
import {rankCachedTrips} from "./trip_ranking.mjs";

const start = Date.parse("2026-12-22T22:00:00Z");
const at = minutes => new Date(start + minutes * 60_000).toISOString();
const plans = Object.freeze(["home", "cloudy", "clear"].map(id => Object.freeze({
    id, kind: id === "home" ? "home" : "away",
})));
function evidence(minutes, effectiveCloud) {
    return Object.freeze({
        access: "open", readyUtc: at(60), observingEndUtc: at(90), returnUtc: at(150),
        outboundDriveSeconds: 3600, returnDriveSeconds: 3600,
        qualityIntervals: Object.freeze(minutes ? [Object.freeze({
            startMs: Date.parse(at(60)), endMs: Date.parse(at(60 + minutes)), effectiveCloud,
        })] : []),
    });
}
const byPlan = Object.freeze({home: evidence(0, 0), cloudy: evidence(20, 0.2), clear: evidence(12, 0)});
const scenarios = Object.freeze([Object.freeze({id: "cached", weight: 1, byPlan})]);
window.replays = 0;
function replay(settings) {
    const {timing, preferences} = settings;
    const result = rankCachedTrips({plans, scenarios, decisionUtc: at(0), limits: {
        eventStartUtc: at(0), eventEndUtc: at(120), returnDeadlineUtc: at(240),
        minimumContinuousSeconds: timing.minimumContinuousSeconds,
    }, preferences: {
        ...preferences.legacySensitivity, maxOutboundDriveSeconds: timing.maxOutboundDriveSeconds,
        hourlyEffort: preferences.prices?.drive ?? 0, regretWeight: preferences.prices?.regret ?? 0,
    }});
    const output = document.querySelector("#ranking");
    output.textContent = result.winnerIds.join(", ");
    window.dominance = Object.fromEntries(result.candidates.map(row => [row.planId, row.dominatedBy]));
    window.replays++;
}
const storage = location.search ? {getItem() { throw Error(); }, setItem() { throw Error(); }} : undefined;
const component = mountV4Settings(document.querySelector("main"), {storage, onChange: replay});
replay(component.getState());
</script></html>`;
const localModules = new Set(["v4_settings", "trip_ranking", "trip_limits", "trip_quality"]);

async function withPage(options, run) {
    const browser = await chromium.launch({
        ...(process.env.CHROMIUM_EXECUTABLE ? {executablePath: process.env.CHROMIUM_EXECUTABLE} : {}),
    });
    try {
        const context = await browser.newContext(options);
        const requests = [];
        const pageErrors = [];
        await context.route("**/*", async route => {
            const url = new URL(route.request().url());
            requests.push(url.href);
            if (url.origin !== origin) return route.abort();
            if (url.pathname === "/") return route.fulfill({contentType: "text/html", body: fixture});
            const name = url.pathname.slice(1, -4);
            if (!localModules.has(name)) return route.abort();
            const body = readFileSync(new URL("./" + name + ".mjs", import.meta.url), "utf8");
            return route.fulfill({contentType: "text/javascript", body});
        });
        const page = await context.newPage();
        page.on("pageerror", error => pageErrors.push(error));
        await run(page, requests);
        assert.deepEqual(pageErrors, []);
    } finally {
        await browser.close();
    }
}

async function loaded(page, query = "") {
    await page.goto(origin + "/" + query);
    await page.waitForFunction(() => window.replays === 1);
}

test("keyboard edits bring a dominated site back from a frozen cache with no requests", async () => {
    await withPage({}, async (page, requests) => {
        await loaded(page);
        const initialRequests = [...requests];
        const output = page.locator("#ranking");
        assert.equal(await output.textContent(), "cloudy");
        assert.deepEqual(await page.evaluate(() => window.dominance.clear), ["cloudy"]);

        await page.getByText("Cloud-power sensitivity", {exact: true}).focus();
        await page.keyboard.press("Enter");
        await page.keyboard.press("Tab");
        const strictness = page.getByRole("spinbutton", {name: "Cloud strictness"});
        assert.equal(await strictness.evaluate(el => el === document.activeElement), true);
        await page.keyboard.press("Backspace");
        await page.keyboard.type("5");
        await page.keyboard.press("Enter");
        assert.equal(await output.textContent(), "clear");
        assert.deepEqual(await page.evaluate(() => window.dominance.cloudy), ["clear"]);

        const cap = page.getByRole("spinbutton", {name: "Hard outbound drive cap (seconds)"});
        await cap.fill("1800");
        await cap.press("Enter");
        assert.equal(await output.textContent(), "home");
        await cap.fill("3600");
        await cap.press("Enter");
        assert.equal(await output.textContent(), "clear");
        assert.deepEqual(requests, initialRequests);

        const saved = defaultV4Settings();
        saved.preferences.legacySensitivity.strictness = 5;
        assert.deepEqual(await page.evaluate(key => JSON.parse(localStorage.getItem(key)), SETTINGS_STORAGE_KEY), saved);
        await page.reload();
        await page.waitForFunction(() => window.replays === 1);
        assert.equal(await output.textContent(), "clear");
    });
});

test("mobile controls distinguish assumptions, prices and timing without persisting location", async () => {
    await withPage(devices["iPhone 13"], async (page, requests) => {
        await loaded(page);
        const initialRequests = [...requests];
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
        const assumptions = page.getByRole("group", {name: "Physical hypotheses"});
        const preferences = page.getByRole("group", {name: "Observer preferences"});
        const timing = page.getByRole("group", {name: "Observing timing and limits"});
        await timing.getByLabel("Timing mode").selectOption("scheduled");
        await preferences.getByRole("checkbox", {name: "Use prices in the comparison"}).tap();
        await preferences.getByLabel("Per hour driving", {exact: true}).fill("0.04");
        await preferences.getByLabel("Minimum improvement over home (quality units)").fill("0.15");
        await assumptions.getByRole("checkbox", {name: "Stationary tiles", exact: true}).tap();
        await page.getByRole("button", {name: "Apply settings"}).tap();
        const expected = defaultV4Settings();
        expected.timing.mode = "scheduled";
        expected.preferences.prices = {drive: 0.04, excess: 0, wait: 0, regret: 0};
        expected.preferences.switchHurdle = 0.15;
        expected.assumptions.pathModels.shift();
        assert.deepEqual(await page.evaluate(key => JSON.parse(localStorage.getItem(key)), SETTINGS_STORAGE_KEY), expected);
        assert.deepEqual(await page.evaluate(() => Object.keys(localStorage)), [SETTINGS_STORAGE_KEY]);

        for (const choice of await assumptions.getByRole("checkbox").all()) {
            if (await choice.isChecked()) await choice.tap();
        }
        await page.getByRole("button", {name: "Apply settings"}).tap();
        assert.match(await page.getByRole("alert").textContent(), /Choose at least one/);
        assert.equal(await assumptions.getByLabel("Stationary tiles").evaluate(el => el === document.activeElement), true);
        assert.equal(await page.evaluate(() => window.replays), 2);
        assert.deepEqual(await page.evaluate(key => JSON.parse(localStorage.getItem(key)), SETTINGS_STORAGE_KEY), expected);
        assert.deepEqual(requests, initialRequests);
    });
});

test("unreadable settings and unavailable storage preserve a working local session", async () => {
    await withPage({}, async (page, requests) => {
        await page.addInitScript(key => {
            if (window.top === window) localStorage.setItem(key, '{"version":99}');
        }, SETTINGS_STORAGE_KEY);
        await loaded(page);
        assert.match(await page.getByRole("status").first().textContent(), /Defaults loaded/);
        await loaded(page, "?no-storage");
        const initialRequests = [...requests];
        const duration = page.getByLabel("Uninterrupted observing time (seconds)");
        await duration.fill("0");
        await duration.press("Enter");
        assert.match(await page.getByRole("alert").textContent(), /must be positive/);
        assert.equal(await page.evaluate(() => window.replays), 1);
        await duration.fill("720");
        await duration.press("Enter");
        assert.match(await page.getByRole("status").first().textContent(), /applied for this session/);
        assert.equal(await page.evaluate(() => window.replays), 2);
        assert.deepEqual(requests, initialRequests);
    });
});
