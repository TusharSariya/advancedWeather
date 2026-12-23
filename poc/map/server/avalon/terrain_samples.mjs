// Samples decoded #470 native rasters through a trusted offline projection.
const DATUM = "CGVD2013";
const CRS = "EPSG:3979";
const EARTH_RADIUS_M = 6371000; // Same spherical distance convention as #470.
const RAD = Math.PI / 180;
const DEFAULT_DISTANCES = Array.from({length: 21}, (_, i) => i * 50);
const finite = Number.isFinite;
const nonnegative = value => finite(value) && value >= 0;
const pair = point => Array.isArray(point) && point.length === 2 && finite(point[0]) && finite(point[1]);

function destination([lon, lat], bearing, distanceM) {
    if (distanceM === 0) return [lon, lat];
    const phi = lat * RAD;
    const delta = distanceM / EARTH_RADIUS_M;
    const theta = bearing * RAD;
    const latitude = Math.asin(Math.sin(phi) * Math.cos(delta) + Math.cos(phi) * Math.sin(delta) * Math.cos(theta));
    const offset = Math.atan2(Math.sin(theta) * Math.sin(delta) * Math.cos(phi),
        Math.cos(delta) - Math.sin(phi) * Math.sin(latitude));
    return [((lon + offset / RAD + 540) % 360) - 180, latitude / RAD];
}

function prepareRaster(raster, resolution) {
    if (raster == null) return null;
    const {schemaVersion, crs, datum, units, resolutionMetres, width, height, transform,
        values, mask, surfaceValues, surfaceMask, sourceCodes} = raster;
    const shape = data => Array.isArray(data) && data.length === height &&
        data.every(row => Array.isArray(row) && row.length === width);

    if (schemaVersion !== 1 || crs !== CRS || units !== "m" || !datum ||
        typeof datum !== "string" || resolutionMetres !== resolution ||
        ![width, height].every(n => Number.isInteger(n) && n >= 1 && n <= 401) ||
        !finite(transform?.x0) || !finite(transform?.y0) || transform.dx !== resolution ||
        transform.dy !== -resolution || transform.rx !== 0 || transform.ry !== 0 ||
        !shape(values) || !shape(surfaceValues) ||
        [mask, surfaceMask, sourceCodes].some(data => data != null && !shape(data)) ||
        [raster.nodata, raster.surfaceNodata].some(value => value != null && !finite(value))) {
        throw new TypeError("Invalid native terrain raster");
    }
    return raster;
}

function band(value, mask, nodata) {
    return finite(value) && value !== nodata && mask === 1
        ? {status: "valid", valueM: value}
        : {status: "void", valueM: null};
}

function sample(raster, [x, y], uncertaintyM) {
    const unavailable = status => ({status, row: null, col: null, nativeBounds: null,
        ground: {status, valueM: null}, surface: {status, valueM: null}});
    if (!raster) return unavailable("missing_crop");
    const {x0, y0, dx} = raster.transform;
    const east = x0 + raster.width * dx;
    const south = y0 - raster.height * dx;
    if (x + uncertaintyM < x0 || x - uncertaintyM >= east ||
        y + uncertaintyM <= south || y - uncertaintyM > y0) return unavailable("outside_crop");

    // PixelIsArea with west/north included and east/south excluded.
    const index = (coordinate, origin) => Math.floor((coordinate - origin) / dx);
    const col = index(x, x0);
    const row = index(y0, y);
    if (col < 0 || col >= raster.width || row < 0 || row >= raster.height ||
        index(x - uncertaintyM, x0) !== col || index(x + uncertaintyM, x0) !== col ||
        index(y0, y + uncertaintyM) !== row || index(y0, y - uncertaintyM) !== row) {
        return unavailable("position_uncertain");
    }

    const ground = band(raster.values[row][col], raster.mask ? raster.mask[row][col] : 1, raster.nodata);
    const surface = band(raster.surfaceValues[row][col], raster.surfaceMask ? raster.surfaceMask[row][col] : 1,
        raster.surfaceNodata === undefined ? raster.nodata : raster.surfaceNodata);
    const west = x0 + col * dx;
    const north = y0 - row * dx;
    return {status: ground.status === "valid" && surface.status === "valid" ? "valid" : "void",
        row, col, nativeBounds: [west, north - dx, west + dx, north], ground, surface,
        sourceCode: raster.sourceCodes?.[row][col] ?? null};
}

function observerHeight(observer, origin, convertVerifiedEllipsoidalHeight) {
    if (!finite(observer?.heightM) || !nonnegative(observer.uncertaintyM)) {
        return {status: "observer_height_unbounded"};
    }
    if (observer.datum === DATUM) {
        return {status: "valid", datum: DATUM, heightM: observer.heightM, uncertaintyM: observer.uncertaintyM};
    }
    if (observer.datum === "ellipsoidal" && convertVerifiedEllipsoidalHeight) {
        const result = convertVerifiedEllipsoidalHeight({origin: [...origin], datum: observer.datum,
            heightM: observer.heightM, uncertaintyM: observer.uncertaintyM});
        // The trusted adapter supplies the verified operation and total vertical uncertainty.
        if (result?.datum === DATUM && finite(result.heightM) && nonnegative(result.uncertaintyM) &&
            result.uncertaintyM >= observer.uncertaintyM &&
            typeof result.verification === "string" && result.verification.trim()) {
            return {status: "valid", datum: DATUM, heightM: result.heightM,
                uncertaintyM: result.uncertaintyM, verification: result.verification};
        }
    }
    return {status: "observer_datum_unverified"};
}

function angle(height, eyeHeight, distanceM) {
    const delta = distanceM / EARTH_RADIUS_M;
    const radius = EARTH_RADIUS_M + height;
    const vertical = height - eyeHeight - 2 * radius * Math.sin(delta / 2) ** 2;
    return Math.atan2(vertical, radius * Math.sin(delta)) / RAD;
}

function bounds(bandSample, uncertaintyM, observer, distanceM) {
    if (bandSample.status !== "valid" || !nonnegative(uncertaintyM) || observer.status !== "valid") return null;
    return [angle(bandSample.valueM - uncertaintyM, observer.heightM + observer.uncertaintyM, distanceM),
        angle(bandSample.valueM + uncertaintyM, observer.heightM - observer.uncertaintyM, distanceM)];
}

function sourceMetadata(raster, uncertainty) {
    if (!raster) return null;
    const {source, edition, crs, datum, units, resolutionMetres} = raster;
    return {source, edition, crs, datum, surfaceDatum: raster.surfaceDatum ?? datum, units, resolutionMetres,
        verticalUncertaintyM: {
            ground: nonnegative(uncertainty?.ground) ? uncertainty.ground : null,
            surface: nonnegative(uncertainty?.surface) ? uncertainty.surface : null,
        }};
}

/**
 * The caller qualifies retained records and supplies an offline WGS84→EPSG:3979
 * batch projector. projectedUncertaintyM bounds the native coordinate error
 * along each axis. Vertical uncertainties are independent bounds in metres.
 */
export function sampleTerrainProfile({
    origin, bearingDeg, distancesM = DEFAULT_DISTANCES, projectPoints, projectedUncertaintyM,
    hrdem, mrdem, observer, convertVerifiedEllipsoidalHeight,
    hrdemUncertaintyM, mrdemUncertaintyM,
}) {
    if (!pair(origin) || Math.abs(origin[0]) > 180 || Math.abs(origin[1]) >= 90 ||
        !finite(bearingDeg) || !nonnegative(projectedUncertaintyM) || typeof projectPoints !== "function" ||
        !Array.isArray(distancesM) || distancesM.length < 2 || distancesM.length > 4096 ||
        distancesM[0] !== 0 || !Array.from(distancesM).every((m, i) => finite(m) && m <= 10000 &&
            (i === 0 || m > distancesM[i - 1]))) {
        throw new TypeError("Invalid terrain profile selection");
    }

    const bearing = ((bearingDeg % 360) + 360) % 360;
    const positions = distancesM.map(distanceM => destination(origin, bearing, distanceM));
    const projected = projectPoints(positions.map(point => [...point]));
    if (!Array.isArray(projected) || projected.length !== positions.length || !Array.from(projected).every(pair)) {
        throw new TypeError("Invalid projected terrain positions");
    }

    const fine = prepareRaster(hrdem, 1);
    const coarse = prepareRaster(mrdem, 30);
    const eye = observerHeight(observer, origin, convertVerifiedEllipsoidalHeight);
    const unresolved = [];
    const samples = projected.map((point, i) => {
        const distanceM = distancesM[i];
        const fineCell = sample(fine, point, projectedUncertaintyM);
        // Outside or absent fine coverage can show MRDEM separately. A fine void
        // or an ambiguous position stays unresolved even if MRDEM has a value.
        const fallback = fineCell.status === "outside_crop" || fineCell.status === "missing_crop";
        const coarseCell = fallback ? sample(coarse, point, projectedUncertaintyM) : null;
        const product = fallback && coarseCell.row !== null ? "MRDEM fallback" : "HRDEM";
        const raster = product === "HRDEM" ? fine : coarse;
        const uncertainty = product === "HRDEM" ? hrdemUncertaintyM : mrdemUncertaintyM;
        const cell = product === "HRDEM" ? fineCell : coarseCell;
        const reasons = new Set();
        if (fineCell.status !== "valid") reasons.add(fineCell.status);
        if (coarseCell && coarseCell.status !== "valid") reasons.add(`mrdem_${coarseCell.status}`);
        if (raster && (raster.datum !== DATUM || (raster.surfaceDatum ?? raster.datum) !== DATUM)) {
            reasons.add("raster_datum_mismatch");
        }
        if (eye.status !== "valid") reasons.add(eye.status);
        if (cell.row !== null && (!nonnegative(uncertainty?.ground) || !nonnegative(uncertainty?.surface))) {
            reasons.add("raster_uncertainty_unbounded");
        }
        const compatible = distanceM > 0 && raster?.datum === DATUM &&
            (raster.surfaceDatum ?? raster.datum) === DATUM && eye.status === "valid";
        const angularBoundsDeg = {
            ground: compatible ? bounds(cell.ground, uncertainty?.ground, eye, distanceM) : null,
            surface: compatible ? bounds(cell.surface, uncertainty?.surface, eye, distanceM) : null,
        };
        if (reasons.size) unresolved.push({distanceM, reasons: [...reasons]});
        return {distanceM, coordinates: positions[i], product, hrdem: fineCell,
            mrdemFallback: coarseCell, angularBoundsDeg};
    });

    function sampledMaximum(bandName) {
        if (unresolved.length) return null;
        return samples.slice(1).reduce(([lower, upper], row) => {
            const [a, b] = row.angularBoundsDeg[bandName];
            return [Math.max(lower, a), Math.max(upper, b)];
        }, [-Infinity, -Infinity]);
    }

    return {
        bearingDeg: bearing, projectedUncertaintyM, observer: eye,
        sources: {hrdem: sourceMetadata(fine, hrdemUncertaintyM), mrdem: sourceMetadata(coarse, mrdemUncertaintyM)},
        samples, unresolved,
        sampledHorizonBoundsDeg: {ground: sampledMaximum("ground"), surface: sampledMaximum("surface")},
        clearance: null,
    };
}
