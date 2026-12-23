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
const SYNTH_GPS = {lon: -52.73419, lat: 47.58127, accuracy: 25};
const LEAK_TOKENS = ["-52.73419", "47.58127", "-52.734", "47.581"];
const UNCAL_PROB_RE = /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i;
const PROVIDER_HOST_RE = /(?:weather\.gc\.ca|dd\.weather\.gc\.ca|api\.|googleapis\.com|tile\.|openstreetmap\.org|openfreemap\.org|services\.swpc\.noaa\.gov|ssd\.jpl\.nasa\.gov|earthdata\.nasa\.gov|esa-worldcover\.org)/i;

const CUTOFF = "2026-12-23T21:00:00Z";
const WIN_START = "2026-12-23T22:00:00Z";
const WIN_END = "2026-12-23T23:00:00Z";
const DEPART = "2026-12-23T21:25:00Z";
const RETURN_DEADLINE = "2026-12-24T01:00:00Z";
const EXPIRED_TS = "2026-12-23T01:00:00Z";
const NEXT_CHECK = "2026-12-24T01:30:00Z";

const SIM_ROUTE_POINTS = [
    [-52.71, 47.56],
    [-52.90, 47.52],
    [-53.15, 47.46],
    [-53.38, 47.43],
    [-53.55, 47.42],
];

const VIEWPORTS = [
    {width: 320, height: 680, name: "phone-320"},
    {width: 1366, height: 826, name: "desktop-1366"},
];

async function freePort() {
    const listener = createServer().listen(0, "127.0.0.1");
    await once(listener, "listening");
    const {port} = listener.address();
    await new Promise((accept, reject) => listener.close(err => err ? reject(err) : accept()));
    return port;
}

async function startServer(portOverride = null) {
    const port = portOverride ?? await freePort();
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
            if (resp.ok) return {origin, port, child};
        } catch {
            // wait
        }
        await delay(50);
    }
    child.kill("SIGTERM");
    throw new Error("Avalon server failed to start for M6 device/privacy/offline suite");
}

async function stopServer(child) {
    if (!child || child.exitCode !== null || child.signalCode !== null) return;
    child.kill("SIGTERM");
    const exited = await Promise.race([
        once(child, "exit").then(() => true).catch(() => true),
        delay(2000).then(() => false),
    ]);
    if (!exited && child.exitCode === null) {
        child.kill("SIGKILL");
        await Promise.race([once(child, "exit").catch(() => {}), delay(1000)]);
    }
}

function buildDesignADataset() {
    return {
        displayAnchors: {"alt-west-sim": [-53.18, 47.48]},
        routing: {
            schema_version: "avalon-local-routing/v1",
            graph_status: "ready",
            graph_unavailable_reasons: [],
            graph_provenance: {
                graph_id: "osrm6-mld:sim",
                source_edition: "synthetic-avalon.osm.pbf",
                attribution: "© OpenStreetMap contributors",
                evidence_mode: "simulation",
            },
            decision_cutoff_utc: CUTOFF,
            departure_utc: DEPART,
            return_deadline_utc: "2026-12-24T05:00:00Z",
            limits: {
                max_outbound_drive_seconds: 5400,
                max_return_drive_seconds: 5400,
                max_round_trip_drive_seconds: 10800,
                min_observing_seconds: 1800,
            },
            routes: [
                {
                    site_id: "home",
                    label: "Home (St. John’s)",
                    kind: "home",
                    is_baseline: true,
                    status: "routed",
                    route_status: "routed",
                    site_disposition: "eligible",
                    access_status: "verified_open",
                    access_reasons: [],
                    can_recommend: true,
                    straight_line_fallback_used: false,
                    duration_seconds: 0,
                    total_distance_meters: 0,
                    outbound: null,
                    return: null,
                    schedule: {
                        departure_utc: DEPART,
                        arrival_utc: DEPART,
                        setup_seconds: 900,
                        packup_seconds: 600,
                        return_deadline_utc: "2026-12-24T05:00:00Z",
                        return_arrival_utc: "2026-12-24T05:00:00Z",
                        latest_feasible_finish_utc: "2026-12-24T04:50:00Z",
                        usable_observing_seconds: 23700,
                        max_feasible_observing_seconds: 23700,
                        total_drive_seconds: 0,
                        slack_seconds: 0,
                    },
                    reasons: ["home_baseline_zero_drive"],
                    evidence_mode: "baseline",
                    simulated: false,
                },
                {
                    site_id: "whitbourne",
                    label: "Whitbourne",
                    kind: "public",
                    is_baseline: false,
                    status: "routed",
                    route_status: "routed",
                    site_disposition: "eligible",
                    access_status: "verified_open",
                    access_reasons: [],
                    can_recommend: true,
                    straight_line_fallback_used: false,
                    duration_seconds: 8291.9,
                    total_distance_meters: 178438.4,
                    outbound: {
                        direction: "outbound",
                        from_site: "st-johns",
                        to_site: "whitbourne",
                        status: "routed",
                        straight_line_fallback_used: false,
                        duration_seconds: 4179.7,
                        distance_meters: 89819.2,
                        geometry_status: "available",
                        geometry: {points: SIM_ROUTE_POINTS, point_count: SIM_ROUTE_POINTS.length, lon_lat_order: true},
                        evidence_mode: "simulation",
                        simulated: true,
                    },
                    return: {
                        direction: "return",
                        from_site: "whitbourne",
                        to_site: "st-johns",
                        status: "routed",
                        straight_line_fallback_used: false,
                        duration_seconds: 4112.2,
                        distance_meters: 88619.2,
                        geometry_status: "available",
                        geometry: null,
                        evidence_mode: "simulation",
                        simulated: true,
                    },
                    schedule: {
                        departure_utc: DEPART,
                        arrival_utc: "2026-12-23T22:34:39Z",
                        setup_seconds: 900,
                        packup_seconds: 600,
                        return_deadline_utc: "2026-12-24T05:00:00Z",
                        return_arrival_utc: "2026-12-24T05:00:00Z",
                        latest_feasible_finish_utc: "2026-12-24T03:41:27Z",
                        usable_observing_seconds: 15408,
                        max_feasible_observing_seconds: 15408,
                        total_drive_seconds: 8291.9,
                        slack_seconds: 0,
                    },
                    reasons: [],
                    evidence_mode: "simulation",
                    simulated: true,
                },
            ],
        },
        viewingDirection: {
            schema_version: "avalon-site-viewing-direction/v1",
            evidence_kind: "simulation",
            sites: [
                {
                    site_id: "whitbourne",
                    overall_status: "partial_clear",
                    layer_status: {terrain: {usable: true, status: "available"}},
                    missing_reasons: [],
                    sector_profile: [
                        {azimuth_min_deg: 0, azimuth_max_deg: 150, status: "clear", terrain_covered: true, effective_upper_deg: 4.0, gaps: []},
                        {azimuth_min_deg: 150, azimuth_max_deg: 240, status: "obstructed", terrain_covered: true, effective_upper_deg: 20.0, gaps: []},
                        {azimuth_min_deg: 240, azimuth_max_deg: 360, status: "unknown", terrain_covered: false, effective_upper_deg: null, gaps: ["missing_terrain_coverage"]},
                    ],
                },
            ],
        },
    };
}

function buildLiveDecisionRequest() {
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
        options: [
            {
                policy_id: "home",
                site_id: "st-johns",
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
                access_status: "verified_open",
                evidence_kind: "simulation",
            },
        ],
        hypotheses: {
            stationary: {
                member_weights: {"m1": "1"},
                worlds: [{member: "m1", draw: "clear", weight: "1", outcomes: {home: "0", drive: "1"}}],
            },
        },
        metadata: {origin_site_id: "st-johns"},
    };
}

function findLeakTokens(text) {
    if (!text) return [];
    return LEAK_TOKENS.filter(tok => text.includes(tok));
}

async function auditLayoutState(page, stateName) {
    return page.evaluate(name => {
        const vw = document.documentElement.clientWidth;
        const vh = document.documentElement.clientHeight;
        const docSw = document.documentElement.scrollWidth;
        const clippedControls = [];
        for (const el of document.querySelectorAll("button, a, select, input, summary, [role='option'], .plan-entry-chip, .plan-entry-views-chip")) {
            const st = getComputedStyle(el);
            if (st.display === "none" || st.visibility === "hidden" || st.opacity === "0") continue;
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) continue;
            // Skip elements inside intentionally horizontally scrolled or hidden ancestor containers
            const insideClosedDetails = el.closest("details:not([open])") && el.tagName !== "SUMMARY";
            if (insideClosedDetails) continue;
            if (el.closest(".avalon-more:not([open])") && el.tagName !== "SUMMARY") continue;
            if (el.closest("#avalon-layers-panel") && !el.closest(".avalon-layers[data-open='true']")) continue;
            if (r.right > vw + 1 || r.left < -1) {
                clippedControls.push({
                    tag: el.tagName,
                    id: el.id,
                    cls: typeof el.className === "string" ? el.className.slice(0, 40) : "",
                    left: Math.round(r.left * 10) / 10,
                    right: Math.round(r.right * 10) / 10,
                    vw,
                });
            }
        }
        const chromeOverlap = [];
        if (document.body.dataset.avalonView === "map") {
            const card = document.querySelector("#trip-map-explainer");
            if (card) {
                const cr = card.getBoundingClientRect();
                if (cr.width > 0 && cr.height > 0) {
                    for (const sel of ["header", ".zoom", ".avalon-layers", ".plan-entry-bar", ".event-overlay-controls", ".alt-dock", ".clock"]) {
                        const other = document.querySelector(sel);
                        if (!other) continue;
                        const or = other.getBoundingClientRect();
                        if (or.width <= 0 || or.height <= 0) continue;
                        const hit = !(cr.right <= or.left + 2 || cr.left >= or.right - 2 || cr.bottom <= or.top + 2 || cr.top >= or.bottom - 2);
                        if (hit) chromeOverlap.push(sel);
                    }
                }
            }
        }
        const clockCount = document.querySelectorAll(".clock").length;
        const clockRanges = document.querySelectorAll(".clock input[type='range']").length;
        const pinAudit = [];
        if (document.body.dataset.avalonView === "map") {
            for (const pin of document.querySelectorAll(".pin:not([hidden])")) {
                const st = getComputedStyle(pin);
                if (st.display === "none" || st.visibility === "hidden") continue;
                const r = pin.getBoundingClientRect();
                if (r.width <= 0 || r.height <= 0) continue;
                const cx = Math.max(0, Math.min(vw - 1, r.left + r.width / 2));
                const cy = Math.max(0, Math.min(vh - 1, r.top + r.height / 2));
                const hit = document.elementFromPoint(cx, cy);
                const coveredByChrome = Boolean(
                    hit && hit !== pin && !pin.contains(hit) &&
                    !hit.classList.contains("alt-pin") && !hit.closest(".alt-pin"),
                );
                pinAudit.push({
                    town: pin.dataset.town ?? pin.id,
                    top: Math.round(r.top),
                    bottom: Math.round(r.bottom),
                    coveredByChrome,
                    hitId: coveredByChrome ? `${hit.tagName}#${hit.id}.${typeof hit.className === "string" ? hit.className : ""}` : null,
                });
            }
        }
        const uncal = /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i.test(document.body.innerText);
        return {
            state: name,
            vw,
            vh,
            docSw,
            overflow: docSw > vw,
            clippedControls,
            chromeOverlap,
            clockCount,
            clockRanges,
            pinAudit,
            uncal,
        };
    }, stateName);
}

test("M6.7.2 device (320/1366), Design A, keyboard, GPS/privacy & warm offline replay", async t => {
    const server1 = await startServer();
    let browser;
    const evidence = {
        viewports: {},
        privacy: {},
        offlineReplay: {},
    };
    try {
        const {chromium} = await import(pathToFileURL(resolve(PLAYWRIGHT_MODULE)));
        browser = await chromium.launch({
            ...(process.env.CHROMIUM_EXECUTABLE
                ? {executablePath: process.env.CHROMIUM_EXECUTABLE}
                : {channel: "chrome"}),
            headless: true,
            args: ["--disable-background-networking"],
        });

        for (const viewport of VIEWPORTS) {
            await t.test(`${viewport.name} Design A, keyboard & GPS/privacy`, async () => {
                const context = await browser.newContext({viewport: {width: viewport.width, height: viewport.height}, serviceWorkers: "block"});
                const externalRequests = [];
                const providerRequests = [];
                const requestAudit = [];
                const consoleLogs = [];
                const pageErrors = [];
                const snapshots = [];

                try {
                    await context.route("**/*", route => {
                        const req = route.request();
                        const url = new URL(req.url());
                        if (url.origin !== server1.origin) {
                            externalRequests.push(url.href);
                            if (PROVIDER_HOST_RE.test(url.hostname)) providerRequests.push(url.href);
                            return route.abort();
                        }
                        if (PROVIDER_HOST_RE.test(url.pathname)) providerRequests.push(url.href);
                        requestAudit.push({
                            method: req.method(),
                            path: url.pathname + url.search,
                            body: req.postData() ?? "",
                        });
                        return route.continue();
                    });

                    const page = await context.newPage();
                    page.setDefaultTimeout(12_000);
                    page.on("console", msg => consoleLogs.push(msg.text()));
                    page.on("pageerror", err => pageErrors.push(err.message));

                    // Dynamic mock geolocation controller inside page
                    await page.addInitScript(() => {
                        window.__mockGpsMode = "deny";
                        Object.defineProperty(navigator, "geolocation", {
                            configurable: true,
                            value: {
                                getCurrentPosition(ok, err) {
                                    if (window.__mockGpsMode === "deny") {
                                        err?.({code: 1, message: "User denied Geolocation"});
                                        return;
                                    }
                                    const fix = window.__mockGpsFix;
                                    ok?.({
                                        coords: {longitude: fix.lon, latitude: fix.lat, accuracy: fix.accuracy},
                                        timestamp: Date.now(),
                                    });
                                },
                            },
                        });
                    });

                    await page.goto(`${server1.origin}/avalon`, {waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(
                        window.AvalonSelection && window.AvalonPlan && window.AvalonPlanStore &&
                        window.AvalonSiteAlternatives && window.AvalonEventBridge &&
                        window.AvalonTripDecision && window.AvalonPlanPersistence,
                    ));
                    await page.waitForTimeout(200);

                    // --- 1. Initial Map load (drawer closed) ---
                    const mapInit = await auditLayoutState(page, "map-initial");
                    snapshots.push(mapInit);
                    assert.equal(mapInit.overflow, false, `Initial overflow at ${viewport.name}: ${mapInit.docSw}>${mapInit.vw}`);
                    assert.deepEqual(mapInit.clippedControls, [], `Initial clipped controls: ${JSON.stringify(mapInit.clippedControls)}`);
                    assert.equal(mapInit.clockCount, 1, "Must keep strictly ONE timeline bar");
                    assert.ok(mapInit.clockRanges <= 1, "Must NOT render a second range time bar");
                    assert.equal(mapInit.pinAudit.every(p => !p.coveredByChrome), true, `Pins covered on initial map: ${JSON.stringify(mapInit.pinAudit)}`);
                    assert.equal(mapInit.uncal, false);

                    // --- 2. Switch towns (st-johns <-> whitbourne) ---
                    await page.locator("#point-preset").selectOption("whitbourne");
                    assert.equal(await page.evaluate(() => window.AvalonSelection.current().presetId), "whitbourne");
                    await page.locator("#point-preset").selectOption("stjohns");
                    assert.equal(await page.evaluate(() => window.AvalonSelection.current().presetId), "stjohns");
                    await page.getByRole("button", {name: "Fit both towns"}).click();
                    await page.waitForTimeout(100);

                    // --- 3. Load Design A overlays: route, viewing cones, live V4 decision, event timeline ---
                    const ds = buildDesignADataset();
                    const req = buildLiveDecisionRequest();
                    await page.evaluate(async ({dsPayload, decisionReq}) => {
                        window.AvalonEventBridge.setWeatherInstants([
                            "2026-12-23T20:00:00Z",
                            "2026-12-23T21:00:00Z",
                            "2026-12-23T22:00:00Z",
                            "2026-12-23T23:00:00Z",
                        ]);
                        window.AvalonSiteAlternatives.loadDataset(dsPayload);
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
                        await window.AvalonTripDecision.evaluate(decisionReq, {
                            originSiteId: "st-johns",
                            lookDirections: {whitbourne: {azimuth_deg: 210.5, altitude_deg: 28.0, status: "clear"}},
                        });
                        window.AvalonEventBridge.setPlan({
                            schema_version: "avalon-observing-plan/v1",
                            plan_id: "m672-eclipse-plan",
                            event: {event_id: "solar-eclipse-total-sim", event_class: "solar-eclipse", target_id: "solar-eclipse"},
                            interval: {start_utc: "2026-12-23T21:00:00Z", end_utc: "2026-12-23T23:00:00Z", display_timezone: "America/St_Johns"},
                            observer: {setup_seconds: 1800, max_outbound_drive_seconds: 1800},
                            decision_cutoff: {cutoff_utc: "2026-12-23T20:00:00Z"},
                        });
                    }, {dsPayload: ds, decisionReq: req});
                    await page.waitForTimeout(200);

                    // --- 4. Switch basemaps (map <-> satellite) and assert route/cone/overlay updates ---
                    await page.locator(".avalon-layers-toggle").click();
                    for (const bm of ["map", "satellite"]) {
                        await page.locator('[aria-label="Background"]').selectOption(bm);
                        await page.waitForFunction(expected =>
                            document.querySelector("#site-alternatives-overlay")?.getAttribute("data-basemap") === expected,
                            bm,
                        );
                        const overlayCheck = await page.evaluate(() => ({
                            hasLine: Boolean(document.querySelector('[data-role="osrm-route-line"]')),
                            straight: document.querySelector('[data-role="osrm-route-line"]')?.getAttribute("data-straight-line"),
                            cones: document.querySelectorAll(".alt-cone-sector").length,
                            hasOrigin: Boolean(document.querySelector('[data-role="route-origin-endpoint"]')),
                            hasDest: Boolean(document.querySelector('[data-role="route-dest-endpoint"]')),
                        }));
                        assert.equal(overlayCheck.hasLine, true, `OSRM line missing on ${bm}`);
                        assert.equal(overlayCheck.straight, "false");
                        assert.ok(overlayCheck.cones >= 3, `Viewing cones missing on ${bm}`);
                        assert.equal(overlayCheck.hasOrigin, true);
                        assert.equal(overlayCheck.hasDest, true);
                    }
                    await page.locator('[aria-label="Background"]').selectOption("map");
                    await page.locator(".avalon-layers-close").click();
                    await page.waitForTimeout(150);

                    // --- 5. Timeline jumps (Arrival / Observe / End) on SINGLE synchronized timeline ---
                    const timelineCheck = await page.evaluate(() => {
                        const before = structuredClone(window.AvalonEventBridge.getState().activePlan.interval);
                        const arrivalUtc = window.AvalonEventBridge.getState().selectedInstantUtc;
                        window.AvalonEventBridge.jumpTo("observe");
                        const observeUtc = window.AvalonEventBridge.getState().selectedInstantUtc;
                        window.AvalonEventBridge.jumpTo("end");
                        const endUtc = window.AvalonEventBridge.getState().selectedInstantUtc;
                        window.AvalonEventBridge.jumpTo("arrival");
                        const backToArrivalUtc = window.AvalonEventBridge.getState().selectedInstantUtc;
                        const after = window.AvalonEventBridge.getState().activePlan.interval;
                        const readout = document.querySelector("#event-time-readout")?.textContent ?? "";
                        const legendText = document.querySelector("#event-cloud-legend")?.textContent ?? "";
                        return {before, after, arrivalUtc, observeUtc, endUtc, backToArrivalUtc, readout, legendText};
                    });
                    assert.deepEqual(timelineCheck.after, timelineCheck.before, "Timeline jumps must not mutate plan.interval");
                    assert.equal(timelineCheck.arrivalUtc, "2026-12-23T20:30:00Z");
                    assert.equal(timelineCheck.observeUtc, "2026-12-23T21:00:00Z");
                    assert.equal(timelineCheck.endUtc, "2026-12-23T23:00:00Z");
                    assert.equal(timelineCheck.backToArrivalUtc, "2026-12-23T20:30:00Z");
                    assert.match(timelineCheck.readout, /GMT-3:30|NST|NDT/);
                    assert.match(timelineCheck.legendText, /0% \(clear\)/);
                    assert.match(timelineCheck.legendText, /Missing \/ masked/);

                    // Audit Map WITH Design A overlays (Trip drawer closed)
                    const mapDesignA = await auditLayoutState(page, "map-design-a");
                    snapshots.push(mapDesignA);
                    assert.equal(mapDesignA.overflow, false, `Design A map overflow at ${viewport.name}`);
                    assert.deepEqual(mapDesignA.clippedControls, [], `Design A clipped controls: ${JSON.stringify(mapDesignA.clippedControls)}`);
                    assert.deepEqual(mapDesignA.chromeOverlap, [], `Design A chrome overlap: ${JSON.stringify(mapDesignA.chromeOverlap)}`);
                    assert.equal(mapDesignA.clockCount, 1);
                    assert.ok(mapDesignA.clockRanges <= 1);
                    assert.equal(mapDesignA.pinAudit.every(p => !p.coveredByChrome), true, `Pins covered by chrome at ${viewport.name}: ${JSON.stringify(mapDesignA.pinAudit)}`);
                    assert.equal(mapDesignA.uncal, false);

                    // --- 6. Switch events: distant eclipse -> expired aurora ---
                    await page.locator("#event-list-open").click();
                    const evDlg = page.locator("#event-list-dialog");
                    await evDlg.waitFor({state: "visible"});
                    await evDlg.getByRole("button", {name: /distant geometry-only/i}).click();
                    await evDlg.waitFor({state: "hidden"});
                    await page.waitForFunction(() => document.querySelector("#event-weather-gap")?.textContent?.includes("2027-07-18T09:00:00Z"));
                    const distantCheck = await page.evaluate(() => window.AvalonEventBridge.getState().coverage);
                    assert.equal(distantCheck.mode, "geometry-only");
                    assert.equal(distantCheck.clampedToNearestForecast, false);
                    assert.equal(distantCheck.fabricatedWeather, false);

                    await page.locator("#event-list-open").click();
                    await evDlg.waitFor({state: "visible"});
                    await evDlg.getByRole("button", {name: /expired example/i}).click();
                    await evDlg.waitFor({state: "hidden"});
                    const auroraState = await page.evaluate(() => window.AvalonEventBridge.getState().overlay);
                    assert.equal(auroraState.expired, true);
                    assert.equal(auroraState.overlayVisible, false);

                    // --- 7. Keyboard navigation audit across modal, alternatives dock, timeline, Trip & persistence ---
                    const kbdAudit = {
                        planModalEscapeRestoresFocus: false,
                        altPanelArrowEnterStayOnMap: false,
                        tripTabMovesWithoutTrap: false,
                    };
                    await page.locator("#plan-entry-open").focus();
                    await page.keyboard.press("Enter");
                    const planDlg = page.locator("#plan-entry-dialog");
                    await planDlg.waitFor({state: "visible"});
                    // Select missing-provider target so #plan-entry-views-chip shows longest unavailable summary!
                    await page.locator("#plan-kind").selectOption("upcoming");
                    await page.locator("#plan-category").selectOption("field");
                    await page.locator('input[name="plan_target"][value="missing-provider-check"]').check();
                    await page.waitForFunction(() => window.AvalonPlan?.getState().status === "unavailable");
                    await page.keyboard.press("Escape");
                    await planDlg.waitFor({state: "hidden"});
                    kbdAudit.planModalEscapeRestoresFocus = await page.evaluate(() => document.activeElement?.id === "plan-entry-open");
                    assert.equal(kbdAudit.planModalEscapeRestoresFocus, true, "Escape must close Plan dialog and restore focus");

                    // Alternatives dock keyboard navigation
                    await page.locator("#site-alternatives-toggle").focus();
                    await page.keyboard.press("Enter");
                    await page.locator("#site-alternatives-panel").waitFor({state: "visible"});
                    const firstAltOpt = page.locator('#site-alternatives-list [role="option"]').first();
                    await firstAltOpt.focus();
                    await page.keyboard.press("ArrowDown");
                    await page.keyboard.press("Enter");
                    kbdAudit.altPanelArrowEnterStayOnMap = await page.evaluate(() => document.body.dataset.avalonView === "map");
                    assert.equal(kbdAudit.altPanelArrowEnterStayOnMap, true);
                    await page.locator(".alt-close-btn").click();

                    // --- 8. Compare view (drawer/views chip overflow regression check!) ---
                    await page.getByRole("button", {name: "Compare", exact: true}).click();
                    await page.waitForFunction(() => document.body.dataset.avalonView === "other");
                    await page.waitForTimeout(150);
                    const compareSnap = await auditLayoutState(page, "compare-views-chip");
                    snapshots.push(compareSnap);
                    assert.equal(compareSnap.overflow, false, `Compare overflow at ${viewport.name}: ${compareSnap.docSw}>${compareSnap.vw}`);
                    assert.deepEqual(compareSnap.clippedControls, [], `Compare clipped controls at ${viewport.name}: ${JSON.stringify(compareSnap.clippedControls)}`);
                    assert.equal(compareSnap.uncal, false);

                    // --- 9. Trip view OPEN (drawer open, #trip-v4-slot first, views chip, persistence panel) ---
                    await page.getByRole("button", {name: "Trip", exact: true}).click();
                    await page.waitForFunction(() => Boolean(document.querySelector("#plan-persistence-panel") && document.querySelector("#trip-decision-panel")));
                    await page.waitForTimeout(150);
                    const tripSnap = await auditLayoutState(page, "trip-open");
                    snapshots.push(tripSnap);
                    assert.equal(tripSnap.overflow, false, `Trip overflow at ${viewport.name}: ${tripSnap.docSw}>${tripSnap.vw}`);
                    assert.deepEqual(tripSnap.clippedControls, [], `Trip clipped controls at ${viewport.name}: ${JSON.stringify(tripSnap.clippedControls)}`);
                    assert.equal(tripSnap.uncal, false);
                    assert.equal(await page.evaluate(() => document.querySelector("article")?.firstElementChild?.id), "trip-v4-slot");

                    // Tab progression test inside Trip drawer (no keyboard trap)
                    await page.locator("#pp-save-label").focus();
                    const focusSequence = [];
                    for (let i = 0; i < 4; i++) {
                        await page.keyboard.press("Tab");
                        focusSequence.push(await page.evaluate(() => document.activeElement?.id || document.activeElement?.tagName || "NONE"));
                    }
                    kbdAudit.tripTabMovesWithoutTrap = new Set(focusSequence).size >= 2;
                    assert.equal(kbdAudit.tripTabMovesWithoutTrap, true, `Potential keyboard trap in Trip: ${JSON.stringify(focusSequence)}`);

                    // --- 10. GPS denial -> manual selection + mock GPS fix -> reload discard + privacy audit ---
                    await page.getByRole("button", {name: "Map", exact: true}).click();
                    await page.waitForFunction(() => document.body.dataset.avalonView === "map");
                    await page.locator("#device-location-toggle").click();
                    await page.locator("#device-location-action").click();
                    await page.waitForFunction(() => /denied/i.test(document.querySelector("#device-location-status")?.textContent ?? ""));
                    // Fallback to manual preset town
                    await page.locator("#point-preset").selectOption("whitbourne");
                    assert.equal(await page.evaluate(() => window.AvalonSelection.current().origin), "preset");

                    // Mock GPS fix via UI button
                    await page.evaluate(fix => {
                        window.__mockGpsMode = "ok";
                        window.__mockGpsFix = fix;
                    }, SYNTH_GPS);
                    await page.locator("#device-location-toggle").click();
                    await page.locator("#device-location-action").click();
                    await page.waitForFunction(() => window.AvalonSelection.current().origin === "device");
                    const gpsStatusText = await page.locator("#device-location-status").textContent();
                    assert.match(gpsStatusText, /GMT-3:30|NST|NDT/);
                    assert.match(gpsStatusText, /25 m/);

                    // Zero plan/GPS storage writes on unsaved GPS fix (only UI panel pref key permitted if Layers was toggled)
                    const storageBeforeReload = await page.evaluate(async () => ({
                        localKeys: Object.keys(localStorage),
                        localDump: JSON.stringify(Object.fromEntries(Object.keys(localStorage).map(k => [k, localStorage.getItem(k)]))),
                        sessionLen: sessionStorage.length,
                        cookies: document.cookie,
                        indexes: (await indexedDB.databases()).length,
                        caches: (await caches.keys()).length,
                    }));
                    assert.equal(storageBeforeReload.localKeys.includes(SAVED_PLANS_KEY), false, "Unsaved GPS fix must not create saved plans");
                    assert.deepEqual(
                        storageBeforeReload.localKeys.filter(k => k !== "avalon.panels.v1"),
                        [],
                        `Unexpected localStorage keys before opt-in save: ${JSON.stringify(storageBeforeReload.localKeys)}`,
                    );
                    assert.deepEqual(findLeakTokens(storageBeforeReload.localDump), [], "Raw GPS coordinates must never enter localStorage");
                    assert.equal(storageBeforeReload.sessionLen, 0);
                    assert.equal(storageBeforeReload.cookies, "");
                    assert.equal(storageBeforeReload.indexes, 0);
                    assert.equal(storageBeforeReload.caches, 0);

                    // Reload discards unsaved GPS fix
                    await page.reload({waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(window.AvalonSelection && window.AvalonPlanPersistence));
                    const afterReload = await page.evaluate(() => ({
                        origin: window.AvalonSelection.current().origin,
                        url: location.href,
                        localKeys: Object.keys(localStorage),
                        localDump: JSON.stringify(Object.fromEntries(Object.keys(localStorage).map(k => [k, localStorage.getItem(k)]))),
                        sessionLen: sessionStorage.length,
                    }));
                    assert.equal(afterReload.origin, "preset", "Reload MUST discard unsaved GPS fix");
                    assert.equal(afterReload.localKeys.includes(SAVED_PLANS_KEY), false);
                    assert.deepEqual(findLeakTokens(afterReload.localDump), []);
                    assert.equal(afterReload.sessionLen, 0);
                    assert.deepEqual(findLeakTokens(afterReload.url), []);

                    // Opt-in save with active GPS fix redacts coordinates; delete clears completely
                    await page.evaluate(({gps, expiredTs, nextCheck, cutoff}) => {
                        window.AvalonSelection.selectDevice([gps.lon, gps.lat], {
                            accuracyM: gps.accuracy,
                            fixTimeUtc: new Date().toISOString(),
                        });
                        window.AvalonPlanPersistence.saveCurrentPlan({
                            label: "M6.7.2 privacy check plan",
                            decision: {
                                schema_version: "avalon-v4-frozen-decision/v1",
                                decision_id: "v4dec-m672-privacy",
                                parent_decision_id: null,
                                revision_index: 0,
                                decision_cutoff_utc: cutoff,
                                status: "abstain",
                                action: "abstain",
                                recommended_site_id: null,
                                recommended_policy_id: null,
                                margin_range: [-1.0, 1.0],
                                drive_hours: 0.0,
                                wait_hours: 0.0,
                                common_window: {start_utc: "2026-12-23T22:00:00Z", end_utc: "2026-12-23T23:00:00Z"},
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
                    }, {gps: SYNTH_GPS, expiredTs: EXPIRED_TS, nextCheck: NEXT_CHECK, cutoff: CUTOFF});

                    const savedRaw = await page.evaluate(key => localStorage.getItem(key), SAVED_PLANS_KEY);
                    assert.deepEqual(findLeakTokens(savedRaw), [], "Saved plan MUST redact raw coordinates");
                    assert.match(savedRaw, /"requires_location_reconfirm":true/);

                    // Verify expired reopen gate hides advice & shows America/St_Johns next check
                    await page.reload({waitUntil: "domcontentloaded"});
                    await page.waitForFunction(() => Boolean(window.AvalonPlanPersistence));
                    await page.getByRole("button", {name: "Trip", exact: true}).click();
                    await page.waitForFunction(() => Boolean(document.querySelector('#pp-saved-list [data-action="reopen"]')));
                    await page.locator('#pp-saved-list [data-action="reopen"]').first().click();
                    await page.waitForFunction(() => Boolean(document.querySelector("#pp-expiry-gate")));
                    const expiryGate = await page.evaluate(() => ({
                        withheld: document.querySelector("#pp-active-plan")?.dataset.adviceWithheld,
                        hasCta: Boolean(document.querySelector("#tdv-departure-cta")),
                        nextCheck: document.querySelector('[data-testid="pp-next-check"]')?.textContent ?? "",
                    }));
                    assert.equal(expiryGate.withheld, "true");
                    assert.equal(expiryGate.hasCta, false);
                    assert.match(expiryGate.nextCheck, /NST|NDT/);

                    // Delete clears retained storage completely
                    await page.locator('#pp-saved-list [data-action="delete"]').first().click();
                    await page.waitForFunction(() => Boolean(document.querySelector('[data-testid="pp-empty"]')));
                    const afterDelete = await page.evaluate(async key => ({
                        hasKey: localStorage.getItem(key) !== null,
                        localKeys: Object.keys(localStorage),
                        localDump: JSON.stringify(Object.fromEntries(Object.keys(localStorage).map(k => [k, localStorage.getItem(k)]))),
                        sessionLen: sessionStorage.length,
                        cookies: document.cookie,
                        indexes: (await indexedDB.databases()).length,
                        caches: (await caches.keys()).length,
                    }), SAVED_PLANS_KEY);
                    assert.equal(afterDelete.hasKey, false);
                    assert.deepEqual(afterDelete.localKeys.filter(k => k !== "avalon.panels.v1"), []);
                    assert.deepEqual(findLeakTokens(afterDelete.localDump), []);
                    assert.equal(afterDelete.sessionLen, 0);
                    assert.equal(afterDelete.cookies, "");
                    assert.equal(afterDelete.indexes, 0);
                    assert.equal(afterDelete.caches, 0);

                    // --- 11. Full privacy audit across requests, logs, DOM & storage ---
                    const reqLeaks = requestAudit.flatMap(r => [
                        ...findLeakTokens(r.path),
                        ...findLeakTokens(r.body),
                    ]);
                    const logLeaks = [...consoleLogs, ...pageErrors].flatMap(findLeakTokens);
                    const domLeaks = findLeakTokens(await page.evaluate(() => document.body.innerText));
                    assert.deepEqual(reqLeaks, [], `Coordinate leak in HTTP requests: ${JSON.stringify(reqLeaks)}`);
                    assert.deepEqual(logLeaks, [], `Coordinate leak in console/page logs: ${JSON.stringify(logLeaks)}`);
                    assert.deepEqual(domLeaks, [], `Coordinate leak in DOM text: ${JSON.stringify(domLeaks)}`);
                    assert.deepEqual(externalRequests, [], `Unexpected external requests: ${JSON.stringify(externalRequests)}`);
                    assert.deepEqual(providerRequests, [], `Unexpected provider requests: ${JSON.stringify(providerRequests)}`);
                    assert.deepEqual(pageErrors, [], `Page errors: ${JSON.stringify(pageErrors)}`);

                    evidence.viewports[viewport.name] = {snapshots, kbdAudit};
                    evidence.privacy[viewport.name] = {
                        requestsAudited: requestAudit.length,
                        externalRequests: externalRequests.length,
                        providerRequests: providerRequests.length,
                        reqLeaks: reqLeaks.length,
                        logLeaks: logLeaks.length,
                        domLeaks: domLeaks.length,
                        storageAfterDelete: {
                            hasKey: afterDelete.hasKey,
                            localKeys: afterDelete.localKeys,
                            sessionLen: afterDelete.sessionLen,
                            cookies: afterDelete.cookies,
                            indexes: afterDelete.indexes,
                            caches: afterDelete.caches,
                        },
                    };
                } finally {
                    await context.close();
                }
            });
        }

        // --- Warm offline restart & stale/missing cache negative cases ---
        await t.test("warm offline restart (server stopped), missing cache gap & stale/expired injection", async () => {
            const warmCache = new Map();
            const warmExternal = [];
            const warmProvider = [];
            const warmMissed = [];
            const pageErrors = [];

            const ctx = await browser.newContext({viewport: {width: 320, height: 680}, serviceWorkers: "block"});
            try {
                // Phase 1: Prime warm local cache from live server1
                await ctx.route("**/*", async route => {
                    const url = new URL(route.request().url());
                    if (url.origin !== server1.origin) {
                        warmExternal.push(url.href);
                        if (PROVIDER_HOST_RE.test(url.hostname)) warmProvider.push(url.href);
                        return route.abort();
                    }
                    const resp = await route.fetch();
                    const body = await resp.body();
                    warmCache.set(url.pathname + url.search, {
                        status: resp.status(),
                        contentType: resp.headers()["content-type"] ?? "application/octet-stream",
                        body,
                    });
                    return route.fulfill({response: resp, body});
                });

                const page = await ctx.newPage();
                page.setDefaultTimeout(12_000);
                page.on("pageerror", err => pageErrors.push(err.message));
                await page.goto(`${server1.origin}/avalon`, {waitUntil: "networkidle"});
                await page.waitForFunction(() => Boolean(window.AvalonPlanPersistence && window.AvalonEventBridge));
                assert.ok(warmCache.size >= 10, `Expected warm cache to hold app assets, got ${warmCache.size}`);

                // Phase 2: Stop server1 completely, replay strictly from warmCache with intentional missing /frame gap
                await stopServer(server1.child);
                await ctx.unroute("**/*");
                await ctx.route("**/*", route => {
                    const url = new URL(route.request().url());
                    if (url.origin !== server1.origin) {
                        warmExternal.push(url.href);
                        if (PROVIDER_HOST_RE.test(url.hostname)) warmProvider.push(url.href);
                        return route.abort();
                    }
                    const key = url.pathname + url.search;
                    if (url.pathname === "/frame") {
                        warmMissed.push(key);
                        return route.fulfill({
                            status: 404,
                            contentType: "application/json",
                            body: JSON.stringify({why: "Missing cache entry on warm offline replay"}),
                        });
                    }
                    const hit = warmCache.get(key);
                    if (!hit) {
                        warmMissed.push(key);
                        return route.fulfill({
                            status: 503,
                            contentType: "application/json",
                            body: JSON.stringify({why: "Offline cache miss"}),
                        });
                    }
                    return route.fulfill({
                        status: hit.status,
                        contentType: hit.contentType,
                        body: hit.body,
                    });
                });

                await page.reload({waitUntil: "domcontentloaded"});
                await page.waitForFunction(() => Boolean(window.AvalonEventBridge && window.AvalonPlanPersistence));
                await page.waitForTimeout(450);

                const offlineResult = await page.evaluate(() => ({
                    legendText: document.querySelector("#legend")?.innerText ?? "",
                    bodyText: document.body.innerText,
                    hasClock: Boolean(document.querySelector(".clock")),
                    overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
                    uncal: /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i.test(document.body.innerText),
                }));
                assert.equal(offlineResult.hasClock, true);
                assert.equal(offlineResult.overflow, false);
                assert.equal(offlineResult.uncal, false);
                assert.deepEqual(warmExternal, [], "Warm offline restart MUST make zero external requests");
                assert.deepEqual(warmProvider, [], "Warm offline restart MUST make zero provider requests");
                // Missing /frame cache entry must display explicit gap (or no fabricated value)
                if (warmMissed.some(p => p.startsWith("/frame"))) {
                    assert.match(offlineResult.legendText, /Missing cache entry|unavailable/i, "Missing cache entry must display explicit gap");
                }

                // Phase 3: Restart server2 on a new port and inject stale/expired /frame response
                const server2 = await startServer();
                try {
                    await ctx.unroute("**/*");
                    let staleHits = 0;
                    await ctx.route("**/*", route => {
                        const url = new URL(route.request().url());
                        if (url.origin !== server2.origin) {
                            warmExternal.push(url.href);
                            return route.abort();
                        }
                        if (url.pathname === "/frame") {
                            staleHits++;
                            return route.fulfill({
                                status: 200,
                                contentType: "application/json",
                                body: JSON.stringify({why: "Expired local cache entry (stale snapshot)", expires: "2026-12-22T00:00:00Z"}),
                            });
                        }
                        return route.continue();
                    });
                    await page.goto(`${server2.origin}/avalon`, {waitUntil: "networkidle"});
                    await page.waitForFunction(() => /Expired|stale/i.test(document.querySelector("#legend")?.innerText ?? ""));
                    const staleResult = await page.evaluate(() => ({
                        legendText: document.querySelector("#legend")?.innerText ?? "",
                        uncal: /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i.test(document.body.innerText),
                    }));
                    assert.equal(staleResult.uncal, false);
                    assert.ok(staleHits >= 1, "Expected at least one stale/expired /frame response");
                    assert.match(staleResult.legendText, /Expired|stale/i, "Stale/expired response must display explicit gap, no silent fallback");
                    assert.deepEqual(warmExternal, []);
                    assert.deepEqual(pageErrors, []);
                    evidence.offlineReplay = {
                        warmCacheEntries: warmCache.size,
                        warmMissedCount: warmMissed.length,
                        staleHits,
                        externalRequests: warmExternal.length,
                        providerRequests: warmProvider.length,
                        legendAfterMiss: offlineResult.legendText.slice(0, 140),
                        legendAfterStale: staleResult.legendText.slice(0, 140),
                    };
                } finally {
                    await stopServer(server2.child);
                }
            } finally {
                await ctx.close();
            }
        });

        if (process.env.AVALON_EMIT_EVIDENCE === "1") {
            t.diagnostic(`M672_EVIDENCE=${JSON.stringify(evidence)}`);
        }
    } finally {
        if (browser) await browser.close();
        await stopServer(server1.child);
    }
});
