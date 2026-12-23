// Evaluate frozen timed plans against common limits without changing scenario weights.
const MILLISECONDS_PER_SECOND = 1000;
const UTC_TIMESTAMP = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?Z$/;
const QUALITY_BOUNDS = {pass: [1, 1], fail: [0, 0], unknown: [0, 1]};

function utc(value) {
    const time = Date.parse(value);
    if (typeof value !== "string" || !UTC_TIMESTAMP.test(value) || !Number.isFinite(time) ||
        new Date(time).toISOString().replace(/\.\d{3}Z$/, "Z") !== value.replace(/\.\d+Z$/, "Z")) {
        throw new RangeError("Expected a valid UTC timestamp ending in Z");
    }
    return time;
}

function seconds(value, label) {
    if (!Number.isFinite(value) || value < 0) {
        throw new RangeError(`${label} must be a finite, nonnegative number of seconds`);
    }
    return value;
}

function uniqueIds(entries, label) {
    if (!Array.isArray(entries)) throw new TypeError(`Expected an array of ${label}`);
    const ids = new Set();
    for (const {id} of entries) {
        if (typeof id !== "string" || !id.trim() || ids.has(id)) {
            throw new RangeError(`Expected a unique, nonempty ${label} ID`);
        }
        ids.add(id);
    }
    return ids;
}

function observationIntervals(segments, start, end) {
    // Ordered, disjoint intervals distinguish blocked spans from uncovered spans.
    const guaranteed = [];
    const possible = [];
    let previousEnd = -Infinity;
    let cursor = start;
    for (const segment of segments) {
        const left = utc(segment.startUtc);
        const right = utc(segment.endUtc);
        if (left < previousEnd || right <= left || !["pass", "fail", "unknown"].includes(segment.status)) {
            throw new RangeError("Expected ordered, disjoint observation intervals with valid status");
        }
        previousEnd = right;
        const from = Math.max(start, left);
        const to = Math.min(end, right);
        if (from >= to) continue;
        if (cursor < from) possible.push([cursor, from]);
        if (segment.status === "pass") guaranteed.push([from, to]);
        if (segment.status !== "fail") possible.push([from, to]);
        cursor = to;
    }
    if (cursor < end) possible.push([cursor, end]);
    return {guaranteed, possible};
}

function mergeAdjacent(intervals) {
    const merged = [];
    for (const [start, end] of intervals) {
        const last = merged.at(-1);
        if (last?.[1] === start) last[1] = end;
        else merged.push([start, end]);
    }
    return merged;
}

function longestSeconds(intervals) {
    let longest = 0;
    for (const [start, end] of intervals) longest = Math.max(longest, end - start);
    return longest / MILLISECONDS_PER_SECOND;
}

function outcome(guaranteed, possible) {
    if (guaranteed) return "pass";
    return possible ? "unknown" : "fail";
}

function covers(intervals, contact) {
    return intervals.some(([start, end]) =>
        start <= contact.start && (contact.instant ? contact.start < end : contact.end <= end));
}

function observe(evidence, limits) {
    const {eventStart, eventEnd, minimumContinuousSeconds, contacts} = limits;
    const startKnown = evidence.readyUtc != null;
    const endKnown = evidence.observingEndUtc != null;
    const start = startKnown ? Math.max(eventStart, utc(evidence.readyUtc)) : eventStart;
    const end = endKnown ? Math.min(eventEnd, utc(evidence.observingEndUtc)) : eventEnd;
    const intervals = evidence.intervals ?? [];
    if (!Array.isArray(intervals)) throw new TypeError("Expected an array of observation intervals");
    const spans = observationIntervals(intervals, start, end);
    const guaranteed = startKnown && endKnown ? mergeAdjacent(spans.guaranteed) : [];
    const possible = mergeAdjacent(spans.possible);
    const lowerSeconds = longestSeconds(guaranteed);
    const upperSeconds = longestSeconds(possible);
    const continuity = {
        lowerSeconds,
        upperSeconds,
        status: outcome(lowerSeconds >= minimumContinuousSeconds, upperSeconds >= minimumContinuousSeconds),
    };
    const contactResults = contacts.map(contact => ({
        id: contact.id,
        status: outcome(covers(guaranteed, contact), covers(possible, contact)),
    }));

    const checks = [continuity, ...contactResults];
    const observation = outcome(
        checks.every(check => check.status === "pass"),
        checks.every(check => check.status !== "fail"),
    );
    return {continuity, contacts: contactResults, observation};
}

function evaluateRow(plan, scenario, evidence, limits) {
    const reasons = [];
    const home = plan.kind === "home";
    const access = evidence.access ?? "unknown";
    if (!["open", "verified_open", "closed", "unknown", "unresolved", "stale"].includes(access)) {
        throw new RangeError("Invalid access status");
    }
    if (access === "closed") reasons.push({code: "ACCESS_CLOSED", status: "excluded"});
    if (["unknown", "unresolved", "stale"].includes(access)) {
        reasons.push({code: access === "stale" ? "ACCESS_STALE" : "ACCESS_UNKNOWN", status: "unresolved"});
    }

    if (!home) {
        const outbound = evidence.outboundDriveSeconds;
        if (outbound == null) reasons.push({code: "OUTBOUND_DRIVE_UNKNOWN", status: "unresolved"});
        else if (seconds(outbound, "Outbound drive") > limits.maxOutboundDriveSeconds) {
            reasons.push({code: "OUTBOUND_CAP_EXCEEDED", status: "excluded"});
        }

        const returnUtc = evidence.returnUtc;
        if (returnUtc == null) reasons.push({code: "RETURN_TIME_UNKNOWN", status: "unresolved"});
        else if (utc(returnUtc) > limits.returnDeadline) {
            reasons.push({code: "RETURN_DEADLINE_MISSED", status: "excluded"});
        }
    }

    const eligibility = reasons.some(reason => reason.status === "excluded") ? "excluded" :
        reasons.length ? "unresolved" : "eligible";
    const observed = observe(evidence, limits);
    if (evidence.readyUtc == null || evidence.observingEndUtc == null) {
        reasons.push({code: "OBSERVING_WINDOW_UNKNOWN", status: "unknown"});
    }
    if (observed.continuity.status === "fail") {
        reasons.push({code: "CONTINUOUS_TIME_INSUFFICIENT", status: "fail"});
    } else if (observed.continuity.status === "unknown") {
        reasons.push({code: "CONTINUITY_UNRESOLVED", status: "unknown"});
    }
    for (const contact of observed.contacts) {
        if (contact.status !== "pass") {
            reasons.push({
                code: contact.status === "fail" ? "CONTACT_MISSED" : "CONTACT_UNRESOLVED",
                status: contact.status,
                contactId: contact.id,
            });
        }
    }
    return {
        planId: plan.id,
        scenarioId: scenario.id,
        weight: scenario.weight,
        eligibility,
        ...observed,
        qualityBounds: [...QUALITY_BOUNDS[observed.observation]],
        reasons,
    };
}

function prepareLimits(limits) {
    const eventStart = utc(limits.eventStartUtc);
    const eventEnd = utc(limits.eventEndUtc);
    if (eventEnd <= eventStart) throw new RangeError("Event window must have positive duration");
    const minimumContinuousSeconds = seconds(limits.minimumContinuousSeconds, "Minimum continuous duration");
    if (!minimumContinuousSeconds) throw new RangeError("Minimum continuous duration must be positive");
    const contacts = limits.contacts ?? [];
    uniqueIds(contacts, "contact");
    return {
        eventStart,
        eventEnd,
        minimumContinuousSeconds,
        maxOutboundDriveSeconds: seconds(limits.maxOutboundDriveSeconds, "Outbound cap"),
        returnDeadline: utc(limits.returnDeadlineUtc),
        contacts: contacts.map(contact => {
            const instant = contact.atUtc != null;
            if (instant && (contact.startUtc != null || contact.endUtc != null)) {
                throw new RangeError("Contact must be an instant or a window");
            }
            const start = utc(instant ? contact.atUtc : contact.startUtc);
            const end = instant ? start : utc(contact.endUtc);
            if (start < eventStart || start >= eventEnd || end > eventEnd || (!instant && end <= start)) {
                throw new RangeError("Contact must be inside the event");
            }
            return {id: contact.id, start, end, instant};
        }),
    };
}

export function evaluateTripLimits({plans, scenarios, limits}) {
    const planIds = uniqueIds(plans, "plan");
    uniqueIds(scenarios, "scenario");
    if (plans.filter(plan => plan.kind === "home").length !== 1 ||
        plans.some(plan => !["home", "away"].includes(plan.kind))) {
        throw new RangeError("Expected one home plan and only home or away plan kinds");
    }

    const preparedLimits = prepareLimits(limits);
    return scenarios.flatMap(scenario => {
        if (!Number.isFinite(scenario.weight) || scenario.weight < 0) {
            throw new RangeError("Scenario weights must be finite and nonnegative");
        }
        const byPlan = scenario.byPlan ?? {};
        if (typeof byPlan !== "object" || Array.isArray(byPlan) ||
            Object.keys(byPlan).some(id => !planIds.has(id))) {
            throw new RangeError("Scenario evidence must be keyed by known plan IDs");
        }
        return plans.map(plan => {
            const evidence = Object.hasOwn(byPlan, plan.id) ? byPlan[plan.id] : null;
            if (evidence != null && (typeof evidence !== "object" || Array.isArray(evidence))) {
                throw new TypeError("Plan evidence must be an object");
            }
            return evaluateRow(plan, scenario, evidence ?? {}, preparedLimits);
        });
    });
}
