import {classifyEvidenceFootprint, prepareEvidenceFootprint} from "./point_selection.mjs";

const VERSION = 1;
const MAX_TILES = 4096;
const MAX_TILE_BYTES = 1024 * 1024;
const boundedId = value => typeof value === "string" && /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/.test(value);
const text = value => typeof value === "string" && value.trim().length > 0;
const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
const status = name => Object.freeze({status: name});

function utc(value) {
    if (typeof value !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?Z$/.test(value)) return NaN;
    const time = Date.parse(value);
    const canonical = value.slice(0, 19) + "." + value.slice(19, -1).slice(1).padEnd(3, "0") + "Z";
    return Number.isFinite(time) && new Date(time).toISOString() === canonical ? time : NaN;
}

function interval(raw) {
    if (!Array.isArray(raw) || raw.length !== 2) return null;
    const [start, end] = raw.map(utc);
    return Number.isFinite(start) && Number.isFinite(end) && end >= start ? [start, end] : null;
}

function identity(record) {
    if (!record || ![record.product, record.edition, record.snapshot].every(boundedId)) return null;
    return [record.product, record.edition, record.snapshot].join("/");
}

function prepareManifest(manifest) {
    if (manifest?.version !== VERSION || !Array.isArray(manifest.tiles) || manifest.tiles.length > MAX_TILES) {
        throw new TypeError("Invalid point evidence manifest");
    }
    const groups = new Map();
    const ids = new Set();
    for (const tile of manifest.tiles) {
        const key = identity(tile);
        const footprint = prepareEvidenceFootprint(tile?.footprint);
        if (!key || !footprint || !boundedId(tile.id) || ids.has(tile.id) ||
            typeof tile.sha256 !== "string" || !/^[0-9a-f]{64}$/.test(tile.sha256)) {
            throw new TypeError("Invalid point evidence tile index");
        }
        ids.add(tile.id);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push({id: tile.id, key, footprint, sha256: tile.sha256});
    }
    return groups;
}

function prepareSelection(raw) {
    const {coordinates, accuracyM, bearingDeg, snapshot, requestedUtc, decisionCutoffUtc} = raw ?? {};
    const requested = utc(requestedUtc);
    const cutoff = utc(decisionCutoffUtc);
    if (!Array.isArray(coordinates) || coordinates.length !== 2 || !coordinates.every(Number.isFinite) ||
        Math.abs(coordinates[0]) > 180 || Math.abs(coordinates[1]) > 90 ||
        !Number.isFinite(accuracyM) || accuracyM < 0 || !Number.isFinite(bearingDeg) ||
        !boundedId(snapshot) || !Number.isFinite(requested) || !Number.isFinite(cutoff)) return null;
    const bearing = bearingDeg % 360;
    return {coordinates: [...coordinates], accuracyM, bearingDeg: bearing < 0 ? bearing + 360 : bearing,
        snapshot, requested, cutoff};
}

function sameSelection(previous, next) {
    return previous && previous.coordinates[0] === next.coordinates[0] && previous.coordinates[1] === next.coordinates[1] &&
        previous.accuracyM === next.accuracyM && previous.bearingDeg === next.bearingDeg &&
        previous.snapshot === next.snapshot && previous.requested === next.requested && previous.cutoff === next.cutoff;
}

function checkRecord(record, selection, now) {
    if (record.rights?.localReplay !== true || !text(record.rights.license) || !text(record.rights.attribution)) {
        return "rights_unavailable";
    }
    const {timing, nativeGeometry, resolution, provenance, mask} = record;
    if (!object(timing) || !object(nativeGeometry) || !text(nativeGeometry.crs) ||
        !Array.isArray(nativeGeometry.corners) || nativeGeometry.corners.length < 3 ||
        !nativeGeometry.corners.every(point => Array.isArray(point) && point.length === 2 && point.every(Number.isFinite)) ||
        !object(resolution) || ![resolution.x, resolution.y].every(v => Number.isFinite(v) && v > 0) ||
        !text(resolution.units) || !text(record.units) || !object(record.rawFlags) ||
        !object(mask) || typeof mask.usable !== "boolean" ||
        (mask.usable ? mask.reason !== null : !text(mask.reason)) ||
        (mask.usable ? !(Number.isFinite(record.value) || text(record.value)) : record.value !== null) ||
        (record.uncertainty !== null && !object(record.uncertainty)) ||
        !Array.isArray(record.gaps) || !record.gaps.every(text) ||
        !object(provenance) || !text(provenance.source) || !text(provenance.assetId)) return "invalid_record";

    const {staticContext, releaseUtc, acquisitionUtc, validUtc, receiptUtc, expiryUtc} = timing;
    const release = utc(releaseUtc);
    const receipt = utc(receiptUtc);
    const expiry = utc(expiryUtc);
    const acquisition = interval(acquisitionUtc);
    const validity = interval(validUtc);
    if (typeof staticContext !== "boolean" || !Number.isFinite(receipt) || !Number.isFinite(expiry) ||
        expiry <= receipt || (!Number.isFinite(release) && !(staticContext && releaseUtc === null)) ||
        release > receipt || (acquisition
            ? acquisition[1] > receipt || acquisition[1] > release
            : !(staticContext && acquisitionUtc === null)) ||
        (!validity && !(staticContext && validUtc === null))) return "invalid_timing";
    if (!Number.isFinite(now) || expiry <= now) return "expired";
    if (release > selection.cutoff || receipt > selection.cutoff) return "after_cutoff";
    if (validity && (selection.requested < validity[0] || selection.requested > validity[1])) return "time_mismatch";
    return mask.usable ? "value" : "masked";
}

function freezeRecord(record) {
    const nested = [record];
    while (nested.length) {
        const current = nested.pop();
        for (const value of Object.values(current)) {
            if (value !== null && typeof value === "object") nested.push(value);
        }
        Object.freeze(current);
    }
    return record;
}

async function verifyTile(bytes, tile, selection, now) {
    if (!(bytes instanceof Uint8Array) || !bytes.byteLength || bytes.byteLength > MAX_TILE_BYTES) {
        return status("invalid_tile");
    }
    // Hash and parse the same immutable-by-ownership byte copy.
    const payload = new Uint8Array(bytes);
    const digest = new Uint8Array(await globalThis.crypto.subtle.digest("SHA-256", payload));
    const hex = Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("");
    if (hex !== tile.sha256) return status("digest_mismatch");

    const record = JSON.parse(new TextDecoder("utf-8", {fatal: true}).decode(payload));
    if (record?.version !== VERSION || record.id !== tile.id || identity(record) !== tile.key) {
        return status("identity_mismatch");
    }
    const result = checkRecord(record, selection, now());
    if (result !== "value" && result !== "masked") return status(result);
    return Object.freeze({status: result, record: freezeRecord(record)});
}

/**
 * The caller supplies a trusted, local manifest and a read-only tile loader.
 * The loader receives only a bounded manifest ID and an AbortSignal.
 */
export function createPointEvidenceLookup({manifest, readTile, now = Date.now}) {
    const groups = prepareManifest(manifest);
    const requests = new Map();
    let selection;

    function setSelection(input) {
        const next = prepareSelection(input);
        if (next && sameSelection(selection, next)) return;
        const previous = [...requests.values()];
        requests.clear();
        selection = next;
        for (const request of previous) request.controller.abort();
    }

    function current(product, edition) {
        const key = identity({product, edition, snapshot: selection?.snapshot});
        const result = requests.get(key)?.result;
        if (result?.record && !(utc(result.record.timing.expiryUtc) > now())) return status("expired");
        return result ?? status("unavailable");
    }

    async function lookup(product, edition) {
        if (!selection) return status("invalid_selection");
        const key = identity({product, edition, snapshot: selection.snapshot});
        if (!key) return status("invalid_identity");
        const point = selection;
        const tiles = groups.get(key);
        if (!tiles) return status("missing_footprint");
        const candidates = tiles.map(tile => [tile, classifyEvidenceFootprint(tile.footprint,
            point.coordinates, point.accuracyM)]).filter(([, coverage]) => coverage !== "outside");
        const [[tile, coverage] = []] = candidates;
        const canRead = candidates.length === 1 && coverage === "contained";
        let result = status(candidates.length ? "uncertain_footprint" : "outside_coverage");
        const previous = requests.get(key);
        const controller = new AbortController();
        const request = {controller, result: canRead ? status("loading") : result};
        requests.set(key, request);
        previous?.controller.abort();
        if (!canRead) return request.result;
        try {
            controller.signal.throwIfAborted();
            const bytes = await readTile(tile.id, controller.signal);
            controller.signal.throwIfAborted();
            result = bytes == null ? status("missing_tile") : await verifyTile(bytes, tile, point, now);
        } catch {
            result = status("load_failed");
        }
        if (requests.get(key) !== request) return status("superseded");
        request.result = result;
        return result;
    }

    return Object.freeze({setSelection, lookup, current});
}
