import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {join} from "node:path";
import {test} from "node:test";
import {createTripPoints, prepareGeometry, resolvePoint} from "./point_selection.mjs";

const fixture = JSON.parse(readFileSync(new URL("./point_selection_fixtures.json", import.meta.url)));
const cell = (index, lon, lat, corners) => ({index, lon, lat, corners});
const rectangle = (index, x, y, half) => cell(index, x, y, [
    [x - half, y - half], [x + half, y - half], [x + half, y + half], [x - half, y + half],
]);
const prepare = (cells, gridVersion = "test-v1") => prepareGeometry({gridVersion, cells});

test("closed footprints choose the smaller native ID before sampling", () => {
    const geometry = prepare([rectangle(99, 2, 1, .5), rectangle(12, 1, 1, .5)]);
    const values = [{index: 99, value: 27}, {index: 12, value: null}];
    const tied = resolvePoint(geometry, [1.5, 1], "test-v1", values);
    assert.equal(tied.status, "masked_cell");
    assert.equal(tied.cellId, 12);
    assert.deepEqual(tied.center, [1, 1]);
    assert.ok(tied.offsetM > 55000 && tied.offsetM < 56000);
    assert.ok(tied.resolutionM.every(m => m > 111000 && m < 112000));
    assert.equal(resolvePoint(geometry, [1.500000001, 1], "test-v1", values).cellId, 99);
    assert.equal(resolvePoint(geometry, [.5, .5], "test-v1").cellId, 12);
    assert.equal(resolvePoint(geometry, [.49, .5], "test-v1").status, "outside_coverage");
    const zero = resolvePoint(geometry, [1, 1], "test-v1", [{index: 12, value: 0}]);
    assert.equal(zero.status, "value");
    assert.equal(zero.offsetM, 0);
    assert.equal(zero.cell.value, 0);
    assert.equal(resolvePoint(geometry, [1, 1], "test-v1", []).status, "missing_footprint");
});

test("rotated native footprint and regular longitude-normalized grid use separate spacing", () => {
    const rotated = prepare([cell(8, -53, 47, [
        [-53, 46.98], [-52.98, 47], [-53, 47.02], [-53.02, 47],
    ])], "rotated-v1");
    const regular = prepare([rectangle(3, 307, 47, .05)], "regular-v1");
    assert.equal(resolvePoint(rotated, [-53, 47], "rotated-v1").cellId, 8);
    assert.equal(resolvePoint(rotated, [-52.985, 47.015], "rotated-v1").status, "outside_coverage");
    const hit = resolvePoint(regular, [-52.985, 47.015], "regular-v1");
    assert.equal(hit.cellId, 3);
    assert.deepEqual(hit.center, [-53, 47]);
    assert.ok(hit.resolutionM[0] > resolvePoint(rotated, [-53, 47], "rotated-v1").resolutionM[0]);
});

test("invalid coordinates, versions, footprints and interior overlaps fail closed", () => {
    const valid = rectangle(9, 1, 1, .5);
    const geometry = prepare([valid]);
    for (const point of [[NaN, 1], [1, Infinity], ["1", 1], [1], [181, 1], [1, 91]]) {
        assert.equal(resolvePoint(geometry, point, "test-v1").status, "invalid_coordinates");
    }
    assert.equal(resolvePoint(geometry, [1, 1], "old-v1").status, "identity_mismatch");
    const overlap = prepare([valid, rectangle(5, 1.1, 1, .5)]);
    assert.equal(resolvePoint(overlap, [1, 1], "test-v1").status, "missing_footprint");
    assert.equal(prepare([valid, valid]), null);
    assert.equal(prepare([valid, {...valid, index: 10, corners: null}]), null);
    const bowTie = [valid.corners[0], valid.corners[2], valid.corners[1], valid.corners[3]];
    assert.equal(prepare([{...valid, corners: bowTie}]), null);
});

if (process.env.AVALON_GEOMETRY_PROBE_DIR) {
    test("retained grid documents resolve the two public presets and synthetic probes", () => {
        for (const [index, version] of fixture.versions.entries()) {
            const document = JSON.parse(readFileSync(join(process.env.AVALON_GEOMETRY_PROBE_DIR, version + ".json")));
            const geometry = prepareGeometry(document);
            assert.ok(geometry, version);
            const first = document.cells[0];
            assert.equal(resolvePoint(geometry, [first.lon, first.lat], version).cellId, first.index);
            for (const probe of fixture.probes) {
                const result = resolvePoint(geometry, probe.coordinates, version, document.cells);
                assert.equal(result.cellId ?? null, probe.cells[index], probe.name + " " + version);
                assert.equal(result.status, probe.cells[index] === null ? "outside_coverage" :
                    probe.maskedOn === version ? "masked_cell" : "value", probe.name + " " + version);
            }
        }
    });
}

test("a trip origin is a detached snapshot and an invalid correction keeps it", () => {
    const presets = [{presetId: "town", label: "Fixture town", coordinates: [1, 2]}];
    const coordinates = [3, 4];
    let weather = {origin: "device", coordinates, accuracyM: 50, revision: 1};
    const trip = createTripPoints(presets, () => weather);
    assert.equal(trip.current().origin, null);
    assert.equal(trip.setDestination("town"), true);
    assert.equal(trip.setOrigin("inspected"), true);
    const saved = trip.current();
    coordinates[0] = 5;
    weather = {origin: "map", coordinates: [6, 7], revision: 2};
    assert.deepEqual(trip.current().origin, saved.origin);
    assert.deepEqual(saved.origin.coordinates, [3, 4]);
    assert.equal(saved.origin.accuracyM, 50);
    assert.notEqual(trip.current().weatherSelectionId, saved.weatherSelectionId);
    assert.equal(trip.setOrigin("unknown"), false);
    assert.equal(trip.setDestination("unknown"), false);
    assert.equal(trip.current().origin, saved.origin);
    trip.clearOrigin();
    assert.deepEqual(trip.current(), {origin: null, destinationId: "town", weatherSelectionId: "weather:2"});
});
