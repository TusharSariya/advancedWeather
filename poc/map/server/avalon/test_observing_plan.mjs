import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {existsSync} from "node:fs";
import path from "node:path";
import test from "node:test";
import {fileURLToPath} from "node:url";

import {
    DISPLAY_TIMEZONE,
    PLAN_SCHEMA_VERSION,
    buildObservingPlan,
    checkDecisionBinding,
    computePlanRevision,
    createObservingPlanStore,
    evaluateReceipts,
    fromV4Settings,
    parseLocalWallTime,
    parseRfc3339Instant,
    toStJohnsDisplay,
    toV4Settings,
    validateObservingPlan,
} from "./observing_plan.mjs";
import {defaultV4Settings} from "./v4_settings.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, "../../../..");
const VENV_PYTHON = "/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python";

function basePlan(overrides = {}) {
    return {
        schema_version: PLAN_SCHEMA_VERSION,
        plan_id: "avalon-test-plan-01",
        plan_kind: "tonight",
        replay_ref: null,
        event: {
            event_id: "jupiter-opposition-watch",
            event_class: "planet",
            target_id: "jupiter",
            evidence_kind: "retained",
            provider: {
                source_id: "weathernext-3",
                edition: "wn3-rev-synthetic-01",
                release_utc: "2026-12-23T02:00:00Z",
                receipt_utc: "2026-12-23T03:36:28.113539Z",
                expires_utc: "2026-12-30T03:22:10Z",
                content_sha256: "a".repeat(64),
            },
        },
        observer: {
            origin_ref: {
                kind: "public-site",
                id: "st-johns",
                label: "St. John's",
                private_coordinates_redacted: true,
            },
            candidate_site_ids: ["st-johns", "whitbourne"],
            map_pin_ref: {kind: "public-site", ref_id: "whitbourne"},
            display_timezone: DISPLAY_TIMEZONE,
        },
        observing_mode: {
            method: "visual",
            timing_mode: "continuous",
            minimum_continuous_seconds: 600,
            scheduled_exposure_seconds: null,
            band: "visible",
            path_models: ["stationary", "advected", "advected-wide", "strips"],
        },
        interval: {
            start_utc: "2026-12-23T21:00:00Z",
            end_utc: "2026-12-23T23:00:00Z",
            display_timezone: DISPLAY_TIMEZONE,
        },
        decision_cutoff: {
            cutoff_utc: "2026-12-23T21:00:00Z",
        },
        constraints: {
            setup_minutes: 15,
            pack_up_minutes: 10,
            cooldown_minutes: 0,
            max_outbound_drive_seconds: 3600,
            preferred_round_trip_drive_hours: 1,
            return_deadline_utc: "2026-12-24T04:30:00Z",
            darkness_preference: "astronomical",
            min_horizon_clearance_deg: 15,
            switch_hurdle: 0.15,
            prices: {drive: 0.08, excess: 0, wait: 0, regret: 0},
            legacy_sensitivity: {strictness: 1, goal_minutes: 20, delay_weight: 0},
        },
        ...overrides,
    };
}

test("round-trips Newfoundland midnight crossing cleanly", () => {
    const raw = basePlan({
        plan_id: "nl-midnight-crossing-01",
        interval: {
            start_utc: "2026-12-23T23:30:00-03:30",
            end_utc: "2026-12-24T01:30:00-03:30",
            display_timezone: DISPLAY_TIMEZONE,
        },
        constraints: {
            ...basePlan().constraints,
            return_deadline_utc: "2026-12-24T06:30:00Z",
        },
    });
    const plan = buildObservingPlan(raw, {nowUtc: "2026-12-23T21:00:00Z"});
    assert.equal(plan.interval.start_utc, "2026-12-24T03:00:00Z");
    assert.equal(plan.interval.end_utc, "2026-12-24T05:00:00Z");
    assert.equal(plan.interval.start_local.local_date, "2026-12-23");
    assert.equal(plan.interval.end_local.local_date, "2026-12-24");
    assert.equal(plan.interval.start_local.offset, "-03:30");
    assert.equal(plan.interval.crosses_local_midnight, true);
    assert.equal(plan.interval.duration_seconds, 7200);
    assert.equal(
        parseRfc3339Instant(plan.interval.start_local.iso),
        parseRfc3339Instant("2026-12-24T03:00:00Z"),
    );
    const verified = validateObservingPlan(JSON.parse(JSON.stringify(plan)));
    assert.equal(verified.revision, plan.revision);
});

test("rejects ambiguous DST fall-back and nonexistent spring-forward wall times", () => {
    const first = parseLocalWallTime("2026-11-01T01:30:00-02:30");
    const second = parseLocalWallTime("2026-11-01T01:30:00-03:30");
    assert.equal(second - first, 3_600_000_000n);
    const d0 = toStJohnsDisplay("2026-11-01T04:00:00Z");
    const d1 = toStJohnsDisplay("2026-11-01T05:00:00Z");
    assert.equal(d0.fold, 0);
    assert.equal(d0.offset, "-02:30");
    assert.equal(d1.fold, 1);
    assert.equal(d1.offset, "-03:30");

    assert.throws(() => parseLocalWallTime("2026-11-01T01:30:00"), {code: "ambiguous_dst_instant"});
    assert.throws(() => parseLocalWallTime("2026-03-08T02:30:00"), {code: "nonexistent_dst_instant"});
    assert.throws(() => parseLocalWallTime("2026-11-01T01:30:00-03:00"), {code: "dst_offset_mismatch"});

    const bad = basePlan();
    bad.interval.start_utc = "2026-11-01T01:30:00";
    bad.interval.end_utc = "2026-11-01T03:00:00Z";
    bad.decision_cutoff.cutoff_utc = "2026-11-01T00:00:00Z";
    assert.throws(() => buildObservingPlan(bad), {code: "ambiguous_dst_instant"});
});

test("excludes late receipts and marks missing, stale, or expired inputs unavailable", () => {
    const cutoff = "2026-12-23T21:00:00Z";
    const receipts = [
        {
            source_id: "weathernext-3",
            edition: "ok-rev",
            release_utc: "2026-12-23T02:00:00Z",
            receipt_utc: "2026-12-23T03:36:28.113539Z",
            valid_utc: "2026-12-23T22:00:00Z",
            expires_utc: "2026-12-30T03:22:10Z",
        },
        {
            source_id: "weathernext-3",
            edition: "late-rev",
            release_utc: "2026-12-23T20:00:00Z",
            receipt_utc: "2026-12-23T21:05:00Z",
            valid_utc: "2026-12-23T22:00:00Z",
            expires_utc: "2026-12-30T03:22:10Z",
        },
    ];
    const audit = evaluateReceipts(receipts, cutoff, cutoff);
    assert.deepEqual(audit.accepted.map(r => r.edition), ["ok-rev"]);
    assert.deepEqual(audit.excluded.map(r => r.reason), ["receipt_after_cutoff"]);

    const missing = basePlan();
    missing.event.evidence_kind = "unknown";
    missing.event.provider.receipt_utc = null;
    missing.event.provider.edition = null;
    const pMissing = buildObservingPlan(missing, {nowUtc: cutoff});
    assert.equal(pMissing.evidence_state.status, "unavailable");
    assert.equal(pMissing.evidence_state.silent_fallback_permitted, false);
    assert.equal(pMissing.evidence_state.views.trip.status, "unavailable");

    const pExpired = buildObservingPlan(basePlan(), {nowUtc: "2026-12-31T00:00:00Z"});
    assert.equal(pExpired.evidence_state.status, "expired");
    assert.equal(pExpired.decision_cutoff.freshness_status, "expired");
});

test("invalidates Map, Compare, and Trip on target or time changes", () => {
    const store = createObservingPlanStore();
    const events = [];
    store.subscribe((plan, changed) => events.push({revision: plan.revision, changed}));
    const p1 = store.update(basePlan(), {nowUtc: "2026-12-23T21:00:00Z"});
    for (const view of ["map", "compare", "trip"]) {
        store.bindDecision(view, {revision: p1.revision, decisionId: `${view}-1`, payload: {ok: true}});
        assert.equal(store.getViewDecision(view).decision_id, `${view}-1`);
    }

    const changedTarget = basePlan();
    changedTarget.event.target_id = "saturn";
    const p2 = store.update(changedTarget, {nowUtc: "2026-12-23T21:00:00Z"});
    assert.notEqual(p2.revision, p1.revision);
    for (const view of ["map", "compare", "trip"]) {
        assert.equal(store.getViewDecision(view), null);
        assert.equal(p2.evidence_state.views[view].status, "invalidated");
        assert.deepEqual(p2.evidence_state.views[view].changed_fields, ["event"]);
        const check = checkDecisionBinding(p2, {view, decisionRevision: p1.revision, decisionId: `${view}-1`});
        assert.equal(check.valid, false);
        assert.equal(check.reason, "stale_revision");
    }
    assert.deepEqual(events.at(-1).changed, ["event"]);
});

test("rejects implicit replay, private coordinates, bad version, and silent fallback", () => {
    const implicitReplay = basePlan({
        plan_kind: "pinned-replay",
        replay_ref: {
            issue: 739,
            pin_id: "wn3-360",
            source_receipt_utc: "2026-12-23T03:36:28.113539Z",
            expires_utc: "2026-12-30T03:22:10Z",
            explicit_selection: false,
        },
    });
    assert.throws(() => buildObservingPlan(implicitReplay), {code: "implicit_replay_forbidden"});

    const leakedCoord = basePlan();
    leakedCoord.observer.origin_ref.latitude = 47.56;
    assert.throws(() => buildObservingPlan(leakedCoord), {code: "private_coordinates_forbidden"});

    assert.throws(
        () => buildObservingPlan(basePlan({schema_version: "avalon-observing-plan/v2"})),
        {code: "unsupported_schema_version"},
    );

    const fallback = basePlan({evidence_state: {silent_fallback_permitted: true}});
    assert.throws(() => buildObservingPlan(fallback), {code: "silent_fallback_forbidden"});
});

test("bridges M5 v4 settings cleanly", () => {
    const settings = defaultV4Settings();
    const base = basePlan();
    const plan = fromV4Settings(settings, {
        planId: "bridge-01",
        planKind: "tonight",
        event: base.event,
        observer: base.observer,
        interval: base.interval,
        decisionCutoffUtc: base.decision_cutoff.cutoff_utc,
        returnDeadlineUtc: base.constraints.return_deadline_utc,
        nowUtc: "2026-12-23T21:00:00Z",
    });
    assert.deepEqual(toV4Settings(plan), settings);
    assert.equal(plan.revision, computePlanRevision(plan));
});

test("revision SHA-256 hash matches Python implementation byte-for-byte", () => {
    const pyBin = existsSync(VENV_PYTHON) ? VENV_PYTHON : "python3";
    const raw = basePlan({
        plan_id: "parity-check-01",
        interval: {
            start_utc: "2026-12-23T23:30:00-03:30",
            end_utc: "2026-12-24T01:30:00-03:30",
            display_timezone: DISPLAY_TIMEZONE,
        },
    });
    const jsPlan = buildObservingPlan(raw, {nowUtc: "2026-12-23T21:00:00Z"});
    const pyOut = execFileSync(
        pyBin,
        [
            "-B", "-c",
            "import json, sys; from poc.map.server.avalon.observing_plan import build_observing_plan; " +
            "raw = json.loads(sys.stdin.read()); " +
            "p = build_observing_plan(raw, now_utc='2026-12-23T21:00:00Z'); " +
            "print(json.dumps({'revision': p['revision'], 'start_local': p['interval']['start_local'], 'end_local': p['interval']['end_local']}))",
        ],
        {
            cwd: REPO_ROOT,
            env: {...process.env, PYTHONPATH: `${REPO_ROOT}/poc/map/server:${REPO_ROOT}`},
            input: JSON.stringify(raw),
            encoding: "utf8",
        },
    );
    const pyResult = JSON.parse(pyOut);
    assert.equal(jsPlan.revision, pyResult.revision);
    assert.deepEqual(jsPlan.interval.start_local, pyResult.start_local);
    assert.deepEqual(jsPlan.interval.end_local, pyResult.end_local);
});
