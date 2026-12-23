import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {evaluateSiteAccess} from "./site_access.mjs";

const fixture = new URL("../../../../docs/experiments/avalon-reachability/access/simulated-access.json", import.meta.url);
const load = () => JSON.parse(readFileSync(fixture, "utf8"));
const recordFor = (document, component) => document.records.find(record => record.component === component);
const gateResult = result => result.segments.find(segment => segment.stage === "gate");

test("full access passes with complete exit at 21:20 local inclusive", () => {
    const {document, visit} = load();
    const result = evaluateSiteAccess(document, visit);
    assert.equal(result.status, "verified_open");
    assert.equal(result.evidenceMode, "simulation");
    assert.deepEqual(result.reasons, ["ACCESS_VERIFIED"]);
    assert.equal(result.segments.length, 7);
    assert.equal(gateResult(result).end, "2026-12-23T00:50:00.000Z");
});

test("complete exit at 21:21 local breaches the explicit gate bound", () => {
    const {document, visit} = load();
    visit.occupancy.exit[1] = "2026-12-23T00:51:00Z";
    const result = evaluateSiteAccess(document, visit);
    assert.equal(result.status, "closed");
    assert.deepEqual(result.reasons, ["GATE_RETURN_BLOCKED"]);
});

test("no gate evidence leaves access unresolved even with a nomination", () => {
    const {document, visit} = load();
    document.nominatedBy = "viewpoint";
    document.records = document.records.filter(record => record.component !== "gate");
    const result = evaluateSiteAccess(document, visit);
    assert.equal(result.status, "unresolved");
    assert.deepEqual(result.reasons, ["UNKNOWN_ACCESS"]);
    assert.deepEqual(gateResult(result).recordIds, []);
});

test("a superseding closure first received at 20:01 local cannot change the 20:00 replay", () => {
    const {document, visit} = load();
    const gate = recordFor(document, "gate");
    const closure = {
        ...gate, id: "gate-2", revision: 2, supersedes: gate.id, permission: "closed",
        releasedAt: "2026-12-22T23:29:00Z", receivedAt: "2026-12-22T23:31:00Z",
    };
    document.records.push(closure);

    const replay = evaluateSiteAccess(document, visit);
    assert.equal(replay.status, "verified_open");
    assert.deepEqual(gateResult(replay).recordIds, ["gate-1"]);
    visit.decisionAt = closure.receivedAt;
    const later = evaluateSiteAccess(document, visit);
    assert.equal(later.status, "closed");
    assert.deepEqual(gateResult(later).recordIds, ["gate-2"]);
});

test("a correction without known release or receipt cannot supersede positive evidence", () => {
    for (const field of ["releasedAt", "receivedAt"]) {
        const {document, visit} = load();
        const gate = recordFor(document, "gate");
        document.records.push({
            ...gate, id: "gate-2", revision: 2, supersedes: gate.id, permission: "closed", [field]: null,
        });
        const result = evaluateSiteAccess(document, visit);
        assert.equal(result.status, "unresolved");
        assert.deepEqual(result.reasons, ["UNKNOWN_ACCESS"]);
        assert.deepEqual(gateResult(result).recordIds, ["gate-1"]);
    }
});

test("expiry or limited effective validity produces unresolved evidence", () => {
    for (const field of ["expiresAt", "validThrough"]) {
        const {document, visit} = load();
        const gate = recordFor(document, "gate");
        gate[field] = "2026-12-23T00:49:00Z";
        const result = evaluateSiteAccess(document, visit);
        assert.equal(result.status, "unresolved");
        assert.deepEqual(result.reasons, ["STALE_EVIDENCE"]);
        gate[field] = visit.occupancy.exit[1];
        assert.equal(evaluateSiteAccess(document, visit).status, "verified_open");
    }
});

test("unsuperseded contradictory notices over the same time leave access unresolved", () => {
    const {document, visit} = load();
    const gate = recordFor(document, "gate");
    document.records.push({...gate, id: "gate-2", permission: "closed"});
    const result = evaluateSiteAccess(document, visit);
    assert.equal(result.status, "unresolved");
    assert.deepEqual(result.reasons, ["CONFLICTING_EVIDENCE"]);
});

test("an effective closure covering part of the walk can exclude the trip", () => {
    const {document, visit} = load();
    const walk = recordFor(document, "walk");
    Object.assign(walk, {permission: "closed", validFrom: "2026-12-23T00:39:00Z"});
    const result = evaluateSiteAccess(document, visit);
    assert.equal(result.status, "closed");
    const outbound = result.segments.find(segment => segment.stage === "walkIn");
    const inbound = result.segments.find(segment => segment.stage === "walkOut");
    assert.equal(outbound.reason, "STALE_EVIDENCE");
    assert.equal(inbound.reason, "ACCESS_CLOSED");
});

test("vehicle, season and reservation are evaluated at the occupied segment", () => {
    const {document, visit} = load();
    const parking = recordFor(document, "parking");
    parking.vehicle = "service_vehicle";
    assert.equal(evaluateSiteAccess(document, visit).status, "unresolved");
    parking.vehicle = visit.vehicle;
    parking.season = "closed";
    assert.equal(evaluateSiteAccess(document, visit).status, "closed");
    parking.season = "allowed";
    parking.reservation = "unavailable";
    assert.equal(evaluateSiteAccess(document, visit).status, "closed");
    parking.reservation = "confirmed";
    assert.equal(evaluateSiteAccess(document, visit).status, "verified_open");
});

test("evidence cannot cross candidate, linked segment or simulation boundaries", () => {
    for (const field of ["candidateId", "segmentId"]) {
        const {document, visit} = load();
        recordFor(document, "parking")[field] = "synthetic-other";
        assert.equal(evaluateSiteAccess(document, visit).status, "unresolved");
    }
    const {document, visit} = load();
    document.evidenceMode = "retained";
    assert.equal(evaluateSiteAccess(document, visit).status, "unresolved");
});

test("a missing occupancy interval or invalid UTC time cannot authorize access", () => {
    const {document, visit} = load();
    visit.occupancy.walkOut = {};
    assert.deepEqual(evaluateSiteAccess(document, visit).reasons, ["INVALID_ACCESS_INPUT"]);
    visit.occupancy.walkOut = ["2026-02-30T00:35:00Z", "2026-12-23T00:45:00Z"];
    assert.deepEqual(evaluateSiteAccess(document, visit).reasons, ["INVALID_ACCESS_INPUT"]);
});

test("parking must cover occupancy while the observer is away from the vehicle", () => {
    const {document, visit} = load();
    recordFor(document, "parking").validThrough = visit.occupancy.observing[0];
    const result = evaluateSiteAccess(document, visit);
    assert.equal(result.status, "unresolved");
    const parking = result.segments.find(segment => segment.stage === "parked");
    assert.equal(parking.reason, "STALE_EVIDENCE");
    assert.equal(parking.end, "2026-12-23T00:45:00.000Z");
});
