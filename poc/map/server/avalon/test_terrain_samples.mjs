import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {readFileSync} from "node:fs";
import test from "node:test";
import {sampleTerrainProfile} from "./terrain_samples.mjs";

function raster(resolution) {
    return {schemaVersion: 1, source: "synthetic", edition: "synthetic", crs: "EPSG:3979",
        datum: "CGVD2013", units: "m", resolutionMetres: resolution, width: 2, height: 1,
        transform: {x0: 0, y0: 1, dx: resolution, dy: -resolution, rx: 0, ry: 0},
        values: [[10, 12]], surfaceValues: [[13, 15]], mask: [[1, 1]], nodata: -32767};
}

function synthetic(overrides = {}) {
    return sampleTerrainProfile({
        origin: [0, 0], bearingDeg: 90, distancesM: [0, 1], projectedUncertaintyM: 0,
        projectPoints: () => [[0.5, 0.5], [1.5, 0.5]], hrdem: raster(1),
        hrdemUncertaintyM: {ground: 0.2, surface: 0.3},
        observer: {datum: "CGVD2013", heightM: 11, uncertaintyM: 0.1}, ...overrides,
    });
}

test("native pixels, separate sampled bounds and true east under bearing wrap", () => {
    const result = synthetic({bearingDeg: -270});
    assert.equal(result.bearingDeg, 90);
    assert.deepEqual(result.samples.map(s => s.hrdem.col), [0, 1]);
    assert.deepEqual(result.samples[1].hrdem.nativeBounds, [1, 0, 2, 1]);
    assert.equal(result.samples[1].hrdem.ground.valueM, 12);
    assert.equal(result.samples[1].hrdem.surface.valueM, 15);
    const [longitude, latitude] = result.samples[1].coordinates;
    assert.ok(Math.abs(longitude * Math.PI / 180 * 6371000 - 1) < 1e-8);
    assert.ok(Math.abs(latitude) < 1e-10);
    const [low, high] = result.sampledHorizonBoundsDeg.ground;
    assert.ok(low < 45 && high > 45);
    assert.ok(result.sampledHorizonBoundsDeg.surface[0] > high);
    assert.equal(result.clearance, null);
    assert.deepEqual(result.unresolved, []);
});

test("separate masks and voids withhold bounds and never substitute coarse data", () => {
    const hrdem = {...raster(1), mask: [[1, 0]], surfaceValues: [[13, -32767]]};
    const result = synthetic({hrdem, mrdem: raster(30)});
    const sample = result.samples[1];
    assert.equal(sample.hrdem.row, 0);
    assert.equal(sample.hrdem.col, 1);
    assert.equal(sample.hrdem.ground.status, "void");
    assert.equal(sample.hrdem.ground.valueM, null);
    assert.equal(sample.hrdem.surface.valueM, null);
    assert.equal(sample.mrdemFallback, null);
    assert.ok(result.unresolved[0].reasons.includes("void"));
    assert.deepEqual(result.sampledHorizonBoundsDeg, {ground: null, surface: null});
    assert.equal(result.clearance, null);
    const surfaceMasked = synthetic({hrdem: {...raster(1), surfaceMask: [[1, 0]]}}).samples[1].hrdem;
    assert.equal(surfaceMasked.surface.status, "void");
    assert.equal(surfaceMasked.ground.valueM, 12);
});

test("crop exit clears fine values and indices, including at the east edge", () => {
    const result = synthetic({mrdem: raster(30), projectPoints: () => [[0.5, 0.5], [2, 0.5]]});
    const sample = result.samples[1];
    assert.equal(sample.product, "MRDEM fallback");
    assert.equal(sample.hrdem.status, "outside_crop");
    assert.deepEqual([sample.hrdem.row, sample.hrdem.col, sample.hrdem.ground.valueM,
        sample.hrdem.surface.valueM], [null, null, null, null]);
    assert.equal(sample.mrdemFallback.ground.valueM, 10);
    assert.equal(result.sampledHorizonBoundsDeg.surface, null);
    assert.equal(result.clearance, null);
    const ambiguous = synthetic({mrdem: raster(30), projectedUncertaintyM: 0.1,
        projectPoints: () => [[0.5, 0.5], [2.05, 0.5]]});
    assert.equal(ambiguous.samples[1].hrdem.status, "position_uncertain");
    assert.equal(ambiguous.samples[1].mrdemFallback, null);
});

test("incompatible or unverified datums withhold angles and clearance", () => {
    const observer = {datum: "ellipsoidal", heightM: 11, uncertaintyM: 0.1, offsetM: 2};
    const unverified = synthetic({observer});
    assert.equal(unverified.observer.status, "observer_datum_unverified");
    assert.equal(unverified.samples[1].angularBoundsDeg.ground, null);
    assert.equal(synthetic({observer, convertVerifiedEllipsoidalHeight: () =>
        ({datum: "CGVD2013", heightM: 11, uncertaintyM: 0.2})}).observer.status, "observer_datum_unverified");
    const converted = synthetic({observer, convertVerifiedEllipsoidalHeight: input => {
        assert.deepEqual(input.origin, [0, 0]);
        assert.equal(input.offsetM, undefined);
        return {datum: "CGVD2013", heightM: 11, uncertaintyM: 0.2, verification: "synthetic operation"};
    }});
    assert.ok(converted.sampledHorizonBoundsDeg.ground);
    const mismatch = synthetic({hrdem: {...raster(1), surfaceDatum: "CGVD28"}});
    assert.ok(mismatch.unresolved[0].reasons.includes("raster_datum_mismatch"));
    assert.equal(mismatch.samples[1].angularBoundsDeg.surface, null);
    assert.equal(mismatch.clearance, null);
});

test("missing source uncertainty leaves raw values available and angles unbounded", () => {
    const result = synthetic({hrdemUncertaintyM: undefined});
    assert.equal(result.samples[1].hrdem.ground.valueM, 12);
    assert.equal(result.samples[1].angularBoundsDeg.ground, null);
    assert.ok(result.unresolved[0].reasons.includes("raster_uncertainty_unbounded"));
});

const retainedInputs = `
import json
from m4.terrain.geometry import selection
from m4.terrain.mrdem import view
from m4.terrain.retained import read
for site in ('whitbourne', 'st-johns'):
    origin, _ = selection(site, 90)
    record = {product: json.loads(read(f'{product}-470', site)['payload']) for product in ('hrdem', 'mrdem')}
    fine = view(site, 90, 'hrdem')
    coarse = view(site, 90, 'mrdem')
    print(json.dumps(dict(origin=origin, record=record, fine=fine['ray'], coarse=coarse['ray']), separators=(',', ':')))
`;

function projectRetained(points) {
    const stdout = execFileSync("cs2cs", ["-f", "%.8f", "EPSG:4326", "EPSG:3979"], {
        encoding: "utf8", env: {...process.env, PROJ_NETWORK: "OFF"},
        input: points.map(([lon, lat]) => `${lat} ${lon}\n`).join(""),
    });
    return stdout.trim().split("\n").map(line => line.trim().split(/\s+/).slice(0, 2).map(Number));
}

function compareCells(actual, reference) {
    assert.deepEqual([actual.row, actual.col, actual.nativeBounds, actual.ground.valueM, actual.surface.valueM],
        [reference.row, reference.col, reference.nativeBounds, reference.elevationM, reference.surfaceElevationM]);
}

test("both real #470 crops match the retained polygon lookup with offline PROJ", {
    skip: process.env.TERRAIN_RETAINED !== "1",
}, () => {
    const lines = execFileSync("python3", ["-B", "-c", retainedInputs], {
        encoding: "utf8", maxBuffer: 100 * 1024 * 1024,
        env: {...process.env, PROJ_NETWORK: "OFF", PYTHONPATH: "poc/map/server"},
    }).trim().split("\n");
    const trace = JSON.parse(readFileSync(new URL(
        "../../../../docs/experiments/avalon/point-evidence/terrain/retained-trace.json", import.meta.url)));
    assert.equal(lines.length, trace.anchors.length);
    for (const [i, line] of lines.entries()) {
        const {origin, record, fine, coarse} = JSON.parse(line);
        const expected = trace.anchors[i];
        const inputs = {origin, bearingDeg: trace.bearingDegTrue, projectPoints: projectRetained,
            projectedUncertaintyM: 0, ...record};
        const result = sampleTerrainProfile(inputs);
        const [center, east] = result.samples;
        const outside = result.samples[10];
        const selected = [center, east, outside].map(({distanceM, product, hrdem, mrdemFallback}) => {
            const cell = mrdemFallback ?? hrdem;
            return {distanceM, product, row: cell.row, col: cell.col, groundM: cell.ground.valueM,
                surfaceM: cell.surface.valueM};
        });
        assert.deepEqual(selected, expected.samples);
        assert.equal(result.sources.hrdem.crs, trace.nativeCrs);
        assert.equal(result.sources.hrdem.datum, trace.verticalDatum);
        assert.notEqual(east.hrdem.col, center.hrdem.col);
        for (const [j, cell] of result.samples.entries()) {
            compareCells(cell.hrdem, fine[j]);
            if (cell.mrdemFallback) compareCells(cell.mrdemFallback, coarse[j]);
        }
        assert.equal(outside.product, "MRDEM fallback");
        compareCells(outside.mrdemFallback, coarse[10]);

        const moved = position => sampleTerrainProfile({...inputs, origin: position, distancesM: [0, 1]}).samples[0];
        compareCells(moved(east.coordinates).hrdem, fine[1]);
        compareCells(moved(outside.coordinates).hrdem, fine[10]);
        compareCells(moved(outside.coordinates).mrdemFallback, coarse[10]);
        assert.equal(result.clearance, null);
        console.log(`retained ${expected.site}, ${result.samples.length} native comparisons passed`);
    }
});
