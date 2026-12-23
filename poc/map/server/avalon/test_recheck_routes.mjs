import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {planRecheckRoutes} from "./recheck_routes.mjs";

const experiments = new URL("../../../../docs/experiments/", import.meta.url);
const read = path => JSON.parse(readFileSync(new URL(path, experiments), "utf8"));
const fixture = read("avalon-recheck/alternatives/fixture.json");
const template = read("avalon-reachability/access/simulated-access.json").document;
const ts = clock => `2027-01-10T${clock}:00.000Z`;
const MINUTE = 60_000;

function makeAccess(candidateId, roadEndpoint, exit, evidence) {
    const components = Object.fromEntries(Object.keys(template.components).map(key => [key, `${candidateId}-${key}`]));
    Object.assign(components, {roadEndpoint, exit});
    return {
        ...template, candidateId, components,
        records: template.records.map(record => ({
            ...record, ...evidence, candidateId, segmentId: components[record.component],
            ...(record.component === "gate" ? {permittedFrom: evidence.validFrom, permittedThrough: evidence.validThrough} : {}),
        })),
    };
}

function input() {
    const data = structuredClone(fixture);
    const {evidence, graph, sitePhases, stop, branches} = data;
    graph.edges.forEach(edge => { edge.evidence = {...evidence, id: `status-${edge.id}`, closures: []}; });
    stop.access = makeAccess(stop.id, stop.node, stop.node, evidence);
    data.branches = branches.map(({id, outboundNode, exitNode, onwardEdges, returnEdges}) => ({
        site: {...sitePhases, id, access: makeAccess(id, outboundNode, exitNode, evidence)},
        onwardEdges, returnEdges,
    }));
    return data;
}

test("both 21:05 stop choices retain 15 minutes, while home departure at that clock misses the gap", () => {
    const result = planRecheckRoutes(input());
    assert.equal(result.schemaVersion, 1);
    assert.equal(result.returnBy, ts("04:30"));
    assert.equal(result.adaptive.status, "feasible");
    const {at, support, actions} = result.adaptive.firstRecheck;
    assert.equal(at, ts("00:35"));
    assert.equal(support.occupiedFrom, ts("00:30"));
    assert.equal(support.occupiedThrough, at);
    assert.equal(support.access.status, "verified_open");
    assert.deepEqual(support.abort.returning.steps.map(step => step.edgeId), ["abort"]);
    assert.equal(support.abort.homeArrivalAt, ts("01:05"));
    assert.equal(support.abort.drivingMs, 60 * MINUTE);
    for (const [index, action] of actions.entries()) {
        assert.equal(action.status, "feasible");
        assert.deepEqual(action.observing, {startAt: ts("01:35"), endAt: ts("01:50"), durationMs: 15 * MINUTE});
        assert.equal(action.parkedAt, ts("01:20"));
        assert.equal(action.setupAt, ts("01:20"));
        assert.equal(action.packAt, ts("01:50"));
        assert.equal(action.exitAt, ts("02:05"));
        assert.equal(action.homeArrivalAt, ts(index === 0 ? "03:25" : "03:30"));
        assert.equal(action.drivingMs, (index === 0 ? 155 : 160) * MINUTE);
    }
    for (const [index, row] of result.fixedDepartures.entries()) {
        for (const action of row.actions) {
            assert.equal(action.readyAt, ts(["01:30", "01:45", "02:05"][index]));
            assert.equal(action.gapCapacityMs, [20, 5, 0][index] * MINUTE);
            assert.equal(action.status, index === 0 ? "feasible" : "infeasible");
        }
    }
});

test("finds both latest decisions, including the exact minimum boundary", () => {
    const result = planRecheckRoutes(input());
    for (const branch of result.branches) {
        assert.equal(branch.latestHome.choiceAt, ts("00:10"));
        assert.equal(branch.latestHome.observing.durationMs, 10 * MINUTE);
        assert.equal(branch.latestStop.action.choiceAt, ts("00:40"));
        assert.equal(branch.latestStop.action.observing.durationMs, 10 * MINUTE);
        assert.equal(branch.latestStop.support.abort.homeArrivalAt, ts("01:10"));
    }
    assert.ok(result.adaptive.rechecks.find(row => row.at === ts("00:41"))
        .actions.every(action => action.reasons.includes("INSUFFICIENT_GAP")));
});

test("closed onward branch is distinct from a missing site gate", () => {
    const data = input();
    data.graph.edges.find(edge => edge.id === "onward-a").evidence.closures = [
        {startAt: ts("00:00"), endAt: ts("02:00")},
    ];
    const site = data.branches[1].site;
    site.access.records = site.access.records.filter(record => record.component !== "gate");
    const result = planRecheckRoutes(data);
    const [closed, unknown] = result.adaptive.firstRecheck.actions;
    assert.equal(closed.status, "infeasible");
    assert.deepEqual(closed.reasons, ["SEGMENT_CLOSED"]);
    assert.equal(unknown.status, "confirmation_required");
    assert.deepEqual(unknown.reasons, ["UNKNOWN_ACCESS"]);
    assert.equal(result.adaptive.status, "withheld");
    assert.ok(result.branches.every(branch => branch.latestStop === null));
});

test("a late return against the same deadline has its own reason", () => {
    const data = input();
    data.graph.edges.find(edge => edge.id === "return-a").durationMs = 170 * MINUTE;
    const result = planRecheckRoutes(data);
    const [late, feasible] = result.adaptive.firstRecheck.actions;
    assert.equal(late.status, "infeasible");
    assert.deepEqual(late.reasons, ["AFTER_SEARCH_WINDOW", "RETURN_NOT_FEASIBLE"]);
    assert.equal(feasible.status, "feasible");
    assert.equal(result.branches[0].latestHome, null);
    assert.equal(result.branches[0].latestStop, null);
    assert.equal(result.adaptive.status, "feasible");
});

test("requires parking permission throughout the stop interval", () => {
    const data = input();
    data.stop.access.records.find(record => record.component === "parking").validThrough = ts("00:34");
    const result = planRecheckRoutes(data);
    assert.equal(result.adaptive.status, "withheld");
    assert.ok(result.adaptive.reasons.includes("STOP_ACCESS_UNVERIFIED"));
    assert.ok(result.adaptive.reasons.includes("STALE_EVIDENCE"));
    assert.ok(result.adaptive.firstRecheck.actions.every(action => action.status === "withheld"));
    assert.ok(result.branches.every(branch => branch.latestStop === null && branch.latestHome));
});

test("cannot use a nominal branch as the unconditional abort route", () => {
    const data = input();
    data.graph.edges.find(edge => edge.id === "abort").evidence.closures = [
        {startAt: ts("00:00"), endAt: ts("04:30")},
    ];
    const result = planRecheckRoutes(data);
    assert.equal(result.adaptive.status, "withheld");
    assert.deepEqual(result.adaptive.reasons, ["ABORT_NOT_FEASIBLE", "SEGMENT_CLOSED"]);
    assert.equal(result.adaptive.firstRecheck.support.abort, null);
    assert.ok(result.branches.every(branch => branch.latestStop === null && branch.latestHome));
});

test("replays non-monotone return availability at actual exit times", () => {
    const data = input();
    data.graph.edges.find(edge => edge.id === "return-a").evidence.closures = [
        {startAt: ts("03:22"), endAt: ts("04:30")},
    ];
    const result = planRecheckRoutes(data);
    const [early] = result.adaptive.firstRecheck.actions;
    assert.equal(early.status, "feasible");
    assert.equal(early.observing.endAt, ts("01:47"));
    assert.equal(early.homeArrivalAt, ts("03:22"));
    assert.deepEqual(early.reasons, ["RETURN_NOT_FEASIBLE", "SEGMENT_CLOSED"]);
    assert.equal(result.branches[0].latestStop.action.choiceAt, ts("00:37"));
});

test("a gate revision received at the stop cannot rewrite the pre-departure replay", () => {
    const data = input();
    const expected = planRecheckRoutes(data);
    const original = data.stop.access.records.find(record => record.component === "gate");
    data.stop.access.records.push({
        ...original, id: "gate-2", supersedes: original.id, revision: 2, permission: "closed",
        releasedAt: ts("00:25"), receivedAt: ts("00:35"),
    });
    assert.deepEqual(planRecheckRoutes(data), expected);
});

test("rejects a reverse leg and withholds when the approach is closed", () => {
    const data = input();
    data.stop.approachEdges = ["abort"];
    assert.throws(() => planRecheckRoutes(data), /ordered directed road leg/);
    data.stop.approachEdges = ["approach"];
    data.graph.edges[0].evidence.closures = [{startAt: ts("00:00"), endAt: ts("02:00")}];
    const result = planRecheckRoutes(data);
    assert.equal(result.adaptive.status, "withheld");
    assert.equal(result.adaptive.firstRecheck, null);
    assert.deepEqual(result.adaptive.reasons, ["SHARED_APPROACH_UNAVAILABLE", "SEGMENT_CLOSED"]);
});
