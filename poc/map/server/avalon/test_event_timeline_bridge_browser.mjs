import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {createServer} from "node:net";
import {resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";
import {setTimeout as delay} from "node:timers/promises";

const VENV_PYTHON = "/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python";
const PLAYWRIGHT_MODULE = process.env.PLAYWRIGHT_MODULE ??
    "/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/web/node_modules/playwright/index.mjs";

async function freePort() {
    const listener = createServer().listen(0, "127.0.0.1");
    await once(listener, "listening");
    const {port} = listener.address();
    await new Promise((accept, reject) => listener.close(err => err ? reject(err) : accept()));
    return port;
}

async function startServer() {
    const port = await freePort();
    const origin = `http://127.0.0.1:${port}`;
    const child = spawn(
        process.env.AVALON_TEST_PYTHON || VENV_PYTHON,
        [
            "-B", "-c",
            "import uvicorn; from poc.map.server.app import create_app; " +
            `uvicorn.run(create_app(), host='127.0.0.1', port=${port}, log_level='error')`,
        ],
        {
            env: {...process.env, PYTHONPATH: "poc/map/server:."},
            stdio: "ignore",
        },
    );
    for (let i = 0; i < 120 && child.exitCode === null; i++) {
        try {
            const resp = await fetch(`${origin}/event_timeline_bridge.mjs`);
            if (resp.ok) return {origin, child};
        } catch {
            // wait
        }
        await delay(50);
    }
    child.kill("SIGTERM");
    throw new Error("Avalon server failed to start for browser test");
}

test("Design A event-to-map & single synchronized timeline works offline at 1366px and 320px", async t => {
    const {origin, child} = await startServer();
    let browser;
    try {
        const {chromium} = await import(pathToFileURL(resolve(PLAYWRIGHT_MODULE)));
        browser = await chromium.launch({
            ...(process.env.CHROMIUM_EXECUTABLE
                ? {executablePath: process.env.CHROMIUM_EXECUTABLE}
                : {channel: "chrome"}),
            headless: true,
            args: ["--disable-background-networking"],
        });

        for (const viewport of [{width: 1366, height: 826}, {width: 320, height: 680}]) {
            await t.test(`${viewport.width}px`, async () => {
                const context = await browser.newContext({viewport, serviceWorkers: "block"});
                try {
                    const external = [];
                    const pageErrors = [];
                    await context.route("**/*", async route => {
                        const url = new URL(route.request().url());
                        if (url.origin !== origin) {
                            external.push(url.href);
                            return route.abort();
                        }
                        return route.continue();
                    });

                    const page = await context.newPage();
                    page.setDefaultTimeout(12_000);
                    page.on("pageerror", err => pageErrors.push(err.message));

                    await page.goto(`${origin}/avalon`, {waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(window.AvalonEventBridge && window.AvalonPlan));

                    // Zero extra storage written on load & zero overflow.
                    const initialChecks = await page.evaluate(async () => ({
                        localKeys: Object.keys(localStorage),
                        session: sessionStorage.length,
                        cookies: document.cookie,
                        indexes: (await indexedDB.databases()).length,
                        caches: (await caches.keys()).length,
                        moreLinks: document.querySelectorAll(".avalon-more > a").length,
                        docOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
                        rangeInputsInClock: document.querySelectorAll(".clock input[type='range']").length,
                        secondClockCount: document.querySelectorAll(".clock").length,
                    }));
                    assert.deepEqual(initialChecks.localKeys, []);
                    assert.equal(initialChecks.session, 0);
                    assert.equal(initialChecks.cookies, "");
                    assert.equal(initialChecks.indexes, 0);
                    assert.equal(initialChecks.caches, 0);
                    assert.equal(initialChecks.moreLinks, 5);
                    assert.equal(initialChecks.docOverflow, false, `Horizontal overflow at ${viewport.width}px`);
                    assert.equal(initialChecks.secondClockCount, 1, "Must keep strictly ONE timeline bar");
                    assert.ok(initialChecks.rangeInputsInClock <= 1, "Must NOT render a second range time bar");

                    // Inject synthetic weather timeline for deterministic offline checks.
                    await page.evaluate(() => {
                        window.AvalonEventBridge.setWeatherInstants([
                            "2026-12-23T20:00:00Z",
                            "2026-12-23T21:00:00Z",
                            "2026-12-23T22:00:00Z",
                            "2026-12-23T23:00:00Z",
                        ]);
                    });

                    // 1. CRITICAL: Distant event shows geometry only + next useful check time from REAL server route.
                    await page.locator("#event-list-open").click();
                    const dlg = page.locator("#event-list-dialog");
                    await dlg.waitFor({state: "visible"});
                    await dlg.getByRole("button", {name: /distant geometry-only/i}).click();
                    await dlg.waitFor({state: "hidden"});

                    await page.waitForFunction(() =>
                        document.querySelector("#event-weather-gap")?.textContent?.includes("2027-07-18T09:00:00Z"),
                    );
                    const distantState = await page.evaluate(() => ({
                        state: window.AvalonEventBridge.getState(),
                        gapText: document.querySelector("#event-weather-gap")?.textContent ?? "",
                        readoutText: document.querySelector("#event-time-readout")?.textContent ?? "",
                    }));
                    assert.equal(distantState.state.coverage.mode, "geometry-only");
                    assert.equal(distantState.state.coverage.weatherValidUtc, null);
                    assert.equal(distantState.state.coverage.clampedToNearestForecast, false);
                    assert.equal(distantState.state.coverage.fabricatedWeather, false);
                    assert.match(distantState.gapText, /Geometry only/i);
                    assert.match(distantState.gapText, /Next useful check/i);
                    assert.match(distantState.readoutText, /not clamped/i);

                    // 2. CRITICAL: Hide & reopen timeline restores EXACT distant instant.
                    const beforeHide = distantState.state.selectedInstantUtc;
                    await page.evaluate(() => { document.body.dataset.avalonTimeline = "hidden"; });
                    await page.waitForFunction(() => window.AvalonEventBridge.getState().timelineVisible === false);
                    await page.evaluate(() => { document.body.dataset.avalonTimeline = "expanded"; });
                    await page.waitForFunction(() => window.AvalonEventBridge.getState().timelineVisible === true);
                    const afterRestore = await page.evaluate(() => window.AvalonEventBridge.getState().selectedInstantUtc);
                    assert.equal(afterRestore, beforeHide, "Selected instant must restore after hide/reopen");

                    // 3. CRITICAL: In-range drive event defaults to arrival, jumps work, scrubbing does NOT mutate plan.interval.
                    const scrubCheck = await page.evaluate(() => {
                        const plan = {
                            schema_version: "avalon-observing-plan/v1",
                            plan_id: "browser-eclipse-plan",
                            event: {event_id: "solar-eclipse-total-sim", event_class: "solar-eclipse", target_id: "solar-eclipse"},
                            interval: {start_utc: "2026-12-23T21:00:00Z", end_utc: "2026-12-23T23:00:00Z", display_timezone: "America/St_Johns"},
                            observer: {setup_seconds: 1800, max_outbound_drive_seconds: 1800},
                            decision_cutoff: {cutoff_utc: "2026-12-23T20:00:00Z"},
                        };
                        window.AvalonEventBridge.setPlan(plan);
                        const before = structuredClone(window.AvalonEventBridge.getState().activePlan.interval);
                        const initialInstant = window.AvalonEventBridge.getState().selectedInstantUtc;
                        window.AvalonEventBridge.jumpTo("observe");
                        const afterObs = window.AvalonEventBridge.getState().selectedInstantUtc;
                        window.AvalonEventBridge.scrubToInstant("2026-12-23T22:00:00Z");
                        const afterScrub = window.AvalonEventBridge.getState().selectedInstantUtc;
                        window.AvalonEventBridge.jumpTo("end");
                        const afterEnd = window.AvalonEventBridge.getState().selectedInstantUtc;
                        const after = window.AvalonEventBridge.getState().activePlan.interval;
                        return {before, after, initialInstant, afterObs, afterScrub, afterEnd};
                    });
                    assert.deepEqual(scrubCheck.after, scrubCheck.before, "Scrubbing MUST NOT mutate plan.interval");
                    assert.equal(scrubCheck.initialInstant, "2026-12-23T20:30:00Z");
                    assert.equal(scrubCheck.afterObs, "2026-12-23T21:00:00Z");
                    assert.equal(scrubCheck.afterScrub, "2026-12-23T22:00:00Z");
                    assert.equal(scrubCheck.afterEnd, "2026-12-23T23:00:00Z");

                    // 4. Independent Event & Weather toggles + Cloud legend missing-vs-0%.
                    await page.locator("#toggle-event-overlay").uncheck();
                    await page.waitForFunction(() => window.AvalonEventBridge.isEventOverlayEnabled() === false);
                    assert.equal(await page.evaluate(() => window.AvalonEventBridge.isWeatherOverlayEnabled()), true);
                    await page.locator("#toggle-weather-overlay").uncheck();
                    await page.waitForFunction(() => window.AvalonEventBridge.isWeatherOverlayEnabled() === false);
                    await page.locator("#toggle-event-overlay").check();
                    await page.locator("#toggle-weather-overlay").check();

                    const legendText = await page.locator("#event-cloud-legend").textContent();
                    assert.match(legendText, /0% \(clear\)/);
                    assert.match(legendText, /Missing \/ masked/);

                    // 5. Expired aurora is hidden with explicit recheck time.
                    await page.locator("#event-list-open").click();
                    await dlg.waitFor({state: "visible"});
                    await dlg.getByRole("button", {name: /expired example/i}).click();
                    await dlg.waitFor({state: "hidden"});
                    const auroraCheck = await page.evaluate(() => ({
                        ov: window.AvalonEventBridge.getState().overlay,
                        text: document.querySelector("#event-overlay-status")?.textContent ?? "",
                    }));
                    assert.equal(auroraCheck.ov.expired, true);
                    assert.equal(auroraCheck.ov.overlayVisible, false);
                    assert.match(auroraCheck.text, /expired/i);
                    assert.match(auroraCheck.text, /recheck/i);

                    // 6. Verify no horizontal overflow on Map view with all overlays/status active.
                    const mapOverflow = await page.evaluate(() =>
                        document.documentElement.scrollWidth > document.documentElement.clientWidth,
                    );
                    assert.equal(mapOverflow, false, `Map overlay overflow at ${viewport.width}px`);

                    // 7. Verify Trip view still keeps #trip-v4-slot as article.firstElementChild
                    //    and all M6.6.1 bridge elements stay within viewport bounds.
                    await page.getByRole("button", {name: "Trip"}).click();
                    await page.waitForFunction(() => document.querySelector("article")?.firstElementChild?.id === "trip-v4-slot");
                    const bridgeFit = await page.evaluate(vw => {
                        const els = document.querySelectorAll(
                            "#event-overlay-controls, #event-timeline-strip, #event-cloud-legend, #event-list-dialog",
                        );
                        return [...els]
                            .filter(el => el.getBoundingClientRect().width > 0)
                            .every(el => el.getBoundingClientRect().right <= vw + 1);
                    }, viewport.width);
                    assert.equal(bridgeFit, true, `Bridge element overflow at ${viewport.width}px`);
                    assert.deepEqual(external, []);
                    assert.deepEqual(pageErrors, []);
                } finally {
                    await context.close();
                }
            });
        }
    } finally {
        if (browser) await browser.close();
        child.kill("SIGTERM");
        await once(child, "exit").catch(() => {});
    }
});
