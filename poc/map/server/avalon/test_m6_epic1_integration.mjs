// Combined M6.1 epic integration test (#817):
// Exercises #822 (observing_plan.mjs / observing_plan.py), #825 (plan_entry.mjs),
// and #826 (plan_binding.mjs) together on ONE shared ObservingPlanStore.
//
// Follows ADR 0001 (UTC joins, America/St_Johns display, strict RFC 3339 / DST
// validation, cutoff freeze) and ADR 0002 (explicit unavailable/stale/expired
// states, no silent fixture fallback, no uncalibrated probability claims,
// provider/retained vs. simulation separation).
//
// Run:
//   /opt/homebrew/bin/node --test poc/map/server/avalon/test_m6_epic1_integration.mjs

import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {existsSync} from "node:fs";
import path from "node:path";
import test from "node:test";
import {fileURLToPath} from "node:url";

import {
    DISPLAY_TIMEZONE,
    PLAN_SCHEMA_VERSION,
    VIEW_NAMES,
    PlanValidationError,
    buildObservingPlan,
    createObservingPlanStore,
} from "./observing_plan.mjs";
import {
    PINNED_REPLAY_739,
    TARGET_CATALOGUE,
    createPlanController,
    filterTargets,
} from "./plan_entry.mjs";
import {
    assertNoCoordinateLeak,
    assertNoRawCoordinates,
    createPlanBindingController,
} from "./plan_binding.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, "../../../..");
const VENV_PY = "/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python";
const PY_BIN = existsSync(VENV_PY) ? VENV_PY : "python3";

// Synthetic in-memory test coordinates (redacted placeholders, never persisted or serialized).
const SYNTHETIC_GPS = Object.freeze([-52.81234, 47.41234]);
const SYNTHETIC_MAP_PIN = Object.freeze([-53.41234, 47.31234]);

const MOON_TARGET = TARGET_CATALOGUE.find(t => t.id === "moon-dark-sky-dec-2026");
const JUPITER_SIM = TARGET_CATALOGUE.find(t => t.id === "jupiter-jan-2027");
const REPLAY_739 = TARGET_CATALOGUE.find(t => t.id === "jupiter-replay-739");
const MISSING_PROVIDER = TARGET_CATALOGUE.find(t => t.id === "missing-provider-check");

function makeLocalValidatorFetch({capture = null} = {}) {
    return async (_url, opts = {}) => {
        const body = JSON.parse(opts.body);
        if (capture) capture.push(body);
        try {
            const plan = buildObservingPlan(body.plan, {
                nowUtc: body.now_utc ?? null,
                receipts: body.receipts ?? null,
                previousPlan: null,
            });
            return {
                ok: true,
                status: 200,
                json: async () => ({
                    status: "valid",
                    plan,
                    receipt_audit: body.receipts ? {evaluated: true, count: body.receipts.length} : null,
                }),
            };
        } catch (err) {
            return {
                ok: false,
                status: 422,
                json: async () => ({
                    status: "invalid",
                    code: err?.code ?? "invalid_plan",
                    message: err?.message ?? String(err),
                }),
            };
        }
    };
}

function createSharedStack({nowUtc = "2026-12-23T21:00:00Z", fetchFn = makeLocalValidatorFetch()} = {}) {
    const store = createObservingPlanStore();
    const eventTarget = new EventTarget();
    const events = [];
    for (const name of ["avalon:planinvalidated", "avalon:planchange", "avalon:planerror"]) {
        eventTarget.addEventListener(name, ev => events.push({name, detail: ev.detail}));
    }
    const binding = createPlanBindingController({store, nowUtc, eventTarget});
    const entry = createPlanController({store, eventTarget, fetchFn});
    return {store, binding, entry, eventTarget, events};
}

function bindAllViews(binding, entry, label) {
    const rev = binding.getRevision();
    assert.equal(rev, entry.getState().revision, "entry and binding must observe identical store revision");
    for (const view of VIEW_NAMES) {
        binding.recordViewScore(view, {
            revision: rev,
            decisionId: `${label}-${view}`,
            payload: {view, label, note: "synthetic integration fixture"},
        });
        assert.equal(binding.getViewScore(view)?.decision_id, `${label}-${view}`);
        assert.equal(entry.checkViewBinding(view, {decisionRevision: rev, decisionId: `${label}-${view}`}).valid, true);
    }
    return rev;
}

function assertAllViewsCleared(store, binding, entry, staleRev, label) {
    for (const view of VIEW_NAMES) {
        assert.equal(store.getViewDecision(view), null, `store must clear ${view} decision after change`);
        assert.equal(binding.getViewScore(view), null, `binding must clear ${view} score after change`);
        const check = entry.checkViewBinding(view, {decisionRevision: staleRev, decisionId: `${label}-${view}`});
        assert.equal(check.valid, false, `entry must reject stale ${view} decision`);
        assert.equal(check.reason, "stale_revision");
    }
}

test("shared store starts unavailable with zero silent fallback across #822, #825, and #826", () => {
    const {store, binding, entry} = createSharedStack();
    const plan = store.current();
    assert.equal(plan.schema_version, PLAN_SCHEMA_VERSION);
    assert.equal(plan.evidence_state.status, "unavailable");
    assert.equal(plan.evidence_state.silent_fallback_permitted, false);
    assert.equal(plan.evidence_state.probability_claim_status, "uncalibrated-withheld");
    assert.equal(plan.replay_ref, null);
    assert.equal(binding.getRevision(), plan.revision);
    assert.equal(entry.getState().revision, plan.revision);

    for (const view of VIEW_NAMES) {
        assert.throws(
            () => binding.recordViewScore(view, {revision: plan.revision, decisionId: `blocked-${view}`}),
            PlanValidationError,
        );
        assert.equal(store.getViewDecision(view), null);
    }
});

test("target change via #825 invalidates bound Map, Compare, and Trip decisions across #822 and #826", async () => {
    const {store, binding, entry, events} = createSharedStack();

    // Start with valid retained Moon target inside expiry window (expires 2026-12-29T18:11:12Z).
    const r1 = await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
        returnDeadlineUtc: MOON_TARGET.default_return_deadline_utc,
    }, {nowUtc: MOON_TARGET.default_cutoff_utc});
    assert.equal(r1.ok, true);
    assert.equal(store.current().event.evidence_kind, "retained");
    assert.equal(store.current().evidence_state.status, "ready");
    assert.equal(store.current().replay_ref, null);

    const revMoon = bindAllViews(binding, entry, "moon");

    // Switch target to explicit #739 pinned replay (still retained, different target & plan_kind).
    const r2 = await entry.applySelection({
        planKind: "pinned-replay",
        targetEntry: REPLAY_739,
        startUtc: REPLAY_739.default_interval.start_utc,
        endUtc: REPLAY_739.default_interval.end_utc,
        cutoffUtc: REPLAY_739.default_cutoff_utc,
        returnDeadlineUtc: REPLAY_739.default_return_deadline_utc,
        explicitReplayConfirmed: true,
        replayRef: {...PINNED_REPLAY_739},
    }, {nowUtc: REPLAY_739.default_cutoff_utc});
    assert.equal(r2.ok, true);
    const revReplay = store.current().revision;
    assert.notEqual(revReplay, revMoon);
    assert.equal(store.current().event.evidence_kind, "retained");
    assert.equal(store.current().plan_kind, "pinned-replay");
    assert.equal(store.current().replay_ref.explicit_selection, true);
    assert.equal(store.current().evidence_state.status, "ready");

    // No stale Moon recommendation may survive on Map, Compare, or Trip.
    assertAllViewsCleared(store, binding, entry, revMoon, "moon");
    assert.ok(events.some(e => e.name === "avalon:planinvalidated" && e.detail.revision === revReplay));
    assert.ok(events.some(e => e.name === "avalon:planchange" && e.detail.revision === revReplay));

    // Re-bind fresh decisions for #739 replay, then switch to simulated Jupiter target (no expiry).
    bindAllViews(binding, entry, "replay739");
    const r3 = await entry.applySelection({
        planKind: "upcoming",
        targetEntry: JUPITER_SIM,
        startUtc: JUPITER_SIM.default_interval.start_utc,
        endUtc: JUPITER_SIM.default_interval.end_utc,
        cutoffUtc: JUPITER_SIM.default_cutoff_utc,
        returnDeadlineUtc: JUPITER_SIM.default_return_deadline_utc,
    }, {nowUtc: JUPITER_SIM.default_cutoff_utc});
    assert.equal(r3.ok, true);
    assert.equal(store.current().event.evidence_kind, "simulation");
    assert.equal(store.current().evidence_state.status, "stale");
    assert.ok(store.current().decision_cutoff.stale_reasons.includes("missing_expires"));
    assert.equal(store.current().replay_ref, null);

    // Old #739 decisions cleared and new stale simulation refuses fresh binding.
    assertAllViewsCleared(store, binding, entry, revReplay, "replay739");
    for (const view of VIEW_NAMES) {
        assert.throws(
            () => binding.recordViewScore(view, {revision: store.current().revision, decisionId: `sim-${view}`}),
            PlanValidationError,
        );
    }
});

test("time/cutoff change invalidates all three views; midnight crossing & DST rules enforced", async () => {
    const {store, binding, entry} = createSharedStack();

    // Valid Newfoundland midnight crossing: 2026-12-23T23:30-03:30 to 2026-12-24T01:30-03:30.
    const r1 = await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: "2026-12-23T23:30:00-03:30",
        endUtc: "2026-12-24T01:30:00-03:30",
        cutoffUtc: "2026-12-23T21:00:00Z",
        returnDeadlineUtc: "2026-12-24T02:00:00-03:30",
    }, {nowUtc: "2026-12-23T21:00:00Z"});
    assert.equal(r1.ok, true);
    assert.equal(store.current().interval.display_timezone, DISPLAY_TIMEZONE);
    assert.equal(store.current().interval.crosses_local_midnight, true);
    assert.equal(store.current().interval.start_utc, "2026-12-24T03:00:00Z");
    assert.equal(store.current().interval.end_utc, "2026-12-24T05:00:00Z");

    const rev1 = bindAllViews(binding, entry, "midnight");

    // DST fall-back ambiguous wall time & spring-forward gap rejected without mutating active plan.
    const badFall = await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: "2026-11-01T01:30:00",
        endUtc: "2026-11-01T03:00:00-03:30",
        cutoffUtc: "2026-11-01T00:00:00-02:30",
    });
    assert.equal(badFall.ok, false);
    assert.equal(badFall.error.code, "ambiguous_dst_instant");
    assert.equal(store.current().revision, rev1);

    const badSpring = await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: "2026-03-08T02:30:00",
        endUtc: "2026-03-08T04:00:00-02:30",
        cutoffUtc: "2026-03-08T01:00:00-03:30",
    });
    assert.equal(badSpring.ok, false);
    assert.equal(badSpring.error.code, "nonexistent_dst_instant");
    assert.equal(store.current().revision, rev1);

    // Shifting valid end time by 30 min invalidates all three bound decisions.
    const r2 = await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: "2026-12-23T23:30:00-03:30",
        endUtc: "2026-12-24T02:00:00-03:30",
        cutoffUtc: "2026-12-23T21:00:00Z",
        returnDeadlineUtc: "2026-12-24T02:30:00-03:30",
    }, {nowUtc: "2026-12-23T21:00:00Z"});
    assert.equal(r2.ok, true);
    assert.notEqual(store.current().revision, rev1);
    assertAllViewsCleared(store, binding, entry, rev1, "midnight");
});

test("destination change preserves origin (public & redacted session alias), clears old scores, and bridges V4 settings", async () => {
    const {store, binding, entry} = createSharedStack();

    // Load eligible retained Moon target.
    const r1 = await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
        returnDeadlineUtc: MOON_TARGET.default_return_deadline_utc,
    }, {nowUtc: MOON_TARGET.default_cutoff_utc});
    assert.equal(r1.ok, true);

    // Denied GPS keeps explicit failure state and permits manual pin as origin.
    const gps = binding.recordGpsStatus({state: "denied", timestampUtc: MOON_TARGET.default_cutoff_utc});
    assert.equal(gps.state, "denied");
    assert.equal(gps.accuracyM, null);
    assert.equal(gps.fixTimeUtc, null);

    binding.assignOrigin({origin: "map", coordinates: SYNTHETIC_GPS});
    const originBefore = store.current().observer.origin_ref;
    assert.equal(originBefore.kind, "session-alias");
    assert.equal(originBefore.private_coordinates_redacted, true);

    const revOrigin = bindAllViews(binding, entry, "origin-set");

    // Change destination to a session map pin: origin MUST be preserved, all 3 views MUST clear.
    binding.assignObservingSite({origin: "map", coordinates: SYNTHETIC_MAP_PIN});
    assert.deepEqual(store.current().observer.origin_ref, originBefore);
    assert.equal(store.current().observer.map_pin_ref.kind, "session-pin");
    assert.notEqual(store.current().revision, revOrigin);
    assert.equal(binding.getSessionState().gpsStatus.state, "denied");
    assertAllViewsCleared(store, binding, entry, revOrigin, "origin-set");

    // Re-bind, then update observing mode & constraints (must invalidate & bridge to V4 settings).
    const revSite = bindAllViews(binding, entry, "site-set");
    binding.updatePreferences({
        method: "telescope",
        timing_mode: "scheduled",
        scheduled_exposure_seconds: 1200,
        setup_minutes: 30,
        max_outbound_drive_seconds: 2700,
        preferred_round_trip_drive_hours: 1.5,
        darkness_preference: "nautical",
        return_deadline: "2026-12-23T05:30:00Z",
    });
    assert.notEqual(store.current().revision, revSite);
    assertAllViewsCleared(store, binding, entry, revSite, "site-set");
    const v4 = binding.exportV4Settings();
    assert.equal(v4.timing.mode, "scheduled");
    assert.equal(v4.timing.maxOutboundDriveSeconds, 2700);
    assert.equal(v4.preferences.preferredDriveHours, 1.5);
    assert.deepEqual(store.current().observer.origin_ref, originBefore);

    // Invalid return deadline before cutoff throws and preserves active revision.
    const revPrefs = store.current().revision;
    assert.throws(
        () => binding.updatePreferences({return_deadline: "2026-12-22T20:00:00Z"}),
        PlanValidationError,
    );
    assert.equal(store.current().revision, revPrefs);
});

test("out-of-order response race cancels and discards target A even when A resolves AFTER B", async () => {
    let resolveA;
    let signalA;
    const fetchFn = async (_url, opts) => {
        const body = JSON.parse(opts.body);
        const target = body.plan.event.target_id;
        if (target === "moon") {
            signalA = opts.signal;
            return new Promise(resolve => {
                resolveA = () => {
                    const plan = buildObservingPlan(body.plan, {nowUtc: body.now_utc, previousPlan: null});
                    resolve({ok: true, status: 200, json: async () => ({status: "valid", plan})});
                };
            });
        }
        const plan = buildObservingPlan(body.plan, {nowUtc: body.now_utc, previousPlan: null});
        return {ok: true, status: 200, json: async () => ({status: "valid", plan})};
    };

    const {store, binding, entry} = createSharedStack({fetchFn});

    // Launch target A (Moon) — intentionally left in flight.
    const promiseA = entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
    }, {nowUtc: MOON_TARGET.default_cutoff_utc});

    // Select target B (explicit #739 replay) before A finishes.
    const resB = await entry.applySelection({
        planKind: "pinned-replay",
        targetEntry: REPLAY_739,
        startUtc: REPLAY_739.default_interval.start_utc,
        endUtc: REPLAY_739.default_interval.end_utc,
        cutoffUtc: REPLAY_739.default_cutoff_utc,
        explicitReplayConfirmed: true,
        replayRef: {...PINNED_REPLAY_739},
    }, {nowUtc: REPLAY_739.default_cutoff_utc});

    assert.equal(signalA.aborted, true, "target A AbortSignal must fire when target B is selected");
    assert.equal(resB.ok, true);
    const revB = bindAllViews(binding, entry, "target-b");

    // Resolve target A AFTER target B finished and bound decisions.
    resolveA();
    const resA = await promiseA;
    assert.equal(resA.ok, false);
    assert.equal(resA.ignored, true);
    assert.equal(resA.reason, "superseded_response");

    // Target B's revision and all 3 view decisions MUST survive untouched on shared store.
    assert.equal(store.current().revision, revB);
    assert.equal(binding.getRevision(), revB);
    assert.equal(store.current().event.event_id, REPLAY_739.id);
    for (const view of VIEW_NAMES) {
        assert.equal(store.getViewDecision(view)?.decision_id, `target-b-${view}`);
        assert.equal(binding.getViewScore(view)?.decision_id, `target-b-${view}`);
    }
});

test("expired source invalidation, #739 replay separation, late receipts, and ADR 0002 safeguards", async () => {
    const {store, binding, entry} = createSharedStack();

    // #739 replay MUST NOT appear in upcoming, tonight, or custom filters.
    for (const kind of ["upcoming", "tonight", "custom"]) {
        assert.equal(
            filterTargets({planKind: kind}).some(t => t.id === REPLAY_739.id),
            false,
            `#739 replay must be excluded from '${kind}'`,
        );
    }

    // Implicit #739 selection rejected cleanly without mutating plan.
    const implicitReplay = await entry.applySelection({
        planKind: "pinned-replay",
        targetEntry: REPLAY_739,
        startUtc: REPLAY_739.default_interval.start_utc,
        endUtc: REPLAY_739.default_interval.end_utc,
        cutoffUtc: REPLAY_739.default_cutoff_utc,
        explicitReplayConfirmed: false,
    });
    assert.equal(implicitReplay.ok, false);
    assert.equal(implicitReplay.error.code, "implicit_replay_forbidden");

    // Bind valid retained Moon decisions, then repeat with expired source past 2026-12-29T18:11:12Z.
    const validMoon = await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
    }, {nowUtc: MOON_TARGET.default_cutoff_utc});
    assert.equal(validMoon.ok, true);
    const revValid = bindAllViews(binding, entry, "moon-fresh");

    const expiredMoon = await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
    }, {nowUtc: "2026-12-31T00:00:00Z"});
    assert.equal(expiredMoon.ok, true);
    assert.equal(store.current().evidence_state.status, "expired");
    assert.equal(store.current().decision_cutoff.freshness_status, "expired");
    assert.ok(store.current().decision_cutoff.stale_reasons.includes("snapshot_expired"));
    assert.equal(store.current().replay_ref, null);
    assert.equal(store.current().evidence_state.silent_fallback_permitted, false);
    assert.equal(store.current().evidence_state.probability_claim_status, "uncalibrated-withheld");

    // No stale recommendation may survive on expired source; binding refuses fresh & calibrated claims.
    for (const view of VIEW_NAMES) {
        assert.equal(store.getViewDecision(view), null);
        assert.equal(entry.checkViewBinding(view, {decisionRevision: revValid}).valid, false);
        assert.throws(
            () => binding.recordViewScore(view, {
                revision: store.current().revision,
                decisionId: `expired-${view}`,
            }),
            PlanValidationError,
        );
    }
    assert.throws(
        () => binding.recordViewScore("trip", {
            revision: store.current().revision,
            decisionId: "cal-blocked",
            probabilityClaimStatus: "calibrated",
        }),
        PlanValidationError,
    );

    // Explicit #739 replay past its expiry (2026-12-30T03:22:10Z) is also marked expired.
    const expiredReplay = await entry.applySelection({
        planKind: "pinned-replay",
        targetEntry: REPLAY_739,
        startUtc: REPLAY_739.default_interval.start_utc,
        endUtc: REPLAY_739.default_interval.end_utc,
        cutoffUtc: REPLAY_739.default_cutoff_utc,
        explicitReplayConfirmed: true,
        replayRef: {...PINNED_REPLAY_739},
    }, {nowUtc: "2026-12-31T00:00:00Z"});
    assert.equal(expiredReplay.ok, true);
    assert.equal(store.current().evidence_state.status, "expired");
    assert.ok(store.current().decision_cutoff.stale_reasons.includes("snapshot_expired"));

    // Late receipt (receipt_after_cutoff) excluded and leaves plan unavailable.
    const lateReceipt = await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
    }, {
        nowUtc: MOON_TARGET.default_cutoff_utc,
        receipts: [{
            source_id: "late-check",
            edition: "ed-1",
            release_utc: "2026-12-22T23:00:00Z",
            receipt_utc: "2026-12-22T23:45:00Z", // 15 min after cutoff 23:30Z
            valid_utc: "2026-12-23T01:00:00Z",
            expires_utc: "2026-12-29T18:11:12Z",
        }],
    });
    assert.equal(lateReceipt.ok, true);
    assert.equal(store.current().evidence_state.status, "unavailable");
    assert.ok(store.current().evidence_state.unavailable_reasons.includes("no_eligible_receipts"));
    assert.ok(store.current().decision_cutoff.stale_reasons.includes("receipt_after_cutoff"));

    // Unknown/missing provider fixture remains unavailable with zero silent fallback.
    const missing = await entry.applySelection({
        planKind: "upcoming",
        targetEntry: MISSING_PROVIDER,
        startUtc: MISSING_PROVIDER.default_interval.start_utc,
        endUtc: MISSING_PROVIDER.default_interval.end_utc,
        cutoffUtc: MISSING_PROVIDER.default_cutoff_utc,
    }, {nowUtc: MISSING_PROVIDER.default_cutoff_utc});
    assert.equal(missing.ok, true);
    assert.equal(store.current().event.evidence_kind, "unknown");
    assert.equal(store.current().evidence_state.status, "unavailable");
    assert.equal(store.current().replay_ref, null);
});

test("privacy invariant & Python FastAPI /avalon/observing-plan/validate revision parity", async () => {
    const capturedRequests = [];
    const {store, binding, entry, events} = createSharedStack({
        fetchFn: makeLocalValidatorFetch({capture: capturedRequests}),
    });

    await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
    }, {nowUtc: MOON_TARGET.default_cutoff_utc});

    binding.assignOrigin({origin: "device", coordinates: SYNTHETIC_GPS, accuracyM: 25, fixTimeUtc: "2026-12-22T23:29:00Z"});
    binding.assignObservingSite({origin: "map", coordinates: SYNTHETIC_MAP_PIN});

    // Neither serialized plan JSON, emitted events, nor validation payloads may contain raw coordinates.
    const serialized = binding.serializePlanJson();
    assertNoRawCoordinates(JSON.parse(serialized));
    assertNoCoordinateLeak(serialized, [SYNTHETIC_GPS, SYNTHETIC_MAP_PIN]);
    assertNoCoordinateLeak(JSON.stringify(events), [SYNTHETIC_GPS, SYNTHETIC_MAP_PIN]);
    assertNoCoordinateLeak(JSON.stringify(capturedRequests), [SYNTHETIC_GPS, SYNTHETIC_MAP_PIN]);
    assert.deepEqual(binding.getSessionCoordinates("origin"), [...SYNTHETIC_GPS]);
    assert.deepEqual(binding.getSessionCoordinates("destination"), [...SYNTHETIC_MAP_PIN]);

    // Verify byte-for-byte SHA-256 revision parity with Python /avalon/observing-plan/validate.
    const pyCode = [
        "import json, sys",
        "from fastapi import FastAPI",
        "from fastapi.testclient import TestClient",
        "from poc.map.server.avalon.routes import register",
        "app = FastAPI()",
        "register(app)",
        "client = TestClient(app)",
        "plan = json.loads(sys.argv[1])",
        "r = client.post('/avalon/observing-plan/validate', json={'plan': plan, 'now_utc': sys.argv[2]})",
        "assert r.status_code == 200, (r.status_code, r.text)",
        "body = r.json()",
        "print(json.dumps({'status': body['status'], 'revision': body['plan']['revision'], 'evidence_status': body['plan']['evidence_state']['status']}))",
    ].join("\n");

    const out = execFileSync(PY_BIN, ["-B", "-c", pyCode, serialized, MOON_TARGET.default_cutoff_utc], {
        cwd: REPO_ROOT,
        env: {...process.env, PYTHONPATH: `${REPO_ROOT}/poc/map/server:${REPO_ROOT}`},
        encoding: "utf8",
    });
    const pyResult = JSON.parse(out.trim());
    assert.equal(pyResult.status, "valid");
    assert.equal(pyResult.revision, store.current().revision);
    assert.equal(pyResult.evidence_status, store.current().evidence_state.status);
});

// Regression tests for the 3 cross-module defects uncovered during M6.1 integration testing.
test("destination change after expired #825 plan keeps expired status and as_of_utc", async () => {
    const {store, binding, entry} = createSharedStack({nowUtc: "2026-12-23T21:00:00Z"});
    await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
    }, {nowUtc: "2026-12-31T00:00:00Z"});
    assert.equal(store.current().evidence_state.status, "expired");
    assert.equal(store.current().decision_cutoff.as_of_utc, "2026-12-31T00:00:00Z");

    binding.assignObservingSite({origin: "preset", presetId: "stjohns"});
    assert.equal(store.current().evidence_state.status, "expired");
    assert.equal(store.current().decision_cutoff.as_of_utc, "2026-12-31T00:00:00Z");
    assert.ok(store.current().decision_cutoff.stale_reasons.includes("snapshot_expired"));
});

test("destination change after late-receipt #825 plan keeps unavailable status and receipt audit", async () => {
    const {store, binding, entry} = createSharedStack({nowUtc: "2026-12-23T21:00:00Z"});
    await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
    }, {
        nowUtc: MOON_TARGET.default_cutoff_utc,
        receipts: [{
            source_id: "late-check",
            edition: "ed-1",
            release_utc: "2026-12-22T23:00:00Z",
            receipt_utc: "2026-12-22T23:45:00Z",
            valid_utc: "2026-12-23T01:00:00Z",
            expires_utc: "2026-12-29T18:11:12Z",
        }],
    });
    assert.equal(store.current().evidence_state.status, "unavailable");
    assert.ok(store.current().evidence_state.unavailable_reasons.includes("no_eligible_receipts"));
    assert.equal(store.currentReceipts().length, 1);

    binding.assignObservingSite({origin: "preset", presetId: "stjohns"});
    assert.equal(store.current().evidence_state.status, "unavailable");
    assert.ok(store.current().evidence_state.unavailable_reasons.includes("no_eligible_receipts"));
    assert.ok(store.current().decision_cutoff.stale_reasons.includes("receipt_after_cutoff"));

    // Explicit target switch without receipts clears retained late receipt audit.
    await entry.applySelection({
        planKind: "tonight",
        targetEntry: MOON_TARGET,
        startUtc: MOON_TARGET.default_interval.start_utc,
        endUtc: MOON_TARGET.default_interval.end_utc,
        cutoffUtc: MOON_TARGET.default_cutoff_utc,
    }, {nowUtc: MOON_TARGET.default_cutoff_utc, receipts: null});
    assert.equal(store.currentReceipts(), null);
    assert.equal(store.current().evidence_state.status, "ready");
});

test("target change via #825 preserves bound session origin and constraints without leaking coordinates", async () => {
    const {store, binding, entry} = createSharedStack();
    binding.assignOrigin({origin: "map", coordinates: SYNTHETIC_GPS});
    binding.updatePreferences({setup_minutes: 45, return_deadline: "2026-12-24T05:00:00Z"});
    const boundOrigin = store.current().observer.origin_ref;

    await entry.applySelection({
        planKind: "upcoming",
        targetEntry: JUPITER_SIM,
        startUtc: JUPITER_SIM.default_interval.start_utc,
        endUtc: JUPITER_SIM.default_interval.end_utc,
        cutoffUtc: JUPITER_SIM.default_cutoff_utc,
    }, {nowUtc: JUPITER_SIM.default_cutoff_utc});

    assert.deepEqual(store.current().observer.origin_ref, boundOrigin);
    assert.equal(store.current().constraints.setup_minutes, 45);
    assert.equal(store.current().constraints.return_deadline_utc, null);
    assertNoRawCoordinates(store.current());
    assertNoCoordinateLeak(binding.serializePlanJson(), [SYNTHETIC_GPS]);
    assert.deepEqual(binding.getSessionCoordinates("origin"), [...SYNTHETIC_GPS]);
});
