// M6.4 Epic #820 combined integration verification across all four merged modules:
// - M6.4.1 (#836) site_shortlist.py        -> POST /avalon/sites/shortlist
// - M6.4.2 (#839) local_routing.py         -> POST /avalon/routes/round-trip
// - M6.4.3 (#840) site_viewing_direction.py -> POST /avalon/sites/viewing-direction
// - M6.4.4 (#841) site_alternatives.mjs    -> headless controller + Playwright Design A map
//
// Also repeats the full pipeline with an expired source and compares against the
// pinned M5 replay (GET /avalon/reachability) and retained #738 summary reference.
// Offline, loopback-only, $0 spend, zero external network requests.

import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {createHash} from "node:crypto";
import {once} from "node:events";
import {createServer} from "node:net";
import {resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";
import {setTimeout as delay} from "node:timers/promises";

import {
    assertNoCoordinateLeak,
    assertNoForbiddenCoordKeys,
    assertNoUncalibratedProbabilityClaims,
    createSiteAlternativesController,
} from "./site_alternatives.mjs";

const VENV_PYTHON = "/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python";
const PLAYWRIGHT_MODULE = process.env.PLAYWRIGHT_MODULE ??
    "/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/web/node_modules/playwright/index.mjs";

const CUTOFF_UTC = "2026-12-23T21:00:00Z";          // 2026-12-23T17:30:00-03:30 NST
const DEPART_UTC = "2026-12-23T22:00:00Z";          // 2026-12-23T18:30:00-03:30 NST
const ARRIVAL_UTC = "2026-12-23T22:00:00Z";         // 2026-12-23T18:30:00-03:30 NST
const OBS_START_UTC = "2026-12-23T22:15:00Z";       // 2026-12-23T18:45:00-03:30 NST
const OBS_END_UTC = "2026-12-23T23:15:00Z";         // 2026-12-23T19:45:00-03:30 NST
const PACKUP_END_UTC = "2026-12-23T23:30:00Z";      // 2026-12-23T20:00:00-03:30 NST
const EXIT_UTC = "2026-12-23T23:35:00Z";            // 2026-12-23T20:05:00-03:30 NST
const WIDE_DEADLINE_UTC = "2026-12-24T05:00:00Z";   // 2026-12-24T01:30:00-03:30 NST
const TIGHT_DEADLINE_UTC = "2026-12-24T00:00:00Z";  // 2026-12-23T20:30:00-03:30 NST
const EXPIRED_AS_OF_UTC = "2027-02-15T00:00:00Z";

// Synthetic public-corridor road polyline (lon, lat order) for simulated routing checks.
const WHITBOURNE_SIM_POLYLINE = [
    [-52.71, 47.56],
    [-52.90, 47.52],
    [-53.15, 47.46],
    [-53.38, 47.43],
    [-53.55, 47.42],
];
const DISTANT_SIM_POLYLINE = [
    [-52.71, 47.56],
    [-53.05, 47.50],
    [-53.55, 47.42],
    [-53.95, 47.35],
];
// Synthetic secret coordinates for private custom pin (MUST never leak into API, DOM, state, URL, or storage).
const SECRET_CUSTOM_COORD = [-52.73419, 47.58127];

const REQUIRED_COMPONENTS = [
    "road_endpoint",
    "parking",
    "walk",
    "observing_position",
    "exit",
    "gate",
];

function makeAccessRecords({
    prefix,
    basis = "simulated",
    permission = "allowed",
    releasedAt = "2026-12-23T19:00:00Z",
    receivedAt = "2026-12-23T19:15:00Z",
    validFrom = "2026-12-23T21:00:00Z",
    validThrough = "2026-12-24T06:00:00Z",
    expiresAt = "2026-12-24T06:00:00Z",
    revision = 1,
    override = null,
}) {
    return REQUIRED_COMPONENTS.map(comp => {
        const direction = comp === "road_endpoint" ? "outbound" : (comp === "exit" ? "return" : "both");
        const rec = {
            id: `${prefix}-${comp}-v${revision}`,
            component: comp,
            direction,
            vehicle: "passenger_car",
            basis,
            source_id: "m6-epic4-sim-authority",
            revision,
            released_at: releasedAt,
            received_at: receivedAt,
            valid_from: validFrom,
            valid_through: validThrough,
            expires_at: expiresAt,
            permission,
            season: "allowed",
            reservation: "not_required",
        };
        if (comp === "gate") {
            rec.permitted_from = validFrom;
            rec.permitted_through = validThrough;
        }
        if (override && override[comp]) Object.assign(rec, override[comp]);
        return rec;
    });
}

function makeSimGraph({
    expiresUtc = "2027-01-31T00:00:00Z",
    receivedUtc = "2026-12-20T01:00:00Z",
    maxAgeDays = 30,
} = {}) {
    const edition = "synthetic-avalon-m6-epic4.osm.pbf";
    return {
        schema_version: "avalon-osrm-graph/v1",
        graph_id: `m6-epic4-sim:${edition}`,
        source_edition: edition,
        attribution: "© OpenStreetMap contributors (synthetic M6.4 integration fixture)",
        licence: "ODbL 1.0",
        pbf_replication_utc: "2026-12-20T00:00:00Z",
        received_utc: receivedUtc,
        expires_utc: expiresUtc,
        max_age_days: maxAgeDays,
        algorithm: "MLD",
        engine: "osrm-backend@v6.0.0",
        manifest_sha256: createHash("sha256").update(edition).digest("hex"),
        evidence_mode: "simulation",
        data_kind: "simulated_road_graph",
        edges: [
            // Whitbourne: 40 min outbound + 40 min return = 80 min (passes 90-min round-trip cap).
            {
                edge_id: "e-out-whitbourne",
                from_site: "st-johns",
                to_site: "whitbourne",
                duration_seconds: 2400,
                distance_meters: 89000,
                geometry: {points: WHITBOURNE_SIM_POLYLINE},
            },
            {
                edge_id: "e-ret-whitbourne",
                from_site: "whitbourne",
                to_site: "st-johns",
                duration_seconds: 2400,
                distance_meters: 88500,
                geometry: {points: [...WHITBOURNE_SIM_POLYLINE].reverse()},
            },
            // Manual private custom pin: routable, but geometry MUST be redacted.
            {
                edge_id: "e-out-custom",
                from_site: "st-johns",
                to_site: "custom-pin-sim",
                duration_seconds: 1200,
                distance_meters: 18000,
                geometry: {points: [[-52.71, 47.56], [-52.72, 47.57], SECRET_CUSTOM_COORD]},
            },
            {
                edge_id: "e-ret-custom",
                from_site: "custom-pin-sim",
                to_site: "st-johns",
                duration_seconds: 1200,
                distance_meters: 18000,
                geometry: {points: [SECRET_CUSTOM_COORD, [-52.72, 47.57], [-52.71, 47.56]]},
            },
            // Distant site: 65 min outbound + 60 min return = 125 min (MUST fail 90-min cap).
            {
                edge_id: "e-out-125m",
                from_site: "st-johns",
                to_site: "distant-125m",
                duration_seconds: 3900,
                distance_meters: 112000,
                geometry: {points: DISTANT_SIM_POLYLINE},
            },
            {
                edge_id: "e-ret-125m",
                from_site: "distant-125m",
                to_site: "st-johns",
                duration_seconds: 3600,
                distance_meters: 110000,
                geometry: {points: [...DISTANT_SIM_POLYLINE].reverse()},
            },
            // Closed-at-arrival site has a road edge, but road MUST NOT override closed access.
            {
                edge_id: "e-out-closed",
                from_site: "st-johns",
                to_site: "closed-at-arrival",
                duration_seconds: 900,
                distance_meters: 14000,
            },
            {
                edge_id: "e-ret-closed",
                from_site: "closed-at-arrival",
                to_site: "st-johns",
                duration_seconds: 900,
                distance_meters: 14000,
            },
            // Unknown-access dark park has a road edge, but road MUST NOT override unknown access.
            {
                edge_id: "e-out-unknown-dark",
                from_site: "st-johns",
                to_site: "unknown-dark-park",
                duration_seconds: 1500,
                distance_meters: 32000,
            },
            {
                edge_id: "e-ret-unknown-dark",
                from_site: "unknown-dark-park",
                to_site: "st-johns",
                duration_seconds: 1500,
                distance_meters: 32000,
            },
            // Intentionally NO edges for "unmapped-park" to prove ZERO straight-line fallback.
        ],
    };
}

function buildTrackSweepingEast() {
    // Sweeps 80° -> 100° over 60 min (1° every 3 min) at constant 12° altitude.
    return [
        {utc: "2026-12-23T22:00:00Z", azimuth_deg: 80.0, altitude_deg: 12.0},
        {utc: "2026-12-23T23:00:00Z", azimuth_deg: 100.0, altitude_deg: 12.0},
    ];
}

function byId(list, key = "site_id") {
    return Object.fromEntries(list.map(item => [item[key], item]));
}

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
    throw new Error("Avalon server failed to start for M6.4 epic integration test");
}

async function postJson(origin, path, body) {
    const resp = await fetch(`${origin}${path}`, {
        method: "POST",
        headers: {"content-type": "application/json", origin},
        body: JSON.stringify(body),
    });
    const text = await resp.text();
    assert.equal(resp.headers.get("cache-control"), "no-store", `${path} must emit Cache-Control: no-store`);
    assert.equal(resp.status, 200, `${path} failed (${resp.status}): ${text.slice(0, 400)}`);
    return JSON.parse(text);
}

function buildShortlistRequest({asOfUtc = null} = {}) {
    const req = {
        decision_cutoff_utc: CUTOFF_UTC,
        evidence_mode: "simulation",
        use_catalogue: false,
        visit: {
            arrival_utc: ARRIVAL_UTC,
            observing_start_utc: OBS_START_UTC,
            observing_end_utc: OBS_END_UTC,
            packup_end_utc: PACKUP_END_UTC,
            exit_utc: EXIT_UTC,
        },
        sites: [
            {
                site_id: "home",
                label: "Home (St. John's)",
                kind: "home",
                access_records: makeAccessRecords({prefix: "home"}),
            },
            {
                site_id: "custom-pin-sim",
                label: "Manual Custom Pin (Sim)",
                kind: "custom",
                access_records: makeAccessRecords({prefix: "custom"}),
            },
            {
                site_id: "whitbourne",
                label: "Whitbourne (Sim)",
                kind: "public",
                access_records: [
                    ...makeAccessRecords({prefix: "whit"}),
                    // Late closure received 1 minute AFTER cutoff -> MUST be excluded from replay.
                    {
                        id: "whit-late-closure",
                        component: "gate",
                        direction: "both",
                        vehicle: "passenger_car",
                        basis: "simulated",
                        source_id: "m6-epic4-sim-authority",
                        revision: 2,
                        released_at: "2026-12-23T21:00:30Z",
                        received_at: "2026-12-23T21:01:00Z",
                        valid_from: "2026-12-23T21:00:00Z",
                        valid_through: "2026-12-24T06:00:00Z",
                        expires_at: "2026-12-24T06:00:00Z",
                        permission: "closed",
                        season: "allowed",
                        reservation: "not_required",
                    },
                ],
            },
            {
                site_id: "closed-at-arrival",
                label: "Nearby Day-Use Park",
                kind: "public",
                aliases: ["Day Use Park"],
                spatial_ref: "ref:day-use-park",
                opening_hours: [
                    {
                        id: "nearby-hours-v1",
                        basis: "simulated",
                        released_at: "2026-12-23T18:00:00Z",
                        received_at: "2026-12-23T18:05:00Z",
                        valid_from: "2026-12-23T00:00:00Z",
                        valid_through: "2026-12-25T00:00:00Z",
                        expires_at: "2026-12-25T00:00:00Z",
                        rules: [{days: "all", open_local: "08:00", close_local: "18:00"}],
                    },
                ],
                access_records: makeAccessRecords({prefix: "closed-park"}),
            },
            // Duplicate alias entry claiming allowed access -> union merge MUST NOT mask closure!
            {
                site_id: "closed-park-dup",
                label: "Day-Use Park Alias",
                kind: "public",
                aliases: ["day use park"],
                spatial_ref: "ref:day-use-park",
                access_records: makeAccessRecords({prefix: "closed-dup", revision: 2}),
            },
            {
                site_id: "unknown-dark-park",
                label: "Dark-Sky Park (Unverified Access)",
                kind: "public",
                access_records: makeAccessRecords({
                    prefix: "unk-dark",
                    override: {parking: {permission: "unknown"}},
                }),
            },
            {
                site_id: "distant-125m",
                label: "Distant Headland (125 min RT)",
                kind: "public",
                access_records: makeAccessRecords({prefix: "dist"}),
            },
            {
                site_id: "unmapped-park",
                label: "Unmapped Trailhead (No Graph)",
                kind: "public",
                access_records: makeAccessRecords({prefix: "unmap"}),
            },
        ],
    };
    if (asOfUtc) req.as_of_utc = asOfUtc;
    return req;
}

function buildViewingDirectionRequest(shortlist, {
    asOfUtc = null,
    terrainExpiresUtc = "2026-12-24T12:00:00Z",
} = {}) {
    const allShortlist = [
        ...shortlist.eligible,
        ...shortlist.excluded,
        ...shortlist.unresolved,
    ];
    const sMap = byId(allShortlist);
    const track = buildTrackSweepingEast();

    const freshBuildings = siteId => ({
        site_id: siteId,
        source: "synthetic-footprints",
        edition: "m6-epic4-sim-v1",
        vertical_datum: "CGVD2013",
        evidence_kind: "simulation",
        release_utc: "2026-12-23T18:00:00Z",
        received_utc: "2026-12-23T18:30:00Z",
        expires_utc: terrainExpiresUtc,
        covered: true,
        obstacles: [],
    });
    const freshDarkLighting = siteId => ({
        site_id: siteId,
        source: "synthetic-viirs",
        edition: "m6-epic4-sim-v1",
        product: "daily",
        units: "nW cm^-2 sr^-1",
        date: "2026-12-22",
        evidence_kind: "simulation",
        release_utc: "2026-12-23T18:00:00Z",
        received_utc: "2026-12-23T18:30:00Z",
        expires_utc: terrainExpiresUtc,
        sectors: [
            {
                azimuth_min_deg: 0.0,
                azimuth_max_deg: 360.0,
                radiance: 0.0,
                local_glare: "none",
                snow_flag: "snow_free",
                lunar_flag: "none",
            },
        ],
    });

    const req = {
        decision_cutoff_utc: CUTOFF_UTC,
        event_id: "m6-epic4-east-sweep",
        target: "Synthetic Target (80→100° E @ 12° alt)",
        evidence_kind: "simulation",
        event_interval: {
            start_utc: "2026-12-23T22:00:00Z",
            end_utc: "2026-12-23T23:00:00Z",
        },
        sites: [
            {
                site_id: "whitbourne",
                label: "Whitbourne (Sim)",
                access_status: sMap.whitbourne.access_status,
                access_disposition: sMap.whitbourne.disposition,
                access_reasons: sMap.whitbourne.reasons,
                track,
                terrain: {
                    site_id: "whitbourne",
                    source: "synthetic-hrdem",
                    edition: "m6-epic4-sim-v1",
                    product: "HRDEM",
                    resolution_m: 1.0,
                    sector_width_deg: 2.0,
                    vertical_datum: "CGVD2013",
                    evidence_kind: "simulation",
                    release_utc: "2026-12-23T18:00:00Z",
                    received_utc: "2026-12-23T18:30:00Z",
                    expires_utc: terrainExpiresUtc,
                    complete: true,
                    sectors: [
                        {azimuth_min_deg: 80.0, azimuth_max_deg: 88.0, elevation_deg: 2.0, margin_deg: 0.5},
                        {azimuth_min_deg: 88.0, azimuth_max_deg: 94.0, elevation_deg: 18.0, margin_deg: 0.5},
                        {azimuth_min_deg: 94.0, azimuth_max_deg: 100.0, elevation_deg: 2.0, margin_deg: 0.5},
                    ],
                },
                buildings: freshBuildings("whitbourne"),
                lighting: freshDarkLighting("whitbourne"),
            },
            {
                // Manual custom pin with NO terrain layer -> MUST stay unknown (never clear).
                site_id: "custom-pin-sim",
                label: "Manual Custom Pin (Sim)",
                access_status: sMap["custom-pin-sim"].access_status,
                access_disposition: sMap["custom-pin-sim"].disposition,
                access_reasons: sMap["custom-pin-sim"].reasons,
                track,
                buildings: freshBuildings("custom-pin-sim"),
                lighting: freshDarkLighting("custom-pin-sim"),
            },
            {
                // Dark sky + clear terrain MUST NEVER prove unknown access.
                site_id: "unknown-dark-park",
                label: "Dark-Sky Park (Unverified Access)",
                access_status: sMap["unknown-dark-park"].access_status,
                access_disposition: sMap["unknown-dark-park"].disposition,
                access_reasons: sMap["unknown-dark-park"].reasons,
                track,
                terrain: {
                    site_id: "unknown-dark-park",
                    source: "synthetic-hrdem",
                    edition: "m6-epic4-sim-v1",
                    product: "HRDEM",
                    resolution_m: 1.0,
                    sector_width_deg: 2.0,
                    vertical_datum: "CGVD2013",
                    evidence_kind: "simulation",
                    release_utc: "2026-12-23T18:00:00Z",
                    received_utc: "2026-12-23T18:30:00Z",
                    expires_utc: terrainExpiresUtc,
                    complete: true,
                    sectors: [
                        {azimuth_min_deg: 80.0, azimuth_max_deg: 100.0, elevation_deg: 0.0, margin_deg: 0.5},
                    ],
                },
                buildings: freshBuildings("unknown-dark-park"),
                lighting: freshDarkLighting("unknown-dark-park"),
            },
            {
                // Dark sky + clear terrain MUST NOT override closed-at-arrival exclusion.
                site_id: "closed-at-arrival",
                label: "Nearby Day-Use Park",
                access_status: sMap["closed-at-arrival"].access_status,
                access_disposition: sMap["closed-at-arrival"].disposition,
                access_reasons: sMap["closed-at-arrival"].reasons,
                track,
                terrain: {
                    site_id: "closed-at-arrival",
                    source: "synthetic-hrdem",
                    edition: "m6-epic4-sim-v1",
                    product: "HRDEM",
                    resolution_m: 1.0,
                    sector_width_deg: 2.0,
                    vertical_datum: "CGVD2013",
                    evidence_kind: "simulation",
                    release_utc: "2026-12-23T18:00:00Z",
                    received_utc: "2026-12-23T18:30:00Z",
                    expires_utc: terrainExpiresUtc,
                    complete: true,
                    sectors: [
                        {azimuth_min_deg: 80.0, azimuth_max_deg: 100.0, elevation_deg: 0.0, margin_deg: 0.5},
                    ],
                },
                buildings: freshBuildings("closed-at-arrival"),
                lighting: freshDarkLighting("closed-at-arrival"),
            },
        ],
    };
    if (asOfUtc) req.as_of_utc = asOfUtc;
    return req;
}

test("M6.4 Epic #820 end-to-end HTTP pipeline, expired source replay, and M5 comparison", async () => {
    const {origin, child} = await startServer();
    try {
        // ---- STAGE 1: POST /avalon/sites/shortlist (#836) ----
        const shortlist = await postJson(origin, "/avalon/sites/shortlist", buildShortlistRequest());
        assertNoForbiddenCoordKeys(shortlist);
        assert.equal(shortlist.schema_version, "avalon-site-shortlist/v1");
        assert.equal(shortlist.display_timezone, "America/St_Johns");
        assert.equal(shortlist.probability_claim_status, "uncalibrated-withheld");
        assert.equal(shortlist.silent_fallback_permitted, false);
        assert.equal(shortlist.evidence_mode, "simulation");
        assert.ok(shortlist.eligible.every(e => e.simulated === true), "Eligible simulation entries must be flagged simulated: true");

        const elig = byId(shortlist.eligible);
        const excl = byId(shortlist.excluded);
        const unres = byId(shortlist.unresolved);

        // Eligible simulation sites
        for (const id of ["home", "custom-pin-sim", "whitbourne", "distant-125m", "unmapped-park"]) {
            assert.ok(elig[id], `${id} should be eligible in simulation mode`);
        }
        // Closed-at-arrival excluded; duplicate alias did NOT mask closure!
        assert.ok(excl["closed-at-arrival"], "closed-at-arrival must be excluded");
        assert.ok(excl["closed-at-arrival"].reasons.includes("closed_at_arrival"));
        assert.equal(excl["closed-park-dup"], undefined, "duplicate alias must be merged");
        assert.ok(shortlist.deduplication_log.length >= 1, "deduplication_log must record alias merge");
        // Unknown access NEVER promoted
        assert.ok(unres["unknown-dark-park"], "unknown-dark-park must stay unresolved");
        assert.equal(unres["unknown-dark-park"].access_status, "unknown");
        // Late closure after cutoff excluded into late_records_excluded
        assert.ok(
            shortlist.late_records_excluded.includes("whit-late-closure"),
            "late closure after cutoff must be excluded from 21:00Z replay",
        );

        // ---- STAGE 2: POST /avalon/routes/round-trip (#839) ----
        const routing = await postJson(origin, "/avalon/routes/round-trip", {
            decision_cutoff_utc: CUTOFF_UTC,
            origin_site_id: "st-johns",
            departure_utc: DEPART_UTC,
            return_deadline_utc: WIDE_DEADLINE_UTC,
            setup_seconds: 900,
            packup_seconds: 600,
            min_observing_seconds: 1800,
            max_round_trip_drive_seconds: 5400, // 90-min round-trip cap
            shortlist,
            graph: makeSimGraph(),
        });
        assertNoForbiddenCoordKeys(routing);
        assert.equal(routing.schema_version, "avalon-local-routing/v1");
        assert.equal(routing.graph_status, "ready");
        assert.equal(routing.probability_claim_status, "uncalibrated-withheld");

        const routes = byId(routing.routes);
        // Home baseline: 0 drive seconds, routable
        assert.equal(routes.home.route_status, "routed");
        assert.equal(routes.home.duration_seconds, 0);
        // Whitbourne: 80 min RT <= 90 min cap, public OSRM polyline available, recommendable in sim
        assert.equal(routes.whitbourne.route_status, "routed");
        assert.equal(routes.whitbourne.duration_seconds, 4800);
        assert.equal(routes.whitbourne.outbound.geometry_status, "available");
        assert.equal(routes.whitbourne.outbound.geometry.points.length, 5);
        assert.equal(routes.whitbourne.can_recommend, true);
        assert.equal(routes.whitbourne.straight_line_fallback_used, false);
        // Manual custom pin: routable, but geometry redacted (privacy)
        assert.equal(routes["custom-pin-sim"].route_status, "routed");
        assert.equal(routes["custom-pin-sim"].outbound.geometry, null);
        assert.equal(routes["custom-pin-sim"].outbound.geometry_status, "redacted_private_endpoint");
        assertNoCoordinateLeak(JSON.stringify(routing), [SECRET_CUSTOM_COORD]);
        // Distant site: 125 min RT > 90 min cap -> EXCLUDED
        assert.equal(routes["distant-125m"].route_status, "excluded");
        assert.equal(routes["distant-125m"].can_recommend, false);
        assert.ok(routes["distant-125m"].reasons.includes("drive_cap_exceeded"));
        assert.ok(routes["distant-125m"].reasons.includes("round_trip_drive_cap_exceeded"));
        // Unmapped park: missing graph coverage -> UNAVAILABLE, ZERO straight-line fallback
        assert.equal(routes["unmapped-park"].route_status, "unavailable");
        assert.equal(routes["unmapped-park"].duration_seconds, null);
        assert.equal(routes["unmapped-park"].straight_line_fallback_used, false);
        assert.ok(routes["unmapped-park"].reasons.includes("missing_road_graph_coverage"));
        // Road NEVER overrides closed or unknown access
        assert.equal(routes["closed-at-arrival"].can_recommend, false);
        assert.equal(routes["closed-at-arrival"].access_status, "closed");
        assert.equal(routes["unknown-dark-park"].can_recommend, false);
        assert.equal(routes["unknown-dark-park"].access_status, "unknown");

        // ---- STAGE 3: POST /avalon/sites/viewing-direction (#840) ----
        const viewing = await postJson(
            origin,
            "/avalon/sites/viewing-direction",
            buildViewingDirectionRequest(shortlist),
        );
        assertNoForbiddenCoordKeys(viewing);
        assert.equal(viewing.schema_version, "avalon-site-viewing-direction/v1");
        assert.equal(viewing.probability_claim_status, "uncalibrated-withheld");

        const vSites = byId(viewing.sites);
        // Whitbourne ridge (88°..94°, 18° ± 0.5°) removes ONLY obstructed interval!
        assert.equal(vSites.whitbourne.layer_status.terrain.usable, true);
        assert.equal(vSites.whitbourne.segments.length, 3);
        assert.deepEqual(
            vSites.whitbourne.segments.map(s => s.status),
            ["clear", "obstructed", "clear"],
        );
        assert.equal(vSites.whitbourne.segments[1].cause, "terrain_ridge");
        assert.equal(vSites.whitbourne.segments[1].start_utc, "2026-12-23T22:24:00Z");
        assert.equal(vSites.whitbourne.segments[1].end_utc, "2026-12-23T22:42:00Z");
        assert.equal(vSites.whitbourne.segments[1].duration_seconds, 1080);
        const clearTotal = vSites.whitbourne.clear_intervals.reduce((sum, s) => sum + s.duration_seconds, 0);
        assert.equal(clearTotal, 2520);
        assert.equal(vSites.whitbourne.layer_status.terrain.sector_width_deg, 2.0);
        // Missing terrain stays unknown
        assert.equal(vSites["custom-pin-sim"].overall_status, "unknown");
        assert.equal(vSites["custom-pin-sim"].layer_status.terrain.usable, false);
        assert.deepEqual(vSites["custom-pin-sim"].clear_intervals, []);
        // Darkness NEVER proves access (unknown or closed)
        assert.equal(vSites["unknown-dark-park"].overall_status, "clear");
        assert.equal(vSites["unknown-dark-park"].access_status, "unknown");
        assert.equal(vSites["unknown-dark-park"].access_disposition, "unresolved");
        assert.equal(vSites["unknown-dark-park"].darkness_cannot_prove_access, true);
        assert.equal(vSites["closed-at-arrival"].overall_status, "clear");
        assert.equal(vSites["closed-at-arrival"].access_status, "closed");
        assert.equal(vSites["closed-at-arrival"].access_disposition, "excluded");

        // ---- STAGE 4: site_alternatives.mjs headless controller (#841) ----
        // First confirm bounding cap (maxAlternatives: 5) preserves home + manual pin.
        const boundedCtrl = createSiteAlternativesController({maxAlternatives: 5});
        const boundedState = boundedCtrl.loadDataset({
            shortlist,
            routing,
            viewingDirection: viewing,
            manualSiteId: "custom-pin-sim",
            recommendedSiteId: "whitbourne",
            inspectedSiteId: "whitbourne",
            displayAnchors: {"custom-pin-sim": SECRET_CUSTOM_COORD},
        });
        assert.equal(boundedState.items.length, 5);
        assert.ok(boundedState.omitted_count >= 1);
        assert.equal(boundedState.preserved_home, true);
        assert.equal(boundedState.preserved_manual, true);

        // Full controller view to inspect all 7 sites directly.
        const ctrl = createSiteAlternativesController({maxAlternatives: 8});
        const initialState = ctrl.loadDataset({
            shortlist,
            routing,
            viewingDirection: viewing,
            manualSiteId: "custom-pin-sim",
            recommendedSiteId: "whitbourne",
            inspectedSiteId: "whitbourne",
            displayAnchors: {"custom-pin-sim": SECRET_CUSTOM_COORD},
        });
        assertNoForbiddenCoordKeys(initialState);
        assertNoCoordinateLeak(JSON.stringify(initialState), [SECRET_CUSTOM_COORD]);
        assertNoUncalibratedProbabilityClaims(JSON.stringify(initialState));
        assert.equal(initialState.probability_claim_status, "uncalibrated-withheld");
        assert.equal(initialState.preserved_home, true);
        assert.equal(initialState.preserved_manual, true);
        assert.equal(initialState.recommended_site_id, "whitbourne");
        assert.equal(initialState.has_drive_line, true);
        assert.equal(initialState.items.find(i => i.site_id === "whitbourne").geometry_available, true);
        assert.equal(initialState.items.find(i => i.site_id === "custom-pin-sim").geometry_available, false);
        assert.equal(initialState.items.find(i => i.site_id === "unmapped-park").geometry_available, false);
        // Viewing cone on whitbourne maps real #840 sector_profile -> clear, obstructed, clear
        // (outer lighting-only sectors outside 80°..100° remain unknown — never promoted to clear).
        const whitCone = initialState.items.find(i => i.site_id === "whitbourne").viewingCone;
        const coveredWhitSectors = whitCone.sectors.filter(s => s.status !== "unknown");
        assert.deepEqual(coveredWhitSectors.map(s => s.status), ["clear", "obstructed", "clear"]);
        // Unknown terrain on custom-pin-sim stays unknown
        const customCone = initialState.items.find(i => i.site_id === "custom-pin-sim").viewingCone;
        assert.equal(customCone.status, "unknown");
        assert.equal(customCone.sectors.filter(s => s.status === "clear").length, 0);

        // Single-revision pin switching & Stay Home
        const seq0 = initialState.revision_seq;
        const afterInspect = ctrl.selectAlternative("unknown-dark-park");
        assert.equal(afterInspect.revision_seq, seq0 + 1);
        assert.equal(afterInspect.inspected_site_id, "unknown-dark-park");
        assert.equal(afterInspect.recommended_site_id, "whitbourne");
        const afterHome = ctrl.selectHome();
        assert.equal(afterHome.is_home_active, true);
        assert.equal(afterHome.has_drive_line, false);
        assert.equal(afterHome.recommended_site_id, "whitbourne");

        // Tightening return deadline removes infeasible routes, invalidates advice, keeps home visible
        const tightened = ctrl.tightenConstraints({returnDeadlineUtc: TIGHT_DEADLINE_UTC});
        assert.equal(tightened.recommended_site_id, null);
        assert.equal(tightened.advice_status, "invalidated");
        assert.equal(tightened.has_drive_line, false);
        assert.equal(tightened.preserved_home, true);
        const whitTight = tightened.items.find(i => i.site_id === "whitbourne");
        assert.equal(whitTight.status, "excluded");
        // 40m out + 15m setup + 10m pack-up + 40m return = 105m inside 120m window (15m < 30m min_observing_seconds).
        assert.ok(
            whitTight.reasons.includes("insufficient_observing_time"),
            `Expected insufficient_observing_time, got: ${whitTight.reasons.join(", ")}`,
        );
        // Tightening further to 90m (23:30Z) triggers return_deadline_exceeded while home stays visible.
        const ultraTight = ctrl.tightenConstraints({returnDeadlineUtc: "2026-12-23T23:30:00Z"});
        const whitUltra = ultraTight.items.find(i => i.site_id === "whitbourne");
        assert.equal(whitUltra.status, "excluded");
        assert.ok(
            whitUltra.reasons.includes("return_deadline_exceeded"),
            `Expected return_deadline_exceeded, got: ${whitUltra.reasons.join(", ")}`,
        );
        assert.equal(ultraTight.recommended_site_id, null);
        assert.equal(ultraTight.preserved_home, true);
        assert.equal(ultraTight.items.find(i => i.site_id === "home").route_status, "routed");

        // ---- STAGE 5: Expired source replay — NO stale recommendation may survive ----
        const expShortlist = await postJson(
            origin,
            "/avalon/sites/shortlist",
            buildShortlistRequest({asOfUtc: EXPIRED_AS_OF_UTC}),
        );
        assert.deepEqual(expShortlist.eligible, [], "Expired access must yield 0 eligible sites");
        const expRouting = await postJson(origin, "/avalon/routes/round-trip", {
            decision_cutoff_utc: CUTOFF_UTC,
            as_of_utc: EXPIRED_AS_OF_UTC,
            origin_site_id: "st-johns",
            departure_utc: DEPART_UTC,
            return_deadline_utc: WIDE_DEADLINE_UTC,
            setup_seconds: 900,
            packup_seconds: 600,
            max_round_trip_drive_seconds: 5400,
            shortlist: expShortlist,
            graph: makeSimGraph({expiresUtc: "2027-01-31T00:00:00Z"}),
        });
        assert.equal(expRouting.graph_status, "expired");
        assert.ok(expRouting.routes.every(r => r.can_recommend === false), "No stale recommendation may survive expiry");
        assert.ok(
            expRouting.routes.filter(r => r.site_id !== "home").every(r => r.route_status !== "routed" && r.duration_seconds === null && r.straight_line_fallback_used === false),
            "Expired graph must make away routes unavailable with zero straight-line fallback",
        );

        const expViewing = await postJson(
            origin,
            "/avalon/sites/viewing-direction",
            buildViewingDirectionRequest(expShortlist, {
                asOfUtc: EXPIRED_AS_OF_UTC,
                terrainExpiresUtc: "2026-12-24T12:00:00Z",
            }),
        );
        for (const s of expViewing.sites) {
            assert.equal(s.layer_status.terrain.usable, false);
            assert.equal(s.overall_status, "unknown");
            assert.deepEqual(s.clear_intervals, []);
        }

        const expCtrl = createSiteAlternativesController({maxAlternatives: 6});
        const expState = expCtrl.loadDataset({
            shortlist: expShortlist,
            routing: expRouting,
            viewingDirection: expViewing,
            recommendedSiteId: "whitbourne",
        });
        assert.equal(expState.recommended_site_id, null);
        assert.equal(expState.advice_status, "invalidated");
        assert.equal(expState.has_drive_line, false);
        assert.equal(expState.no_feasible_drive, true);
        assert.equal(expState.preserved_home, true);
        for (const item of expState.items) {
            assert.equal(item.viewingCone.sectors.filter(sec => sec.status === "clear").length, 0);
        }

        // ---- STAGE 6: Comparison vs. pinned M5 replay & real #738 retained summary ----
        const m5Resp = await fetch(`${origin}/avalon/reachability`, {headers: {origin}});
        assert.equal(m5Resp.status, 200);
        const m5 = await m5Resp.json();
        assert.equal(m5.version, "avalon-reachability/v1");
        assert.equal(m5.road.legs.length, 2);

        const retainedShortlist = await postJson(origin, "/avalon/sites/shortlist", {
            decision_cutoff_utc: CUTOFF_UTC,
            evidence_mode: "retained",
            visit: {
                arrival_utc: "2026-12-23T23:00:00Z",
                observing_start_utc: "2026-12-24T00:30:00Z",
                observing_end_utc: "2026-12-24T02:30:00Z",
                packup_end_utc: "2026-12-24T03:00:00Z",
                exit_utc: "2026-12-24T03:10:00Z",
            },
        });
        assert.deepEqual(retainedShortlist.eligible, [], "Real public catalogue grants 0 nighttime permissions");
        const retainedRouting = await postJson(origin, "/avalon/routes/round-trip", {
            decision_cutoff_utc: CUTOFF_UTC,
            origin_site_id: "st-johns",
            departure_utc: "2026-12-23T23:00:00Z",
            return_deadline_utc: WIDE_DEADLINE_UTC,
            setup_seconds: 900,
            packup_seconds: 600,
            shortlist: retainedShortlist,
        });
        const retWhit = byId(retainedRouting.routes).whitbourne;
        assert.equal(retWhit.outbound.duration_seconds, 4179.7);
        assert.equal(retWhit.outbound.distance_meters, 89819.2);
        assert.equal(retWhit.return.duration_seconds, 4112.2);
        assert.equal(retWhit.return.distance_meters, 88619.2);
        assert.equal(retWhit.outbound.geometry, null);
        assert.equal(retWhit.outbound.geometry_status, "unavailable_in_summary_reference");
        assert.equal(retWhit.straight_line_fallback_used, false);
        assert.equal(retWhit.access_status, "unknown");
        assert.equal(retWhit.can_recommend, false);

        // Emit concise reproducible trace summary for report verification.
        console.log(JSON.stringify({
            m6_epic4_pipeline: "PASS",
            shortlist_buckets: {
                eligible: shortlist.eligible.length,
                excluded: shortlist.excluded.length,
                unresolved: shortlist.unresolved.length,
                dedup_merges: shortlist.deduplication_log.length,
                late_excluded: shortlist.late_records_excluded.length,
            },
            whitbourne_viewing_segments: vSites.whitbourne.segments.map(s => ({
                status: s.status,
                cause: s.cause,
                start_utc: s.start_utc,
                end_utc: s.end_utc,
                duration_seconds: s.duration_seconds,
            })),
            tightened_advice_status: tightened.advice_status,
            expired_graph_status: expRouting.graph_status,
            expired_eligible_count: expShortlist.eligible.length,
            retained_738_whitbourne_s: [retWhit.outbound.duration_seconds, retWhit.return.duration_seconds],
            m5_leg_count: m5.road.legs.length,
        }));
    } finally {
        child.kill("SIGTERM");
        await once(child, "exit").catch(() => {});
    }
});

test("M6.4 Epic #820 Design A browser integration on Avalon map (1366px & 320px)", async t => {
    const {origin, child} = await startServer();
    let browser;
    try {
        // Build genuine end-to-end payloads from the three live M6.4 HTTP endpoints.
        const shortlist = await postJson(origin, "/avalon/sites/shortlist", buildShortlistRequest());
        const routing = await postJson(origin, "/avalon/routes/round-trip", {
            decision_cutoff_utc: CUTOFF_UTC,
            origin_site_id: "st-johns",
            departure_utc: DEPART_UTC,
            return_deadline_utc: WIDE_DEADLINE_UTC,
            setup_seconds: 900,
            packup_seconds: 600,
            min_observing_seconds: 1800,
            max_round_trip_drive_seconds: 5400,
            shortlist,
            graph: makeSimGraph(),
        });
        const viewing = await postJson(
            origin,
            "/avalon/sites/viewing-direction",
            buildViewingDirectionRequest(shortlist),
        );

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

                    // Load REAL outputs from shortlist + routing + viewing-direction into Design A overlay.
                    const loaded = await page.evaluate(payload => {
                        return window.AvalonSiteAlternatives.loadDataset(payload);
                    }, {
                        shortlist,
                        routing,
                        viewingDirection: viewing,
                        manualSiteId: "custom-pin-sim",
                        recommendedSiteId: "whitbourne",
                        inspectedSiteId: "whitbourne",
                        displayAnchors: {
                            "custom-pin-sim": SECRET_CUSTOM_COORD,
                            "unknown-dark-park": [-53.18, 47.48],
                        },
                    });
                    assert.equal(loaded.recommended_site_id, "whitbourne");
                    assert.equal(loaded.has_drive_line, true);

                    // Verify OSRM route polyline + viewing cones on BOTH basemaps (map & satellite).
                    await page.locator(".avalon-layers-toggle").click();
                    for (const basemap of ["map", "satellite"]) {
                        await page.locator('[aria-label="Background"]').selectOption(basemap);
                        await page.waitForFunction(bm =>
                            document.querySelector("#site-alternatives-overlay")?.getAttribute("data-basemap") === bm,
                            basemap,
                        );
                        const check = await page.evaluate(() => ({
                            lineCount: document.querySelectorAll('[data-role="osrm-route-line"]').length,
                            straightAttr: document.querySelector('[data-role="osrm-route-line"]')?.getAttribute("data-straight-line"),
                            clearCones: document.querySelectorAll(".alt-cone-clear").length,
                            obstrCones: document.querySelectorAll(".alt-cone-obstructed").length,
                        }));
                        assert.equal(check.lineCount, 1, `Expected 1 OSRM polyline on ${basemap}`);
                        assert.equal(check.straightAttr, "false");
                        assert.ok(check.clearCones >= 2, `Expected clear viewing cone wedges on ${basemap}`);
                        assert.ok(check.obstrCones >= 1, `Expected obstructed ridge cone wedge on ${basemap}`);
                    }
                    await page.locator(".avalon-layers-toggle").click();

                    // Selecting redacted custom pin or unmapped park draws ZERO straight-line substitutes.
                    await page.evaluate(() => window.AvalonSiteAlternatives.selectAlternative("custom-pin-sim"));
                    assert.equal(await page.locator('[data-role="osrm-route-line"]').count(), 0);
                    await page.evaluate(() => window.AvalonSiteAlternatives.selectAlternative("unmapped-park"));
                    assert.equal(await page.locator('[data-role="osrm-route-line"]').count(), 0);

                    // Tightening return time removes infeasible route, invalidates advice, keeps home visible.
                    await page.evaluate(dl => {
                        window.AvalonSiteAlternatives.tightenConstraints({returnDeadlineUtc: dl});
                    }, TIGHT_DEADLINE_UTC);
                    const tightCheck = await page.evaluate(() => ({
                        state: window.AvalonSiteAlternatives.getState(),
                        lineCount: document.querySelectorAll('[data-role="osrm-route-line"]').length,
                        homeBtnVisible: Boolean(document.querySelector('[data-site-id="home"]')),
                    }));
                    assert.equal(tightCheck.lineCount, 0);
                    assert.equal(tightCheck.state.recommended_site_id, null);
                    assert.equal(tightCheck.state.advice_status, "invalidated");
                    assert.equal(tightCheck.state.preserved_home, true);
                    assert.equal(tightCheck.homeBtnVisible, true);

                    // Privacy & storage hygiene: secret coord absent from URL, DOM, state, and storage.
                    const hygiene = await page.evaluate(() => ({
                        url: location.href,
                        domText: document.body.innerText,
                        stateJson: JSON.stringify(window.AvalonSiteAlternatives.getState()),
                        localKeys: Object.keys(localStorage),
                        localDump: JSON.stringify(Object.fromEntries(Object.entries(localStorage))),
                        sessionLen: sessionStorage.length,
                        cookies: document.cookie,
                    }));
                    for (const blob of [hygiene.url, hygiene.domText, hygiene.stateJson, hygiene.localDump]) {
                        assertNoCoordinateLeak(blob, [SECRET_CUSTOM_COORD]);
                    }
                    // Clicking .avalon-layers-toggle may persist panel visibility ('avalon.panels.v1');
                    // site_alternatives.mjs itself MUST NOT write any storage keys.
                    assert.ok(
                        hygiene.localKeys.every(k => k === "avalon.panels.v1"),
                        `Unexpected localStorage keys written: ${hygiene.localKeys.join(", ")}`,
                    );
                    assert.equal(hygiene.sessionLen, 0);
                    assert.equal(hygiene.cookies, "");
                    assert.deepEqual(external, [], "Zero external network requests allowed");
                    assert.deepEqual(pageErrors, [], "Zero page errors allowed");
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
