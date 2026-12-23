import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {createPointInspector, projectTerrain} from "./point_inspector.mjs";
import {record, rectangle, tile} from
    "../../../../docs/experiments/avalon/point-evidence/lookup/synthetic.mjs";

const now = Date.parse("2026-12-23T00:00:00Z");
const experiments = new URL("../../../../docs/experiments/", import.meta.url);
const json = path => JSON.parse(readFileSync(new URL(path, experiments)));
const [scene] = json("24-native-scenes/native-evidence.json").objects;
const sidecar = json("avalon/point-evidence/satellite/retained-metadata.json")[scene.sha256];
const whitbourne = [-53.55, 47.42];
const stjohns = [-52.71728564091754, 47.57036441767285];
const dates = {
    requestedUtc: "2026-12-21T16:04:00Z", decisionCutoffUtc: "2026-12-22T15:22:00Z",
};
const selection = (coordinates, clocks = dates) => ({coordinates, ...clocks, bearingDeg: 45, accuracyM: 0});

async function specimen(product, payload, footprint, timing = {}) {
    return tile({...record, id: product, product, edition: "retained", snapshot: "avalon-point-replay",
        payload, timing: {staticContext: true, releaseUtc: null, acquisitionUtc: null, validUtc: null,
            receiptUtc: "2026-01-02T00:00:00Z", expiryUtc: "2026-12-24T00:00:00Z", ...timing}}, footprint);
}

async function samples() {
    const [x, y] = projectTerrain([whitbourne])[0];
    const raster = {schemaVersion: 1, source: "Synthetic terrain", edition: "Synthetic", resolutionMetres: 1,
        crs: "EPSG:3979", datum: "CGVD2013", units: "m", width: 1, height: 1,
        transform: {x0: x - 0.5, y0: y + 0.5, dx: 1, dy: -1, rx: 0, ry: 0},
        values: [[18]], surfaceValues: [[20]], mask: [[1]], surfaceMask: [[1]]};
    const terrain = await specimen("hrdem", {raster, rowOffset: 2, colOffset: 3},
        rectangle(-53.550006, 47.419996, -53.549994, 47.420004));
    const image = await specimen("c13", {scene, sidecar}, rectangle(-52.724, 47.56, -52.709, 47.58));
    const footprint = rectangle(-53.56, 47.41, -53.54, 47.43);
    const light = await specimen("daily", {
        kind: "daily", edition: "synthetic", assetId: "synthetic", units: "nW/sr/cm²", date: "2026-01-01",
        releaseUtc: null, receiptUtc: "2026-01-02T00:00:00Z", expiresUtc: "2026-12-24T00:00:00Z",
        cells: [{id: "example", footprint, radiance: 2, usable: true,
            quality: 0, cloudMask: 0, snowFlag: 0, retrievalAgeDays: 0}],
    }, footprint);
    return [terrain, image, light];
}

function replay(tiles, delay = async () => {}, clock = () => now) {
    const states = [];
    const reads = [];
    const inspector = createPointInspector({
        manifest: {version: 1, tiles: tiles.map(({index}) => index)},
        now: clock,
        render: state => states.push(state),
        readTile: async (...args) => {
            reads.push(args);
            await delay(...args);
            return tiles.find(({index}) => index.id === args[0]).bytes;
        },
    });
    const row = product => states.at(-1).rows.find(row => row.product === product);
    return {inspector, reads, states, row};
}

test("nominal browser projection reproduces installed PROJ reference positions", () => {
    const projected = projectTerrain([whitbourne, [-52.71, 47.56], stjohns]);
    const reference = [[2929708.46287494, 813634.25936307], [2970508.77208866, 864983.37448885],
        [2969359.75898421, 865555.37956189]];
    for (const [i, actual] of projected.entries()) {
        assert.ok(Math.hypot(actual[0] - reference[i][0], actual[1] - reference[i][1]) < 1e-6);
    }
});

test("adapters independently clear a moved terrain pin and a pre-receipt C13 scan", async () => {
    const {inspector, row, reads} = replay(await samples());
    await inspector.update(selection(whitbourne));
    const {pixel} = row("hrdem");
    assert.deepEqual([pixel.row, pixel.col, pixel.ground.valueM, pixel.surface.valueM], [2, 3, 18, 20]);
    assert.equal(row("c13").reason, "outside_coverage");
    assert.equal(row("daily").band.meanRadiance, 2);
    assert.deepEqual(row("daily").pairReasons, ["missing_snow_record"]);
    assert.equal(row("daily").band.corroboratedSnowFreeMeanRadiance, null);

    await inspector.update(selection([-53.544, 47.42]));
    assert.equal(row("hrdem").reason, "outside_coverage");
    assert.equal(row("hrdem").pixel, undefined);
    assert.equal(row("daily").status, "value");

    await inspector.update(selection(stjohns));
    assert.equal(row("c13").value.toFixed(3), "241.410");
    assert.equal(row("c13").mask.rawDqf, 0);
    assert.equal(row("hrdem").reason, "outside_coverage");
    await inspector.update(selection(stjohns, {...dates, decisionCutoffUtc: "2026-12-22T15:20:00Z"}));
    assert.equal(row("c13").reason, "after_cutoff");
    assert.equal(row("c13").value, undefined);
    assert.equal(row("hrdem").reason, "outside_coverage");

    assert.ok(reads.every(([id, signal, ...rest]) =>
        ["hrdem", "c13", "daily"].includes(id) && signal instanceof AbortSignal && rest.length === 0));
});

test("an ignored abort never repaints superseded evidence and expiry clears held responses", async () => {
    let unblock, seen;
    const started = new Promise(resolve => { seen = resolve; });
    const blocked = new Promise(resolve => { unblock = resolve; });
    let time = now;
    const {inspector, states, row} = replay(await samples(), (id, signal) => {
        if (id === "hrdem") {
            seen(signal);
            return blocked;
        }
        return Promise.resolve();
    }, () => time);

    const old = inspector.update(selection(whitbourne));
    const oldSignal = await started;
    assert.equal(states.at(-1).state, "loading");
    assert.equal(states.at(-1).rows, undefined);
    await inspector.update(selection(stjohns));
    assert.equal(oldSignal.aborted, true);
    assert.equal(row("c13").status, "value");
    const state = states.at(-1);
    unblock();
    await old;
    assert.equal(states.at(-1), state);

    time = Date.parse("2026-12-24T00:00:00Z");
    await inspector.update(selection(stjohns));
    assert.equal(row("c13").reason, "expired");
    await inspector.update(null);
    assert.deepEqual(states.at(-1), {state: "idle"});
});
