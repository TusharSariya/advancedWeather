const RAD = Math.PI / 180;
const EARTH_RADIUS_M = 6371008.8;
const AREA_EPSILON_M2 = 1e-6;
const PRODUCTS = new Set(["daily", "monthly", "annual"]);
const DEFAULT_SECTORS = [0, 90, 180, 270].map(bearingDeg => ({bearingDeg, halfWidthDeg: 30}));
const DEFAULT_BANDS_M = [0, 2000, 5000, 10000, Infinity];
const finite = Number.isFinite;
const cross = ([ax, ay], [bx, by]) => ax * by - ay * bx;
const dot = ([ax, ay], [bx, by]) => ax * bx + ay * by;
const subtract = ([ax, ay], [bx, by]) => [ax - bx, ay - by];
const between = ([ax, ay], [bx, by], t) => [ax + (bx - ax) * t, ay + (by - ay) * t];
const point = value => Array.isArray(value) && value.length === 2 && value.every(finite) &&
    Math.abs(value[0]) <= 180 && Math.abs(value[1]) < 90;
const text = value => typeof value === "string" && value.trim().length > 0;
const age = value => Number.isInteger(value) && value >= 0 && value < 255 ? value : null;
const numeric = value => finite(value) ? value : null;

function utc(value) {
    return typeof value === "string" &&
        /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(value)
        ? Date.parse(value) : NaN;
}

function sourceStatus(source, cutoff, now) {
    const receipt = utc(source.receiptUtc);
    const expiry = utc(source.expiresUtc);
    const release = source.releaseUtc === null ? null : utc(source.releaseUtc);
    if (![source.edition, source.assetId].every(text) ||
        !/^\d{4}-\d\d-\d\d$/.test(source.date) ||
        !finite(Date.parse(source.date)) || new Date(source.date).toISOString().slice(0, 10) !== source.date ||
        !finite(receipt) || !finite(expiry) || expiry <= receipt ||
        (release !== null && (!finite(release) || release > receipt)) ||
        !Array.isArray(source.cells)) throw new TypeError("Invalid lighting source metadata");
    if (expiry <= now) return "expired";
    if (receipt > cutoff || (release !== null && release > cutoff)) return "after_cutoff";
    return "available";
}

// Local spherical Lambert azimuthal equal-area. Straight edges between projected
// native vertices approximate the curved edges of a reprojected cell.
function equalAreaProjector([lon, lat]) {
    const phi = lat * RAD;
    return ([longitude, latitude]) => {
        const delta = (longitude - lon) * RAD;
        const other = latitude * RAD;
        const scale = EARTH_RADIUS_M * Math.sqrt(2 /
            (1 + Math.sin(phi) * Math.sin(other) + Math.cos(phi) * Math.cos(other) * Math.cos(delta)));
        return [scale * Math.cos(other) * Math.sin(delta),
            scale * (Math.cos(phi) * Math.sin(other) - Math.sin(phi) * Math.cos(other) * Math.cos(delta))];
    };
}

function signedArea(polygon) {
    return polygon.reduce((sum, p, i) => sum + cross(p, polygon[(i + 1) % polygon.length]), 0) / 2;
}

function footprint(vertices, project) {
    if (!Array.isArray(vertices) || vertices.length < 3 || !vertices.every(point)) {
        throw new TypeError("Invalid lighting footprint");
    }
    const polygon = vertices.map(project);
    const area = signedArea(polygon);
    if (!finite(area) || Math.abs(area) <= AREA_EPSILON_M2 ||
        polygon.some(p => dot(p, p) > 100000 ** 2)) throw new TypeError("Invalid local lighting footprint");
    if (area < 0) polygon.reverse();
    if (polygon.some((p, i) => {
        const q = polygon[(i + 1) % polygon.length];
        return polygon.some(r => cross(subtract(q, p), subtract(r, p)) < -AREA_EPSILON_M2);
    })) throw new TypeError("Lighting footprints must be convex");
    return polygon;
}

function clipHalfPlane(polygon, signedDistance) {
    const result = [];
    for (let i = 0; i < polygon.length; i++) {
        const a = polygon[i];
        const b = polygon[(i + 1) % polygon.length];
        const da = signedDistance(a);
        const db = signedDistance(b);
        if (da >= 0) result.push(a);
        if ((da < 0 && db > 0) || (da > 0 && db < 0)) result.push(between(a, b, da / (da - db)));
    }
    return result;
}

const ray = degrees => [Math.sin(degrees * RAD), Math.cos(degrees * RAD)];

function clipSector(polygon, {bearingDeg, halfWidthDeg}) {
    const start = ray(bearingDeg - halfWidthDeg);
    const end = ray(bearingDeg + halfWidthDeg);
    return clipHalfPlane(clipHalfPlane(polygon, p => cross(p, start)), p => cross(end, p));
}

function diskArea(polygon, radius) {
    if (!radius || polygon.length < 3) return 0;
    if (radius === Infinity) return signedArea(polygon);
    const radius2 = radius ** 2;
    let twiceArea = 0;
    for (let i = 0; i < polygon.length; i++) {
        const a = polygon[i];
        const b = polygon[(i + 1) % polygon.length];
        const edge = subtract(b, a);
        const length2 = dot(edge, edge);
        if (!length2) continue;
        // Split the edge at disk crossings. Inside contributes a triangle;
        // outside contributes the corresponding circular arc sector.
        const closest = -dot(a, edge) / length2;
        const nearest = between(a, b, closest);
        const span2 = (radius2 - dot(nearest, nearest)) / length2;
        const cuts = [0, 1];
        if (span2 > 0) {
            const span = Math.sqrt(span2);
            cuts.splice(1, 0, ...[closest - span, closest + span].filter(t => t > 0 && t < 1));
        }
        for (let j = 1; j < cuts.length; j++) {
            const p = between(a, b, cuts[j - 1]);
            const q = between(a, b, cuts[j]);
            const midpoint = between(p, q, 0.5);
            twiceArea += dot(midpoint, midpoint) <= radius2
                ? cross(p, q) : radius2 * Math.atan2(cross(p, q), dot(p, q));
        }
    }
    return Math.max(0, twiceArea / 2);
}

function box(polygon) {
    const xs = polygon.map(p => p[0]);
    const ys = polygon.map(p => p[1]);
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

function covers(outer, inner, [west, south, east, north]) {
    return inner.every(p => p[0] >= west && p[0] <= east && p[1] >= south && p[1] <= north &&
        outer.every((q, i) => cross(subtract(outer[(i + 1) % outer.length], q), subtract(p, q)) >= -AREA_EPSILON_M2));
}

function snowPair(product, other, candidates, polygon) {
    if (product.kind !== "daily") return {status: "unknown", reason: "composite_window"};
    if (!other) return {status: "unknown", reason: "missing_snow_record"};
    if (product.date !== other.date) return {status: "unknown", reason: "unmatched_date"};
    const matches = candidates.filter(candidate => covers(candidate.polygon, polygon, candidate.bounds));
    if (matches.length !== 1) return {status: "unknown", reason: "incompatible_footprint"};
    const {id, ndsi, quality, flags, classCode, snow} = matches[0].cell;
    const evidence = {id, ndsi: numeric(ndsi), quality: numeric(quality),
        flags: numeric(flags), classCode: numeric(classCode)};
    // Strict contextual match. Surface classification and uncertain algorithm
    // conditions are withheld rather than filling the Black Marble snow flag.
    if (![0, 1].includes(quality) || flags !== 0 || classCode != null ||
        !finite(ndsi) || ndsi < 0 || ndsi > 100 ||
        (snow !== true && snow !== false) || (snow === false && ndsi !== 0) ||
        (snow === true && ndsi === 0)) return {...evidence, status: "unknown", reason: "snow_quality"};
    return {...evidence, status: snow ? "snow" : "snow_free"};
}

function inspectCell(product, cell, matchedSnow) {
    const {radiance, usable, quality, cloudMask, snowFlag, retrievalAgeDays, gapFilledRadiance,
        coverage, observations, reason} = cell;
    const sample = {id: cell.id, radiance: numeric(radiance), nativeMaskUsable: usable === true,
        maskReason: reason ?? null, retrievalAgeDays: null, gapFilledRadiance: null,
        quality: null, cloudMask: null, snowFlag: null, coverage: numeric(coverage),
        observations: numeric(observations), matchedSnow};
    let eligible = usable === true && finite(radiance);
    if (product.kind === "daily") {
        Object.assign(sample, {retrievalAgeDays: age(retrievalAgeDays), gapFilledRadiance: numeric(gapFilledRadiance),
            quality: numeric(quality), cloudMask: numeric(cloudMask), snowFlag: numeric(snowFlag)});
        eligible = eligible && quality === 0 && snowFlag === 0 && sample.retrievalAgeDays !== null &&
            Number.isInteger(cloudMask) &&
            cloudMask >= 0 && cloudMask < 65535 && ((cloudMask >> 6) & 3) === 0 &&
            matchedSnow.status !== "snow";
    } else {
        eligible = eligible && finite(coverage) && coverage > 0;
    }
    return {...sample, eligible};
}

function addArea(bin, cell, area) {
    bin.footprintAreaM2 += area;
    if (!cell.eligible) return;
    bin.eligibleAreaM2 += area;
    bin.weighted += area * cell.radiance;
    if (cell.matchedSnow.status === "snow_free") {
        bin.corroboratedSnowFreeAreaM2 += area;
        bin.corroboratedWeighted += area * cell.radiance;
    }
    if (cell.retrievalAgeDays !== null) {
        bin.ageMinDays = Math.min(bin.ageMinDays ?? Infinity, cell.retrievalAgeDays);
        bin.ageMaxDays = Math.max(bin.ageMaxDays ?? -Infinity, cell.retrievalAgeDays);
    }
}

function summarizeProduct(product, selections, project, other, candidates, cutoff, now) {
    if (!PRODUCTS.has(product.kind) || !text(product.units)) throw new TypeError("Invalid radiance product");
    const {kind, edition, assetId, date, units, receiptUtc, releaseUtc, expiresUtc} = product;
    const status = sourceStatus(product, cutoff, now);
    const metadata = {kind, edition, assetId, date, units, receiptUtc, releaseUtc, expiresUtc, status};
    if (status !== "available") return {...metadata, sectors: [], cells: []};

    const sectors = selections.map(({bearingDeg, halfWidthDeg, bands}) => ({
        bearingDeg, halfWidthDeg,
        bands: bands.map(({innerM, outerM, projectedInner, projectedOuter}) => ({
            innerM, outerM, projectedInner, projectedOuter,
            footprintAreaM2: 0, eligibleAreaM2: 0, weighted: 0,
            corroboratedSnowFreeAreaM2: 0, corroboratedWeighted: 0, ageMinDays: null, ageMaxDays: null,
        })),
    }));
    const seen = new Set();
    const cells = product.cells.map(cell => {
        if (!text(cell.id) || seen.has(cell.id)) throw new TypeError("Duplicate or missing lighting cell ID");
        seen.add(cell.id);
        const polygon = footprint(cell.footprint, project);
        const sample = inspectCell(product, cell, snowPair(product, other, candidates, polygon));
        for (const sector of sectors) {
            const clipped = clipSector(polygon, sector);
            for (const bin of sector.bands) {
                const area = diskArea(clipped, bin.projectedOuter) - diskArea(clipped, bin.projectedInner);
                if (area > AREA_EPSILON_M2) addArea(bin, sample, area);
            }
        }
        return sample;
    });

    for (const sector of sectors) {
        sector.bands = sector.bands.map(({weighted, corroboratedWeighted, projectedInner, projectedOuter, ...bin}) => {
            const {footprintAreaM2, eligibleAreaM2, corroboratedSnowFreeAreaM2} = bin;
            const requested = projectedOuter === Infinity ? null
                : sector.halfWidthDeg * RAD * (projectedOuter ** 2 - projectedInner ** 2);
            return {...bin, meanRadiance: eligibleAreaM2 > 0 ? weighted / eligibleAreaM2 : null,
                coverage: footprintAreaM2 > 0 ? eligibleAreaM2 / footprintAreaM2 : null,
                missingAreaM2: footprintAreaM2 - eligibleAreaM2,
                unrepresentedAreaM2: requested === null ? null : Math.max(0, requested - footprintAreaM2),
                corroboratedSnowFreeMeanRadiance: corroboratedSnowFreeAreaM2 > 0
                    ? corroboratedWeighted / corroboratedSnowFreeAreaM2 : null};
        });
    }
    return {...metadata, sectors, cells};
}

/**
 * Summarize already qualified, nonoverlapping native grid cells using their
 * convex WGS84 footprint vertices. Supply one crop per product/edition/window,
 * including masked cells. Origins are exact nominal pins in memory.
 */
export function sampleLightingSectors({
    origin, products, snow, decisionCutoffUtc, now = Date.now(),
    sectors = DEFAULT_SECTORS, distanceBandsM = DEFAULT_BANDS_M,
}) {
    const cutoff = utc(decisionCutoffUtc);
    if (!point(origin) || !Array.isArray(products) || !finite(now) || !finite(cutoff) || cutoff > now ||
        !Array.isArray(sectors) || !sectors.length ||
        !sectors.every(s => finite(s?.bearingDeg) && s.halfWidthDeg > 0 &&
            finite(s.halfWidthDeg) && s.halfWidthDeg <= 90) ||
        !Array.isArray(distanceBandsM) || distanceBandsM.length < 2 || distanceBandsM[0] !== 0 ||
        !distanceBandsM.slice(1).every((d, i) => d > distanceBandsM[i] &&
            (finite(d) && d <= 100000 || d === Infinity && i === distanceBandsM.length - 2))) {
        throw new TypeError("Invalid lighting selection");
    }
    const project = equalAreaProjector(origin);
    const projectedRadius = m => m === Infinity ? m : 2 * EARTH_RADIUS_M * Math.sin(m / (2 * EARTH_RADIUS_M));
    const bands = distanceBandsM.slice(1).map((outer, i) => ({
        innerM: distanceBandsM[i], outerM: outer === Infinity ? null : outer,
        projectedInner: projectedRadius(distanceBandsM[i]), projectedOuter: projectedRadius(outer),
    }));
    const selections = sectors.map(({bearingDeg, halfWidthDeg}) => ({
        bearingDeg: ((bearingDeg % 360) + 360) % 360, halfWidthDeg, bands,
    }));
    const snowStatus = snow ? sourceStatus(snow, cutoff, now) : "unavailable";
    const availableSnow = snowStatus === "available" ? snow : null;
    const matchingDate = availableSnow && products.some(p => p.kind === "daily" && p.date === availableSnow.date);
    const candidates = matchingDate ? snow.cells.map(cell => {
        const polygon = footprint(cell.footprint, project);
        return {cell, polygon, bounds: box(polygon)};
    }) : [];
    return {
        snow: snow ? {status: snowStatus, edition: snow.edition, assetId: snow.assetId, date: snow.date} : null,
        products: products.map(p => summarizeProduct(p, selections, project, availableSnow, candidates, cutoff, now)),
    };
}
