import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {classifyOpticalDepthFlag, sampleSatellitePixel} from "./satellite_samples.mjs";

const root = new URL("../../../../docs/experiments/", import.meta.url);
function readJSON(path) {
    return JSON.parse(readFileSync(new URL(path, root)));
}

const trace = readJSON("avalon/point-evidence/satellite/retained-metadata.json");
const [cmi, acm, ht] = readJSON("24-native-scenes/native-evidence.json").objects;
const coordinates = [-52.71728564091754, 47.57036441767285];
const request = {
    coordinates, requestedUtc: "2026-12-21T16:04:00Z",
    decisionCutoffUtc: "2026-12-22T15:22:00Z", evaluatedAtUtc: "2026-12-22T23:59:00Z",
};
const sample = (scene, options = {}) => sampleSatellitePixel(scene, trace[scene.sha256], {...request, ...options});

test("retained C13 apparent centre yields its own footprint and time support", () => {
    const result = sample(cmi);
    assert.equal(result.status, "value");
    assert.equal(result.value.toFixed(3), "241.410");
    assert.equal(result.units, "K");
    assert.deepEqual([result.footprint.row, result.footprint.col], [531, 3470]);
    assert.ok(Math.abs(result.footprint.scanAnglesRadians[0] - 0.04247600780945504) < 1e-12);
    assert.ok(Math.abs(result.footprint.scanAnglesRadians[1] - 0.12210799444801523) < 1e-12);
    assert.ok(Math.abs(result.footprint.center[0] - coordinates[0]) < 1e-9);
    assert.ok(Math.abs(result.footprint.center[1] - coordinates[1]) < 1e-9);
    assert.equal(result.footprint.corners.length, 4);
    assert.equal(result.mask.rawDqf, 0);
    assert.equal(result.mask.dqf, "good_pixel_qf");
    assert.deepEqual(result.timing.validUtc, ["2026-12-21T16:00:20.5Z", "2026-12-21T16:09:52.4Z"]);
    assert.equal(result.timing.firstReleaseUtc, null);
    assert.equal(result.timing.pixelUtc, null);
});

test("retained cloud mask and cloud top keep independent native footprints and DQF", () => {
    const mask = sample(acm);
    const top = sample(ht);
    assert.equal(mask.status, "value");
    assert.equal(mask.mask.category, "cloudy");
    assert.equal(mask.value, 3);
    assert.equal(mask.mask.dqf, "good_quality_qf");
    assert.equal(top.status, "value");
    assert.deepEqual([top.footprint.row, top.footprint.col], [106, 694]);
    assert.notDeepEqual(top.footprint.corners, mask.footprint.corners);
    assert.equal(top.value.toFixed(3), "8099.496");
    assert.equal(top.units, "m");
    assert.ok(top.gaps.includes("parallax_error_bound"));
});

test("both axes select the containing retained pixel with no substitution", () => {
    const pixel = cmi.grid_5x5[3][3];
    const options = {coordinates: pixel.lat_lon.toReversed()};
    assert.equal(sample(cmi, options).value, pixel.value);
    assert.deepEqual([sample(cmi, options).footprint.row, sample(cmi, options).footprint.col], [532, 3471]);

    const missing = structuredClone(cmi);
    missing.grid_5x5[3].splice(3, 1);
    assert.deepEqual(sample(missing, options), {status: "unavailable", reason: "outside_retained_sample"});
    assert.deepEqual(sample(cmi, {coordinates: [-53.54, 47.42]}),
        {status: "unavailable", reason: "outside_retained_sample"});
    assert.equal(sample(cmi, {coordinates: [105, 0]}).reason, "off_disk");
});

test("cutoff, retained expiry and each native interval gate sampling", () => {
    assert.deepEqual(sample(cmi, {decisionCutoffUtc: "2026-12-22T15:21:30.004836Z"}),
        {status: "unavailable", reason: "after_cutoff"});
    assert.equal(sample(cmi, {decisionCutoffUtc: cmi.receipt}).status, "value");
    assert.equal(sample(cmi, {decisionCutoffUtc: "2026-12-21T16:09:56.3Z"}).reason, "after_cutoff");
    assert.equal(sample(cmi, {evaluatedAtUtc: trace[cmi.sha256].expiryUtc}).reason, "expired");
    assert.equal(sample(cmi, {requestedUtc: "2026-12-21T16:00:00Z"}).reason, "outside_scan");
    assert.equal(sample(cmi, {requestedUtc: "2026-12-21T16:09:52.4Z"}).status, "value");
    assert.equal(sample(acm, {requestedUtc: "2026-12-21T16:09:52.4Z"}).reason, "outside_scan");
});

test("unknown versions and flag definitions withhold a zero DQF", () => {
    const sidecar = {...trace[cmi.sha256], productVersion: "v99r99"};
    assert.equal(sampleSatellitePixel(cmi, sidecar, request).reason, "unsupported_flags");
    const altered = structuredClone(cmi);
    altered.quality.flag_meanings = acm.quality.flag_meanings;
    assert.equal(sample(altered).reason, "unsupported_flags");

    altered.quality = cmi.quality;
    altered.projection.sweep_angle_axis = "y";
    assert.equal(sample(altered).reason, "invalid_grid");
});

test("known non-good and missing flags mask independently from values", () => {
    const scene = structuredClone(acm);
    const pixel = scene.grid_5x5[2][2];
    pixel.dqf = 6;
    assert.deepEqual(sample(scene).mask, {
        usable: false, rawDqf: 6, dqf: "degraded_quality_qf", category: null, reason: "quality_unavailable",
    });
    assert.equal(sample(scene).value, null);
    pixel.dqf = null;
    assert.equal(sample(scene).mask.dqf, "unknown");
    pixel.dqf = 0;
    pixel.value = null;
    assert.equal(sample(scene).mask.reason, "value_unavailable");
});

test("synthetic optical depth fixture applies only to the specified PUG format", () => {
    const fixture = {product: "ABI-L2-CODF", format: "PUG-5-v3.0-5.7.6.1", variable: "DQF"};
    for (const [raw, algorithm, quality, twilight] of [
        [1, "night", "good", false], [2, "day", "good", false], [21, "night", "degraded", true],
    ]) {
        assert.deepEqual(classifyOpticalDepthFlag({...fixture, raw}),
            {status: "classified", raw, algorithm, quality, twilight});
    }
    assert.equal(classifyOpticalDepthFlag({...fixture, raw: 0}).reason, "ambiguous_algorithm");
    assert.equal(classifyOpticalDepthFlag({...fixture, raw: 1025}).reason, "unknown_flag");
    assert.equal(classifyOpticalDepthFlag({...fixture, raw: 17}).reason, "inconsistent_quality");
    for (const override of [{format: "PUG-5-v2.5"}, {product: "ABI-L2-ACMF"}, {variable: "COD"}]) {
        assert.equal(classifyOpticalDepthFlag({...fixture, ...override, raw: 1}).reason, "unsupported_flags");
    }
});
