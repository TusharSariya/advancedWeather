import {evaluateSiteAccess} from "./site_access.mjs";
import {findTimedPaths} from "./timed_paths.mjs";

const MINUTE = 60_000;
const DAY = 1440 * MINUTE;
const iso = value => new Date(value).toISOString();
const phase = value => Number.isSafeInteger(value) && value >= 0 && value <= DAY;
const id = value => typeof value === "string" && value.trim().length > 0;
const PHASES = ["parkingMs", "walkInMs", "setupMs", "cooldownMs", "packingMs", "walkOutMs", "exitMs"];

function utc(value) {
    if (typeof value !== "string" ||
        !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/.test(value)) return NaN;
    const time = Date.parse(value);
    return Number.isFinite(time) && iso(time) === value.replace(/:(\d\d)Z$/, ":$1.000Z") ? time : NaN;
}

// Scope each request to its declared directed road leg. A detour cannot
// stand in for the shared approach, an onward branch or the abort.
function roadLeg(graph, byId, edgeIds, from, to) {
    let node = from;
    const visited = new Set([from]);
    const edges = Array.isArray(edgeIds) ? edgeIds.map(edgeId => byId.get(edgeId)) : [];
    if (!edges.length) throw new RangeError("A directed leg must declare road edges");
    for (const edge of edges) {
        if (edge?.kind !== "road" || edge.from !== node || visited.has(edge.to) ||
            !phase(edge.durationMs) || edge.durationMs === 0) {
            throw new RangeError("Invalid ordered directed road leg");
        }
        node = edge.to;
        visited.add(node);
    }
    if (node !== to) throw new RangeError("Directed leg endpoints do not match");
    return {graph: {...graph, edges}, from, to};
}

function routeAt(leg, departure, decisionAt, deadline) {
    if (departure > deadline) return {status: "infeasible", reasons: ["AFTER_SEARCH_WINDOW"], excluded: []};
    const result = findTimedPaths(leg.graph, {
        decisionAt,
        outbound: {from: leg.from, to: leg.to, departAt: iso(departure), latestArrivalAt: iso(deadline)},
    }).outbound;
    return {
        status: result.status === "feasible" ? "feasible" :
            result.status === "excluded" ? "infeasible" : "confirmation_required",
        route: result.status === "feasible" ? result.routes[0] : null,
        reasons: [...new Set(result.status === "modeled" ? ["STATIC_ROUTE_ONLY"] :
            result.exclusions.map(issue => issue.reason))],
        excluded: result.exclusions,
    };
}

function accessAt(site, decisionAt, {arrival, walkStart, setupStart, teardown, parkedUntil, exitAt}) {
    return evaluateSiteAccess(site.access, {
        decisionAt, candidateId: site.id, vehicle: site.vehicle,
        occupancy: {
            roadIn: [arrival, arrival].map(iso),
            parked: [arrival, parkedUntil].map(iso),
            walkIn: [walkStart, setupStart].map(iso),
            observing: [setupStart, teardown].map(iso),
            walkOut: [teardown, parkedUntil].map(iso),
            exit: [parkedUntil, exitAt].map(iso),
        },
    });
}

function branchAt(branch, departure, approach, context, atStop) {
    const {decisionAt, deadline, gapStart, gapEnd, minimumMs} = context;
    const {site, onward, returning} = branch;
    const action = {branchId: site.id, choiceAt: iso(departure), status: "infeasible", reasons: []};
    const route = routeAt(onward, atStop ? departure : departure + approach.route.elapsedMs, decisionAt, deadline);
    if (!route.route) return {...action, status: route.status, reasons: route.reasons, excluded: route.excluded};

    const arrival = utc(route.route.arrivedAt);
    const walkStart = arrival + site.parkingMs;
    const setupStart = walkStart + site.walkInMs;
    const ready = setupStart + site.setupMs + site.cooldownMs;
    const start = Math.max(ready, gapStart);
    action.readyAt = iso(ready);
    action.gapCapacityMs = Math.max(0, gapEnd - start);
    if (action.gapCapacityMs < minimumMs) return {...action, reasons: ["INSUFFICIENT_GAP"]};

    const reasons = new Set();
    // Evaluate each qualifying finish. The next later finish can have a
    // different return closure or gate constraint than the one before it.
    const earliest = start + minimumMs;
    for (let finish = gapEnd; ; finish = Math.max(earliest, finish - MINUTE)) {
        const teardown = finish + site.packingMs;
        const parkedUntil = teardown + site.walkOutMs;
        const exitAt = parkedUntil + site.exitMs;
        const access = accessAt(site, decisionAt, {arrival, walkStart, setupStart, teardown, parkedUntil, exitAt});
        const back = routeAt(returning, exitAt, decisionAt, deadline);
        if (access.status === "verified_open" && back.route) {
            const drivingMs = approach.route.drivingMs + route.route.drivingMs + back.route.drivingMs;
            return {
                ...action, status: "feasible", reasons: [...reasons].sort(),
                observing: {startAt: iso(start), endAt: iso(finish), durationMs: finish - start},
                exitAt: iso(exitAt), homeArrivalAt: back.route.arrivedAt, drivingMs,
                approach: approach.route, onward: route.route, returning: back.route,
                parkedAt: iso(arrival), setupAt: iso(setupStart), packAt: iso(finish), access,
            };
        }
        if (access.status !== "verified_open") access.reasons.forEach(reason => reasons.add(reason));
        if (!back.route) {
            reasons.add("RETURN_NOT_FEASIBLE");
            back.reasons.forEach(reason => reasons.add(reason));
        }
        if (access.status !== "closed" && back.status !== "infeasible") action.status = "confirmation_required";
        if (finish === earliest) break;
    }
    return {...action, reasons: [...reasons].sort()};
}

function stopAt(stop, departure, approach, abort, {decisionAt, deadline}) {
    const arrival = utc(approach.route.arrivedAt);
    const occupancy = {
        arrival, walkStart: arrival, setupStart: arrival, teardown: departure,
        parkedUntil: departure, exitAt: departure,
    };
    const access = accessAt(stop, decisionAt, occupancy);
    const back = routeAt(abort, departure, decisionAt, deadline);
    const reasons = [];
    if (access.status !== "verified_open") reasons.push("STOP_ACCESS_UNVERIFIED", ...access.reasons);
    if (!back.route) reasons.push("ABORT_NOT_FEASIBLE", ...back.reasons);
    return {
        status: reasons.length ? "withheld" : "feasible", reasons,
        occupiedFrom: iso(arrival), occupiedThrough: iso(departure), access,
        abort: back.route ? {
            departAt: iso(departure), homeArrivalAt: back.route.arrivedAt,
            drivingMs: approach.route.drivingMs + back.route.drivingMs, approach: approach.route, returning: back.route,
        } : null,
    };
}

export function planRecheckRoutes(input) {
    const {decisionAt, graph, home, stop, branches, minimumMs, fixedDepartures} = input;
    const decision = utc(decisionAt);
    const deadline = utc(input.returnBy);
    const gapStart = utc(input.gap?.startAt);
    const gapEnd = utc(input.gap?.endAt);
    if (!(decision <= gapStart && gapStart < gapEnd && gapEnd <= deadline && deadline - decision <= DAY) ||
        !phase(minimumMs) || !minimumMs || !id(home) || !id(stop?.node) || stop.node === home ||
        !phase(stop.dwellMs) || !stop.dwellMs || !Array.isArray(branches) || branches.length !== 2 ||
        !branches.every(({site} = {}) => id(site?.id) && PHASES.every(key => phase(site[key]))) ||
        branches[0].site.id === branches[1].site.id || !Array.isArray(fixedDepartures) ||
        !fixedDepartures.every(value => decision <= utc(value) && utc(value) <= deadline) ||
        !id(graph?.version) || !["simulation", "retained", "static_model"].includes(graph.evidenceMode) ||
        !Array.isArray(graph.edges) || !Array.isArray(graph.vertices) || !graph.vertices.every(id) ||
        new Set(graph.vertices).size !== graph.vertices.length ||
        !graph.edges.every(edge => id(edge?.id) && graph.vertices.includes(edge.from) && graph.vertices.includes(edge.to))) {
        throw new RangeError("Invalid recheck inputs or time bounds");
    }
    if (graph.evidenceMode !== "static_model" && [stop, ...branches.map(({site}) => site)]
        .some(site => site.access && site.access.evidenceMode !== graph.evidenceMode)) {
        throw new RangeError("Route and access evidence modes must agree");
    }
    const byId = new Map(graph.edges.map(edge => [edge.id, edge]));
    if (byId.size !== graph.edges.length) throw new RangeError("Duplicate road edge IDs");
    const leg = (edges, from, to) => roadLeg(graph, byId, edges, from, to);
    const shared = leg(stop.approachEdges, home, stop.node);
    const abort = leg(stop.abortEdges, stop.node, home);
    const choices = branches.map(({site, onwardEdges, returnEdges}) => ({
        site,
        onward: leg(onwardEdges, stop.node, site.access?.components?.roadEndpoint),
        returning: leg(returnEdges, site.access?.components?.exit, home),
    }));
    const context = {decisionAt, deadline, minimumMs, gapStart, gapEnd};
    function fromHome(departure) {
        const approach = routeAt(shared, departure, decisionAt, deadline);
        return choices.map(branch => approach.route ? branchAt(branch, departure, approach, context, false) :
            {branchId: branch.site.id, choiceAt: iso(departure), status: approach.status, reasons: approach.reasons});
    }

    const latestHome = new Map();
    for (let at = decision; at <= gapEnd - minimumMs; at += MINUTE) {
        for (const action of fromHome(at)) if (action.status === "feasible") latestHome.set(action.branchId, action);
    }
    const fixed = fixedDepartures.map(value => ({departAt: iso(utc(value)), actions: fromHome(utc(value))}));
    const approach = routeAt(shared, decision, decisionAt, deadline);
    const latestStop = new Map();
    const rechecks = [];
    let adaptiveReasons = ["SHARED_APPROACH_UNAVAILABLE", ...approach.reasons];
    if (approach.route) {
        const first = utc(approach.route.arrivedAt) + stop.dwellMs;
        adaptiveReasons = ["STOP_DWELL_AFTER_RETURN_DEADLINE"];
        for (let at = first; at <= deadline; at += MINUTE) {
            const support = stopAt(stop, at, approach, abort, context);
            const estimated = choices.map(branch => branchAt(branch, at, approach, context, true));
            const feasible = estimated.filter(action => action.status === "feasible");
            const actions = support.status === "feasible" ? estimated : estimated.map(action => ({
                branchId: action.branchId, choiceAt: action.choiceAt, status: "withheld",
                reasons: [...new Set([...support.reasons, ...action.reasons])],
            }));
            if (support.status === "feasible") {
                for (const action of feasible) latestStop.set(action.branchId, {action, support});
            }
            rechecks.push({at: iso(at), support, actions});
            if (at === first) {
                adaptiveReasons = [...support.reasons];
                if (!feasible.length) adaptiveReasons.push("NO_FEASIBLE_ONWARD_BRANCH", ...actions.flatMap(action => action.reasons));
            }
            if (at >= gapEnd - minimumMs) break;
        }
    }

    return {
        schemaVersion: 1, graphVersion: graph.version, evidenceMode: graph.evidenceMode,
        decisionAt: iso(decision), returnBy: iso(deadline), gap: {startAt: iso(gapStart), endAt: iso(gapEnd)},
        minimumMs, stepMs: MINUTE,
        fixedDepartures: fixed,
        branches: choices.map(({site}) => ({
            branchId: site.id, latestHome: latestHome.get(site.id) ?? null, latestStop: latestStop.get(site.id) ?? null,
        })),
        adaptive: {
            status: latestStop.size ? "feasible" : "withheld",
            reasons: latestStop.size ? [] : [...new Set(adaptiveReasons)],
            firstRecheck: rechecks[0] ?? null, rechecks,
            approach: approach.route ?? null,
        },
    };
}
