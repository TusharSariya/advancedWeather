import assert from "node:assert/strict";
import test from "node:test";
import {findTimedPaths} from "./timed_paths.mjs";

const minute = 60_000;
const day = Date.parse("2026-12-23T00:00:00Z");
const time = minutes => new Date(day + minutes * minute).toISOString();
const edgeIds = route => route.steps.map(step => step.edgeId);
const known = (edgeId, fields = {}) => ({
    id: `status-${edgeId}`,
    releasedAt: time(-20), receivedAt: time(-10),
    validFrom: time(0), validThrough: time(300), expiresAt: time(300),
    closures: [],
    ...fields,
});
const road = (id, from, to, minutes, evidence = known(id)) =>
    ({id, from, to, kind: "road", durationMs: minutes * minute, evidence});
const graph = (vertices, edges) => ({version: "synthetic-1", evidenceMode: "simulation", vertices, edges});
const leg = (from, to, at, until = 300) => ({from, to, departAt: time(at), latestArrivalAt: time(until)});

const home = "home";
const site = "road-in";
const exit = "site-exit";
const alternative = "detour";
const trip = {decisionAt: time(0), outbound: leg(home, site, 15), return: leg(exit, home, 180)};

test("direction-specific road endpoint and exit retain 40 and 55 minutes plus slower alternatives", () => {
    const network = graph([home, site, exit, alternative], [
        road("out", home, site, 40), road("back", exit, home, 55),
        road("out-alt-1", home, alternative, 25), road("out-alt-2", alternative, site, 25),
        road("back-alt-1", exit, alternative, 30), road("back-alt-2", alternative, home, 35),
    ]);
    const result = findTimedPaths(network, trip);
    assert.equal(result.graphVersion, "synthetic-1");
    assert.equal(result.outbound.status, "feasible");
    assert.equal(result.return.status, "feasible");
    assert.deepEqual(result.outbound.routes.map(r => r.drivingMs / minute), [40, 50]);
    assert.deepEqual(result.return.routes.map(r => r.drivingMs / minute), [55, 65]);
    assert.equal(result.return.routes[0].departedAt, time(180));
    assert.equal(result.return.routes[0].arrivedAt, time(235));
    assert.equal(result.return.routes[0].routeId, '[["back",null]]');
    assert.equal(result.return.routes[0].steps[0].evidenceId, "status-back");
});

test("the return shortcut closes mid-segment while the outbound stays open", () => {
    const closure = {startAt: time(185), endAt: time(240)};
    const network = graph([home, site, exit, alternative], [
        road("out", home, site, 40),
        road("shortcut", exit, home, 45, known("shortcut", {closures: [closure]})),
        road("detour-in", exit, alternative, 30), road("detour-out", alternative, home, 25),
    ]);
    const result = findTimedPaths(network, trip);
    assert.deepEqual(result.return.routes.map(edgeIds), [["detour-in", "detour-out"]]);
    assert.equal(result.return.routes[0].drivingMs / minute, 55);
    assert.equal(result.return.exclusions[0].reason, "SEGMENT_CLOSED");
    assert.equal(findTimedPaths(network, {...trip, return: leg(exit, home, 240)}).return.routes[0]
        .drivingMs / minute, 45);
});

const sailing = (id, departs, arrives, cancelled = false) => ({
    id, checkInBy: time(departs - 10), departsAt: time(departs), arrivesAt: time(arrives), cancelled,
});
const ferry = (sailings, fields) => ({
    id: "crossing", from: "terminal", to: "landing", kind: "ferry",
    evidence: known("crossing", {sailings, ...fields}),
});

test("check-in equality, cancellation, waiting and crossing are applied independently", () => {
    const network = graph([home, "terminal", "landing", site], [
        road("to-terminal", home, "terminal", 20),
        ferry([sailing("early", 60, 85, true), sailing("second", 90, 115), sailing("last", 120, 145)]),
        road("from-landing", "landing", site, 15),
    ]);
    const result = findTimedPaths(network, {...trip, outbound: leg(home, site, 60)}).outbound;
    assert.equal(result.status, "feasible");
    assert.deepEqual(result.routes.map(r => r.elapsedMs / minute), [70, 100]);
    const route = result.routes[0];
    assert.equal(route.steps[1].sailingId, "second");
    assert.equal(route.steps[1].enteredAt, time(80));
    assert.equal(route.steps[1].departedAt, time(90));
    assert.equal(route.steps[1].arrivedAt, time(115));
    assert.deepEqual([route.drivingMs, route.waitingMs, route.crossingMs].map(ms => ms / minute), [35, 10, 25]);
    const early = findTimedPaths(network, {...trip, outbound: leg(home, site, 25)}).outbound;
    assert.equal(early.exclusions[0].reason, "SAILING_CANCELLED");
    const missed = findTimedPaths(network, {...trip, outbound: leg(home, site, 91)}).outbound;
    assert.equal(missed.status, "excluded");
    assert.deepEqual(missed.exclusions.map(issue => issue.reason), ["NO_SAILING_IN_WINDOW"]);
});

test("later sailing remains usable when earlier landing meets a road closure", () => {
    const network = graph(["terminal", "landing", site], [
        ferry([sailing("early", 60, 85), sailing("last", 120, 145)]),
        road("from-landing", "landing", site, 15, known("from-landing", {closures: [
            {startAt: time(70), endAt: time(140)},
        ]})),
    ]);
    const result = findTimedPaths(network, {...trip, outbound: leg("terminal", site, 20)}).outbound;
    assert.deepEqual(result.routes.map(route => route.steps[0].sailingId), ["last"]);
    assert.equal(result.exclusions[0].enteredAt, time(85));
});

test("absent return data, stale status, and status received after the decision stay unresolved", () => {
    const outbound = road("out", home, site, 40);
    for (const [record, reason] of [
        [null, "MISSING_STATUS"],
        [known("expired", {expiresAt: time(200)}), "STALE_STATUS"],
        [known("late", {receivedAt: time(1)}), "STATUS_UNAVAILABLE"],
        [known("malformed", {closures: [null]}), "INVALID_STATUS"],
    ]) {
        const network = graph([home, site, exit], [outbound, road("back", exit, home, 55, record)]);
        const result = findTimedPaths(network, trip);
        assert.equal(result.outbound.status, "feasible");
        assert.equal(result.return.status, "unresolved");
        assert.deepEqual(result.return.routes, []);
        assert.equal(result.return.exclusions[0].reason, reason);
        if (reason === "STATUS_UNAVAILABLE") {
            assert.equal(result.return.exclusions[0].evidenceId, null);
            const changed = graph([home, site, exit], [outbound, road("back", exit, home, 55, {
                ...record, closures: [{startAt: time(160), endAt: time(260)}],
            })]);
            assert.deepEqual(result.return, findTimedPaths(changed, trip).return);
            assert.equal(findTimedPaths(changed, {...trip, decisionAt: time(1)}).return.status, "excluded");
            assert.equal(findTimedPaths(network, {...trip, decisionAt: time(1)}).return.status, "feasible");
        }
        assert.equal(findTimedPaths(network, {decisionAt: time(0), outbound: trip.outbound}).return
            .exclusions[0].reason, "MISSING_OR_INVALID_LEG");
    }
});

test("missing or expired ferry horizon leaves a missed sailing unresolved", () => {
    const network = graph(["terminal", "landing"], [
        ferry([sailing("only-known", 60, 90)], {expiresAt: time(120)}),
    ]);
    const result = findTimedPaths(network, {...trip, outbound: leg("terminal", "landing", 51)}).outbound;
    assert.equal(result.status, "unresolved");
    assert.deepEqual(result.exclusions.map(issue => issue.reason), ["STALE_STATUS"]);
});

test("compare every directed four-vertex topology against an independent simple-path enumeration", () => {
    const vertices = ["A", "B", "C", "D"];
    const edges = vertices.flatMap(from => vertices.filter(to => to !== from)
        .map((to, i) => road(from + to, from, to, 10 + i * 5, known(from + to, {
            closures: from === "B" ? [{startAt: time(45), endAt: time(90)}] : [],
        }))));
    const paths = [["A", "D"], ["A", "B", "D"], ["A", "C", "D"], ["A", "B", "C", "D"], ["A", "C", "B", "D"]];
    for (let mask = 0; mask < 2 ** edges.length; mask++) {
        const present = edges.filter((_, i) => mask & (1 << i));
        const departure = 25 + (mask % 3) * 20;
        const result = findTimedPaths(graph(vertices, present), {...trip, outbound: leg("A", "D", departure)}).outbound;
        const expected = new Map();
        for (const path of paths) {
            let elapsed = 0;
            const ids = [];
            for (let i = 1; i < path.length; i++) {
                const edge = present.find(e => e.from === path[i - 1] && e.to === path[i]);
                if (!edge) break;
                const duration = edge.durationMs / minute;
                const enter = departure + elapsed;
                if (edge.from === "B" && enter < 90 && enter + duration > 45) break;
                elapsed += duration;
                ids.push(edge.id);
            }
            if (ids.length === path.length - 1) expected.set(ids.join(","), elapsed);
        }
        assert.deepEqual(new Map(result.routes.map(r => [edgeIds(r).join(","), r.elapsedMs / minute])), expected);
        assert.equal(result.status, expected.size ? "feasible" : "excluded");
    }
});
