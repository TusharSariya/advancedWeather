import assert from "node:assert/strict";
import test from "node:test";
import {defaultV4Settings, validateV4Settings} from "./v4_settings.mjs";

test("settings v1 round-trip as detached lists and records", () => {
    const input = defaultV4Settings();
    input.preferences.prices = {drive: 0.04, excess: 0.02, wait: 0.01, regret: 0.5};
    input.preferences.switchHurdle = 0.15;
    const decoded = validateV4Settings(JSON.parse(JSON.stringify(input)));
    assert.deepEqual(decoded, input);
    decoded.assumptions.pathModels.pop();
    decoded.preferences.prices.drive = 0;
    assert.equal(input.assumptions.pathModels.length, 4);
    assert.equal(input.preferences.prices.drive, 0.04);
    assert.equal(defaultV4Settings().preferences.prices, null);
});

test("schema rejects bad versions, arbitrary payloads, invalid settings and unknown hypotheses", () => {
    for (const edit of [
        state => { state.version = 2; },
        state => { state.timing = null; },
        state => { state.timing.origin = [0, 0]; },
        state => { state.timing.mode = "other"; },
        state => { state.timing.minimumContinuousSeconds = 0; },
        state => { state.timing.maxOutboundDriveSeconds = true; },
        state => { state.preferences.preferredDriveHours = -1; },
        state => { state.preferences.prices = {drive: 0}; },
        state => { state.preferences.prices = {drive: 0, wait: 0, excess: 0, regret: Infinity}; },
        state => { state.preferences.switchHurdle = NaN; },
        state => { state.preferences.legacySensitivity.goalMinutes = "10"; },
        state => { state.assumptions.pathModels = []; },
        state => { state.assumptions.pathModels = ["stationary", "stationary"]; },
        state => { state.assumptions.pathModels = ["unsupported"]; },
        state => { state.assumptions.pathModels = new Array(1); },
    ]) {
        const invalid = defaultV4Settings();
        edit(invalid);
        assert.throws(() => validateV4Settings(invalid), {name: /^(TypeError|RangeError)$/});
    }
});
