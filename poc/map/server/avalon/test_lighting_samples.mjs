import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import test from "node:test";
import {sampleLightingSectors} from "./lighting_samples.mjs";

const now = Date.parse("2026-01-03T00:00:00Z");
const origin = [0, 0];
const options = {
    origin, now, decisionCutoffUtc: "2026-01-02T00:00:00Z",
    sectors: [{bearingDeg: 0, halfWidthDeg: 90}],
    distanceBandsM: [0, Infinity],
};

const radius = 6371008.8;
function coordinate(x, y) {
    const distance = Math.hypot(x, y);
    if (!distance) return origin;
    const angle = 2 * Math.asin(distance / (2 * radius));
    return [Math.atan2(x * Math.sin(angle), distance * Math.cos(angle)) * 180 / Math.PI,
        Math.asin(y * Math.sin(angle) / distance) * 180 / Math.PI];
}

function rectangle(w, s, e, n) {
    return [[w, s], [e, s], [e, n], [w, n]].map(([x, y]) => coordinate(x, y));
}

const record = {
    kind: "daily", edition: "002", units: "nW/sr/cm²", assetId: "synthetic_daily",
    date: "2026-01-01", releaseUtc: "2026-01-01T03:00:00Z",
    receiptUtc: "2026-01-01T04:00:00Z", expiresUtc: "2026-01-04T00:00:00Z",
};
const smaller = {
    id: "one", footprint: rectangle(0, 1, 1, 2), radiance: 2, usable: true,
    quality: 0, cloudMask: 0, snowFlag: 0, retrievalAgeDays: 0, gapFilledRadiance: 100,
};
const larger = {
    ...smaller, id: "three", footprint: rectangle(1, 1, 4, 2), radiance: 6, retrievalAgeDays: 3,
};
const summary = results => results.products[0].sectors[0].bands[0];
const run = (cells, extra = {}) => sampleLightingSectors({...options, products: [{...record, cells}], ...extra});
const near = (actual, expected, tolerance = 1e-8) =>
    assert.ok(Number.isFinite(actual) && Math.abs(actual - expected) <= tolerance, `${actual} ≉ ${expected}`);

test("weights eligible footprint area and retains the masked larger footprint in coverage", () => {
    const complete = run([smaller, larger]);
    near(summary(complete).eligibleAreaM2, 4);
    near(summary(complete).meanRadiance, 5);
    assert.equal(summary(complete).coverage, 1);
    assert.equal(summary(complete).ageMinDays, 0);
    assert.equal(summary(complete).ageMaxDays, 3);
    const partial = run([smaller, {...larger, usable: false, reason: "native_mask"}]);
    near(summary(partial).meanRadiance, 2);
    near(summary(partial).coverage, 0.25);
    near(summary(partial).missingAreaM2, 3);
    assert.equal(partial.products[0].cells[1].gapFilledRadiance, 100);
    assert.equal(partial.products[0].cells[1].maskReason, "native_mask");
    const empty = run([{...smaller, usable: false}]);
    assert.equal(summary(empty).meanRadiance, null);
    assert.equal(summary(empty).coverage, 0);
});

test("intersects footprints across the north seam and an exact distance-band partition", () => {
    const cell = {...smaller, footprint: rectangle(-2, -2, 2, 2)};
    const distance = 2 * radius * Math.asin(1 / (2 * radius));
    const smallDisk = run([cell], {
        sectors: [{bearingDeg: 360, halfWidthDeg: 45}],
        distanceBandsM: [0, distance, Infinity],
    }).products[0].sectors[0];
    assert.equal(smallDisk.bearingDeg, 0);
    near(smallDisk.bands[0].footprintAreaM2, Math.PI / 4);
    near(smallDisk.bands[1].footprintAreaM2, 4 - Math.PI / 4);
    near(smallDisk.bands[0].unrepresentedAreaM2, 0);
    assert.equal(smallDisk.bands[1].unrepresentedAreaM2, null);
    const partial = run([{...smaller, footprint: rectangle(-2, -2, 0, 2)}], {
        sectors: [{bearingDeg: 0, halfWidthDeg: 45}], distanceBandsM: [0, distance],
    });
    near(summary(partial).unrepresentedAreaM2, Math.PI / 8);
});

test("requires same-date, qualified, compatible MODIS evidence to corroborate snow-free radiance", () => {
    const snowCell = {id: "modis", footprint: rectangle(-1, 0, 2, 3),
        ndsi: 0, quality: 1, flags: 0, classCode: null, snow: false};
    const snow = {...record, edition: "061", assetId: "synthetic_modis", cells: [snowCell]};
    const get = candidate => run([smaller], {snow: candidate});
    const missing = get(undefined);
    assert.equal(missing.products[0].cells[0].matchedSnow.reason, "missing_snow_record");
    assert.equal(summary(missing).corroboratedSnowFreeMeanRadiance, null);
    const unmatched = get({...snow, date: "2025-12-31"});
    assert.equal(unmatched.products[0].cells[0].matchedSnow.reason, "unmatched_date");
    assert.equal(summary(unmatched).corroboratedSnowFreeAreaM2, 0);
    const incompatible = get({...snow, cells: [{...snowCell, footprint: rectangle(0, 1, 0.75, 2)}]});
    assert.equal(incompatible.products[0].cells[0].matchedSnow.reason, "incompatible_footprint");
    const contaminated = get({...snow, cells: [{...snowCell, flags: 2}]});
    assert.equal(contaminated.products[0].cells[0].matchedSnow.reason, "snow_quality");
    assert.equal(summary(contaminated).corroboratedSnowFreeMeanRadiance, null);
    const confirmed = get(snow);
    assert.equal(confirmed.products[0].cells[0].matchedSnow.status, "snow_free");
    near(summary(confirmed).corroboratedSnowFreeMeanRadiance, 2);
    const conflict = get({...snow, cells: [{...snowCell, ndsi: 60, snow: true}]});
    assert.equal(conflict.products[0].cells[0].matchedSnow.status, "snow");
    assert.equal(summary(conflict).meanRadiance, null);
});

test("separates products, dates, editions, units and daily quality from composite coverage", () => {
    const cells = [{...smaller, radiance: 0, coverage: 4}];
    const results = run([], {
        products: [
            {...record, cells: [{...smaller, quality: 1}, {...larger, cloudMask: 65535}]},
            {...record, kind: "monthly", edition: "VCMCFG", units: "synthetic monthly units", cells},
            {...record, kind: "annual", edition: "V22", cells: [{...cells[0], coverage: 0}]},
        ],
    }).products;
    assert.deepEqual(results.map(p => p.edition), ["002", "VCMCFG", "V22"]);
    assert.equal(results[1].units, "synthetic monthly units");
    assert.deepEqual(results.map(p => p.sectors[0].bands[0].meanRadiance), [null, 0, null]);
    assert.equal(results[1].cells[0].retrievalAgeDays, null);
    assert.equal(results[1].cells[0].gapFilledRadiance, null);
    const unknownAge = run([{...smaller, retrievalAgeDays: 255}]);
    assert.equal(unknownAge.products[0].cells[0].retrievalAgeDays, null);
    assert.equal(summary(unknownAge).ageMinDays, null);
    assert.equal(summary(unknownAge).meanRadiance, null);
    const flaggedSnow = run([{...smaller, snowFlag: 1}]);
    assert.equal(summary(flaggedSnow).meanRadiance, null);
});

test("late and expired crops withhold summaries", () => {
    const cells = [smaller];
    const result = run(cells, {products: [
        {...record, cells, receiptUtc: "2026-01-02T00:00:01Z"},
        {...record, cells, expiresUtc: "2026-01-03T00:00:00Z"},
    ]});
    assert.deepEqual(result.products.map(p => p.status), ["after_cutoff", "expired"]);
    assert.ok(result.products.every(p => !p.cells.length && !p.sectors.length));
});

const retainedReader = String.raw`
import json
import math
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone

from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key
from m4.lighting import SITES, sector
from m4.lighting.snow import view

@contextmanager
def immutable(self):
    with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        yield db

Reader.transaction = immutable
cache = Reader(CAMPAIGN_CACHE)
now = datetime.now(timezone.utc)
site = "whitbourne"
lon, lat = SITES[site]

def metadata(source, day, sample):
    [key] = [r["key"] for r in cache.catalogue(source=source)
             if r["key"]["field"] == "metadata" and r["key"]["valid"][:10] == day]
    meta = cache.get(Key(**key), cutoff=now.isoformat())
    asset = json.loads(meta["payload"])["assets"][0]
    assert asset["id"] == sample["source"]
    return asset, dict(date=day, assetId=asset["id"], releaseUtc=key["release"],
                       receiptUtc=sample["receipt"],
                       expiresUtc=datetime.fromtimestamp(sample["expires"], timezone.utc).isoformat())

def radiance(kind, day, edition):
    sample = sector(site, kind, day)
    asset, provenance = metadata("viirs-" + kind + "-404", day, sample)
    affine = asset["bands"][0]["grid"]["affineTransform"]
    dx, dy = affine["scaleX"], affine["scaleY"]
    grid_x, grid_y = affine["translateX"], affine["translateY"]
    col = math.floor((lon - grid_x) / dx)
    row = math.floor((lat - grid_y) / dy)
    cells = []
    for native in sample["cells"]:
        r, c = native["row"], native["col"]
        west = grid_x + (col + c - 24) * dx
        north = grid_y + (row + r - 24) * dy
        east, south = west + dx, north + dy
        assert abs((west + east)/2 - native["lon"]) < 1e-10
        assert abs((south + north)/2 - native["lat"]) < 1e-10
        cells.append(dict(id=f"{r}/{c}", footprint=[[west, south], [east, south], [east, north], [west, north]],
                          radiance=native["radiance"], usable=native["eligible"], reason=native["reason"],
                          retrievalAgeDays=native["ageDays"], gapFilledRadiance=native["gapFilled"],
                          quality=native["quality"], cloudMask=native["cloudMask"], snowFlag=native["snow"],
                          coverage=native["coverage"]))
    return dict(kind=kind, edition=edition, units=sample["units"], cells=cells, **provenance)

def modis(day):
    sample = view(site, day)
    _, provenance = metadata("snow-471", day, sample)
    cells = [dict(id=f"{n['row']}/{n['col']}", footprint=n["corners"][:-1],
                  ndsi=n["ndsi"], quality=n["quality"], flags=n["flags"], classCode=n["classCode"],
                  snow=n["ndsi"] > 0 if n["eligible"] else None) for n in sample["cells"]]
    return dict(edition="061", cells=cells, **provenance)

print(json.dumps(dict(origin=[lon, lat], cutoff=now.isoformat(),
                      products=[radiance("daily", "2026-01-01", "002"),
                                radiance("monthly", "2026-04-01", "VCMCFG"),
                                radiance("annual", "2024-01-01", "V22")],
                      snow=modis("2026-03-16")), allow_nan=False))
`;

test("replays retained Whitbourne products across their native grid boundary", {
    skip: process.env.LIGHTING_RETAINED !== "1",
}, () => {
    const data = JSON.parse(execFileSync("python3", ["-B", "-c", retainedReader], {
        env: {...process.env, PYTHONPATH: "poc/map/server"},
        maxBuffer: 16 * 1024 * 1024, encoding: "utf8",
    }));
    const [lon, lat] = data.origin;
    const daily = data.products[0];
    const cell = daily.cells[1200];
    const east = cell.footprint[1][0];
    assert.ok(cell.footprint[0][0] <= lon && lon < east);
    const nextCell = daily.cells[1201];
    assert.ok(Math.abs(nextCell.footprint[0][0] - east) < 1e-10);
    const moved = [east + (nextCell.footprint[1][0] - east) / 4, lat];
    assert.ok(moved[0] > east && moved[0] < nextCell.footprint[1][0]);
    const replay = origin => sampleLightingSectors({
        origin, products: data.products, snow: data.snow, decisionCutoffUtc: data.cutoff,
        sectors: [45, 135, 225, 315].map(bearingDeg => ({bearingDeg, halfWidthDeg: 45})),
    });
    const fixed = replay(data.origin);
    const shifted = replay(moved);
    assert.equal(fixed.snow.status, "available");
    const trace = fixed.products.map((product, i) => {
        assert.equal(product.status, "available");
        assert.equal(product.units, "nW/sr/cm²");
        assert.equal(product.cells.length, 2401);
        assert.equal(product.cells.filter(c => c.eligible).length, [280, 2080, 2401][i]);
        assert.ok(product.cells.every(c => c.matchedSnow.status === "unknown"));
        assert.ok(product.cells.every(c => c.matchedSnow.reason === (i === 0 ? "unmatched_date" : "composite_window")));
        const allBands = product.sectors.flatMap(s => s.bands);
        const cropArea = allBands.reduce((sum, bin) => sum + bin.footprintAreaM2, 0);
        const shiftedBands = shifted.products[i].sectors.flatMap(s => s.bands);
        const shiftedArea = shiftedBands.reduce((sum, bin) => sum + bin.footprintAreaM2, 0);
        const gridArea = data.products[i].cells.reduce((sum, {footprint: [sw, se, ne]}) =>
            sum + radius ** 2 * (se[0] - sw[0]) * Math.PI / 180 *
                (Math.sin(ne[1] * Math.PI / 180) - Math.sin(sw[1] * Math.PI / 180)), 0);
        near(cropArea / gridArea, 1, 1e-7);
        near(shiftedArea / gridArea, 1, 1e-7);
        const fixedBin = product.sectors[0].bands[0];
        const movedBin = shifted.products[i].sectors[0].bands[0];
        assert.ok(allBands.some((bin, j) => Math.abs(bin.eligibleAreaM2 -
            shiftedBands[j].eligibleAreaM2) > 1));
        assert.ok(allBands.every(bin => bin.corroboratedSnowFreeMeanRadiance === null));
        return {kind: product.kind, edition: product.edition,
            northeast0to2Km: [fixedBin, movedBin].map(bin => ({
                mean: bin.meanRadiance, coverage: bin.coverage, missingM2: bin.missingAreaM2,
            }))};
    });
    console.log(JSON.stringify({site: "Whitbourne", crossing: [cell.id, nextCell.id], trace}));
});
