import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {planTripWindows} from "./trip_windows.mjs";

const MINUTE = 60_000;
const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url)));
const report = "../../../../docs/experiments/avalon-reachability/";
const fixture = read(report + "windows/fixture.json");
const accessFixture = read(report + "access/simulated-access.json");

function synthetic() {
    const {site, ...input} = structuredClone(fixture);
    const access = structuredClone(accessFixture.document);
    for (const record of access.records) {
        record.validThrough = record.expiresAt = input.returnBy;
        if (record.component === "gate") record.permittedThrough = input.returnBy;
    }
    input.sites = [{...site, access}];
    for (const edge of input.graph.edges) {
        edge.evidence = {
            id: edge.id + "-synthetic-status", releasedAt: "2026-12-22T23:10:00Z",
            receivedAt: "2026-12-22T23:15:00Z", validFrom: input.decisionAt,
            validThrough: input.returnBy, expiresAt: input.returnBy, closures: [],
        };
    }
    return input;
}

const local = time => new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/St_Johns", hour: "2-digit", minute: "2-digit",
}).format(new Date(time));

test("common deadline yields twenty minutes now and five after the fixed delay", () => {
    const result = planTripWindows(synthetic());
    const [stay, now, later] = result.plans;
    assert.deepEqual(result.plans.map(plan => plan.kind), ["stay", "now", "fixed_delay"]);
    assert.equal(local(result.returnBy), "22:30");
    assert.equal(stay.status, "feasible");
    assert.equal(stay.homeArrivalAt, result.returnBy);
    assert.equal(stay.latest.outbound, null);
    assert.equal(now.status, "feasible");
    assert.deepEqual([now.departAt, now.readyAt, now.latestEndAt, now.homeArrivalAt].map(local),
        ["20:00", "21:00", "21:20", "22:30"]);
    assert.equal(now.latest.outbound.drivingMs, 40 * MINUTE);
    assert.equal(now.latest.window.returnRoutes[0].drivingMs, 55 * MINUTE);
    assert.equal(local(now.latest.window.returnRoutes[0].departedAt), "21:35");
    assert.equal(now.slackMs, 0);
    assert.equal(now.alternatives[0].attainable.length, 20);
    assert.equal(later.status, "infeasible");
    assert.deepEqual([later.readyAt, later.latestEndAt].map(local), ["21:15", "21:20"]);
    assert.equal(later.latest.window.durationMs, 5 * MINUTE);
    assert.ok(later.reasons.includes("BELOW_CONTINUOUS_MINIMUM"));
});

test("gate deadline shortens the latest attainable window and missing gate requires confirmation", () => {
    const input = synthetic();
    const records = input.sites[0].access.records;
    records.find(record => record.component === "gate").permittedThrough = "2026-12-23T00:50:00Z";
    const [, now, later] = planTripWindows(input).plans;
    assert.equal(now.status, "infeasible");
    assert.equal(local(now.latestEndAt), "21:05");
    assert.equal(local(now.latest.window.exitAt), "21:20");
    assert.equal(local(now.homeArrivalAt), "22:15");
    assert.equal(now.slackMs, 15 * MINUTE);
    assert.ok(now.reasons.includes("GATE_RETURN_BLOCKED"));
    assert.equal(later.latestEndAt, null);

    input.sites[0].access.records = records.filter(record => record.component !== "gate");
    const unresolved = planTripWindows(input).plans[1];
    assert.equal(unresolved.status, "confirmation_required");
    assert.ok(unresolved.reasons.includes("UNKNOWN_ACCESS"));
    assert.equal(unresolved.latestEndAt, null);
});

test("access occupancy includes parking, walk, setup, cooldown, packing and complete exit", () => {
    const plan = planTripWindows(synthetic()).plans[1];
    const segments = Object.fromEntries(plan.latest.window.access.segments.map(segment =>
        [segment.stage, [local(segment.start), local(segment.end)]]));
    assert.deepEqual(segments, {
        roadIn: ["20:40", "20:40"], parked: ["20:40", "21:33"], walkIn: ["20:45", "20:50"],
        observing: ["20:50", "21:27"], walkOut: ["21:27", "21:33"], exit: ["21:33", "21:35"],
        gate: ["20:40", "21:35"],
    });
});

test("an earlier closure can create a gap in feasible return departures", () => {
    const input = synthetic();
    const edge = input.graph.edges[1];
    // A closure [21:15, 21:25) local makes several early returns overlap it.
    edge.evidence.closures = [{startAt: "2026-12-23T00:45:00Z", endAt: "2026-12-23T00:55:00Z"}];
    const now = planTripWindows(input).plans[1];
    assert.equal(now.status, "feasible");
    assert.deepEqual(now.alternatives[0].attainable.map(window => window.durationMs / MINUTE),
        Array.from({length: 11}, (_, index) => index + 10));
    assert.ok(now.reasons.includes("SEGMENT_CLOSED"));

    // Move the closure late enough that a shorter observing window remains valid.
    edge.evidence.closures = [{startAt: "2026-12-23T01:55:00Z", endAt: "2026-12-23T02:10:00Z"}];
    const shorter = planTripWindows(input).plans[1];
    assert.equal(local(shorter.latestEndAt), "21:15");
    assert.ok(shorter.reasons.includes("SEGMENT_CLOSED"));
});

test("the same labelled delay is applied across sites and both road legs", () => {
    const input = synthetic();
    const second = structuredClone(input.sites[0]);
    second.id += "-second";
    second.access.candidateId = second.id;
    for (const record of second.access.records) record.candidateId = second.id;
    input.sites.push(second);
    input.scenario = {id: "simulated-shared-delay", outboundDelayMs: 5 * MINUTE, returnDelayMs: 6 * MINUTE};
    const result = planTripWindows(input);
    assert.equal(result.scenarioId, input.scenario.id);
    for (const plan of result.plans) assert.equal(plan.scenarioId, result.scenarioId);
    for (const plan of result.plans.filter(item => item.kind === "now")) {
        assert.deepEqual([plan.departAt, plan.readyAt, plan.latestEndAt].map(local), ["20:05", "21:05", "21:14"]);
        assert.equal(local(plan.latest.window.returnRoutes[0].departedAt), "21:35");
        assert.equal(plan.latest.window.durationMs, 9 * MINUTE);
        assert.equal(plan.status, "infeasible");
    }
});

test("cap, unresolved return and model-only routing stay distinguishable", () => {
    const input = synthetic();
    input.outboundDrivingCapMs -= MINUTE;
    assert.ok(planTripWindows(input).plans[1].reasons.includes("OUTBOUND_DRIVING_CAP"));
    assert.equal(planTripWindows(input).plans[1].status, "infeasible");

    input.outboundDrivingCapMs += MINUTE;
    delete input.graph.edges[1].evidence;
    assert.equal(planTripWindows(input).plans[1].status, "confirmation_required");
    input.graph.evidenceMode = "static_model";
    delete input.graph.edges[0].evidence;
    const modeled = planTripWindows(input).plans[1];
    assert.equal(modeled.status, "confirmation_required");
    assert.ok(modeled.reasons.includes("STATIC_ROUTE_ONLY"));
});

test("a late change to access cannot enter the frozen decision", () => {
    const input = synthetic();
    const gate = input.sites[0].access.records.find(record => record.component === "gate");
    const before = planTripWindows(input);
    input.sites[0].access.records.push({...gate, id: "late-gate", revision: 2, supersedes: gate.id,
        receivedAt: "2026-12-22T23:31:00Z", permission: "closed"});
    assert.deepEqual(planTripWindows(input), before);
});

test("invalid or unbounded inputs fail explicitly", () => {
    assert.throws(() => planTripWindows({...synthetic(), finishStepMs: 1}), RangeError);
    assert.throws(() => planTripWindows({...synthetic(), decisionAt: "2026-12-22T20:00:00-03:30"}), RangeError);
});

test("slower outbound routes retain their own readiness and attainable windows", () => {
    const input = synthetic();
    const out = input.graph.edges[0];
    input.graph.edges.push({...structuredClone(out), id: "slower-away", durationMs: 55 * MINUTE});
    input.outboundDrivingCapMs = 55 * MINUTE;
    const [, now] = planTripWindows(input).plans;
    assert.equal(now.status, "feasible");
    assert.equal(now.alternatives.length, 2);
    assert.equal(local(now.alternatives[1].readyAt), "21:15");
    assert.equal(local(now.latestQualifying.window.endAt), "21:20");
    assert.equal(now.latestQualifying.outbound.drivingMs, 40 * MINUTE);
    assert.equal(now.alternatives[1].attainable.at(-1).durationMs, 5 * MINUTE);
});
