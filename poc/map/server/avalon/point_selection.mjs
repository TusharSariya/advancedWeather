// Resolve exact browser coordinates against the retained native-cell polygons.
// Distances to polygon edges are in degrees. The tolerance is about 10 µm.
const EDGE_EPSILON = 1e-10;
const EARTH_RADIUS_M = 6371008.8;
const MAX_CELLS = 4096;

function coordinate(point, maxLongitude = 180) {
    return Array.isArray(point) && point.length === 2 &&
        Number.isFinite(point[0]) && Number.isFinite(point[1]) &&
        point[0] >= -180 && point[0] <= maxLongitude && Math.abs(point[1]) <= 90;
}

function position([lon, lat]) {
    return Object.freeze([lon > 180 ? lon - 360 : lon, lat]);
}

function edgeDistance([x, y], [a, b], [c, d]) {
    return ((c - a) * (y - b) - (d - b) * (x - a)) / Math.hypot(c - a, d - b);
}

function edges(corners, point) {
    return corners.map((corner, i) => edgeDistance(point, corner, corners[(i + 1) % corners.length]));
}

function footprint(raw) {
    if (!raw || !Number.isSafeInteger(raw.index) || raw.index < 0 ||
        !coordinate([raw.lon, raw.lat], 360) || !Array.isArray(raw.corners) ||
        raw.corners.length !== 4 || !raw.corners.every(point => coordinate(point, 360))) {
        return null;
    }
    const center = position([raw.lon, raw.lat]);
    const corners = raw.corners.map(position);
    const lon = corners.map(p => p[0]);
    const lat = corners.map(p => p[1]);
    const bounds = Object.freeze([Math.min(...lon), Math.min(...lat), Math.max(...lon), Math.max(...lat)]);
    if (bounds[2] - bounds[0] >= 180) {
        return null;
    }
    const turns = corners.map((point, i) => edgeDistance(point, corners[(i + 1) % 4], corners[(i + 2) % 4]));
    const orientation = Math.sign(turns[0]);
    if (!turns.every(turn => turn * orientation > EDGE_EPSILON) ||
        !edges(corners, center).every(side => side * orientation > EDGE_EPSILON)) {
        return null;
    }
    return Object.freeze({index: raw.index, center, corners: Object.freeze(corners), bounds, orientation});
}

/** Validate and prepare a fixed geometry document once for repeated local queries. */
export function prepareGeometry(document, maxCells = MAX_CELLS) {
    const {gridVersion, cells} = document ?? {};
    if (typeof gridVersion !== "string" || !gridVersion ||
        !Array.isArray(cells) || !cells.length || cells.length > maxCells) {
        return null;
    }
    const footprints = cells.map(footprint);
    if (footprints.some(cell => !cell) || new Set(footprints.map(cell => cell.index)).size !== footprints.length) {
        return null;
    }
    return Object.freeze({gridVersion, cells: Object.freeze(footprints)});
}

function distance([a, b], [c, d]) {
    const radians = Math.PI / 180;
    const h = Math.sin((d - b) * radians / 2) ** 2 +
        Math.cos(b * radians) * Math.cos(d * radians) * Math.sin((c - a) * radians / 2) ** 2;
    return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(Math.min(h, 1)));
}

function resolution([a, b, c, d]) {
    return [(distance(a, b) + distance(c, d)) / 2, (distance(b, c) + distance(d, a)) / 2];
}

/**
 * Resolve one WGS84 [longitude, latitude] pin on one frame's version.
 * Native corners (including the HRDPS rotation) define closed footprints.
 * At shared edges choose the lowest numeric ID before looking at any masks.
 * Supplied frameCells can be a bounded subset indexed on this same version.
 */
export function resolvePoint(geometry, coordinates, expectedGridVersion, frameCells) {
    if (!coordinate(coordinates)) return {status: "invalid_coordinates"};
    if (!geometry || !expectedGridVersion) return {status: "missing_footprint"};
    if (expectedGridVersion !== geometry.gridVersion) return {status: "identity_mismatch"};

    const gridVersion = geometry.gridVersion;
    const [x, y] = coordinates;
    let chosen;
    let interior = false;
    for (const cell of geometry.cells) {
        const [west, south, east, north] = cell.bounds;
        if (x < west - EDGE_EPSILON || x > east + EDGE_EPSILON ||
            y < south - EDGE_EPSILON || y > north + EDGE_EPSILON) continue;
        const sides = edges(cell.corners, coordinates).map(side => side * cell.orientation);
        const nearestEdge = Math.min(...sides);
        if (nearestEdge < -EDGE_EPSILON) continue;
        const inside = nearestEdge > EDGE_EPSILON;
        if (chosen && (interior || inside)) return {status: "missing_footprint", gridVersion};
        if (!chosen || cell.index < chosen.index) chosen = cell;
        interior = inside;
    }
    if (!chosen) return {status: "outside_coverage", gridVersion};

    const result = {
        gridVersion,
        cellId: chosen.index,
        center: chosen.center,
        offsetM: distance(coordinates, chosen.center),
        resolutionM: resolution(chosen.corners),
    };
    if (frameCells === undefined) return {status: "located", ...result};
    const matches = Array.isArray(frameCells) ? frameCells.filter(cell => cell?.index === chosen.index) : [];
    if (matches.length !== 1) return {status: "missing_footprint", ...result};
    const [cell] = matches;
    if (!Number.isFinite(cell.value)) return {status: "masked_cell", ...result};
    return {status: "value", ...result, cell};
}

/** Prepare a simple, strictly convex WGS84 lookup polygon for the Avalon crop. */
export function prepareEvidenceFootprint(raw) {
    if (!Array.isArray(raw) || raw.length < 3 || raw.length > 32 ||
        !raw.every(point => coordinate(point) && Math.abs(point[1]) < 90)) return null;
    const corners = Object.freeze(raw.map(position));
    const x = corners.map(([lon]) => lon);
    const y = corners.map(([, lat]) => lat);
    const bounds = Object.freeze([Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)]);
    if (bounds[2] - bounds[0] >= 180) return null;

    const orientation = Math.sign(edgeDistance(corners[2], corners[0], corners[1]));
    // Every other vertex must lie strictly on the interior side of each edge.
    // This also rejects self-intersecting rings and duplicate vertices.
    if (!corners.every((start, i) => {
        const next = (i + 1) % corners.length;
        return corners.every((point, j) => j === i || j === next ||
            orientation * edgeDistance(point, start, corners[next]) > EDGE_EPSILON);
    })) return null;
    return Object.freeze({corners, bounds, orientation});
}

/**
 * Conservatively classify an accuracy circle against a prepared footprint.
 * Use its enclosing spherical longitude/latitude rectangle and straight edges
 * in lookup space. An edge contact may withhold a sample even for some circles
 * that would fit. Polar or antimeridian cases are unsupported.
 */
export function classifyEvidenceFootprint(footprint, point, accuracyM) {
    if (!coordinate(point) || !Number.isFinite(accuracyM) || accuracyM < 0) return "invalid";
    const [lon, lat] = point;
    const rad = Math.PI / 180;
    const radius = accuracyM / EARTH_RADIUS_M;
    const dy = radius / rad;
    if (Math.abs(lat) + dy >= 90) return "uncertain";
    const dx = Math.asin(Math.min(1, Math.sin(radius) / Math.cos(lat * rad))) / rad;
    if (Math.abs(lon) + dx >= 180) return "uncertain";

    const [west, south, east, north] = footprint.bounds;
    if (lon + dx < west - EDGE_EPSILON || lon - dx > east + EDGE_EPSILON ||
        lat + dy < south - EDGE_EPSILON || lat - dy > north + EDGE_EPSILON) return "outside";
    const box = [[lon - dx, lat - dy], [lon - dx, lat + dy],
        [lon + dx, lat - dy], [lon + dx, lat + dy]];
    const sides = box.map(corner => edges(footprint.corners, corner).map(side => side * footprint.orientation));
    if (footprint.corners.some((_, i) => sides.every(s => s[i] < -EDGE_EPSILON))) return "outside";
    if (sides.every(row => row.every(side => side > EDGE_EPSILON))) return "contained";
    return "uncertain";
}

/** Trip endpoints are page-local snapshots, independent of the weather picker. */
export function createTripPoints(presets, readSelection) {
    let origin = null;
    let destinationId = null;
    let originRevision = 0;
    const town = id => presets.find(preset => preset.presetId === id);

    function setOrigin(choice) {
        const source = choice === "inspected" ? readSelection() : town(choice);
        if (!coordinate(source?.coordinates)) return false;
        const {label, presetId, accuracyM, fixTimeUtc} = source;
        origin = Object.freeze({
            id: `origin:${++originRevision}`,
            kind: presetId ? "preset" : source.origin,
            label,
            presetId,
            coordinates: Object.freeze([...source.coordinates]),
            accuracyM,
            fixTimeUtc,
        });
        return true;
    }

    function setDestination(id) {
        if (id && !town(id)) return false;
        destinationId = id || null;
        return true;
    }

    return Object.freeze({
        current() {
            return Object.freeze({
                origin,
                destinationId,
                weatherSelectionId: `weather:${readSelection().revision}`,
            });
        },
        setOrigin,
        clearOrigin() { origin = null; },
        setDestination,
    });
}
