// Invented records and positions used by the offline replay.
export const product = "synthetic-image";
export const edition = "example-1";
export const valid = "2026-12-23T01:00:00Z";
export const now = Date.parse("2026-12-23T01:15:00Z");
export const west = [-53.341, 47.38];
export const east = [-53.339, 47.38];
export const rectangle = (west, south, east, north) =>
    [[west, south], [east, south], [east, north], [west, north]];

export const selection = {
    coordinates: west, accuracyM: 10, bearingDeg: 90, snapshot: "scan-1",
    requestedUtc: valid, decisionCutoffUtc: "2026-12-23T01:10:00Z",
};

export const record = {
    version: 1, id: "image-west", product, edition, snapshot: selection.snapshot,
    nativeGeometry: {crs: "synthetic-grid", corners: rectangle(0, 0, 1000, 1000)},
    resolution: {x: 1000, y: 1000, units: "m"},
    value: 241.5, units: "K",
    rawFlags: {quality: 0}, mask: {usable: true, reason: null},
    uncertainty: null, gaps: ["No synthetic tile east of the crop"],
    provenance: {source: "Synthetic example", assetId: "invented-bounded-image"},
    rights: {localReplay: true, license: "Synthetic example", attribution: "Synthetic example"},
    timing: {
        staticContext: false,
        acquisitionUtc: ["2026-12-23T00:56:00Z", "2026-12-23T00:59:00Z"],
        releaseUtc: "2026-12-23T01:02:00Z",
        receiptUtc: "2026-12-23T01:04:00Z",
        validUtc: [valid, valid],
        expiryUtc: "2026-12-23T02:00:00Z",
    },
};

export const staticRecord = {
    ...record, id: "terrain-west", product: "synthetic-terrain", value: 17, units: "m",
    nativeGeometry: {crs: "synthetic-projected-grid", corners: rectangle(600, 900, 630, 930)},
    resolution: {x: 30, y: 30, units: "m"}, rawFlags: {nodata: -32767},
    uncertainty: {verticalAccuracyM: 2}, gaps: [],
    timing: {...record.timing, staticContext: true, acquisitionUtc: null, releaseUtc: null, validUtc: null},
};

export const weatherGrid = {
    gridVersion: "avalon-wn3-res-0p1-v1",
    cells: [{index: 298, lon: -53.3, lat: 47.4, corners: rectangle(-53.35, 47.35, -53.25, 47.45)}],
};
export const encode = value => new TextEncoder().encode(JSON.stringify(value));

export async function tile(value = record, footprint = rectangle(-53.35, 47.37, -53.34, 47.39)) {
    const bytes = encode(value);
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const sha256 = Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("");
    const {id, product, edition, snapshot} = value;
    return {index: {id, product, edition, snapshot, footprint, sha256}, bytes};
}
