import assert from "node:assert/strict";
import test from "node:test";

import {
    MAX_DISPLAYED_ALTERNATIVES,
    PROBABILITY_CLAIM_STATUS,
    SCHEMA_VERSION,
    assertNoCoordinateLeak,
    assertNoForbiddenCoordKeys,
    assertNoUncalibratedProbabilityClaims,
    boundAlternatives,
    buildViewingConeSectors,
    createSiteAlternativesController,
    extractRoadGeometry,
    formatDistanceKm,
    formatDuration,
    formatStJohnsLocal,
} from "./site_alternatives.mjs";
import {buildObservingPlan, createObservingPlanStore} from "./observing_plan.mjs";

const CUTOFF = "2026-12-23T21:00:00Z";
const DEPART = "2026-12-23T22:00:00Z";
const WIDE_DEADLINE = "2026-12-24T05:00:00Z";
const TIGHT_DEADLINE = "2026-12-24T00:00:00Z";

const SIM_OSRM_POINTS = [
    [-52.71, 47.56],
    [-52.88, 47.52],
    [-53.12, 47.46],
    [-53.36, 47.43],
    [-53.55, 47.42],
];

function makePlan() {
    return {
        schema_version: "avalon-observing-plan/v1",
        plan_id: "m6-4-4-unit-test",
        plan_kind: "tonight",
        replay_ref: null,
        event: {
            event_id: "unit-evt-1",
            event_class: "planet",
            target_id: "jupiter",
            evidence_kind: "simulation",
            provider: {
                source_id: "synthetic-unit",
                edition: "v1",
                release_utc: "2026-12-23T20:00:00Z",
                receipt_utc: "2026-12-23T20:10:00Z",
                expires_utc: "2026-12-24T12:00:00Z",
                content_sha256: null,
            },
        },
        observer: {
            origin_ref: {kind: "public-site", id: "st-johns", label: "St. John’s", private_coordinates_redacted: true},
            candidate_site_ids: ["st-johns", "whitbourne"],
            map_pin_ref: {kind: "public-site", ref_id: "whitbourne"},
            display_timezone: "America/St_Johns",
        },
        observing_mode: {
            method: "visual",
            timing_mode: "continuous",
            minimum_continuous_seconds: 600,
            scheduled_exposure_seconds: null,
            band: null,
            path_models: ["stationary"],
        },
        interval: {start_utc: DEPART, end_utc: WIDE_DEADLINE, display_timezone: "America/St_Johns"},
        decision_cutoff: {cutoff_utc: CUTOFF},
        constraints: {
            setup_minutes: 15,
            pack_up_minutes: 10,
            cooldown_minutes: 0,
            max_outbound_drive_seconds: 5400,
            preferred_round_trip_drive_hours: 3,
            return_deadline_utc: WIDE_DEADLINE,
            darkness_preference: "astronomical",
            min_horizon_clearance_deg: 15,
            switch_hurdle: 0,
            prices: null,
            legacy_sensitivity: {strictness: 1, goal_minutes: 60, delay_weight: 0.5},
        },
    };
}

function makeRoutingFixture({
    graphStatus = "ready",
    geometryStatus = "available",
    geometryPoints = SIM_OSRM_POINTS,
    whitbourneAccess = "verified_open",
    extraRoutes = [],
    outboundDurationS = 4179.7,
    returnDurationS = 4112.2,
    outboundDistanceM = 89819.2,
    evidenceMode = "simulation",
} = {}) {
    return {
        schema_version: "avalon-local-routing/v1",
        graph_status: graphStatus,
        graph_unavailable_reasons: graphStatus === "ready" ? [] : [`graph_${graphStatus}`],
        graph_provenance: {
            graph_id: "osrm6-mld:synthetic-test",
            source_edition: "synthetic-avalon-test.osm.pbf",
            attribution: "© OpenStreetMap contributors",
            evidence_mode: evidenceMode,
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
                status: graphStatus === "ready" ? "routed" : "unavailable",
                route_status: graphStatus === "ready" ? "routed" : "unavailable",
                site_disposition: graphStatus === "ready" ? (whitbourneAccess === "verified_open" ? "eligible" : "unresolved") : "unavailable",
                access_status: whitbourneAccess,
                access_reasons: whitbourneAccess === "unknown" ? ["missing_night_access"] : [],
                can_recommend: graphStatus === "ready" && whitbourneAccess === "verified_open",
                straight_line_fallback_used: false,
                duration_seconds: graphStatus === "ready" ? outboundDurationS + returnDurationS : null,
                total_distance_meters: graphStatus === "ready" ? outboundDistanceM + 88619.2 : null,
                outbound: graphStatus === "ready" ? {
                    direction: "outbound",
                    from_site: "st-johns",
                    to_site: "whitbourne",
                    status: "routed",
                    straight_line_fallback_used: false,
                    duration_seconds: outboundDurationS,
                    distance_meters: outboundDistanceM,
                    geometry_status: geometryStatus,
                    geometry: geometryPoints ? {points: geometryPoints, point_count: geometryPoints.length, lon_lat_order: true} : null,
                    evidence_mode: evidenceMode,
                    simulated: evidenceMode === "simulation",
                } : null,
                return: graphStatus === "ready" ? {
                    direction: "return",
                    from_site: "whitbourne",
                    to_site: "st-johns",
                    status: "routed",
                    straight_line_fallback_used: false,
                    duration_seconds: returnDurationS,
                    distance_meters: 88619.2,
                    geometry_status: geometryStatus,
                    geometry: null,
                    evidence_mode: evidenceMode,
                    simulated: evidenceMode === "simulation",
                } : null,
                schedule: graphStatus === "ready" ? {
                    departure_utc: DEPART,
                    arrival_utc: "2026-12-23T23:09:39Z",
                    setup_seconds: 900,
                    packup_seconds: 600,
                    return_deadline_utc: WIDE_DEADLINE,
                    return_arrival_utc: WIDE_DEADLINE,
                    latest_feasible_finish_utc: "2026-12-24T03:41:27Z",
                    usable_observing_seconds: 15408,
                    max_feasible_observing_seconds: 15408,
                    total_drive_seconds: outboundDurationS + returnDurationS,
                    slack_seconds: 0,
                } : null,
                reasons: graphStatus === "ready" ? (whitbourneAccess === "unknown" ? ["access_unresolved"] : []) : [`graph_${graphStatus}`],
                evidence_mode: evidenceMode,
                simulated: evidenceMode === "simulation",
            },
            ...extraRoutes,
        ],
    };
}

function makeViewingFixture({terrainUsable = true, missingReasons = []} = {}) {
    return {
        schema_version: "avalon-site-viewing-direction/v1",
        evidence_kind: "simulation",
        sites: [
            {
                site_id: "whitbourne",
                overall_status: terrainUsable ? "partial_clear" : "unknown",
                layer_status: {terrain: {usable: terrainUsable, status: terrainUsable ? "available" : "stale"}},
                missing_reasons: missingReasons,
                sector_profile: [
                    {azimuth_min_deg: 0, azimuth_max_deg: 120, status: "clear", terrain_covered: terrainUsable, effective_upper_deg: 4.5, gaps: []},
                    {azimuth_min_deg: 120, azimuth_max_deg: 210, status: "obstructed", terrain_covered: terrainUsable, effective_upper_deg: 22.0, gaps: []},
                    {azimuth_min_deg: 210, azimuth_max_deg: 360, status: "unknown", terrain_covered: false, effective_upper_deg: null, gaps: ["missing_terrain_coverage"]},
                ],
            },
        ],
    };
}

test("formatting helpers produce clean America/St_Johns local strings and units", () => {
    assert.equal(formatDuration(0), "0 min");
    assert.equal(formatDuration(4179.7), "1h 10m");
    assert.equal(formatDuration(null), "Unavailable");
    assert.equal(formatDistanceKm(89819.2), "89.8 km");
    assert.equal(formatDistanceKm(null), "Unavailable");
    const local = formatStJohnsLocal("2026-12-23T23:09:39Z");
    assert.match(local, /19:39/);
});

test("boundAlternatives enforces cap while ALWAYS preserving home and manual/custom pin", () => {
    const items = [
        {site_id: "home", kind: "home", is_baseline: true, route_status: "routed", site_disposition: "eligible", can_recommend: true, duration_seconds: 0},
        {site_id: "manual-pin", kind: "custom", is_baseline: false, route_status: "unavailable", site_disposition: "unavailable", can_recommend: false, duration_seconds: null},
        ...Array.from({length: 8}, (_, i) => ({
            site_id: `pub-${i}`,
            kind: "public",
            is_baseline: false,
            route_status: "routed",
            site_disposition: i < 5 ? "eligible" : "unresolved",
            can_recommend: i < 5,
            duration_seconds: 1200 + i * 300,
        })),
    ];
    const bounded = boundAlternatives(items, {maxAlternatives: MAX_DISPLAYED_ALTERNATIVES, manualSiteId: "manual-pin"});
    assert.equal(bounded.displayed.length, 6);
    assert.equal(bounded.omittedCount, 4);
    assert.equal(bounded.preservedHome, true);
    assert.equal(bounded.preservedManual, true);
    assert.ok(bounded.displayed.some(i => i.site_id === "home"));
    assert.ok(bounded.displayed.some(i => i.site_id === "manual-pin"));
});

test("extractRoadGeometry NEVER synthesizes straight-line substitute when geometry is missing or redacted", () => {
    const valid = extractRoadGeometry(makeRoutingFixture().routes[1]);
    assert.equal(valid.available, true);
    assert.equal(valid.pointCount, 5);
    assert.deepEqual(valid.originPoint, [-52.71, 47.56]);
    assert.deepEqual(valid.destPoint, [-53.55, 47.42]);
    assert.equal(valid.straightLineFallbackUsed, false);

    for (const [label, status, pts] of [
        ["summary overview=false", "unavailable_in_summary_reference", null],
        ["redacted private endpoint", "redacted_private_endpoint", null],
        ["single-point invalid", "available", [[-52.71, 47.56]]],
        ["non-finite point", "available", [[-52.71, 47.56], [Number.NaN, 47.42]]],
    ]) {
        const res = extractRoadGeometry(makeRoutingFixture({geometryStatus: status, geometryPoints: pts}).routes[1]);
        assert.equal(res.available, false, label);
        assert.equal(res.points, null, label);
        assert.equal(res.straightLineFallbackUsed, false, label);
    }

    const forged = makeRoutingFixture().routes[1];
    forged.outbound.straight_line_fallback_used = true;
    const rejected = extractRoadGeometry(forged);
    assert.equal(rejected.available, false);
    assert.equal(rejected.status, "rejected_straight_line_fallback");
    assert.equal(rejected.straightLineFallbackUsed, false);

    const homeGeom = extractRoadGeometry(makeRoutingFixture().routes[0]);
    assert.equal(homeGeom.available, false);
    assert.equal(homeGeom.clearedForHome, true);
    assert.equal(homeGeom.points, null);
});

test("buildViewingConeSectors never promotes missing or stale terrain to clear", () => {
    const ok = buildViewingConeSectors(makeViewingFixture({terrainUsable: true}).sites[0]);
    assert.equal(ok.darknessCannotProveAccess, true);
    assert.deepEqual(ok.sectors.map(s => s.status), ["clear", "obstructed", "unknown"]);

    const stale = buildViewingConeSectors(makeViewingFixture({terrainUsable: false, missingReasons: ["stale_terrain"]}).sites[0]);
    assert.ok(stale.sectors.every(s => s.status === "unknown"));
    assert.ok(stale.missingReasons.includes("stale_terrain"));

    const empty = buildViewingConeSectors(null);
    assert.equal(empty.status, "unknown");
    assert.ok(empty.missingReasons.includes("missing_viewing_direction"));
});

test("CRITICAL: tightening return time removes infeasible routes, invalidates advice & store views, and keeps home visible", () => {
    const store = createObservingPlanStore(buildObservingPlan(makePlan(), {nowUtc: CUTOFF}));
    store.bindDecision("map", {revision: store.current().revision, decisionId: "map-1"});
    store.bindDecision("compare", {revision: store.current().revision, decisionId: "cmp-1"});
    store.bindDecision("trip", {revision: store.current().revision, decisionId: "trip-1"});

    const ctrl = createSiteAlternativesController({store});
    const init = ctrl.loadDataset({
        routing: makeRoutingFixture(),
        viewingDirection: makeViewingFixture(),
    });
    assert.equal(init.schema_version, SCHEMA_VERSION);
    assert.equal(init.recommended_site_id, "whitbourne");
    assert.equal(init.inspected_site_id, "whitbourne");
    assert.equal(init.has_drive_line, true);
    assert.equal(init.no_feasible_drive, false);
    assert.equal(init.probability_claim_status, PROBABILITY_CLAIM_STATUS);

    // Tighten return deadline so Whitbourne's round trip (2h 18m + setup + packup) is infeasible.
    const after = ctrl.tightenConstraints({returnDeadlineUtc: TIGHT_DEADLINE});
    const whit = after.items.find(i => i.site_id === "whitbourne");
    const home = after.items.find(i => i.site_id === "home");

    assert.equal(whit.status, "excluded");
    assert.equal(whit.route_status, "excluded");
    assert.ok(whit.reasons.includes("return_deadline_exceeded"));
    assert.equal(whit.has_drive_line, false);
    assert.equal(ctrl.getActiveGeometry().available, false);
    assert.equal(ctrl.getActiveGeometry().points, null);

    // Advice invalidated across controller and ObservingPlanStore.
    assert.equal(after.recommended_site_id, null);
    assert.equal(after.previous_recommended_site_id, "whitbourne");
    assert.equal(after.advice_status, "invalidated");
    assert.ok(after.advice_invalidation_reasons.includes("return_deadline_tightened"));
    assert.equal(after.no_feasible_drive, true);

    // Home baseline remains visible and selectable.
    assert.equal(after.preserved_home, true);
    assert.ok(home);
    assert.equal(home.is_baseline, true);
    assert.equal(home.route_status, "routed");

    // Store views invalidated cleanly.
    assert.equal(store.getViewDecision("map"), null);
    assert.equal(store.getViewDecision("compare"), null);
    assert.equal(store.getViewDecision("trip"), null);
    assert.equal(store.current().evidence_state.views.map.status, "invalidated");
    assert.equal(store.current().evidence_state.views.compare.status, "invalidated");
    assert.equal(store.current().evidence_state.views.trip.status, "invalidated");

    // Tighten outbound drive cap also removes Whitbourne.
    const ctrl2 = createSiteAlternativesController();
    ctrl2.loadDataset({routing: makeRoutingFixture()});
    const capped = ctrl2.tightenConstraints({maxOutboundDriveSeconds: 3000});
    assert.equal(capped.recommended_site_id, null);
    assert.equal(capped.advice_status, "invalidated");
    assert.ok(capped.items.find(i => i.site_id === "whitbourne").reasons.includes("outbound_drive_cap_exceeded"));
});

test("single-revision pin switching keeps inspectedSiteId distinct from recommendedSiteId; Stay home clears drive line", () => {
    const altSite = {
        site_id: "cape-spear-sim",
        label: "Cape Spear (Simulated)",
        kind: "public",
        is_baseline: false,
        status: "routed",
        route_status: "routed",
        site_disposition: "unresolved",
        access_status: "unknown",
        access_reasons: ["missing_night_access"],
        can_recommend: false,
        straight_line_fallback_used: false,
        duration_seconds: 1800,
        total_distance_meters: 24000,
        outbound: {
            direction: "outbound",
            from_site: "st-johns",
            to_site: "cape-spear-sim",
            status: "routed",
            straight_line_fallback_used: false,
            duration_seconds: 900,
            distance_meters: 12000,
            geometry_status: "available",
            geometry: {points: [[-52.71, 47.56], [-52.62, 47.52]], point_count: 2},
            evidence_mode: "simulation",
            simulated: true,
        },
        return: {direction: "return", duration_seconds: 900, distance_meters: 12000, status: "routed"},
        schedule: {
            departure_utc: DEPART,
            arrival_utc: "2026-12-23T22:15:00Z",
            setup_seconds: 900,
            packup_seconds: 600,
            return_deadline_utc: WIDE_DEADLINE,
            return_arrival_utc: WIDE_DEADLINE,
            latest_feasible_finish_utc: "2026-12-24T04:35:00Z",
            usable_observing_seconds: 21900,
            max_feasible_observing_seconds: 21900,
            total_drive_seconds: 1800,
            slack_seconds: 0,
        },
        reasons: ["access_unresolved"],
        evidence_mode: "simulation",
        simulated: true,
    };

    const ctrl = createSiteAlternativesController();
    const s0 = ctrl.loadDataset({routing: makeRoutingFixture({extraRoutes: [altSite]})});
    assert.equal(s0.recommended_site_id, "whitbourne");
    assert.equal(s0.inspected_site_id, "whitbourne");
    assert.equal(s0.is_inspecting_alternative, false);

    // Inspect alternative: single revision bump, recommended preserved, unknown access cannot be accepted.
    const s1 = ctrl.selectAlternative("cape-spear-sim");
    assert.equal(s1.revision_seq, s0.revision_seq + 1);
    assert.notEqual(s1.ui_revision, s0.ui_revision);
    assert.equal(s1.inspected_site_id, "cape-spear-sim");
    assert.equal(s1.recommended_site_id, "whitbourne");
    assert.equal(s1.is_inspecting_alternative, true);
    assert.equal(s1.comparison.isInspectingAlternative, true);
    assert.equal(s1.comparison.vsRecommendedDriveDeltaSeconds, 1800 - (4179.7 + 4112.2));
    assert.equal(s1.inspected.confirmation_required, true);

    const denyAccept = ctrl.acceptInspectedSite();
    assert.equal(denyAccept.ok, false);
    assert.equal(ctrl.getState().recommended_site_id, "whitbourne");

    // Stay home clears the drive line while keeping recommendedSiteId intact.
    const s2 = ctrl.selectHome();
    assert.equal(s2.revision_seq, s1.revision_seq + 1);
    assert.equal(s2.is_home_active, true);
    assert.equal(s2.has_drive_line, false);
    assert.equal(s2.recommended_site_id, "whitbourne");
    assert.equal(ctrl.getActiveGeometry().clearedForHome, true);
    assert.equal(ctrl.getActiveGeometry().points, null);
});

test("negative cases: stale/expired graphs, unknown access, privacy, and uncalibrated probability checks", () => {
    for (const status of ["stale", "expired", "unavailable"]) {
        const ctrl = createSiteAlternativesController();
        const st = ctrl.loadDataset({routing: makeRoutingFixture({graphStatus: status})});
        assert.equal(st.evidence_status, status);
        assert.equal(st.silent_fallback_permitted, false);
        assert.equal(st.no_feasible_drive, true);
        assert.equal(st.preserved_home, true);
        assert.equal(st.has_drive_line, false);
        assert.equal(st.probability_claim_status, PROBABILITY_CLAIM_STATUS);
    }

    // Unknown access never becomes recommendable even when routed.
    const ctrlUnk = createSiteAlternativesController();
    const stUnk = ctrlUnk.loadDataset({routing: makeRoutingFixture({whitbourneAccess: "unknown"})});
    const whit = stUnk.items.find(i => i.site_id === "whitbourne");
    assert.equal(whit.can_recommend, false);
    assert.equal(whit.bucket, "unresolved");
    assert.equal(whit.confirmation_required, true);
    assert.notEqual(stUnk.recommended_site_id, "whitbourne");

    // Privacy: no forbidden keys or private session coordinates leak into serialized state.
    const secretCoord = [-52.73419, 47.58127];
    ctrlUnk.setDisplayAnchor("private-home-sim", secretCoord);
    const serialized = JSON.stringify(ctrlUnk.getState());
    assertNoForbiddenCoordKeys(ctrlUnk.getState());
    assertNoCoordinateLeak(serialized, [secretCoord]);
    assert.throws(() => assertNoForbiddenCoordKeys({lat: 47.5, lon: -52.7}));
    assert.throws(() => assertNoUncalibratedProbabilityClaims("85% chance of clear sky"));
    assertNoUncalibratedProbabilityClaims("Uncalibrated probabilities are withheld (ADR 0002).");
});
