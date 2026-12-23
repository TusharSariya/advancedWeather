import {planTripWindows} from "./trip_windows.mjs";

const MINUTE = 60_000;
const CLOCK = new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/St_Johns", hour: "2-digit", minute: "2-digit",
});
const DATE = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/St_Johns", year: "numeric", month: "short", day: "numeric",
});
const CASES = {
    baseline: "Baseline",
    missing_parking: "Parking permission missing",
    gate_closed: "Gate closure known by decision",
    late_closure: "Gate closure received after decision",
};
const PLAN_LABELS = {stay: "Stay", now: "Leave now", fixed_delay: "Leave 15 min later"};
const STATUS_LABELS = {
    feasible: "Meets minimum", infeasible: "Excluded", confirmation_required: "Confirmation required",
};
const REASONS = {
    ACCESS_CLOSED: "Access was closed for the proposed visit.",
    BELOW_CONTINUOUS_MINIMUM: "Below the continuous observing minimum.",
    CONFLICTING_EVIDENCE: "Permission records conflict.",
    DEPARTURE_AFTER_DEADLINE: "Departure is after the return deadline.",
    GATE_RETURN_BLOCKED: "The gate closure blocks complete exit.",
    INVALID_ACCESS_INPUT: "The access record is incomplete.",
    AFTER_SEARCH_WINDOW: "A route step falls outside the return deadline.",
    NO_OBSERVING_TIME: "No time remains to observe.",
    NO_DIRECTED_PATH: "No path is available in the supplied graph.",
    NO_SAILING_IN_WINDOW: "No sailing meets the timing constraints.",
    OUTBOUND_DRIVING_CAP: "The outbound driving cap is exceeded.",
    SEGMENT_CLOSED: "A route segment is closed during traversal.",
    STALE_EVIDENCE: "Permission evidence does not cover the full visit.",
    MISSING_STATUS: "A route status record is missing.",
    STALE_STATUS: "Route status does not cover the full traversal.",
    STATUS_UNAVAILABLE: "Route status was unavailable at the decision.",
    STATIC_ROUTE_ONLY: "Only static route model evidence is available.",
    UNKNOWN_ACCESS: "Permission for an occupied segment is unresolved.",
};
const clock = value => value ? CLOCK.format(new Date(value)) : "—";
const minutes = ms => ms / MINUTE;

export function replayReachability(publicRecords, selectedCase = "baseline") {
    if (publicRecords?.version !== "avalon-reachability/v1" || !Object.hasOwn(CASES, selectedCase)) {
        throw new RangeError("Invalid reachability replay inputs");
    }
    const {site, ...input} = structuredClone(publicRecords.windows);
    const access = structuredClone(publicRecords.access);
    for (const record of access.records) {
        record.validThrough = record.expiresAt = input.returnBy;
        if (record.component === "gate") record.permittedThrough = input.returnBy;
    }
    const gate = access.records.find(record => record.component === "gate");
    const closure = {
        ...gate, id: "simulated-gate-closure", revision: gate.revision + 1, supersedes: gate.id,
        releasedAt: "2026-12-22T23:29:00Z",
        receivedAt: selectedCase === "late_closure" ? "2026-12-22T23:31:00Z" : "2026-12-22T23:29:00Z",
        permission: "closed",
    };
    if (selectedCase === "missing_parking") {
        access.records = access.records.filter(record => record.component !== "parking");
    }
    if (selectedCase === "late_closure" || selectedCase === "gate_closed") access.records.push(closure);
    input.sites = [{...site, access}];

    // The route evidence is fictional, inclusive through the shared deadline.
    for (const edge of input.graph.edges) {
        edge.evidence = {
            id: edge.id + "-synthetic-status", releasedAt: "2026-12-22T23:10:00Z",
            receivedAt: "2026-12-22T23:15:00Z", validFrom: input.decisionAt,
            validThrough: input.returnBy, expiresAt: input.returnBy, closures: [],
        };
    }
    return {...planTripWindows(input), site};
}

/** Resolve a comparison against only the two public anchors, using page memory. */
export function publicRoadComparison(road, trip) {
    const from = trip?.origin?.presetId, to = trip?.destinationId;
    if (!trip?.origin) return {reason: "Set a Trip origin to compare the public road model."};
    if (!from) return {reason: "Route evidence for this origin is unresolved."};
    if (!to) return {reason: "Choose a public destination to compare the road model."};
    const outbound = road?.legs.find(leg => leg.from === from && leg.to === to);
    const returning = road?.legs.find(leg => leg.from === to && leg.to === from);
    return outbound && returning ? {outbound, returning} :
        {reason: "No directed road-model pair for these endpoints."};
}

/** Place each traversable phase on the common UTC time axis. */
export function routePhases(plan) {
    if (!plan.latest) return [];
    const {window, outbound} = plan.latest;
    const returning = window.returnRoutes[0];
    if (!outbound || !returning) {
        return [{label: "Attainable at home", kind: "observing", start: window.startAt, end: window.endAt}];
    }
    const phase = (label, kind, start, end) => ({label, kind, start, end});
    return [
        phase("Outbound route", "driving", outbound.departedAt, outbound.arrivedAt),
        phase("Parking, walk and setup", "preparation", outbound.arrivedAt, window.startAt),
        phase("Attainable observing", "observing", window.startAt, window.endAt),
        phase("Pack, walk out and exit", "preparation", window.endAt, returning.departedAt),
        phase("Return route", "driving", returning.departedAt, window.homeArrivalAt),
    ];
}

function element(parent, tag, content) {
    const node = parent.ownerDocument.createElement(tag);
    if (content !== undefined) node.textContent = content;
    parent.append(node);
    return node;
}

function renderPlan(parent, result, plan, selectedCase) {
    const section = element(parent, "section");
    section.dataset.plan = plan.kind;
    element(section, "h3", PLAN_LABELS[plan.kind]);
    const summary = plan.latest ? `${minutes(plan.latest.window.durationMs)} min attainable · ` : "";
    element(section, "p", summary + STATUS_LABELS[plan.status]);
    const phases = routePhases(plan);
    if (phases.length) {
        const chart = element(section, "div");
        chart.className = "reachability-track";
        chart.setAttribute("aria-hidden", "true");
        const beginning = Date.parse(result.decisionAt);
        const horizon = Date.parse(result.returnBy) - beginning;
        for (const phase of phases) {
            const percent = value => (Date.parse(value) - beginning) * 100 / horizon;
            const band = element(chart, "span");
            band.dataset.phase = phase.kind;
            band.style.left = percent(phase.start) + "%";
            band.style.width = (percent(phase.end) - percent(phase.start)) + "%";
            band.title = phase.label;
        }
        if (plan.kind !== "stay") {
            const {outbound, window} = plan.latest;
            const returning = window.returnRoutes[0];
            const driving = minutes(outbound.drivingMs + returning.drivingMs);
            const before = minutes(Date.parse(window.startAt) - Date.parse(outbound.arrivedAt));
            const after = minutes(Date.parse(returning.departedAt) - Date.parse(window.endAt));
            element(section, "p", `${driving} driving min · ${before} min to get ready · ${after} min to pack and exit.`);
        }
        const details = element(section, "details");
        element(details, "summary", "Phase timing");
        const list = element(details, "ul");
        for (const {label, start, end} of phases) {
            element(list, "li", `${label} · ${clock(start)} to ${clock(end)}`);
        }
        if (plan.kind !== "stay") {
            const {parkingMs, walkInMs, setupMs, cooldownMs, packingMs, walkOutMs, exitMs} = result.site;
            element(details, "p", `${minutes(parkingMs)} min parking, ${minutes(walkInMs)} min walk in, ${minutes(setupMs)} min setup, ${minutes(cooldownMs)} min cooldown.`);
            element(details, "p", `${minutes(packingMs)} min packing, ${minutes(walkOutMs)} min walk out, ${minutes(exitMs)} min exit.`);
        }
    }
    for (const code of plan.reasons) {
        if (code === "MEETS_CONTINUOUS_MINIMUM" || (code === "AFTER_SEARCH_WINDOW" && plan.latest)) continue;
        const reason = code === "UNKNOWN_ACCESS" && selectedCase === "missing_parking"
            ? "Parking permission is missing. Confirm parking for the full visit."
            : REASONS[code] ?? code;
        element(section, "p", reason);
    }
}

function renderRoad(parent, records, trip) {
    element(parent, "h3", "Public road model");
    const model = publicRoadComparison(records, trip);
    if (model.reason) {
        element(parent, "p", model.reason);
        return;
    }
    element(parent, "p", "Static model timing. Parking, walking, closures, ferry availability and observed travel times are unresolved.");
    const legs = element(parent, "ul");
    for (const [direction, leg] of [["Outbound", model.outbound], ["Return", model.returning]]) {
        const row = element(legs, "li",
            `${direction} · ${leg.origin} to ${leg.destination} · ${leg.route_duration_s} s · ${leg.route_distance_m} m · anchor offsets ${leg.snap_offsets_m.map(offset => Math.round(offset)).join(" / ")} m`);
        row.dataset.recordId = leg.id;
    }
    element(parent, "p", `${records.source_edition} · Source replication ${records.pbf_replication_utc} · ${records.attribution}`);
}

/** Render one public simulation and an independent public endpoint comparison. */
export function mountReachability(root, records, trip, initialCase = "baseline", onCaseChange = () => {}) {
    root.replaceChildren();
    element(root, "h2", "Attainable observing time");
    element(root, "p", "Simulation · Route and access timing only. Weather conditions appear on the forecast timeline.");
    const cases = element(root, "fieldset");
    cases.className = "reachability-cases";
    element(cases, "legend", "Simulated access evidence");
    let selectedCase = initialCase;
    for (const [id, text] of Object.entries(CASES)) {
        const label = element(cases, "label");
        const choice = element(label, "input");
        choice.type = "radio";
        choice.name = "reachability-case";
        choice.id = "reachability-" + id;
        choice.value = id;
        choice.checked = id === selectedCase;
        element(label, "span", text);
    }
    const plans = element(root, "div");
    plans.setAttribute("aria-live", "polite");
    const render = () => {
        const result = replayReachability(records, selectedCase);
        plans.replaceChildren();
        element(plans, "p", `${DATE.format(new Date(result.decisionAt))} · Newfoundland time · ${clock(result.decisionAt)} decision · ${clock(result.returnBy)} home deadline · ${minutes(result.minimumMs)} min minimum`);
        if (selectedCase === "late_closure") {
            element(plans, "p", "The simulated closure first arrived at 20:01. The 20:00 decision uses the earlier permission record.");
        }
        for (const plan of result.plans) renderPlan(plans, result, plan, selectedCase);
    };
    cases.addEventListener("change", event => {
        selectedCase = event.target.value;
        onCaseChange(selectedCase);
        render();
    });
    render();
    renderRoad(root, records.road, trip);
}
