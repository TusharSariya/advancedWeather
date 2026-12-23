import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {publicRoadComparison, replayReachability, routePhases} from "./reachability.mjs";

const read = path => JSON.parse(readFileSync(new URL("../../../../docs/experiments/" + path, import.meta.url)));
const source = read("m5/693-acquisition/738-routing/reference.json");
const records = {
    version: "avalon-reachability/v1",
    windows: read("avalon-reachability/windows/fixture.json"),
    access: read("avalon-reachability/access/simulated-access.json").document,
    road: {...source, legs: source.legs.map((leg, i) => ({
        ...leg, from: i === 0 ? "stjohns" : "whitbourne", to: i === 0 ? "whitbourne" : "stjohns",
    }))},
};

test("the UTC axis carries immediate and delayed windows with separate drive and visit phases", () => {
    const result = replayReachability(records);
    const [stay, now, later] = result.plans;
    assert.equal(result.decisionAt, "2026-12-22T23:30:00.000Z");
    assert.equal(result.returnBy, "2026-12-23T02:00:00.000Z");
    assert.equal(stay.status, "feasible");
    assert.equal(now.status, "feasible");
    assert.equal(later.status, "infeasible");
    assert.equal(now.latest.window.durationMs / 60_000, 20);
    assert.equal(later.latest.window.durationMs / 60_000, 5);
    const phases = routePhases(now);
    assert.deepEqual(phases.map(phase => phase.kind),
        ["driving", "preparation", "observing", "preparation", "driving"]);
    assert.deepEqual(phases.map(({start, end}) => (Date.parse(end) - Date.parse(start)) / 60_000),
        [40, 20, 20, 15, 55]);
    assert.deepEqual(phases.slice(1).map(phase => phase.start), phases.slice(0, -1).map(phase => phase.end));
    assert.equal(phases.at(-1).end, result.returnBy);
});

test("missing parking and known closure withhold away windows, late closure preserves the entire replay", () => {
    const baseline = replayReachability(records);
    assert.deepEqual(replayReachability(records, "late_closure"), baseline);
    for (const [scenario, status, reason] of [
        ["missing_parking", "confirmation_required", "UNKNOWN_ACCESS"],
        ["gate_closed", "infeasible", "GATE_RETURN_BLOCKED"],
    ]) {
        const outcome = replayReachability(records, scenario);
        assert.deepEqual(outcome.plans[0], baseline.plans[0]);
        for (const plan of outcome.plans.slice(1)) {
            assert.equal(plan.status, plan.kind === "now" ? status : "infeasible");
            assert.ok(plan.reasons.includes(reason));
            assert.deepEqual(routePhases(plan), []);
        }
    }
    assert.deepEqual(replayReachability(records), baseline);
});

test("public comparison preserves directed durations and never resolves a private point as a town", () => {
    const trip = {origin: {presetId: "stjohns"}, destinationId: "whitbourne"};
    const first = publicRoadComparison(records.road, trip);
    assert.equal(first.outbound.route_duration_s, 4179.7);
    assert.equal(first.returning.route_duration_s, 4112.2);
    const reverse = publicRoadComparison(records.road, {
        origin: {presetId: "whitbourne"}, destinationId: "stjohns",
    });
    assert.equal(reverse.outbound, first.returning);
    assert.equal(reverse.returning, first.outbound);
    assert.ok(publicRoadComparison(records.road, {
        ...trip, origin: {coordinates: [-52.7, 47.6], kind: "map"},
    }).reason);
    assert.ok(publicRoadComparison(records.road, {...trip, origin: null}).reason);
    assert.ok(publicRoadComparison(records.road, {...trip, destinationId: "stjohns"}).reason);
});
