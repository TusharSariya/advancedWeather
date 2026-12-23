import assert from "node:assert/strict";
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";
import {test} from "node:test";
import {createPointEvidenceLookup} from "./point_evidence.mjs";
import {prepareGeometry, resolvePoint} from "./point_selection.mjs";

const fixtureUrl = new URL("../../../../docs/experiments/avalon/point-evidence/lookup/synthetic.mjs", import.meta.url);
const {east, edition, encode, now, product, record, rectangle, selection, staticRecord, tile, valid,
    weatherGrid, west} = await import(fixtureUrl);
const retained = process.env.AVALON_GEOMETRY_PROBE_DIR;
const geometryProbe = retained
    ? JSON.parse(readFileSync(join(retained, weatherGrid.gridVersion + ".json")))
    : weatherGrid;
const geometryDocument = {
    gridVersion: geometryProbe.gridVersion,
    cells: geometryProbe.cells.map(({index, lon, lat, corners}) => ({index, lon, lat, corners})),
};
const makeLookup = (entries, readTile, clock = () => now) => createPointEvidenceLookup({
    manifest: {version: 1, tiles: entries.map(entry => entry.index)},
    readTile: readTile ?? (id => entries.find(entry => entry.index.id === id)?.bytes),
    now: clock,
});

test("in-cell crop crossing clears evidence and uncertainty sends no reads", async () => {
    const geometry = prepareGeometry(geometryDocument);
    assert.equal(resolvePoint(geometry, west, weatherGrid.gridVersion).cellId, 298);
    assert.equal(resolvePoint(geometry, east, weatherGrid.gridVersion).cellId, 298);
    const sample = await tile();
    const calls = [];
    const lookup = makeLookup([sample], (...args) => {
        calls.push(args);
        return sample.bytes;
    });
    lookup.setSelection(selection);
    const hit = await lookup.lookup(product, edition);
    assert.equal(hit.status, "value");
    assert.deepEqual(hit.record, record);
    assert.ok(Object.isFrozen(hit.record.nativeGeometry.corners[0]));
    lookup.setSelection({...selection, coordinates: east});
    assert.equal(lookup.current(product, edition).status, "unavailable");
    assert.equal((await lookup.lookup(product, edition)).status, "outside_coverage");
    lookup.setSelection({...selection, accuracyM: 100});
    assert.equal((await lookup.lookup(product, edition)).status, "uncertain_footprint");
    lookup.setSelection({...selection, coordinates: [-53.34, 47.38], accuracyM: 0});
    assert.equal((await lookup.lookup(product, edition)).status, "uncertain_footprint");
    assert.equal(calls.length, 1);
    assert.equal(calls[0].length, 2);
    assert.equal(calls[0][0], "image-west");
    assert.ok(calls[0][1] instanceof AbortSignal);
});

test("selection changes abort delayed replies even when the loader ignores cancellation", async () => {
    const sample = await tile();
    for (const changes of [
        {coordinates: east}, {accuracyM: 100}, {bearingDeg: 91}, {snapshot: "scan-2"},
        {requestedUtc: "2026-12-23T01:01:00Z"}, {decisionCutoffUtc: "2026-12-23T01:03:00Z"},
    ]) {
        let signal, resolve;
        const lookup = makeLookup([sample], (_id, abort) => {
            signal = abort;
            return new Promise(done => { resolve = done; });
        });
        lookup.setSelection(selection);
        const delayed = lookup.lookup(product, edition);
        lookup.setSelection({...selection, ...changes});
        assert.equal(signal.aborted, true);
        assert.equal(lookup.current(product, edition).status, "unavailable");
        // An A–B–A switch still invalidates the first request.
        lookup.setSelection(selection);
        resolve(sample.bytes);
        assert.equal((await delayed).status, "superseded");
        assert.equal(lookup.current(product, edition).status, "unavailable");
    }
});

test("rejects tampered, misidentified, unlicensed, expired and absent data", async () => {
    const sample = await tile();
    for (const [entry, read, expected] of [
        [sample, () => encode({...record, value: 0}), "digest_mismatch"],
        [{...sample, index: {...sample.index, id: "different-id"}}, undefined, "identity_mismatch"],
        [await tile({...record, rights: {...record.rights, localReplay: false}}), undefined, "rights_unavailable"],
        [await tile({...record, timing: {...record.timing, expiryUtc: "2026-12-23T01:15:00Z"}}), undefined, "expired"],
        [sample, () => null, "missing_tile"],
        [sample, () => new Uint8Array(1024 * 1024 + 1), "invalid_tile"],
    ]) {
        const lookup = makeLookup([entry], read);
        lookup.setSelection(selection);
        assert.deepEqual(await lookup.lookup(product, edition), {status: expected});
    }
    let clock = now;
    const lookup = makeLookup([sample], undefined, () => clock);
    lookup.setSelection(selection);
    assert.equal((await lookup.lookup(product, edition)).status, "value");
    clock = Date.parse(record.timing.expiryUtc);
    assert.deepEqual(lookup.current(product, edition), {status: "expired"});
    assert.throws(() => makeLookup([{...sample, index: {...sample.index, id: "../../raw"}}]), TypeError);
});

test("isolates editions and snapshots, and keeps static context and masks explicit", async () => {
    const masked = {...record, id: "masked-west", edition: "example-2", value: null,
        rawFlags: {quality: 2}, mask: {usable: false, reason: "synthetic cloud mask"}};
    const next = {...record, id: "next-west", snapshot: "scan-2", value: 255};
    const lookup = makeLookup(await Promise.all([record, masked, next, staticRecord].map(value => tile(value))));
    lookup.setSelection({...selection, decisionCutoffUtc: "2026-12-23T01:03:00Z"});
    assert.equal((await lookup.lookup(product, edition)).status, "after_cutoff");
    lookup.setSelection({...selection, decisionCutoffUtc: "2026-12-23T01:01:00Z"});
    assert.equal((await lookup.lookup(product, edition)).status, "after_cutoff");
    lookup.setSelection({...selection, requestedUtc: "2026-12-24T01:00:00Z"});
    assert.equal((await lookup.lookup(product, edition)).status, "time_mismatch");
    assert.deepEqual(await lookup.lookup(staticRecord.product, edition), {status: "value", record: staticRecord});
    lookup.setSelection({...selection, requestedUtc: "2026-02-31T01:00:00Z"});
    assert.equal((await lookup.lookup(product, edition)).status, "invalid_selection");
    lookup.setSelection(selection);
    assert.deepEqual(await lookup.lookup(product, masked.edition), {status: "masked", record: masked});
    assert.equal((await lookup.lookup(product, "no-such-edition")).status, "missing_footprint");
    lookup.setSelection({...selection, snapshot: next.snapshot});
    assert.deepEqual(await lookup.lookup(product, edition), {status: "value", record: next});
});

test("overlapping footprints withhold arbitrary values", async () => {
    const a = await tile();
    const b = await tile({...record, id: "overlap"}, rectangle(-53.345, 47.37, -53.335, 47.39));
    const lookup = makeLookup([a, b], () => assert.fail("uncertain footprint reached the reader"));
    lookup.setSelection(selection);
    assert.deepEqual(await lookup.lookup(product, edition), {status: "uncertain_footprint"});
});

test("Chrome replays fine coverage with the existing Avalon cell-only request", {
    skip: !process.env.AVALON_PLAYWRIGHT_MODULE,
}, async () => {
    const {chromium} = await import(pathToFileURL(process.env.AVALON_PLAYWRIGHT_MODULE));
    const directory = mkdtempSync(join(tmpdir(), "avalon-point-evidence-"));
    const pagePath = join(directory, "replay.html");
    writeFileSync(pagePath, "<!doctype html><title>Offline synthetic Avalon replay</title>");
    let browser;
    try {
        browser = await chromium.launch({
            channel: "chrome",
            args: ["--allow-file-access-from-files", "--disable-background-networking"],
        });
        const context = await browser.newContext({offline: true, serviceWorkers: "block"});
        const outbound = [];
        await context.route(/^https?:/, route => {
            outbound.push(new URL(route.request().url()).origin);
            return route.abort();
        });
        const page = await context.newPage();
        await page.goto(pathToFileURL(pagePath).href);
        await page.addScriptTag({path: fileURLToPath(new URL("./profile_ui.js", import.meta.url))});
        const result = await page.evaluate(async ({fixture, geometry, evidence, geometryDocument, valid}) => {
            const {prepareGeometry, resolvePoint} = await import(geometry);
            const {createPointEvidenceLookup} = await import(evidence);
            const {east, edition, now, product, record, selection, tile} = await import(fixture);
            const sample = await tile();
            const expired = await tile({...record, id: "expired", edition: "expired",
                timing: {...record.timing, expiryUtc: "2026-12-23T01:15:00Z"}});
            const reads = [];
            let delay;
            let signal;
            const lookup = createPointEvidenceLookup({
                manifest: {version: 1, tiles: [sample.index, expired.index]},
                readTile: (id, abort) => {
                    reads.push(id);
                    signal = abort;
                    return delay ?? (id === "expired" ? expired.bytes : sample.bytes);
                },
                now: () => now,
            });

            const posts = [];
            const version = geometryDocument.gridVersion;
            pointGeometry.set(version, Promise.resolve({grid: prepareGeometry(geometryDocument), resolvePoint}));
            globalThis.instants = [valid];
            globalThis.fetch = async (path, options) => {
                posts.push([path, options.method, JSON.parse(options.body)]);
                return {ok: false};
            };

            lookup.setSelection(selection);
            await requestPointLayer(selection, "cloud", "wn", "cloud", new AbortController().signal);
            const value = (await lookup.lookup(product, edition)).status;
            const nextPoint = {...selection, coordinates: east};
            lookup.setSelection(nextPoint);
            const cleared = lookup.current(product, edition).status;
            await requestPointLayer(nextPoint, "cloud", "wn", "cloud", new AbortController().signal);
            const outside = (await lookup.lookup(product, edition)).status;
            lookup.setSelection({...selection, accuracyM: 100});
            const uncertain = (await lookup.lookup(product, edition)).status;
            lookup.setSelection(selection);
            const timedOut = (await lookup.lookup(product, "expired")).status;

            const stale = [];
            for (const delta of [{bearingDeg: 91}, {requestedUtc: "2026-12-23T01:01:00Z"}]) {
                lookup.setSelection(selection);
                let release;
                delay = new Promise(resolve => { release = resolve; });
                const old = lookup.lookup(product, edition);
                lookup.setSelection({...selection, ...delta});
                release(sample.bytes);
                stale.push([signal.aborted, (await old).status, lookup.current(product, edition).status]);
            }
            return {value, cleared, outside, uncertain, timedOut, stale, posts, reads};
        }, {
            fixture: fixtureUrl.href, geometry: new URL("./point_selection.mjs", import.meta.url).href,
            evidence: new URL("./point_evidence.mjs", import.meta.url).href, geometryDocument, valid,
        });
        const post = ["/profile", "POST", {model: "wn", field: "cloud",
            gridVersion: weatherGrid.gridVersion, cellId: 298}];
        assert.deepEqual(result, {
            value: "value", cleared: "unavailable", outside: "outside_coverage",
            uncertain: "uncertain_footprint", timedOut: "expired",
            stale: Array(2).fill([true, "superseded", "unavailable"]),
            posts: [post, post], reads: ["image-west", "expired", "image-west", "image-west"],
        });
        assert.deepEqual(outbound, []);
    } finally {
        await browser?.close();
        rmSync(directory, {recursive: true, force: true});
    }
});
