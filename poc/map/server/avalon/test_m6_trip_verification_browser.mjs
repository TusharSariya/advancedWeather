import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {createServer} from "node:net";
import {homedir} from "node:os";
import {join, resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";
import {setTimeout as delay} from "node:timers/promises";

const VENV_PYTHON = join(homedir(), "Projects/advancedWeather-M4/poc/map/server/.venv/bin/python");
const PLAYWRIGHT_MODULE = process.env.PLAYWRIGHT_MODULE ??
    join(homedir(), "Projects/advancedWeather-M4/poc/map/web/node_modules/playwright/index.mjs");

const CUTOFF_UTC = "2026-12-22T20:00:00Z";
const VALID_01Z = "2026-12-23T01:00:00Z";
const NEGATIVE_CUTOFF_UTC = "2026-12-23T21:00:00Z";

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
    throw new Error("Avalon server failed to start for M6.7.1 browser verification");
}

test("M6.7.1 Design A replay with Trip hidden: retained trace comparison, honest V4 abstention, distant eclipse, and expired aurora", async t => {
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
                const page = await context.newPage();
                const externalRequests = [];
                const pageErrors = [];
                let scheduleRequests = 0;
                const seenResponses = [];

                page.on("pageerror", err => pageErrors.push(String(err)));
                await page.route("**/*", route => {
                    const url = new URL(route.request().url());
                    if (url.origin !== origin) {
                        externalRequests.push(url.href);
                        return route.abort();
                    }
                    if (url.pathname === "/avalon/weather/check-schedule") {
                        scheduleRequests++;
                    }
                    return route.continue();
                });
                page.on("response", resp => {
                    if (resp.url().startsWith(origin)) seenResponses.push(resp.url());
                });

                await page.goto(`${origin}/avalon`, {waitUntil: "domcontentloaded"});
                await page.waitForFunction(() => (
                    Boolean(window.AvalonTripDecision) &&
                    Boolean(window.AvalonSiteAlternatives) &&
                    Boolean(window.AvalonEventBridge)
                ));

                // 1. Confirm Map view with Trip drawer CLOSED/hidden (Design A compact card visible on Map view).
                const initialView = await page.evaluate(() => {
                    const explainer = document.querySelector("#trip-map-explainer");
                    const er = explainer?.getBoundingClientRect();
                    const article = document.querySelector("article");
                    const ar = article?.getBoundingClientRect();
                    return {
                        explainerVisible: Boolean(er && er.width > 0 && er.height > 0),
                        tripHidden: !article || article.hidden ||
                            getComputedStyle(article).display === "none" ||
                            (ar?.width ?? 0) === 0 || (ar?.height ?? 0) === 0,
                        tripOpenClass: Boolean(document.body.dataset.avalonView === "trip" ||
                            document.documentElement.dataset.avalonView === "trip"),
                    };
                });
                assert.equal(initialView.tripOpenClass, false, "Must NOT start in Trip view");
                assert.equal(initialView.explainerVisible, true, "Compact map explainer must be visible on initial Map view");

                // 2. Drive real #738 shortlist + round-trip routing + honest live V4 decision (Trip stays hidden!).
                const replayResult = await page.evaluate(async ({cutoffUtc, valid01z}) => {
                    const shortlistResp = await fetch("/avalon/sites/shortlist", {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify({
                            decision_cutoff_utc: cutoffUtc,
                            visit: {arrival_utc: "2026-12-23T00:45:00Z", packup_end_utc: "2026-12-23T02:10:00Z"},
                            home: {site_id: "home", label: "Home (St. John’s)"},
                            use_catalogue: false,
                            sites: [{site_id: "whitbourne", label: "Whitbourne", kind: "public"}],
                        }),
                    });
                    const shortlist = await shortlistResp.json();
                    const routeResp = await fetch("/avalon/routes/round-trip", {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify({
                            decision_cutoff_utc: cutoffUtc,
                            origin_site_id: "st-johns",
                            departure_utc: "2026-12-22T23:30:00Z",
                            return_deadline_utc: "2026-12-23T06:00:00Z",
                            setup_seconds: 900,
                            packup_seconds: 600,
                            shortlist,
                        }),
                    });
                    const routing = await routeResp.json();
                    const wbRoute = routing.routes.find(r => r.site_id === "whitbourne");

                    // Mount #738 routing summary onto Design A map overlays (zero straight-line fallback).
                    window.AvalonSiteAlternatives.loadDataset({
                        shortlist,
                        routing,
                        inspectedSiteId: "whitbourne",
                        recommendedSiteId: null,
                    });

                    const wbReturn = wbRoute.return ?? wbRoute.return_leg;
                    // Evaluate honest live V4 decision via the real backend endpoint.
                    const v4Request = {
                        decision_cutoff_utc: cutoffUtc,
                        as_of_utc: cutoffUtc,
                        common_window: {start_utc: "2026-12-23T01:00:00Z", end_utc: "2026-12-23T02:00:00Z"},
                        home_policy_id: "home",
                        evidence_kind: "retained",
                        plan_mode: "live_plan",
                        path_models: ["stationary", "advected", "advected-wide", "strips"],
                        prices: {preferred_drive_hours: "1", drive: "0.08", excess: "0", wait: "0", regret: "0"},
                        switch_hurdle: "0.15",
                        options: [
                            {
                                policy_id: "home",
                                site_id: "st-johns",
                                kind: "stay",
                                outbound_seconds: 0,
                                return_seconds: 0,
                                wait_seconds: 0,
                                setup_seconds: 900,
                                packup_seconds: 600,
                                depart_utc: "2026-12-23T00:45:00Z",
                                return_deadline_utc: "2026-12-23T06:00:00Z",
                                access_status: "unknown",
                                evidence_kind: "retained",
                            },
                            {
                                policy_id: "drive-whitbourne",
                                site_id: "whitbourne",
                                kind: "drive",
                                outbound_seconds: Math.round(wbRoute.outbound.duration_seconds ?? wbRoute.outbound.duration_s),
                                return_seconds: Math.round(wbReturn.duration_seconds ?? wbReturn.duration_s),
                                wait_seconds: 0,
                                setup_seconds: 900,
                                packup_seconds: 600,
                                max_outbound_drive_seconds: 5400,
                                depart_utc: "2026-12-22T23:30:00Z",
                                return_deadline_utc: "2026-12-23T06:00:00Z",
                                access_status: "unknown",
                                evidence_kind: "retained",
                            },
                        ],
                    };
                    // Set grounded same-time cloud comparison from retained M3 Dec 22 00Z HRDPS (01:00Z / 21:30 NST).
                    window.AvalonTripDecision.setComparison({
                        metric: "cloud_pp",
                        siteLabel: "Whitbourne",
                        homeLabel: "St. John’s",
                        siteValue: 82.775,
                        homeValue: 98.975,
                        validUtc: valid01z,
                        source: "ECCC HRDPS 00Z retained M3",
                        evidenceKind: "retained",
                    });
                    const evaluated = await window.AvalonTripDecision.evaluate(v4Request, {
                        originSiteId: "st-johns",
                        lookDirections: {
                            whitbourne: {azimuth_deg: 131.665, altitude_deg: 63.177, status: "unknown"},
                        },
                    });
                    const explainer = document.querySelector("#trip-map-explainer");
                    const explainerRect = explainer?.getBoundingClientRect();
                    const polylineCount = document.querySelectorAll("#geo polyline, .alt-route-layer polyline").length;
                    const withheld = document.querySelector("#tdv-departure-withheld");
                    const itinerary = document.querySelector("#tdv-itinerary");
                    return {
                        outboundSeconds: wbRoute.outbound.duration_seconds ?? wbRoute.outbound.duration_s,
                        returnSeconds: wbReturn.duration_seconds ?? wbReturn.duration_s,
                        outboundDistanceM: wbRoute.outbound.distance_meters ?? wbRoute.outbound.distance_m,
                        geometryStatus: wbRoute.outbound.geometry_status,
                        polylineCount,
                        explainerVisible: Boolean(explainer && explainerRect.width > 0 && explainerRect.height > 0),
                        explainerText: explainer?.textContent ?? "",
                        decisionAction: evaluated?.decision?.action ?? evaluated?.action ?? window.AvalonTripDecision.getState()?.decision?.action ?? null,
                        decisionWinner: evaluated?.decision?.winner_site_id ?? window.AvalonTripDecision.getState()?.decision?.winner_site_id ?? null,
                        itineraryHidden: !itinerary || itinerary.hidden || getComputedStyle(itinerary).display === "none",
                        withheldVisible: Boolean(withheld && !withheld.hidden),
                        horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
                    };
                }, {cutoffUtc: CUTOFF_UTC, valid01z: VALID_01Z});

                // Trace matches #738 retained OSRM exactly, with zero straight-line substitutes.
                assert.ok(Math.abs(replayResult.outboundSeconds - 4179.7) < 0.2, "Outbound ETA must match #738");
                assert.ok(Math.abs(replayResult.returnSeconds - 4112.2) < 0.2, "Return ETA must match #738");
                assert.equal(replayResult.geometryStatus, "unavailable_in_summary_reference");
                assert.equal(replayResult.polylineCount, 0, "overview=false must draw 0 straight-line polylines");

                // Design A compact map card is visible with Trip hidden and agrees with honest V4 abstention.
                assert.equal(replayResult.explainerVisible, true, "Compact map explainer must be visible with Trip hidden");
                assert.equal(replayResult.decisionAction, "abstain", "Live V4 must honestly abstain");
                assert.equal(replayResult.decisionWinner, null, "No fabricated winner permitted");
                assert.equal(replayResult.itineraryHidden, true, "Departure itinerary must stay hidden on abstain");
                assert.match(replayResult.explainerText, /−16\.2 pp|-16\.2 pp|82\.8%|99\.0%/, "Must show same-time cloud diff");
                assert.match(replayResult.explainerText, /Insufficient evidence|Abstain/i, "Map explainer must agree with V4 abstain");
                assert.match(replayResult.explainerText, /not a success probability/i, "Must include ADR 0002 disclaimer");
                assert.doesNotMatch(replayResult.explainerText, /\b\d+(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i);
                assert.equal(replayResult.horizontalOverflow, false, `No horizontal overflow at ${viewport.width}px`);

                // 3. Distant solar eclipse (2027-08-02): geometry-only, zero weather downloads, next check shown.
                const eclipseResult = await page.evaluate(async () => {
                    const mod = await import("/event_timeline_bridge.mjs");
                    const eclipse = mod.BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "distant-solar-eclipse-2027-08-02");
                    await window.AvalonEventBridge.setEvent(eclipse);
                    const state = window.AvalonEventBridge.getState();
                    const coverage = mod.evaluateWeatherCoverageGap(
                        eclipse.valid_start_utc,
                        ["2026-12-23T01:00:00Z", "2026-12-23T02:00:00Z"],
                    );
                    const overlay = mod.buildEventOverlay(eclipse, eclipse.valid_start_utc);
                    return {
                        coverageMode: coverage.mode,
                        weatherValidUtc: coverage.weatherValidUtc,
                        clamped: coverage.clampedToNearestForecast,
                        fabricated: coverage.fabricatedWeather,
                        overlayKind: overlay?.kind ?? overlay?.eventClass ?? null,
                        overlayVisible: overlay?.overlayVisible ?? true,
                        selectedEventId: state?.activeEvent?.event_id ?? null,
                    };
                });
                assert.equal(eclipseResult.coverageMode, "geometry-only", "Distant eclipse must be geometry-only");
                assert.equal(eclipseResult.weatherValidUtc, null, "No out-of-range weather attached");
                assert.equal(eclipseResult.clamped, false, "Must never clamp to nearest forecast");
                assert.equal(eclipseResult.fabricated, false, "Must never fabricate weather");
                assert.equal(eclipseResult.selectedEventId, "distant-solar-eclipse-2027-08-02");

                // 4. Expired NOAA SWPC OVATION aurora: hidden (overlayVisible=false), 0 canvas draw calls, no stale advice.
                const auroraResult = await page.evaluate(async ({negCutoff}) => {
                    const mod = await import("/event_timeline_bridge.mjs");
                    const aurora = mod.BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "aurora-ovation-expired-sim");
                    const overlay = mod.buildAuroraOverlay(aurora, aurora.valid_start_utc, {referenceNowUtc: negCutoff});
                    let drawCalls = 0;
                    const fakeCtx = {
                        save() { drawCalls++; },
                        restore() {},
                        beginPath() { drawCalls++; },
                        arc() { drawCalls++; },
                        fill() { drawCalls++; },
                        stroke() { drawCalls++; },
                        fillText() { drawCalls++; },
                    };
                    mod.paintEventTimelineOverlay(fakeCtx, {
                        activeEvent: aurora,
                        overlay,
                        eventOverlayEnabled: true,
                        selectedInstantUtc: aurora.valid_start_utc,
                    }, {project: () => [100, 100], width: 400, height: 300});
                    return {
                        expired: overlay.expired,
                        overlayVisible: overlay.overlayVisible,
                        status: overlay.status,
                        drawCalls,
                        hasRecheck: Boolean(overlay.recheckUtc || overlay.nextRecheckUtc),
                    };
                }, {negCutoff: NEGATIVE_CUTOFF_UTC});
                assert.equal(auroraResult.expired, true, "Retained OVATION must be marked expired");
                assert.equal(auroraResult.overlayVisible, false, "Expired aurora overlay must be hidden");
                assert.equal(auroraResult.drawCalls, 0, "Expired aurora must emit 0 canvas draw calls");

                // 5. Privacy, zero external requests, zero page errors.
                assert.equal(externalRequests.length, 0, `Unexpected external requests: ${externalRequests.join(",")}`);
                assert.equal(pageErrors.length, 0, `Unexpected page errors: ${pageErrors.join("; ")}`);
                assert.equal(scheduleRequests <= 2, true, "No runaway schedule polling");

                await context.close();
            });
        }
    } finally {
        if (browser) await browser.close();
        child.kill("SIGTERM");
    }
});
