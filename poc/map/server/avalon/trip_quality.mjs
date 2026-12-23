const SCORE_KIND = "synthetic-ordinary-session-preference-score";
const MINUTE_MS = 60_000;
const UNKNOWN_SCORE = [0, 1];

function unit(value) {
    return Number.isFinite(value) && value >= 0 && value <= 1;
}

function nonnegative(value) {
    return Number.isFinite(value) && value >= 0;
}

function validId(value) {
    return typeof value === "string" && value.trim().length > 0;
}

export function scoreTripQuality({intervals, strictness, goalMinutes, delayWeight, hoursUntilStart}) {
    if (!nonnegative(strictness) || !Number.isFinite(goalMinutes) || goalMinutes <= 0 ||
        !nonnegative(delayWeight) || !nonnegative(hoursUntilStart)) {
        throw new RangeError("Expected positive goal minutes and finite nonnegative strictness, delay weight and delay hours");
    }
    if (!Array.isArray(intervals)) throw new TypeError("Expected an array of eligible intervals");
    const components = intervals.map(({
        startMs, endMs, effectiveCloud, visibility = 1, transmission = 1, occupancy = 1,
        transmissionIncludesCloud = false, occupancyIncludesCloud = false,
    }) => {
        if (!Number.isSafeInteger(startMs) || !Number.isSafeInteger(endMs) || endMs <= startMs) {
            throw new RangeError("Expected a positive interval in UTC epoch milliseconds");
        }
        if (![effectiveCloud, visibility, transmission, occupancy].every(unit) ||
            typeof transmissionIncludesCloud !== "boolean" || typeof occupancyIncludesCloud !== "boolean") {
            throw new RangeError("Expected factors in [0, 1] and boolean cloud loss flags");
        }
        if (transmissionIncludesCloud && occupancyIncludesCloud) {
            throw new RangeError("The same cloud loss cannot appear in both transmission and occupancy");
        }
        const cloudFactor = transmissionIncludesCloud || occupancyIncludesCloud
            ? 1 : (1 - effectiveCloud) ** strictness;
        const minutes = (endMs - startMs) / MINUTE_MS;
        return {
            startMs, endMs, minutes, effectiveCloud, cloudFactor, transmission, occupancy, visibility,
            transmissionIncludesCloud, occupancyIncludesCloud,
            weightedMinutes: minutes * cloudFactor * visibility * transmission * occupancy,
        };
    }).sort((a, b) => a.startMs - b.startMs);

    let weightedMinutes = 0;
    let previousEnd = -Infinity;
    for (const component of components) {
        if (component.startMs < previousEnd) throw new RangeError("Eligible intervals cannot overlap");
        previousEnd = component.endMs;
        weightedMinutes += component.weightedMinutes;
    }
    const goalFactor = -Math.expm1(-weightedMinutes / goalMinutes);
    const delayFactor = Math.exp(-delayWeight * hoursUntilStart);
    const score = goalFactor * delayFactor;
    return {
        scoreKind: SCORE_KIND,
        score,
        qualityScoreBounds: [score, score],
        weightedMinutes,
        goalFactor,
        delayFactor,
        components,
    };
}

function preferenceBounds(row) {
    return row?.qualityScoreBounds ?? UNKNOWN_SCORE;
}

function pairQuality(plan, home, selfComparison) {
    if (plan?.eligibility === "excluded" || home?.eligibility === "excluded") {
        return {status: "excluded", difference: null, gain: null, regret: null, differenceBounds: null};
    }

    const [planLow, planHigh] = preferenceBounds(plan);
    const [homeLow, homeHigh] = preferenceBounds(home);
    const differenceBounds = selfComparison ? [0, 0] : [planLow - homeHigh, planHigh - homeLow];
    const supported = plan?.eligibility === "eligible" && home?.eligibility === "eligible" &&
        planLow === planHigh && homeLow === homeHigh;
    if (!supported) {
        return {status: "unresolved", difference: null, gain: null, regret: null, differenceBounds};
    }
    const difference = differenceBounds[0];
    return {status: "supported", difference, gain: Math.max(difference, 0),
        regret: Math.max(-difference, 0), differenceBounds};
}

export function compareTripQuality({rows, planId, homePlanId}) {
    if (!Array.isArray(rows) || !validId(planId) || !validId(homePlanId)) {
        throw new TypeError("Expected score rows and nonempty plan and home IDs");
    }
    const scenarios = new Map();
    for (const row of rows) {
        const {planId: rowPlanId, scenarioId, weight, eligibility, qualityScoreBounds} = row;
        if (!validId(rowPlanId) || !validId(scenarioId) || !nonnegative(weight) ||
            !["eligible", "excluded", "unresolved"].includes(eligibility)) {
            throw new RangeError("Expected valid plan and scenario IDs, a finite nonnegative weight and known eligibility");
        }
        if (qualityScoreBounds != null &&
            (!Array.isArray(qualityScoreBounds) || qualityScoreBounds.length !== 2 ||
             !unit(qualityScoreBounds[0]) || !unit(qualityScoreBounds[1]) ||
             qualityScoreBounds[0] > qualityScoreBounds[1])) {
            throw new RangeError("Expected ordered preference score bounds in [0, 1]");
        }
        if (!scenarios.has(scenarioId)) scenarios.set(scenarioId, {weight, plans: new Map()});
        const scenario = scenarios.get(scenarioId);
        if (weight !== scenario.weight || scenario.plans.has(rowPlanId)) {
            throw new RangeError("Expected one row per plan and scenario with a shared scenario weight");
        }
        scenario.plans.set(rowPlanId, row);
    }

    let totalWeight = 0;
    let comparisonWeight = 0;
    let supportedWeight = 0;
    let excludedWeight = 0;
    let unresolvedWeight = 0;
    let gain = 0;
    let regret = 0;
    let difference = 0;
    let lower = 0;
    let upper = 0;
    const pairs = [];
    for (const [scenarioId, {weight, plans}] of scenarios) {
        const pair = pairQuality(plans.get(planId), plans.get(homePlanId), planId === homePlanId);
        pairs.push({scenarioId, weight, ...pair});
        totalWeight += weight;
        if (pair.status === "excluded") {
            excludedWeight += weight;
            continue;
        }
        comparisonWeight += weight;
        lower += weight * pair.differenceBounds[0];
        upper += weight * pair.differenceBounds[1];
        if (pair.status === "supported") {
            supportedWeight += weight;
            gain += weight * pair.gain;
            regret += weight * pair.regret;
            difference += weight * pair.difference;
        } else {
            unresolvedWeight += weight;
        }
    }
    if (!Number.isFinite(totalWeight)) throw new RangeError("Total scenario weight must be finite");
    const supportedMeans = supportedWeight > 0 ? {
        gain: gain / supportedWeight,
        regret: regret / supportedWeight,
        difference: difference / supportedWeight,
    } : null;
    return {
        scoreKind: SCORE_KIND,
        planId,
        homePlanId,
        pairs,
        totalWeight,
        comparisonWeight,
        supportedWeight,
        excludedWeight,
        unresolvedWeight,
        supportedMeans,
        differenceBounds: comparisonWeight > 0
            ? [lower / comparisonWeight, upper / comparisonWeight] : null,
        improvesOnHome: supportedMeans && excludedWeight === 0 && unresolvedWeight === 0
            ? supportedMeans.difference > 0 : null,
    };
}
