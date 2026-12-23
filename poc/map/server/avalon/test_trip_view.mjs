import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {compareTripReplay, prepareTripReplay, TRIP_PRESETS} from "./trip_view.mjs";

const fixture = JSON.parse(readFileSync(new URL(
    "../../../../docs/experiments/trip-preferences/fixture.json", import.meta.url,
)));
const plan = (kind, site) => JSON.stringify([kind, site]);
const home = plan("stay", "home");
const nearby = plan("now", "nearby");
const farther = plan("now", "farther");
const nearbyLater = plan("fixed_delay", "nearby");
const byCandidate = (result, id) => result.ranking.candidates.find(candidate => candidate.planId === id);
const byEvidence = (replay, id) => replay.scenarios[0].byPlan[id];

test("Quick and Long rerank one pinned replay and charge outbound effort only in the labelled example", () => {
    const replay = prepareTripReplay(fixture);
    const preserved = JSON.stringify(replay);
    const quick = compareTripReplay(replay);
    const long = compareTripReplay(replay, TRIP_PRESETS.Long);
    for (const [result, winner, expected] of [
        [quick, nearby, [.295, .569, .538]],
        [long, farther, [.019, .177, .482]],
    ]) {
        assert.equal(result.winnerId, winner);
        assert.equal(result.snapshotId, fixture.snapshotId);
        assert.match(result.preferenceId, /^avalon-trip-preferences\/v1\//);
        [home, nearby, farther].forEach((id, i) => {
            const rank = byCandidate(result, id);
            assert.equal(rank.netBounds[0], rank.netBounds[1]);
            assert.ok(Math.abs(rank.netBounds[0] - expected[i]) <= .001);
        });
    }
    assert.equal(quick.nearest.rival, farther);
    assert.notEqual(quick.preferenceId, long.preferenceId);
    assert.equal(byEvidence(replay, farther).returnDriveSeconds, 3600);
    assert.equal(JSON.stringify(replay), preserved);

    const roundTrip = compareTripReplay(prepareTripReplay({...fixture, example: null}));
    assert.deepEqual(byCandidate(roundTrip, farther).meanDriveHoursBounds, [2, 2]);
    assert.ok(Math.abs(byCandidate(quick, farther).netBounds[0] - byCandidate(roundTrip, farther).netBounds[0] -
        TRIP_PRESETS.Quick.hourlyEffort) < 1e-12);
});

test("the 15-minute wait leaves five minutes before 20:55 and fails the binary ten-minute goal", () => {
    const replay = prepareTripReplay(fixture);
    assert.equal(byEvidence(replay, nearbyLater).usableMinutes, 5);
    assert.deepEqual(byEvidence(replay, nearbyLater).intervals.find(interval => interval.status === "pass"), {
        startUtc: "2027-01-10T00:20:00.000Z", endUtc: "2027-01-10T00:25:00.000Z", status: "pass",
    });
    const row = byCandidate(compareTripReplay(replay), nearbyLater).rows[0];
    assert.equal(row.observation, "fail");
    assert.deepEqual(row.continuity, {lowerSeconds: 300, upperSeconds: 300, status: "fail"});
    assert.ok(row.quality.score.score > 0);
});

test("late, stale and missing home records cannot provide a gain claim", () => {
    const input = structuredClone(fixture);
    const pinnedHome = input.input.traces.shift();
    const stale = structuredClone(pinnedHome);
    const late = structuredClone(pinnedHome);
    for (const row of stale.rows) row.weather.expires_utc = input.input.routing.decisionAt;
    for (const row of late.rows) row.weather.complete_receipt_utc = "2027-01-09T23:46:00Z";
    input.input.traces.push(stale, late);
    const replay = prepareTripReplay(input);
    assert.equal(byEvidence(replay, home).usableMinutes, null);
    assert.equal(byEvidence(replay, nearby).gainOverHomeMinutes, null);
    const paired = compareTripReplay(replay).paired.find(pair => pair.planId === nearby);
    assert.equal(paired.pairs[0].gain, null);
    assert.equal(paired.improvesOnHome, null);
    assert.deepEqual(new Set(replay.options.scenarioPlans[0].audit.map(row => row.reason)),
        new Set(["STALE_TRACE", "AFTER_DECISION_CUTOFF"]));
});

test("closed access and tightening the outbound cap stay visible on the same replay", () => {
    const closed = structuredClone(fixture);
    const gate = closed.input.routing.sites[0].access.records.find(row => row.component === "gate");
    gate.permission = "closed";
    const replay = prepareTripReplay(closed);
    const result = compareTripReplay(replay, {...TRIP_PRESETS.Quick, maxOutboundDriveSeconds: 1800});
    assert.equal(byCandidate(result, nearby).eligibility, "excluded");
    assert.equal(byCandidate(result, farther).eligibility, "excluded");
    assert.ok(byCandidate(result, farther).rows[0].reasons.some(reason => reason.code === "OUTBOUND_CAP_EXCEEDED"));
    assert.equal(result.winnerId, home);
});
