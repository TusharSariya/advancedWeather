import {buildTripOptions} from "./trip_options.mjs";
import {compareTripQuality} from "./trip_quality.mjs";
import {rankCachedTrips} from "./trip_ranking.mjs";

const MINUTE = 60_000;
const EXAMPLE = "v3-2015";
const PREFERENCE_VERSION = "avalon-trip-preferences/v1";
const SHARED_DEFAULTS = {regretWeight: 0, maxOutboundDriveSeconds: 3600};
export const TRIP_PRESETS = Object.freeze({
    Quick: Object.freeze({...SHARED_DEFAULTS, goalMinutes: 15, strictness: 1.5, delayWeight: 0.10, hourlyEffort: 0.35}),
    Long: Object.freeze({...SHARED_DEFAULTS, goalMinutes: 60, strictness: 5, delayWeight: 0, hourlyEffort: 0.15}),
});

function freshTrace(trace, decision) {
    const rejected = [];
    if (!Array.isArray(trace.rows)) return {trace, rejected};
    const rows = trace.rows.filter(row => {
        const expiry = row.weather?.expires_utc;
        if (expiry == null && row.weather?.eligibility !== "stale") return true;
        if (row.weather?.eligibility !== "stale" && typeof expiry === "string" &&
            /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?Z$/.test(expiry) &&
            Date.parse(expiry) > decision) return true;
        rejected.push({site: trace.site, snapshot: trace.snapshot, reason: "STALE_TRACE", validUtc: row.valid_utc});
        return false;
    });
    return {trace: {...trace, rows}, rejected};
}

function qualityIntervals(evidence) {
    if (evidence.usableMinutes == null) return null;
    const pass = evidence.intervals.filter(interval => interval.status === "pass");
    const byStart = new Map(evidence.evidence.map(record => [Date.parse(record.weather.valid_utc), record]));
    const result = [];
    for (const interval of pass) {
        const startMs = Date.parse(interval.startUtc);
        const record = byStart.get(startMs) ?? evidence.evidence.find(record =>
            Date.parse(record.weather.valid_utc) <= startMs && Date.parse(record.method.key.end_utc) > startMs);
        const effectiveCloud = record?.weather.effective_cloud;
        if (record?.kind !== "simulation" || !Number.isFinite(effectiveCloud) ||
            effectiveCloud < 0 || effectiveCloud > 1) return null;
        result.push({startMs, endMs: Date.parse(interval.endUtc), effectiveCloud});
    }
    return result;
}

export function prepareTripReplay(payload) {
    if (payload?.version !== "avalon-trip-replay/v1" || typeof payload.snapshotId !== "string" ||
        !payload.snapshotId.trim()) throw new RangeError("Trip replay snapshot is unavailable");
    const {input, limits, labels = {}, example = null, snapshotId} = payload;
    const decision = Date.parse(input.routing.decisionAt);
    const screened = input.traces.map(trace => freshTrace(trace, decision));
    const options = buildTripOptions({...input, traces: screened.map(item => item.trace)});
    const simulated = options.scenarioPlans.every(scenario => scenario.evidenceMode === "simulation") &&
        input.traces.every(trace => trace.evidence_kind === "simulation");
    const outboundOnly = simulated && example === EXAMPLE;
    for (const group of options.scenarioPlans) {
        group.audit.push(...screened.flatMap(item => item.trace.scenario === group.scenarioId ? item.rejected : []));
    }
    const plans = options.scenarioPlans[0].plans.map(plan => ({
        id: plan.planId, kind: plan.kind === "stay" ? "home" : "away",
        label: (labels[plan.siteId] ?? plan.siteId) + (plan.kind === "fixed_delay"
            ? " after " + input.routing.delayMs / MINUTE + " min wait" : ""),
    }));
    const scenarios = options.scenarioPlans.map(group => ({
        id: group.scenarioId,
        weight: group.weight,
        byPlan: Object.fromEntries(group.evidence.filter(row => row.instrument === options.mode).map(row => {
            const logistics = group.plans.find(plan => plan.planId === row.planId);
            const returning = logistics.latest?.window.returnRoutes[0];
            const returnDriveSeconds = returning ? returning.drivingMs / 1000 : logistics.kind === "stay" ? 0 : null;
            const closed = logistics.complete && logistics.reasons.some(reason =>
                ["ACCESS_CLOSED", "GATE_RETURN_BLOCKED"].includes(reason));
            const access = row.access ?? (closed ? "closed" : "unknown");
            return [row.planId, {...row, access, returnDriveSeconds,
                qualityIntervals: simulated ? qualityIntervals(row) : null, logistics}];
        })),
    }));
    return {options, plans, scenarios, simulated, outboundOnly, snapshotId,
        limits: {...limits, returnDeadlineUtc: options.returnDeadlineUtc}};
}

export function compareTripReplay(replay, preferences = TRIP_PRESETS.Quick) {
    const {plans, scenarios, options, limits, outboundOnly, simulated, snapshotId} = replay;
    const rankedScenarios = outboundOnly ? scenarios.map(scenario => ({
        ...scenario,
        byPlan: Object.fromEntries(Object.entries(scenario.byPlan).map(([id, row]) =>
            [id, {...row, returnDriveSeconds: row.returnDriveSeconds == null ? null : 0}])),
    })) : scenarios;
    const ranking = rankCachedTrips({
        plans, scenarios: rankedScenarios, limits, decisionUtc: options.decisionUtc, preferences,
    });
    const qualityRows = ranking.candidates.flatMap(candidate => candidate.rows.map(row => ({
        ...row, qualityScoreBounds: row.quality.bounds,
    })));
    const paired = plans.map(plan => compareTripQuality({rows: qualityRows, planId: plan.id, homePlanId: ranking.homeId}));
    const winnerId = simulated && ranking.status === "winner" ? ranking.winnerIds[0] : null;
    const margins = winnerId == null ? [] : ranking.comparisons.filter(pair => pair.planIds.includes(winnerId))
        .map(pair => pair.planIds[0] === winnerId
            ? {rival: pair.planIds[1], margin: pair.netBounds[0]}
            : {rival: pair.planIds[0], margin: -pair.netBounds[1]});
    margins.sort((a, b) => a.margin - b.margin);
    return {
        snapshotId, preferenceId: [PREFERENCE_VERSION, ...Object.keys(TRIP_PRESETS.Quick)
            .map(key => preferences[key])].join("/"), ranking, paired, winnerId, nearest: margins[0] ?? null,
    };
}

const fmtTime = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/St_Johns", dateStyle: "medium", timeStyle: "short",
});
const time = value => value == null ? "Unknown" : fmtTime.format(new Date(value));
const minutes = value => value == null ? "Unknown" : String(Math.round(value * 100) / 100);
const decimal = value => Number.isFinite(value) ? value.toFixed(3) : "unbounded";
const bounds = values => !values ? "Unknown" : values[0] === values[1] ? decimal(values[0]) :
    decimal(values[0]) + " to " + decimal(values[1]);
const reasonsText = codes => codes.map(code => code.replaceAll("_", " ").toLowerCase()).join(", ");

function node(tag, content = null, attrs = {}) {
    const element = document.createElement(tag);
    if (content != null) element.textContent = content;
    for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
    return element;
}

function eventIntervals(row, limits) {
    const start = Date.parse(limits.eventStartUtc);
    const end = Date.parse(limits.eventEndUtc);
    return row.intervals.filter(interval => interval.status === "pass").flatMap(interval => {
        const from = Math.max(start, Date.parse(interval.startUtc));
        const to = Math.min(end, Date.parse(interval.endUtc));
        return from < to ? [[from, to]] : [];
    });
}

function usableEventMinutes(row, limits) {
    return row.usableMinutes == null ? null : eventIntervals(row, limits)
        .reduce((total, [from, to]) => total + (to - from) / MINUTE, 0);
}

function renderResults(container, finding, replay, result) {
    const {options, scenarios, plans, limits} = replay;
    const name = id => plans.find(plan => plan.id === id)?.label ?? id;
    const {winnerId, nearest, ranking} = result;
    const heading = winnerId ? name(winnerId) + " leads in this simulation." :
        replay.simulated && ranking.status === "tie" ? "The simulation scores are tied." : "Comparison unresolved.";
    let explain = nearest ? "Nearest alternative: " + name(nearest.rival) +
        ". Net score margin: " + decimal(nearest.margin) + "." : "";
    if (nearest && scenarios.length === 1) {
        const {byPlan} = scenarios[0];
        const first = usableEventMinutes(byPlan[winnerId], limits);
        const alternative = usableEventMinutes(byPlan[nearest.rival], limits);
        if (first != null && alternative != null && first !== alternative) {
            explain += " " + name(winnerId) + " provides " + minutes(Math.abs(first - alternative)) +
                (first > alternative ? " more" : " fewer") + " usable minutes.";
        }
    }
    finding.textContent = [heading, explain].filter(Boolean).join(" ");
    container.replaceChildren(node("h3", "Trip alternatives"));
    const cards = node("div", null, {class: "trip-preference-cards"});
    for (const candidate of ranking.candidates) {
        const card = node("section", null, {class: "trip-preference-card"});
        card.append(node("h4", name(candidate.planId)), node("p", "Logistics: " + candidate.eligibility + ". " +
            (replay.simulated ? "Net score: " + bounds(candidate.netBounds) + "." : "")));
        for (const scenario of scenarios) {
            const row = scenario.byPlan[candidate.planId];
            const details = candidate.rows.find(item => item.scenarioId === scenario.id);
            const observingMinutes = usableEventMinutes(row, limits);
            const clippedEnd = row.observingEndUtc == null ? null : Math.min(
                Date.parse(limits.eventEndUtc), Date.parse(row.observingEndUtc));
            const home = scenario.byPlan[ranking.homeId];
            const homeCandidate = ranking.candidates.find(candidate => candidate.planId === ranking.homeId);
            const homeEventMinutes = usableEventMinutes(home, limits);
            const paired = result.paired.find(pair => pair.planId === candidate.planId)
                .pairs.find(pair => pair.scenarioId === scenario.id);
            const gain = details.eligibility === "eligible" && homeCandidate.eligibility === "eligible" &&
                homeEventMinutes != null && observingMinutes != null ? observingMinutes - homeEventMinutes : null;
            const events = "Event: " + details.observation + " (" + minutes(details.continuity.lowerSeconds / 60) +
                " to " + minutes(details.continuity.upperSeconds / 60) + " continuous min; " +
                minutes(limits.minimumContinuousSeconds / 60) + " required).";
            card.append(node("p", scenario.id + " · " + events),
                node("p", (row.logistics.kind === "stay" ? "Stay home" : "Depart " + time(row.logistics.departAt)) +
                    " · Ready " + time(row.readyUtc) + " · Observe until " + time(clippedEnd) +
                    (row.logistics.kind === "stay" ? "" : " · Home by " + time(row.returnUtc)) + "."),
                node("p", "Outbound: " + minutes(row.outboundDriveSeconds == null ? null : row.outboundDriveSeconds / 60) +
                    " min · Return: " + minutes(row.returnDriveSeconds == null ? null : row.returnDriveSeconds / 60) +
                    " min driving."),
                node("p", "Usable event time: " + minutes(observingMinutes) + " min · Versus home: " +
                    minutes(gain) + " min" + (replay.simulated ? " · Preference quality difference: " +
                        (paired.status === "supported" ? decimal(paired.difference) : "Unknown") : "") + "."));
            const spans = eventIntervals(row, limits);
            if (spans.length) card.append(node("p", "Supported usable intervals: " +
                spans.map(([from, to]) => time(from) + " to " + time(to)).join("; ") + "."));
            const codes = [...new Set([...details.reasons.map(reason => reason.code), ...row.reasons,
                ...row.logistics.reasons.filter(reason => reason !== "MEETS_CONTINUOUS_MINIMUM")])];
            if (codes.length) card.append(node("p", "Limits and gaps: " + reasonsText(codes) + "."));
        }
        cards.append(card);
    }
    const evidence = node("details");
    evidence.append(node("summary", "Decision and source evidence"),
        node("p", "Decision " + time(options.decisionUtc) + " · Return deadline " + time(options.returnDeadlineUtc) +
            " · Newfoundland time (America/St_Johns)."),
        node("p", options.target + " · " + options.mode + " · " + options.model),
        node("p", "Snapshot " + result.snapshotId + " · Preferences " + result.preferenceId));
    for (const group of options.scenarioPlans) {
        evidence.append(node("p", group.scenarioId + " · Scenario weight " + group.weight + " · " +
            Object.entries(group.snapshots).map(([site, snapshot]) => site + " " + snapshot).join(" · ")));
        for (const rejection of group.audit) {
            evidence.append(node("p", "Rejected " + (rejection.site ?? "scenario input") +
                " · " + reasonsText([rejection.reason])));
        }
    }
    container.append(cards, evidence);
}

const CONTROLS = [
    ["goalMinutes", "Goal scale (min)", 0.01, 0.01, 1],
    ["strictness", "Cloud strictness (p)", 0, 0.1, 1],
    ["delayWeight", "Delay weight per hour", 0, 0.01, 1],
    ["hourlyEffort", "Drive cost per hour", 0, 0.01, 1],
    ["regretWeight", "Regret weight", 0, 0.01, 1],
    ["maxOutboundDriveSeconds", "Outbound cap (min)", 0, 1, 60],
];

function retainedCloudEvidence(cloud) {
    const evidence = node("details", null, {class: "trip-retained-context"});
    const content = node("div");
    evidence.append(node("summary", "Retained weather context"), content);
    let status;
    let timer;
    const refresh = () => {
        clearTimeout(timer);
        const remaining = cloud?.expires * 1000 - Date.now();
        const next = Number.isFinite(remaining) && remaining > 0 ? cloud.status : "unavailable";
        if (next !== status) {
            status = next;
            content.replaceChildren();
            if (status !== "available" && status !== "masked") {
                content.append(node("p", "The fixed Whitbourne cloud frame is unavailable."));
            } else {
                const value = status === "masked" ? "Masked" : cloud.value.toFixed(1) + cloud.units;
                content.append(node("p", cloud.site + " · " + cloud.model + " · " + cloud.statistic),
                    node("p", value + " · Total cloud cover · Valid " + time(cloud.valid), {id: "trip-retained-cloud-value"}),
                    node("p", "Run " + time(cloud.initialization) + " · Received " + time(cloud.receipt) +
                        " · Complete " + time(cloud.completeReceipt) + " · Cutoff " + time(cloud.cutoff)),
                    node("p", "Revision " + cloud.revision + " · Cell " + cloud.cellId + " · Digest " + cloud.digest),
                    node("p", "This historical provider sample is separate from the simulated event and preference scores."));
            }
        }
        if (status === "available" || status === "masked") {
            timer = setTimeout(refresh, Math.min(Math.ceil(remaining), 2_147_483_647));
        }
    };
    return {evidence, refresh};
}

export function createTripView(payload) {
    const replay = prepareTripReplay(payload);
    return container => {
        const section = node("section", null, {class: "trip-preference-view"});
        section.append(node("h2", "Trip preference replay"),
            node("p", replay.simulated
                ? "Synthetic v3 cloud-power preference scores. Binary event checks appear separately." +
                    (replay.outboundOnly ? " The 20:15 example charges outbound driving only." :
                        " Effort uses both driving legs.")
                : "Replay evidence and event checks. Effort uses both driving legs. A v4 recommendation requires resolved, paired evidence."));
        if (replay.outboundOnly) section.append(node("p",
            "Try Long to give extra observing time and clearer conditions more weight. Quick prices the drive higher."));
        const controls = node("fieldset", null, {class: "trip-preference-controls"});
        controls.append(node("legend", "Preferences"));
        const results = node("div");
        const finding = node("p", null, {role: "status", id: "trip-preference-result"});
        const presets = Object.entries(TRIP_PRESETS).map(([name, values]) => {
            const button = node("button", name, {type: "button", "aria-pressed": "false"});
            button.addEventListener("click", () => applyPreset(values));
            controls.append(button);
            return {button, values};
        });
        const fields = CONTROLS.map(([key, label, min, step, unit]) => {
            const field = node("input", null, {type: "number", min, step, required: ""});
            const wrap = node("label", label + " ");
            wrap.append(field);
            controls.append(wrap);
            field.addEventListener("input", redraw);
            return {key, unit, field};
        });
        function redraw() {
            const invalid = fields.filter(({field}) => !field.validity.valid || !Number.isFinite(field.valueAsNumber));
            const preferences = Object.fromEntries(fields.map(({key, unit, field}) => [key, field.valueAsNumber * unit]));
            for (const {button, values} of presets) {
                button.setAttribute("aria-pressed", String(!invalid.length &&
                    fields.every(({key}) => values[key] === preferences[key])));
            }
            if (invalid.length) {
                results.replaceChildren();
                finding.textContent = "Enter a valid value for each preference to compare alternatives.";
                return;
            }
            renderResults(results, finding, replay, compareTripReplay(replay, preferences));
        }
        function applyPreset(values) {
            fields.forEach(({key, unit, field}) => { field.value = values[key] / unit; });
            redraw();
        }
        applyPreset(TRIP_PRESETS.Quick);
        const retained = retainedCloudEvidence(payload.retainedCloud);
        section.append(finding, controls, results, retained.evidence);
        container.replaceChildren(section);
        retained.refresh();
        return retained.refresh;
    };
}
