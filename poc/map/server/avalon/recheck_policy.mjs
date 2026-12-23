import {rankCachedTrips} from "./trip_ranking.mjs";

const HOUR = 3600;
const EPSILON = 1e-12;
const POLICY = "switch";
const HOME = "home";
const ABORT = "abort";
const secondsBetween = (start, end) => (Date.parse(end) - Date.parse(start)) / 1000;
const mean = (rows, value) => {
    const total = rows.reduce((sum, row) => sum + row.weight, 0);
    return rows.filter(row => row.weight > 0)
        .reduce((sum, row) => sum + value(row) * (row.weight / total), 0);
};

function itinerary(id, group, action, waitSeconds) {
    const status = action.status;
    const evidence = {access: status === "feasible" ? "verified_open" :
        status === "infeasible" ? "closed" : "unresolved"};
    if (status === "feasible") {
        Object.assign(evidence, {
            outboundDriveSeconds: (action.approach.drivingMs + (action.onward?.drivingMs ?? 0)) / 1000,
            returnDriveSeconds: action.returning.drivingMs / 1000,
            returnUtc: action.homeArrivalAt,
            readyUtc: action.observing?.startAt ?? action.homeArrivalAt,
            observingEndUtc: action.observing?.endAt ?? action.homeArrivalAt,
        });
    }
    return {id, group, waitSeconds, evidence, reasons: action.reasons};
}

/** Project one #733 stop clock plus the original fixed departures into #731 evidence. */
export function recheckAlternatives(routes, at = routes.adaptive.firstRecheck?.at) {
    const stop = routes.adaptive.rechecks.find(row => Date.parse(row.at) === Date.parse(at));
    const alternatives = routes.fixedDepartures.flatMap(row => row.actions.map(action =>
        itinerary(`direct:${row.departAt}:${action.branchId}`, "original", action,
            secondsBetween(routes.decisionAt, row.departAt))));
    if (stop) {
        const dwell = secondsBetween(stop.support.occupiedFrom, stop.at);
        for (const action of stop.actions) {
            alternatives.push(itinerary(action.branchId, "stop", action, dwell));
        }
        const abort = {...stop.support.abort, status: stop.support.status, reasons: stop.support.reasons};
        alternatives.push(itinerary(ABORT, "stop", abort, dwell));
    }
    return {at: stop?.at ?? null, alternatives};
}

function signal(history, at, table) {
    if (!history || Date.parse(history.cutoff) !== Date.parse(at)) return "absent";
    const support = history.support.find(item => item.feed === table.feed);
    if (!support?.snapshot) return support?.reasons.includes("expired") ? "stale" : "absent";
    if (support.snapshot.snapshot_id === table.previousSnapshot ||
        support.reasons.includes("validity_ended_before_session")) return "stale";
    if (!(support.arrival && support.setup && support.continuous)) return "uninformative";
    return Object.hasOwn(table.bySnapshot, support.snapshot.snapshot_id)
        ? table.bySnapshot[support.snapshot.snapshot_id] : "uninformative";
}

/** Select a declared action using only Replay.history and frozen route evidence. */
export function chooseRecheckAction({history, at, alternatives, table, maxOutboundDriveSeconds}) {
    const observed = signal(history, at, table);
    const desired = Object.hasOwn(table.actions, observed) ? table.actions[observed] : table.actions.uninformative;
    const supported = id => alternatives.some(option =>
        option.id === id && option.group === "stop" && option.evidence.access === "verified_open" &&
        option.evidence.outboundDriveSeconds <= maxOutboundDriveSeconds);
    // A common stop is usable only if its unconditional return is supported.
    const actionId = !supported(ABORT) ? null : supported(desired) ? desired : ABORT;
    return {signal: observed, actionId};
}

function theirOutcome(alternative, outcomes) {
    const outcome = outcomes.get(alternative.id) ?? {};
    // The selected continuation and the same fixed continuation share unknown quality.
    const quality = outcome.qualityIntervals != null ? {qualityIntervals: outcome.qualityIntervals} : {
        qualityScoreBounds: outcome.qualityScoreBounds,
        sharedQualityId: outcome.sharedQualityId ?? `action:${alternative.id}`,
    };
    return {...alternative.evidence, ...quality, intervals: outcome.intervals};
}

function bestFixed(candidates, comparisons) {
    const eligible = candidates.filter(candidate => candidate.eligibility === "eligible");
    const rivals = candidates.filter(candidate => candidate.eligibility !== "excluded");
    return eligible.filter(candidate => rivals.every(rival => {
        if (candidate.id === rival.id) return true;
        const pair = comparisons.find(({ids}) => ids.includes(candidate.id) && ids.includes(rival.id));
        return pair?.bounds != null &&
            (pair.ids[0] === candidate.id ? pair.bounds[0] : -pair.bounds[1]) >= -EPSILON;
    })).map(candidate => candidate.id);
}

/**
 * Replay a predeclared policy over complete joint cases. Each case retains its
 * member key, frozen stop alternatives, and same-world outcomes. Supply
 * weightBasis and explicit case weights only for a justified joint model.
 */
export function evaluateRecheckPolicy({cases, table, limits, decisionUtc, preferences, weightBasis = null}) {
    const weighted = weightBasis != null;
    const {hourlyWait = 0, maxOutboundDriveSeconds} = preferences;
    if (!Number.isFinite(hourlyWait) || hourlyWait < 0) throw new RangeError("Invalid hourly wait cost");
    if (!cases.length || (weighted && (typeof weightBasis !== "string" || !weightBasis.trim() ||
        cases.some(row => !Number.isFinite(row.weight) || row.weight < 0) ||
        !cases.some(row => row.weight > 0)))) throw new RangeError("Expected cases and a supported joint weighting");
    if (new Set(cases.map(row => row.id)).size !== cases.length ||
        cases.some(row => typeof row.memberId !== "string" || !row.memberId)) {
        throw new RangeError("Expected distinct case IDs and retained member IDs");
    }
    const tableActions = ["stale", "absent", "uninformative"];
    if (tableActions.some(key => !Object.hasOwn(table.actions, key))) {
        throw new RangeError("Declare the stale, absent and uninformative actions");
    }

    const clocks = new Set(cases.filter(row => row.at != null).map(row => Date.parse(row.at)));
    if (clocks.size > 1 || clocks.has(NaN)) throw new RangeError("Expected one common recheck clock");
    const fixed = new Map([[HOME, "original"]]);
    const prepared = cases.map(row => {
        const {history, at, alternatives} = row;
        const {actionId, signal} = chooseRecheckAction({history, at, alternatives, table, maxOutboundDriveSeconds});
        const stopWaits = new Set(row.alternatives.filter(option => option.group === "stop")
            .map(option => option.waitSeconds));
        if (stopWaits.size > 1) throw new RangeError("Stop alternatives must share the same dwell");
        const options = new Map([[HOME, {id: HOME, group: "original", waitSeconds: 0, evidence: {
            access: "verified_open", readyUtc: limits.eventStartUtc, observingEndUtc: limits.eventEndUtc,
        }}]]);
        for (const option of row.alternatives) {
            if (options.has(option.id) || option.id === POLICY || !["stop", "original"].includes(option.group) ||
                (fixed.has(option.id) && fixed.get(option.id) !== option.group) ||
                !Number.isFinite(option.waitSeconds) || option.waitSeconds < 0) {
                throw new RangeError("Expected unique alternatives with consistent comparison groups and known wait");
            }
            options.set(option.id, option);
            fixed.set(option.id, option.group);
        }
        return {...row, options, actionId, signal, weight: weighted ? row.weight : null};
    });
    const ids = [POLICY, ...fixed.keys()];
    const plans = ids.map(id => ({id, kind: id === HOME ? "home" : "away"}));
    const ranked = rankCachedTrips({plans, limits, decisionUtc, preferences, scenarios: prepared.map(row => {
        const outcomes = new Map(Object.entries(row.outcomes));
        return {id: row.id, weight: row.weight ?? 1, byPlan: Object.fromEntries(ids.map(id => {
            const option = row.options.get(id === POLICY ? row.actionId : id);
            return [id, option ? theirOutcome(option, outcomes) : null];
        }))};
    })});

    const relevant = prepared.filter(row => row.weight !== 0);
    const candidates = ranked.candidates.map(candidate => {
        const {planId: id} = candidate;
        const rows = candidate.rows.map((row, index) => {
            const replay = prepared[index];
            const actionId = id === POLICY ? replay.actionId : id;
            const option = replay.options.get(actionId);
            const waitSeconds = option?.waitSeconds ?? null;
            const waitCost = waitSeconds == null ? null : hourlyWait * waitSeconds / HOUR;
            const netBounds = waitCost == null ? null : row.quality.bounds.map((quality, i) =>
                quality - waitCost - preferences.regretWeight * row.regretBounds[1 - i] -
                (preferences.hourlyEffort === 0 ? 0 : preferences.hourlyEffort * row.driveHoursBounds[1 - i]));
            return {...row, memberId: replay.memberId, weight: replay.weight, actionId,
                routeReasons: option?.reasons ?? [], waitSeconds, waitCost, netBounds};
        });
        return {id, group: fixed.get(id), eligibility: candidate.eligibility, rows,
            meanDriveMinutesBounds: weighted ? [0, 1].map(i => mean(rows, row => row.driveHoursBounds[i] * 60)) : null,
            netBounds: weighted && candidate.eligibility === "eligible"
                ? [0, 1].map(i => mean(rows, row => row.netBounds[i])) : null};
    });
    const byId = new Map(candidates.map(candidate => [candidate.id, candidate]));
    const comparisons = ranked.comparisons.map(pair => {
        const ids = pair.planIds;
        const [left, right] = ids.map(id => byId.get(id));
        const rows = pair.rows.map((row, index) => {
            const a = left.rows[index];
            const b = right.rows[index];
            const comparable = a.eligibility === "eligible" && b.eligibility === "eligible";
            const net = !comparable ? null : a.actionId === b.actionId ? [0, 0] :
                row.net.map(value => value - a.waitCost + b.waitCost);
            return {...row, weight: a.weight, memberId: a.memberId, net};
        });
        const bounds = weighted && rows.filter(row => row.weight > 0).every(row => row.net)
            ? [0, 1].map(i => mean(rows, row => row.net[i])) : null;
        return {ids, rows, bounds};
    });
    const baseline = group => {
        const bestIds = weighted ? bestFixed(candidates.filter(candidate => candidate.group === group), comparisons) : [];
        const margins = comparisons.filter(pair => pair.ids[0] === POLICY && bestIds.includes(pair.ids[1]));
        return {bestIds, margins};
    };
    const stop = baseline("stop");
    const original = baseline("original");
    const margins = [...stop.margins, ...original.margins];
    const status = !weighted ? "conditional" :
        !stop.bestIds.length || !original.bestIds.length || margins.some(pair => !pair.bounds) ? "unresolved" :
        margins.every(pair => pair.bounds[0] > EPSILON) ? "switch-ahead" :
        margins.some(pair => pair.bounds[1] < -EPSILON) ? "switch-behind" : "no-strict-lead";
    return {weightBasis, status, stop, original, comparisons, candidates,
        decisions: prepared.map(({id, memberId, signal, actionId, weight}) => ({id, memberId, signal, actionId, weight})),
        memberWeights: weighted ? [...new Set(relevant.map(row => row.memberId))].map(memberId =>
            ({memberId, weight: mean(relevant, row => Number(row.memberId === memberId))})) : null};
}
