import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {evaluateTripLimits} from "./trip_limits.mjs";

const trace = JSON.parse(readFileSync(new URL(
    "../../../../docs/experiments/trip-preferences/limits/trace.json", import.meta.url,
)));
const {limits, plans, cases} = trace;

const at = minute => `2027-01-10T01:${String(minute).padStart(2, "0")}:00Z`;
const interval = ([start, end, status]) => ({startUtc: at(start), endUtc: at(end), status});
const visit = {
    access: "open",
    outboundDriveSeconds: 2700,
    returnUtc: "2027-01-10T03:00:00Z",
    readyUtc: at(30),
    observingEndUtc: at(50),
};
const scenarios = cases.map(row => ({
    id: row.id,
    weight: row.weight,
    byPlan: {
        home: {
            ...visit,
            outboundDriveSeconds: null,
            returnUtc: null,
            intervals: [interval([30, 50, "fail"])],
        },
        away: {
            ...visit,
            ...row.away,
            intervals: row.away.intervals.map(interval),
        },
    },
}));
const input = {plans, scenarios, limits};
const rows = evaluateTripLimits(input);

for (const fixture of cases) {
    test(fixture.id, () => {
        const [home, away] = rows.filter(row => row.scenarioId === fixture.id);
        assert.equal(home.planId, "home");
        assert.equal(home.eligibility, "eligible");
        assert.equal(home.observation, "fail");
        assert.deepEqual(home.qualityBounds, [0, 0]);

        assert.equal(away.planId, "away");
        assert.equal(away.eligibility, fixture.expected.eligibility);
        assert.equal(away.observation, fixture.expected.observation);
        assert.deepEqual(away.qualityBounds, fixture.expected.qualityBounds);
        assert.deepEqual([away.continuity.lowerSeconds, away.continuity.upperSeconds],
            fixture.expected.continuitySeconds);
        assert.deepEqual(away.contacts.map(({status}) => status), fixture.expected.contacts);
        assert.deepEqual(away.reasons.map(({code}) => code), fixture.expected.reasons);
    });
}

test("enumerates every plan on each original scenario without changing weights", () => {
    assert.deepEqual(rows.map(({planId, scenarioId, weight}) => [planId, scenarioId, weight]),
        scenarios.flatMap(({id, weight}) => plans.map(plan => [plan.id, id, weight])));
    assert.ok(rows.some(({weight}) => weight === 0));
    assert.notEqual(scenarios.reduce((total, {weight}) => total + weight, 0), 1);
    assert.deepEqual(evaluateTripLimits(input), rows);
});

function evaluateAway(evidence, overrides = {}) {
    const [, away] = evaluateTripLimits({
        ...input,
        limits: {...limits, ...overrides},
        scenarios: [{id: "isolated", weight: 1, byPlan: {away: {...visit, ...evidence}}}],
    });
    return away;
}

test("adjacent accepted spans merge and clip to the shared event and plan window", () => {
    const row = evaluateAway({
        readyUtc: at(32),
        observingEndUtc: at(42),
        intervals: [[28, 36, "pass"], [36, 46, "pass"]].map(interval),
    });
    assert.deepEqual(row.continuity, {lowerSeconds: 600, upperSeconds: 600, status: "pass"});
    assert.equal(row.observation, "pass");
});

test("contact windows include their start and allow coverage ending at their end", () => {
    const row = evaluateAway({
        intervals: [[30, 39, "pass"], [39, 40, "fail"], [40, 50, "pass"]].map(interval),
    }, {contacts: [
        {id: "window", startUtc: at(30), endUtc: at(39)},
        {id: "first", atUtc: at(30)},
        {id: "boundary", atUtc: at(39)},
    ]});
    assert.equal(row.continuity.status, "pass");
    assert.deepEqual(row.contacts, [
        {id: "window", status: "pass"},
        {id: "first", status: "pass"},
        {id: "boundary", status: "fail"},
    ]);
    assert.equal(row.observation, "fail");
    assert.deepEqual(row.reasons, [{code: "CONTACT_MISSED", status: "fail", contactId: "boundary"}]);
});

test("a known plan boundary can fail a contact with no visibility evidence", () => {
    const row = evaluateAway({observingEndUtc: at(37)}, {contacts: [{id: "late", atUtc: at(37)}]});
    assert.equal(row.contacts[0].status, "fail");
});

test("missing plan timing and missing records remain unresolved", () => {
    const row = evaluateAway({readyUtc: null, intervals: [interval([30, 50, "pass"])]});
    assert.deepEqual(row.continuity, {lowerSeconds: 0, upperSeconds: 1200, status: "unknown"});
    assert.equal(row.observation, "unknown");
    const missing = evaluateTripLimits({...input, scenarios: [{id: "missing", weight: 1}]});
    assert.equal(missing.length, 2);
    assert.ok(missing.every(item => item.eligibility === "unresolved" && item.observation === "unknown"));
});

test("known exclusion retains concurrent unknown access and observation reasons", () => {
    const row = evaluateAway({access: "stale", outboundDriveSeconds: 2701, returnUtc: null});
    assert.equal(row.eligibility, "excluded");
    assert.equal(row.observation, "unknown");
    assert.deepEqual(row.reasons.map(({code}) => code), [
        "ACCESS_STALE", "OUTBOUND_CAP_EXCEEDED", "RETURN_TIME_UNKNOWN",
        "CONTINUITY_UNRESOLVED", "CONTACT_UNRESOLVED",
    ]);
});

test("invalid schedule inputs and duplicate scenario identities are rejected", () => {
    assert.throws(() => evaluateAway({returnUtc: "2027-02-30T01:30:00Z"}), /valid UTC timestamp/);
    assert.throws(() => evaluateAway({intervals: [[30, 40, "pass"], [39, 50, "fail"]].map(interval)}),
        /ordered, disjoint/);
    assert.throws(() => evaluateTripLimits({...input, scenarios: [scenarios[0], scenarios[0]]}), /unique/);
    assert.throws(() => evaluateTripLimits({...input, scenarios: [{id: "bad", weight: -1}]}), /weights/);
});

test("closed access excludes an away visit even at the exact drive and return limits", () => {
    const row = evaluateAway({access: "closed", intervals: [interval([30, 50, "pass"])]});
    assert.equal(row.eligibility, "excluded");
    assert.equal(row.observation, "pass");
    assert.deepEqual(row.reasons, [{code: "ACCESS_CLOSED", status: "excluded"}]);
});
