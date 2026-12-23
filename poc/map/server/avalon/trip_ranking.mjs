import {evaluateTripLimits} from "./trip_limits.mjs";
import {scoreTripQuality} from "./trip_quality.mjs";

const HOUR_MS = 3_600_000;
const HOUR_SECONDS = 3600;
const EPSILON = 1e-12;
const zero = [0, 0];
const nonnegative = value => Number.isFinite(value) && value >= 0;
const identifier = value => typeof value === "string" && value.trim().length > 0;

function readBounds(value, fallback, maximum, label) {
    if (value == null) return fallback;
    if (!Array.isArray(value) || value.length !== 2 || !value.every(nonnegative) ||
        value[0] > value[1] || value[1] > maximum) {
        throw new RangeError(`Expected ordered, finite ${label} bounds between 0 and ${maximum}`);
    }
    return [...value];
}

function driveBounds(evidence, leg) {
    const point = evidence[`${leg}DriveSeconds`];
    const bounds = evidence[`${leg}DriveSecondsBounds`];
    if (point != null && bounds != null) throw new RangeError(`Supply one form of ${leg} driving time`);
    return readBounds(point == null ? bounds : [point, point], [0, Infinity], Number.MAX_SAFE_INTEGER, leg);
}

function qualityFor(evidence, limits, decision, preferences) {
    const {qualityIntervals, qualityScoreBounds, sharedQualityId} = evidence;
    if (sharedQualityId != null && !identifier(sharedQualityId)) {
        throw new RangeError("Expected a nonempty shared quality ID");
    }
    if (qualityIntervals == null) {
        return {bounds: readBounds(qualityScoreBounds, [0, 1], 1, "quality"), sharedQualityId, score: null};
    }
    if (qualityScoreBounds != null || sharedQualityId != null || !Array.isArray(qualityIntervals)) {
        throw new RangeError("Supply quality intervals or a bounded score with an optional shared ID");
    }
    if (evidence.readyUtc == null || evidence.observingEndUtc == null) {
        return {bounds: [0, 1], score: null};
    }
    const start = Math.max(Date.parse(evidence.readyUtc), Date.parse(limits.eventStartUtc));
    const end = Math.min(Date.parse(evidence.observingEndUtc), Date.parse(limits.eventEndUtc));
    const intervals = qualityIntervals.flatMap(interval => {
        if (!Number.isSafeInteger(interval.startMs) || !Number.isSafeInteger(interval.endMs) ||
            interval.endMs <= interval.startMs) {
            throw new RangeError("Expected a positive quality interval in UTC epoch milliseconds");
        }
        const startMs = Math.max(start, interval.startMs);
        const endMs = Math.min(end, interval.endMs);
        return startMs < endMs ? [{...interval, startMs, endMs}] : [];
    });
    const score = scoreTripQuality({...preferences, intervals, hoursUntilStart: (start - decision) / HOUR_MS});
    return {bounds: score.qualityScoreBounds, score};
}

function prepareRows(plans, scenarios, limits, decision, preferences) {
    // Evaluate cached logistics and binary goal outcomes with the current cap.
    const plansById = new Map(plans.map(plan => [plan.id, plan]));
    const scenariosById = new Map(scenarios.map(scenario => [scenario.id, scenario]));
    const replay = scenarios.map(scenario => {
        if (scenario.byPlan == null || typeof scenario.byPlan !== "object" || Array.isArray(scenario.byPlan)) {
            return scenario;
        }
        const byPlan = Object.fromEntries(Object.entries(scenario.byPlan).map(([id, evidence]) => {
            if (evidence == null || typeof evidence !== "object" || Array.isArray(evidence)) {
                return [id, evidence];
            }
            const plan = plansById.get(id);
            if (plan?.kind !== "away") return [id, evidence];
            const [low, high] = driveBounds(evidence, "outbound");
            const cap = limits.maxOutboundDriveSeconds;
            const outboundDriveSeconds = low > cap ? low : high <= cap ? high : null;
            return [id, {...evidence, outboundDriveSeconds}];
        }));
        return {...scenario, byPlan};
    });
    const rows = evaluateTripLimits({plans, scenarios: replay, limits});
    const homeId = plans.find(plan => plan.kind === "home").id;
    const byScenario = new Map(scenarios.map(scenario => [scenario.id, new Map()]));
    for (const row of rows) {
        const evidenceByPlan = scenariosById.get(row.scenarioId).byPlan ?? {};
        const evidence = (Object.hasOwn(evidenceByPlan, row.planId) ? evidenceByPlan[row.planId] : null) ?? {};
        const outbound = row.planId === homeId ? zero : driveBounds(evidence, "outbound");
        const returning = row.planId === homeId ? zero : driveBounds(evidence, "return");
        const quality = qualityFor(evidence, limits, decision, preferences);
        byScenario.get(row.scenarioId).set(row.planId, {
            ...row,
            quality,
            outboundHoursBounds: outbound.map(seconds => seconds / HOUR_SECONDS),
            returnHoursBounds: returning.map(seconds => seconds / HOUR_SECONDS),
            driveHoursBounds: outbound.map((seconds, i) => (seconds + returning[i]) / HOUR_SECONDS),
        });
    }
    return {byScenario, homeId};
}

const regret = (value, home) => Math.max(home - value, 0);
const extrema = values => [Math.min(...values), Math.max(...values)];
const gap = ([aLow, aHigh], [bLow, bHigh]) => [aLow - bHigh, aHigh - bLow];
const cost = (weight, hours) => weight === 0 ? 0 : weight * hours;

function qualityComparison(a, b, home, regretWeight) {
    const variables = new Map();
    const keys = [a, b, home].map(row => {
        const key = row.quality.sharedQualityId ?? row;
        const bounds = row.quality.bounds;
        const existing = variables.get(key);
        if (existing && (existing[0] !== bounds[0] || existing[1] !== bounds[1])) {
            throw new RangeError("A shared quality ID must have identical bounds in a scenario");
        }
        variables.set(key, bounds);
        return key;
    });
    // With no equalities, the two plan scores move the objective in opposite directions.
    // Holding them fixed makes the regret difference monotone in home quality.
    // Equality with home removes one regret term, so endpoint enumeration still suffices.
    const assignments = [...variables].reduce(
        (previous, [key, bounds]) => previous.flatMap(values =>
            [...new Set(bounds)].map(value => new Map([...values, [key, value]]))),
        [new Map()],
    );
    const samples = assignments.map(values => {
        const [first, second, baseline] = keys.map(key => values.get(key));
        const quality = first - second;
        const regretGap = regret(first, baseline) - regret(second, baseline);
        return {quality, regretGap, net: quality - regretWeight * regretGap};
    });
    return {
        quality: extrema(samples.map(sample => sample.quality)),
        regret: extrema(samples.map(sample => sample.regretGap)),
        net: extrema(samples.map(sample => sample.net)),
    };
}

function meanBounds(rows, totalWeight, select) {
    if (totalWeight === 0) return null;
    const mean = [0, 0];
    for (const row of rows) {
        if (row.weight === 0) continue;
        const bounds = select(row);
        for (const i of [0, 1]) mean[i] += bounds[i] * (row.weight / totalWeight);
    }
    return mean;
}

function summarize(plan, homeId, byScenario, totalWeight, preferences) {
    const {hourlyEffort, regretWeight} = preferences;
    const rows = [...byScenario.values()].map(scenario => {
        const row = scenario.get(plan.id);
        const home = scenario.get(homeId);
        const {regret: regretBounds} = qualityComparison(row, home, home, regretWeight);
        return {...row, regretBounds};
    });
    const eligibilityWeights = {eligible: 0, excluded: 0, unresolved: 0};
    let unresolvedQualityWeight = 0;
    for (const row of rows) {
        eligibilityWeights[row.eligibility] += row.weight;
        if (row.quality.bounds[0] !== row.quality.bounds[1]) unresolvedQualityWeight += row.weight;
    }
    const eligibility = !totalWeight ? "unresolved" :
        eligibilityWeights.eligible === 0 && eligibilityWeights.unresolved === 0 ? "excluded" :
        eligibilityWeights.excluded === 0 && eligibilityWeights.unresolved === 0 ? "eligible" : "unresolved";
    const meanQualityBounds = meanBounds(rows, totalWeight, row => row.quality.bounds);
    const meanDriveHoursBounds = meanBounds(rows, totalWeight, row => row.driveHoursBounds);
    const meanRegretBounds = meanBounds(rows, totalWeight, row => row.regretBounds);
    const meanDriveEffortBounds = meanDriveHoursBounds?.map(hours => cost(hourlyEffort, hours)) ?? null;
    const meanOutboundEffortBounds = meanBounds(rows, totalWeight,
        row => row.outboundHoursBounds.map(hours => cost(hourlyEffort, hours)));
    const netBounds = meanQualityBounds?.map((quality, i) =>
        quality - meanDriveEffortBounds[1 - i] - regretWeight * meanRegretBounds[1 - i]) ?? null;
    return {planId: plan.id, eligibility, eligibilityWeights, unresolvedQualityWeight, rows, meanQualityBounds,
        meanDriveHoursBounds, meanDriveEffortBounds, meanOutboundEffortBounds, meanRegretBounds, netBounds};
}

function compare(a, b, byScenario, homeId, totalWeight, {hourlyEffort, regretWeight}) {
    const rows = [...byScenario.values()].map(scenario => {
        const first = scenario.get(a.planId);
        const second = scenario.get(b.planId);
        const home = scenario.get(homeId);
        const quality = qualityComparison(first, second, home, regretWeight);
        const burden = gap(first.driveHoursBounds, second.driveHoursBounds);
        return {
            scenarioId: first.scenarioId, weight: first.weight,
            quality: quality.quality, burden, regret: quality.regret,
            net: quality.net.map((value, i) => value - cost(hourlyEffort, burden[1 - i])),
        };
    });
    const quality = meanBounds(rows, totalWeight, row => row.quality);
    const burden = meanBounds(rows, totalWeight, row => row.burden);
    const regret = meanBounds(rows, totalWeight, row => row.regret);
    const netBounds = meanBounds(rows, totalWeight, row => row.net);
    const confirmed = a.eligibility === "eligible" && b.eligibility === "eligible";
    let dominates = null;
    let winnerId = null;
    let tied = false;
    if (confirmed) {
        if (quality[0] >= -EPSILON && burden[1] <= EPSILON && regret[1] <= EPSILON &&
            (quality[0] > EPSILON || burden[1] < -EPSILON || regret[1] < -EPSILON)) dominates = a.planId;
        if (quality[1] <= EPSILON && burden[0] >= -EPSILON && regret[0] >= -EPSILON &&
            (quality[1] < -EPSILON || burden[0] > EPSILON || regret[0] > EPSILON)) dominates = b.planId;
        if (netBounds[0] > EPSILON) winnerId = a.planId;
        else if (netBounds[1] < -EPSILON) winnerId = b.planId;
        else if (netBounds.every(value => Math.abs(value) <= EPSILON)) tied = true;
    }
    return {planIds: [a.planId, b.planId], quality, burden, regret, netBounds, dominates, winnerId, tied, rows};
}

export function rankCachedTrips({plans, scenarios, limits, decisionUtc, preferences}) {
    const {hourlyEffort, regretWeight, maxOutboundDriveSeconds} = preferences;
    if (![hourlyEffort, regretWeight, maxOutboundDriveSeconds].every(nonnegative)) {
        throw new RangeError("Expected finite nonnegative effort, regret weight and outbound cap");
    }
    const decision = Date.parse(decisionUtc);
    if (typeof decisionUtc !== "string" ||
        !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/.test(decisionUtc) ||
        !Number.isFinite(decision) || decision > Date.parse(limits.eventStartUtc) ||
        new Date(decision).toISOString().slice(0, 19) !== decisionUtc.slice(0, 19)) {
        throw new RangeError("Expected a UTC decision time at or before the event");
    }
    // Validate editable score parameters even when every cached score is missing.
    const {scoreKind} = scoreTripQuality({...preferences, intervals: [], hoursUntilStart: 0});
    const {byScenario, homeId} = prepareRows(plans, scenarios, {...limits, maxOutboundDriveSeconds}, decision,
        preferences);
    const totalWeight = scenarios.reduce((sum, scenario) => sum + scenario.weight, 0);
    if (!Number.isFinite(totalWeight)) throw new RangeError("Total scenario weight must be finite");
    const candidates = plans.map(plan => summarize(plan, homeId, byScenario, totalWeight, preferences));
    const contenders = candidates.filter(candidate => candidate.eligibility !== "excluded" && totalWeight > 0);
    const comparisons = contenders.flatMap((candidate, i) => contenders.slice(i + 1).map(other =>
        compare(candidate, other, byScenario, homeId, totalWeight, preferences)));
    for (const candidate of candidates) {
        const matches = comparisons.filter(pair => pair.planIds.includes(candidate.planId));
        const rankable = contenders.includes(candidate);
        const wins = matches.filter(pair => pair.winnerId === candidate.planId).length;
        const ties = matches.filter(pair => pair.tied).length;
        const losses = matches.filter(pair => pair.winnerId !== null && pair.winnerId !== candidate.planId).length;
        candidate.rankBounds = rankable ? [1 + losses, contenders.length - wins - ties] : null;
        candidate.dominatedBy = matches.filter(pair => pair.dominates != null && pair.dominates !== candidate.planId)
            .map(pair => pair.dominates);
    }
    const possibleBest = contenders.filter(candidate => candidate.rankBounds[0] === 1);
    const decided = possibleBest.length > 0 && possibleBest.every(candidate =>
        candidate.eligibility === "eligible" && candidate.rankBounds[1] === 1);
    return {
        scoreKind, preferences: {...preferences}, homeId, totalWeight, candidates, comparisons,
        status: !contenders.length ? "no-ranking" : !decided ? "open" : possibleBest.length > 1 ? "tie" : "winner",
        winnerIds: decided ? possibleBest.map(candidate => candidate.planId) : [],
        possibleBestIds: possibleBest.map(candidate => candidate.planId),
    };
}
