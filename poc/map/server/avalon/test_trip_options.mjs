import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {evaluateTripLimits} from "./trip_limits.mjs";
import {buildTripOptions} from "./trip_options.mjs";

const MINUTE = 60_000;
const read = path => JSON.parse(readFileSync(new URL("../../../../docs/experiments/" + path, import.meta.url)));
const source = read("33-trip-options/fixture.json");
const reference = read("jupiter-trip-replay/expected.json");
const fixture = read("trip-preferences/options/fixture.json");
const accessTemplate = read("avalon-reachability/access/simulated-access.json").document;

function jupiter() {
    const {cutoff: decisionAt, return_by: returnBy} = source;
    const [home, away, delayed] = source.options;
    const [{id, weight, visible, release_utc, receipt_utc}] = source.scenarios;
    const access = structuredClone(accessTemplate);
    access.candidateId = away.site;
    for (const record of access.records) {
        record.candidateId = away.site;
        record.releasedAt = release_utc;
        record.receivedAt = receipt_utc;
        record.validFrom = decisionAt;
        record.validThrough = record.expiresAt = returnBy;
        if (record.component === "gate") {
            record.permittedFrom = decisionAt;
            record.permittedThrough = returnBy;
        }
    }
    const phases = option => ({
        id: option.site, setupMs: option.setup * MINUTE, cooldownMs: option.cooldown * MINUTE,
        packingMs: option.packing * MINUTE,
    });
    const edges = [
        {id: "jupiter-outbound", from: home.site, to: access.components.roadEndpoint, durationMs: away.outbound * MINUTE},
        {id: "jupiter-return", from: access.components.exit, to: home.site, durationMs: away.return_drive * MINUTE},
    ].map(edge => ({...edge, kind: "road", evidence: {
        id: edge.id + "-simulated-status", releasedAt: release_utc, receivedAt: receipt_utc,
        validFrom: decisionAt, validThrough: returnBy, expiresAt: returnBy, closures: [],
    }}));
    const {target, mode, model, sourceId, snapshot, memberId, weatherRun, hourlyCloud} = fixture;
    const sites = [home.site, away.site];
    const pathIdentity = {
        family: "synthetic", provider: "fixture", statistic: "member", model, trackId: memberId,
        initialization: weatherRun.initialization, revision: weatherRun.revision,
    };
    const path = {
        identity: pathIdentity, weight,
        records: [{source: "211-hourly-context-control", run: weatherRun}],
        points: Object.fromEntries(sites.map(site => [site, {
            samples: hourlyCloud[site].map((value, index) => {
                const valid = `2027-01-10T0${index + 1}:00:00Z`;
                return {valid, interval: [valid, valid], status: value == null ? "masked" : "value", value};
            }),
        }])),
    };
    return {
        target, mode, model,
        routing: {
            decisionAt, returnBy, minimumMs: away.goal_minutes * MINUTE, delayMs: delayed.depart_after * MINUTE,
            outboundDrivingCapMs: away.outbound * MINUTE, home: {...phases(home), node: home.site},
            sites: [{...phases(away), vehicle: "passenger_car", parkingMs: 0, walkInMs: 0,
                walkOutMs: 0, exitMs: 0, access}],
            graph: {version: "jupiter-routes-v1", evidenceMode: "simulation",
                vertices: [home.site, access.components.roadEndpoint, access.components.exit], edges},
        },
        scenarios: [{id, weight, memberId, outboundDelayMs: 0, returnDelayMs: 0, pathIdentity, path,
            snapshots: Object.fromEntries(sites.map(site => [site, snapshot]))}],
        traces: sites.map(site => {
            const [[clearStart, clearEnd]] = visible[site];
            return {version: "avalon-stipulated-visibility/v1", evidence_kind: "simulation",
                sourceId, snapshot, scenario: id, target, site, memberId,
                rows: [[decisionAt, clearStart, "fail"], [clearStart, clearEnd, "pass"],
                    [clearEnd, returnBy, "fail"]].map(([start, end, status]) => ({
                    valid_utc: start,
                    weather: {release_utc, receipt_utc, complete_receipt_utc: receipt_utc,
                        cutoff_utc: decisionAt, valid_utc: start, model, eligibility: "available"},
                    methods: [{method: mode, status, key: {
                        snapshot, scenario: id, site, target, instrument: mode, start_utc: start, end_utc: end,
                    }}],
                })),
            };
        }),
    };
}

const chosen = result => result.scenarioPlans[0].evidence.filter(row => row.instrument === result.mode);

test("Jupiter options retain timing and give 20, 20 and 5 minutes with zero immediate gain", () => {
    const input = jupiter();
    const result = buildTripOptions(input);
    const rows = chosen(result);
    assert.equal(result.version, "avalon-trip-options/v1");
    assert.equal(result.origin, "home");
    assert.deepEqual(rows.map(row => row.usableMinutes), reference.trace.options.map(row => row.usable_minutes));
    assert.deepEqual(rows.map(row => row.usableMinutes), [20, 20, 5]);
    assert.deepEqual(rows.map(row => row.gainOverHomeMinutes), [0, 0, -15]);
    assert.deepEqual(rows.map(row => row.readyUtc), ["00:15", "01:30", "01:45"].map(time =>
        "2027-01-10T" + time + ":00.000Z"));
    const [home, now, later] = result.scenarioPlans[0].plans;
    assert.equal(now.latest.window.homeArrivalAt, "2027-01-10T04:30:00.000Z");
    assert.equal(now.latest.window.returnRoutes[0].departedAt, "2027-01-10T03:15:00.000Z");
    assert.equal(now.latest.window.returnRoutes[0].steps[0].evidenceId, "jupiter-return-simulated-status");
    assert.equal(result.logistics.sites[0].packingMs, 10 * MINUTE);
    assert.equal(rows[0].hourlyWeather.samples[0].value, 0.9);
    assert.equal(rows[1].hourlyWeather.samples[0].status, "masked");
    assert.deepEqual(rows.map(row => row.weight), [1, 1, 1]);
    const other = result.scenarioPlans[0].evidence.filter(row => row.instrument !== result.mode);
    assert.ok(other.every(row => row.usableMinutes === null && row.evidence.length === 0));

    const limits = evaluateTripLimits({
        plans: [home, now, later].map(plan => ({id: plan.planId, kind: plan.kind === "stay" ? "home" : "away"})),
        scenarios: [{id: "clear", weight: 1, byPlan: Object.fromEntries(rows.map(row => [row.planId, row]))}],
        limits: {eventStartUtc: result.decisionUtc, eventEndUtc: result.returnDeadlineUtc,
            maxOutboundDriveSeconds: 4500, returnDeadlineUtc: result.returnDeadlineUtc, minimumContinuousSeconds: 600},
    });
    assert.deepEqual(limits.map(row => row.observation), ["pass", "pass", "fail"]);
    assert.deepEqual(limits.map(row => row.eligibility), ["eligible", "eligible", "eligible"]);
});

test("reversing both site order and time rows preserves the matches", () => {
    const input = jupiter();
    const before = buildTripOptions(input);
    input.traces.reverse().forEach(trace => trace.rows.reverse());
    assert.deepEqual(buildTripOptions(input), before);
});

test("a late revision cannot replace the pinned ready-time evidence", () => {
    const input = jupiter();
    const before = chosen(buildTripOptions(input));
    const late = structuredClone(input.traces[1]);
    for (const row of late.rows) {
        row.weather.complete_receipt_utc = "2027-01-10T00:10:00Z";
        row.methods[0].status = "fail";
    }
    input.traces.unshift(late);
    const result = buildTripOptions(input);
    assert.deepEqual(chosen(result), before);
    assert.ok(result.scenarioPlans[0].audit.every(entry => entry.reason === "AFTER_DECISION_CUTOFF"));
    assert.equal(result.scenarioPlans[0].audit.length, 3);
});

test("a mismatched member, incompatible snapshot and missing receipt remain unavailable", () => {
    const input = jupiter();
    input.traces[1].memberId = "01";
    const wrong = structuredClone(input.traces[1]);
    wrong.snapshot = "different-snapshot";
    const missing = structuredClone(input.traces[1]);
    delete missing.rows[1].weather.receipt_utc;
    input.traces.push(wrong, missing);
    input.scenarios[0].path.identity = {...input.scenarios[0].path.identity, trackId: "01"};
    const result = buildTripOptions(input);
    assert.deepEqual(chosen(result).map(row => row.usableMinutes), [20, null, null]);
    assert.ok(chosen(result).every(row => row.hourlyWeather === null && row.weight === 1));
    assert.deepEqual(new Set(result.scenarioPlans[0].audit.map(entry => entry.reason)),
        new Set(["MEMBER_MISMATCH", "INCOMPATIBLE_SNAPSHOT_OR_MODEL", "MISSING_OR_INVALID_SOURCE_TIMES",
            "INCOMPATIBLE_WEATHER_PATH"]));
});

test("an unsupported scenario retains its original weight and cannot borrow another scenario", () => {
    const input = jupiter();
    input.scenarios[0].weight = 0.25;
    input.scenarios[0].path.weight = 0.25;
    input.scenarios.push({...input.scenarios[0], id: "missing", weight: 0.75, path: undefined});
    const result = buildTripOptions(input);
    const selected = result.scenarioPlans.map(scenario =>
        scenario.evidence.filter(row => row.instrument === result.mode));
    assert.deepEqual(selected.map(rows => rows.map(row => [row.weight, row.usableMinutes])),
        [[[0.25, 20], [0.25, 20], [0.25, 5]], [[0.75, null], [0.75, null], [0.75, null]]]);
});

test("overlapping versions do not double count and access without permission cannot create a visit", () => {
    const input = jupiter();
    input.traces.push(structuredClone(input.traces[1]));
    assert.ok(chosen(buildTripOptions(input))[1].reasons.includes("OVERLAPPING_METHOD_SUPPORT"));
    input.routing.sites[0].access.records.find(record => record.component === "gate").permission = "closed";
    const row = chosen(buildTripOptions(input))[1];
    assert.equal(row.usableMinutes, null);
    assert.equal(row.evidence.length, 0);
    assert.ok(row.reasons.includes("NO_VERIFIED_WINDOW"));
});

test("actual #722 method records retain their point and exposure support", {
    skip: process.env.DIRECTION_REPLAY !== "1" && "Run with DIRECTION_REPLAY=1 and cached uv dependencies",
}, () => {
    const trace = JSON.parse(execFileSync("uv", ["run", "--offline", "--with", "fastapi", "python", "-B", "-c",
        "import json; from fastapi.encoders import jsonable_encoder; from poc.map.server.avalon.routes import _synthetic_direction_replay; print(json.dumps(jsonable_encoder(_synthetic_direction_replay('bank'))))",
    ], {cwd: new URL("../../../../", import.meta.url),
        env: {...process.env, PYTHONPATH: "poc/map/server"}, encoding: "utf8"}));
    const input = jupiter();
    input.routing.sites[0].id = trace.site;
    input.routing.sites[0].access.candidateId = trace.site;
    for (const record of input.routing.sites[0].access.records) record.candidateId = trace.site;
    input.scenarios = [{id: trace.scenario, weight: 1, outboundDelayMs: 0, returnDelayMs: 0,
        snapshots: {home: "missing-home", [trace.site]: trace.snapshot}}];
    input.traces = [trace];
    input.model = trace.rows[0].weather.model;

    const result = buildTripOptions(input);
    const [, now, later] = result.scenarioPlans[0].plans;
    const rows = result.scenarioPlans[0].evidence.filter(row => row.planId === now.planId);
    assert.deepEqual(rows.map(row => row.evidence[0].method.status), ["pass", "unknown", "unknown"]);
    assert.deepEqual(rows.map(row => row.usableMinutes), [null, null, null]);
    assert.deepEqual(rows.map(row => row.intervals), [[], [], []]);
    assert.equal(rows[0].evidence[0].method.key.end_utc, "2027-01-10T01:30:00Z");
    assert.equal(rows[1].evidence[0].method.key.end_utc, "2027-01-10T01:30:04Z");
    assert.equal(rows[1].evidence[0].weather.complete_receipt_utc, "2027-01-09T23:00:00Z");
    assert.ok(result.scenarioPlans[0].evidence.filter(row => row.planId === later.planId)
        .every(row => row.evidence.length === 0));
});
