import {planTripWindows} from "./trip_windows.mjs";

const METHODS = ["visual", "camera", "telescope"];
const PATH_KEYS = ["family", "provider", "model", "initialization", "revision", "statistic", "trackId"];
const DIRECTIONAL = "avalon-directional-replay/v1";
const STIPULATED = "avalon-stipulated-visibility/v1";
const id = value => typeof value === "string" && value.trim().length > 0;
const iso = time => new Date(time).toISOString();

function utc(value) {
    if (typeof value !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?Z$/.test(value)) return NaN;
    const time = Date.parse(value);
    return Number.isFinite(time) && iso(time) === value.replace(/(?:\.(\d+))?Z$/,
        (_, fraction = "") => "." + fraction.padEnd(3, "0") + "Z") ? time : NaN;
}

function visibleRecords({traces, scenario, sites, target, model, decision}) {
    const records = [];
    const audit = [];
    for (const trace of traces.filter(row => row.scenario === scenario.id && row.target === target)) {
        const {site, snapshot} = trace;
        const reject = (reason, validUtc = null, instrument = null) =>
            audit.push({site, snapshot, reason, validUtc, instrument});
        if (!sites.has(site)) continue;
        if (![DIRECTIONAL, STIPULATED].includes(trace.version) ||
            (trace.version === STIPULATED && trace.evidence_kind !== "simulation")) {
            reject("UNSUPPORTED_TRACE");
            continue;
        }
        if (!id(snapshot) || !Array.isArray(trace.rows)) {
            reject("MISSING_TRACE_FIELDS");
            continue;
        }
        for (const row of trace.rows) {
            const weather = row.weather;
            const validUtc = row.valid_utc ?? null;
            const start = utc(validUtc);
            const release = utc(weather?.release_utc);
            const receipt = utc(weather?.receipt_utc);
            const complete = utc(weather?.complete_receipt_utc);
            const asOf = utc(weather?.cutoff_utc);
            if (![start, release, receipt, complete, asOf].every(Number.isFinite) ||
                utc(weather?.valid_utc) !== start || !id(weather?.model)) {
                reject("MISSING_OR_INVALID_SOURCE_TIMES", validUtc);
                continue;
            }
            if (complete > Math.min(decision, start) || weather.eligibility === "after_cutoff") {
                reject("AFTER_DECISION_CUTOFF", validUtc);
                continue;
            }
            if (snapshot !== scenario.snapshots[site] || weather.model !== model) {
                reject("INCOMPATIBLE_SNAPSHOT_OR_MODEL", validUtc);
                continue;
            }
            if ((trace.memberId ?? null) !== (scenario.memberId ?? null)) {
                reject("MEMBER_MISMATCH", validUtc);
                continue;
            }
            if (!(release <= receipt && receipt <= complete && complete <= asOf &&
                asOf <= decision && weather.eligibility === "available")) {
                reject("INCOMPATIBLE_SOURCE_TIMING", validUtc);
                continue;
            }
            if (!Array.isArray(row.methods) || row.methods.length === 0) {
                reject("MISSING_METHODS", validUtc);
                continue;
            }
            for (const method of row.methods) {
                const key = method.key;
                const instrument = method.method;
                const end = utc(key?.end_utc);
                if (!key || !METHODS.includes(instrument) ||
                    !["pass", "fail", "unknown"].includes(method.status) ||
                    key.snapshot !== snapshot || key.site !== site || key.target !== target ||
                    key.scenario !== scenario.id || key.instrument !== instrument ||
                    utc(key.start_utc) !== start || !(start <= end) ||
                    (trace.version === DIRECTIONAL && (instrument === "camera" ? end <= start : end !== start)) ||
                    (trace.version === STIPULATED && (!id(trace.sourceId) || instrument === "camera" || start === end))) {
                    reject("INVALID_METHOD_RECORD", validUtc, instrument ?? null);
                    continue;
                }
                records.push({site, instrument, start, end, evidence: {
                    version: trace.version, kind: trace.evidence_kind, sourceId: trace.sourceId ?? snapshot,
                    memberId: trace.memberId ?? null, weather, method, horizon: row.horizon ?? null,
                    path: row.path ?? null, zenith: row.zenith ?? null,
                    lossAccounting: row.loss_accounting ?? null, supportGaps: row.support_gaps ?? [],
                }});
            }
        }
    }
    return {records, audit};
}

function weatherPath(scenario, model, decision, audit) {
    const {path, pathIdentity, memberId} = scenario;
    if (!path) return null;
    const identity = path.identity;
    if (!identity || !pathIdentity || !id(memberId) || identity.trackId !== memberId ||
        identity.model !== model || path.weight !== scenario.weight ||
        !PATH_KEYS.every(key => identity[key] != null && identity[key] === pathIdentity[key]) ||
        !Array.isArray(path.records) || path.records.length === 0) {
        audit.push({reason: "INCOMPATIBLE_WEATHER_PATH"});
        return null;
    }
    if (!path.records.every(({source, run}) => {
        const [init, receipt, complete, expires] = [run?.initialization, run?.receipt, run?.completeReceipt,
            run?.expires].map(utc);
        const published = run?.published == null ? init : utc(run.published);
        return id(source) && run?.revision === identity.revision && run?.model === model &&
            init === utc(identity.initialization) && init <= published && published <= receipt &&
            receipt <= complete && complete <= decision && decision < expires;
    })) {
        audit.push({reason: "WEATHER_PATH_UNAVAILABLE_AT_DECISION"});
        return null;
    }
    return path;
}

function joinWindow(plan, instrument, records, path) {
    const window = plan.latest?.window;
    const start = utc(window?.startAt);
    const end = utc(window?.endAt);
    const matching = records.filter(row => row.site === plan.siteId && row.instrument === instrument &&
        (row.start === row.end ? start <= row.start && row.start < end :
            row.start < end && start < row.end &&
            (instrument !== "camera" || (start <= row.start && row.end <= end))));
    matching.sort((a, b) => a.start - b.start || a.end - b.end);
    const reasons = new Set();
    if (!window) reasons.add("NO_VERIFIED_WINDOW");
    else if (!matching.length) reasons.add("NO_MATCHING_METHOD_SUPPORT");
    // An exposure verdict describes the entire capture, without certifying each subspan.
    let intervals = matching.filter(row => row.evidence.version === STIPULATED).map(row => ({
        startUtc: iso(Math.max(start, row.start)), endUtc: iso(Math.min(end, row.end)),
        status: row.evidence.method.status,
    }));
    if (intervals.some((interval, index) => index > 0 &&
        interval.startUtc < intervals[index - 1].endUtc)) {
        reasons.add("OVERLAPPING_METHOD_SUPPORT");
        intervals = [];
    }
    let knownMs = 0;
    let usableMs = 0;
    for (const interval of intervals) {
        const length = utc(interval.endUtc) - utc(interval.startUtc);
        if (interval.status !== "unknown") knownMs += length;
        if (interval.status === "pass") usableMs += length;
    }
    const complete = window != null && knownMs === end - start;
    if (window && !complete) reasons.add("INCOMPLETE_METHOD_COVERAGE");
    const point = path?.points?.[plan.siteId];
    if (path && !Array.isArray(point?.samples)) reasons.add("MISSING_WEATHER_PATH_SITE");
    const samples = (Array.isArray(point?.samples) ? point.samples : []).filter(({interval, valid}) => {
        const [from, to] = Array.isArray(interval) ? interval.map(utc) : [];
        return to === utc(valid) && (from === to ? start <= from && from < end :
            from < to && from < end && start < to);
    });
    if (Array.isArray(point?.samples) && !samples.length && window) reasons.add("NO_MATCHING_WEATHER_SAMPLE");
    return {
        planId: plan.planId, siteId: plan.siteId, instrument, scenarioId: plan.scenarioId,
        readyUtc: window?.startAt ?? null, observingEndUtc: window?.endAt ?? null,
        returnUtc: window?.homeArrivalAt ?? null,
        outboundDriveSeconds: plan.latest?.outbound ? plan.latest.outbound.drivingMs / 1000 :
            plan.kind === "stay" ? 0 : null,
        access: window ? "open" : null,
        intervals, usableMinutes: complete ? usableMs / 60_000 : null,
        knownUsableMinutes: window ? usableMs / 60_000 : null,
        evidence: matching.map(row => row.evidence),
        hourlyWeather: path ? {identity: path.identity, records: path.records,
            position: point?.position ?? null, samples} : null,
        reasons: [...reasons],
    };
}

export function buildTripOptions({target, mode, model, routing, scenarios, traces}) {
    if (!id(target) || !id(model) || !METHODS.includes(mode) || !Array.isArray(traces) ||
        !Array.isArray(scenarios) || scenarios.length === 0 ||
        new Set(scenarios.map(scenario => scenario.id)).size !== scenarios.length) {
        throw new RangeError("Expected target, observing mode, model and unique shared scenarios");
    }
    const decision = utc(routing.decisionAt);
    const sites = new Set([routing.home.id, ...routing.sites.map(site => site.id)]);
    return {
        version: "avalon-trip-options/v1", origin: routing.home.id, target, mode, model,
        decisionUtc: iso(decision), returnDeadlineUtc: iso(utc(routing.returnBy)),
        scenarioPlans: scenarios.map(scenario => {
            if (!id(scenario.id) || !Number.isFinite(scenario.weight) || scenario.weight < 0 ||
                (scenario.memberId != null && !id(scenario.memberId)) || !scenario.snapshots) {
                throw new RangeError("Invalid shared trip scenario");
            }
            const planned = planTripWindows({...routing, scenario});
            const {records, audit} = visibleRecords({traces, scenario, sites, target, model, decision});
            const path = weatherPath(scenario, model, decision, audit);
            for (const site of sites) {
                if (!id(scenario.snapshots[site])) audit.push({site, reason: "MISSING_SITE_SNAPSHOT"});
            }
            const evidence = planned.plans.flatMap(plan =>
                METHODS.map(instrument => ({...joinWindow(plan, instrument, records, path), weight: scenario.weight})));
            const home = evidence.find(row => row.siteId === routing.home.id && row.instrument === mode);
            return {
                ...planned, weight: scenario.weight, memberId: scenario.memberId ?? null,
                snapshots: scenario.snapshots, audit, evidence: evidence.map(row => ({
                    ...row, gainOverHomeMinutes: row.instrument === mode &&
                        home.usableMinutes != null && row.usableMinutes != null
                        ? row.usableMinutes - home.usableMinutes : null,
                })),
            };
        }),
        logistics: {home: routing.home, sites: routing.sites, graph: routing.graph},
    };
}
