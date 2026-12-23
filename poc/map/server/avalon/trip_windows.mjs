import {evaluateSiteAccess} from "./site_access.mjs";
import {findTimedPaths} from "./timed_paths.mjs";

const MINUTE = 60_000;
const MAX_FINISH_CHECKS = 1440;
const iso = time => new Date(time).toISOString();
const duration = value => Number.isSafeInteger(value) && value >= 0;
const identifier = value => typeof value === "string" && value.trim().length > 0;

function utc(value) {
    if (typeof value !== "string" ||
        !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/.test(value)) return NaN;
    const time = Date.parse(value);
    const canonical = value.length === 20 ? value.replace(/Z$/, ".000Z") : value;
    return Number.isFinite(time) && iso(time) === canonical ? time : NaN;
}

function accessAt(site, {arrival, walkStart, setupStart, walkOutStart, parkedUntil, exitAt}, decisionAt) {
    const occupancy = {
        roadIn: [arrival, arrival],
        parked: [arrival, parkedUntil],
        walkIn: [walkStart, setupStart],
        observing: [setupStart, walkOutStart],
        walkOut: [walkOutStart, parkedUntil],
        exit: [parkedUntil, exitAt],
    };
    return evaluateSiteAccess(site.access, {
        candidateId: site.id,
        vehicle: site.vehicle,
        decisionAt,
        occupancy: Object.fromEntries(Object.entries(occupancy).map(([key, times]) => [key, times.map(iso)])),
    });
}

function latestFinish(windows) {
    return windows.reduce((best, next) =>
        !best || next.window.endAt > best.window.endAt ||
        (next.window.endAt === best.window.endAt && next.window.homeArrivalAt < best.window.homeArrivalAt)
            ? next : best, null);
}

function travelPlan(input, site, kind, departure, deadline) {
    const {decisionAt, graph, minimumMs, outboundDrivingCapMs, finishStepMs, scenario} = input;
    const stay = kind === "stay";
    const {parkingMs = 0, walkInMs = 0, setupMs, cooldownMs, packingMs, walkOutMs = 0, exitMs = 0} = site;
    const departAt = iso(departure);
    const context = {decisionAt};
    const routeTo = (from, to, at) => ({from, to, departAt: iso(at), latestArrivalAt: iso(deadline)});
    let outbound = null;
    if (!stay && departure <= deadline) {
        context.outbound = routeTo(input.home.node, site.access?.components?.roadEndpoint, departure);
        outbound = findTimedPaths(graph, context).outbound;
    }

    const reasons = new Set(outbound?.exclusions.map(issue => issue.reason));
    let complete = stay || departure > deadline || outbound?.complete === true;
    let possibleGoal = !stay && departure <= deadline && !complete;
    const alternatives = [];
    const outboundRoutes = stay ? [null] : outbound?.status === "modeled" ? [] : outbound?.routes ?? [];
    if (outbound?.status === "modeled") {
        reasons.add("STATIC_ROUTE_ONLY");
        complete = false;
        possibleGoal = true;
    }
    if (departure > deadline) reasons.add("DEPARTURE_AFTER_DEADLINE");

    for (const route of outboundRoutes) {
        if (route && route.drivingMs > outboundDrivingCapMs) {
            reasons.add("OUTBOUND_DRIVING_CAP");
            continue;
        }
        const arrival = route ? utc(route.arrivedAt) : departure;
        const walkStart = arrival + parkingMs;
        const setupStart = walkStart + walkInMs;
        const ready = setupStart + setupMs + cooldownMs;
        const finishLimit = deadline - packingMs - walkOutMs - exitMs - (stay ? 0 : scenario.returnDelayMs);
        const finishes = [];
        const alternative = {readyAt: iso(ready), outbound: route, attainable: finishes};
        alternatives.push(alternative);
        if (ready + finishStepMs > finishLimit) reasons.add("NO_OBSERVING_TIME");

        // Scan every admissible finish tick. A later road reopening can make an
        // earlier return fail even when a later return succeeds.
        for (let finish = ready + finishStepMs; finish <= finishLimit; finish += finishStepMs) {
            const walkOutStart = finish + packingMs;
            const parkedUntil = walkOutStart + walkOutMs;
            const exitAt = parkedUntil + exitMs + (stay ? 0 : scenario.returnDelayMs);
            const access = stay ? null :
                accessAt(site, {arrival, walkStart, setupStart, walkOutStart, parkedUntil, exitAt}, decisionAt);
            if (access?.status === "closed") {
                access.reasons.forEach(reason => reasons.add(reason));
                continue;
            }
            const returning = stay ? null : findTimedPaths(graph, {
                decisionAt, return: routeTo(site.access?.components?.exit, input.home.node, exitAt),
            }).return;
            const returnRoutes = returning?.routes ?? [];
            if (returning?.status === "excluded") {
                returning.exclusions.forEach(issue => reasons.add(issue.reason));
                continue;
            }
            if (access?.status === "unresolved" || (returning && !returning.complete)) {
                complete = false;
                if (access?.status === "unresolved") access.reasons.forEach(reason => reasons.add(reason));
                returning?.exclusions.forEach(issue => reasons.add(issue.reason));
                possibleGoal ||= finish - ready >= minimumMs;
            }
            if (access?.status === "unresolved" || (!stay && returnRoutes.length === 0)) continue;

            const homeArrival = stay ? exitAt : utc(returnRoutes[0].arrivedAt);
            finishes.push({
                startAt: iso(ready), endAt: iso(finish), durationMs: finish - ready,
                exitAt: stay ? null : iso(exitAt), homeArrivalAt: iso(homeArrival),
                slackMs: deadline - homeArrival, returnRoutes, access,
            });
        }
    }

    const attainable = alternatives.flatMap(alternative =>
        alternative.attainable.map(window => ({window, outbound: alternative.outbound})));
    const meetsGoal = attainable.filter(({window}) => window.durationMs >= minimumMs);
    // Select the latest finish within a plan, breaking ties by earlier home arrival.
    const latest = latestFinish(attainable);
    const latestQualifying = latestFinish(meetsGoal);
    const status = meetsGoal.length ? "feasible" : possibleGoal ? "confirmation_required" : "infeasible";
    if (!meetsGoal.length && attainable.length) reasons.add("BELOW_CONTINUOUS_MINIMUM");
    if (meetsGoal.length) reasons.add("MEETS_CONTINUOUS_MINIMUM");
    return {
        planId: JSON.stringify([kind, site.id]), siteId: site.id, kind, scenarioId: scenario.id,
        departAt: stay ? null : departAt, status, complete, reasons: [...reasons].sort(),
        readyAt: latest?.window.startAt ?? alternatives[0]?.readyAt ?? null,
        latestEndAt: latest?.window.endAt ?? null,
        homeArrivalAt: latest?.window.homeArrivalAt ?? null,
        slackMs: latest?.window.slackMs ?? null,
        latest, latestQualifying, alternatives,
    };
}

export function planTripWindows({
    decisionAt, returnBy, minimumMs, outboundDrivingCapMs, delayMs, scenario, home, sites, graph,
    finishStepMs = MINUTE,
}) {
    const decision = utc(decisionAt);
    const deadline = utc(returnBy);
    const validSite = (site, fields) =>
        identifier(site?.id) && fields.every(field => duration(site[field]) && site[field] <= 1440 * MINUTE);
    const homePhases = ["setupMs", "cooldownMs", "packingMs"];
    if (!(decision < deadline) || !duration(finishStepMs) || finishStepMs === 0 ||
        deadline - decision > finishStepMs * MAX_FINISH_CHECKS ||
        deadline - decision > 1440 * MINUTE ||
        !duration(minimumMs) || minimumMs === 0 || !duration(outboundDrivingCapMs) ||
        !duration(delayMs) || delayMs === 0 || delayMs > 1440 * MINUTE ||
        !identifier(scenario?.id) || !duration(scenario.outboundDelayMs) ||
        !duration(scenario.returnDelayMs) || scenario.outboundDelayMs > 1440 * MINUTE ||
        scenario.returnDelayMs > 1440 * MINUTE ||
        !validSite(home, homePhases) || !identifier(home.node) ||
        !Array.isArray(sites) || !sites.every(site => validSite(site,
            [...homePhases, "parkingMs", "walkInMs", "walkOutMs", "exitMs"])) ||
        new Set([home.id, ...sites.map(site => site.id)]).size !== sites.length + 1) {
        throw new RangeError("Invalid trip-window inputs or finish search bounds");
    }

    const input = {decisionAt, minimumMs, outboundDrivingCapMs, finishStepMs, scenario, home, graph};
    const stay = {id: home.id, setupMs: home.setupMs, cooldownMs: home.cooldownMs, packingMs: home.packingMs};
    return {
        decisionAt: iso(decision), returnBy: iso(deadline), finishStepMs, minimumMs, outboundDrivingCapMs,
        graphVersion: graph?.version ?? null, evidenceMode: graph?.evidenceMode ?? null, scenarioId: scenario.id,
        plans: [
            travelPlan(input, stay, "stay", decision, deadline),
            ...sites.flatMap(site => [
                travelPlan(input, site, "now", decision + scenario.outboundDelayMs, deadline),
                travelPlan(input, site, "fixed_delay", decision + delayMs + scenario.outboundDelayMs, deadline),
            ]),
        ],
    };
}
