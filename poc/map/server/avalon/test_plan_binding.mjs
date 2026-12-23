import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {existsSync, readFileSync} from "node:fs";
import path from "node:path";
import test from "node:test";
import {fileURLToPath} from "node:url";

import {DISPLAY_TIMEZONE, PLAN_SCHEMA_VERSION} from "./observing_plan.mjs";
import {
    DEFAULT_REPLAY_CUTOFF_UTC,
    assertNoCoordinateLeak,
    assertNoRawCoordinates,
    createPlanBindingController,
    defaultObservingPlanInput,
    fromPlanSiteId,
    mountPlanBinding,
    toPlanSiteId,
} from "./plan_binding.mjs";
import {defaultV4Settings} from "./v4_settings.mjs";

const CUTOFF = "2026-12-23T21:00:00Z";
const SECRET_GPS = [-52.719876, 47.564321];
const SECRET_SITE = [-53.487654, 47.419876];

function eligiblePlanInput(overrides = {}) {
    const base = defaultObservingPlanInput({cutoffUtc: CUTOFF});
    return {
        ...base,
        event: {
            event_id: "jupiter-replay-eligible",
            event_class: "planet",
            target_id: "jupiter",
            evidence_kind: "retained",
            provider: {
                source_id: "weathernext-3",
                edition: "wn3-rev-synthetic-01",
                release_utc: "2026-12-23T02:00:00Z",
                receipt_utc: "2026-12-23T03:36:28.113539Z",
                expires_utc: "2026-12-30T03:22:10Z",
                content_sha256: "b".repeat(64),
            },
        },
        ...overrides,
    };
}

function bindAllViews(controller, tag) {
    const rev = controller.getRevision();
    for (const view of ["map", "compare", "trip"]) {
        controller.recordViewScore(view, {
            revision: rev,
            decisionId: `${view}-${tag}`,
            payload: {view, tag},
            probabilityClaimStatus: "uncalibrated-withheld",
        });
        assert.equal(controller.getViewScore(view)?.decision_id, `${view}-${tag}`);
    }
    return rev;
}

function assertAllViewsCleared(controller, expectedField = null) {
    const states = controller.getViewStates();
    for (const view of ["map", "compare", "trip"]) {
        assert.equal(controller.getViewScore(view), null, `${view} score should be cleared`);
        assert.equal(states[view].status, "invalidated", `${view} status should be invalidated`);
        if (expectedField) {
            assert.ok(
                states[view].changed_fields.includes(expectedField),
                `${view} changed_fields should include ${expectedField}, got ${JSON.stringify(states[view].changed_fields)}`,
            );
        }
    }
}

test("default session plan is explicitly unavailable with no silent fixture fallback", () => {
    const controller = createPlanBindingController({nowUtc: DEFAULT_REPLAY_CUTOFF_UTC});
    const plan = controller.getPlan();
    assert.equal(plan.schema_version, PLAN_SCHEMA_VERSION);
    assert.equal(plan.plan_kind, "tonight");
    assert.equal(plan.replay_ref, null);
    assert.equal(plan.event.evidence_kind, "unknown");
    assert.equal(plan.evidence_state.status, "unavailable");
    assert.equal(plan.evidence_state.silent_fallback_permitted, false);
    assert.equal(plan.evidence_state.probability_claim_status, "uncalibrated-withheld");
    assert.equal(plan.interval.display_timezone, DISPLAY_TIMEZONE);
    assert.equal(plan.observer.origin_ref.id, "st-johns");
    assert.equal(plan.observer.map_pin_ref.ref_id, "whitbourne");

    // Binding a score against unavailable evidence must be rejected (no silent fallback).
    assert.throws(
        () => controller.recordViewScore("trip", {
            revision: plan.revision,
            decisionId: "trip-unavailable-1",
            payload: {ok: false},
        }),
        {code: "unavailable"},
    );
    controller.destroy();
});

test("preset ID mapping is strict and rejects unknown IDs", () => {
    assert.equal(toPlanSiteId("stjohns"), "st-johns");
    assert.equal(toPlanSiteId("st-johns"), "st-johns");
    assert.equal(toPlanSiteId("whitbourne"), "whitbourne");
    assert.equal(toPlanSiteId("unknown-town"), null);
    assert.equal(fromPlanSiteId("st-johns"), "stjohns");
    assert.equal(fromPlanSiteId("whitbourne"), "whitbourne");
    assert.equal(fromPlanSiteId("unknown-town"), null);
});

test("denied GPS permits selecting a manual pin as origin or observing site with explicit status", () => {
    const controller = createPlanBindingController({
        initialPlan: eligiblePlanInput(),
        nowUtc: CUTOFF,
    });
    const denied = controller.recordGpsStatus({
        state: "denied",
        reason: "Location permission was denied.",
        timestampUtc: CUTOFF,
    });
    assert.equal(denied.state, "denied");
    assert.equal(controller.getSessionCoordinates("origin"), null);

    // Assign manual pin as origin while GPS remains explicitly denied.
    const pOrigin = controller.assignOrigin({origin: "map", coordinates: SECRET_GPS});
    assert.equal(controller.getSessionState().gpsStatus.state, "denied");
    assert.equal(pOrigin.observer.origin_ref.kind, "session-alias");
    assert.equal(pOrigin.observer.origin_ref.private_coordinates_redacted, true);
    assert.deepEqual(controller.getSessionCoordinates("origin"), SECRET_GPS);
    // Destination (Whitbourne) was NOT overwritten when setting origin.
    assert.equal(pOrigin.observer.map_pin_ref.kind, "public-site");
    assert.equal(pOrigin.observer.map_pin_ref.ref_id, "whitbourne");

    // Also confirm timeout / unavailable / stale statuses permit public or manual pin fallback.
    for (const gpsState of ["timeout", "unavailable", "stale", "invalid", "insecure"]) {
        controller.recordGpsStatus({state: gpsState, timestampUtc: CUTOFF});
        assert.equal(controller.getSessionState().gpsStatus.state, gpsState);
    }
    const pSite = controller.assignObservingSite({origin: "map", coordinates: SECRET_SITE});
    assert.equal(pSite.observer.map_pin_ref.kind, "session-pin");
    assert.equal(controller.getSessionState().gpsStatus.state, "insecure");
    assert.deepEqual(controller.getSessionCoordinates("origin"), SECRET_GPS);
    assert.deepEqual(controller.getSessionCoordinates("destination"), SECRET_SITE);
    controller.destroy();
});

test("changing destination preserves origin and clears old scores across Map, Compare, and Trip", () => {
    const controller = createPlanBindingController({
        initialPlan: eligiblePlanInput(),
        nowUtc: CUTOFF,
    });
    const rev0 = bindAllViews(controller, "initial");

    // Assign a GPS device fix as origin.
    const p1 = controller.assignOrigin({
        origin: "device",
        coordinates: SECRET_GPS,
        accuracyM: 42,
        fixTimeUtc: "2026-12-23T20:59:30Z",
    });
    assert.notEqual(p1.revision, rev0);
    assertAllViewsCleared(controller, "observer");
    const savedOriginRef = structuredClone(p1.observer.origin_ref);
    const savedOriginCoords = controller.getSessionCoordinates("origin");

    // Re-bind fresh scores on all three views.
    const rev1 = bindAllViews(controller, "after-origin");

    // Change destination to a manual map pin.
    const p2 = controller.assignObservingSite({origin: "map", coordinates: SECRET_SITE});
    assert.notEqual(p2.revision, rev1);
    assert.deepEqual(p2.observer.origin_ref, savedOriginRef);
    assert.deepEqual(controller.getSessionCoordinates("origin"), savedOriginCoords);
    assert.equal(p2.observer.map_pin_ref.kind, "session-pin");
    assertAllViewsCleared(controller, "observer");

    // Re-bind, then change destination to public town St. John's.
    const rev2 = bindAllViews(controller, "after-pin-site");
    const p3 = controller.assignObservingSite({origin: "preset", presetId: "stjohns"});
    assert.notEqual(p3.revision, rev2);
    assert.deepEqual(p3.observer.origin_ref, savedOriginRef);
    assert.deepEqual(controller.getSessionCoordinates("origin"), savedOriginCoords);
    assert.deepEqual(p3.observer.map_pin_ref, {kind: "public-site", ref_id: "st-johns"});
    assert.equal(controller.getSessionCoordinates("destination"), null);
    assertAllViewsCleared(controller, "observer");

    // Clear observing site: origin remains intact, scores invalidated.
    const rev3 = bindAllViews(controller, "before-clear-site");
    const p4 = controller.clearObservingSite();
    assert.notEqual(p4.revision, rev3);
    assert.deepEqual(p4.observer.origin_ref, savedOriginRef);
    assert.equal(p4.observer.map_pin_ref, null);
    assertAllViewsCleared(controller, "observer");

    // Attempting to assign an invalid destination fails closed and keeps state.
    assert.throws(() => controller.assignObservingSite({origin: "preset", presetId: "mars"}), {
        code: "unknown_public_site",
    });
    assert.throws(() => controller.assignObservingSite({origin: "map", coordinates: [NaN, 47.5]}), {
        code: "invalid_coordinates",
    });
    assert.equal(controller.getRevision(), p4.revision);
    assert.deepEqual(controller.getPlan().observer.origin_ref, savedOriginRef);
    controller.destroy();
});

test("updating trip preferences and observing mode updates revision and invalidates prior decisions", () => {
    const controller = createPlanBindingController({
        initialPlan: eligiblePlanInput(),
        nowUtc: CUTOFF,
    });
    const cases = [
        [{setup_minutes: 30}, "constraints", p => assert.equal(p.constraints.setup_minutes, 30)],
        [{max_outbound_drive_seconds: 2400}, "constraints", p => assert.equal(p.constraints.max_outbound_drive_seconds, 2400)],
        [{preferred_round_trip_drive_hours: 2.5}, "constraints", p => assert.equal(p.constraints.preferred_round_trip_drive_hours, 2.5)],
        [
            {return_deadline: "2026-12-24T01:00:00-03:30"},
            "constraints",
            p => assert.equal(p.constraints.return_deadline_utc, "2026-12-24T04:30:00Z"),
        ],
        [{darkness_preference: "nautical"}, "constraints", p => assert.equal(p.constraints.darkness_preference, "nautical")],
        [{method: "camera"}, "observing_mode", p => assert.equal(p.observing_mode.method, "camera")],
        [{method: "telescope"}, "observing_mode", p => assert.equal(p.observing_mode.method, "telescope")],
        [
            {timing_mode: "scheduled", scheduled_exposure_seconds: 120},
            "observing_mode",
            p => {
                assert.equal(p.observing_mode.timing_mode, "scheduled");
                assert.equal(p.observing_mode.scheduled_exposure_seconds, 120);
            },
        ],
    ];

    for (const [patch, field, verify] of cases) {
        const beforeRev = bindAllViews(controller, field);
        const next = controller.updatePreferences(patch);
        assert.notEqual(next.revision, beforeRev, `Patch ${JSON.stringify(patch)} must change revision`);
        verify(next);
        assertAllViewsCleared(controller, field);
    }

    // Bridge round-trip with v4_settings.mjs preserves method, setup, deadline, darkness, origin, and site.
    const nextV4 = defaultV4Settings();
    nextV4.timing.maxOutboundDriveSeconds = 1800;
    nextV4.preferences.switchHurdle = 0.25;
    nextV4.preferences.prices = {drive: 0.1, excess: 0.05, wait: 0.02, regret: 0.3};
    const beforeBridgeRev = bindAllViews(controller, "pre-v4-bridge");
    const afterBridge = controller.applyV4Settings(nextV4);
    assert.notEqual(afterBridge.revision, beforeBridgeRev);
    assert.equal(afterBridge.observing_mode.method, "telescope");
    assert.equal(afterBridge.constraints.setup_minutes, 30);
    assert.equal(afterBridge.constraints.return_deadline_utc, "2026-12-24T04:30:00Z");
    assert.equal(afterBridge.constraints.darkness_preference, "nautical");
    assert.deepEqual(controller.exportV4Settings(), nextV4);
    assertAllViewsCleared(controller, "constraints");
    controller.destroy();
});

test("privacy invariant: exact GPS/custom coordinates stay in session memory only", () => {
    const dispatched = [];
    const fakeEventTarget = {
        dispatchEvent(evt) {
            dispatched.push({type: evt.type, detail: evt.detail});
        },
    };
    const controller = createPlanBindingController({
        initialPlan: eligiblePlanInput(),
        nowUtc: CUTOFF,
        eventTarget: fakeEventTarget,
    });
    controller.assignOrigin({
        origin: "device",
        coordinates: SECRET_GPS,
        accuracyM: 25,
        fixTimeUtc: "2026-12-23T20:59:00Z",
    });
    controller.assignObservingSite({origin: "map", coordinates: SECRET_SITE});

    const serialized = controller.serializePlanJson();
    const stateJson = JSON.stringify(controller.getSessionState());
    const eventsJson = JSON.stringify(dispatched);

    assertNoRawCoordinates(controller.getPlan());
    assertNoRawCoordinates(controller.getSessionState());
    assertNoRawCoordinates(dispatched);
    for (const blob of [serialized, stateJson, eventsJson]) {
        assertNoCoordinateLeak(blob, [SECRET_GPS, SECRET_SITE]);
        assert.ok(!blob.includes("47.564321"));
        assert.ok(!blob.includes("-52.719876"));
        assert.ok(!blob.includes("47.419876"));
        assert.ok(!blob.includes("-53.487654"));
    }

    // Raw coordinate keys passed into preferences must be rejected cleanly.
    assert.throws(() => controller.updatePreferences({latitude: 47.56}), {
        code: "private_coordinates_forbidden",
    });

    // Helper itself must catch accidental leaks.
    assert.throws(() => assertNoCoordinateLeak('{"note":"near 47.5643"}', [SECRET_GPS]), {
        code: "private_coordinates_leaked",
    });
    controller.destroy();
});

test("rejects ambiguous DST, spring-forward gaps, stale/expired receipts, and uncalibrated claims", () => {
    const controller = createPlanBindingController({
        initialPlan: eligiblePlanInput(),
        nowUtc: CUTOFF,
    });
    const stableRev = controller.getRevision();

    assert.throws(() => controller.updatePreferences({return_deadline: "2026-11-01T01:30:00"}), {
        code: "ambiguous_dst_instant",
    });
    assert.throws(() => controller.updatePreferences({return_deadline: "2026-03-08T02:30:00"}), {
        code: "nonexistent_dst_instant",
    });
    assert.throws(() => controller.updatePreferences({return_deadline: "2026-11-01T01:30:00-03:00"}), {
        code: "dst_offset_mismatch",
    });
    assert.throws(() => controller.updatePreferences({return_deadline: "2026-12-23T19:00:00Z"}), {
        code: "return_deadline_before_cutoff",
    });
    assert.equal(controller.getRevision(), stableRev, "invalid updates must not alter revision");

    // Uncalibrated trip-success probability claim rejected (ADR 0002).
    assert.throws(
        () => controller.recordViewScore("trip", {
            revision: stableRev,
            decisionId: "trip-bad-claim",
            payload: {pct: 90},
            probabilityClaimStatus: "calibrated",
        }),
        {code: "uncalibrated_probability_forbidden"},
    );

    // Late receipt after cutoff forces unavailable status.
    const latePlan = controller.updateEventAndInterval({
        nextReceipts: [
            {
                source_id: "weathernext-3",
                edition: "late-rev",
                release_utc: "2026-12-23T20:00:00Z",
                receipt_utc: "2026-12-23T21:05:00Z",
                valid_utc: "2026-12-23T22:00:00Z",
                expires_utc: "2026-12-30T03:22:10Z",
            },
        ],
        nextNowUtc: CUTOFF,
    });
    assert.equal(latePlan.evidence_state.status, "unavailable");
    assert.ok(latePlan.decision_cutoff.stale_reasons.includes("receipt_after_cutoff"));

    // Expired snapshot forces expired status.
    const expiredPlan = controller.updateEventAndInterval({
        nextReceipts: null,
        nextNowUtc: "2026-12-31T00:00:00Z",
    });
    assert.equal(expiredPlan.evidence_state.status, "expired");
    assert.equal(expiredPlan.decision_cutoff.freshness_status, "expired");
    controller.destroy();
});

test("mountPlanBinding handles GPS denial, manual pin assignment, invalid deadline, and zero storage writes", () => {
    const storageWrites = [];
    const makeFakeElement = (tag, doc) => {
        const listeners = new Map();
        const children = [];
        const attrs = new Map();
        const node = {
            tagName: tag.toUpperCase(),
            ownerDocument: doc,
            textContent: "",
            value: "",
            disabled: false,
            dataset: {},
            children,
            parentNode: null,
            setAttribute(k, v) {
                attrs.set(k, String(v));
                if (k.startsWith("data-")) {
                    const key = k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
                    node.dataset[key] = String(v);
                }
            },
            getAttribute(k) { return attrs.get(k) ?? null; },
            append(...nodes) {
                for (const child of nodes) {
                    child.parentNode = node;
                    children.push(child);
                }
            },
            replaceChildren(...nodes) {
                children.length = 0;
                node.append(...nodes);
            },
            remove() {
                if (node.parentNode) {
                    const idx = node.parentNode.children.indexOf(node);
                    if (idx >= 0) node.parentNode.children.splice(idx, 1);
                    node.parentNode = null;
                }
            },
            addEventListener(type, fn) {
                if (!listeners.has(type)) listeners.set(type, []);
                listeners.get(type).push(fn);
            },
            removeEventListener(type, fn) {
                const list = listeners.get(type);
                if (!list) return;
                const idx = list.indexOf(fn);
                if (idx >= 0) list.splice(idx, 1);
            },
            dispatchEvent(evt) {
                for (const fn of listeners.get(evt.type) ?? []) fn(evt);
            },
            find(pred) {
                if (pred(node)) return node;
                for (const c of children) {
                    const hit = c.find(pred);
                    if (hit) return hit;
                }
                return null;
            },
        };
        return node;
    };

    const docListeners = new Map();
    const fakeDoc = {
        defaultView: {
            localStorage: {setItem: (...a) => storageWrites.push(["local", ...a])},
            sessionStorage: {setItem: (...a) => storageWrites.push(["session", ...a])},
        },
        createElement(tag) { return makeFakeElement(tag, fakeDoc); },
        addEventListener(type, fn) {
            if (!docListeners.has(type)) docListeners.set(type, []);
            docListeners.get(type).push(fn);
        },
        removeEventListener(type, fn) {
            const list = docListeners.get(type);
            if (!list) return;
            const idx = list.indexOf(fn);
            if (idx >= 0) list.splice(idx, 1);
        },
        dispatchEvent(evt) {
            for (const fn of docListeners.get(evt.type) ?? []) fn(evt);
        },
    };

    const container = makeFakeElement("div", fakeDoc);
    let currentSelection = {origin: "map", coordinates: SECRET_SITE, label: "Map point"};
    const controller = createPlanBindingController({
        initialPlan: eligiblePlanInput(),
        nowUtc: CUTOFF,
        eventTarget: fakeDoc,
    });
    const mounted = mountPlanBinding(container, {
        controller,
        getSelection: () => currentSelection,
        doc: fakeDoc,
    });

    // Simulate GPS permission denial event from device_location.js.
    fakeDoc.dispatchEvent(new CustomEvent("avalon:locationstatus", {
        detail: {state: "denied", reason: "Location permission was denied.", timestampUtc: CUTOFF},
    }));
    const gpsLine = mounted.element.find(n => n.getAttribute("data-gps-status") !== null);
    assert.equal(gpsLine.dataset.gpsState, "denied");
    assert.match(gpsLine.textContent, /denied/i);

    // Click "Use selected point as observing site" -> preserves origin St. John's!
    const btnSite = mounted.element.find(n => n.getAttribute("data-action") === "assign-site");
    btnSite.dispatchEvent({type: "click"});
    assert.equal(controller.getPlan().observer.origin_ref.id, "st-johns");
    assert.equal(controller.getPlan().observer.map_pin_ref.kind, "session-pin");

    // Verify exact coordinates never entered DOM text or storage.
    const dump = JSON.stringify(mounted.element, (k, v) => (k === "ownerDocument" || k === "parentNode" ? undefined : v));
    assertNoCoordinateLeak(dump, [SECRET_SITE]);
    assert.deepEqual(storageWrites, []);

    // Submit ambiguous DST deadline via form -> error shown, revision unchanged.
    const revBefore = controller.getRevision();
    const deadlineInput = mounted.element.find(n => n.getAttribute("name") === "return_deadline");
    const form = mounted.element.find(n => n.tagName === "FORM");
    const errNode = mounted.element.find(n => n.getAttribute("role") === "alert");
    deadlineInput.value = "2026-11-01T01:30:00";
    form.dispatchEvent({type: "submit", preventDefault() {}});
    assert.equal(controller.getRevision(), revBefore);
    assert.match(errNode.textContent, /ambiguous/i);

    // Submit valid RFC 3339 St. John's offset deadline -> clears error and updates revision.
    deadlineInput.value = "2026-12-24T01:00:00-03:30";
    form.dispatchEvent({type: "submit", preventDefault() {}});
    assert.notEqual(controller.getRevision(), revBefore);
    assert.equal(errNode.textContent, "");
    assert.equal(controller.getPlan().constraints.return_deadline_utc, "2026-12-24T04:30:00Z");

    mounted.destroy();
    controller.destroy();
});

test("device_location.js emits avalon:locationstatus without leaking coordinates", () => {
    const src = readFileSync(new URL("./device_location.js", import.meta.url), "utf8");
    assert.match(src, /avalon:locationstatus/);
    assert.match(src, /'denied'/);
    assert.match(src, /'timeout'/);
    assert.match(src, /'unavailable'/);
    assert.match(src, /'stale'/);
    assert.match(src, /'invalid'/);
    // Ensure emitStatus never includes latitude or longitude fields.
    assert.doesNotMatch(src, /emitStatus\([^)]*(?:latitude|longitude|coords)/);
});

test("routes serve plan_binding assets and validate serialized session plan with matching revision", () => {
    const here = path.dirname(fileURLToPath(import.meta.url));
    const repoRoot = path.resolve(here, "../../../..");
    const venvPy = "/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python";
    const pyBin = existsSync(venvPy) ? venvPy : "python3";

    const controller = createPlanBindingController({
        initialPlan: eligiblePlanInput(),
        nowUtc: CUTOFF,
    });
    controller.recordGpsStatus({state: "denied", timestampUtc: CUTOFF});
    controller.assignOrigin({origin: "device", coordinates: SECRET_GPS, accuracyM: 30, fixTimeUtc: "2026-12-23T20:59:00Z"});
    controller.assignObservingSite({origin: "map", coordinates: SECRET_SITE});
    controller.updatePreferences({
        method: "camera",
        setup_minutes: 25,
        max_outbound_drive_seconds: 2700,
        preferred_round_trip_drive_hours: 1.5,
        return_deadline: "2026-12-24T01:00:00-03:30",
        darkness_preference: "nautical",
    });
    const serialized = controller.serializePlanJson();
    assertNoCoordinateLeak(serialized, [SECRET_GPS, SECRET_SITE]);

    const pyCode = [
        "import json, sys",
        "from fastapi import FastAPI",
        "from fastapi.testclient import TestClient",
        "from poc.map.server.avalon import routes",
        "app = FastAPI()",
        "routes.register(app)",
        "client = TestClient(app)",
        "html = client.get('/avalon')",
        "mjs = client.get('/plan_binding.mjs')",
        "css = client.get('/plan_binding.css')",
        "raw = json.loads(sys.stdin.read())",
        "val = client.post('/avalon/observing-plan/validate', json={'plan': raw, 'now_utc': '2026-12-23T21:00:00Z'})",
        "print(json.dumps({",
        "  'html_status': html.status_code,",
        "  'has_css_link': '/plan_binding.css' in html.text,",
        "  'has_mjs_import': '/plan_binding.mjs' in html.text,",
        "  'has_slot': 'id=\"plan-binding-slot\"' in html.text,",
        "  'v4_first': 'content=`<div id=\"trip-v4-slot\"></div>' in html.text,",
        "  'mjs_status': mjs.status_code,",
        "  'mjs_type': mjs.headers.get('content-type', ''),",
        "  'css_status': css.status_code,",
        "  'val_status': val.status_code,",
        "  'val_body': val.json(),",
        "}))",
    ].join("\n");

    const out = execFileSync(pyBin, ["-B", "-c", pyCode], {
        cwd: repoRoot,
        env: {...process.env, PYTHONPATH: `${repoRoot}/poc/map/server:${repoRoot}`},
        input: serialized,
        encoding: "utf8",
    });
    const res = JSON.parse(out);
    assert.equal(res.html_status, 200);
    assert.equal(res.has_css_link, true);
    assert.equal(res.has_mjs_import, true);
    assert.equal(res.has_slot, true);
    assert.equal(res.v4_first, true);
    assert.equal(res.mjs_status, 200);
    assert.match(res.mjs_type, /javascript/);
    assert.equal(res.css_status, 200);
    assert.equal(res.val_status, 200);
    assert.equal(res.val_body.status, "valid");
    assert.equal(res.val_body.plan.revision, controller.getRevision());
    assert.equal(res.val_body.plan.observer.origin_ref.private_coordinates_redacted, true);
    assertNoCoordinateLeak(JSON.stringify(res.val_body), [SECRET_GPS, SECRET_SITE]);
    controller.destroy();
});
