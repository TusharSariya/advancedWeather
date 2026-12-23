import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {compareTripQuality, scoreTripQuality} from "./trip_quality.mjs";

const fixture = JSON.parse(readFileSync(new URL(
    "../../../../docs/experiments/trip-preferences/quality/fixture.json", import.meta.url,
), "utf8"));
const {ordinarySession, pairedScores} = fixture;
const [interval] = ordinarySession.intervals;
const session = (...intervals) => scoreTripQuality({...ordinarySession, intervals});
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-12,
    `Expected ${actual} to be within 1e-12 of ${expected}`);

test("cloud power, visibility factors, goal saturation and start delay appear separately", () => {
    const result = scoreTripQuality(ordinarySession);
    assert.equal(result.scoreKind, "synthetic-ordinary-session-preference-score");
    assert.equal(result.weightedMinutes, 16);
    assert.equal(result.components[0].cloudFactor, 0.8);
    assert.equal(result.components[0].minutes, 20);
    near(result.goalFactor, 1 - Math.exp(-0.8));
    near(result.delayFactor, Math.exp(-0.3));
    near(result.score, (1 - Math.exp(-0.8)) * Math.exp(-0.3));
    assert.deepEqual(result.qualityScoreBounds, [result.score, result.score]);
    near(session({...interval, visibility: 0.5, transmission: 0.75, occupancy: 0.5}).weightedMinutes, 3);
    near(scoreTripQuality({...ordinarySession, strictness: 2}).weightedMinutes, 12.8);
    assert.equal(scoreTripQuality({...ordinarySession, strictness: 0}).weightedMinutes, 20);
});

test("an explicit same-loss flag skips cloud power with either transmission or occupancy", () => {
    for (const covered of [
        {transmission: 0.8, transmissionIncludesCloud: true},
        {occupancy: 0.8, occupancyIncludesCloud: true},
    ]) {
        const result = session({...interval, ...covered});
        assert.equal(result.components[0].cloudFactor, 1);
        assert.equal(result.weightedMinutes, 16);
    }
    assert.throws(() => session({...interval, transmission: 0.8, occupancy: 0.8,
        transmissionIncludesCloud: true, occupancyIncludesCloud: true}), /same cloud loss/);
    near(session({...interval, transmission: 0.8}).weightedMinutes, 12.8);
});

test("ordinary-session arithmetic accepts separated slots but rejects overlap and invalid inputs", () => {
    const second = {...interval, startMs: interval.endMs + 60_000, endMs: interval.endMs + 120_000};
    near(session(second, interval).weightedMinutes, 16.8);
    assert.equal(session().score, 0);
    assert.throws(() => session(interval, interval), /overlap/);
    assert.throws(() => session({...interval, endMs: 0}), /positive interval/);
    assert.throws(() => session({...interval, effectiveCloud: null}), /factors/);
    assert.throws(() => scoreTripQuality({...ordinarySession, goalMinutes: 0}), /positive goal minutes/);
    assert.throws(() => scoreTripQuality({...ordinarySession, hoursUntilStart: -1}), /delay hours/);
});

test("equal-weight gains and regrets aggregate after pairing by scenario, independently of event labels", () => {
    const result = compareTripQuality(pairedScores);
    near(result.pairs[0].gain, 0.6);
    near(result.pairs[1].regret, 0.6);
    near(result.supportedMeans.gain, 0.3);
    near(result.supportedMeans.regret, 0.3);
    assert.equal(result.supportedMeans.difference, 0);
    assert.equal(result.supportedWeight, 2);
    assert.equal(result.improvesOnHome, false);

    const home = compareTripQuality({...pairedScores, planId: "home"});
    assert.deepEqual(home.supportedMeans, {gain: 0, regret: 0, difference: 0});
    assert.ok(home.pairs.every(pair => pair.regret === 0));
});

test("missing home evidence keeps a supported gain descriptive and preserves unresolved weight", () => {
    const rows = pairedScores.rows.map(row => row.planId === "home" && row.scenarioId === "scenario-b"
        ? {...row, qualityScoreBounds: undefined} : row);
    const result = compareTripQuality({...pairedScores, rows});
    near(result.supportedMeans.difference, 0.6);
    assert.equal(result.totalWeight, 2);
    assert.equal(result.supportedWeight, 1);
    assert.equal(result.unresolvedWeight, 1);
    assert.equal(result.pairs[1].difference, null);
    near(result.differenceBounds[0], -0.1);
    near(result.differenceBounds[1], 0.4);
    assert.equal(result.improvesOnHome, null);

    const absent = compareTripQuality({...pairedScores, homePlanId: "missing"});
    assert.equal(absent.supportedMeans, null);
    assert.equal(absent.unresolvedWeight, 2);
    assert.equal(absent.improvesOnHome, null);
});

test("matched nonuniform weights, exclusions and unresolved eligibility stay distinct", () => {
    const weighted = pairedScores.rows.map(row => ({...row, weight: row.scenarioId === "scenario-a" ? 3 : 1}));
    const result = compareTripQuality({...pairedScores, rows: weighted});
    near(result.supportedMeans.gain, 0.45);
    near(result.supportedMeans.regret, 0.15);
    near(result.supportedMeans.difference, 0.3);
    assert.equal(result.improvesOnHome, true);

    const rows = weighted.map(row => row.planId === "away"
        ? {...row, eligibility: row.scenarioId === "scenario-a" ? "excluded" : "unresolved"} : row);
    const unconfirmed = compareTripQuality({...pairedScores, rows});
    assert.deepEqual(unconfirmed.pairs.map(pair => pair.status), ["excluded", "unresolved"]);
    assert.equal(unconfirmed.totalWeight, 4);
    assert.equal(unconfirmed.comparisonWeight, 1);
    assert.equal(unconfirmed.excludedWeight, 3);
    assert.equal(unconfirmed.unresolvedWeight, 1);
    assert.equal(unconfirmed.supportedMeans, null);
    assert.equal(unconfirmed.improvesOnHome, null);
});

test("invalid pair weights, duplicate identities and inverted bounds fail validation", () => {
    const [first, ...rest] = pairedScores.rows;
    assert.throws(() => compareTripQuality({...pairedScores, rows: [{...first, weight: 2}, ...rest]}), /shared scenario weight/);
    assert.throws(() => compareTripQuality({...pairedScores, rows: [first, first]}), /one row per plan/);
    assert.throws(() => compareTripQuality({...pairedScores, rows: [{...first, qualityScoreBounds: [0.8, 0.2]}]}), /ordered/);
    const zero = compareTripQuality({...pairedScores, rows: pairedScores.rows.map(row => ({...row, weight: 0}))});
    assert.equal(zero.supportedMeans, null);
    assert.equal(zero.differenceBounds, null);
    assert.equal(zero.improvesOnHome, null);
});
