import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {rankCachedTrips} from "./trip_ranking.mjs";

const fixture = JSON.parse(readFileSync(new URL(
    "../../../../docs/experiments/trip-preferences/ranking/fixture.json", import.meta.url,
), "utf8"));
const decisionUtc = "2026-12-22T22:00:00Z";
const start = Date.parse(decisionUtc);
const at = minutes => new Date(start + minutes * 60_000).toISOString();
const baseEvidence = {
    access: "open", readyUtc: at(60), observingEndUtc: at(90), returnUtc: at(150),
    outboundDriveSeconds: 3600, returnDriveSeconds: 3600,
};
const limits = {
    eventStartUtc: decisionUtc, eventEndUtc: at(120), returnDeadlineUtc: at(240), minimumContinuousSeconds: 600,
};
const home = {id: "home", kind: "home"};
const drive = {id: "drive", kind: "away"};
const preferences = fixture.sensitivityPreferences;
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-12, `${actual} vs. ${expected}`);
const boundsNear = (actual, expected) => actual.forEach((value, i) => near(value, expected[i]));
const candidate = (result, id) => result.candidates.find(row => row.planId === id);
const interval = (cloud, minutes, offset = 60) => ({
    startMs: Date.parse(at(offset)), endMs: Date.parse(at(offset + minutes)), effectiveCloud: cloud,
});

function rank(plans, scenarios, edits = {}) {
    return rankCachedTrips({plans, scenarios, limits, decisionUtc, preferences: {...preferences, ...edits}});
}

const sessions = [
    {id: "cached", weight: 1, byPlan: {
        home: {...baseEvidence, qualityIntervals: []},
        cloudy: {...baseEvidence, qualityIntervals: [interval(fixture.sessionCloud, fixture.cloudyMinutes)],
            intervals: [{startUtc: at(60), endUtc: at(90), status: "fail"}]},
        clear: {...baseEvidence, qualityIntervals: [interval(0, fixture.clearMinutes)]},
    }},
];
const sessionPlans = [home, {id: "cloudy", kind: "away"}, {id: "clear", kind: "away"}];

test("strictness reranks every candidate from the same read-only cache", () => {
    for (const plan of Object.values(sessions[0].byPlan)) Object.freeze(plan);
    Object.freeze(sessions[0].byPlan);
    const normal = rank(sessionPlans, sessions);
    assert.deepEqual(normal.winnerIds, ["cloudy"]);
    assert.equal(candidate(normal, "cloudy").rows[0].quality.score.weightedMinutes, 16);
    assert.equal(candidate(normal, "clear").rows[0].quality.score.weightedMinutes, 12);
    assert.equal(candidate(normal, "cloudy").rows[0].observation, "fail");
    assert.deepEqual(candidate(normal, "clear").dominatedBy, ["cloudy"]);
    const strict = rank(sessionPlans, sessions, {strictness: 5});
    assert.deepEqual(strict.winnerIds, ["clear"]);
    near(candidate(strict, "cloudy").rows[0].quality.score.weightedMinutes, 6.5536);
    assert.deepEqual(candidate(strict, "cloudy").dominatedBy, ["clear"]);
});

test("a cap excludes a 60-minute outbound drive and lifting it restores the option", () => {
    const limited = rank(sessionPlans, sessions, {maxOutboundDriveSeconds: 1800});
    const excluded = candidate(limited, "cloudy");
    assert.equal(excluded.eligibility, "excluded");
    assert.equal(excluded.rankBounds, null);
    assert.equal(excluded.rows[0].quality.score.weightedMinutes, 16);
    assert.ok(excluded.rows[0].reasons.some(reason => reason.code === "OUTBOUND_CAP_EXCEEDED"));
    assert.deepEqual(limited.winnerIds, ["home"]);
    assert.deepEqual(rank(sessionPlans, sessions).winnerIds, ["cloudy"]);
});

function pairedScenarios() {
    return fixture.pairedScores.map(({id, weight, home: homeScore, drive: driveScore, sharedQualityId}) => ({
        id, weight, byPlan: {
            home: {...baseEvidence, qualityScoreBounds: homeScore, sharedQualityId},
            drive: {...baseEvidence, qualityScoreBounds: driveScore, sharedQualityId},
        },
    }));
}

test("matched worlds preserve missing weight and cancel the shared unknown in the net margin", () => {
    const result = rank([drive, home], pairedScenarios());
    assert.equal(result.status, "open");
    assert.deepEqual(result.winnerIds, []);
    assert.deepEqual(result.possibleBestIds, ["drive", "home"]);
    assert.deepEqual(candidate(result, "drive").rankBounds, [1, 2]);
    boundsNear(result.comparisons[0].netBounds, [-0.20, 0.06]);
    boundsNear(result.comparisons[0].rows[3].net, [-0.08, -0.08]);
    const away = candidate(result, "drive");
    boundsNear(away.meanDriveEffortBounds, [0.08, 0.08]);
    boundsNear(away.meanOutboundEffortBounds, [0.04, 0.04]);
    boundsNear(away.meanRegretBounds, [0.12, 0.24]);
    near(away.unresolvedQualityWeight, 0.3);
    boundsNear(rank([drive, home], pairedScenarios(), {regretWeight: 0}).comparisons[0].netBounds, [-0.08, 0.12]);
    const costly = rank([drive, home], pairedScenarios(), {hourlyEffort: 0.075});
    assert.deepEqual(costly.winnerIds, ["home"]);
    boundsNear(costly.comparisons[0].netBounds, [-0.27, -0.01]);
});

test("goal duration, earliness and drive effort can independently reverse the order", () => {
    const variants = [{id: "schedule", weight: 1, byPlan: {
        home: {...baseEvidence, qualityIntervals: []},
        cloudy: {...baseEvidence, readyUtc: at(62), returnUtc: at(210), returnDriveSeconds: 7200,
            qualityIntervals: [interval(0.2, 20)]},
        clear: {...baseEvidence, qualityIntervals: [interval(0, 12)]},
    }}];
    const baseline = rank(sessionPlans, variants);
    assert.deepEqual(baseline.winnerIds, ["cloudy"]);
    assert.equal(candidate(baseline, "cloudy").rows[0].quality.score.weightedMinutes, 14.4);
    assert.deepEqual(rank(sessionPlans, variants, {goalMinutes: 100}).winnerIds, ["clear"]);
    assert.deepEqual(rank(sessionPlans, variants, {delayWeight: 1}).winnerIds, ["clear"]);
    assert.deepEqual(rank(sessionPlans, variants, {hourlyEffort: 0.09}).winnerIds, ["clear"]);
});

test("a return tail is charged only to round-trip effort and can withhold a winner", () => {
    const scenarios = [{id: "tail", weight: 1, byPlan: {
        home: {...baseEvidence, qualityScoreBounds: [0.3, 0.3]},
        drive: {...baseEvidence, returnUtc: at(210), qualityScoreBounds: [0.4, 0.4],
            returnDriveSeconds: undefined, returnDriveSecondsBounds: [3600, 7200]},
    }}];
    const result = rank([drive, home], scenarios);
    assert.equal(result.status, "open");
    const away = candidate(result, "drive");
    assert.deepEqual(away.meanDriveHoursBounds, [2, 3]);
    assert.deepEqual(away.meanDriveEffortBounds, [0.08, 0.12]);
    assert.deepEqual(away.meanOutboundEffortBounds, [0.04, 0.04]);
    boundsNear(result.comparisons[0].netBounds, [-0.02, 0.02]);
    delete scenarios[0].byPlan.drive.returnDriveSecondsBounds;
    assert.deepEqual(candidate(rank([drive, home], scenarios), "drive").meanDriveHoursBounds, [1, Infinity]);
});

test("exact ties, zero weight and unresolved logistics remain visible", () => {
    const scenarios = [{id: "supported", weight: 2, byPlan: {
        home: {...baseEvidence, qualityScoreBounds: [0.3, 0.3]},
        drive: {...baseEvidence, qualityScoreBounds: [0.38, 0.38]},
    }}, {id: "zero-weight", weight: 0}];
    const result = rank([drive, home], scenarios);
    assert.equal(result.status, "tie");
    assert.deepEqual(result.winnerIds, ["drive", "home"]);
    assert.deepEqual(candidate(result, "drive").rankBounds, [1, 1]);
    assert.equal(candidate(result, "drive").rows[1].eligibility, "unresolved");
    const [supported] = scenarios;
    supported.byPlan.drive.access = "stale";
    assert.equal(rank([drive, home], scenarios).status, "open");
    supported.byPlan.drive.access = "open";
    delete supported.byPlan.drive.outboundDriveSeconds;
    supported.byPlan.drive.outboundDriveSecondsBounds = [1800, 5400];
    supported.byPlan.drive.readyUtc = at(90);
    supported.byPlan.drive.observingEndUtc = at(100);
    supported.byPlan.drive.returnUtc = at(160);
    assert.equal(candidate(rank([drive, home], scenarios), "drive").eligibility, "unresolved");
    assert.equal(candidate(rank([drive, home], scenarios, {maxOutboundDriveSeconds: 5400}), "drive")
        .eligibility, "eligible");
    assert.equal(rank([drive, home], scenarios.slice(1)).status, "no-ranking");
});

test("invalid preference values and inconsistent shared quality fail explicitly", () => {
    assert.throws(() => rank(sessionPlans, sessions, {hourlyEffort: -1}), /effort/);
    assert.throws(() => rank(sessionPlans, sessions, {goalMinutes: 0}), /positive goal/);
    const scenarios = pairedScenarios();
    scenarios.at(-1).byPlan.drive.qualityScoreBounds = [0, 0.5];
    assert.throws(() => rank([drive, home], scenarios), /identical bounds/);
});
