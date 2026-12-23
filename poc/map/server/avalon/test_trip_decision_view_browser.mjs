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

const CUTOFF = "2026-12-23T21:00:00Z";
const WIN_START = "2026-12-23T22:00:00Z";
const WIN_END = "2026-12-23T23:00:00Z";
const DEPART = "2026-12-23T21:25:00Z";
const RETURN_DEADLINE = "2026-12-24T01:00:00Z";
const NEXT_CHECK = "2026-12-24T01:30:00Z";
const SECRET_COORD = [-52.73419, 47.58127];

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
            const resp = await fetch(`${origin}/trip_decision_view.mjs`);
            if (resp.ok) return {origin, child};
        } catch {
            // wait
        }
        await delay(50);
    }
    child.kill("SIGTERM");
    throw new Error("Avalon server failed to start for trip_decision_view browser test");
}

function buildLiveDecisionRequest({
    originSiteId = "st-johns",
    awayAccess = "verified_open",
    homeOutcome = "0",
    driveOutcome = "1",
    includeWait = false,
} = {}) {
    const options = [
        {
            policy_id: "home",
            site_id: originSiteId,
            kind: "stay",
            outbound_seconds: 0,
            return_seconds: 0,
            wait_seconds: 0,
            setup_seconds: 60,
            packup_seconds: 60,
            depart_utc: WIN_START,
            return_deadline_utc: RETURN_DEADLINE,
            access_status: "verified_open",
            evidence_kind: "simulation",
        },
        {
            policy_id: "drive",
            site_id: "whitbourne",
            kind: "drive",
            outbound_seconds: 1800,
            return_seconds: 1800,
            wait_seconds: 0,
            setup_seconds: 300,
            packup_seconds: 300,
            max_outbound_drive_seconds: 3600,
            depart_utc: DEPART,
            return_deadline_utc: RETURN_DEADLINE,
            access_status: awayAccess,
            evidence_kind: "simulation",
        },
    ];
    const outcomes = {home: homeOutcome, drive: driveOutcome};
    if (includeWait) {
        options.push({
            policy_id: "wait",
            site_id: originSiteId,
            kind: "wait",
            outbound_seconds: 0,
            return_seconds: 0,
            wait_seconds: 900,
            setup_seconds: 60,
            packup_seconds: 60,
            depart_utc: WIN_START,
            return_deadline_utc: RETURN_DEADLINE,
            access_status: "verified_open",
            evidence_kind: "simulation",
        });
        outcomes.wait = "1";
    }
    return {
        decision_cutoff_utc: CUTOFF,
        as_of_utc: CUTOFF,
        common_window: {start_utc: WIN_START, end_utc: WIN_END},
        home_policy_id: "home",
        evidence_kind: "simulation",
        plan_mode: "simulation",
        path_models: ["stationary"],
        prices: {preferred_drive_hours: "1", drive: "0.08", excess: "0", wait: "0", regret: "0"},
        switch_hurdle: "0.15",
        options,
        hypotheses: {
            stationary: {
                member_weights: {"m1": "1"},
                worlds: [{member: "m1", draw: "clear", weight: "1", outcomes}],
            },
        },
        metadata: {origin_site_id: originSiteId},
    };
}

function rectsOverlap(a, b, tolerance = 2) {
    if (!a || !b || a.width <= 0 || a.height <= 0 || b.width <= 0 || b.height <= 0) return false;
    return !(
        a.right <= b.left + tolerance ||
        a.left >= b.right - tolerance ||
        a.bottom <= b.top + tolerance ||
        a.top >= b.bottom - tolerance
    );
}

test("Live V4 Trip decision & Design A compact map explanation work offline at 1366px and 320px", async t => {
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
                    const decisionPosts = [];
                    await context.route("**/*", route => {
                        const url = new URL(route.request().url());
                        if (url.origin !== origin) {
                            external.push(url.href);
                            return route.abort();
                        }
                        if (url.pathname === "/avalon/v4/live-decision" && route.request().method() === "POST") {
                            decisionPosts.push(route.request().postDataJSON());
                        }
                        return route.continue();
                    });

                    const page = await context.newPage();
                    page.setDefaultTimeout(12_000);
                    page.on("pageerror", err => pageErrors.push(err.message));
                    await page.addInitScript(() => {
                        const originalNow = Date.now;
                        Date.now = () => originalNow() + (window.testClockJump ?? 0);
                    });

                    await page.goto(`${origin}/avalon`, {waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(
                        window.AvalonTripDecision && window.AvalonSiteAlternatives &&
                        window.AvalonEventBridge && window.AvalonPlanStore,
                    ));

                    // 1. Zero silent fixture fetches, zero storage writes, compact explainer visible on Map view.
                    const initial = await page.evaluate(async () => ({
                        explainerVisible: (() => {
                            const el = document.querySelector("#trip-map-explainer");
                            if (!el) return false;
                            const r = el.getBoundingClientRect();
                            return r.width > 0 && r.height > 0;
                        })(),
                        explainerText: document.querySelector("#trip-map-explainer")?.innerText ?? "",
                        localKeys: Object.keys(localStorage),
                        sessionLen: sessionStorage.length,
                        docOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
                    }));
                    assert.equal(initial.explainerVisible, true, "Compact map explainer must be visible when Trip is collapsed");
                    assert.match(initial.explainerText, /not a success probability/i);
                    assert.equal(decisionPosts.length, 0, "No silent fixture fetch on page load");
                    assert.deepEqual(initial.localKeys, []);
                    assert.equal(initial.sessionLen, 0);
                    assert.equal(initial.docOverflow, false);

                    // 2. Evaluate real live V4 DRIVE decision via POST /avalon/v4/live-decision.
                    const driveReq = buildLiveDecisionRequest({originSiteId: "st-johns", awayAccess: "verified_open"});
                    await page.evaluate(async req => {
                        window.AvalonTripDecision.setComparison({
                            metric: "cloud_pp",
                            siteLabel: "Whitbourne",
                            homeLabel: "St. John’s",
                            siteValue: 82.8,
                            homeValue: 99.0,
                            validUtc: "2026-12-23T22:00:00Z",
                            source: "HRDPS total cloud",
                            evidenceKind: "retained",
                        });
                        await window.AvalonTripDecision.evaluate(req, {
                            originSiteId: "st-johns",
                            lookDirections: {
                                whitbourne: {azimuth_deg: 210.5, altitude_deg: 28.0, status: "clear"},
                            },
                        });
                        window.AvalonTripDecision.controller.setInspectedSite("alt-west-sim", "West Turnout (Sim)");
                    }, driveReq);

                    assert.equal(decisionPosts.length, 1);

                    // Design A check WITH Trip collapsed: grounded cloud pp diff, distinct V4 choice vs inspecting!
                    const mapDrive = await page.evaluate(() => {
                        const card = document.querySelector("#trip-map-explainer");
                        const rect = card.getBoundingClientRect();
                        const overlaps = [];
                        for (const sel of ["header", ".zoom", ".avalon-layers", ".plan-entry-bar", ".event-overlay-controls", ".alt-dock", ".clock"]) {
                            const other = document.querySelector(sel);
                            if (!other) continue;
                            const or = other.getBoundingClientRect();
                            if (or.width <= 0 || or.height <= 0) continue;
                            const hit = !(rect.right <= or.left + 2 || rect.left >= or.right - 2 || rect.bottom <= or.top + 2 || rect.top >= or.bottom - 2);
                            if (hit) overlaps.push({sel, card: {t: rect.top, b: rect.bottom, l: rect.left, r: rect.right}, other: {t: or.top, b: or.bottom, l: or.left, r: or.right}});
                        }
                        return {
                            action: card.dataset.action,
                            text: card.innerText,
                            v4Choice: card.querySelector('[data-role="v4-choice"]')?.textContent ?? "",
                            inspected: card.querySelector('[data-role="inspected-site"]')?.textContent ?? "",
                            comparison: card.querySelector('[data-role="same-time-comparison"]')?.textContent ?? "",
                            overlaps,
                            docOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
                        };
                    });
                    assert.equal(mapDrive.action, "drive");
                    assert.match(mapDrive.v4Choice, /V4 choice:.*Whitbourne/);
                    assert.match(mapDrive.inspected, /Inspecting:.*West Turnout/);
                    assert.match(mapDrive.comparison, /82\.8%.*99\.0%.*−16\.2 pp/);
                    assert.match(mapDrive.text, /not a success probability/i);
                    assert.equal(mapDrive.docOverflow, false);
                    assert.deepEqual(mapDrive.overlaps, [], `Map explainer overlapped controls at ${viewport.width}px: ${JSON.stringify(mapDrive.overlaps)}`);

                    // 3. Open Trip drawer -> verify #trip-v4-slot stays firstElementChild AND full itinerary + evidence links appear.
                    await page.getByRole("button", {name: "Trip"}).click();
                    await page.waitForFunction(() => Boolean(document.querySelector("#trip-decision-panel")));
                    const tripCheck = await page.evaluate(() => ({
                        firstChildId: document.querySelector("article")?.firstElementChild?.id,
                        hasItinerary: Boolean(document.querySelector("#tdv-itinerary")),
                        hasDepartureCta: Boolean(document.querySelector("#tdv-departure-cta")),
                        hasEvidenceLinks: document.querySelectorAll("#trip-decision-panel .tdv-evidence-link").length,
                        hasEvidenceLedger: Boolean(document.querySelector("#tdv-evidence-index")),
                        text: document.querySelector("#trip-decision-panel")?.innerText ?? "",
                    }));
                    assert.equal(tripCheck.firstChildId, "trip-v4-slot", "#trip-v4-slot must stay article.firstElementChild");
                    assert.equal(tripCheck.hasItinerary, true);
                    assert.equal(tripCheck.hasDepartureCta, true);
                    assert.ok(tripCheck.hasEvidenceLinks >= 2);
                    assert.equal(tripCheck.hasEvidenceLedger, true);
                    assert.match(tripCheck.text, /Leave by/);
                    assert.match(tripCheck.text, /Arrival/);
                    assert.match(tripCheck.text, /Setup/);
                    assert.match(tripCheck.text, /Viewing interval/);
                    assert.match(tripCheck.text, /210\.5°/);
                    assert.match(tripCheck.text, /Return/);
                    assert.match(tripCheck.text, /Ranked alternatives/i);
                    assert.match(tripCheck.text, /Separate from #739 pinned replay/i);

                    // 4. Critical acceptance check: Unknown access hides unsupported departure advice & shows missing evidence!
                    const unkReq = buildLiveDecisionRequest({originSiteId: "st-johns", awayAccess: "unknown"});
                    await page.evaluate(async req => {
                        await window.AvalonTripDecision.evaluate(req, {originSiteId: "st-johns"});
                    }, unkReq);
                    const unkTrip = await page.evaluate(() => ({
                        action: document.querySelector("#trip-decision-panel .tdv-action-card")?.dataset.action,
                        hasItinerary: Boolean(document.querySelector("#tdv-itinerary")),
                        hasDepartureCta: Boolean(document.querySelector("#tdv-departure-cta")),
                        hasWithheld: Boolean(document.querySelector("#tdv-departure-withheld")),
                        text: document.querySelector("#trip-decision-panel")?.innerText ?? "",
                    }));
                    assert.equal(unkTrip.action, "abstain");
                    assert.equal(unkTrip.hasItinerary, false, "Unknown access MUST hide itinerary");
                    assert.equal(unkTrip.hasDepartureCta, false, "Unknown access MUST hide departure CTA");
                    assert.equal(unkTrip.hasWithheld, true);
                    assert.match(unkTrip.text, /access is unknown/i);

                    // 5. Critical acceptance check: Changing origin reruns POST /avalon/v4/live-decision!
                    await page.evaluate(({nextCheck}) => {
                        window.AvalonTripDecision.setRequestBuilder(({originSiteId}) => ({
                            decision_cutoff_utc: "2026-12-23T21:00:00Z",
                            as_of_utc: "2026-12-23T21:00:00Z",
                            common_window: {start_utc: "2026-12-23T22:00:00Z", end_utc: "2026-12-23T23:00:00Z"},
                            home_policy_id: "home",
                            evidence_kind: "simulation",
                            plan_mode: "simulation",
                            path_models: ["stationary"],
                            prices: {preferred_drive_hours: "1", drive: "0.08", excess: "0", wait: "0", regret: "0"},
                            switch_hurdle: "0.15",
                            options: [
                                {
                                    policy_id: "home",
                                    site_id: originSiteId ?? "st-johns",
                                    kind: "stay",
                                    outbound_seconds: 0,
                                    return_seconds: 0,
                                    wait_seconds: 0,
                                    setup_seconds: 60,
                                    packup_seconds: 60,
                                    depart_utc: "2026-12-23T22:00:00Z",
                                    return_deadline_utc: "2026-12-24T01:00:00Z",
                                    access_status: "verified_open",
                                    evidence_kind: "simulation",
                                },
                                {
                                    policy_id: "wait",
                                    site_id: originSiteId ?? "st-johns",
                                    kind: "wait",
                                    outbound_seconds: 0,
                                    return_seconds: 0,
                                    wait_seconds: 900,
                                    setup_seconds: 60,
                                    packup_seconds: 60,
                                    depart_utc: "2026-12-23T22:00:00Z",
                                    return_deadline_utc: "2026-12-24T01:00:00Z",
                                    access_status: "verified_open",
                                    evidence_kind: "simulation",
                                },
                            ],
                            hypotheses: {
                                stationary: {
                                    member_weights: {"m1": "1"},
                                    worlds: [{member: "m1", draw: "clear", weight: "1", outcomes: {home: "0", wait: "1"}}],
                                },
                            },
                            metadata: {origin_site_id: originSiteId ?? "st-johns", expires_utc: "2026-12-23T21:10:00Z", next_check_utc: nextCheck},
                        }));
                        // Simulate origin change via AvalonPlanChange event.
                        const plan = window.AvalonPlanStore.current();
                        document.dispatchEvent(new CustomEvent("avalon:planchange", {
                            detail: {
                                plan: {...plan, revision: "rev-origin-2", origin: {...plan.origin, site_id: "whitbourne"}},
                                changedFields: ["origin.site_id"],
                                invalidatedViews: ["map", "compare", "trip"],
                            },
                        }));
                    }, {nextCheck: NEXT_CHECK});
                    await page.waitForFunction(() => window.AvalonTripDecision.getState().decision?.action === "wait");
                    assert.equal(decisionPosts.length, 3, "Origin change must trigger a fresh live-decision POST");
                    assert.equal(decisionPosts.at(-1).metadata.origin_site_id, "whitbourne");

                    // 6. Verify equal prominence of wait / stay / abstain + eclipse phase on Map view.
                    await page.getByRole("button", {name: "Map"}).click();
                    await page.waitForFunction(() => document.body.dataset.avalonView === "map");
                    await page.evaluate(() => {
                        window.AvalonTripDecision.setComparison({
                            metric: "eclipse_phase",
                            siteLabel: "Whitbourne",
                            homeLabel: "St. John’s",
                            sitePhase: "Total",
                            homePhase: "Partial",
                            validUtc: "2026-08-12T17:45:00Z",
                            evidenceKind: "provider",
                        });
                    });
                    const waitMap = await page.evaluate(() => ({
                        action: document.querySelector("#trip-map-explainer")?.dataset.action,
                        badge: document.querySelector('[data-testid="tme-action-badge"]')?.textContent ?? "",
                        comp: document.querySelector('[data-role="same-time-comparison"]')?.textContent ?? "",
                    }));
                    assert.equal(waitMap.action, "wait");
                    assert.match(waitMap.badge, /Wait/);
                    assert.match(waitMap.comp, /Total at Whitbourne vs Partial at St\. John’s eclipse/);

                    // 7. Clock-driven expiry (pageshow) immediately clears stale advice and shows next weather check time!
                    await page.evaluate(nextCheck => {
                        const base = window.AvalonTripDecision.getState().decision;
                        window.AvalonTripDecision.applyDecision({
                            ...base,
                            weather_schedule: {
                                state: "current",
                                expires_utc: new Date(Date.now() + 60_000).toISOString(),
                                next_useful_check_utc: nextCheck,
                                next_useful_check_provider: "HRDPS",
                                network_fetches: 0,
                                stale_providers: [],
                                expired_providers: [],
                            },
                        });
                        window.testClockJump = 5 * 60_000;
                        window.dispatchEvent(new Event("pageshow"));
                    }, NEXT_CHECK);
                    const expMap = await page.evaluate(() => ({
                        action: document.querySelector("#trip-map-explainer")?.dataset.action,
                        depLine: document.querySelector('[data-role="departure-summary"]'),
                        text: document.querySelector("#trip-map-explainer")?.innerText ?? "",
                    }));
                    assert.equal(expMap.action, "cleared");
                    assert.equal(expMap.depLine, null);
                    assert.match(expMap.text, /Expired/i);
                    assert.match(expMap.text, /Next check:/i);
                    assert.match(expMap.text, /NST|NDT/);
                    await page.evaluate(() => { window.testClockJump = 0; });

                    // 8. Privacy, uncalibrated probability, overflow, zero external requests.
                    const audit = await page.evaluate(secret => {
                        const text = document.body.innerText;
                        const url = location.href;
                        const stateStr = JSON.stringify(window.AvalonTripDecision.getState());
                        const leaks = secret.some(v => {
                            const tok = v.toFixed(4);
                            return text.includes(tok) || url.includes(tok) || stateStr.includes(tok);
                        });
                        const uncal = /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i.test(text);
                        const docOverflow = document.documentElement.scrollWidth > document.documentElement.clientWidth;
                        return {leaks, uncal, docOverflow};
                    }, SECRET_COORD);
                    assert.equal(audit.leaks, false);
                    assert.equal(audit.uncal, false);
                    assert.equal(audit.docOverflow, false);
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
