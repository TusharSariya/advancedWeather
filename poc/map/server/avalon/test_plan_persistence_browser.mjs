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

const SAVED_PLANS_KEY = "avalon.m6.savedPlans.v1";
const SECRET_LON = -52.73419;
const SECRET_LAT = 47.58127;
const CUTOFF_D0 = "2027-01-11T00:00:00Z";
const CUTOFF_D1 = "2027-01-11T01:15:00Z";
const WIN_START = "2027-01-11T01:00:00Z";
const WIN_END = "2027-01-11T02:00:00Z";
const EXPIRED_TS = "2026-12-23T01:00:00Z";
const FUTURE_EXPIRY = "2027-01-11T06:00:00Z";
const NEXT_CHECK = "2027-01-11T02:30:00Z";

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
            const resp = await fetch(`${origin}/plan_persistence.mjs`);
            if (resp.ok) return {origin, child};
        } catch {
            // wait
        }
        await delay(50);
    }
    child.kill("SIGTERM");
    throw new Error("Avalon server failed to start for plan_persistence browser test");
}

function buildParkedStopRecomputeRequest(priorDecision) {
    return {
        prior_decision: priorDecision,
        stage: "parked_stop",
        location_status: "legal_parked_stop",
        decision_cutoff_utc: CUTOFF_D1,
        as_of_utc: CUTOFF_D1,
        common_window: {start_utc: WIN_START, end_utc: WIN_END},
        received_updates: [
            {
                feed: "branch-cloud",
                snapshotId: "snap-init",
                source: "synthetic-cloud",
                model: "fixture-cloud",
                field: "cloud",
                statistic: "deterministic",
                grid: "synthetic",
                initialization: "2027-01-10T23:00:00Z",
                issued: "2027-01-10T23:30:00Z",
                published: "2027-01-10T23:40:00Z",
                receipt: "2027-01-10T23:50:00Z",
                parentReceipts: ["2027-01-10T23:55:00Z"],
                expires: FUTURE_EXPIRY,
                ready: true,
                revision: "snap-init",
                validTimes: [WIN_END],
                cachedTimes: [WIN_END],
                intervals: {[WIN_END]: [WIN_START, WIN_END]},
            },
            {
                feed: "branch-cloud",
                snapshotId: "snap-upd-2110",
                source: "synthetic-cloud",
                model: "fixture-cloud",
                field: "cloud",
                statistic: "deterministic",
                grid: "synthetic",
                initialization: "2027-01-11T00:00:00Z",
                issued: "2027-01-11T00:50:00Z",
                published: "2027-01-11T01:00:00Z",
                receipt: "2027-01-11T01:08:00Z",
                parentReceipts: ["2027-01-11T01:10:00Z"],
                expires: FUTURE_EXPIRY,
                ready: true,
                revision: "snap-upd-2110",
                validTimes: [WIN_END],
                cachedTimes: [WIN_END],
                intervals: {[WIN_END]: [WIN_START, WIN_END]},
            },
        ],
        signal_config: {
            feed: "branch-cloud",
            previous_snapshot: "snap-init",
            signals: {"snap-upd-2110": "opening-update"},
            arrival: "2027-01-11T01:20:00Z",
            setup: "2027-01-11T01:25:00Z",
            end: "2027-01-11T02:00:00Z",
            action_map: {
                "opening-update": "continue",
                stale: "return",
                absent: "return",
                uninformative: "return",
            },
        },
        stop: {
            location: "synthetic legal turnout",
            decision_at: CUTOFF_D0,
            occupied_from: "2027-01-11T01:09:00Z",
            at: CUTOFF_D1,
            return_deadline: "2027-01-11T02:30:00Z",
            approach_drive_hours: "1/5",
            home_site_id: "st-johns",
            destination_site_id: "whitbourne",
            continuations: {
                return: {
                    site_id: "st-johns",
                    onward_drive_hours: "0",
                    return_drive_hours: "1/5",
                    home_at: "2027-01-11T01:27:00Z",
                    access_status: "verified_open",
                },
                continue: {
                    site_id: "whitbourne",
                    onward_drive_hours: "3/10",
                    return_drive_hours: "1/2",
                    home_at: "2027-01-11T02:26:00Z",
                    access_status: "verified_open",
                },
            },
        },
        adaptive_worlds: {
            home: "home",
            originals: ["home", "direct"],
            cases: {
                stationary: {
                    member_weights: {"fixture-member": "1"},
                    worlds: [
                        {
                            member: "fixture-member",
                            draw: "early",
                            weight: "1/2",
                            outcomes: {home: "1", direct: "0", continue: "0", return: "0"},
                            burdens: {home: {drive_hours: "0", wait_hours: "0"}, direct: {drive_hours: "1", wait_hours: "0"}},
                        },
                        {
                            member: "fixture-member",
                            draw: "late",
                            weight: "1/2",
                            outcomes: {home: "0", direct: "1", continue: "1", return: "0"},
                            burdens: {home: {drive_hours: "0", wait_hours: "0"}, direct: {drive_hours: "1", wait_hours: "0"}},
                        },
                    ],
                },
            },
        },
        prices: {preferred_drive_hours: "1", drive: "0.08", excess: "0", wait: "0.05", regret: "0"},
        switch_hurdle: "0.15",
        evidence_kind: "simulation",
        plan_mode: "simulation",
    };
}

test("Opt-in private plan save, reload GPS discard, expired reopen gate, recheck diff & delete work offline at 1366px and 320px", async t => {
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
                    const recomputePosts = [];
                    await context.route("**/*", route => {
                        const url = new URL(route.request().url());
                        if (url.origin !== origin) {
                            external.push(url.href);
                            return route.abort();
                        }
                        if (url.pathname === "/avalon/v4/recompute" && route.request().method() === "POST") {
                            recomputePosts.push(route.request().postDataJSON());
                        }
                        return route.continue();
                    });

                    const page = await context.newPage();
                    page.setDefaultTimeout(12_000);
                    page.on("pageerror", err => pageErrors.push(err.message));

                    // Mock geolocation in session (never persisted!).
                    await page.addInitScript(({lon, lat}) => {
                        Object.defineProperty(navigator, "geolocation", {
                            configurable: true,
                            value: {
                                getCurrentPosition(ok) {
                                    ok({
                                        coords: {longitude: lon, latitude: lat, accuracy: 25},
                                        timestamp: Date.now(),
                                    });
                                },
                            },
                        });
                    }, {lon: SECRET_LON, lat: SECRET_LAT});

                    await page.goto(`${origin}/avalon`, {waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(window.AvalonPlanPersistence && window.AvalonSelection));

                    // 1. Default page load: zero storage writes, zero external requests.
                    const initCheck = await page.evaluate(() => ({
                        localKeys: Object.keys(localStorage),
                        sessionLen: sessionStorage.length,
                        cookies: document.cookie,
                    }));
                    assert.deepEqual(initCheck.localKeys, []);
                    assert.equal(initCheck.sessionLen, 0);
                    assert.equal(initCheck.cookies, "");

                    // 2. CRITICAL ACCEPTANCE: Reload discards an unsaved GPS fix.
                    await page.evaluate(() => {
                        window.AvalonSelection.selectDevice([-52.73419, 47.58127], {
                            accuracyM: 25,
                            fixTimeUtc: new Date().toISOString(),
                        });
                    });
                    const withGps = await page.evaluate(() => ({
                        origin: window.AvalonSelection.current().origin,
                        localKeys: Object.keys(localStorage),
                        sessionLen: sessionStorage.length,
                    }));
                    assert.equal(withGps.origin, "device");
                    assert.deepEqual(withGps.localKeys, []);
                    assert.equal(withGps.sessionLen, 0);

                    await page.reload({waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(window.AvalonPlanPersistence && window.AvalonSelection));
                    const afterReload = await page.evaluate(() => ({
                        origin: window.AvalonSelection.current().origin,
                        localKeys: Object.keys(localStorage),
                        sessionLen: sessionStorage.length,
                        url: location.href,
                    }));
                    assert.equal(afterReload.origin, "preset", "Reload MUST discard unsaved GPS fix");
                    assert.deepEqual(afterReload.localKeys, []);
                    assert.equal(afterReload.sessionLen, 0);
                    assert.equal(afterReload.url.includes("47.581"), false);

                    // 3. Open Trip view -> #trip-v4-slot stays article.firstElementChild, panel mounted.
                    await page.getByRole("button", {name: "Trip", exact: true}).click();
                    await page.waitForFunction(() => Boolean(document.querySelector("#plan-persistence-panel")));
                    const tripDom = await page.evaluate(() => {
                        const vw = document.documentElement.clientWidth;
                        const panel = document.querySelector("#plan-persistence-panel");
                        const pr = panel?.getBoundingClientRect();
                        const panelOffenders = panel
                            ? [...panel.querySelectorAll("*")]
                                .filter(el => el.getBoundingClientRect().right > vw + 1)
                                .slice(0, 8)
                                .map(el => `${el.tagName}#${el.id}.${el.className}(${Math.round(el.getBoundingClientRect().right)}>${vw})`)
                            : [];
                        return {
                            firstChildId: document.querySelector("article")?.firstElementChild?.id,
                            panelOverflow: Boolean(pr && pr.right > vw + 1) || panelOffenders.length > 0,
                            panelRight: pr ? Math.round(pr.right) : 0,
                            clientWidth: vw,
                            panelOffenders,
                        };
                    });
                    assert.equal(tripDom.firstChildId, "trip-v4-slot");
                    assert.equal(tripDom.panelOverflow, false, `plan-persistence-panel overflow at ${viewport.width}px: ${JSON.stringify(tripDom)}`);

                    // 4. Opt-in save WITH active device GPS fix -> raw coordinates redacted!
                    await page.evaluate(({lon, lat, expiredTs, nextCheck, cutoffD0}) => {
                        window.AvalonSelection.selectDevice([lon, lat], {
                            accuracyM: 25,
                            fixTimeUtc: new Date().toISOString(),
                        });
                        window.AvalonPlanPersistence.saveCurrentPlan({
                            label: "Expired Whitbourne plan",
                            decision: {
                                schema_version: "avalon-v4-frozen-decision/v1",
                                decision_id: "v4dec-751-initial-departure",
                                parent_decision_id: null,
                                revision_index: 0,
                                decision_cutoff_utc: cutoffD0,
                                status: "abstain",
                                action: "abstain",
                                recommended_site_id: null,
                                recommended_policy_id: null,
                                margin_range: [-1.08, 0.92],
                                drive_hours: 0.0,
                                wait_hours: 0.0,
                                common_window: {start_utc: "2027-01-11T01:00:00Z", end_utc: "2027-01-11T02:00:00Z"},
                                evidence_kind: "simulation",
                                has_simulation: true,
                                reasons: ["timing_weights_unknown"],
                                received_snapshot_ids: ["snap-init"],
                                probability_claim_status: "uncalibrated-withheld",
                                silent_fallback_permitted: false,
                                weather_schedule: {
                                    expires_utc: expiredTs,
                                    next_useful_check_utc: nextCheck,
                                    next_useful_check_provider: "HRDPS",
                                },
                            },
                            expiresUtc: expiredTs,
                            nextUsefulCheckUtc: nextCheck,
                            nextUsefulCheckProvider: "HRDPS",
                            privacyNoticeAck: true,
                        });
                    }, {lon: SECRET_LON, lat: SECRET_LAT, expiredTs: EXPIRED_TS, nextCheck: NEXT_CHECK, cutoffD0: CUTOFF_D0});

                    const savedRaw = await page.evaluate(key => localStorage.getItem(key), SAVED_PLANS_KEY);
                    assert.ok(savedRaw);
                    assert.equal(savedRaw.includes("-52.734"), false, "Raw lon must never persist");
                    assert.equal(savedRaw.includes("47.581"), false, "Raw lat must never persist");
                    assert.match(savedRaw, /"requires_location_reconfirm":true/);
                    assert.match(savedRaw, /"probability_claim_status":"uncalibrated-withheld"/);

                    // 5. CRITICAL ACCEPTANCE: Reload -> reopen expired plan -> advice withheld until Refresh/Recheck!
                    await page.reload({waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(window.AvalonPlanPersistence));
                    await page.getByRole("button", {name: "Trip", exact: true}).click();
                    await page.waitForFunction(() => Boolean(document.querySelector("#pp-saved-list")));

                    // Reopen saved expired plan.
                    await page.locator('#pp-saved-list [data-action="reopen"]').first().click();
                    await page.waitForFunction(() => Boolean(document.querySelector("#pp-expiry-gate")));
                    const gateCheck = await page.evaluate(() => ({
                        requiresRefresh: document.querySelector("#pp-active-plan")?.dataset.requiresRefresh,
                        adviceWithheld: document.querySelector("#pp-active-plan")?.dataset.adviceWithheld,
                        gateText: document.querySelector("#pp-expiry-gate")?.innerText ?? "",
                        reconfirmVisible: Boolean(document.querySelector('[data-testid="pp-location-reconfirm"]')),
                        hasDepartureCta: Boolean(document.querySelector("#tdv-departure-cta")),
                        hasItinerary: Boolean(document.querySelector("#tdv-itinerary")),
                        nextCheckText: document.querySelector('[data-testid="pp-next-check"]')?.innerText ?? "",
                    }));
                    assert.equal(gateCheck.requiresRefresh, "true");
                    assert.equal(gateCheck.adviceWithheld, "true");
                    assert.equal(gateCheck.hasDepartureCta, false, "Expired reopened plan MUST hide departure CTA");
                    assert.equal(gateCheck.hasItinerary, false, "Expired reopened plan MUST hide itinerary");
                    assert.equal(gateCheck.reconfirmVisible, true, "Must prompt user to re-confirm session-only location");
                    assert.match(gateCheck.gateText, /Refresh required/i);
                    assert.match(gateCheck.nextCheckText, /NST|NDT/);

                    // 6. Wire recheck builder and click "Refresh / Recheck now" -> hits REAL POST /avalon/v4/recompute!
                    const sampleReq = buildParkedStopRecomputeRequest({});
                    await page.evaluate(reqTemplate => {
                        window.AvalonPlanPersistence.setRecheckRequestBuilder(({priorDecision}) => ({
                            ...reqTemplate,
                            prior_decision: priorDecision,
                        }));
                    }, sampleReq);
                    await page.locator("#pp-recheck-stage").selectOption("parked_stop");
                    await page.locator("#pp-recheck-btn").click();
                    await page.waitForFunction(() => document.querySelectorAll("#pp-decision-history .pp-rev-card").length === 2);

                    assert.equal(recomputePosts.length, 1);
                    const postRecheck = await page.evaluate(() => {
                        const vw = document.documentElement.clientWidth;
                        const panel = document.querySelector("#plan-persistence-panel");
                        const pr = panel?.getBoundingClientRect();
                        return {
                            preservedBadge: Boolean(document.querySelector('[data-testid="pp-prior-preserved"]')),
                            diffText: document.querySelector('[data-testid="pp-revision-diff"]')?.innerText ?? "",
                            histCount: document.querySelectorAll("#pp-decision-history .pp-rev-card").length,
                            d0Id: document.querySelector("#pp-decision-history .pp-rev-card[data-revision-index='0']")?.dataset.decisionId,
                            d1Id: document.querySelector("#pp-decision-history .pp-rev-card[data-revision-index='1']")?.dataset.decisionId,
                            panelOverflow: Boolean(pr && pr.right > vw + 1),
                        };
                    });
                    assert.equal(postRecheck.preservedBadge, true, "prior_decision_preserved badge must show");
                    assert.equal(postRecheck.histCount, 2);
                    assert.equal(postRecheck.d0Id, "v4dec-751-initial-departure");
                    assert.match(postRecheck.d1Id, /^v4rec-/);
                    assert.match(postRecheck.diffText, /snap-upd-2110/);
                    assert.match(postRecheck.diffText, /Action changed:/i);
                    assert.equal(postRecheck.panelOverflow, false);

                    // 7. CRITICAL ACCEPTANCE: Delete clears ALL retained plan data (storage key removed completely).
                    await page.locator('#pp-saved-list [data-action="delete"]').first().click();
                    await page.waitForFunction(() => Boolean(document.querySelector('[data-testid="pp-empty"]')));
                    const afterDelete = await page.evaluate(key => ({
                        hasKey: localStorage.getItem(key) !== null,
                        localKeys: Object.keys(localStorage),
                        savedCount: window.AvalonPlanPersistence.getState().savedPlans.length,
                    }), SAVED_PLANS_KEY);
                    assert.equal(afterDelete.hasKey, false);
                    assert.deepEqual(afterDelete.localKeys, []);
                    assert.equal(afterDelete.savedCount, 0);

                    // Reload confirms zero retained plan data survives.
                    await page.reload({waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(window.AvalonPlanPersistence));
                    const postDeleteReload = await page.evaluate(() => ({
                        localKeys: Object.keys(localStorage),
                        savedCount: window.AvalonPlanPersistence.getState().savedPlans.length,
                    }));
                    assert.deepEqual(postDeleteReload.localKeys, []);
                    assert.equal(postDeleteReload.savedCount, 0);

                    // 8. Negative case: corrupt localStorage JSON is rejected cleanly (NO silent fallback).
                    await page.evaluate(key => localStorage.setItem(key, "{corrupt-json"), SAVED_PLANS_KEY);
                    await page.reload({waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(window.AvalonPlanPersistence));
                    await page.getByRole("button", {name: "Trip", exact: true}).click();
                    await page.waitForFunction(() => Boolean(document.querySelector('[data-testid="pp-storage-error"]')));
                    const errText = await page.locator('[data-testid="pp-storage-error"]').innerText();
                    assert.match(errText, /corrupt/i);
                    await page.locator("#pp-clear-corrupt-btn").click();
                    await page.waitForFunction(() => Boolean(document.querySelector('[data-testid="pp-empty"]')));
                    assert.deepEqual(await page.evaluate(() => Object.keys(localStorage)), []);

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
