// M6.4.4 (#841): Display and select bounded feasible observing-site
// alternatives on the Avalon map — Design A ("Explain the trip on the map").
//
// Follows:
// - ADR 0001: UTC joins, America/St_Johns local display, explicit release /
//   receipt / valid / expiry timestamps, decision-cutoff freeze.
// - ADR 0002: traceable provenance, explicit unavailable / stale / expired
//   states, zero silent fixture fallback, clear distinction between retained /
//   provider evidence and simulations, no uncalibrated probability claims.
// - #841 Design A: local OSRM road geometry only (ZERO straight-line
//   substitute), viewing cones from #840, single-revision atomic pin switching,
//   distinct inspectedSiteId vs recommendedSiteId, Stay home clears the drive
//   line, pins remain selectable with the Trip drawer closed.
// - Privacy: private coordinate keys are excluded from serialized state, DOM
//   text/attributes, URLs, and browser storage. Public town anchors stay in
//   memory only for canvas projection.

import {
    DISPLAY_TIMEZONE,
    canonicalJson,
    parseRfc3339Instant,
    toStJohnsDisplay,
} from "./observing_plan.mjs";

export const SCHEMA_VERSION = "avalon-site-alternatives/v1";
export const MAX_DISPLAYED_ALTERNATIVES = 6;
export const PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld";

export const VALID_EVIDENCE_MODES = Object.freeze(["retained", "provider", "simulation", "baseline", "unknown"]);
export const VALID_ACCESS_STATUSES = Object.freeze(["verified_open", "closed", "unknown"]);
export const VALID_ROUTE_STATUSES = Object.freeze(["routed", "excluded", "unavailable"]);
export const VALID_CONE_STATUSES = Object.freeze(["clear", "obstructed", "unknown"]);

const FORBIDDEN_COORD_KEYS = new Set([
    "lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps",
]);

// Verified public town anchors from poc/map/server/avalon/event_geometry.py
// (PUBLIC_SITES) and map_picker.js. Used ONLY in memory for pixel projection,
// NEVER serialized into state, URLs, storage, or used for straight-line routing.
const PUBLIC_DISPLAY_ANCHORS = Object.freeze({
    "st-johns": Object.freeze([-52.71, 47.56]),
    "whitbourne": Object.freeze([-53.55, 47.42]),
});

const REASON_LABELS = Object.freeze({
    home_baseline_zero_drive: "Home baseline (0 min drive)",
    return_deadline_exceeded: "Exceeds return deadline",
    drive_cap_exceeded: "Exceeds drive cap",
    outbound_drive_cap_exceeded: "Outbound drive exceeds cap",
    return_drive_cap_exceeded: "Return drive exceeds cap",
    round_trip_drive_cap_exceeded: "Round-trip drive exceeds cap",
    no_observing_time: "No observing time left before return",
    insufficient_observing_time: "Observing window below minimum",
    access_excluded: "Site access closed / excluded",
    access_unresolved: "Access unknown — confirmation required",
    missing_road_graph_coverage: "No local road-graph coverage",
    segment_closed: "Road segment closed during travel window",
    stale_route_evidence: "Route evidence stale or expired",
    graph_stale: "Road graph is stale",
    graph_expired: "Road graph has expired",
    graph_after_cutoff: "Road graph received after decision cutoff",
    graph_corrupt_digest: "Road graph checksum mismatch",
    graph_file_missing: "Local road graph file missing",
    graph_invalid: "Local road graph invalid",
    graph_unavailable: "Local road graph unavailable",
    unavailable_in_summary_reference: "Road polyline unavailable (summary reference used overview=false)",
    redacted_private_endpoint: "Road polyline redacted for private endpoint",
    missing_terrain_coverage: "Terrain horizon coverage missing",
    stale_terrain: "Terrain horizon evidence stale",
    masked_terrain_sector: "Terrain sector masked",
    missing_building_coverage: "Obstacle/building survey missing",
    missing_lighting_coverage: "Directional lighting coverage missing",
    datum_mismatch: "Vertical datum mismatch",
    return_deadline_tightened: "Return deadline tightened",
    drive_cap_tightened: "Drive cap tightened",
    plan_revision_changed: "Observing plan revision changed",
    no_feasible_drive: "No feasible drive under current limits",
});

// Pure synchronous FNV-1a-expanded? No, use a tiny deterministic SHA-256 so
// revisions are stable 64-char hex digests matching observing_plan.mjs style.
const SHA256_K = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function sha256Hex(text) {
    const bytes = new TextEncoder().encode(text);
    const bitLen = bytes.length * 8;
    const paddedLen = Math.ceil((bytes.length + 9) / 64) * 64;
    const buf = new Uint8Array(paddedLen);
    buf.set(bytes);
    buf[bytes.length] = 0x80;
    const view = new DataView(buf.buffer);
    view.setUint32(paddedLen - 8, Math.floor(bitLen / 0x100000000), false);
    view.setUint32(paddedLen - 4, bitLen >>> 0, false);

    let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
    let h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
    const w = new Uint32Array(64);
    const rotr = (x, n) => (x >>> n) | (x << (32 - n));

    for (let off = 0; off < paddedLen; off += 64) {
        for (let i = 0; i < 16; i++) w[i] = view.getUint32(off + i * 4, false);
        for (let i = 16; i < 64; i++) {
            const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
            const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
            w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
        }
        let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
        for (let i = 0; i < 64; i++) {
            const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
            const ch = (e & f) ^ (~e & g);
            const t1 = (h + S1 + ch + SHA256_K[i] + w[i]) >>> 0;
            const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
            const maj = (a & b) ^ (a & c) ^ (b & c);
            const t2 = (S0 + maj) >>> 0;
            h = g; g = f; f = e; e = (d + t1) >>> 0;
            d = c; c = b; b = a; a = (t1 + t2) >>> 0;
        }
        h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
        h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
    }
    return [h0, h1, h2, h3, h4, h5, h6, h7].map(v => v.toString(16).padStart(8, "0")).join("");
}

function deepClone(value) {
    return value === undefined ? undefined : structuredClone(value);
}

function parseUtcMs(value) {
    if (typeof value !== "string" || !value.trim()) return null;
    try {
        const micros = parseRfc3339Instant(value.trim(), "timestamp");
        return Number(micros / 1000n);
    } catch {
        const parsed = Date.parse(value);
        return Number.isFinite(parsed) ? parsed : null;
    }
}

function msToUtcIso(ms) {
    if (!Number.isFinite(ms)) return null;
    return new Date(ms).toISOString().replace(".000Z", "Z");
}

function isFiniteLonLat(pt) {
    return Array.isArray(pt) &&
        pt.length === 2 &&
        typeof pt[0] === "number" && Number.isFinite(pt[0]) && pt[0] >= -180 && pt[0] <= 180 &&
        typeof pt[1] === "number" && Number.isFinite(pt[1]) && pt[1] >= -90 && pt[1] <= 90;
}

export function reasonLabel(code) {
    if (typeof code !== "string" || !code.trim()) return "Unavailable";
    return REASON_LABELS[code] ?? code.replaceAll("_", " ");
}

export function formatDuration(seconds) {
    if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "Unavailable";
    const totalMin = Math.round(seconds / 60);
    if (totalMin < 60) return `${totalMin} min`;
    const h = Math.floor(totalMin / 60);
    const m = totalMin % 60;
    return m === 0 ? `${h}h` : `${h}h ${m}m`;
}

export function formatDistanceKm(meters) {
    if (typeof meters !== "number" || !Number.isFinite(meters) || meters < 0) return "Unavailable";
    return `${(meters / 1000).toFixed(1)} km`;
}

export function formatStJohnsLocal(utcIso) {
    if (typeof utcIso !== "string" || !utcIso.trim()) return "Unavailable";
    try {
        const display = toStJohnsDisplay(utcIso.trim());
        if (display?.formatted) return display.formatted;
        const dt = new Date(parseUtcMs(utcIso));
        return new Intl.DateTimeFormat("en-CA", {
            timeZone: DISPLAY_TIMEZONE,
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            hour12: false,
            timeZoneName: "shortOffset",
        }).format(dt);
    } catch {
        const ms = parseUtcMs(utcIso);
        if (ms === null) return "Unavailable";
        return new Intl.DateTimeFormat("en-CA", {
            timeZone: DISPLAY_TIMEZONE,
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            hour12: false,
            timeZoneName: "shortOffset",
        }).format(new Date(ms));
    }
}

export function assertNoForbiddenCoordKeys(value, path = "") {
    if (Array.isArray(value)) {
        for (let i = 0; i < value.length; i++) {
            assertNoForbiddenCoordKeys(value[i], `${path}[${i}]`);
        }
        return;
    }
    if (value !== null && typeof value === "object") {
        for (const key of Object.keys(value)) {
            if (FORBIDDEN_COORD_KEYS.has(key.toLowerCase())) {
                throw new Error(`Private coordinate key '${path}${key}' forbidden in alternatives state.`);
            }
            assertNoForbiddenCoordKeys(value[key], `${path}${key}.`);
        }
    }
}

export function assertNoCoordinateLeak(text, secretPairs = []) {
    if (typeof text !== "string" || !Array.isArray(secretPairs)) return;
    for (const pair of secretPairs) {
        if (!isFiniteLonLat(pair)) continue;
        for (const val of pair) {
            for (const token of new Set([String(val), val.toFixed(4), val.toFixed(3)])) {
                if (token.includes(".") && token.split(".")[1].length >= 3 && text.includes(token)) {
                    throw new Error("Private coordinate value leaked into serialized output.");
                }
            }
        }
    }
}

export function assertNoUncalibratedProbabilityClaims(text) {
    if (typeof text !== "string") return;
    const forbidden = /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i;
    if (forbidden.test(text)) {
        throw new Error(`Uncalibrated probability claim detected: '${text}'.`);
    }
}

function isHomeSite(site) {
    return Boolean(site && (site.is_baseline === true || site.kind === "home" || site.site_id === "home"));
}

function isManualOrCustomSite(site, manualSiteId = null) {
    return Boolean(
        site && (
            site.kind === "custom" ||
            site.is_manual === true ||
            (manualSiteId && site.site_id === manualSiteId)
        )
    );
}

/**
 * Extract validated local OSRM road polyline geometry for a route.
 * NEVER synthesizes straight-line points between origin and destination.
 */
export function extractRoadGeometry(route) {
    if (!route) {
        return {
            available: false,
            clearedForHome: false,
            status: "unavailable",
            reason: "no_site_selected",
            points: null,
            originPoint: null,
            destPoint: null,
            encodedPolyline: null,
            pointCount: 0,
            straightLineFallbackUsed: false,
        };
    }
    if (isHomeSite(route)) {
        return {
            available: false,
            clearedForHome: true,
            status: "home_no_drive",
            reason: "home_baseline_zero_drive",
            points: null,
            originPoint: null,
            destPoint: null,
            encodedPolyline: null,
            pointCount: 0,
            straightLineFallbackUsed: false,
        };
    }
    if (route.straight_line_fallback_used === true || route.outbound?.straight_line_fallback_used === true) {
        return {
            available: false,
            clearedForHome: false,
            status: "rejected_straight_line_fallback",
            reason: "straight_line_fallback_forbidden",
            points: null,
            originPoint: null,
            destPoint: null,
            encodedPolyline: null,
            pointCount: 0,
            straightLineFallbackUsed: false,
        };
    }
    if (route.route_status === "excluded") {
        return {
            available: false,
            clearedForHome: false,
            status: "excluded",
            reason: route.reasons?.[0] ?? "drive_cap_exceeded",
            points: null,
            originPoint: null,
            destPoint: null,
            encodedPolyline: null,
            pointCount: 0,
            straightLineFallbackUsed: false,
        };
    }
    if (route.route_status !== "routed" || !route.outbound) {
        return {
            available: false,
            clearedForHome: false,
            status: "unavailable",
            reason: route.reasons?.[0] ?? "missing_road_graph_coverage",
            points: null,
            originPoint: null,
            destPoint: null,
            encodedPolyline: null,
            pointCount: 0,
            straightLineFallbackUsed: false,
        };
    }
    const out = route.outbound;
    const geomStatus = out.geometry_status ?? "unavailable";
    const pts = out.geometry?.points;
    if (geomStatus !== "available" || !Array.isArray(pts) || pts.length < 2 || !pts.every(isFiniteLonLat)) {
        return {
            available: false,
            clearedForHome: false,
            status: geomStatus === "available" ? "invalid_geometry" : geomStatus,
            reason: geomStatus === "available" ? "invalid_geometry" : geomStatus,
            points: null,
            originPoint: null,
            destPoint: null,
            encodedPolyline: typeof out.geometry?.encoded_polyline === "string"
                ? out.geometry.encoded_polyline
                : null,
            pointCount: 0,
            straightLineFallbackUsed: false,
        };
    }
    const cleanPoints = pts.map(([lon, lat]) => [lon, lat]);
    return {
        available: true,
        clearedForHome: false,
        status: "available",
        reason: null,
        points: cleanPoints,
        originPoint: cleanPoints[0],
        destPoint: cleanPoints[cleanPoints.length - 1],
        encodedPolyline: typeof out.geometry?.encoded_polyline === "string"
            ? out.geometry.encoded_polyline
            : null,
        pointCount: cleanPoints.length,
        straightLineFallbackUsed: false,
    };
}

/**
 * Convert #840 viewing direction output for a single site into bounded
 * angular cone sectors (clear / obstructed / unknown). Missing, stale, or
 * expired layers ALWAYS remain `unknown` — never treated as `clear`.
 */
export function buildViewingConeSectors(viewingSite) {
    if (!viewingSite) {
        return {
            status: "unknown",
            sectors: [],
            missingReasons: ["missing_viewing_direction"],
            darknessCannotProveAccess: true,
            evidenceKind: "unknown",
        };
    }

    const missingReasons = new Set(Array.isArray(viewingSite.missing_reasons) ? viewingSite.missing_reasons : []);
    const terrainUsable = viewingSite.layer_status?.terrain?.usable === true;
    const sectors = [];

    if (Array.isArray(viewingSite.sector_profile) && viewingSite.sector_profile.length > 0) {
        for (const sec of viewingSite.sector_profile) {
            const azMin = Number(sec.azimuth_min_deg);
            const azMax = Number(sec.azimuth_max_deg);
            if (!Number.isFinite(azMin) || !Number.isFinite(azMax)) continue;
            const gaps = Array.isArray(sec.gaps) ? sec.gaps : [];
            let status = "unknown";
            if (!terrainUsable || sec.terrain_covered === false || gaps.some(g => g.includes("terrain") || g.includes("datum"))) {
                status = "unknown";
            } else if (typeof sec.status === "string" && VALID_CONE_STATUSES.includes(sec.status)) {
                status = sec.status;
            } else if (Number.isFinite(sec.effective_upper_deg) && sec.effective_upper_deg > 15) {
                status = "obstructed";
            } else if (sec.terrain_covered === true) {
                status = "clear";
            }
            sectors.push({
                azMin: ((azMin % 360) + 360) % 360,
                azMax: ((azMax % 360) + 360) % 360,
                status,
                upperDeg: Number.isFinite(sec.effective_upper_deg) ? sec.effective_upper_deg : null,
                source: sec.controlling_source ?? null,
                glareClass: sec.lighting?.glare_class ?? "unknown",
                gaps: [...gaps],
            });
        }
    }

    // Also incorporate target-track segment status when sector_profile is absent or sparse.
    if (sectors.length === 0 && Array.isArray(viewingSite.segments) && viewingSite.segments.length > 0) {
        for (const seg of viewingSite.segments) {
            const a0 = Number(seg.azimuth_start_deg ?? seg.start_azimuth_deg);
            const a1 = Number(seg.azimuth_end_deg ?? seg.end_azimuth_deg);
            if (!Number.isFinite(a0) || !Number.isFinite(a1)) continue;
            const st = VALID_CONE_STATUSES.includes(seg.status) ? seg.status : "unknown";
            sectors.push({
                azMin: ((a0 % 360) + 360) % 360,
                azMax: ((a1 % 360) + 360) % 360,
                status: st,
                upperDeg: Number.isFinite(seg.effective_obstruction_deg) ? seg.effective_obstruction_deg : null,
                source: seg.controlling_source ?? null,
                glareClass: seg.lighting?.glare_class ?? "unknown",
                gaps: Array.isArray(seg.gaps) ? [...seg.gaps] : [],
            });
        }
    }

    if (sectors.length === 0) {
        missingReasons.add("missing_terrain_coverage");
    }

    const overall = typeof viewingSite.overall_status === "string"
        ? viewingSite.overall_status
        : (sectors.some(s => s.status === "clear")
            ? (sectors.some(s => s.status !== "clear") ? "partial_clear" : "clear")
            : (sectors.some(s => s.status === "obstructed") ? "obstructed" : "unknown"));

    return {
        status: overall,
        sectors,
        missingReasons: [...missingReasons].sort(),
        darknessCannotProveAccess: true,
        evidenceKind: VALID_EVIDENCE_MODES.includes(viewingSite.evidence_kind) ? viewingSite.evidence_kind : "unknown",
    };
}

/**
 * Re-evaluate a single candidate route under updated deadline / drive-cap limits.
 * Never fabricates straight-line travel times when outbound or return legs are missing.
 */
function reevaluateRouteLimits(route, limits, overrideDepartureUtc = null) {
    const out = deepClone(route);
    const home = isHomeSite(out);
    const reasons = new Set((out.reasons ?? []).filter(r => ![
        "return_deadline_exceeded",
        "drive_cap_exceeded",
        "outbound_drive_cap_exceeded",
        "return_drive_cap_exceeded",
        "round_trip_drive_cap_exceeded",
        "no_observing_time",
        "insufficient_observing_time",
    ].includes(r)));
    const explanations = [];

    const outSec = home ? 0 : (out.outbound?.duration_seconds ?? null);
    const retSec = home ? 0 : (out.return?.duration_seconds ?? null);

    // Away site with unavailable road legs stays unavailable (no straight-line fallback).
    if (!home && (outSec === null || retSec === null || !Number.isFinite(outSec) || !Number.isFinite(retSec))) {
        out.route_status = "unavailable";
        out.status = out.access_status === "closed" ? "excluded" : "unavailable";
        out.site_disposition = out.access_status === "closed" ? "excluded" : "unavailable";
        out.can_recommend = false;
        out.straight_line_fallback_used = false;
        out.reasons = [...reasons].sort();
        return out;
    }

    const sched = out.schedule ?? {};
    const depMs = parseUtcMs(overrideDepartureUtc ?? sched.departure_utc);
    const deadlineMs = parseUtcMs(limits.returnDeadlineUtc ?? sched.return_deadline_utc);
    const setupSec = Number.isFinite(sched.setup_seconds) ? sched.setup_seconds : 0;
    const packupSec = Number.isFinite(sched.packup_seconds) ? sched.packup_seconds : 0;
    const minObsSec = Number.isFinite(limits.minObservingSeconds) ? limits.minObservingSeconds : 0;
    const totalDriveSec = outSec + retSec;

    let capFailed = false;
    if (!home) {
        if (Number.isFinite(limits.maxOutboundDriveSeconds) && outSec > limits.maxOutboundDriveSeconds) {
            capFailed = true;
            reasons.add("drive_cap_exceeded");
            reasons.add("outbound_drive_cap_exceeded");
            explanations.push(`Outbound drive (${formatDuration(outSec)}) exceeds cap (${formatDuration(limits.maxOutboundDriveSeconds)}).`);
        }
        if (Number.isFinite(limits.maxReturnDriveSeconds) && retSec > limits.maxReturnDriveSeconds) {
            capFailed = true;
            reasons.add("drive_cap_exceeded");
            reasons.add("return_drive_cap_exceeded");
            explanations.push(`Return drive (${formatDuration(retSec)}) exceeds cap (${formatDuration(limits.maxReturnDriveSeconds)}).`);
        }
        if (Number.isFinite(limits.maxRoundTripDriveSeconds) && totalDriveSec > limits.maxRoundTripDriveSeconds) {
            capFailed = true;
            reasons.add("drive_cap_exceeded");
            reasons.add("round_trip_drive_cap_exceeded");
            explanations.push(`Round-trip drive (${formatDuration(totalDriveSec)}) exceeds cap (${formatDuration(limits.maxRoundTripDriveSeconds)}).`);
        }
    }

    if (depMs !== null && deadlineMs !== null) {
        const arrMs = depMs + outSec * 1000;
        const obsStartMs = arrMs + setupSec * 1000;
        const latestFinishMs = deadlineMs - (retSec + packupSec) * 1000;
        const maxObsSec = Math.max(0, (latestFinishMs - obsStartMs) / 1000);
        const obsEndMs = Math.max(obsStartMs, latestFinishMs);
        const retDepMs = obsEndMs + packupSec * 1000;
        const retArrMs = retDepMs + retSec * 1000;
        const slackSec = (deadlineMs - retArrMs) / 1000;

        if (retArrMs > deadlineMs) {
            capFailed = true;
            reasons.add("return_deadline_exceeded");
            explanations.push(`Return arrival exceeds deadline (${formatStJohnsLocal(msToUtcIso(deadlineMs))}).`);
        }
        if (obsStartMs > latestFinishMs) {
            capFailed = true;
            reasons.add("no_observing_time");
            explanations.push("No observing time remains before latest feasible finish.");
        } else if (maxObsSec < minObsSec) {
            capFailed = true;
            reasons.add("insufficient_observing_time");
            explanations.push(`Observing window (${formatDuration(maxObsSec)}) is below minimum (${formatDuration(minObsSec)}).`);
        }

        const depIso = msToUtcIso(depMs);
        const arrIso = msToUtcIso(arrMs);
        const obsStartIso = msToUtcIso(obsStartMs);
        const obsEndIso = msToUtcIso(obsEndMs);
        const latestFinishIso = msToUtcIso(latestFinishMs);
        const retDepIso = msToUtcIso(retDepMs);
        const retArrIso = msToUtcIso(retArrMs);
        const deadlineIso = msToUtcIso(deadlineMs);

        out.schedule = {
            ...sched,
            departure_utc: depIso,
            departure_local: toStJohnsDisplay(depIso),
            outbound_drive_seconds: outSec,
            arrival_utc: arrIso,
            arrival_local: toStJohnsDisplay(arrIso),
            setup_seconds: setupSec,
            observing_start_utc: obsStartIso,
            observing_start_local: toStJohnsDisplay(obsStartIso),
            observing_end_utc: obsEndIso,
            observing_end_local: toStJohnsDisplay(obsEndIso),
            latest_feasible_finish_utc: latestFinishIso,
            latest_feasible_finish_local: toStJohnsDisplay(latestFinishIso),
            usable_observing_seconds: maxObsSec,
            max_feasible_observing_seconds: maxObsSec,
            packup_seconds: packupSec,
            return_departure_utc: retDepIso,
            return_departure_local: toStJohnsDisplay(retDepIso),
            return_drive_seconds: retSec,
            return_arrival_utc: retArrIso,
            return_arrival_local: toStJohnsDisplay(retArrIso),
            return_deadline_utc: deadlineIso,
            return_deadline_local: toStJohnsDisplay(deadlineIso),
            total_drive_seconds: totalDriveSec,
            slack_seconds: slackSec,
            crosses_local_midnight: toStJohnsDisplay(depIso).local_date !== toStJohnsDisplay(retArrIso).local_date,
        };
    }

    const accessClosed = out.access_status === "closed" || out.access_reasons?.includes("access_excluded");
    const accessUnknown = out.access_status !== "verified_open" && !accessClosed;
    if (accessClosed) reasons.add("access_excluded");
    if (!home && !capFailed && !accessClosed && accessUnknown) reasons.add("access_unresolved");
    if (home && !capFailed && !accessClosed) reasons.add("home_baseline_zero_drive");

    out.route_status = capFailed ? "excluded" : "routed";
    out.straight_line_fallback_used = false;
    if (accessClosed || capFailed) {
        out.status = "excluded";
        out.site_disposition = "excluded";
        out.can_recommend = false;
    } else if (accessUnknown) {
        out.status = "routed";
        out.site_disposition = "unresolved";
        out.can_recommend = false;
        out.confirmation_required = true;
    } else {
        out.status = "routed";
        out.site_disposition = "eligible";
        out.can_recommend = true;
        out.confirmation_required = false;
    }

    out.reasons = [...reasons].sort();
    out.explanations = explanations;
    return out;
}

function groupRank(item) {
    if (isHomeSite(item)) return 0;
    if (item.site_disposition === "eligible" && item.route_status === "routed" && item.can_recommend) return 1;
    if (item.route_status === "routed" && item.site_disposition === "unresolved") return 2;
    if (item.status === "excluded") return 3;
    return 4;
}

/**
 * Bound displayed alternatives while ALWAYS preserving home and any custom/manual pin.
 */
export function boundAlternatives(items, {maxAlternatives = MAX_DISPLAYED_ALTERNATIVES, manualSiteId = null} = {}) {
    const limit = Math.max(1, Math.min(32, Math.floor(Number(maxAlternatives) || MAX_DISPLAYED_ALTERNATIVES)));
    const deduped = [];
    const seen = new Set();
    for (const item of items) {
        if (!item?.site_id || seen.has(item.site_id)) continue;
        seen.add(item.site_id);
        deduped.push(item);
    }

    const pinned = [];
    const others = [];
    for (const item of deduped) {
        if (isHomeSite(item) || isManualOrCustomSite(item, manualSiteId)) pinned.push(item);
        else others.push(item);
    }

    pinned.sort((a, b) => (isHomeSite(b) ? 1 : 0) - (isHomeSite(a) ? 1 : 0) || a.site_id.localeCompare(b.site_id));
    others.sort((a, b) => {
        const gr = groupRank(a) - groupRank(b);
        if (gr !== 0) return gr;
        const da = typeof a.duration_seconds === "number" ? a.duration_seconds : Number.POSITIVE_INFINITY;
        const db = typeof b.duration_seconds === "number" ? b.duration_seconds : Number.POSITIVE_INFINITY;
        if (da !== db) return da - db;
        return a.site_id.localeCompare(b.site_id);
    });

    const remainingSlots = Math.max(0, limit - pinned.length);
    const keptOthers = others.slice(0, remainingSlots);
    const omitted = others.slice(remainingSlots);
    const displayed = [...pinned, ...keptOthers];

    return {
        displayed,
        omittedCount: omitted.length,
        omittedSiteIds: omitted.map(o => o.site_id),
        maxAlternatives: limit,
        preservedHome: displayed.some(isHomeSite),
        preservedManual: manualSiteId ? displayed.some(s => s.site_id === manualSiteId) : displayed.some(s => s.kind === "custom"),
    };
}

function classifyBucket(item) {
    if (isHomeSite(item)) return "feasible";
    if (item.route_status === "unavailable" || item.status === "unavailable") return "unavailable";
    if (item.status === "excluded" || item.route_status === "excluded") return "excluded";
    if (item.site_disposition === "eligible" && item.can_recommend) return "feasible";
    return "unresolved";
}

function buildComparisonSummary(inspected, recommended, home) {
    if (!inspected) return null;
    const driveDeltaSec = (typeof inspected.duration_seconds === "number" && typeof recommended?.duration_seconds === "number")
        ? inspected.duration_seconds - recommended.duration_seconds
        : null;
    const vsHomeDriveSec = typeof inspected.duration_seconds === "number" ? inspected.duration_seconds : null;
    const accessSummary = inspected.access_status === "verified_open"
        ? "verified_open"
        : inspected.access_status === "closed"
            ? "closed"
            : "unknown_confirmation_required";
    return {
        inspectedSiteId: inspected.site_id,
        recommendedSiteId: recommended?.site_id ?? null,
        homeSiteId: home?.site_id ?? null,
        isRecommended: Boolean(recommended && inspected.site_id === recommended.site_id),
        isInspectingAlternative: Boolean(recommended && inspected.site_id !== recommended.site_id),
        isHome: isHomeSite(inspected),
        driveDurationSeconds: inspected.duration_seconds ?? null,
        vsHomeExtraDriveSeconds: vsHomeDriveSec,
        vsRecommendedDriveDeltaSeconds: driveDeltaSec,
        distanceMeters: inspected.total_distance_meters ?? null,
        arrivalUtc: inspected.schedule?.arrival_utc ?? null,
        arrivalLocal: inspected.schedule?.arrival_utc ? formatStJohnsLocal(inspected.schedule.arrival_utc) : null,
        returnArrivalUtc: inspected.schedule?.return_arrival_utc ?? null,
        returnArrivalLocal: inspected.schedule?.return_arrival_utc ? formatStJohnsLocal(inspected.schedule.return_arrival_utc) : null,
        latestFeasibleFinishUtc: inspected.schedule?.latest_feasible_finish_utc ?? null,
        latestFeasibleFinishLocal: inspected.schedule?.latest_feasible_finish_utc
            ? formatStJohnsLocal(inspected.schedule.latest_feasible_finish_utc)
            : null,
        slackSeconds: inspected.schedule?.slack_seconds ?? null,
        accessSummary,
        viewingStatus: inspected.viewingCone?.status ?? "unknown",
    };
}

/**
 * Pure controller managing bounded alternatives, Design A route geometry &
 * viewing cones, atomic pin switching, and return-time invalidation.
 */
export function createSiteAlternativesController({
    store = null,
    maxAlternatives = MAX_DISPLAYED_ALTERNATIVES,
    onInvalidatePlan = null,
} = {}) {
    let rawRouting = null;
    let rawViewing = null;
    let rawShortlist = null;
    let rawGraphStatus = "unavailable";
    let rawGraphReasons = ["no_routing_snapshot_loaded"];
    let rawGraphProvenance = null;
    let manualSiteId = null;
    let activeLimits = {
        returnDeadlineUtc: null,
        maxOutboundDriveSeconds: null,
        maxReturnDriveSeconds: null,
        maxRoundTripDriveSeconds: null,
        minObservingSeconds: 0,
    };
    let recommendedSiteId = null;
    let inspectedSiteId = null;
    let adviceStatus = "unavailable";
    let adviceInvalidationReasons = [];
    let previousRecommendedSiteId = null;
    let revisionSeq = 0;
    let currentState = null;

    // In-memory-only display anchor positions (never enter serialized state).
    const displayAnchors = new Map(Object.entries(PUBLIC_DISPLAY_ANCHORS));
    const listeners = new Set();

    function buildViewingMap(viewing) {
        const map = new Map();
        if (viewing && Array.isArray(viewing.sites)) {
            for (const s of viewing.sites) {
                if (s?.site_id) map.set(s.site_id, s);
            }
        }
        return map;
    }

    function computeState({invalidateTrigger = null} = {}) {
        const viewingMap = buildViewingMap(rawViewing);
        const routeEntries = Array.isArray(rawRouting?.routes) ? rawRouting.routes : [];

        // Re-evaluate routes against activeLimits (handles tightening return time or caps).
        let evaluated = routeEntries.map(r => reevaluateRouteLimits(r, activeLimits));

        // Merge shortlist-only entries if routing did not include them (explicitly unavailable).
        if (rawShortlist) {
            const seen = new Set(evaluated.map(e => e.site_id));
            for (const bucket of ["eligible", "excluded", "unresolved"]) {
                for (const s of rawShortlist[bucket] ?? []) {
                    if (!s?.site_id || seen.has(s.site_id)) continue;
                    seen.add(s.site_id);
                    const home = isHomeSite(s);
                    evaluated.push({
                        site_id: s.site_id,
                        label: s.label ?? s.site_id,
                        kind: s.kind ?? "public",
                        is_baseline: home,
                        status: home ? "routed" : (bucket === "excluded" ? "excluded" : "unavailable"),
                        route_status: home ? "routed" : "unavailable",
                        site_disposition: home ? (bucket === "excluded" ? "excluded" : "unresolved") : (bucket === "excluded" ? "excluded" : "unavailable"),
                        access_status: s.access_status ?? "unknown",
                        access_reasons: [...(s.reasons ?? [])],
                        can_recommend: false,
                        straight_line_fallback_used: false,
                        duration_seconds: home ? 0 : null,
                        total_distance_meters: home ? 0 : null,
                        outbound: null,
                        return: null,
                        schedule: null,
                        reasons: home ? ["home_baseline_zero_drive"] : ["missing_road_graph_coverage", ...(s.reasons ?? [])],
                        evidence_mode: home ? "baseline" : "unknown",
                        simulated: false,
                        probability_claim_status: PROBABILITY_CLAIM_STATUS,
                    });
                }
            }
        }

        // Attach viewing cones and geometry checks (without leaking coordinate objects into state).
        const enriched = evaluated.map(item => {
            const viewingSite = viewingMap.get(item.site_id) ?? null;
            const viewingCone = buildViewingConeSectors(viewingSite);
            const roadGeometry = extractRoadGeometry(item);
            const bucket = classifyBucket(item);
            const evidenceMode = VALID_EVIDENCE_MODES.includes(item.evidence_mode) ? item.evidence_mode : "unknown";
            const outDist = item.outbound?.distance_meters ?? null;
            const outDur = item.outbound?.duration_seconds ?? null;
            return {
                site_id: item.site_id,
                label: item.label ?? item.site_id,
                kind: item.kind ?? "public",
                is_baseline: isHomeSite(item),
                bucket,
                status: item.status,
                route_status: item.route_status,
                site_disposition: item.site_disposition,
                access_status: VALID_ACCESS_STATUSES.includes(item.access_status) ? item.access_status : "unknown",
                access_reasons: [...new Set(item.access_reasons ?? [])].sort(),
                confirmation_required: item.access_status !== "verified_open" && item.access_status !== "closed",
                can_recommend: item.can_recommend === true && item.route_status === "routed" && item.access_status === "verified_open",
                straight_line_fallback_used: false,
                duration_seconds: typeof item.duration_seconds === "number" ? item.duration_seconds : null,
                outbound_duration_seconds: typeof outDur === "number" ? outDur : (isHomeSite(item) ? 0 : null),
                outbound_distance_meters: typeof outDist === "number" ? outDist : (isHomeSite(item) ? 0 : null),
                total_distance_meters: typeof item.total_distance_meters === "number" ? item.total_distance_meters : null,
                schedule: item.schedule ? deepClone(item.schedule) : null,
                reasons: [...new Set(item.reasons ?? [])].sort(),
                explanations: [...(item.explanations ?? [])],
                evidence_mode: evidenceMode,
                simulated: item.simulated === true || evidenceMode === "simulation" || viewingCone.evidenceKind === "simulation",
                geometry_status: roadGeometry.status,
                geometry_available: roadGeometry.available,
                geometry_point_count: roadGeometry.pointCount,
                has_drive_line: roadGeometry.available && !isHomeSite(item),
                viewingCone,
                _roadGeometry: roadGeometry,
                probability_claim_status: PROBABILITY_CLAIM_STATUS,
            };
        });

        const bounded = boundAlternatives(enriched, {maxAlternatives, manualSiteId});
        const allById = new Map(bounded.displayed.map(s => [s.site_id, s]));
        const homeItem = bounded.displayed.find(isHomeSite) ?? null;

        const feasibleDrives = bounded.displayed.filter(
            s => !isHomeSite(s) && s.route_status === "routed" && s.status !== "excluded"
        );
        const noFeasibleDrive = feasibleDrives.length === 0;

        // Check whether existing recommended site was invalidated by tightened limits or graph failure.
        if (recommendedSiteId) {
            const recItem = allById.get(recommendedSiteId);
            if (!recItem || recItem.status === "excluded" || recItem.route_status !== "routed" || !recItem.can_recommend) {
                previousRecommendedSiteId = recommendedSiteId;
                recommendedSiteId = null;
                adviceStatus = "invalidated";
                const reasons = recItem?.reasons?.length ? recItem.reasons : ["site_no_longer_feasible"];
                adviceInvalidationReasons = [...new Set([
                    ...(invalidateTrigger ? [invalidateTrigger] : []),
                    ...reasons,
                    ...(noFeasibleDrive ? ["no_feasible_drive"] : []),
                ])];
            } else if (invalidateTrigger) {
                adviceInvalidationReasons = [...new Set([...adviceInvalidationReasons, invalidateTrigger])];
            }
        } else if (invalidateTrigger && previousRecommendedSiteId) {
            adviceStatus = "invalidated";
            if (!adviceInvalidationReasons.includes(invalidateTrigger)) {
                adviceInvalidationReasons = [...adviceInvalidationReasons, invalidateTrigger];
            }
        }

        // Default initial selection: recommended if valid, else home if present, else first displayed.
        if (!inspectedSiteId || !allById.has(inspectedSiteId)) {
            inspectedSiteId = (recommendedSiteId && allById.has(recommendedSiteId))
                ? recommendedSiteId
                : (homeItem?.site_id ?? bounded.displayed[0]?.site_id ?? null);
        }

        const inspected = inspectedSiteId ? allById.get(inspectedSiteId) ?? null : null;
        const recommended = recommendedSiteId ? allById.get(recommendedSiteId) ?? null : null;

        const isGraphUnavailable = rawGraphStatus !== "ready";
        const evidenceStatus = bounded.displayed.length === 0
            ? "unavailable"
            : isGraphUnavailable
                ? (rawGraphStatus === "stale" ? "stale" : rawGraphStatus === "expired" ? "expired" : "unavailable")
                : (bounded.displayed.some(s => s.simulated) ? "simulation" : "ready");

        // Build public serialized snapshot (NO coordinate arrays or forbidden keys).
        const stripInternal = item => {
            const copy = {...item};
            delete copy._roadGeometry;
            return copy;
        };

        const publicItems = bounded.displayed.map(stripInternal);
        const publicInspected = inspected ? stripInternal(inspected) : null;
        const planRevision = store?.current?.()?.revision ?? null;

        const revBasis = {
            schema: SCHEMA_VERSION,
            seq: revisionSeq,
            planRevision,
            inspectedSiteId,
            recommendedSiteId,
            adviceStatus,
            activeLimits,
            graphStatus: rawGraphStatus,
            items: publicItems.map(i => [i.site_id, i.status, i.route_status, i.site_disposition, i.reasons, i.geometry_status]),
        };
        const uiRevision = sha256Hex(canonicalJson(revBasis));

        const state = {
            schema_version: SCHEMA_VERSION,
            display_timezone: DISPLAY_TIMEZONE,
            ui_revision: uiRevision,
            revision_seq: revisionSeq,
            plan_revision: planRevision,
            evidence_status: evidenceStatus,
            graph_status: rawGraphStatus,
            graph_reasons: [...rawGraphReasons],
            graph_provenance: rawGraphProvenance ? deepClone(rawGraphProvenance) : null,
            silent_fallback_permitted: false,
            probability_claim_status: PROBABILITY_CLAIM_STATUS,
            limits: deepClone(activeLimits),
            max_alternatives: bounded.maxAlternatives,
            omitted_count: bounded.omittedCount,
            omitted_site_ids: bounded.omittedSiteIds,
            preserved_home: bounded.preservedHome,
            preserved_manual: bounded.preservedManual,
            no_feasible_drive: noFeasibleDrive,
            feasible_drive_count: feasibleDrives.length,
            home_site_id: homeItem?.site_id ?? null,
            manual_site_id: manualSiteId,
            recommended_site_id: recommendedSiteId,
            previous_recommended_site_id: previousRecommendedSiteId,
            inspected_site_id: inspectedSiteId,
            advice_status: adviceStatus,
            advice_invalidation_reasons: [...adviceInvalidationReasons],
            is_inspecting_alternative: Boolean(recommendedSiteId && inspectedSiteId && inspectedSiteId !== recommendedSiteId),
            is_home_active: Boolean(inspected && isHomeSite(inspected)),
            has_drive_line: Boolean(inspected && inspected._roadGeometry.available && !isHomeSite(inspected)),
            items: publicItems,
            feasible_items: publicItems.filter(i => i.bucket === "feasible"),
            unresolved_items: publicItems.filter(i => i.bucket === "unresolved"),
            excluded_items: publicItems.filter(i => i.bucket === "excluded"),
            unavailable_items: publicItems.filter(i => i.bucket === "unavailable"),
            inspected: publicInspected,
            comparison: buildComparisonSummary(inspected, recommended, homeItem),
        };

        assertNoForbiddenCoordKeys(state);
        currentState = state;
        return {
            state,
            activeGeometry: inspected?._roadGeometry ?? extractRoadGeometry(null),
            allGeometries: new Map(bounded.displayed.map(i => [i.site_id, i._roadGeometry])),
        };
    }

    let lastResult = computeState();

    function emit() {
        const snapshot = getState();
        for (const fn of [...listeners]) fn(snapshot);
    }

    let syncingToPlan = false;
    function invalidatePlanViews(changedReasons) {
        if (syncingToPlan) return;
        syncingToPlan = true;
        try {
            if (store && typeof store.current === "function" && store.current() !== null) {
                const cur = store.current();
                const nextConstraints = {...cur.constraints};
                let touched = false;
                if (activeLimits.returnDeadlineUtc && nextConstraints.return_deadline_utc !== activeLimits.returnDeadlineUtc) {
                    nextConstraints.return_deadline_utc = activeLimits.returnDeadlineUtc;
                    touched = true;
                }
                if (Number.isFinite(activeLimits.maxOutboundDriveSeconds)
                    && nextConstraints.max_outbound_drive_seconds !== activeLimits.maxOutboundDriveSeconds) {
                    nextConstraints.max_outbound_drive_seconds = activeLimits.maxOutboundDriveSeconds;
                    touched = true;
                }
                if (touched) {
                    const rawUpdate = {
                        schema_version: cur.schema_version,
                        plan_id: cur.plan_id,
                        plan_kind: cur.plan_kind,
                        replay_ref: cur.replay_ref,
                        event: cur.event,
                        observer: cur.observer,
                        observing_mode: cur.observing_mode,
                        interval: {
                            start_utc: cur.interval.start_utc,
                            end_utc: cur.interval.end_utc,
                            display_timezone: cur.interval.display_timezone,
                        },
                        decision_cutoff: {cutoff_utc: cur.decision_cutoff.cutoff_utc},
                        constraints: nextConstraints,
                    };
                    try {
                        store.update(rawUpdate, {nowUtc: cur.decision_cutoff.as_of_utc});
                    } catch {
                        // Store remains protected if caller supplied an invalid plan transition.
                    }
                }
            }
            if (typeof onInvalidatePlan === "function") {
                onInvalidatePlan({reasons: [...changedReasons], state: getState()});
            }
        } finally {
            syncingToPlan = false;
        }
    }

    function loadDataset({
        routing = null,
        viewingDirection = null,
        shortlist = null,
        manualSiteId: nextManualId = null,
        recommendedSiteId: nextRecommendedId = null,
        inspectedSiteId: nextInspectedId = null,
        displayAnchors: extraAnchors = null,
    } = {}) {
        rawRouting = routing ? deepClone(routing) : null;
        rawViewing = viewingDirection ? deepClone(viewingDirection) : null;
        rawShortlist = shortlist ? deepClone(shortlist) : null;
        rawGraphStatus = rawRouting?.graph_status ?? "unavailable";
        rawGraphReasons = Array.isArray(rawRouting?.graph_unavailable_reasons)
            ? [...rawRouting.graph_unavailable_reasons]
            : (rawGraphStatus === "ready" ? [] : ["missing_road_graph_coverage"]);
        rawGraphProvenance = rawRouting?.graph_provenance ? deepClone(rawRouting.graph_provenance) : null;
        manualSiteId = nextManualId ?? manualSiteId;

        if (extraAnchors && typeof extraAnchors === "object") {
            for (const [sid, coords] of Object.entries(extraAnchors)) {
                if (isFiniteLonLat(coords)) displayAnchors.set(sid, Object.freeze([coords[0], coords[1]]));
            }
        }

        if (rawRouting?.limits) {
            activeLimits = {
                returnDeadlineUtc: rawRouting.return_deadline_utc ?? activeLimits.returnDeadlineUtc,
                maxOutboundDriveSeconds: rawRouting.limits.max_outbound_drive_seconds ?? null,
                maxReturnDriveSeconds: rawRouting.limits.max_return_drive_seconds ?? null,
                maxRoundTripDriveSeconds: rawRouting.limits.max_round_trip_drive_seconds ?? null,
                minObservingSeconds: rawRouting.limits.min_observing_seconds ?? 0,
            };
        }

        adviceInvalidationReasons = [];
        previousRecommendedSiteId = null;

        if (nextRecommendedId !== null) {
            recommendedSiteId = nextRecommendedId;
            adviceStatus = "recommended";
        } else {
            const firstEligible = (rawRouting?.routes ?? []).find(
                r => r.can_recommend === true && r.route_status === "routed" && r.access_status === "verified_open" && !isHomeSite(r)
            );
            const homeFallback = (rawRouting?.routes ?? []).find(
                r => isHomeSite(r) && r.can_recommend === true && r.route_status === "routed"
            );
            if (firstEligible) {
                recommendedSiteId = firstEligible.site_id;
                adviceStatus = "recommended";
            } else if (homeFallback) {
                recommendedSiteId = homeFallback.site_id;
                adviceStatus = "recommended";
            } else {
                recommendedSiteId = null;
                adviceStatus = rawGraphStatus === "ready" ? "unresolved" : "unavailable";
            }
        }

        inspectedSiteId = nextInspectedId ?? recommendedSiteId ?? null;
        revisionSeq += 1;
        lastResult = computeState();
        emit();
        return getState();
    }

    function selectAlternative(siteId) {
        if (typeof siteId !== "string" || !siteId.trim()) return getState();
        const exists = currentState.items.some(i => i.site_id === siteId);
        if (!exists) return getState();
        inspectedSiteId = siteId;
        revisionSeq += 1;
        lastResult = computeState();
        emit();
        return getState();
    }

    function selectHome() {
        if (!currentState.home_site_id) return getState();
        return selectAlternative(currentState.home_site_id);
    }

    function acceptInspectedSite() {
        const target = currentState.inspected;
        if (!target || !target.can_recommend || target.status === "excluded" || target.route_status !== "routed") {
            return {ok: false, reason: target?.reasons?.[0] ?? "site_not_recommendable", state: getState()};
        }
        recommendedSiteId = target.site_id;
        previousRecommendedSiteId = null;
        adviceStatus = "accepted";
        adviceInvalidationReasons = [];
        revisionSeq += 1;
        lastResult = computeState();
        emit();
        return {ok: true, reason: null, state: getState()};
    }

    function tightenConstraints({
        returnDeadlineUtc = undefined,
        maxOutboundDriveSeconds = undefined,
        maxReturnDriveSeconds = undefined,
        maxRoundTripDriveSeconds = undefined,
        minObservingSeconds = undefined,
    } = {}) {
        const prevDeadlineMs = parseUtcMs(activeLimits.returnDeadlineUtc);
        const nextDeadlineUtc = returnDeadlineUtc === undefined ? activeLimits.returnDeadlineUtc : returnDeadlineUtc;
        const nextDeadlineMs = parseUtcMs(nextDeadlineUtc);

        let trigger = null;
        if (prevDeadlineMs !== null && nextDeadlineMs !== null && nextDeadlineMs < prevDeadlineMs) {
            trigger = "return_deadline_tightened";
        }
        const driveCapTightened = (
            (Number.isFinite(maxOutboundDriveSeconds) && (activeLimits.maxOutboundDriveSeconds === null || maxOutboundDriveSeconds < activeLimits.maxOutboundDriveSeconds)) ||
            (Number.isFinite(maxReturnDriveSeconds) && (activeLimits.maxReturnDriveSeconds === null || maxReturnDriveSeconds < activeLimits.maxReturnDriveSeconds)) ||
            (Number.isFinite(maxRoundTripDriveSeconds) && (activeLimits.maxRoundTripDriveSeconds === null || maxRoundTripDriveSeconds < activeLimits.maxRoundTripDriveSeconds))
        );
        if (!trigger && driveCapTightened) trigger = "drive_cap_tightened";

        activeLimits = {
            returnDeadlineUtc: nextDeadlineUtc,
            maxOutboundDriveSeconds: maxOutboundDriveSeconds === undefined ? activeLimits.maxOutboundDriveSeconds : maxOutboundDriveSeconds,
            maxReturnDriveSeconds: maxReturnDriveSeconds === undefined ? activeLimits.maxReturnDriveSeconds : maxReturnDriveSeconds,
            maxRoundTripDriveSeconds: maxRoundTripDriveSeconds === undefined ? activeLimits.maxRoundTripDriveSeconds : maxRoundTripDriveSeconds,
            minObservingSeconds: minObservingSeconds === undefined ? activeLimits.minObservingSeconds : minObservingSeconds,
        };

        const beforeRec = recommendedSiteId;
        revisionSeq += 1;
        lastResult = computeState({invalidateTrigger: trigger});

        const recWasInvalidated = Boolean(beforeRec && !recommendedSiteId);
        const shouldInvalidatePlan = Boolean(trigger || recWasInvalidated);
        if (shouldInvalidatePlan) {
            invalidatePlanViews(lastResult.state.advice_invalidation_reasons.length
                ? lastResult.state.advice_invalidation_reasons
                : [trigger ?? "plan_revision_changed"]);
            // Recompute UI revision after store revision changes so they match cleanly.
            lastResult = computeState({invalidateTrigger: trigger});
        }
        emit();
        return getState();
    }

    function setDisplayAnchor(siteId, coords) {
        if (typeof siteId === "string" && isFiniteLonLat(coords)) {
            displayAnchors.set(siteId, Object.freeze([coords[0], coords[1]]));
        }
    }

    function getDisplayAnchor(siteId) {
        return displayAnchors.get(siteId) ?? null;
    }

    function getActiveGeometry() {
        return deepClone(lastResult.activeGeometry);
    }

    function getAllGeometries() {
        return new Map(lastResult.allGeometries);
    }

    function getState() {
        return deepClone(currentState);
    }

    function subscribe(listener) {
        if (typeof listener !== "function") throw new TypeError("Expected listener function");
        listeners.add(listener);
        return () => listeners.delete(listener);
    }

    return Object.freeze({
        loadDataset,
        selectAlternative,
        selectHome,
        acceptInspectedSite,
        tightenConstraints,
        setDisplayAnchor,
        getDisplayAnchor,
        getActiveGeometry,
        getAllGeometries,
        getState,
        subscribe,
    });
}

// ---------------------------------------------------------------------------
// DOM + SVG Overlay Renderer (Design A · Explain the trip on the map)
// ---------------------------------------------------------------------------

const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs = {}) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
        if (v !== null && v !== undefined) node.setAttribute(k, String(v));
    }
    return node;
}

function el(tag, text = undefined, attrs = {}) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    for (const [k, v] of Object.entries(attrs)) {
        if (v !== null && v !== undefined) node.setAttribute(k, String(v));
    }
    return node;
}

function sectorPath(cx, cy, radius, azMinDeg, azMaxDeg) {
    // Azimuth 0° = North (up, -Y), clockwise.
    let span = ((azMaxDeg - azMinDeg) % 360 + 360) % 360;
    if (span === 0 && azMinDeg !== azMaxDeg) span = 360;
    if (span >= 359.99) {
        return `M ${cx} ${cy - radius} A ${radius} ${radius} 0 1 1 ${cx} ${cy + radius} A ${radius} ${radius} 0 1 1 ${cx} ${cy - radius} Z`;
    }
    const rad0 = (azMinDeg - 90) * Math.PI / 180;
    const rad1 = (azMinDeg + span - 90) * Math.PI / 180;
    const x0 = cx + radius * Math.cos(rad0);
    const y0 = cy + radius * Math.sin(rad0);
    const x1 = cx + radius * Math.cos(rad1);
    const y1 = cy + radius * Math.sin(rad1);
    const largeArc = span > 180 ? 1 : 0;
    return `M ${cx} ${cy} L ${x0.toFixed(1)} ${y0.toFixed(1)} A ${radius} ${radius} 0 ${largeArc} 1 ${x1.toFixed(1)} ${y1.toFixed(1)} Z`;
}

/**
 * Mount Design A route geometry, viewing cones, drawer-independent candidate
 * pins, and accessible keyboard-navigable Alternatives panel onto Avalon.
 */
export function mountSiteAlternatives({
    geo,
    project,
    store = null,
    getBasemap = () => "map",
    fetchFn = (...args) => globalThis.fetch(...args),
    maxAlternatives = MAX_DISPLAYED_ALTERNATIVES,
    doc = globalThis.document,
    win = globalThis.window,
} = {}) {
    if (!geo) throw new Error("mountSiteAlternatives requires the #geo map container.");

    const controller = createSiteAlternativesController({store, maxAlternatives});

    // Dedicated SVG layer for OSRM road geometry & #840 viewing cones.
    const svg = svgEl("svg", {
        id: "site-alternatives-overlay",
        class: "alt-svg-overlay",
        "aria-hidden": "true",
        "data-basemap": getBasemap(),
    });
    const coneLayer = svgEl("g", {class: "alt-cones-layer"});
    const routeLayer = svgEl("g", {class: "alt-route-layer"});
    svg.append(coneLayer, routeLayer);

    // Drawer-independent accessible map pin layer.
    const pinLayer = el("div", undefined, {
        id: "site-alternatives-pins",
        class: "alt-pins-layer",
        role: "group",
        "aria-label": "Observing site alternatives",
    });

    // Floating route / geometry status callout (Design A explanation on the map).
    const callout = el("div", undefined, {
        id: "site-alternatives-callout",
        class: "alt-route-callout",
        role: "status",
        "aria-live": "polite",
        hidden: "hidden",
    });

    // Compact toggle button & collapsible accessible list panel.
    const dock = el("div", undefined, {
        id: "site-alternatives-dock",
        class: "alt-dock",
    });
    const toggleBtn = el("button", "Alternatives", {
        type: "button",
        id: "site-alternatives-toggle",
        class: "alt-toggle-btn",
        "aria-expanded": "false",
        "aria-controls": "site-alternatives-panel",
    });
    const panel = el("section", undefined, {
        id: "site-alternatives-panel",
        class: "alt-panel",
        "aria-labelledby": "site-alternatives-heading",
        hidden: "hidden",
    });

    const panelHead = el("div", undefined, {class: "alt-panel-head"});
    const heading = el("h2", "Site alternatives", {id: "site-alternatives-heading"});
    const closeBtn = el("button", "Close", {type: "button", class: "alt-close-btn", "aria-label": "Close alternatives list"});
    panelHead.append(heading, closeBtn);

    const metaRow = el("p", "", {class: "alt-meta", role: "status"});
    const actionsRow = el("div", undefined, {class: "alt-actions"});
    const stayHomeBtn = el("button", "Stay home", {type: "button", id: "alt-stay-home-btn", class: "alt-btn"});
    const loadReplayBtn = el("button", "Load #738 summary", {type: "button", id: "alt-load-replay-btn", class: "alt-btn"});
    actionsRow.append(stayHomeBtn, loadReplayBtn);

    const adviceBox = el("div", undefined, {id: "site-alternatives-advice", class: "alt-advice"});
    const listWrap = el("div", undefined, {
        id: "site-alternatives-list",
        class: "alt-list",
        role: "listbox",
        "aria-label": "Feasible, unresolved, excluded, and unavailable sites",
    });
    const detailBox = el("div", undefined, {id: "site-alternatives-detail", class: "alt-detail"});
    const footerNote = el("p",
        "Road lines come strictly from local OSRM geometry — never straight-line substitutes. " +
        "Darkness never proves legal access. Uncalibrated trip-success probabilities are withheld (ADR 0002).",
        {class: "alt-footnote"},
    );

    panel.append(panelHead, metaRow, actionsRow, adviceBox, listWrap, detailBox, footerNote);
    dock.append(toggleBtn, panel);

    // Mount map-aligned overlays inside #geo, and mount the fixed dock on body
    // so #geo's isolation stacking context cannot trap it beneath sibling bars
    // like #event-overlay-controls (#843).
    geo.append(svg, pinLayer, callout);
    (doc?.body ?? geo).append(dock);

    function setPanelOpen(open, restoreFocus = false) {
        panel.hidden = !open;
        toggleBtn.setAttribute("aria-expanded", String(open));
        if (!open && restoreFocus) toggleBtn.focus({preventScroll: true});
    }

    toggleBtn.addEventListener("click", () => setPanelOpen(panel.hidden));
    closeBtn.addEventListener("click", () => setPanelOpen(false, true));
    stayHomeBtn.addEventListener("click", () => controller.selectHome());

    loadReplayBtn.addEventListener("click", async () => {
        metaRow.textContent = "Loading local #738 summary replay…";
        try {
            const cutoff = "2026-12-23T21:00:00Z";
            const shortlistResp = await fetchFn("/avalon/sites/shortlist", {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({
                    decision_cutoff_utc: cutoff,
                    visit: {arrival_utc: "2026-12-23T23:00:00Z", packup_end_utc: "2026-12-24T02:00:00Z"},
                    home: {site_id: "home", label: "Home (St. John’s)"},
                    use_catalogue: false,
                    sites: [{site_id: "whitbourne", label: "Whitbourne", kind: "public"}],
                }),
            });
            if (!shortlistResp.ok) throw new Error(`shortlist_${shortlistResp.status}`);
            const shortlist = await shortlistResp.json();
            const routeResp = await fetchFn("/avalon/routes/round-trip", {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({
                    decision_cutoff_utc: cutoff,
                    origin_site_id: "st-johns",
                    departure_utc: "2026-12-23T22:00:00Z",
                    return_deadline_utc: "2026-12-24T05:00:00Z",
                    setup_seconds: 900,
                    packup_seconds: 600,
                    shortlist,
                }),
            });
            if (!routeResp.ok) throw new Error(`routing_${routeResp.status}`);
            const routing = await routeResp.json();
            controller.loadDataset({routing, shortlist});
        } catch {
            metaRow.textContent = "Local #738 replay unavailable — no fixture fallback used.";
        }
    });

    // Keyboard navigation inside the alternatives list panel.
    panel.addEventListener("keydown", event => {
        if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
            event.stopPropagation();
        }
        if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            setPanelOpen(false, true);
            return;
        }
        const options = [...listWrap.querySelectorAll('[role="option"]')];
        if (!options.length) return;
        const idx = options.indexOf(doc.activeElement);
        if (event.key === "ArrowDown") {
            event.preventDefault();
            event.stopPropagation();
            const next = idx < 0 ? 0 : Math.min(options.length - 1, idx + 1);
            options[next].focus();
        } else if (event.key === "ArrowUp") {
            event.preventDefault();
            event.stopPropagation();
            const prev = idx < 0 ? options.length - 1 : Math.max(0, idx - 1);
            options[prev].focus();
        } else if (event.key === "Home") {
            event.preventDefault();
            event.stopPropagation();
            options[0].focus();
        } else if (event.key === "End") {
            event.preventDefault();
            event.stopPropagation();
            options[options.length - 1].focus();
        } else if ((event.key === "Enter" || event.key === " ") && idx >= 0) {
            event.preventDefault();
            event.stopPropagation();
            const sid = options[idx].dataset.siteId;
            if (sid) controller.selectAlternative(sid);
        }
    });

    function renderOverlay(state) {
        const basemap = getBasemap();
        svg.setAttribute("data-basemap", basemap);
        callout.setAttribute("data-basemap", basemap);
        pinLayer.setAttribute("data-basemap", basemap);

        const rect = geo.getBoundingClientRect();
        const w = Math.max(0, Math.round(rect.width));
        const h = Math.max(0, Math.round(rect.height));
        svg.setAttribute("viewBox", `0 0 ${Math.max(1, w)} ${Math.max(1, h)}`);

        coneLayer.replaceChildren();
        routeLayer.replaceChildren();
        pinLayer.replaceChildren();

        if (!w || !h || typeof project !== "function") return;

        // 1. Render viewing cones (#840) at projected candidate positions.
        const inspected = state.inspected;
        for (const item of state.items) {
            const anchor = controller.getDisplayAnchor(item.site_id);
            if (!anchor) continue;
            const px = project(anchor);
            if (!px || !Number.isFinite(px[0]) || !Number.isFinite(px[1])) continue;
            const isInspected = item.site_id === state.inspected_site_id;
            const radius = isInspected ? 48 : 26;

            const coneGroup = svgEl("g", {
                class: `alt-cone-group${isInspected ? " is-inspected" : ""}`,
                "data-site-id": item.site_id,
                "data-cone-status": item.viewingCone.status,
            });

            if (item.viewingCone.sectors.length > 0) {
                for (const sec of item.viewingCone.sectors) {
                    coneGroup.append(svgEl("path", {
                        d: sectorPath(px[0], px[1], radius, sec.azMin, sec.azMax),
                        class: `alt-cone-sector alt-cone-${sec.status}`,
                        "data-sector-status": sec.status,
                    }));
                }
            } else {
                // Explicit unknown-coverage ring (never painted clear/green).
                coneGroup.append(svgEl("circle", {
                    cx: px[0].toFixed(1),
                    cy: px[1].toFixed(1),
                    r: String(radius),
                    class: "alt-cone-sector alt-cone-unknown",
                    "data-sector-status": "unknown",
                }));
            }
            coneLayer.append(coneGroup);
        }

        // 2. Render local OSRM road geometry — NEVER draw straight-line substitutes!
        const geom = controller.getActiveGeometry();
        if (inspected && !inspected.is_baseline && geom.available && Array.isArray(geom.points) && geom.points.length >= 2) {
            const projected = geom.points.map(pt => project(pt)).filter(p => p && Number.isFinite(p[0]) && Number.isFinite(p[1]));
            if (projected.length >= 2) {
                const ptsAttr = projected.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
                const altMode = state.is_inspecting_alternative ? "alt" : "rec";
                // Three-layer halo for crisp legibility over weather on both map & satellite basemaps.
                routeLayer.append(
                    svgEl("polyline", {
                        points: ptsAttr,
                        class: "alt-route-casing",
                        "data-role": "osrm-route-casing",
                    }),
                    svgEl("polyline", {
                        points: ptsAttr,
                        class: `alt-route-line alt-route-${altMode}`,
                        "data-role": "osrm-route-line",
                        "data-site-id": inspected.site_id,
                        "data-point-count": String(projected.length),
                        "data-straight-line": "false",
                    }),
                );

                const [ox, oy] = projected[0];
                const [dx, dy] = projected[projected.length - 1];
                routeLayer.append(
                    svgEl("circle", {
                        cx: ox.toFixed(1), cy: oy.toFixed(1), r: "7",
                        class: "alt-endpoint alt-endpoint-origin",
                        "data-role": "route-origin-endpoint",
                    }),
                    svgEl("circle", {
                        cx: dx.toFixed(1), cy: dy.toFixed(1), r: "7",
                        class: `alt-endpoint alt-endpoint-dest alt-endpoint-${altMode}`,
                        "data-role": "route-dest-endpoint",
                    }),
                );
            }
        }

        // 3. Render drawer-independent accessible candidate pins.
        for (const item of state.items) {
            const anchor = controller.getDisplayAnchor(item.site_id);
            if (!anchor) continue;
            const px = project(anchor);
            if (!px || !Number.isFinite(px[0]) || !Number.isFinite(px[1])) continue;
            if (px[0] < -40 || px[0] > w + 40 || px[1] < -40 || px[1] > h + 40) continue;

            const isInspected = item.site_id === state.inspected_site_id;
            const isRecommended = item.site_id === state.recommended_site_id;
            const pin = el("button", undefined, {
                type: "button",
                class: [
                    "alt-pin",
                    `alt-pin-${item.bucket}`,
                    item.is_baseline ? "alt-pin-home" : "",
                    isInspected ? "is-inspected" : "",
                    isRecommended ? "is-recommended" : "",
                ].filter(Boolean).join(" "),
                "data-site-id": item.site_id,
                "data-bucket": item.bucket,
                "data-access": item.access_status,
                "aria-pressed": String(isInspected),
                "aria-label": `${item.label} · ${item.is_baseline ? "Home baseline" : item.bucket}` +
                    (isRecommended ? " · recommended" : "") +
                    (item.access_status === "unknown" ? " · access unknown" : ""),
            });
            pin.style.left = `${px[0].toFixed(1)}px`;
            pin.style.top = `${px[1].toFixed(1)}px`;
            // Offset Home pin slightly when sharing anchor with town preset pin.
            if (item.is_baseline) pin.style.transform = "translate(-50%, 16px)";

            const dot = el("span", undefined, {class: "alt-pin-dot", "aria-hidden": "true"});
            const text = el("span", item.is_baseline ? "Home" : item.label, {class: "alt-pin-label"});
            pin.append(dot, text);
            pin.addEventListener("click", event => {
                event.stopPropagation();
                controller.selectAlternative(item.site_id);
            });
            pinLayer.append(pin);
        }

        // 4. Route callout pill (endpoints, distance, duration, local ETA, or explicit gap).
        if (!inspected || state.items.length === 0) {
            callout.hidden = true;
            callout.textContent = "";
        } else {
            callout.hidden = false;
            callout.replaceChildren();
            const titleLine = el("strong", inspected.is_baseline
                ? `${inspected.label} · Stay home baseline`
                : `${inspected.label}${state.is_inspecting_alternative ? " (inspecting alternative)" : ""}`);
            callout.append(titleLine);

            if (inspected.is_baseline) {
                callout.append(el("span", " · 0.0 km · 0 min drive · drive line cleared"));
                callout.dataset.geometryStatus = "home_no_drive";
            } else if (geom.available) {
                const eta = inspected.schedule?.arrival_utc
                    ? formatStJohnsLocal(inspected.schedule.arrival_utc)
                    : "Unavailable";
                callout.append(el("span",
                    ` · ${formatDistanceKm(inspected.outbound_distance_meters)} · ` +
                    `${formatDuration(inspected.outbound_duration_seconds)} one-way · ETA ${eta}`
                ));
                callout.dataset.geometryStatus = "available";
            } else {
                const summary = inspected.route_status === "routed"
                    ? `${formatDistanceKm(inspected.outbound_distance_meters)} · ${formatDuration(inspected.outbound_duration_seconds)} · `
                    : "";
                callout.append(el("span",
                    ` · ${summary}Road geometry unavailable (${geom.reason}) — no straight-line substitute`,
                    {class: "alt-gap"},
                ));
                callout.dataset.geometryStatus = geom.status;
            }
        }
    }

    function renderPanel(state) {
        stayHomeBtn.disabled = !state.home_site_id;
        stayHomeBtn.setAttribute("aria-pressed", String(state.is_home_active));

        const toggleCount = state.items.length ? ` (${state.items.length})` : "";
        toggleBtn.textContent = `Alternatives${toggleCount}`;
        toggleBtn.dataset.evidenceStatus = state.evidence_status;

        if (state.items.length === 0) {
            metaRow.textContent = "No routing snapshot loaded · zero fixture fallback.";
        } else {
            const omittedNote = state.omitted_count > 0 ? ` · ${state.omitted_count} omitted by cap` : "";
            const driveNote = state.no_feasible_drive ? " · No feasible drive (home kept visible)" : "";
            metaRow.textContent = `rev ${state.ui_revision.slice(0, 8)} · ${state.evidence_status}${omittedNote}${driveNote}`;
        }

        // Advice / inspecting vs recommended distinction.
        adviceBox.replaceChildren();
        adviceBox.dataset.adviceStatus = state.advice_status;
        if (state.advice_status === "invalidated") {
            const reasonsText = state.advice_invalidation_reasons.map(reasonLabel).join("; ");
            adviceBox.append(el("p", `Advice invalidated: ${reasonsText || "limits changed"}.`, {class: "alt-gap"}));
        } else if (state.recommended_site_id) {
            const recItem = state.items.find(i => i.site_id === state.recommended_site_id);
            const recLabel = recItem?.label ?? state.recommended_site_id;
            if (state.is_inspecting_alternative) {
                adviceBox.append(el("p", `Inspecting alternative · Recommended: ${recLabel}`, {class: "alt-inspect-note"}));
                const btnRow = el("div", undefined, {class: "alt-actions"});
                const acceptBtn = el("button", "Accept this trip", {
                    type: "button",
                    id: "alt-accept-btn",
                    class: "alt-btn",
                });
                const backBtn = el("button", "Back to recommended", {
                    type: "button",
                    id: "alt-back-rec-btn",
                    class: "alt-btn",
                });
                acceptBtn.disabled = !(state.inspected?.can_recommend);
                acceptBtn.addEventListener("click", () => controller.acceptInspectedSite());
                backBtn.addEventListener("click", () => controller.selectAlternative(state.recommended_site_id));
                btnRow.append(acceptBtn, backBtn);
                adviceBox.append(btnRow);
            } else {
                adviceBox.append(el("p", `Viewing recommended: ${recLabel}`, {class: "alt-rec-note"}));
            }
        } else if (state.items.length > 0) {
            adviceBox.append(el("p", "No site currently recommended. Verify access and routing evidence.", {class: "alt-gap"}));
        }

        // Accessible candidate listbox grouped cleanly by status.
        listWrap.replaceChildren();
        const groups = [
            ["Feasible & home baseline", state.feasible_items],
            ["Unresolved (confirmation required)", state.unresolved_items],
            ["Excluded", state.excluded_items],
            ["Unavailable / missing evidence", state.unavailable_items],
        ];
        for (const [label, rows] of groups) {
            if (!rows.length) continue;
            listWrap.append(el("div", label, {class: "alt-group-label", role: "presentation"}));
            for (const item of rows) {
                const selected = item.site_id === state.inspected_site_id;
                const recommended = item.site_id === state.recommended_site_id;
                const opt = el("div", undefined, {
                    class: `alt-option alt-option-${item.bucket}${selected ? " is-selected" : ""}`,
                    role: "option",
                    tabindex: selected ? "0" : "-1",
                    "aria-selected": String(selected),
                    "data-site-id": item.site_id,
                    "data-bucket": item.bucket,
                });
                const badges = [];
                if (item.is_baseline) badges.push("Home");
                if (item.kind === "custom") badges.push("Manual pin");
                if (recommended) badges.push("Recommended");
                if (item.simulated) badges.push("Simulated");
                else if (item.evidence_mode === "retained") badges.push("Retained");

                opt.append(el("strong", `${item.label}${badges.length ? " · " + badges.join(" · ") : ""}`));
                const metrics = item.is_baseline
                    ? "0 min · 0.0 km"
                    : `${formatDuration(item.outbound_duration_seconds)} one-way · ${formatDistanceKm(item.outbound_distance_meters)}`;
                const reasonText = item.reasons.length
                    ? item.reasons.map(reasonLabel).join("; ")
                    : (item.access_status === "verified_open" ? "Access verified open" : "Access unknown");
                opt.append(el("small", `${metrics} · ${reasonText}`));
                opt.addEventListener("click", () => controller.selectAlternative(item.site_id));
                listWrap.append(opt);
            }
        }

        // Atomic detail pane for currently inspected site (arrival, limits, viewing cone, comparison).
        detailBox.replaceChildren();
        const item = state.inspected;
        if (item) {
            detailBox.append(el("h3", item.label));
            const eta = item.schedule?.arrival_utc ? formatStJohnsLocal(item.schedule.arrival_utc) : "Unavailable";
            const retEta = item.schedule?.return_arrival_utc ? formatStJohnsLocal(item.schedule.return_arrival_utc) : "Unavailable";
            const latest = item.schedule?.latest_feasible_finish_utc
                ? formatStJohnsLocal(item.schedule.latest_feasible_finish_utc)
                : "Unavailable";
            const lines = [
                `Status: ${item.status} · Route: ${item.route_status} · Access: ${item.access_status === "unknown" ? "unknown (confirmation required)" : item.access_status}`,
                `Evidence: ${item.evidence_mode}${item.simulated ? " (simulated)" : ""} · Probabilities: ${item.probability_claim_status}`,
                `Arrival: ${eta} · Return: ${retEta}`,
                `Latest finish: ${latest}`,
                `Geometry: ${item.geometry_status}${item.has_drive_line ? ` (${item.geometry_point_count} OSRM pts)` : " (0 straight-line substitutes)"}`,
                `Viewing cone: ${item.viewingCone.status}${item.viewingCone.missingReasons.length ? ` · gaps: ${item.viewingCone.missingReasons.join(", ")}` : ""}`,
            ];
            for (const text of lines) detailBox.append(el("p", text));
        }
    }

    function render() {
        const state = controller.getState();
        renderPanel(state);
        renderOverlay(state);
        doc.dispatchEvent(new CustomEvent("avalon:alternativeschange", {detail: state}));
    }

    const unsubscribe = controller.subscribe(render);
    const onMapPaint = () => renderOverlay(controller.getState());
    let handlingPlanChange = false;
    const onPlanChange = ({detail}) => {
        if (handlingPlanChange || !detail?.changedFields?.length) return;
        const plan = store?.current?.();
        if (!plan) return;
        const touchesLimits = detail.changedFields.some(f => f.includes("return_deadline") || f.includes("max_outbound_drive"));
        if (!touchesLimits) return;
        const curLimits = controller.getState().limits;
        if (plan.constraints.return_deadline_utc === curLimits.returnDeadlineUtc &&
            plan.constraints.max_outbound_drive_seconds === curLimits.maxOutboundDriveSeconds) {
            return;
        }
        handlingPlanChange = true;
        try {
            controller.tightenConstraints({
                returnDeadlineUtc: plan.constraints.return_deadline_utc,
                maxOutboundDriveSeconds: plan.constraints.max_outbound_drive_seconds,
            });
        } finally {
            handlingPlanChange = false;
        }
    };

    doc.addEventListener("avalon:mappaint", onMapPaint);
    doc.addEventListener("avalon:planchange", onPlanChange);
    win?.addEventListener?.("resize", onMapPaint);

    render();

    return Object.freeze({
        controller,
        open: () => setPanelOpen(true),
        close: () => setPanelOpen(false),
        getState: () => controller.getState(),
        loadDataset: args => controller.loadDataset(args),
        selectAlternative: sid => controller.selectAlternative(sid),
        selectHome: () => controller.selectHome(),
        acceptInspectedSite: () => controller.acceptInspectedSite(),
        tightenConstraints: args => controller.tightenConstraints(args),
        setDisplayAnchor: (sid, coords) => {
            controller.setDisplayAnchor(sid, coords);
            renderOverlay(controller.getState());
        },
        destroy() {
            unsubscribe();
            doc.removeEventListener("avalon:mappaint", onMapPaint);
            doc.removeEventListener("avalon:planchange", onPlanChange);
            win?.removeEventListener?.("resize", onMapPaint);
            svg.remove();
            pinLayer.remove();
            callout.remove();
            dock.remove();
        },
    });
}
