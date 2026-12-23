import assert from "node:assert/strict";
import test from "node:test";

import {
    PLAN_SCHEMA_VERSION,
    buildObservingPlan,
    validateObservingPlan,
} from "./observing_plan.mjs";
import {
    NEGATIVE_REPLAY_CUTOFF_UTC,
    PINNED_REPLAY_739,
    PLAN_CATEGORIES,
    TARGET_CATALOGUE,
    buildRawPlanFromEntry,
    createPlanController,
    filterTargets,
} from "./plan_entry.mjs";

function byId(id) {
    const entry = TARGET_CATALOGUE.find(item => item.id === id);
    assert.ok(entry, `Missing catalogue target ${id}`);
    return entry;
}

function deferred() {
    let resolve, reject;
    const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
    return {promise, resolve, reject};
}

function jsonResponse(payload, status = 200) {
    return {
        ok: status >= 200 && status < 300,
        status,
        async json() { return payload; },
    };
}

function makeFakeValidateFetch(handler = null) {
    const calls = [];
    const fetchFn = async (url, init = {}) => {
        const body = JSON.parse(init.body);
        const entry = {
            url,
            body,
            signal: init.signal,
            aborted: Boolean(init.signal?.aborted),
        };
        if (init.signal) {
            init.signal.addEventListener("abort", () => { entry.aborted = true; }, {once: true});
        }
        calls.push(entry);
        if (handler) return handler(entry, calls.length - 1);
        const plan = buildObservingPlan(body.plan, {
            nowUtc: body.now_utc ?? null,
            receipts: body.receipts ?? null,
        });
        return jsonResponse({status: "valid", plan, receipt_audit: null});
    };
    return {fetchFn, calls};
}

function baseSelection(entry, overrides = {}) {
    return {
        planKind: entry.supported_plan_kinds[0],
        targetEntry: entry,
        startUtc: entry.default_interval.start_utc,
        endUtc: entry.default_interval.end_utc,
        cutoffUtc: entry.default_cutoff_utc,
        method: "visual",
        timingMode: "continuous",
        minimumContinuousSeconds: 600,
        scheduledExposureSeconds: null,
        originSiteId: "st-johns",
        explicitReplayConfirmed: false,
        replayRef: null,
        ...overrides,
    };
}

test("search and category filters cover all required observing categories without leaking pinned replay", () => {
    const ids = new Set(PLAN_CATEGORIES.map(c => c.id));
    for (const required of ["all", "planet", "moon-dark-sky", "eclipse", "radiant", "field", "brief", "aurora"]) {
        assert.ok(ids.has(required), `Missing category ${required}`);
    }

    // Upcoming/tonight/custom must never expose pinned #739 replay silently.
    for (const kind of ["upcoming", "tonight", "custom"]) {
        const hits = filterTargets({planKind: kind});
        assert.ok(hits.every(h => h.id !== "jupiter-replay-739"), `Replay leaked into ${kind}`);
    }

    // Explicit pinned-replay filter surfaces only #739 replay record.
    const replayHits = filterTargets({planKind: "pinned-replay"});
    assert.deepEqual(replayHits.map(h => h.id), ["jupiter-replay-739"]);

    // Category + search narrowing.
    assert.deepEqual(
        filterTargets({category: "planet", planKind: "upcoming"}).map(h => h.id),
        ["jupiter-jan-2027"],
    );
    assert.ok(filterTargets({query: "eclipse", category: "eclipse"}).length === 2);
    assert.ok(filterTargets({query: "aurora", category: "aurora"}).length === 1);
    assert.ok(filterTargets({query: "comet", category: "brief"}).length === 1);
    assert.ok(filterTargets({query: "occultation", category: "brief"}).length === 1);
    assert.ok(filterTargets({query: "pass", category: "brief"}).length === 1);
    assert.ok(filterTargets({query: "radiant", category: "radiant"}).length === 1);
    assert.ok(filterTargets({query: "moon", category: "moon-dark-sky"}).length === 1);
});

test("buildRawPlanFromEntry emits valid avalon-observing-plan/v1 across upcoming, tonight, custom, and explicit replay", () => {
    // Upcoming Jupiter reference (explicitly stale due to missing expiry, never silently ready).
    const jupRaw = buildRawPlanFromEntry(baseSelection(byId("jupiter-jan-2027"), {
        planKind: "upcoming",
        method: "telescope",
    }));
    const jupPlan = buildObservingPlan(jupRaw, {nowUtc: "2027-01-10T00:00:00Z"});
    assert.equal(jupPlan.schema_version, PLAN_SCHEMA_VERSION);
    assert.equal(jupPlan.plan_kind, "upcoming");
    assert.equal(jupPlan.observing_mode.method, "telescope");
    assert.equal(jupPlan.replay_ref, null);
    assert.equal(jupPlan.evidence_state.status, "stale");
    assert.ok(jupPlan.decision_cutoff.stale_reasons.includes("missing_expires"));
    assert.equal(jupPlan.evidence_state.probability_claim_status, "uncalibrated-withheld");
    validateObservingPlan(jupPlan);

    // Tonight Moon dark-sky retained reference (ready within expiry).
    const moonRaw = buildRawPlanFromEntry(baseSelection(byId("moon-dark-sky-dec-2026"), {
        planKind: "tonight",
        method: "camera",
        timingMode: "scheduled",
        scheduledExposureSeconds: 120,
    }));
    const moonPlan = buildObservingPlan(moonRaw, {nowUtc: "2026-12-22T23:30:00Z"});
    assert.equal(moonPlan.plan_kind, "tonight");
    assert.equal(moonPlan.observing_mode.method, "camera");
    assert.equal(moonPlan.observing_mode.timing_mode, "scheduled");
    assert.equal(moonPlan.observing_mode.scheduled_exposure_seconds, 120);
    assert.equal(moonPlan.evidence_state.status, "ready");
    assert.equal(moonPlan.evidence_state.silent_fallback_permitted, false);

    // Custom target ID without provider backing stays unknown / unavailable.
    const customRaw = buildRawPlanFromEntry({
        planKind: "custom",
        targetEntry: null,
        customTargetId: "NGC 7000",
        startUtc: "2026-12-23T23:30:00-03:30",
        endUtc: "2026-12-24T01:30:00-03:30",
        cutoffUtc: NEGATIVE_REPLAY_CUTOFF_UTC,
        method: "camera",
    });
    const customPlan = buildObservingPlan(customRaw, {nowUtc: NEGATIVE_REPLAY_CUTOFF_UTC});
    assert.equal(customPlan.event.target_id, "ngc-7000");
    assert.equal(customPlan.event.evidence_kind, "unknown");
    assert.equal(customPlan.interval.crosses_local_midnight, true);
    assert.equal(customPlan.evidence_state.status, "unavailable");
    assert.equal(customPlan.replay_ref, null);

    // Explicit #739 pinned replay succeeds ONLY with explicitReplayConfirmed=true.
    assert.throws(
        () => buildRawPlanFromEntry(baseSelection(byId("jupiter-replay-739"), {
            planKind: "pinned-replay",
            explicitReplayConfirmed: false,
            replayRef: PINNED_REPLAY_739,
        })),
        {code: "implicit_replay_forbidden"},
    );
    assert.throws(
        () => buildRawPlanFromEntry(baseSelection(byId("jupiter-replay-739"), {
            planKind: "upcoming",
            explicitReplayConfirmed: true,
        })),
        {code: "replay_target_requires_opt_in"},
    );

    const replayRaw = buildRawPlanFromEntry(baseSelection(byId("jupiter-replay-739"), {
        planKind: "pinned-replay",
        explicitReplayConfirmed: true,
        replayRef: PINNED_REPLAY_739,
    }));
    const replayPlan = buildObservingPlan(replayRaw, {nowUtc: NEGATIVE_REPLAY_CUTOFF_UTC});
    assert.equal(replayPlan.plan_kind, "pinned-replay");
    assert.equal(replayPlan.replay_ref.issue, 739);
    assert.equal(replayPlan.replay_ref.explicit_selection, true);
    assert.equal(replayPlan.evidence_state.status, "ready");
    assert.equal(replayPlan.evidence_state.silent_fallback_permitted, false);
    assert.equal(replayPlan.evidence_state.probability_claim_status, "uncalibrated-withheld");
});

test("rejects ambiguous DST fall-back and nonexistent spring-forward times explicitly", async () => {
    const {fetchFn, calls} = makeFakeValidateFetch();
    const ctrl = createPlanController({fetchFn});

    const amb = await ctrl.applySelection(baseSelection(byId("moon-dark-sky-dec-2026"), {
        startUtc: "2026-11-01T01:30:00",
        endUtc: "2026-11-01T03:00:00Z",
        cutoffUtc: "2026-11-01T00:00:00Z",
    }));
    assert.equal(amb.ok, false);
    assert.equal(amb.error.code, "ambiguous_dst_instant");
    assert.equal(calls.length, 0);

    const gap = await ctrl.applySelection(baseSelection(byId("moon-dark-sky-dec-2026"), {
        startUtc: "2026-03-08T02:30:00",
        endUtc: "2026-03-08T08:00:00Z",
        cutoffUtc: "2026-03-08T00:00:00Z",
    }));
    assert.equal(gap.ok, false);
    assert.equal(gap.error.code, "nonexistent_dst_instant");
    assert.equal(calls.length, 0);
});

test("CRITICAL: out-of-order response race cancels and discards target A even when A resolves AFTER B", async () => {
    const gateA = deferred();
    const gateB = deferred();
    const eventTarget = new EventTarget();
    const invalidatedEvents = [];
    eventTarget.addEventListener("avalon:planinvalidated", e => invalidatedEvents.push(e.detail));

    // Deliberately ignore AbortSignal when returning responses so we prove the
    // monotonic request sequence + revision guard STILL discards target A.
    const {fetchFn, calls} = makeFakeValidateFetch(async (entry, index) => {
        const plan = buildObservingPlan(entry.body.plan, {nowUtc: entry.body.now_utc});
        if (index === 0) {
            await gateA.promise;
            return jsonResponse({status: "valid", plan, receipt_audit: null});
        }
        await gateB.promise;
        return jsonResponse({status: "valid", plan, receipt_audit: null});
    });

    const ctrl = createPlanController({fetchFn, eventTarget});

    // Start target A (Moon dark-sky retained, ready).
    const promiseA = ctrl.applySelection(baseSelection(byId("moon-dark-sky-dec-2026"), {
        planKind: "tonight",
    }));
    assert.equal(calls.length, 1);
    assert.equal(calls[0].aborted, false);
    assert.equal(ctrl.getState().plan.event.target_id, "moon");

    // Immediately select target B (explicit #739 replay, Jupiter, ready) while A is in flight.
    const promiseB = ctrl.applySelection(baseSelection(byId("jupiter-replay-739"), {
        planKind: "pinned-replay",
        explicitReplayConfirmed: true,
        replayRef: PINNED_REPLAY_739,
    }));
    assert.equal(calls.length, 2);
    // AbortController MUST have cancelled target A's request immediately.
    assert.equal(calls[0].aborted, true);
    assert.equal(calls[1].aborted, false);
    assert.equal(ctrl.getState().cancelledCount, 1);
    assert.equal(ctrl.getState().plan.event.target_id, "jupiter");
    const revB = ctrl.getState().revision;

    // Resolve target B FIRST.
    gateB.resolve();
    const resB = await promiseB;
    assert.equal(resB.ok, true);
    assert.equal(resB.ignored, false);
    assert.equal(ctrl.getState().status, "validated");
    assert.equal(ctrl.getState().plan.event.target_id, "jupiter");

    // Bind fresh decisions on Map, Compare, and Trip for target B.
    for (const view of ["map", "compare", "trip"]) {
        ctrl.bindViewDecision(view, {revision: revB, decisionId: `${view}-b`, payload: {target: "jupiter"}});
        assert.equal(ctrl.getState().decisions[view].decision_id, `${view}-b`);
    }

    // Now resolve target A LAST (even though its transport ignored AbortSignal!).
    gateA.resolve();
    const resA = await promiseA;
    assert.equal(resA.ok, false);
    assert.equal(resA.ignored, true);
    assert.equal(resA.reason, "superseded_response");

    // Target B's plan, revision, status, and all three view decisions MUST remain intact!
    const finalState = ctrl.getState();
    assert.equal(finalState.status, "validated");
    assert.equal(finalState.revision, revB);
    assert.equal(finalState.plan.event.target_id, "jupiter");
    assert.equal(finalState.ignoredCount, 1);
    assert.equal(finalState.lastIgnored.target_id, "moon");
    for (const view of ["map", "compare", "trip"]) {
        assert.equal(finalState.decisions[view].decision_id, `${view}-b`);
        assert.equal(finalState.views[view].status, "fresh");
    }
    assert.equal(invalidatedEvents.length, 2);
});

test("changing target or time invalidates previously bound Map, Compare, and Trip decisions", async () => {
    const {fetchFn} = makeFakeValidateFetch();
    const ctrl = createPlanController({fetchFn});

    const p1 = await ctrl.applySelection(baseSelection(byId("moon-dark-sky-dec-2026"), {
        planKind: "tonight",
    }));
    assert.equal(p1.ok, true);
    const rev1 = p1.plan.revision;
    for (const view of ["map", "compare", "trip"]) {
        ctrl.bindViewDecision(view, {revision: rev1, decisionId: `${view}-1`, payload: {ok: true}});
        assert.equal(ctrl.getState().views[view].status, "fresh");
    }

    // Changing only time (interval end) MUST invalidate Map, Compare, and Trip immediately.
    const p2 = await ctrl.applySelection(baseSelection(byId("moon-dark-sky-dec-2026"), {
        planKind: "tonight",
        endUtc: "2026-12-23T02:30:00Z",
    }));
    assert.equal(p2.ok, true);
    assert.notEqual(p2.plan.revision, rev1);
    for (const view of ["map", "compare", "trip"]) {
        assert.equal(ctrl.getState().decisions[view], null);
        const check = ctrl.checkViewBinding(view, {decisionRevision: rev1, decisionId: `${view}-1`});
        assert.equal(check.valid, false);
        assert.equal(check.reason, "stale_revision");
    }
});

test("missing, stale, expired, and transport-error cases stay unavailable with zero silent fallback", async () => {
    const {fetchFn} = makeFakeValidateFetch();
    const ctrl = createPlanController({fetchFn});

    // 1. Missing provider input at St. John's/Whitbourne negative replay cutoff (2026-12-23T21:00:00Z).
    const miss = await ctrl.applySelection(baseSelection(byId("missing-provider-check"), {
        planKind: "upcoming",
        cutoffUtc: NEGATIVE_REPLAY_CUTOFF_UTC,
    }), {nowUtc: NEGATIVE_REPLAY_CUTOFF_UTC});
    assert.equal(miss.ok, true);
    assert.equal(ctrl.getState().status, "unavailable");
    assert.equal(ctrl.getState().plan.replay_ref, null);
    assert.equal(ctrl.getState().silentFallbackPermitted, false);
    assert.equal(ctrl.getState().probabilityClaimStatus, "uncalibrated-withheld");
    for (const view of ["map", "compare", "trip"]) {
        assert.equal(ctrl.getState().views[view].status, "unavailable");
        assert.equal(ctrl.getState().decisions[view], null);
    }

    // 2. Stale (missing_expires) upcoming Jupiter reference.
    const jup = await ctrl.applySelection(baseSelection(byId("jupiter-jan-2027"), {
        planKind: "upcoming",
    }));
    assert.equal(jup.ok, true);
    assert.equal(ctrl.getState().status, "stale");
    assert.equal(ctrl.getState().plan.event.evidence_kind, "simulation");
    for (const view of ["map", "compare", "trip"]) {
        assert.equal(ctrl.getState().views[view].status, "unavailable");
        assert.equal(ctrl.getState().views[view].reason, "missing_expires");
    }

    // 3. Expired snapshot check (after 2026-12-29T18:11:12Z).
    const exp = await ctrl.applySelection(baseSelection(byId("moon-dark-sky-dec-2026"), {
        planKind: "tonight",
    }), {nowUtc: "2026-12-31T00:00:00Z"});
    assert.equal(exp.ok, true);
    assert.equal(ctrl.getState().status, "expired");
    for (const view of ["map", "compare", "trip"]) {
        assert.equal(ctrl.getState().views[view].status, "unavailable");
        assert.equal(ctrl.getState().views[view].reason, "snapshot_expired");
    }

    // 4. Late receipt excluded by cutoff at 2026-12-23T21:00:00Z.
    const late = await ctrl.applySelection(baseSelection(byId("moon-dark-sky-dec-2026"), {
        planKind: "tonight",
        cutoffUtc: NEGATIVE_REPLAY_CUTOFF_UTC,
        startUtc: "2026-12-23T21:00:00Z",
        endUtc: "2026-12-23T23:00:00Z",
    }), {
        nowUtc: NEGATIVE_REPLAY_CUTOFF_UTC,
        receipts: [{
            source_id: "weathernext-3",
            edition: "late-rev",
            release_utc: "2026-12-23T20:00:00Z",
            receipt_utc: "2026-12-23T21:15:00Z",
            valid_utc: "2026-12-23T22:00:00Z",
            expires_utc: "2026-12-30T03:22:10Z",
        }],
    });
    assert.equal(late.ok, true);
    assert.equal(ctrl.getState().status, "unavailable");
    assert.equal(ctrl.getState().lastReceiptAudit, null); // default fake returns null; verify plan state
    assert.ok(ctrl.getState().plan.evidence_state.unavailable_reasons.includes("no_eligible_receipts"));

    // 5. Network failure yields unavailable with zero fallback to #739 replay.
    const offlineCtrl = createPlanController({
        fetchFn: async () => { throw new TypeError("offline"); },
    });
    const fail = await offlineCtrl.applySelection(baseSelection(byId("moon-dark-sky-dec-2026"), {
        planKind: "tonight",
    }));
    assert.equal(fail.ok, false);
    assert.equal(fail.unavailable, true);
    assert.equal(offlineCtrl.getState().status, "unavailable");
    assert.equal(offlineCtrl.getState().plan.replay_ref, null);
    for (const view of ["map", "compare", "trip"]) {
        assert.equal(offlineCtrl.getState().views[view].status, "unavailable");
        assert.equal(offlineCtrl.getState().views[view].reason, "validation_transport_unavailable");
    }
});
