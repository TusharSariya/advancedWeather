// Replay the access evidence known at one decision, using inclusive UTC bounds.
const STAGES = ["roadIn", "parked", "walkIn", "observing", "walkOut", "exit"];
const COMPONENTS = {
    roadIn: ["roadEndpoint", "outbound"],
    parked: ["parking", "both"],
    walkIn: ["walk", "outbound"],
    observing: ["observingPosition", "both"],
    walkOut: ["walk", "return"],
    exit: ["exit", "return"],
    gate: ["gate", "both"],
};

function timestamp(value) {
    if (typeof value !== "string" ||
        !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/.test(value)) return NaN;
    const time = Date.parse(value);
    const canonical = value.length === 20 ? value.replace(/Z$/, ".000Z") : value;
    return Number.isFinite(time) && new Date(time).toISOString() === canonical ? time : NaN;
}

function identifier(value) {
    return typeof value === "string" && value.trim().length > 0;
}

function occupancy(intervals, decision) {
    const times = Object.fromEntries(STAGES.map(stage => {
        const interval = intervals?.[stage];
        const [start, end] = Array.isArray(interval) && interval.length === 2 ? interval : [];
        return [stage, [timestamp(start), timestamp(end)]];
    }));
    if (!Object.values(times).every(([start, end]) => decision <= start && start <= end) ||
        times.roadIn[1] !== times.parked[0] || times.parked[0] > times.walkIn[0] ||
        times.walkIn[1] !== times.observing[0] || times.observing[0] >= times.observing[1] ||
        times.observing[1] !== times.walkOut[0] || times.walkOut[1] > times.parked[1] ||
        times.parked[1] !== times.exit[0]) return null;

    return {...times, gate: [times.parked[0], times.exit[1]]};
}

function recordTimes(record) {
    const released = timestamp(record.releasedAt);
    const received = timestamp(record.receivedAt);
    const start = timestamp(record.validFrom);
    const end = timestamp(record.validThrough);
    const expiry = timestamp(record.expiresAt);
    if (!(released <= received && start <= end && received <= expiry)) return null;
    return {released, start, end, expiry};
}

function fact(record) {
    if (!["allowed", "closed", "unknown"].includes(record.permission) ||
        !["allowed", "closed", "unknown"].includes(record.season) ||
        !["not_required", "confirmed", "unavailable", "unknown"].includes(record.reservation)) return null;

    if (record.permission === "closed" || record.season === "closed" ||
        record.reservation === "unavailable") return {denied: true};
    if (record.permission === "unknown" || record.season === "unknown" ||
        record.reservation === "unknown") return {};

    if (record.component !== "gate") return {allowed: true};
    const from = timestamp(record.permittedFrom);
    const through = timestamp(record.permittedThrough);
    return from <= through ? {allowed: true, from, through} : null;
}

function knownRecords(records, decision) {
    const released = records.filter(record =>
        !(timestamp(record.releasedAt) > decision || timestamp(record.receivedAt) > decision));
    const counts = new Map();
    for (const {id} of released) counts.set(id, (counts.get(id) ?? 0) + 1);
    const known = [];
    let incomplete = false;
    for (const record of released) {
        const times = recordTimes(record);
        const claim = fact(record);
        if (!(times && claim && identifier(record.id) && counts.get(record.id) === 1 &&
            identifier(record.sourceId) && Number.isSafeInteger(record.revision) && record.revision > 0)) {
            incomplete = true;
            continue;
        }
        known.push({...record, ...times, claim});
    }
    const byId = new Map(known.map(record => [record.id, record]));
    const superseded = new Set();
    for (const record of known) {
        const previous = byId.get(record.supersedes);
        if (previous && previous.sourceId === record.sourceId && previous.direction === record.direction &&
            previous.vehicle === record.vehicle && previous.revision < record.revision &&
            previous.released <= record.released) superseded.add(previous.id);
    }
    return {current: known.filter(record => !superseded.has(record.id)), incomplete};
}

function checkInterval(records, decision, [start, end], stage) {
    const {current, incomplete} = knownRecords(records, decision);
    const allowed = [];
    const denied = [];
    const stale = new Set();
    const uncertain = new Set();
    let staleDenial = false;
    for (const record of current) {
        const left = Math.max(start, record.start);
        const right = Math.min(end, record.end);
        if (left > right) {
            stale.add(record.id);
            continue;
        }
        const {claim, id} = record;
        const openFrom = Math.max(left, claim.from ?? left);
        const openThrough = Math.min(right, claim.through ?? right);
        const blocks = claim.denied || (claim.allowed && (left < openFrom || right > openThrough));
        if (record.expiry < right) {
            stale.add(id);
            staleDenial ||= blocks;
            continue;
        }
        if (claim.denied) denied.push({id, start: left, end: right});
        if (claim.allowed) {
            if (left < openFrom) denied.push({id, start: left, end: Math.min(right, openFrom - 1)});
            if (right > openThrough) denied.push({id, start: Math.max(left, openThrough + 1), end: right});
            if (openFrom <= openThrough) allowed.push({id, start: openFrom, end: openThrough});
        } else if (!claim.denied) {
            uncertain.add(id);
        }
    }

    const recordIds = [...new Set([
        ...allowed.map(range => range.id), ...denied.map(range => range.id), ...stale, ...uncertain,
    ])].sort();
    if (denied.some(block => allowed.some(open => block.start <= open.end && open.start <= block.end))) {
        return {status: "unresolved", reason: "CONFLICTING_EVIDENCE", recordIds};
    }
    if (denied.length) {
        const reason = stage === "gate" && denied.some(block => block.end === end)
            ? "GATE_RETURN_BLOCKED" : "ACCESS_CLOSED";
        return {status: "closed", reason, recordIds};
    }
    if (!incomplete && !staleDenial && allowed.some(open => open.start === start && open.end === end)) {
        return {status: "verified_open", reason: "ACCESS_VERIFIED", recordIds};
    }
    const reason = !incomplete && (stale.size || allowed.length) ? "STALE_EVIDENCE" : "UNKNOWN_ACCESS";
    return {status: "unresolved", reason, recordIds};
}

export function evaluateSiteAccess(document, visit) {
    const {candidateId, components, evidenceMode, records, schemaVersion} = document ?? {};
    const decision = timestamp(visit?.decisionAt);
    const vehicle = visit?.vehicle;
    const intervals = occupancy(visit?.occupancy, decision);
    const bases = evidenceMode === "simulation" ? ["simulated"] : ["official_notice", "operator_confirmation"];
    if (!["simulation", "retained"].includes(evidenceMode) || schemaVersion !== 1 ||
        !identifier(candidateId) || candidateId !== visit?.candidateId ||
        !identifier(vehicle) || !intervals || !Array.isArray(records)) {
        return {status: "unresolved", reasons: ["INVALID_ACCESS_INPUT"], segments: []};
    }

    const segments = Object.entries(COMPONENTS).map(([stage, [component, direction]]) => {
        const segmentId = components?.[component] ?? null;
        const interval = intervals[stage];
        const matching = records.filter(record =>
            record?.candidateId === candidateId && segmentId === record.segmentId && identifier(segmentId) &&
            record.component === component && record.vehicle === vehicle &&
            bases.includes(record.basis) &&
            (record.direction === direction || record.direction === "both"));
        return {
            stage, component, segmentId, direction,
            start: new Date(interval[0]).toISOString(),
            end: new Date(interval[1]).toISOString(),
            ...checkInterval(matching, decision, interval, stage),
        };
    });
    const issues = segments.filter(segment => segment.status !== "verified_open");
    const status = issues.some(segment => segment.status === "closed") ? "closed" :
        issues.length ? "unresolved" : "verified_open";
    const reasons = issues.length ? [...new Set(issues.map(segment => segment.reason))] : ["ACCESS_VERIFIED"];
    return {candidateId, vehicle, evidenceMode, status, reasons, segments};
}
