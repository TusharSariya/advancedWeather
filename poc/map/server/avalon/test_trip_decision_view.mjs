import assert from "node:assert/strict";
import test from "node:test";

import {
    DECISION_ENDPOINT,
    NON_PROBABILITY_NOTICE,
    PROBABILITY_CLAIM_STATUS,
    assertNoForbiddenPayloadContent,
    assertNoUncalibratedProbabilityText,
    buildEvidenceIndex,
    buildGroundedComparison,
    canShowDepartureAdvice,
    createTripDecisionController,
    formatReasonLabel,
    formatUtcToStJohns,
    resolveLookDirection,
    resolveNextCheck,
    resolveReasonEvidenceLink,
    validateLiveDecisionResponse,
} from "./trip_decision_view.mjs";

const CUTOFF = "2026-12-23T21:00:00Z";
const WIN_START = "2026-12-23T22:00:00Z";
const WIN_END = "2026-12-23T23:00:00Z";
const NEXT_CHECK = "2026-12-24T01:30:00Z";

function makeDecision(overrides = {}) {
    return {
        schema_version: "avalon-v4-live-decision/v1",
        decision_id: "v4dec-test1234567890",
        status: "decided",
        action: "drive",
        recommended_site_id: "whitbourne",
        winner_site_id: "whitbourne",
        recommended_policy_id: "drive",
        conditional_leader: "drive",
        clears_switch_hurdle: true,
        switch_hurdle: 0.15,
        display_timezone: "America/St_Johns",
        decision_cutoff_utc: CUTOFF,
        as_of_utc: CUTOFF,
        common_window: {start_utc: WIN_START, end_utc: WIN_END, duration_seconds: 3600},
        utility_formula: "U_pi = q_pi - a*D - b*max(0, D - B) - rho*max(0, q_home - q_pi) - lambda*W",
        prices: {preferred_drive_hours: 1, drive: 0.08, excess: 0, wait: 0, regret: 0},
        plan_mode: "simulation",
        path_models_evaluated: ["stationary"],
        path_models_missing: [],
        ranked_alternatives: [
            {
                policy_id: "drive",
                site_id: "whitbourne",
                kind: "drive",
                status: "feasible",
                access_status: "verified_open",
                route_status: "routed",
                drive_hours: 1.0,
                wait_hours: 0.0,
                vs_home_utility: [0.32, 0.72],
                vs_home_adjusted_lower: 0.32,
                clears_switch_hurdle: true,
                worst_rival: "home",
                worst_adjusted_lower: 0.32,
            },
            {
                policy_id: "home",
                site_id: "st-johns",
                kind: "stay",
                status: "feasible",
                access_status: "verified_open",
                route_status: "baseline",
                drive_hours: 0.0,
                wait_hours: 0.0,
                vs_home_utility: null,
                vs_home_adjusted_lower: null,
                clears_switch_hurdle: null,
                worst_rival: "drive",
                worst_adjusted_lower: -0.72,
            },
        ],
        paired_margins: [],
        margin_range: [0.32, 0.72],
        limiting_rival: "home",
        pivotal_uncertainty: {
            kind: "none",
            detail: "drive clears constraints and switch hurdle.",
        },
        reasons: ["drive_cleared_constraints_and_hurdle:adj_lower=0.3200>=hurdle=0.1500"],
        excluded_alternatives: [],
        unresolved_alternatives: [],
        weather_schedule_state: "current",
        weather_schedule: {
            state: "current",
            next_useful_check_utc: NEXT_CHECK,
            next_useful_check_provider: "HRDPS",
            network_fetches: 0,
            stale_providers: [],
            expired_providers: [],
        },
        routing_summary: {
            graph_status: "ready",
            routed_sites: 2,
            straight_line_fallback_permitted: false,
            evidence_mode: "simulation",
            attribution: "Synthetic road graph",
        },
        sampling_allowance: 0,
        numerical_allowance: 0,
        total_error_allowance: 0,
        evidence_kind: "simulation",
        evidence_separation: {
            weather_evidence_kind: "simulation",
            event_evidence_kind: "simulation",
            routing_evidence_kind: "simulation",
            evidence_kinds_present: ["simulation"],
        },
        has_simulation: true,
        silent_fallback_permitted: false,
        demo_fallback_used: false,
        probability_claim_status: PROBABILITY_CLAIM_STATUS,
        ...overrides,
    };
}

test("canShowDepartureAdvice enforces strict access, action, and freshness gates", () => {
    const drive = makeDecision();
    assert.equal(canShowDepartureAdvice(drive), true);
    assert.equal(canShowDepartureAdvice(drive, {isStale: true}), false);
    assert.equal(canShowDepartureAdvice(drive, {isExpired: true}), false);

    // Unknown access on recommended option hides departure advice!
    const unknownAccess = makeDecision({
        ranked_alternatives: [{...drive.ranked_alternatives[0], access_status: "unknown"}],
    });
    assert.equal(canShowDepartureAdvice(unknownAccess), false);

    // Closed access hides departure advice!
    const closedAccess = makeDecision({
        ranked_alternatives: [{...drive.ranked_alternatives[0], access_status: "closed"}],
    });
    assert.equal(canShowDepartureAdvice(closedAccess), false);

    // Abstain / stay / wait / unavailable never show departure advice!
    for (const action of ["abstain", "stay", "wait"]) {
        assert.equal(canShowDepartureAdvice(makeDecision({action})), false);
    }
    assert.equal(canShowDepartureAdvice(makeDecision({status: "abstain", action: "abstain"})), false);
    assert.equal(canShowDepartureAdvice(makeDecision({status: "unavailable", action: "abstain"})), false);
    assert.equal(canShowDepartureAdvice(makeDecision({status: "expired", action: "abstain"})), false);
});

test("changing origin cancels stale in-flight request, clears prior advice, and reruns decision", async () => {
    const calls = [];
    let resolveFirst;
    const firstPromise = new Promise(resolve => {
        resolveFirst = resolve;
    });
    const abortedSignals = [];

    const fetchFn = async (url, init) => {
        assert.equal(url, DECISION_ENDPOINT);
        const body = JSON.parse(init.body);
        calls.push({origin: body.metadata?.origin_site_id, seq: calls.length + 1});
        init.signal?.addEventListener("abort", () => abortedSignals.push(body.metadata?.origin_site_id));
        if (calls.length === 1) {
            return firstPromise;
        }
        return {
            ok: true,
            status: 200,
            async json() {
                return makeDecision({
                    decision_id: "v4dec-new-origin",
                    action: "stay",
                    recommended_site_id: "st-johns",
                    recommended_policy_id: "home",
                    reasons: ["home_leads_all_rivals:adj_lower=0.2500"],
                });
            },
        };
    };

    const ctrl = createTripDecisionController({
        fetchFn,
        requestBuilder: ({originSiteId}) => ({
            decision_cutoff_utc: CUTOFF,
            common_window: {start_utc: WIN_START, end_utc: WIN_END},
            options: [{policy_id: "home", site_id: originSiteId, kind: "stay", access_status: "verified_open"}],
            metadata: {origin_site_id: originSiteId},
        }),
    });

    // Trigger first slow request from St. John's.
    const p1 = ctrl.handlePlanChange({
        plan: {revision: "rev-1", origin: {site_id: "st-johns"}},
        changedFields: ["origin.site_id"],
    });
    assert.equal(ctrl.getState().status, "loading");
    assert.equal(ctrl.getState().canShowDeparture, false);

    // Change origin to Whitbourne before first completes -> aborts first and clears advice immediately!
    const p2 = ctrl.handlePlanChange({
        plan: {revision: "rev-2", origin: {site_id: "whitbourne"}},
        changedFields: ["origin.site_id"],
    });
    await p2;
    assert.deepEqual(abortedSignals, ["st-johns"]);
    assert.equal(ctrl.getState().decision.decision_id, "v4dec-new-origin");
    assert.equal(ctrl.getState().decision.action, "stay");

    // Now let the obsolete first response resolve — MUST NOT overwrite newer origin decision!
    resolveFirst({
        ok: true,
        status: 200,
        async json() {
            return makeDecision({decision_id: "v4dec-stale-origin", action: "drive"});
        },
    });
    await p1;
    assert.equal(ctrl.getState().decision.decision_id, "v4dec-new-origin");
    assert.equal(ctrl.getState().decision.action, "stay");
    assert.equal(calls.length, 2);
    assert.deepEqual(calls.map(c => c.origin), ["st-johns", "whitbourne"]);
});

test("missing, HTTP error, and expired inputs clear advice and prevent silent fallback", async () => {
    let nowMs = Date.parse("2026-12-23T21:00:00Z");
    let scheduled = null;
    const ctrl = createTripDecisionController({
        clock: () => nowMs,
        onScheduleExpiry: ms => {
            scheduled = ms;
        },
        fetchFn: async () => ({
            ok: false,
            status: 400,
            async json() {
                return {status: "invalid", message: "Missing scenario hypotheses"};
            },
        }),
    });

    // Seed valid decision with expiry 10 minutes out.
    ctrl.applyDecision(makeDecision({
        weather_schedule: {
            state: "current",
            expires_utc: "2026-12-23T21:10:00Z",
            next_useful_check_utc: NEXT_CHECK,
            next_useful_check_provider: "HRDPS",
        },
    }));
    assert.equal(ctrl.getState().status, "ready");
    assert.equal(ctrl.getState().canShowDeparture, true);
    assert.equal(scheduled, 10 * 60 * 1000);

    // Advance clock past expiry -> stale departure advice cleared immediately & next check surfaced!
    nowMs = Date.parse("2026-12-23T21:15:00Z");
    assert.equal(ctrl.checkExpiry(), true);
    assert.equal(ctrl.getState().status, "expired");
    assert.equal(ctrl.getState().isExpired, true);
    assert.equal(ctrl.getState().canShowDeparture, false);
    assert.equal(ctrl.getState().recommendedSiteId, null);
    assert.equal(ctrl.getState().nextCheck.utc, NEXT_CHECK);
    assert.match(ctrl.getState().nextCheck.local, /NST|NDT|GMT-3:30|St_Johns/);

    // HTTP error clears advice and reports no fixture fallback.
    await ctrl.evaluate({decision_cutoff_utc: CUTOFF, common_window: {start_utc: WIN_START, end_utc: WIN_END}, options: []});
    assert.equal(ctrl.getState().status, "error");
    assert.equal(ctrl.getState().decision, null);
    assert.match(ctrl.getState().error, /no fixture fallback/i);
});

test("grounded same-time comparisons cover cloud pp, eclipse phase, and unavailable cells", () => {
    const cloud = buildGroundedComparison({
        explicitComparison: {
            metric: "cloud_pp",
            siteLabel: "Whitbourne",
            homeLabel: "St. John’s",
            siteValue: 82.8,
            homeValue: 99.0,
            validUtc: WIN_START,
            source: "HRDPS total cloud",
            evidenceKind: "retained",
        },
    });
    assert.equal(cloud.available, true);
    assert.equal(cloud.deltaText, "−16.2 pp");
    assert.match(cloud.summaryText, /82\.8% vs St\. John’s 99\.0% \(−16\.2 pp total cloud\)/);
    assert.equal(cloud.nonProbabilityNotice, NON_PROBABILITY_NOTICE);
    assertNoUncalibratedProbabilityText(cloud.summaryText);

    const eclipse = buildGroundedComparison({
        explicitComparison: {
            metric: "eclipse_phase",
            siteLabel: "Whitbourne",
            homeLabel: "St. John’s",
            sitePhase: "Total",
            homePhase: "Partial",
            validUtc: "2026-08-12T17:45:00Z",
            evidenceKind: "provider",
        },
    });
    assert.equal(eclipse.available, true);
    assert.equal(eclipse.deltaText, "Total vs Partial");
    assert.match(eclipse.summaryText, /Total at Whitbourne vs Partial at St\. John’s eclipse/);

    // Missing/masked cell from EventTimelineBridge pinComparison never fabricates a difference.
    const masked = buildGroundedComparison({
        pinComparison: {
            weatherValidUtc: WIN_START,
            sameInstantGuaranteed: true,
            rows: [
                {siteId: "st-johns", label: "St. John’s", cloudPercent: 90.0},
                {siteId: "whitbourne", label: "Whitbourne", cloudPercent: null, status: "missing"},
            ],
        },
    });
    assert.equal(masked.available, false);
    assert.match(masked.summaryText, /unavailable/i);
});

test("privacy, non-probability, evidence links, and look direction guards", () => {
    assert.throws(() => assertNoForbiddenPayloadContent({latitude: 47.56}), /forbidden/i);
    assert.throws(() => assertNoForbiddenPayloadContent({note: "near 47.5612, -52.7123"}), /forbidden/i);
    assert.throws(() => assertNoForbiddenPayloadContent({success_probability_pct: 80}), /ADR 0002/i);
    assert.throws(() => assertNoUncalibratedProbabilityText("75% chance of clear skies"), /Uncalibrated/i);
    assert.throws(() => validateLiveDecisionResponse({...makeDecision(), demo_fallback_used: true}), /anti-fallback/i);

    const dec = makeDecision({
        reasons: ["access_unknown", "weather_schedule_stale", "route_unavailable", "fails_switch_hurdle:drive"],
    });
    const idx = buildEvidenceIndex(dec);
    assert.ok(idx.length >= 5);
    assert.equal(resolveReasonEvidenceLink("access_unknown").href, "#tdv-ev-constraints");
    assert.equal(resolveReasonEvidenceLink("weather_schedule_stale").href, "#tdv-ev-weather");
    assert.equal(resolveReasonEvidenceLink("route_unavailable").href, "#tdv-ev-routing");
    assert.equal(resolveReasonEvidenceLink("fails_switch_hurdle:drive").href, "#tdv-ev-hypotheses");
    assert.match(formatReasonLabel("access_unknown"), /access is unknown/i);

    // Next check extracted from reason string when schedule summary lacks it.
    const nextFromReason = resolveNextCheck({reasons: [`next_useful_check_utc:${NEXT_CHECK}`]});
    assert.equal(nextFromReason.utc, NEXT_CHECK);
    assert.ok(formatUtcToStJohns(NEXT_CHECK).length > 0);

    // Look direction never invents missing azimuth/altitude.
    const unkLook = resolveLookDirection({siteId: "whitbourne", optionDetail: {viewing_direction_status: "unknown"}});
    assert.match(unkLook.summary, /Azimuth\/altitude unavailable/);
    assert.equal(unkLook.azimuthDeg, null);

    const clearLook = resolveLookDirection({
        siteId: "whitbourne",
        lookDirectionOverride: {azimuth_deg: 180.5, altitude_deg: 32.0, status: "clear"},
    });
    assert.match(clearLook.summary, /180\.5° \(S\)/);
    assert.match(clearLook.summary, /32\.0° alt/);
});
