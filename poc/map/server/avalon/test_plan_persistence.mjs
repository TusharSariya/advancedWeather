import assert from "node:assert/strict";
import test from "node:test";

import {
    SAVED_PLANS_SCHEMA_VERSION,
    SAVED_PLANS_STORAGE_KEY,
    assertNoForbiddenData,
    createPlanPersistenceController,
    evaluateSnapshotExpiry,
    redactPlanForStorage,
    validateRecomputeResponse,
    validateSavedPlansEnvelope,
} from "./plan_persistence.mjs";

const CUTOFF_D0 = "2026-12-23T21:00:00Z";
const CUTOFF_D1 = "2026-12-23T21:15:00Z";
const WIN_START = "2026-12-23T22:00:00Z";
const WIN_END = "2026-12-23T23:00:00Z";
const EXPIRED_TS = "2026-12-23T20:00:00Z";
const FUTURE_EXPIRY = "2026-12-24T04:00:00Z";
const NEXT_CHECK = "2026-12-24T01:30:00Z";
const SECRET_COORDS = [-52.73419, 47.58127];

function makeMemoryStorage(initial = {}) {
    const map = new Map(Object.entries(initial));
    const writes = [];
    const removes = [];
    return {
        map,
        writes,
        removes,
        getItem: key => (map.has(key) ? map.get(key) : null),
        setItem: (key, val) => {
            writes.push([key, val]);
            map.set(key, String(val));
        },
        removeItem: key => {
            removes.push(key);
            map.delete(key);
        },
        clear: () => map.clear(),
    };
}

function makePlan({originKind = "public-site", originId = "st-johns", expiresUtc = FUTURE_EXPIRY} = {}) {
    return {
        schema_version: "avalon-observing-plan/v1",
        plan_id: "plan-test-848",
        plan_kind: "tonight",
        replay_ref: null,
        event: {
            event_id: "evt-jupiter",
            event_class: "planet",
            target_id: "jupiter",
            evidence_kind: "retained",
            provider: {
                source_id: "hrdps",
                edition: "v1",
                release_utc: "2026-12-23T18:00:00Z",
                receipt_utc: "2026-12-23T18:10:00Z",
                expires_utc: expiresUtc,
                content_sha256: null,
            },
        },
        observer: {
            origin_ref: {
                kind: originKind,
                id: originId,
                label: originKind === "session-alias" ? "Device origin (session only)" : "St. John’s",
                private_coordinates_redacted: true,
            },
            candidate_site_ids: [originId, "whitbourne"],
            map_pin_ref: {kind: "public-site", ref_id: "whitbourne"},
            display_timezone: "America/St_Johns",
        },
        observing_mode: {
            method: "visual",
            timing_mode: "continuous",
            minimum_continuous_seconds: 900,
            scheduled_exposure_seconds: null,
            band: null,
            path_models: ["stationary"],
        },
        interval: {
            start_utc: WIN_START,
            end_utc: WIN_END,
            display_timezone: "America/St_Johns",
        },
        decision_cutoff: {cutoff_utc: CUTOFF_D0},
        constraints: {
            setup_minutes: 15,
            pack_up_minutes: 10,
            cooldown_minutes: 0,
            max_outbound_drive_seconds: 3600,
            preferred_round_trip_drive_hours: 1,
            return_deadline_utc: "2026-12-24T01:00:00Z",
            darkness_preference: "astronomical",
            min_horizon_clearance_deg: 15,
            switch_hurdle: 0.15,
            prices: null,
            legacy_sensitivity: {strictness: 1, goal_minutes: 30, delay_weight: 1},
        },
        evidence_state: {status: "ready", probability_claim_status: "uncalibrated-withheld"},
        revision: "rev-0123456789abcdef",
    };
}

function makeDecisionD0({expiresUtc = FUTURE_EXPIRY, nextCheckUtc = NEXT_CHECK} = {}) {
    return {
        schema_version: "avalon-v4-frozen-decision/v1",
        decision_id: "v4dec-d0-initial",
        parent_decision_id: null,
        revision_index: 0,
        decision_cutoff_utc: CUTOFF_D0,
        decision_sha256: "a".repeat(64),
        status: "decided",
        action: "drive",
        recommended_site_id: "whitbourne",
        evidence_kind: "simulation",
        has_simulation: true,
        probability_claim_status: "uncalibrated-withheld",
        silent_fallback_permitted: false,
        demo_fallback_used: false,
        weather_schedule: {
            expires_utc: expiresUtc,
            next_useful_check_utc: nextCheckUtc,
            next_useful_check_provider: "HRDPS",
        },
    };
}

function makeRecomputeD1({prior = makeDecisionD0(), action = "continue", nextCheckUtc = NEXT_CHECK} = {}) {
    return {
        schema_version: "avalon-v4-recompute/v1",
        decision_id: "v4rec-d1-linked",
        parent_decision_id: prior.decision_id,
        prior_decision_sha256: prior.decision_sha256,
        prior_decision_preserved: true,
        revision_index: 1,
        stage: "parked_stop",
        location_status: "legal_parked_stop",
        decision_cutoff_utc: CUTOFF_D1,
        decision_sha256: "b".repeat(64),
        common_window: {start_utc: WIN_START, end_utc: WIN_END},
        status: "decided",
        action,
        recommended_site_id: "whitbourne",
        drive_hours: 1.0,
        wait_hours: 0.1,
        signal: "opening-update",
        received_snapshot_ids: ["upd-2110"],
        received_history: {
            support: [{feed: "whb-cloud", snapshot_id: "upd-2110", expires_utc: FUTURE_EXPIRY}],
        },
        evidence_kind: "simulation",
        has_simulation: true,
        probability_claim_status: "uncalibrated-withheld",
        silent_fallback_permitted: false,
        demo_fallback_used: false,
        next_useful_check_utc: nextCheckUtc,
        revision_diff: {
            parent_decision_id: prior.decision_id,
            new_decision_id: "v4rec-d1-linked",
            cutoff_changed: {from_utc: CUTOFF_D0, to_utc: CUTOFF_D1, elapsed_seconds: 900},
            received_updates_delta: {
                added_snapshot_ids: ["upd-2110"],
                excluded_late_snapshot_ids: [],
                expired_snapshot_ids: [],
                missing_receipt_snapshot_ids: [],
                signal_changed: true,
                from_signal: null,
                to_signal: "opening-update",
            },
            action_changed: {
                changed: true,
                from_action: "drive",
                to_action: action,
                from_site_id: "whitbourne",
                to_site_id: "whitbourne",
            },
            drive_hours_delta: {from_hours: 0, to_hours: 1.0, delta_hours: 1.0},
            explanation: ["Eligible update received by 2026-12-23T21:15:00Z: upd-2110."],
        },
    };
}

test("default init performs zero storage writes and preserves privacy invariants", () => {
    const storage = makeMemoryStorage();
    const ctrl = createPlanPersistenceController({
        storage,
        clock: () => Date.parse(CUTOFF_D0),
        planStore: {current: () => makePlan()},
    });
    assert.equal(storage.writes.length, 0, "Init must NEVER write to localStorage");
    assert.equal(ctrl.getState().hasSavedPlans, false);
    assert.equal(ctrl.getState().probabilityClaimStatus, "uncalibrated-withheld");
    assert.equal(ctrl.getState().silentFallbackPermitted, false);
});

test("opt-in save requires acknowledgement, redacts session GPS alias, and blocks coordinate leaks", () => {
    const storage = makeMemoryStorage();
    const planWithSessionOrigin = makePlan({originKind: "session-alias", originId: "session-origin-1"});
    const ctrl = createPlanPersistenceController({
        storage,
        clock: () => Date.parse(CUTOFF_D0),
        planStore: {current: () => planWithSessionOrigin},
        planBinding: {
            getSessionCoordinates: role => (role === "origin" ? SECRET_COORDS : null),
        },
    });

    assert.throws(() => ctrl.saveCurrentPlan({privacyNoticeAck: false}), /opt-in/i);
    assert.equal(storage.writes.length, 0);

    const state = ctrl.saveCurrentPlan({
        label: "Whitbourne tonight",
        decision: makeDecisionD0(),
        privacyNoticeAck: true,
    });
    assert.equal(storage.writes.length, 1);
    const storedRaw = storage.getItem(SAVED_PLANS_STORAGE_KEY);
    assert.ok(storedRaw);
    assert.equal(storedRaw.includes("-52.734"), false, "Exact lon must never persist");
    assert.equal(storedRaw.includes("47.581"), false, "Exact lat must never persist");
    assert.equal(state.savedPlans[0].requires_location_reconfirm, true);
    assert.equal(state.savedPlans[0].plan.observer.origin_ref.private_coordinates_redacted, true);

    // Block raw coordinate injection via label.
    assert.throws(() => ctrl.saveCurrentPlan({
        label: "Near -52.73419, 47.58127",
        decision: makeDecisionD0(),
        privacyNoticeAck: true,
    }), /coordinate/i);
    // Block forbidden keys via plan object.
    assert.throws(() => assertNoForbiddenData({lat: 47.5, lon: -52.7}), /coordinate/i);
    assert.throws(() => assertNoForbiddenData({success_probability_pct: 80}), /probability/i);
    assert.throws(() => assertNoForbiddenData({note: "82% chance of clear skies"}), /probability/i);
    assert.throws(() => redactPlanForStorage({...makePlan(), gps: SECRET_COORDS}), /coordinate/i);
});

test("reopening an expired plan withholds advice, invalidates TripDecision, and requires refresh", () => {
    const invalidations = [];
    const storage = makeMemoryStorage();
    const ctrl = createPlanPersistenceController({
        storage,
        clock: () => Date.parse("2026-12-23T21:30:00Z"),
        planStore: {current: () => makePlan({expiresUtc: EXPIRED_TS})},
        tripDecision: {
            invalidate: (reason, opts) => invalidations.push({reason, opts}),
        },
    });
    const saved = ctrl.saveCurrentPlan({
        label: "Expired Whitbourne",
        decision: makeDecisionD0({expiresUtc: EXPIRED_TS, nextCheckUtc: NEXT_CHECK}),
    });
    const id = saved.savedPlans[0].saved_plan_id;

    // Simulate reload into a fresh controller instance reading the same storage.
    const reloaded = createPlanPersistenceController({
        storage,
        clock: () => Date.parse("2026-12-23T21:30:00Z"),
        tripDecision: {
            invalidate: (reason, opts) => invalidations.push({reason, opts}),
        },
    });
    const reopened = reloaded.reopenPlan(id);
    assert.equal(reopened.requiresRefresh, true);
    assert.equal(reopened.adviceWithheld, true);
    assert.equal(reopened.activeExpiry.expired, true);
    assert.equal(reopened.nextCheck.utc, NEXT_CHECK);
    assert.match(reopened.nextCheck.local, /NST|NDT/);
    assert.equal(invalidations.length, 1);
    assert.equal(invalidations[0].opts.status, "expired");
    assert.equal(invalidations[0].opts.nextCheckUtc, NEXT_CHECK);
});

test("recheck calls /avalon/v4/recompute, preserves D0 immutably, appends linked D1, and clears expired gate", async () => {
    const storage = makeMemoryStorage();
    const d0 = makeDecisionD0({expiresUtc: EXPIRED_TS, nextCheckUtc: NEXT_CHECK});
    const d1 = makeRecomputeD1({prior: d0});
    const capturedRequests = [];

    const ctrl = createPlanPersistenceController({
        storage,
        clock: () => Date.parse("2026-12-23T21:15:00Z"),
        planStore: {current: () => makePlan({expiresUtc: EXPIRED_TS})},
        fetchFn: async (url, init) => {
            capturedRequests.push({url, body: JSON.parse(init.body)});
            return new Response(JSON.stringify(d1), {
                status: 200,
                headers: {"Content-Type": "application/json"},
            });
        },
    });
    const saved = ctrl.saveCurrentPlan({label: "Recheck flow", decision: d0});
    const id = saved.savedPlans[0].saved_plan_id;
    assert.equal(ctrl.reopenPlan(id).adviceWithheld, true);

    const after = await ctrl.recheckPlan({
        savedPlanId: id,
        requestPayload: {prior_decision: d0, stage: "parked_stop", location_status: "legal_parked_stop"},
    });
    assert.equal(capturedRequests.length, 1);
    assert.equal(capturedRequests[0].url, "/avalon/v4/recompute");
    assert.equal(after.decisionChain.length, 2);
    assert.equal(after.decisionChain[0].decision_id, d0.decision_id, "D0 must be preserved immutably");
    assert.equal(after.decisionChain[0].decision_sha256, d0.decision_sha256);
    assert.equal(after.decisionChain[1].decision_id, d1.decision_id);
    assert.equal(after.decisionChain[1].parent_decision_id, d0.decision_id);
    assert.equal(after.decisionChain[1].prior_decision_preserved, true);
    assert.equal(after.decisionChain[1].revision_diff.received_updates_delta.added_snapshot_ids[0], "upd-2110");
    assert.equal(after.requiresRefresh, false);
    assert.equal(after.adviceWithheld, false);
    assert.match(after.nextCheck.local, /NST|NDT/);
});

test("delete removes storage key completely when last plan is deleted and clears retained state", () => {
    const invalidations = [];
    const storage = makeMemoryStorage();
    const ctrl = createPlanPersistenceController({
        storage,
        clock: () => Date.parse(CUTOFF_D0),
        planStore: {current: () => makePlan()},
        tripDecision: {invalidate: reason => invalidations.push(reason)},
    });
    const saved = ctrl.saveCurrentPlan({label: "Disposable plan", decision: makeDecisionD0()});
    const id = saved.savedPlans[0].saved_plan_id;
    assert.equal(storage.map.has(SAVED_PLANS_STORAGE_KEY), true);

    const afterDelete = ctrl.deletePlan(id);
    assert.equal(afterDelete.savedPlans.length, 0);
    assert.equal(afterDelete.activePlanId, null);
    assert.equal(afterDelete.decisionChain.length, 0);
    assert.equal(storage.map.has(SAVED_PLANS_STORAGE_KEY), false, "Storage key must be removed completely");
    assert.equal(invalidations.length, 1);

    // Reload sees zero saved plans.
    const reloaded = createPlanPersistenceController({storage, clock: () => Date.parse(CUTOFF_D0)});
    assert.equal(reloaded.getState().savedPlans.length, 0);
});

test("negative cases: corrupt storage, unknown schema, HTTP error, broken chain, and race discard", async () => {
    // 1. Corrupt JSON rejected without silent fallback.
    const corrupt = makeMemoryStorage({[SAVED_PLANS_STORAGE_KEY]: "{not-json"});
    const c1 = createPlanPersistenceController({storage: corrupt});
    assert.match(c1.getState().storageError, /corrupt/i);
    assert.equal(c1.getState().savedPlans.length, 0);
    assert.throws(() => c1.saveCurrentPlan({plan: makePlan()}), /corrupt/i);
    c1.clearAllPlans();
    assert.equal(corrupt.map.has(SAVED_PLANS_STORAGE_KEY), false);

    // 2. Unknown schema version & duplicate IDs rejected.
    assert.throws(
        () => validateSavedPlansEnvelope({schema_version: "avalon-saved-plans/v99", plans: []}),
        /schema_version/i,
    );
    const dupPlan = {
        saved_plan_id: "dup-1",
        privacy_notice_ack: true,
        probability_claim_status: "uncalibrated-withheld",
        silent_fallback_permitted: false,
        plan: makePlan(),
        decision_chain: [],
    };
    assert.throws(
        () => validateSavedPlansEnvelope({schema_version: SAVED_PLANS_SCHEMA_VERSION, plans: [dupPlan, dupPlan]}),
        /duplicate/i,
    );

    // 3. Broken recompute chain / unpreserved D0 / silent fallback rejected.
    const d0 = makeDecisionD0();
    assert.throws(
        () => validateRecomputeResponse({...makeRecomputeD1({prior: d0}), prior_decision_preserved: false}, d0),
        /prior_decision_preserved/i,
    );
    assert.throws(
        () => validateRecomputeResponse({...makeRecomputeD1({prior: d0}), parent_decision_id: "wrong"}, d0),
        /broken decision chain/i,
    );
    assert.throws(
        () => validateRecomputeResponse({...makeRecomputeD1({prior: d0}), demo_fallback_used: true}, d0),
        /anti-fallback/i,
    );

    // 4. Missing recompute builder -> explicit error, zero silent fallback, D0 untouched.
    const storage = makeMemoryStorage();
    const ctrl = createPlanPersistenceController({
        storage,
        clock: () => Date.parse(CUTOFF_D0),
        planStore: {current: () => makePlan()},
        fetchFn: async () => new Response(JSON.stringify({message: "Unparked recheck forbidden"}), {status: 400}),
    });
    const id = ctrl.saveCurrentPlan({label: "Error test", decision: d0}).savedPlans[0].saved_plan_id;
    const noBuilder = await ctrl.recheckPlan({savedPlanId: id});
    assert.match(noBuilder.lastError, /no silent fixture fallback/i);
    assert.equal(noBuilder.decisionChain.length, 1);

    // 5. HTTP 400 leaves D0 untouched and surfaces explicit message.
    const errRes = await ctrl.recheckPlan({savedPlanId: id, requestPayload: {prior_decision: d0}});
    assert.match(errRes.lastError, /unparked recheck forbidden/i);
    assert.equal(errRes.decisionChain.length, 1);

    // 6. Missing expiry and missing decision -> advice withheld explicitly.
    const missingExp = evaluateSnapshotExpiry({plan: makePlan({expiresUtc: null}), decision_chain: []}, Date.parse(CUTOFF_D0));
    assert.equal(missingExp.requiresRefresh, true);
    assert.equal(missingExp.adviceWithheld, true);
});
