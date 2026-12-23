import {createPointEvidenceLookup} from "./point_evidence.mjs";
import {sampleTerrainProfile} from "./terrain_samples.mjs";
import {sampleSatellitePixel} from "./satellite_samples.mjs";
import {sampleLightingSectors} from "./lighting_samples.mjs";

const sources = [
    ["hrdem", "HRDEM"], ["mrdem", "MRDEM"],
    ["c13", "GOES C13"], ["acm", "GOES cloud mask"], ["ht", "GOES cloud top"],
    ["daily", "Black Marble daily"], ["monthly", "VIIRS monthly"], ["annual", "VIIRS annual"],
    ["snow", "MODIS snow"],
];
const snapshot = "avalon-point-replay";
const base = "/avalon/point-evidence";
const localTime = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/St_Johns", year: "numeric", month: "short", day: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit", timeZoneName: "short",
});
const formatInstant = utc => utc ? localTime.format(new Date(utc)) : "unknown";
const unavailable = reason => ({status: "unavailable", reason});
const descriptions = {
    after_cutoff: "Source receipt is after the cutoff",
    expired: "Retained source expired",
    missing_footprint: "No retained source",
    outside_coverage: "Outside retained coverage",
    uncertain_footprint: "Position overlaps a coverage edge",
    outside_crop: "Outside the native crop",
    outside_retained_sample: "Outside the retained sample",
    position_uncertain: "Position crosses a native pixel edge",
    outside_scan: "Requested time is outside the scan",
    time_mismatch: "Requested time is outside the source interval",
    unavailable: "Unavailable",
};

function isUtc(value) {
    const match = /^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,3}))?Z$/.exec(value);
    if (!match || !Number.isFinite(Date.parse(value))) return false;
    const canonical = match[1] + "." + (match[2] ?? "").padEnd(3, "0") + "Z";
    return new Date(value).toISOString() === canonical;
}

function reasonText(reason) {
    return descriptions[reason] ?? (reason ?? "unavailable").replaceAll("_", " ");
}

// EPSG:3979 NAD83(CSRS) Lambert conformal conic on GRS 1980, using the
// nominal WGS84-to-NAD83(CSRS) operation used by the retained terrain replay.
const rad = Math.PI / 180;
const major = 6378137;
const flattening = 1 / 298.257222101;
const eccentricity = Math.sqrt(2 * flattening - flattening ** 2);
const m = phi => Math.cos(phi) / Math.sqrt(1 - (eccentricity * Math.sin(phi)) ** 2);
function t(phi) {
    const eSin = eccentricity * Math.sin(phi);
    return Math.tan(Math.PI / 4 - phi / 2) / ((1 - eSin) / (1 + eSin)) ** (eccentricity / 2);
}
const parallels = [49 * rad, 77 * rad];
const cone = Math.log(m(parallels[0]) / m(parallels[1])) /
    Math.log(t(parallels[0]) / t(parallels[1]));
const scale = major * m(parallels[0]) / (cone * t(parallels[0]) ** cone);
const northOrigin = scale * t(49 * rad) ** cone;

function toNad83Csrs(lon, lat) {
    const wgsFlattening = 1 / 298.257223563;
    const wgsE2 = 2 * wgsFlattening - wgsFlattening ** 2;
    const sinLat = Math.sin(lat);
    const primeVertical = major / Math.sqrt(1 - wgsE2 * sinLat ** 2);
    // Inverse of NAD83(CSRS) to WGS 84 (2), coordinate-frame convention.
    // The transpose here differs from an exact matrix inverse by sub-micrometres.
    const arcsec = rad / 3600;
    const [rx, ry, rz] = [-0.0257899075194932, -0.0096500989602704, -0.0116599432323421]
        .map(value => value * arcsec);
    const x = primeVertical * Math.cos(lat) * Math.cos(lon) + 0.991;
    const y = primeVertical * Math.cos(lat) * Math.sin(lon) - 1.9072;
    const z = primeVertical * (1 - wgsE2) * sinLat - 0.5129;
    const east = x - rz * y + ry * z;
    const north = y + rz * x - rx * z;
    const up = z - ry * x + rx * y;
    const distance = Math.hypot(east, north);
    const e2 = eccentricity ** 2;
    let latitude = Math.atan2(up, distance * (1 - e2));
    for (let i = 0; i < 4; i++) {
        const sin = Math.sin(latitude);
        const radius = major / Math.sqrt(1 - e2 * sin ** 2);
        latitude = Math.atan2(up + radius * e2 * sin, distance);
    }
    return [Math.atan2(north, east), latitude];
}

export function projectTerrain(points) {
    return points.map(([lon, lat]) => {
        const [longitude, latitude] = toNad83Csrs(lon * rad, lat * rad);
        const radius = scale * t(latitude) ** cone;
        const angle = cone * (longitude + 95 * rad);
        return [radius * Math.sin(angle), northOrigin - radius * Math.cos(angle)];
    });
}

function terrain(record, input) {
    const {raster, rowOffset, colOffset} = record.payload;
    const kind = record.product;
    const result = sampleTerrainProfile({
        origin: input.coordinates, bearingDeg: input.bearingDeg, distancesM: [0, 1],
        projectPoints: projectTerrain, projectedUncertaintyM: input.accuracyM,
        [kind]: raster,
    });
    const sample = result.samples[0];
    const pixel = kind === "hrdem" ? sample.hrdem : sample.mrdemFallback;
    if (pixel?.row == null) return unavailable(pixel?.status ?? "outside_crop");
    return {status: pixel.status, sources: result.sources[kind],
        pixel: {...pixel, row: pixel.row + rowOffset, col: pixel.col + colOffset}};
}

function lighting(record, snow, input, now) {
    const result = sampleLightingSectors({
        origin: input.coordinates, products: [record.payload], snow: snow?.payload,
        sectors: [{bearingDeg: input.bearingDeg, halfWidthDeg: 45}],
        distanceBandsM: [0, 2000], decisionCutoffUtc: input.decisionCutoffUtc, now,
    });
    const [product] = result.products;
    if (product.status !== "available") return unavailable(product.status);
    const [sector] = product.sectors;
    const [band] = sector.bands;
    return {status: "value", lightingProduct: product, band, snow: result.snow,
        pairReasons: [...new Set(product.cells.map(cell => cell.matchedSnow.reason).filter(Boolean))]};
}

function interpret(record, snow, input, now) {
    if (record.product === "hrdem" || record.product === "mrdem") return terrain(record, input);
    if (["c13", "acm", "ht"].includes(record.product)) {
        const {scene, sidecar} = record.payload;
        return sampleSatellitePixel(scene, sidecar, {...input, evaluatedAtUtc: new Date(now).toISOString()});
    }
    return lighting(record, snow, input, now);
}

/**
 * Only a fixed manifest and bounded tile IDs cross the loopback API.
 * Coordinates, uncertainty, bearing and clocks stay in this controller.
 */
export function createPointInspector({manifest, readTile, now = Date.now, render}) {
    const lookup = createPointEvidenceLookup({manifest, readTile, now});
    let generation = 0;

    async function update(input) {
        const id = ++generation;
        if (!input) {
            lookup.setSelection(null);
            render({state: "idle"});
            return;
        }
        lookup.setSelection({...input, snapshot});
        render({state: "loading", input});
        const results = await Promise.all(sources.map(([product]) => lookup.lookup(product, "retained")));
        if (generation !== id) return;
        // Also recheck expiry after all reads complete.
        const eligible = results.map((result, index) =>
            result.record ? lookup.current(sources[index][0], "retained") : result);
        const snow = eligible.at(-1).record;
        const rows = eligible.slice(0, -1).map(({record, status}, index) => {
            const [product, label] = sources[index];
            if (!record) return {product, label, ...unavailable(status)};
            try {
                const result = interpret(record, snow, input, now());
                return {...result, product, label, record: result.status === "unavailable" ? undefined : record};
            } catch {
                return {product, label, ...unavailable("invalid_native_payload")};
            }
        });
        const fine = rows[0];
        const coarse = rows[1];
        if (fine.status !== "unavailable" || !["outside_coverage", "missing_footprint", "outside_crop"].includes(fine.reason)) {
            coarse.pixel = null;
            coarse.status = "unavailable";
            coarse.reason = "coarse_context_withheld";
        }
        render({state: "ready", input, rows});
    }
    return {update};
}

function text(node, tag, value) {
    const child = node.ownerDocument.createElement(tag);
    child.textContent = value;
    node.append(child);
    return child;
}

function valueAt(value, units, places = 3) {
    return Number.isFinite(value) ? value.toFixed(places) + " " + units : "unavailable";
}

function renderRow(list, row) {
    if (row.reason === "coarse_context_withheld") return;
    text(list, "dt", row.label);
    const item = text(list, "dd", "");
    item.dataset.evidenceProduct = row.product;
    if (row.status === "unavailable") {
        text(item, "p", reasonText(row.reason));
        return;
    }
    const asset = row.record;
    if (row.pixel) {
        const {ground, surface, row: r, col: c, nativeBounds, sourceCode} = row.pixel;
        const {resolutionMetres, units, datum, surfaceDatum} = row.sources;
        text(item, "p", `Ground ${valueAt(ground.valueM, units)} (${ground.status}, ${datum}) · Surface ${valueAt(surface.valueM, units)} (${surface.status}, ${surfaceDatum})`);
        text(item, "p", `Static context · ${resolutionMetres} m · Native row ${r}, column ${c} · ${row.sources.crs} · bounds ${nativeBounds.join(", ")}`);
        text(item, "p", `Source code ${sourceCode ?? "unknown"} · Vertical uncertainty unknown · Received ${formatInstant(asset.timing.receiptUtc)}`);
    } else if (row.footprint) {
        const {row: r, col: c, boundsRadians, scanAnglesRadians} = row.footprint;
        const {dqf, rawDqf, category, reason} = row.mask;
        const {acquisitionUtc, createdUtc, receiptUtc} = row.timing;
        const value = category ? `${category} (class ${row.value})` : valueAt(row.value, row.units);
        text(item, "p", `${value} · DQF ${rawDqf ?? "unknown"} (${reasonText(dqf)})${reason ? " · " + reasonText(reason) : ""}`);
        text(item, "p", `Apparent native row ${r}, column ${c} · x ${boundsRadians.x.join(" to ")} radians · y ${boundsRadians.y.join(" to ")} radians`);
        text(item, "p", `Dated scan ${acquisitionUtc.map(formatInstant).join(" to ")} · Created ${formatInstant(createdUtc)} · Received ${formatInstant(receiptUtc)}`);
        text(item, "p", `Parallax uncertainty, first release and pixel acquisition time unknown · Native centre ${scanAnglesRadians.map(v => v.toFixed(8)).join(", ")} radians`);
    } else {
        const {lightingProduct: product, band, snow, pairReasons} = row;
        text(item, "p", `${valueAt(band.meanRadiance, product.units)} · ${product.date} UTC product date · ${product.edition}`);
        text(item, "p", `Eligible ${Math.round(band.eligibleAreaM2)} m² of ${Math.round(band.footprintAreaM2)} m² represented · ${Math.round(band.missingAreaM2)} m² masked or excluded · ${Math.round(band.unrepresentedAreaM2)} m² outside the retained crop`);
        text(item, "p", `Received ${formatInstant(product.receiptUtc)} · Release ${formatInstant(product.releaseUtc)} · Radiance uncertainty unknown`);
        if (product.kind === "daily") {
            text(item, "p", `Eligible retrieval age ${band.ageMinDays ?? "unknown"} to ${band.ageMaxDays ?? "unknown"} days`);
            const pair = band.corroboratedSnowFreeMeanRadiance === null
                ? "No qualified snow pair" : "Snow-free corroborated mean " + valueAt(band.corroboratedSnowFreeMeanRadiance, product.units);
            text(item, "p", [pair, snow?.date ? `MODIS ${snow.date} UTC` : "MODIS unavailable",
                ...pairReasons.map(reasonText)].join(" · "));
        }
    }
    text(item, "p", `${asset.provenance.assetId} · ${asset.rights.attribution} · ${asset.rights.license}`);
}

function renderPanel(root, {state, input, rows}) {
    const status = root.querySelector("[data-evidence-status]");
    const list = root.querySelector("dl");
    list.replaceChildren();
    if (state !== "ready") {
        status.textContent = state === "loading" ? `Loading evidence for ${input.label}…` : "";
        return;
    }
    status.textContent = `${input.label} · Scan time ${formatInstant(input.requestedUtc)} · Decision cutoff ${formatInstant(input.decisionCutoffUtc)} · Lighting sector ${input.bearingDeg}° ±45°, 0–2 km`;
    rows.forEach(row => renderRow(list, row));
}

async function request(url, signal) {
    const reply = await fetch(url, {signal, cache: "no-store", redirect: "error", mode: "same-origin"});
    if (!reply.ok) throw new Error("Local point evidence unavailable");
    return reply;
}

// The owning page supplies the same in-memory selection used by the map.
export function mountPointInspector(root, {getSelection, openButton}) {
    let controller;
    let manifestRequest;
    let revision = 0;
    let dirty = false;
    const form = root.querySelector("form");
    const status = root.querySelector("[data-evidence-status]");

    function update() {
        if (!root.open || !controller || dirty) return;
        const selection = getSelection();
        const data = new FormData(form);
        const requestedUtc = String(data.get("requested")).trim();
        const decisionCutoffUtc = String(data.get("cutoff")).trim();
        const bearingDeg = Number(data.get("bearing"));
        if (![requestedUtc, decisionCutoffUtc].every(isUtc) ||
            Date.parse(decisionCutoffUtc) > Date.now() || !Number.isFinite(bearingDeg) || bearingDeg < 0 || bearingDeg >= 360) {
            controller.update(null);
            status.textContent = "Enter valid UTC clocks and a bearing from 0 to less than 360 degrees.";
            return;
        }
        controller.update({coordinates: selection.coordinates,
            accuracyM: selection.accuracyM ?? 0, label: selection.label,
            bearingDeg, requestedUtc, decisionCutoffUtc});
    }

    async function refresh() {
        const expected = ++revision;
        if (!controller) {
            manifestRequest ??= request(base + "/manifest").then(reply => reply.json()).then(manifest => {
                controller = createPointInspector({manifest,
                    readTile: async (id, signal) =>
                        new Uint8Array(await (await request(base + "/tile/" + id, signal)).arrayBuffer()),
                    render: state => renderPanel(root, state),
                });
            }).catch(error => {
                manifestRequest = null;
                throw error;
            });
            try {
                await manifestRequest;
            } catch {
                if (root.open && expected === revision) status.textContent = "Local point evidence unavailable.";
                return;
            }
        }
        if (root.open && expected === revision) update();
    }

    openButton.addEventListener("click", event => {
        event.preventDefault();
        const menu = openButton.closest("details");
        if (menu) menu.open = false;
        root.showModal();
        if (dirty) {
            status.textContent = "Apply the clocks and bearing to refresh evidence.";
        } else {
            status.textContent = "Loading local evidence…";
            refresh();
        }
    });
    root.querySelector("[data-evidence-close]").addEventListener("click", () => root.close());
    form.addEventListener("submit", event => {
        event.preventDefault();
        dirty = false;
        status.textContent = "Loading local evidence…";
        refresh();
    });
    form.addEventListener("input", () => {
        dirty = true;
        ++revision;
        controller?.update(null);
        status.textContent = "Apply the clocks and bearing to refresh evidence.";
    });
    root.addEventListener("close", () => {
        if (root.open) return;
        ++revision;
        controller?.update(null);
        const focusTarget = openButton.closest("details")?.querySelector("summary") ?? openButton;
        focusTarget.focus({preventScroll: true});
    });
    root.ownerDocument.addEventListener("avalon:selectionchange", () => {
        if (root.open && !dirty) refresh();
    });
}
