import assert from "node:assert/strict";
import test from "node:test";

import {
    DATE_RANGE_FUTURE_DAYS,
    DATE_RANGE_PAST_DAYS,
    DISPLAY_TIMEZONE,
    NL_ISLAND_ANCHORS,
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
    buildInspectViewModel,
    buildSyncSourcesViewModel,
    clampDateOffset,
    classifyInspectTier,
    classifySyncPill,
    createSyncController,
    diffLocalDateDays,
    formatStJohnsDate,
    formatStJohnsTime,
    isWithinIslandBbox,
    localDateHourToUtcIso,
    redactSensitiveText,
    shiftLocalDate,
    shouldAutoSync,
} from "./nl_sync_island.mjs";

const UNCAL_PROB_RE = /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i;

test("anchors & NL island bounding box", () => {
    assert.equal(NL_ISLAND_ANCHORS.length, 7);
    assert.deepEqual(
        NL_ISLAND_ANCHORS.map(a => a.id),
        ["st-johns", "whitbourne", "terra-nova", "gander", "grand-falls", "corner-brook", "st-anthony"],
    );
    for (const anchor of NL_ISLAND_ANCHORS) {
        assert.equal(isWithinIslandBbox([anchor.lon, anchor.lat]), true, `${anchor.id} must be inside NL_ISLAND_BBOX`);
    }
    assert.equal(isWithinIslandBbox([-79.38, 43.65]), false, "Toronto must be outside NL_ISLAND_BBOX");
    assert.equal(isWithinIslandBbox(null), false);
    assert.equal(isWithinIslandBbox([NaN, 47.5]), false);
});

test("America/St_Johns date/time formatting and DST-aware conversion", () => {
    assert.equal(DISPLAY_TIMEZONE, "America/St_Johns");
    assert.equal(formatStJohnsDate(new Date("2026-12-24T18:00:00Z")), "2026-12-24");
    assert.equal(shiftLocalDate("2026-12-24", -365), "2025-12-24");
    assert.equal(shiftLocalDate("2026-12-24", 15), "2027-01-08");
    assert.equal(diffLocalDateDays("2026-12-24", "2026-12-17"), -7);
    assert.equal(clampDateOffset(-999), -DATE_RANGE_PAST_DAYS);
    assert.equal(clampDateOffset(999), DATE_RANGE_FUTURE_DAYS);

    // Winter NST is UTC-03:30: 21:00 local == 00:30Z next day
    assert.equal(localDateHourToUtcIso("2026-12-24", 21), "2026-12-25T00:30:00Z");
    // Summer NDT is UTC-02:30: 21:00 local == 23:30Z same day
    assert.equal(localDateHourToUtcIso("2026-07-15", 21), "2026-07-15T23:30:00Z");
    assert.match(formatStJohnsTime("2026-12-25T00:30:00Z"), /GMT-3:30|NST/);
    assert.match(formatStJohnsTime("2026-07-15T23:30:00Z"), /GMT-2:30|NDT/);
});

test("tier classification distinguishes Historical Archive Replay vs Live Forecast", () => {
    const hist = classifyInspectTier("historical_archive", "2026-12-23T00:00:00Z", "2026-12-24T18:00:00Z");
    assert.equal(hist.isHistorical, true);
    assert.equal(hist.badgeLabel, "Historical Archive Replay");
    assert.match(hist.warningText, /never as live/i);

    const histInferred = classifyInspectTier(undefined, "2026-12-20T00:00:00Z", "2026-12-24T18:00:00Z");
    assert.equal(histInferred.tier, "historical_archive");
    assert.equal(histInferred.badgeLabel, "Historical Archive Replay");

    const live = classifyInspectTier("live", "2026-12-25T00:00:00Z", "2026-12-24T18:00:00Z");
    assert.equal(live.isHistorical, false);
    assert.equal(live.badgeLabel, "Live Forecast");
    assert.match(live.warningText, /withheld/i);
});

test("sync pill states and auto-sync gating", () => {
    assert.equal(classifySyncPill(null, {fetchError: true}).label, "Archive: Offline");
    assert.equal(classifySyncPill({overall_state: "offline", offline_mode: true}).compactLabel, "Archive: Off");
    assert.equal(classifySyncPill({overall_state: "syncing"}).label, "Syncing…");
    assert.equal(classifySyncPill({overall_state: "degraded"}).label, "Archive: Degraded");
    assert.equal(classifySyncPill({overall_state: "up_to_date", last_checked_utc: "2026-12-24T18:00:00Z"}).compactLabel, "Archive: OK");
    assert.equal(classifySyncPill({overall_state: "idle", archive_available: false}).label, "Archive: Not initialized");

    assert.equal(shouldAutoSync({auto_sync_enabled: true, offline_mode: false}), true);
    assert.equal(shouldAutoSync({auto_sync_enabled: true, offline_mode: true}), false);
    assert.equal(shouldAutoSync({auto_sync_enabled: false, offline_mode: false}), false);
    assert.equal(shouldAutoSync(null), false);
});

test("a run that is not published yet is neither an error nor up to date", () => {
    const pill = classifySyncPill({overall_state: "not_published", last_checked_utc: "2026-12-24T18:26:00Z"});
    assert.equal(pill.label, "Archive: Newest run not published yet");
    assert.equal(pill.compactLabel, "Archive: Waiting");
    const [row] = buildSyncSourcesViewModel({sources: [{
        source_id: "nl-gefs", state: "not_published", error: null,
        note: "2026-12-24 18:00 UTC run not published yet",
    }]}).sources;
    assert.equal(row.stateLabel, "not published yet");
    assert.equal(row.note, "2026-12-24 18:00 UTC run not published yet");
    assert.equal(row.error, null);
});

test("privacy redaction strips raw coordinates and local filesystem paths", () => {
    const raw = "Error reading /Users/tester/nl-archive/catalog.sqlite near 47.58127, -52.73419 (lat=47.58127)";
    const clean = redactSensitiveText(raw);
    assert.equal(clean.includes("/Users/tester"), false);
    assert.equal(clean.includes("catalog.sqlite"), false);
    assert.equal(clean.includes("47.58127"), false);
    assert.equal(clean.includes("-52.73419"), false);

    for (const leaked of [
        "Error in catalogs/eccc-hrdps.sqlite",
        "WAL lock on catalogs/noaa-gefs-v12.sqlite-wal",
        "SHM error on goes19-abi.sqlite-shm",
        "Legacy backup catalog.sqlite.legacy-bak",
        "Unexpected m5-wn3.sqlite file",
    ]) {
        const redacted = redactSensitiveText(leaked);
        assert.equal(/\.sqlite/i.test(redacted), false, `Expected sqlite filename redacted: ${redacted}`);
        assert.equal(redacted.includes("catalogs/"), false, `Expected catalogs/ prefix redacted: ${redacted}`);
    }
});

// Synthetic payloads shaped like SyncManager.status() and inspect_island_point().
const localObj = iso => ({iso, zone: "NST", offset: "-03:30", fold: 0, local_date: iso.slice(0, 10)});

function statusRow(source_id, label, extra = {}) {
    return {
        source_id, label, kind: "ensemble", member_count: 51, cadence_label: "24 h (00Z)",
        attribution: `${label} attribution`, licence: `${label} licence`, state: "idle", billable: false,
        ...extra,
    };
}

function ensembleEntry(id, label, {expected = 51, available = expected, status = "available", reason} = {}) {
    const reading = status === "available"
        ? {
            status, source_id: `src-${id}`, field: "total_cloud_cover", units: "1",
            member_count: expected, expected_member_count: expected,
            summary: {min: 0.04, p10: 0.14, median: 0.52, p90: 0.9, max: 1, mean: 0.52, available_count: available, missing_count: expected - available},
            run_utc: "2026-12-24T00:00:00Z", valid_utc: "2026-12-25T00:00:00Z", valid_local: localObj("2026-12-24T20:30:00-03:30"),
            received_utc: "2026-12-24T02:00:00Z", freshness_status: "current",
            provider_attribution: `${label} attribution`, licence: `${label} licence`,
        }
        : {status, source_id: `src-${id}`, reason};
    return {id, label, kind: "ensemble", status, ...(reason ? {reason} : {}), reading};
}

const forecastPayload = forecast_readings => ({
    archive_available: true, tier: "live", valid_utc: "2026-12-25T00:00:00Z",
    valid_local: localObj("2026-12-24T20:30:00-03:30"), coverage_gaps: [], readings: {}, forecast_readings,
});

test("sync list takes order, labels and cadence from the status payload", () => {
    const vm = buildSyncSourcesViewModel({
        offline_mode: false,
        sources: [
            statusRow("zz-new", "Brand New Ensemble", {
                cadence_label: "6 h",
                last_checked_utc: "2026-12-24T18:00:00Z",
                last_checked_local: localObj("2026-12-24T14:30:00-03:30"),
            }),
            null,
            {label: "no id"},
            statusRow("nl-hrdps", "HRDPS", {state: "error", error: "Timeout at catalogs/eccc-hrdps.sqlite-wal"}),
            statusRow("nl-wn3", "WeatherNext 3", {state: "skipped_billable", billable: true}),
        ],
        budget: {wn3_cap_usd: "10.00", wn3_spent_usd: "2.500000", wn3_remaining_usd: "7.500000", wn3_headroom: true},
    });
    assert.deepEqual(vm.sources.map(s => s.sourceId), ["zz-new", "nl-hrdps", "nl-wn3"]);
    assert.deepEqual(vm.sources.map(s => s.label), ["Brand New Ensemble", "HRDPS", "WeatherNext 3"]);
    assert.equal(vm.sources[0].cadenceLabel, "6 h");
    assert.match(vm.sources[0].lastCheckedLocal, /Dec.*24/);
    assert.equal(JSON.stringify(vm).includes("[object Object]"), false);
    assert.equal(vm.sources[1].error.includes("eccc-hrdps.sqlite"), false);
    assert.equal(vm.sources[1].error.includes("catalogs/"), false);
    assert.equal(vm.sources[2].billable, true);
    assert.match(vm.budget.notice, /ADR 0003/);
    assert.match(vm.budget.notice, /\$10\.00/);
    assert.match(vm.budget.notice, /\$7\.500000/);
});

test("sync list falls back safely for an older or missing status payload", () => {
    const vm = buildSyncSourcesViewModel({sources: [{source_id: "nl-gefs", cadence_seconds: 21600}, {source_id: "noaa-ovation", cadence_seconds: 900}]});
    assert.deepEqual(vm.sources.map(s => [s.label, s.cadenceLabel]), [["nl-gefs", "6 h"], ["noaa-ovation", "15 min"]]);
    assert.deepEqual(buildSyncSourcesViewModel(null).sources, []);
});

test("an unknown ensemble gets a standard card with member agreement and provenance", () => {
    const vm = buildInspectViewModel(forecastPayload([
        ensembleEntry("syn-new", "Never Seen Ensemble"),
        ensembleEntry("syn-short", "Short Ensemble", {available: 49}),
    ]));
    const [card, short] = vm.cards;
    assert.equal(card.title, "Never Seen Ensemble");
    assert.equal(card.available, true);
    assert.equal(card.primary, "Cloud 4%–100% (median 52%)");
    assert.match(card.detail, /51\/51 members/);
    assert.match(card.detail, /Member agreement \(app-computed spread\): p10–p90 14%–90%/);
    assert.match(card.detail, /Run .*Dec/);
    assert.match(card.detail, /Freshness: current/);
    assert.match(card.detail, /Attribution: Never Seen Ensemble attribution/);
    assert.match(card.detail, /Licence: Never Seen Ensemble licence/);
    assert.equal(card.warning, null);
    assert.match(short.detail, /49\/51 members/);
    assert.equal(short.warning, "Incomplete ensemble: 2 of 51 expected members missing");
    const serialized = JSON.stringify(vm);
    assert.equal(serialized.includes("[object Object]"), false);
    assert.equal(UNCAL_PROB_RE.test(serialized), false);
});

test("fewer archived members than expected is reported even with no missing values", () => {
    const entry = ensembleEntry("syn", "Syn");
    entry.reading.member_count = 40;
    entry.reading.summary.available_count = 40;
    entry.reading.summary.missing_count = 0;
    const [card] = buildInspectViewModel(forecastPayload([entry])).cards;
    assert.equal(card.warning, "Incomplete ensemble: 11 of 51 expected members missing");
});

test("unavailable and empty values show a reason and never 0%", () => {
    const empty = ensembleEntry("syn-empty", "Empty", {available: 0});
    Object.assign(empty.reading.summary, {min: null, p10: null, median: null, p90: null, max: null});
    const gefs = ensembleEntry("syn-gone", "Gone", {status: "unavailable", reason: "some_brand_new_reason"});
    const payload = forecastPayload([
        gefs,
        empty,
        {id: "det", label: "Det", kind: "deterministic", status: "available", reading: {status: "available", value: null}},
    ]);
    payload.readings.gone = gefs.reading;
    payload.coverage_gaps = ["gone_missing", "mystery_gap_2026_07_09"];
    const vm = buildInspectViewModel(payload, {
        statusSources: [statusRow("syn-gone", "Gone", {attribution: "Registry attribution", licence: "Registry licence"})],
    });
    const cards = vm.cards.slice(0, 3);
    for (const card of cards) {
        assert.equal(card.available, false);
        assert.equal(card.detail.includes("0%") || card.primary.includes("0%"), false, card.title);
    }
    assert.equal(cards[0].primary, "Unavailable");
    assert.match(cards[0].detail, /Some brand new reason/);
    assert.match(cards[0].detail, /Attribution: Registry attribution · Licence: Registry licence/);
    assert.equal(cards[1].primary, "No finite member values");
    assert.equal(cards[1].warning, "Incomplete ensemble: 51 of 51 expected members missing");
    assert.equal(cards[2].primary, "No finite value");
    assert.deepEqual(vm.coverageGaps.map(g => g.message), [
        "Gone forecast unavailable for this time.",
        "Mystery gap 2026-07-09",
    ]);
});

test("unknown kinds and malformed entries degrade without breaking other cards", () => {
    const odd = ensembleEntry("syn-odd", "Odd");
    odd.kind = "quantile_field";
    const hostile = ensembleEntry("syn-x", "<img src=x onerror=alert(1)>");
    hostile.reading.provider_attribution = {toString: 1};
    const vm = buildInspectViewModel(forecastPayload([
        null, 7, {id: "no-reading", label: "No Reading"},
        {id: "bad", label: "Bad", kind: "ensemble", status: "available", reading: {status: "available", summary: "nope"}},
        odd, hostile, ensembleEntry("good", "Good"),
    ]));
    assert.equal(vm.cards.length, 7 + 3);
    assert.equal(vm.cards[0].title, "Unreadable forecast entry");
    assert.equal(vm.cards[2].title, "No Reading");
    assert.equal(vm.cards[3].primary, "No finite member values");
    assert.equal(vm.cards[4].primary, "Value not shown");
    assert.match(vm.cards[4].detail, /Unsupported forecast kind: Quantile field/);
    // Kept as literal text; the DOM layer only ever sets textContent.
    assert.equal(vm.cards[5].title, "<img src=x onerror=alert(1)>");
    assert.match(vm.cards[5].detail, /Attribution: not reported/);
    assert.equal(vm.cards[6].available, true);
    assert.equal(JSON.stringify(vm).includes("[object Object]"), false);
});

test("WeatherNext notices stay on its card even when it is unavailable", () => {
    const entry = ensembleEntry("nl-wn3", "WeatherNext 3", {expected: 64, status: "unavailable", reason: "no_archived_slice"});
    entry.reading.disclaimer = "Experimental AI weather prediction.";
    entry.reading.adr0003_licence_tier = {tier: "live", licence: "GDM terms"};
    const [card] = buildInspectViewModel(forecastPayload([entry])).cards;
    assert.equal(card.note, "ADR 0003: live · GDM terms — Experimental AI weather prediction.");
    const [bare] = buildInspectViewModel(forecastPayload([ensembleEntry("nl-wn3", "WeatherNext 3")])).cards;
    assert.match(bare.note, /ADR 0003/);
});

test("buildInspectViewModel preserves ADR 0001/0002/0003 honesty and degrades cleanly on empty archive", () => {
    const emptyVm = buildInspectViewModel({
        archive_available: false,
        tier: "historical_archive",
        valid_utc: "2026-12-23T00:00:00Z",
        anchor: {anchor_id: "gander", distance_km: 0.0},
        nearest_station: {station_id: "CYQX", distance_km: 1.8},
        coverage_gaps: ["archive_not_initialized", "hrdps_missing"],
        readings: {},
        horizon_profile: {status: "unavailable", access_status: "verified_open"},
    });
    assert.equal(emptyVm.archiveAvailable, false);
    assert.equal(emptyVm.isEmptyArchive, true);
    assert.equal(emptyVm.tier.badgeLabel, "Historical Archive Replay");
    // Must NEVER trust/propagate verified_open from horizon payload
    assert.equal(emptyVm.horizon.accessStatus, "unknown");
    assert.equal(emptyVm.probabilityClaimStatus, PROBABILITY_CLAIM_STATUS);
    assert.equal(emptyVm.silentFallbackPermitted, SILENT_FALLBACK_PERMITTED);
    assert.ok(emptyVm.coverageGaps.some(g => g.code === "archive_not_initialized"));

    const liveVm = buildInspectViewModel({
        archive_available: true,
        tier: "live",
        valid_utc: "2026-12-25T00:00:00Z",
        valid_local: "2026-12-24 20:30 GMT-3:30",
        anchor: {anchor_id: "st-johns", distance_km: 0.4},
        nearest_station: {station_id: "CYYT", distance_km: 6.5},
        coverage_gaps: [],
        readings: {
            hrdps: {status: "available", value: 0.25, provider_attribution: "ECCC HRDPS", licence: "OGL-CA"},
            gefs: {
                status: "available",
                member_count: 31,
                expected_member_count: 31,
                summary: {min: 0.0, p10: 0.05, median: 0.3, p90: 0.55, max: 0.6, missing_count: 0},
                provider_attribution: "NOAA GEFS v12",
            },
            weathernext_3: {
                status: "available",
                member_count: 64,
                expected_member_count: 64,
                summary: {min: 0.1, p10: 0.15, median: 0.4, p90: 0.68, max: 0.73, missing_count: 0},
                adr0003_licence_tier: {tier: "real_time", licence: "GDM Real-Time Terms"},
                disclaimer: "Experimental research output.",
                provider_attribution: "Google WeatherNext 3",
            },
            goes19_truth: {status: "available", acm_category: "probably_clear", cod_value: 0.35},
            station_obs: {status: "available", station_id: "CYYT", cloud_category: "mainly_clear", temperature_c: -1.5, wind_speed_kmh: 18},
            horizons: {status: "available", targets: {jupiter: {altitude_deg: 48.2, azimuth_deg: 182.4}}},
        },
        horizon_profile: {
            status: "available",
            resolution: "mrdem-30m",
            hrdem_upgraded: false,
            min_horizon_deg: 0.8,
            max_horizon_deg: 6.2,
            mean_horizon_deg: 2.1,
            access_status: "unknown",
        },
    });
    assert.equal(liveVm.isEmptyArchive, false);
    assert.equal(liveVm.tier.badgeLabel, "Live Forecast");
    assert.equal(liveVm.cards.length, 6);
    assert.equal(liveVm.horizon.accessStatus, "unknown");
    assert.match(liveVm.horizon.tierLabel, /mrdem-30m/i);
    const serialized = JSON.stringify(liveVm);
    assert.equal(UNCAL_PROB_RE.test(serialized), false);
    assert.equal(serialized.includes("verified_open"), false);
    // Older payload without forecast_readings: cards come from ``readings``.
    assert.match(liveVm.cards.find(c => c.id === "weathernext_3").note, /ADR 0003/);
    assert.match(liveVm.cards.find(c => c.id === "gefs").detail, /31\/31 members/);
});

test("createSyncController auto-syncs once when enabled and polls until idle", async () => {
    const calls = [];
    const updates = [];
    let pollStep = 0;

    const fakeFetch = async (url, init = {}) => {
        calls.push({url, method: init.method || "GET", body: init.body ? JSON.parse(init.body) : null});
        if (url === "/avalon/sync/status") {
            pollStep += 1;
            const overall = pollStep === 1 ? "idle" : pollStep === 2 ? "syncing" : "up_to_date";
            return {
                ok: true,
                async json() {
                    return {
                        auto_sync_enabled: true,
                        offline_mode: false,
                        archive_available: true,
                        overall_state: overall,
                        last_checked_utc: "2026-12-24T18:00:00Z",
                        sources: [],
                        budget: {wn3_cap_usd: "10.00", wn3_spent_usd: "0.000000", wn3_remaining_usd: "10.000000", wn3_headroom: true},
                    };
                },
            };
        }
        if (url === "/avalon/sync/refresh") {
            return {
                ok: true,
                async json() {
                    return {status: "started", overall_state: "syncing"};
                },
            };
        }
        throw new Error(`Unexpected URL ${url}`);
    };

    const ctrl = createSyncController({
        fetchImpl: fakeFetch,
        onUpdate: s => updates.push(s.pill.state),
        pollIntervalMs: 10,
        maxPollAttempts: 5,
    });
    await ctrl.loadOnOpen();
    await new Promise(r => setTimeout(r, 80));
    ctrl.destroy();

    const refreshes = calls.filter(c => c.url === "/avalon/sync/refresh");
    assert.equal(refreshes.length, 1);
    assert.deepEqual(refreshes[0].body, {force: false, include_billable: false});
    assert.equal(updates.includes("syncing"), true);
    assert.equal(updates.at(-1), "up_to_date");

    // Offline status must never trigger auto-sync
    const offlineCalls = [];
    const offlineCtrl = createSyncController({
        fetchImpl: async url => {
            offlineCalls.push(url);
            return {
                ok: true,
                async json() {
                    return {auto_sync_enabled: true, offline_mode: true, overall_state: "offline", sources: []};
                },
            };
        },
        pollIntervalMs: 10,
    });
    await offlineCtrl.loadOnOpen();
    await new Promise(r => setTimeout(r, 30));
    offlineCtrl.destroy();
    assert.deepEqual(offlineCalls, ["/avalon/sync/status"]);
});
