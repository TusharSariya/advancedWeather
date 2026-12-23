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
const DEPART = "2026-12-23T22:00:00Z";
const WIDE_DEADLINE = "2026-12-24T05:00:00Z";
const TIGHT_DEADLINE = "2026-12-24T00:00:00Z";
const SIM_POINTS = [
    [-52.71, 47.56],
    [-52.90, 47.52],
    [-53.15, 47.46],
    [-53.38, 47.43],
    [-53.55, 47.42],
];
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
            const resp = await fetch(`${origin}/site_alternatives.mjs`);
            if (resp.ok) return {origin, child};
        } catch {
            // wait
        }
        await delay(50);
    }
    child.kill("SIGTERM");
    throw new Error("Avalon server failed to start for site_alternatives browser test");
}

function buildSimDataset({geometryStatus = "available", geometryPoints = SIM_POINTS} = {}) {
    return {
        displayAnchors: {
            "alt-west-sim": [-53.18, 47.48],
            "private-home-sim": SECRET_COORD,
        },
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
            return_deadline_utc: WIDE_DEADLINE,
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
                        return_deadline_utc: WIDE_DEADLINE,
                        return_arrival_utc: WIDE_DEADLINE,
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
                        geometry_status: geometryStatus,
                        geometry: geometryPoints ? {points: geometryPoints, point_count: geometryPoints.length, lon_lat_order: true} : null,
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
                        geometry_status: geometryStatus,
                        geometry: null,
                        evidence_mode: "simulation",
                        simulated: true,
                    },
                    schedule: {
                        departure_utc: DEPART,
                        arrival_utc: "2026-12-23T23:09:39Z",
                        setup_seconds: 900,
                        packup_seconds: 600,
                        return_deadline_utc: WIDE_DEADLINE,
                        return_arrival_utc: WIDE_DEADLINE,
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
                {
                    site_id: "alt-west-sim",
                    label: "West Turnout (Sim)",
                    kind: "public",
                    is_baseline: false,
                    status: "routed",
                    route_status: "routed",
                    site_disposition: "unresolved",
                    access_status: "unknown",
                    access_reasons: ["missing_night_access"],
                    can_recommend: false,
                    straight_line_fallback_used: false,
                    duration_seconds: 4800,
                    total_distance_meters: 94000,
                    outbound: {
                        direction: "outbound",
                        from_site: "st-johns",
                        to_site: "alt-west-sim",
                        status: "routed",
                        straight_line_fallback_used: false,
                        duration_seconds: 2400,
                        distance_meters: 47000,
                        geometry_status: "available",
                        geometry: {points: [[-52.71, 47.56], [-52.95, 47.51], [-53.18, 47.48]], point_count: 3, lon_lat_order: true},
                        evidence_mode: "simulation",
                        simulated: true,
                    },
                    return: {direction: "return", duration_seconds: 2400, distance_meters: 47000, status: "routed"},
                    schedule: {
                        departure_utc: DEPART,
                        arrival_utc: "2026-12-23T22:40:00Z",
                        setup_seconds: 900,
                        packup_seconds: 600,
                        return_deadline_utc: WIDE_DEADLINE,
                        return_arrival_utc: WIDE_DEADLINE,
                        latest_feasible_finish_utc: "2026-12-24T04:10:00Z",
                        usable_observing_seconds: 18900,
                        max_feasible_observing_seconds: 18900,
                        total_drive_seconds: 4800,
                        slack_seconds: 0,
                    },
                    reasons: ["access_unresolved"],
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

test("Design A site alternatives work offline at 1366px and 320px across both basemaps", async t => {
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
                    await context.route("**/*", route => {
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
                    await page.waitForFunction(() => Boolean(window.AvalonSiteAlternatives && window.AvalonPlanStore));

                    // Existing invariants intact and zero unrequested storage writes on load.
                    const initial = await page.evaluate(async () => ({
                        moreLinks: document.querySelectorAll(".avalon-more > a").length,
                        docOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
                        routeLinesOnLoad: document.querySelectorAll('[data-role="osrm-route-line"]').length,
                        localKeys: Object.keys(localStorage),
                        sessionLen: sessionStorage.length,
                        cookies: document.cookie,
                        indexes: (await indexedDB.databases()).length,
                        caches: (await caches.keys()).length,
                    }));
                    assert.equal(initial.moreLinks, 5);
                    assert.equal(initial.docOverflow, false);
                    assert.equal(initial.routeLinesOnLoad, 0, "No silent fixture route drawn on load");
                    assert.deepEqual(initial.localKeys, []);
                    assert.equal(initial.sessionLen, 0);
                    assert.equal(initial.cookies, "");
                    assert.equal(initial.indexes, 0);
                    assert.equal(initial.caches, 0);

                    // Explicit opt-in #738 summary replay hits real server endpoints & draws 0 straight lines.
                    await page.locator("#site-alternatives-toggle").click();
                    await page.locator("#site-alternatives-panel").waitFor({state: "visible"});
                    await page.locator("#alt-load-replay-btn").click();
                    await page.waitForFunction(() => window.AvalonSiteAlternatives.getState().items.length >= 2);
                    const summary738 = await page.evaluate(() => ({
                        routeLines: document.querySelectorAll('[data-role="osrm-route-line"]').length,
                        callout: document.querySelector("#site-alternatives-callout")?.textContent ?? "",
                        geomStatus: document.querySelector("#site-alternatives-callout")?.dataset.geometryStatus ?? "",
                        hasHome: window.AvalonSiteAlternatives.getState().preserved_home,
                    }));
                    assert.equal(summary738.routeLines, 0, "Real #738 summary (overview=false) must draw 0 straight-line substitutes");
                    assert.equal(summary738.hasHome, true);

                    // Select Whitbourne in #738 summary to verify explicit geometry-unavailable gap text.
                    await page.evaluate(() => window.AvalonSiteAlternatives.selectAlternative("whitbourne"));
                    const whit738Callout = await page.locator("#site-alternatives-callout").textContent();
                    assert.match(whit738Callout, /unavailable_in_summary_reference/i);
                    assert.match(whit738Callout, /no straight-line substitute/i);
                    assert.equal(await page.locator('[data-role="osrm-route-line"]').count(), 0);

                    // Close panel to verify drawer-closed pin selection in Map view.
                    await page.locator(".alt-close-btn").click();
                    await page.locator("#site-alternatives-panel").waitFor({state: "hidden"});

                    // Load simulated Design A dataset WITH real OSRM polyline points & viewing cones.
                    const ds = buildSimDataset();
                    const afterLoad = await page.evaluate(payload => {
                        return window.AvalonSiteAlternatives.loadDataset(payload);
                    }, ds);
                    assert.equal(afterLoad.recommended_site_id, "whitbourne");
                    assert.equal(afterLoad.has_drive_line, true);

                    // Verify OSRM polyline, endpoints, callout, and viewing cone sectors on BOTH basemaps.
                    await page.locator(".avalon-layers-toggle").click();
                    for (const basemap of ["map", "satellite"]) {
                        await page.locator('[aria-label="Background"]').selectOption(basemap);
                        await page.waitForFunction(bm =>
                            document.querySelector("#site-alternatives-overlay")?.getAttribute("data-basemap") === bm,
                            basemap,
                        );
                        const renderCheck = await page.evaluate(() => {
                            const line = document.querySelector('[data-role="osrm-route-line"]');
                            const originPt = document.querySelector('[data-role="route-origin-endpoint"]');
                            const destPt = document.querySelector('[data-role="route-dest-endpoint"]');
                            const clearSectors = document.querySelectorAll('.alt-cone-clear').length;
                            const obstrSectors = document.querySelectorAll('.alt-cone-obstructed').length;
                            const unkSectors = document.querySelectorAll('.alt-cone-unknown').length;
                            const calloutText = document.querySelector("#site-alternatives-callout")?.textContent ?? "";
                            return {
                                hasLine: Boolean(line),
                                straightAttr: line?.getAttribute("data-straight-line"),
                                ptCount: Number(line?.getAttribute("data-point-count") ?? 0),
                                hasOrigin: Boolean(originPt),
                                hasDest: Boolean(destPt),
                                clearSectors,
                                obstrSectors,
                                unkSectors,
                                calloutText,
                            };
                        });
                        assert.equal(renderCheck.hasLine, true, `OSRM line missing on ${basemap}`);
                        assert.equal(renderCheck.straightAttr, "false");
                        assert.equal(renderCheck.ptCount, SIM_POINTS.length);
                        assert.equal(renderCheck.hasOrigin, true);
                        assert.equal(renderCheck.hasDest, true);
                        assert.ok(renderCheck.clearSectors >= 1);
                        assert.ok(renderCheck.obstrSectors >= 1);
                        assert.ok(renderCheck.unkSectors >= 1);
                        assert.match(renderCheck.calloutText, /89\.8 km/);
                        assert.match(renderCheck.calloutText, /1h 10m/);
                        assert.match(renderCheck.calloutText, /ETA/i);
                    }
                    await page.locator(".avalon-layers-close").click();

                    // Switch pin WITH Trip drawer CLOSED (Map view): atomic revision update & distinct recommendedSiteId.
                    const seqBefore = afterLoad.revision_seq;
                    await page.locator('.alt-pin[data-site-id="alt-west-sim"]').click();
                    const switched = await page.evaluate(() => window.AvalonSiteAlternatives.getState());
                    assert.equal(switched.revision_seq, seqBefore + 1);
                    assert.equal(switched.inspected_site_id, "alt-west-sim");
                    assert.equal(switched.recommended_site_id, "whitbourne");
                    assert.equal(switched.is_inspecting_alternative, true);
                    assert.match(await page.locator("#site-alternatives-callout").textContent(), /inspecting alternative/i);

                    // Stay home clears the drive line.
                    await page.locator("#site-alternatives-toggle").click();
                    await page.locator("#site-alternatives-panel").waitFor({state: "visible"});
                    await page.locator("#alt-stay-home-btn").click();
                    const homeCheck = await page.evaluate(() => ({
                        lines: document.querySelectorAll('[data-role="osrm-route-line"]').length,
                        isHome: window.AvalonSiteAlternatives.getState().is_home_active,
                        rec: window.AvalonSiteAlternatives.getState().recommended_site_id,
                    }));
                    assert.equal(homeCheck.lines, 0, "Stay home must clear the drive line");
                    assert.equal(homeCheck.isHome, true);
                    assert.equal(homeCheck.rec, "whitbourne");

                    // Accessible keyboard navigation works inside panel without switching Map/Compare/Trip view.
                    const firstOpt = page.locator('#site-alternatives-list [role="option"]').first();
                    await firstOpt.focus();
                    await page.keyboard.press("ArrowDown");
                    await page.keyboard.press("Enter");
                    assert.equal(await page.evaluate(() => document.body.dataset.avalonView), "map");

                    // Tightening return deadline removes infeasible route, invalidates advice, keeps home visible.
                    const tightState = await page.evaluate(deadline => {
                        return window.AvalonSiteAlternatives.tightenConstraints({returnDeadlineUtc: deadline});
                    }, TIGHT_DEADLINE);
                    assert.equal(tightState.recommended_site_id, null);
                    assert.equal(tightState.advice_status, "invalidated");
                    assert.equal(tightState.no_feasible_drive, true);
                    assert.equal(tightState.preserved_home, true);
                    assert.equal(await page.locator('[data-role="osrm-route-line"]').count(), 0);
                    assert.match(await page.locator("#site-alternatives-advice").textContent(), /invalidated/i);

                    // Missing geometry negative case draws 0 straight lines.
                    await page.evaluate(payload => {
                        window.AvalonSiteAlternatives.loadDataset(payload);
                    }, buildSimDataset({geometryStatus: "redacted_private_endpoint", geometryPoints: null}));
                    assert.equal(await page.locator('[data-role="osrm-route-line"]').count(), 0);
                    assert.match(await page.locator("#site-alternatives-callout").textContent(), /redacted_private_endpoint/i);

                    // Privacy & uncalibrated probability checks across DOM, URL, and storage.
                    const audit = await page.evaluate(secret => {
                        const text = document.body.innerText;
                        const url = location.href;
                        const serialized = JSON.stringify(window.AvalonSiteAlternatives.getState());
                        const leaks = secret.some(v => {
                            const tok = v.toFixed(4);
                            return text.includes(tok) || url.includes(tok) || serialized.includes(tok);
                        });
                        const uncalClaim = /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i.test(text);
                        const docOverflow = document.documentElement.scrollWidth > document.documentElement.clientWidth;
                        return {leaks, uncalClaim, docOverflow};
                    }, SECRET_COORD);
                    assert.equal(audit.leaks, false, "Private coordinate must never leak to DOM/URL/state");
                    assert.equal(audit.uncalClaim, false, "No uncalibrated probability claim allowed");
                    assert.equal(audit.docOverflow, false, `Horizontal overflow at ${viewport.width}px`);

                    // Verify Trip view keeps #trip-v4-slot as article.firstElementChild.
                    await page.getByRole("button", {name: "Trip"}).click();
                    await page.waitForFunction(() => document.querySelector("article")?.firstElementChild?.id === "trip-v4-slot");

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
