import assert from "node:assert/strict";
import test from "node:test";
import {
    BRIDGE_EVENT_FIXTURES,
    BRIDGE_VERSION,
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
    buildAuroraOverlay,
    buildCloudLegendDescriptor,
    buildEventOverlay,
    buildLunarEclipseOverlay,
    buildSolarEclipseOverlay,
    classifyCloudCell,
    comparePinsAtInstant,
    computeTimelineBounds,
    computeTimelinePercent,
    createEventTimelineController,
    evaluateWeatherCoverageGap,
    formatSideBySideTimes,
    paintEventTimelineOverlay,
} from "./event_timeline_bridge.mjs";

const REPLAY_HOURS = [
    "2026-12-23T20:00:00Z",
    "2026-12-23T21:00:00Z",
    "2026-12-23T22:00:00Z",
    "2026-12-23T23:00:00Z",
];

function makeMockCtx() {
    const calls = [];
    const target = {
        calls,
        save: () => calls.push(["save"]),
        restore: () => calls.push(["restore"]),
        beginPath: () => calls.push(["beginPath"]),
        closePath: () => calls.push(["closePath"]),
        moveTo: (...a) => calls.push(["moveTo", ...a]),
        lineTo: (...a) => calls.push(["lineTo", ...a]),
        arc: (...a) => calls.push(["arc", ...a]),
        fill: () => calls.push(["fill"]),
        stroke: () => calls.push(["stroke"]),
        fillText: (...a) => calls.push(["fillText", ...a]),
        strokeText: (...a) => calls.push(["strokeText", ...a]),
        setLineDash: d => calls.push(["setLineDash", d]),
        createPattern: () => "mock-pattern",
    };
    return target;
}

test("CRITICAL: distant event shows geometry only with zero clamping and zero fabricated weather", async () => {
    const distant = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "distant-solar-eclipse-2027-08-02");
    assert.ok(distant);

    const scheduleCalls = [];
    const ctrl = createEventTimelineController({
        weatherInstants: REPLAY_HOURS,
        nowFn: () => "2026-12-23T21:00:00Z",
        fetchFn: async (url, init) => {
            scheduleCalls.push({url, body: JSON.parse(init.body)});
            return new Response(JSON.stringify({
                state: "distant",
                download_permitted: false,
                invented_weather: false,
                next_useful_check_utc: "2027-07-18T09:00:00Z",
                next_useful_check_local: {iso: "2027-07-18T06:30:00-02:30", zone: "NDT"},
            }), {status: 200, headers: {"Content-Type": "application/json"}});
        },
    });

    ctrl.setEvent(distant);
    // Drive trip defaults to ARRIVAL instant (before observe start).
    const st0 = ctrl.getState();
    assert.equal(st0.bounds.isDrive, true);
    assert.equal(st0.selectedInstantUtc, distant.arrival_utc);
    assert.equal(st0.coverage.inCoverage, false);
    assert.equal(st0.coverage.mode, "geometry-only");
    assert.equal(st0.coverage.gapReason, "beyond_weather_coverage");
    assert.equal(st0.coverage.exactMatchIndex, -1);
    assert.equal(st0.coverage.weatherValidUtc, null);
    assert.equal(st0.coverage.clampedToNearestForecast, false);
    assert.equal(st0.coverage.fabricatedWeather, false);
    assert.equal(st0.timeReadout.aligned, false);
    assert.equal(st0.timeReadout.weatherValidUtc, null);
    assert.match(st0.timeReadout.statusLabel, /not clamped/i);

    // Jumping into the eclipse maximum stays on the exact 2027 instant (never clamped to 2026-12-23T23:00Z).
    ctrl.scrubToInstant("2027-08-02T10:07:00Z");
    const stMax = ctrl.getState();
    assert.equal(stMax.selectedInstantUtc, "2027-08-02T10:07:00Z");
    assert.equal(stMax.coverage.mode, "geometry-only");
    assert.equal(stMax.coverage.weatherValidUtc, null);
    assert.equal(stMax.overlay.eventClass, "solar-eclipse");
    assert.equal(stMax.overlay.activePhase, "totality");
    assert.ok(stMax.overlay.shadowMarker);

    // Schedule reports distant + zero fetches/fabricated weather + next useful check time.
    const sched = await ctrl.fetchScheduleForActiveEvent();
    assert.equal(sched.state, "distant");
    assert.equal(sched.download_permitted, false);
    assert.equal(sched.invented_weather, false);
    assert.equal(ctrl.getState().weatherSchedule.next_useful_check_utc, "2027-07-18T09:00:00Z");
    assert.equal(scheduleCalls.length, 1);

    // Pin comparison outside coverage produces zero fabricated cloud values.
    const cmp = comparePinsAtInstant({
        selectedUtc: stMax.selectedInstantUtc,
        sites: [{id: "st-johns", label: "St. John's"}, {id: "whitbourne", label: "Whitbourne"}],
        coverage: stMax.coverage,
        cloudModel: "wn",
        cloudFrame: {valid: "2026-12-23T23:00:00Z", sites: {"st-johns": 1, whitbourne: 2}, cells: [{index: 1, value: 0}, {index: 2, value: 12}]},
    });
    assert.equal(cmp.sameInstantGuaranteed, true);
    assert.equal(cmp.weatherValidUtc, null);
    assert.ok(cmp.rows.every(r => r.status === "outside_coverage" && r.cloudPercent === null));
});

test("CRITICAL: scrubbing an in-range event updates instant/overlay WITHOUT mutating plan.interval", () => {
    const plan = {
        schema_version: "avalon-observing-plan/v1",
        plan_id: "plan-drive-eclipse",
        event: {event_id: "solar-eclipse-total-sim", event_class: "solar-eclipse", target_id: "solar-eclipse"},
        interval: {start_utc: "2026-12-23T21:00:00Z", end_utc: "2026-12-23T23:00:00Z", display_timezone: "America/St_Johns"},
        observer: {setup_seconds: 1800, max_outbound_drive_seconds: 1800},
        decision_cutoff: {cutoff_utc: "2026-12-23T20:00:00Z"},
    };
    const originalInterval = structuredClone(plan.interval);

    const ctrl = createEventTimelineController({weatherInstants: REPLAY_HOURS});
    ctrl.setPlan(plan);
    const solar = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "solar-eclipse-total-sim");
    ctrl.setEvent(solar);

    // Defaults to arrival instant for drive trip.
    assert.equal(ctrl.getState().selectedInstantUtc, "2026-12-23T20:20:00Z");

    // Jump buttons move instant without changing plan.interval.
    const rObs = ctrl.jumpTo("observe");
    assert.equal(rObs.ok, true);
    assert.equal(rObs.intervalMutated, false);
    assert.equal(ctrl.getState().selectedInstantUtc, "2026-12-23T20:50:00Z");

    const rScrub = ctrl.scrubToInstant("2026-12-23T22:00:00Z");
    assert.equal(rScrub.ok, true);
    assert.equal(rScrub.intervalMutated, false);
    assert.equal(ctrl.getState().coverage.inCoverage, true);
    assert.equal(ctrl.getState().coverage.exactMatchIndex, 2);
    assert.equal(ctrl.getState().overlay.activePhase, "totality");

    const rEnd = ctrl.jumpTo("end");
    assert.equal(rEnd.ok, true);
    assert.equal(ctrl.getState().selectedInstantUtc, "2026-12-23T23:00:00Z");

    // Strictly immutable observing window.
    assert.deepEqual(ctrl.getState().activePlan.interval, originalInterval);
    assert.deepEqual(plan.interval, originalInterval);
});

test("hide and reopen timeline restores the EXACT selected instant (in-range and distant)", () => {
    const ctrl = createEventTimelineController({weatherInstants: REPLAY_HOURS});
    const distant = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "distant-solar-eclipse-2027-08-02");
    ctrl.setEvent(distant);
    ctrl.scrubToInstant("2027-08-02T10:07:00Z");

    ctrl.setTimelineVisibility(false);
    assert.equal(ctrl.getState().timelineVisible, false);
    assert.equal(ctrl.getState().savedBeforeHideInstantUtc, "2027-08-02T10:07:00Z");

    // Even if an external update nudges state while hidden, reopening restores exact saved instant.
    ctrl.scrubToInstant("2026-12-23T21:00:00Z");
    const restored = ctrl.setTimelineVisibility(true);
    assert.equal(restored.timelineVisible, true);
    assert.equal(restored.selectedInstantUtc, "2027-08-02T10:07:00Z");
    assert.equal(restored.coverage.mode, "geometry-only");
});

test("cloud legend distinguishes missing/masked cells from 0% clear and keeps one model per variable", () => {
    assert.equal(classifyCloudCell({value: 0}), "clear-zero");
    assert.equal(classifyCloudCell({value: 0, masked: true}), "missing");
    assert.equal(classifyCloudCell({value: null}), "missing");
    assert.equal(classifyCloudCell({value: Number.NaN}), "missing");
    assert.equal(classifyCloudCell({value: 42.5}), "cloudy");
    assert.equal(classifyCloudCell({value: 105}), "invalid");

    const cells = [
        {index: 1, value: 0, lon: -52.7, lat: 47.5},
        {index: 2, value: null, lon: -53.5, lat: 47.4},
        {index: 3, value: 65, lon: -53.1, lat: 47.6},
    ];
    const legend = buildCloudLegendDescriptor({
        active: true,
        model: "wn",
        level: "cloud",
        cells,
        weatherValidUtc: "2026-12-23T21:00:00Z",
        inCoverage: true,
    });
    assert.equal(legend.oneModelPerVariable, true);
    assert.equal(legend.distinguishesMissingFromZero, true);
    assert.equal(legend.clearZeroCount, 1);
    assert.equal(legend.cloudyCount, 1);
    assert.equal(legend.missingCount, 1);
    assert.equal(legend.modelLabel, "WeatherNext 3");
    assert.ok(legend.entries.some(e => e.id === "clear-zero" && e.kind === "swatch"));
    assert.ok(legend.entries.some(e => e.id === "missing" && e.kind === "hatch"));

    // Multi-site comparison at the same absolute instant distinguishes 0% vs Missing.
    const cmp = comparePinsAtInstant({
        selectedUtc: "2026-12-23T21:00:00Z",
        sites: [{id: "st-johns", label: "St. John's"}, {id: "whitbourne", label: "Whitbourne"}],
        coverage: evaluateWeatherCoverageGap("2026-12-23T21:00:00Z", REPLAY_HOURS),
        cloudModel: "wn",
        cloudFrame: {valid: "2026-12-23T21:00:00Z", sites: {"st-johns": 1, whitbourne: 2}, cells},
    });
    assert.equal(cmp.rows[0].status, "clear-zero");
    assert.equal(cmp.rows[0].display, "0.0% (clear)");
    assert.equal(cmp.rows[1].status, "missing");
    assert.equal(cmp.rows[1].display, "Missing");
});

test("Design A overlays cover solar partial/annular/total, lunar phase/horizon, expired aurora hidden, bearing, radiant, track", () => {
    // Solar partial vs annular vs total
    const baseSolar = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "solar-eclipse-total-sim");
    const total = buildSolarEclipseOverlay(baseSolar, "2026-12-23T22:00:00Z");
    assert.equal(total.centralType, "total");
    assert.equal(total.activePhase, "totality");
    assert.equal(total.siteVisibility["st-johns"].visibility, "total");
    assert.equal(total.siteVisibility.whitbourne.visibility, "partial");
    assert.equal(total.unavailableGeometry.length, 0);

    const annular = buildSolarEclipseOverlay({...baseSolar, central_type: "annular"}, "2026-12-23T22:00:00Z");
    assert.equal(annular.centralType, "annular");
    assert.equal(annular.activePhase, "annularity");

    const partialNoPath = buildSolarEclipseOverlay({...baseSolar, central_type: "partial", path: {}}, "2026-12-23T21:30:00Z");
    assert.equal(partialNoPath.centralType, "partial");
    assert.equal(partialNoPath.activePhase, "partial");
    assert.ok(partialNoPath.unavailableGeometry.includes("path_limits"));
    assert.ok(partialNoPath.unavailableGeometry.includes("centreline"));

    // Lunar eclipse phase & horizon visibility
    const lunar = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "lunar-eclipse-sim");
    const lunarOv = buildLunarEclipseOverlay(lunar, "2026-12-24T18:01:00Z");
    assert.equal(lunarOv.localPhase, "penumbral");
    assert.equal(lunarOv.horizonStatus, "below-horizon");

    // Expired aurora MUST be hidden with explicit recheck time & ZERO canvas draw calls!
    const auroraExp = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "aurora-ovation-expired-sim");
    const auroraOv = buildAuroraOverlay(auroraExp, "2026-12-23T21:00:00Z", {referenceNowUtc: "2026-12-23T21:00:00Z"});
    assert.equal(auroraOv.expired, true);
    assert.equal(auroraOv.overlayVisible, false);
    assert.equal(auroraOv.status, "expired");
    assert.equal(auroraOv.recheckUtc, "2026-12-23T21:30:00Z");
    assert.match(auroraOv.summaryText, /hidden/i);
    assert.match(auroraOv.summaryText, /recheck/i);

    const ctx = makeMockCtx();
    paintEventTimelineOverlay(ctx, {
        eventOverlayEnabled: true,
        weatherOverlayEnabled: false,
        cloudFieldEnabled: false,
        coverage: {inCoverage: false},
        overlay: auroraOv,
    }, {width: 800, height: 600, project: ([x, y]) => [x + 400, y + 300]});
    assert.equal(ctx.calls.length, 0, "Expired aurora must draw ZERO overlay primitives");

    // Active (non-expired) aurora renders northern sector.
    const activeAurora = buildAuroraOverlay({
        ...auroraExp,
        valid_start_utc: "2026-12-23T20:50:00Z",
        valid_end_utc: "2026-12-23T21:20:00Z",
        observed_utc: "2026-12-23T20:48:00Z",
        expires_utc: "2026-12-23T21:20:00Z",
    }, "2026-12-23T21:00:00Z", {referenceNowUtc: "2026-12-23T21:00:00Z"});
    assert.equal(activeAurora.expired, false);
    assert.equal(activeAurora.overlayVisible, true);

    // Planet bearing vector
    const jup = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "jupiter-bearing-sim");
    const jupOv = buildEventOverlay(jup, "2027-01-10T02:00:00Z");
    assert.equal(jupOv.overlayVisible, true);
    assert.equal(jupOv.azimuthDeg, 136.8);
    assert.equal(jupOv.altitudeDeg, 43.7);
    assert.equal(jupOv.horizonStatus, "above-horizon");

    // Meteor radiant
    const radiant = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "meteor-radiant-sim");
    const radOv = buildEventOverlay(radiant, "2027-01-10T03:00:00Z");
    assert.equal(radOv.isRadiant, true);
    assert.equal(radOv.azimuthDeg, 47);

    // Comet bearing
    const comet = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "comet-bearing-sim");
    const cometOv = buildEventOverlay(comet, "2027-01-10T01:30:00Z");
    assert.equal(cometOv.eventClass, "comet");
    assert.ok(Number.isFinite(cometOv.azimuthDeg));

    // Occultation time-resolved track
    const occ = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "occultation-track-sim");
    const occOv = buildEventOverlay(occ, "2027-01-10T01:30:00Z");
    assert.equal(occOv.overlayVisible, true);
    assert.equal(occOv.marker.lon, -53.1);
    assert.equal(occOv.marker.lat, 47.5);
});

test("independent Event/Weather toggles, negative cases, and out-of-order schedule race guard", async () => {
    const ctrl = createEventTimelineController({weatherInstants: REPLAY_HOURS});
    assert.equal(ctrl.getState().version, BRIDGE_VERSION);
    assert.equal(ctrl.getState().probability_claim_status, PROBABILITY_CLAIM_STATUS);
    assert.equal(ctrl.getState().silent_fallback_permitted, SILENT_FALLBACK_PERMITTED);
    assert.equal(ctrl.getState().singleTimelineEnforced, true);

    // Independent toggles
    ctrl.setEventOverlayEnabled(false);
    assert.equal(ctrl.getState().eventOverlayEnabled, false);
    assert.equal(ctrl.getState().weatherOverlayEnabled, true);
    ctrl.setWeatherOverlayEnabled(false);
    assert.equal(ctrl.getState().weatherOverlayEnabled, false);
    assert.equal(ctrl.getState().eventOverlayEnabled, false);
    ctrl.setEventOverlayEnabled(true);
    assert.equal(ctrl.getState().eventOverlayEnabled, true);
    assert.equal(ctrl.getState().weatherOverlayEnabled, false);

    // Missing/null event stays explicitly unavailable (zero silent fixture fallback).
    const emptyOv = buildEventOverlay(null, "2026-12-23T21:00:00Z");
    assert.equal(emptyOv.status, "unavailable");
    assert.equal(emptyOv.overlayVisible, false);
    assert.equal(emptyOv.silent_fallback_permitted, false);
    assert.equal(emptyOv.probability_claim_status, "uncalibrated-withheld");

    // Non-matching mid-hour timestamp is NEVER clamped to nearest forecast hour.
    const midGap = evaluateWeatherCoverageGap("2026-12-23T21:30:00Z", REPLAY_HOURS);
    assert.equal(midGap.inCoverage, false);
    assert.equal(midGap.gapReason, "missing_forecast_hour");
    assert.equal(midGap.weatherValidUtc, null);
    assert.equal(midGap.clampedToNearestForecast, false);

    // Helper coverage check for bounds percentage & side-by-side formatting.
    const pctAfter = computeTimelinePercent("2027-08-02T09:00:00Z", REPLAY_HOURS[0], REPLAY_HOURS[3]);
    assert.equal(pctAfter.position, "after");
    assert.equal(pctAfter.clamped, true);
    const boundsEmpty = computeTimelineBounds(null);
    assert.equal(boundsEmpty.valid, false);
    const side = formatSideBySideTimes("2026-12-23T21:00:00Z", evaluateWeatherCoverageGap("2026-12-23T21:00:00Z", REPLAY_HOURS));
    assert.equal(side.aligned, true);
    assert.equal(side.weatherValidUtc, "2026-12-23T21:00:00Z");

    // Out-of-order schedule fetch race guard discards stale response.
    let resolveFirst, resolveSecond;
    const gate1 = new Promise(r => { resolveFirst = r; });
    const gate2 = new Promise(r => { resolveSecond = r; });
    const aborted = [];
    let callNum = 0;
    const raceCtrl = createEventTimelineController({
        weatherInstants: REPLAY_HOURS,
        fetchFn: async (_url, init) => {
            const idx = ++callNum;
            init.signal.addEventListener("abort", () => aborted.push(idx), {once: true});
            await (idx === 1 ? gate1 : gate2);
            return new Response(JSON.stringify({
                state: idx === 1 ? "stale" : "distant",
                next_useful_check_utc: idx === 1 ? "2026-12-25T00:00:00Z" : "2027-07-18T09:00:00Z",
            }), {status: 200});
        },
    });
    const ev = BRIDGE_EVENT_FIXTURES.find(e => e.event_id === "distant-solar-eclipse-2027-08-02");
    raceCtrl.setEvent(ev);
    const p1 = raceCtrl.fetchScheduleForActiveEvent();
    const p2 = raceCtrl.fetchScheduleForActiveEvent();
    resolveSecond();
    await p2;
    resolveFirst();
    await p1;
    assert.deepEqual(aborted, [1]);
    assert.equal(raceCtrl.getState().weatherSchedule.next_useful_check_utc, "2027-07-18T09:00:00Z");
});
