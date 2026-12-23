// Browser-compatible replay of directed paths using a frozen decision cutoff.
const MAX_STATES = 10_000;

function utc(value) {
    if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{3})?Z$/.test(value)) return NaN;
    const time = Date.parse(value);
    const canonical = value.length === 20 ? value.replace(/Z$/, ".000Z") : value;
    return Number.isFinite(time) && new Date(time).toISOString() === canonical ? time : NaN;
}

function iso(time) {
    return new Date(time).toISOString();
}

function id(value) {
    return typeof value === "string" && value.trim().length > 0;
}

function span(start, end) {
    return [utc(start), utc(end)];
}

function readEvidence(raw, decision, enteredAt, ferry) {
    if (!raw) return {reason: "MISSING_STATUS"};
    const [from, through] = span(raw.validFrom, raw.validThrough);
    const [released, received] = span(raw.releasedAt, raw.receivedAt);
    if (released > decision || received > decision) return {reason: "STATUS_UNAVAILABLE"};
    const expires = utc(raw.expiresAt);
    const evidenceId = id(raw.id) ? raw.id : null;
    if (!(evidenceId && released <= received && received <= expires && from <= through &&
        Array.isArray(raw.closures) && (!ferry || Array.isArray(raw.sailings)))) {
        return {reason: "INVALID_STATUS", evidenceId};
    }
    const coveredThrough = Math.min(through, expires);
    if (!(from <= enteredAt && enteredAt <= coveredThrough)) return {reason: "STALE_STATUS", evidenceId};
    const closures = raw.closures.map(closure => span(closure?.startAt, closure?.endAt));
    if (closures.some(([start, end]) => !(start < end))) return {reason: "INVALID_STATUS", evidenceId};
    if (!ferry) return {coveredThrough, closures, evidenceId};

    const sailings = raw.sailings.map(sailing => ({
        id: sailing?.id,
        cancelled: sailing?.cancelled,
        checkInBy: utc(sailing?.checkInBy),
        departure: utc(sailing?.departsAt),
        arrival: utc(sailing?.arrivesAt),
    }));
    if (new Set(sailings.map(sailing => sailing.id)).size !== sailings.length ||
        sailings.some(sailing => !(id(sailing.id) && typeof sailing.cancelled === "boolean" &&
            sailing.checkInBy <= sailing.departure && sailing.departure < sailing.arrival))) {
        return {reason: "INVALID_STATUS", evidenceId};
    }
    return {coveredThrough, closures, evidenceId, sailings};
}

function traverse(edge, enteredAt, decision, latest, staticModel) {
    const ferry = edge.kind === "ferry";
    const evidence = staticModel
        ? {coveredThrough: latest, closures: [], evidenceId: null}
        : readEvidence(edge.evidence, decision, enteredAt, ferry);
    const {coveredThrough, closures, evidenceId, sailings} = evidence;
    const options = [];
    const issues = [];
    function reject(reason, status = "excluded", sailingId = null) {
        issues.push({edgeId: edge.id, enteredAt: iso(enteredAt), status, reason, evidenceId: evidenceId ?? null, sailingId});
    }
    function tryPass(departs, arrives, sailingId) {
        if (arrives > latest) return reject("AFTER_SEARCH_WINDOW", "excluded", sailingId);
        if (closures.some(([start, end]) => enteredAt < end && start < Math.min(arrives, coveredThrough))) {
            return reject("SEGMENT_CLOSED", "excluded", sailingId);
        }
        if (arrives > coveredThrough) return reject("STALE_STATUS", "unresolved", sailingId);
        options.push({
            arrival: arrives,
            step: {
                edgeId: edge.id, from: edge.from, to: edge.to, kind: edge.kind, evidenceId, sailingId,
                enteredAt: iso(enteredAt), departedAt: iso(departs), arrivedAt: iso(arrives),
                drivingMs: ferry ? 0 : arrives - departs,
                waitingMs: departs - enteredAt,
                crossingMs: ferry ? arrives - departs : 0,
            },
        });
    }

    if (evidence.reason) reject(evidence.reason, "unresolved");
    else if (!ferry) tryPass(enteredAt, enteredAt + edge.durationMs, null);
    else {
        let canCheckIn = false;
        for (const sailing of sailings) {
            if (sailing.checkInBy < enteredAt || sailing.departure >= latest) continue;
            if (sailing.departure > coveredThrough) continue;
            canCheckIn = true;
            if (sailing.cancelled) reject("SAILING_CANCELLED", "excluded", sailing.id);
            else tryPass(sailing.departure, sailing.arrival, sailing.id);
        }
        if (coveredThrough < latest) reject("STALE_STATUS", "unresolved");
        else if (!canCheckIn) reject("NO_SAILING_IN_WINDOW");
    }
    return {options, issues};
}

function indexGraph(graph) {
    if (!id(graph?.version) || !["simulation", "retained", "static_model"].includes(graph.evidenceMode) ||
        !Array.isArray(graph.vertices) || !graph.vertices.every(id) || !Array.isArray(graph.edges)) return null;
    const outgoing = new Map(graph.vertices.map(vertex => [vertex, []]));
    const edgeIds = new Set();
    if (outgoing.size !== graph.vertices.length) return null;
    for (const edge of graph.edges) {
        if (!id(edge?.id) || edgeIds.has(edge.id) || !outgoing.has(edge.from) || !outgoing.has(edge.to)) return null;
        if (edge.kind === "road") {
            if (!Number.isSafeInteger(edge.durationMs) || edge.durationMs <= 0 ||
                (graph.evidenceMode === "static_model" && edge.evidence != null)) return null;
        } else if (edge.kind !== "ferry" || graph.evidenceMode === "static_model") return null;
        outgoing.get(edge.from).push(edge);
        edgeIds.add(edge.id);
    }
    return outgoing;
}

function timedRoute(state, departure) {
    const steps = state.steps;
    return {
        routeId: JSON.stringify(steps.map(step => [step.edgeId, step.sailingId])),
        departedAt: iso(departure),
        arrivedAt: iso(state.time),
        elapsedMs: state.time - departure,
        drivingMs: steps.reduce((total, step) => total + step.drivingMs, 0),
        waitingMs: steps.reduce((total, step) => total + step.waitingMs, 0),
        crossingMs: steps.reduce((total, step) => total + step.crossingMs, 0),
        steps,
    };
}

function linkedToDestination(graph, destination) {
    const incoming = new Map(graph.vertices.map(vertex => [vertex, []]));
    for (const edge of graph.edges) incoming.get(edge.to).push(edge.from);
    const linked = new Set([destination]);
    for (const node of linked) {
        for (const previous of incoming.get(node)) linked.add(previous);
    }
    return linked;
}

function searchLeg(graph, outgoing, decision, request) {
    const [departure, latest] = span(request?.departAt, request?.latestArrivalAt);
    const result = {status: "unresolved", complete: false, routes: [], exclusions: []};
    if (!outgoing || !outgoing.has(request?.from) || !outgoing.has(request?.to) ||
        !(decision <= departure && departure <= latest)) {
        result.exclusions.push({status: "unresolved", reason: "MISSING_OR_INVALID_LEG"});
        return result;
    }

    const linked = linkedToDestination(graph, request.to);
    const staticModel = graph.evidenceMode === "static_model";
    const stack = [{node: request.from, time: departure, steps: [], visited: new Set([request.from])}];
    const routes = result.routes;
    const exclusions = result.exclusions;
    let states = 0;
    while (stack.length && states < MAX_STATES) {
        const state = stack.pop();
        states++;
        if (state.node === request.to) {
            routes.push(timedRoute(state, departure));
            continue;
        }
        for (const edge of outgoing.get(state.node)) {
            if (!linked.has(edge.to) || state.visited.has(edge.to)) continue;
            const query = traverse(edge, state.time, decision, latest, staticModel);
            for (const issue of query.issues) exclusions.push(issue);
            for (const {arrival, step} of query.options) {
                stack.push({node: edge.to, time: arrival, steps: [...state.steps, step],
                    visited: new Set([...state.visited, edge.to])});
            }
        }
    }
    if (stack.length) exclusions.push({status: "unresolved", reason: "SEARCH_LIMIT"});
    if (exclusions.length === 0 && routes.length === 0) {
        exclusions.push({status: "excluded", reason: "NO_DIRECTED_PATH"});
    }
    result.complete = exclusions.every(issue => issue.status !== "unresolved");
    result.status = routes.length ? (staticModel ? "modeled" : "feasible")
        : result.complete ? "excluded" : "unresolved";
    routes.sort((a, b) => a.elapsedMs - b.elapsedMs ||
        (a.routeId < b.routeId ? -1 : Number(a.routeId > b.routeId)));
    return result;
}

export function findTimedPaths(graph, trip) {
    const outgoing = indexGraph(graph);
    const decision = utc(trip?.decisionAt);
    return {
        graphVersion: outgoing ? graph.version : null,
        evidenceMode: outgoing ? graph.evidenceMode : null,
        outbound: searchLeg(graph, outgoing, decision, trip?.outbound),
        return: searchLeg(graph, outgoing, decision, trip?.return),
    };
}
