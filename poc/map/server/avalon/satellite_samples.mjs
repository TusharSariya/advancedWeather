const products = {
    "ABI-L2-CMIPF": {
        version: "v01r00", field: "CMI", units: "K", fill: -1, qualityFill: -1,
        meanings: "good_pixel_qf conditionally_usable_pixel_qf out_of_range_pixel_qf no_value_pixel_qf focal_plane_temperature_threshold_exceeded_qf",
    },
    "ABI-L2-ACMF": {
        version: "v02r01", field: "ACM", units: null, fill: 255, qualityFill: 255,
        meanings: "good_quality_qf bad_quality_qf space_qf spare spare spare degraded_quality_qf",
    },
    "ABI-L2-ACHAF": {
        version: "v02r00", field: "HT", units: "m", fill: 65535, qualityFill: 255,
        meanings: "good_quality_qf marginal_quality_qf retrieval_attempted_qf bad_quality_qf opaque_retrieval_qf",
    },
};
const cloudMask = ["clear", "probably_clear", "probably_cloudy", "cloudy"];
const unavailable = reason => ({status: "unavailable", reason});
const radians = Math.PI / 180;

// Keep the native receipt's microseconds when comparing with a decision cutoff.
function utc(value) {
    if (typeof value !== "string") return null;
    const match = /^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,6}))?(?:Z|\+00:00)$/.exec(value);
    if (!match) return null;
    const seconds = match[1] + ".000Z";
    const millis = Date.parse(seconds);
    if (!Number.isFinite(millis) || new Date(millis).toISOString() !== seconds) return null;
    return match[1] + "." + (match[2] ?? "").padEnd(6, "0") + "Z";
}

function sameCodes(values, meanings) {
    return Array.isArray(values) && values.length === meanings.length &&
        values.every((value, index) => value === index);
}

function project([lon, lat], {a, b, H, origin}) {
    const latitude = lat * radians;
    const delta = (lon - origin) * radians;
    const sinLat = Math.sin(latitude);
    const ratio = (b / a) ** 2;
    const normal = a / Math.sqrt(1 - (1 - ratio) * sinLat ** 2);
    const X = normal * Math.cos(latitude) * Math.cos(delta);
    const Y = normal * Math.cos(latitude) * Math.sin(delta);
    const Z = normal * ratio * sinLat;
    // A negative dot product with the surface normal puts the point beyond the limb.
    if ((H - X) * X - Y ** 2 - (Z * a / b) ** 2 < 0) return null;
    return [Math.atan2(Y, Math.hypot(H - X, Z)), Math.atan2(Z, H - X)];
}

function unproject(x, y, {a, b, H, origin}) {
    if (Math.abs(x) >= Math.PI / 2 || Math.abs(y) >= Math.PI / 2) return null;
    const cosX = Math.cos(x);
    const cosY = Math.cos(y);
    const ratio = (a / b) ** 2;
    const A = Math.sin(x) ** 2 + cosX ** 2 * (cosY ** 2 + ratio * Math.sin(y) ** 2);
    const B = -2 * H * cosX * cosY;
    const discriminant = B ** 2 - 4 * A * (H ** 2 - a ** 2);
    if (discriminant < 0) return null;
    const distance = (-B - Math.sqrt(discriminant)) / (2 * A);
    const X = H - distance * cosX * cosY;
    const Y = distance * Math.sin(x);
    const Z = distance * cosX * Math.sin(y);
    const lon = origin + Math.atan2(Y, X) / radians;
    return [((lon + 540) % 360) - 180, Math.atan2(ratio * Z, Math.hypot(X, Y)) / radians];
}

function projection(raw) {
    const {semi_major_axis: a, semi_minor_axis: b, perspective_point_height: height,
        longitude_of_projection_origin: origin, sweep_angle_axis: sweep} = raw ?? {};
    if (![a, b, height, origin].every(Number.isFinite) || a < b || b <= 0 ||
        height <= 0 || Math.abs(origin) > 180 || sweep !== "x") return null;
    return {a, b, H: a + height, origin};
}

function validPair(pair, check) {
    return Array.isArray(pair) && pair.length === 2 && pair.every(check);
}

/**
 * Read one retained #466 grid. The caller supplies verified native metadata for
 * the same object through the sidecar and an explicit cache evaluation time.
 * Coordinates and returned footprint vertices use longitude, latitude order.
 */
export function sampleSatellitePixel(scene, sidecar, request) {
    const {coordinates, requestedUtc, decisionCutoffUtc, evaluatedAtUtc} = request ?? {};
    if (!validPair(coordinates, Number.isFinite) || Math.abs(coordinates[0]) > 180 ||
        Math.abs(coordinates[1]) > 90) return unavailable("invalid_point");
    const product = scene?.source?.match?.(/\/(ABI-L2-(?:CMIPF|ACMF|ACHAF))\//)?.[1];
    const spec = products[product];
    if (!spec || !sidecar || sidecar.sha256 !== scene.sha256 || !/^[0-9a-f]{64}$/.test(scene.sha256) ||
        scene.field !== spec.field || scene.units !== spec.units || scene.metadata?.platform_ID !== "G19" ||
        scene.metadata?.scene_id !== "Full Disk" || (product === "ABI-L2-CMIPF" && !scene.source.includes("-M6C13_"))) {
        return unavailable("unsupported_product");
    }
    const meanings = spec.meanings.split(" ");
    if (sidecar.productVersion !== spec.version || scene.quality?.flag_meanings !== spec.meanings ||
        scene.quality?._FillValue !== spec.qualityFill || !sameCodes(scene.quality.flag_values, meanings) ||
        scene.flags?._FillValue !== spec.fill || (spec.field === "ACM" &&
            (scene.flags.flag_meanings !== cloudMask.join(" ") || !sameCodes(scene.flags.flag_values, cloudMask)))) {
        return unavailable("unsupported_flags");
    }

    const {time_coverage_start: start, time_coverage_end: end, date_created: created} = scene.metadata;
    const acquisition = [utc(start), utc(end)];
    const creation = utc(created);
    const receipt = utc(scene.receipt);
    const expiry = utc(sidecar.expiryUtc);
    const requested = utc(requestedUtc);
    const cutoff = utc(decisionCutoffUtc);
    const evaluated = utc(evaluatedAtUtc);
    if (![...acquisition, creation, receipt, expiry, requested, cutoff, evaluated].every(Boolean) ||
        acquisition[0] >= acquisition[1] || acquisition[1] > creation || creation > receipt ||
        receipt >= expiry || cutoff > evaluated) return unavailable("invalid_timing");
    if (receipt > cutoff) return unavailable("after_cutoff");
    if (expiry <= evaluated) return unavailable("expired");
    if (requested < acquisition[0] || requested > acquisition[1]) return unavailable("outside_scan");

    const fileProjection = projection(scene.projection);
    const {spacing_radians: spacing, shape, grid_5x5: grid} = scene;
    const origin = sidecar.axisOriginRadians;
    if (!fileProjection || !validPair(origin, Number.isFinite) ||
        !validPair(spacing, value => Number.isFinite(value) && value !== 0) ||
        !validPair(shape, value => Number.isSafeInteger(value) && value > 0)) {
        return unavailable("invalid_grid");
    }
    const angles = project(coordinates, fileProjection);
    if (!angles) return unavailable("off_disk");
    const [col, row] = angles.map((angle, axis) => Math.floor((angle - origin[axis]) / spacing[axis] + 0.5));
    if (col < 0 || col >= shape[1] || row < 0 || row >= shape[0]) return unavailable("outside_native_grid");
    const pixels = Array.isArray(grid) ? grid.flat().filter(pixel => pixel?.row === row && pixel?.col === col) : [];
    if (pixels.length !== 1) return unavailable("outside_retained_sample");
    const [pixel] = pixels;

    const x = origin[0] + col * spacing[0];
    const y = origin[1] + row * spacing[1];
    const center = unproject(x, y, fileProjection);
    if (!center || !validPair(pixel.lat_lon, Number.isFinite) ||
        Math.abs(center[0] - pixel.lat_lon[1]) > 1e-6 || Math.abs(center[1] - pixel.lat_lon[0]) > 1e-6) {
        return unavailable("invalid_grid");
    }
    const halfX = Math.abs(spacing[0]) / 2;
    const halfY = Math.abs(spacing[1]) / 2;
    const bounds = {x: [x - halfX, x + halfX], y: [y - halfY, y + halfY]};
    const corners = [[-halfX, -halfY], [halfX, -halfY], [halfX, halfY], [-halfX, halfY]]
        .map(([dx, dy]) => unproject(x + dx, y + dy, fileProjection));
    if (corners.includes(null)) return unavailable("unresolved_footprint");

    const dqf = Number.isInteger(pixel.dqf) ? meanings[pixel.dqf] : undefined;
    const category = spec.field === "ACM" && Number.isInteger(pixel.value) ? cloudMask[pixel.value] : null;
    const hasValue = Number.isFinite(pixel.value) &&
        (spec.field === "ACM" ? Boolean(category) : spec.field === "CMI" ? pixel.value > 0 : true);
    const usable = pixel.dqf === 0 && hasValue;
    return {
        status: usable ? "value" : "masked",
        product, version: spec.version, field: scene.field, source: scene.source, sha256: scene.sha256,
        attribution: "NOAA GOES-R ABI",
        value: usable ? pixel.value : null, units: scene.units,
        mask: {usable, rawDqf: pixel.dqf, dqf: dqf ?? "unknown", category: usable ? category : null,
            reason: usable ? null : pixel.dqf !== 0 ? "quality_unavailable" : "value_unavailable"},
        footprint: {row, col, scanAnglesRadians: [x, y], boundsRadians: bounds, center, corners},
        timing: {acquisitionUtc: [start, end], validUtc: [start, end], createdUtc: created,
            firstReleaseUtc: null, receiptUtc: scene.receipt, expiryUtc: sidecar.expiryUtc, pixelUtc: null},
        gaps: ["pixel_scan_time", "first_release", "parallax_error_bound", "cloud_base", "hidden_lower_layers", "motion"],
    };
}

/** NOAA PUG vol. 5 v3.0, table 5.7.6.1. Classification only, no COD retrieval. */
export function classifyOpticalDepthFlag({product, format, variable, raw} = {}) {
    if (product !== "ABI-L2-CODF" || format !== "PUG-5-v3.0-5.7.6.1" || variable !== "DQF") {
        return unavailable("unsupported_flags");
    }
    if (!Number.isInteger(raw) || raw < 0 || raw > 1023) return unavailable("unknown_flag");
    const algorithmBits = raw & 3;
    if (algorithmBits !== 1 && algorithmBits !== 2) return unavailable("ambiguous_algorithm");
    const degraded = (raw & 4) !== 0;
    if (!degraded && (raw & 1016) !== 0) return unavailable("inconsistent_quality");
    return {status: "classified", raw, algorithm: algorithmBits === 1 ? "night" : "day",
        quality: degraded ? "degraded" : "good", twilight: (raw & 16) !== 0};
}
