import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {chooseRecheckAction, evaluateRecheckPolicy, recheckAlternatives} from "./recheck_policy.mjs";
import {planRecheckRoutes} from "./recheck_routes.mjs";

const experiments = new URL("../../../../docs/experiments/", import.meta.url);
const read = path => JSON.parse(readFileSync(new URL(path, experiments), "utf8"));
const fixture = read("avalon-recheck/switching/tables.json");
const routes = read("avalon-recheck/alternatives/fixture.json");
const ts = clock => `2027-01-10T${clock}:00Z`;
const at = ts("00:35");
const decisionUtc = ts("00:00");
const limits = {eventStartUtc: ts("01:30"), eventEndUtc: ts("01:50"),
    minimumContinuousSeconds: 600, returnDeadlineUtc: ts("04:30")};
const preferences = {strictness: 1, delayWeight: 0, goalMinutes: 20, hourlyEffort: 0, regretWeight: 0,
    maxOutboundDriveSeconds: 5400};

const table = {
    feed: "branch-cloud", previousSnapshot: "cloud-initial",
    bySnapshot: {LL: "LL", LH: "LH", HL: "HL", HH: "HH", "cloud-revision": "LH"},
    actions: {LL: "A", LH: "B", HL: "A", HH: "A", stale: "abort", absent: "abort", uninformative: "A"},
};

const history = label => ({cutoff: at, support: [{feed: table.feed, snapshot: {snapshot_id: label},
    arrival: true, setup: true, continuous: true, reasons: []}]});

function alternative(id, group, drive, waitSeconds) {
    return {id, group, waitSeconds, evidence: {access: "verified_open", outboundDriveSeconds: drive * 60,
        returnDriveSeconds: 0, readyUtc: limits.eventStartUtc, observingEndUtc: limits.eventEndUtc,
        returnUtc: ts("03:00")}};
}

function point(value, mode) {
    const status = mode ?? (value === 0 ? "fail" : "pass");
    return {qualityScoreBounds: value == null ? undefined : [value, value],
        intervals: [{startUtc: limits.eventStartUtc, endUtc: limits.eventEndUtc, status}]};
}

function makeCase({id, label, A, B, home, weight = 0.5, drives = [0, 0], stopSeconds = 300, memberId = id}) {
    return {id, memberId, weight, history: history(label), at, alternatives: [
        alternative("A", "stop", drives[0], stopSeconds), alternative("B", "stop", drives[1], stopSeconds),
        alternative("abort", "stop", 0, stopSeconds), alternative("direct-A", "original", drives[0], 0),
        alternative("direct-B", "original", drives[1], 0),
    ], outcomes: {A: point(A), B: point(B), "direct-A": point(A), "direct-B": point(B),
        abort: point(0), home: point(home)}};
}

const run = (cases, overrides = {}) => evaluateRecheckPolicy({cases, table, limits, decisionUtc, preferences,
    weightBasis: "declared synthetic joint cases", ...overrides});
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-12, `${actual} vs ${expected}`);
const candidate = (result, id) => result.candidates.find(entry => entry.id === id);
const margin = (result, id) => result.comparisons.find(({ids}) => ids[0] === "switch" && ids[1] === id);
const twoUpdates = () => fixture.twoUpdates.map((row, i) => makeCase({...row, id: `case-${i}`, label: row.signal}));

test("pairs both baselines on the same members and ignores unseen outcomes when choosing", () => {
    const cases = twoUpdates();
    const result = run(cases);
    assert.deepEqual(result.decisions.map(row => row.actionId), ["A", "B"]);
    assert.deepEqual(result.memberWeights, cases.map(({memberId}) => ({memberId, weight: 0.5})));
    near(candidate(result, "switch").netBounds[0], 0.8);
    near(candidate(result, "A").netBounds[0], 0.5);
    near(candidate(result, "home").netBounds[0], 0.9);
    assert.deepEqual(result.stop.bestIds, ["A", "B"]);
    assert.deepEqual(result.original.bestIds, ["home"]);
    near(margin(result, "A").bounds[0], 0.3);
    near(margin(result, "home").bounds[0], -0.1);
    assert.equal(result.status, "switch-behind");

    for (const row of cases) [row.outcomes.A, row.outcomes.B] = [row.outcomes.B, row.outcomes.A];
    assert.deepEqual(run(cases).decisions, result.decisions);
    cases[1].history = cases[0].history;
    const same = run(cases);
    assert.deepEqual(same.decisions.map(row => row.actionId), ["A", "A"]);
});

test("an uninformative signal and all constant actions give zero optimal switching gain", () => {
    const cases = twoUpdates().map(row => ({...row, history: history("unmapped")}));
    for (const action of ["A", "B", "abort"]) {
        const result = run(cases, {table: {...table, actions: {...table.actions, uninformative: action}}});
        assert.ok(result.decisions.every(row => row.signal === "uninformative" && row.actionId === action));
        for (const pair of result.stop.margins) near(pair.bounds[0], action === "abort" ? -0.5 : 0);
    }
});

test("preference changes reuse the same outcomes and charge stop and round-trip effort once", () => {
    const cases = fixture.burdenMinutes.map((drives, i) => makeCase({
        id: `burden-${i}`, label: "HL", A: 0.5, B: 0.5, home: 0.25, drives,
    }));
    for (const row of cases) {
        for (const option of row.alternatives.filter(option => option.evidence.outboundDriveSeconds > 0)) {
            option.evidence.outboundDriveSeconds -= 1800;
            option.evidence.returnDriveSeconds += 1800;
        }
    }
    const baseline = run(cases);
    near(candidate(baseline, "A").meanDriveMinutesBounds[0], 45);
    near(candidate(baseline, "B").meanDriveMinutesBounds[0], 75);
    const repriced = run(cases, {preferences: {...preferences, hourlyEffort: 0.12, hourlyWait: 0.12}});
    assert.deepEqual(repriced.stop.bestIds, ["A"]);
    near(candidate(repriced, "A").netBounds[0], 0.5 - 0.09 - 0.01);
    near(candidate(repriced, "B").netBounds[0], 0.5 - 0.15 - 0.01);
    near(margin(repriced, "direct-A").bounds[0], -0.01);
    assert.deepEqual(repriced.decisions, baseline.decisions);
});

test("two calibrated joint tables share marginal evidence and give opposite net waiting gains", () => {
    const margins = [];
    for (const [model, signals] of Object.entries(fixture.calibration)) {
        const cases = Object.entries(signals).flatMap(([label, pairs]) => pairs.map(pair => makeCase({
            id: `${label}:${pair}`, memberId: label, label, A: Number(pair[0]), B: Number(pair[1]),
            home: 0, weight: 1 / (4 * pairs.length), stopSeconds: 360,
        })));
        for (const [index, option] of ["A", "B"].entries()) {
            let marginalLoss = 0;
            for (const [level, probability] of Object.entries(fixture.forecast)) {
                const rows = cases.filter(row => row.memberId[index] === level);
                const mass = rows.reduce((sum, row) => sum + row.weight, 0);
                const success = row => row.outcomes[option].qualityScoreBounds[0];
                near(rows.reduce((sum, row) => sum + row.weight * success(row), 0) / mass, probability);
                marginalLoss += rows.reduce((sum, row) => sum + row.weight * (success(row) - probability) ** 2, 0);
            }
            near(marginalLoss, 3 / 16);
        }
        const pairs = ["00", "01", "10", "11"];
        let jointLoss = 0;
        for (const pair of pairs) {
            near(cases.filter(row => row.id.endsWith(pair)).reduce((sum, row) => sum + row.weight, 0), 0.25);
            for (const row of cases) {
                const probabilities = [...row.memberId].map(level => fixture.forecast[level]);
                const predicted = [...pair].reduce((p, bit, i) => p * (bit === "1" ? probabilities[i] : 1 - probabilities[i]), 1);
                jointLoss += row.weight * (predicted - Number(row.id.endsWith(pair))) ** 2;
            }
        }
        near(jointLoss, 33 / 64);
        const result = run(cases, {preferences: {...preferences, hourlyWait: fixture.waitCost / (360 / 3600)}});
        assert.equal(result.memberWeights.length, 4);
        assert.ok(result.memberWeights.every(row => row.weight === 0.25));
        assert.deepEqual(result.stop.bestIds, ["A", "B"]);
        assert.deepEqual(result.original.bestIds, ["direct-A", "direct-B"]);
        near(margin(result, "A").bounds[0], model === "I" ? 0 : 0.25);
        const delta = margin(result, "direct-A").bounds[0];
        near(delta, model === "I" ? -0.1 : 0.15);
        margins.push(delta);
        const conditional = run(cases, {weightBasis: null});
        assert.equal(conditional.status, "conditional");
        assert.equal(conditional.memberWeights, null);
        assert.equal(margin(conditional, "direct-A").bounds, null);
        assert.ok(margin(conditional, "direct-A").rows.every(row => row.net && row.weight === null));
    }
    assert.ok(Math.min(...margins) < 0 && Math.max(...margins) > 0);
});

test("keeps failed and unknown outcomes while sharing the selected continuation's missing evidence", () => {
    const cases = twoUpdates();
    cases[0].outcomes.A = point(null, "unknown");
    cases[1].outcomes.B = point(0, "fail");
    const result = run(cases);
    const selected = candidate(result, "switch");
    assert.deepEqual(selected.rows.map(row => row.observation), ["unknown", "fail"]);
    assert.deepEqual(selected.netBounds, [0, 0.5]);
    assert.deepEqual(margin(result, "A").rows[0].net, [0, 0]);
    assert.deepEqual(margin(result, "home").bounds.map(value => Math.round(value * 10)), [-9, -4]);
});

function routeInput() {
    // Align the #733 Jan 9 evening with the #734 Jan 10 evening.
    const data = JSON.parse(JSON.stringify(routes).replaceAll("2027-01-10", "2027-01-11")
        .replaceAll("2027-01-09", "2027-01-10"));
    const template = read("avalon-reachability/access/simulated-access.json").document;
    const makeAccess = (candidateId, roadEndpoint, exit) => {
        const components = Object.fromEntries(Object.keys(template.components)
            .map(key => [key, `${candidateId}-${key}`]));
        Object.assign(components, {roadEndpoint, exit});
        return {...template, candidateId, components, records: template.records.map(record => ({
            ...record, ...data.evidence, candidateId, segmentId: components[record.component],
            ...(record.component === "gate" ? {permittedFrom: data.evidence.validFrom,
                permittedThrough: data.evidence.validThrough} : {}),
        }))};
    };
    for (const edge of data.graph.edges) {
        edge.evidence = {...data.evidence, id: `status-${edge.id}`, closures: []};
    }
    const {stop, branches, sitePhases} = data;
    stop.access = makeAccess(stop.id, stop.node, stop.node);
    data.branches = branches.map(({id, outboundNode, exitNode, onwardEdges, returnEdges}) => ({
        site: {...sitePhases, id, access: makeAccess(id, outboundNode, exitNode)}, onwardEdges, returnEdges,
    }));
    return data;
}

function frozenHistories() {
    const output = execFileSync("python3", ["-B", "-c", `
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
from poc.map.server.avalon.recheck_history import replay_decision

path = Path("docs/experiments/avalon-recheck/histories/simulated.json")
fixture = json.loads(path.read_text())
options = {key: fixture[key] for key in ("feeds", "arrival", "setup", "end")}
records = fixture["records"]
late = deepcopy(records)
late[1]["parentReceipts"][-1] = "2027-01-10T21:06:00-03:30"
late_changed = deepcopy(late)
late_changed[1]["snapshotId"] = "unseen-other-revision"
print(json.dumps([asdict(replay_decision(rows, cutoff=fixture["cutoffs"][1], **options).history)
                  for rows in (records, late, late_changed, late[2:])]))
`], {cwd: new URL("../../../../", import.meta.url), encoding: "utf8"});
    return JSON.parse(output);
}

test("uses only the serialized #734 history at the verified #733 stop", () => {
    const [fresh, late, lateChanged, absent] = frozenHistories();
    assert.deepEqual(late, lateChanged);
    const input = routeInput();
    const result = planRecheckRoutes(input);
    const projected = recheckAlternatives(result);
    const localTable = {...table, actions: {...table.actions, LH: "fixture-b"}};
    const decide = (history, choices = projected) => chooseRecheckAction({
        ...choices, history, table: localTable, maxOutboundDriveSeconds: 5400,
    });
    assert.equal(Date.parse(projected.at), Date.parse(fresh.cutoff));
    assert.deepEqual(decide(fresh), {signal: "LH", actionId: "fixture-b"});
    assert.deepEqual(decide(late), {signal: "stale", actionId: "abort"});
    assert.deepEqual(decide(lateChanged), decide(late));
    assert.deepEqual(decide(absent), {signal: "absent", actionId: "abort"});
    assert.deepEqual(decide(absent, {...projected, at: result.decisionAt}), {signal: "absent", actionId: "abort"});
    assert.deepEqual(projected.alternatives.filter(row => row.group === "stop").map(row =>
        [row.waitSeconds, row.evidence.outboundDriveSeconds, row.evidence.returnDriveSeconds]),
    [[300, 4500, 4800], [300, 4500, 5100], [300, 1800, 1800]]);

    input.graph.edges.find(edge => edge.id === "abort").evidence.closures = [
        {startAt: result.decisionAt, endAt: result.returnBy},
    ];
    const withheld = recheckAlternatives(planRecheckRoutes(input));
    assert.deepEqual(decide(fresh, withheld), {signal: "LH", actionId: null});
    assert.ok(withheld.alternatives.find(row => row.id === "abort").reasons.includes("ABORT_NOT_FEASIBLE"));
});

test("the stop can lose an observing opportunity once through the actual scheduled window", () => {
    const result = planRecheckRoutes(routeInput());
    const projected = recheckAlternatives(result);
    const localTable = {...table, actions: {...table.actions, LH: "fixture-b"}};
    const [fresh] = frozenHistories();
    const start = result.gap.startAt;
    const firstFiveEnd = new Date(Date.parse(start) + 300_000).toISOString();
    const intervals = [{startUtc: start, endUtc: firstFiveEnd, status: "pass"},
        {startUtc: firstFiveEnd, endUtc: result.gap.endAt, status: "fail"}];
    const qualityIntervals = [
        {startMs: Date.parse(start), endMs: Date.parse(firstFiveEnd), effectiveCloud: 0},
        {startMs: Date.parse(firstFiveEnd), endMs: Date.parse(result.gap.endAt), effectiveCloud: 1},
    ];
    const schedule = {intervals, qualityIntervals};
    const outcomes = Object.fromEntries(projected.alternatives.map(row => [row.id, schedule]));
    Object.assign(outcomes, {home: schedule, abort: point(0)});
    const scored = run([{...projected, id: "joined", memberId: "member-1", history: fresh, outcomes, weight: 1}], {
        table: localTable, decisionUtc: result.decisionAt, limits: {
            eventStartUtc: start, eventEndUtc: result.gap.endAt, minimumContinuousSeconds: 300,
            returnDeadlineUtc: result.returnBy,
        },
    });
    assert.equal(candidate(scored, "switch").rows[0].observation, "fail");
    assert.equal(candidate(scored, "home").rows[0].observation, "pass");
    near(candidate(scored, "switch").netBounds[0], 0);
    near(candidate(scored, "home").netBounds[0], -Math.expm1(-0.25));
    assert.ok(scored.original.bestIds.includes("home"));
});
