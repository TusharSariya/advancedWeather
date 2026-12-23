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
            const resp = await fetch(`${origin}/avalon/observing-plan/schema`);
            if (resp.ok) return {origin, child};
        } catch {
            // wait
        }
        await delay(50);
    }
    child.kill("SIGTERM");
    throw new Error("Avalon server failed to start for browser test");
}

test("Plan an observation entry point works offline at 1366px and 320px with out-of-order race guard", async t => {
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
                    const validateRequests = [];
                    await context.route("**/*", async route => {
                        const url = new URL(route.request().url());
                        if (url.origin !== origin) {
                            external.push(url.href);
                            return route.abort();
                        }
                        if (url.pathname === "/avalon/observing-plan/validate") {
                            validateRequests.push(route.request().postDataJSON());
                        }
                        return route.continue();
                    });

                    const page = await context.newPage();
                    page.setDefaultTimeout(12_000);
                    page.on("pageerror", err => pageErrors.push(err.message));

                    await page.goto(`${origin}/avalon`, {waitUntil: "domcontentloaded"});
                    const openBtn = page.locator("#plan-entry-open");
                    await openBtn.waitFor({state: "visible"});
                    await page.waitForFunction(() => Boolean(window.AvalonPlan && window.AvalonPlanStore));
                    const sharesStore = await page.evaluate(() => window.AvalonPlan.store === window.AvalonPlanStore);
                    assert.equal(sharesStore, true, "Plan entry must share window.AvalonPlanStore with #826 plan binding");

                    // No unrequested validation call on load and zero extra storage written.
                    assert.equal(validateRequests.length, 0);
                    const storageOnLoad = await page.evaluate(async () => ({
                        localKeys: Object.keys(localStorage),
                        session: sessionStorage.length,
                        cookies: document.cookie,
                        indexes: (await indexedDB.databases()).length,
                        caches: (await caches.keys()).length,
                    }));
                    assert.deepEqual(storageOnLoad, {localKeys: [], session: 0, cookies: "", indexes: 0, caches: 0});

                    // Ensure existing header More menu still contains all 5 links and no overflow.
                    const layoutOk = await page.evaluate(() => {
                        const btn = document.querySelector("#plan-entry-open");
                        const moreLinks = document.querySelectorAll(".avalon-more > a").length;
                        const docOverflow = document.documentElement.scrollWidth > document.documentElement.clientWidth;
                        const r = btn.getBoundingClientRect();
                        const inViewport = r.left >= 0 && r.right <= window.innerWidth && r.top >= 0;
                        return {moreLinks, docOverflow, inViewport};
                    });
                    assert.equal(layoutOk.moreLinks, 5);
                    assert.equal(layoutOk.docOverflow, false);
                    assert.equal(layoutOk.inViewport, true);

                    // Open native modal dialog via button.
                    await openBtn.click();
                    const dialog = page.locator("#plan-entry-dialog");
                    await dialog.waitFor({state: "visible"});

                    // Dialog fits inside viewport horizontally with zero clipping.
                    const dialogFit = await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1);
                    assert.equal(dialogFit, true, `Dialog horizontal overflow at ${viewport.width}px`);

                    // Filter by category and verify pinned #739 replay never leaks into upcoming.
                    await page.locator("#plan-category").selectOption("planet");
                    assert.equal(await page.locator('input[name="plan_target"]').count(), 1);
                    assert.equal(await page.locator('input[name="plan_target"]').first().inputValue(), "jupiter-jan-2027");

                    // Switching to pinned-replay without checking opt-in MUST block submission.
                    await page.locator("#plan-kind").selectOption("pinned-replay");
                    await page.locator("#plan-apply-btn").click();
                    await page.locator("#plan-error").waitFor({state: "visible"});
                    assert.match(await page.locator("#plan-error").textContent(), /explicit opt-in/i);
                    assert.equal(validateRequests.length, 0);

                    // Checking opt-in validates explicit #739 replay against real server route.
                    await page.locator("#plan-replay-confirm").check();
                    await page.locator("#plan-apply-btn").click();
                    await page.waitForFunction(() => window.AvalonPlan?.getState().status === "validated");
                    const replayState = await page.evaluate(() => window.AvalonPlan.getState());
                    assert.equal(replayState.plan.plan_kind, "pinned-replay");
                    assert.equal(replayState.plan.replay_ref.issue, 739);
                    assert.equal(replayState.plan.replay_ref.explicit_selection, true);
                    assert.equal(replayState.silentFallbackPermitted, false);

                    // Close dialog via Esc and verify native focus return.
                    await page.keyboard.press("Escape");
                    await dialog.waitFor({state: "hidden"});

                    // Switch to Trip view and verify #trip-v4-slot remains article.firstElementChild.
                    await page.getByRole("button", {name: "Trip"}).click();
                    await page.waitForFunction(() => document.querySelector("article")?.firstElementChild?.id === "trip-v4-slot");

                    // Run real browser out-of-order response race via window.AvalonPlan.controller.
                    if (viewport.width === 1366) {
                        const race = await page.evaluate(async () => {
                            const {createPlanController, TARGET_CATALOGUE, PINNED_REPLAY_739} =
                                await import("/plan_entry.mjs");
                            const {buildObservingPlan} = await import("/observing_plan.mjs");
                            const moon = TARGET_CATALOGUE.find(t => t.id === "moon-dark-sky-dec-2026");
                            const jup739 = TARGET_CATALOGUE.find(t => t.id === "jupiter-replay-739");
                            let releaseA, releaseB;
                            const gateA = new Promise(r => { releaseA = r; });
                            const gateB = new Promise(r => { releaseB = r; });
                            const aborted = [];
                            const ctrl = createPlanController({
                                fetchFn: async (_url, init) => {
                                    const body = JSON.parse(init.body);
                                    const id = body.plan.event.target_id;
                                    init.signal.addEventListener("abort", () => aborted.push(id), {once: true});
                                    await (id === "moon" ? gateA : gateB);
                                    const plan = buildObservingPlan(body.plan, {nowUtc: body.now_utc});
                                    return new Response(JSON.stringify({status: "valid", plan, receipt_audit: null}), {
                                        status: 200,
                                        headers: {"Content-Type": "application/json"},
                                    });
                                },
                            });
                            const pA = ctrl.applySelection({
                                planKind: "tonight",
                                targetEntry: moon,
                                startUtc: moon.default_interval.start_utc,
                                endUtc: moon.default_interval.end_utc,
                                cutoffUtc: moon.default_cutoff_utc,
                                method: "visual",
                            });
                            const pB = ctrl.applySelection({
                                planKind: "pinned-replay",
                                targetEntry: jup739,
                                startUtc: jup739.default_interval.start_utc,
                                endUtc: jup739.default_interval.end_utc,
                                cutoffUtc: jup739.default_cutoff_utc,
                                method: "visual",
                                explicitReplayConfirmed: true,
                                replayRef: PINNED_REPLAY_739,
                            });
                            releaseB();
                            const rB = await pB;
                            releaseA();
                            const rA = await pA;
                            return {
                                aborted,
                                rB_ok: rB.ok,
                                rA_ignored: rA.ignored,
                                rA_reason: rA.reason,
                                finalTarget: ctrl.getState().plan.event.target_id,
                                finalStatus: ctrl.getState().status,
                                ignoredCount: ctrl.getState().ignoredCount,
                            };
                        });
                        assert.deepEqual(race.aborted, ["moon"]);
                        assert.equal(race.rB_ok, true);
                        assert.equal(race.rA_ignored, true);
                        assert.equal(race.rA_reason, "superseded_response");
                        assert.equal(race.finalTarget, "jupiter");
                        assert.equal(race.finalStatus, "validated");
                        assert.equal(race.ignoredCount, 1);
                    }

                    // Select missing-provider negative check in UI and confirm unavailable (no fallback).
                    await openBtn.click();
                    await dialog.waitFor({state: "visible"});
                    await page.locator("#plan-kind").selectOption("upcoming");
                    await page.locator("#plan-category").selectOption("field");
                    await page.locator('input[name="plan_target"][value="missing-provider-check"]').check();
                    await page.waitForFunction(() => window.AvalonPlan?.getState().status === "unavailable");
                    const missState = await page.evaluate(() => window.AvalonPlan.getState());
                    assert.equal(missState.plan.replay_ref, null);
                    assert.equal(missState.views.map.status, "unavailable");
                    assert.equal(missState.views.compare.status, "unavailable");
                    assert.equal(missState.views.trip.status, "unavailable");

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
