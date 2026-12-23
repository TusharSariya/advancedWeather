// Synchronized event-to-map & single-timeline bridge for Avalon (M6.6.1 / #843).
// Design A: Explain the trip on the map.
//
// Connects the observing event list (plan_entry.mjs / event_index.py /
// weather_check_schedule.py) to the existing Avalon map canvas and the SINGLE
// existing timeline scrubber (.clock / overlay/timeline.js) — NEVER renders a
// second time bar.
//
// Invariants (ADR 0001 / ADR 0002):
// - Join on UTC; display America/St_Johns alongside actual weather valid time.
// - Never silently clamp a distant event to the nearest forecast hour.
// - Distant events outside weather coverage show geometry only + explicit
//   weather gap + next useful weather check time (0 fabricated weather).
// - Scrubbing an in-range event updates the chart/map/overlays at the scrubbed
//   instant WITHOUT mutating the plan's observing window (plan.interval).
// - Restore the exact selected instant after hiding/reopening the timeline.
// - Independent Event overlay and Weather overlay toggles; cloud field legend
//   visually distinguishes missing/masked cells from 0% clear sky; one model
//   per variable.
// - Expired aurora activity is hidden and reports a recheck time.
// - Label evidence_kind, uncertainty, and unavailable geometry explicitly.
// - Zero silent fixture fallbacks; zero uncalibrated probability claims.
// - Session-memory only: zero writes to localStorage/sessionStorage/cookies/
//   IndexedDB/Cache Storage and zero private coordinates in URLs or logs.

export const BRIDGE_VERSION = "avalon-event-timeline-bridge/v1";
export const DISPLAY_TIMEZONE = "America/St_Johns";
export const PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld";
export const SILENT_FALLBACK_PERMITTED = false;

export const EVENT_OVERLAY_CLASSES = Object.freeze([
    "solar-eclipse",
    "lunar-eclipse",
    "aurora",
    "planet",
    "comet",
    "field",
    "radiant",
    "occultation",
    "illuminated-pass",
]);

export const CLOUD_LEGEND_ENTRIES = Object.freeze([
    Object.freeze({id: "clear-zero", label: "0% (clear)", kind: "swatch", fill: "#0f2e4a", stroke: "#69e2c4"}),
    Object.freeze({id: "partly", label: "50% (partial)", kind: "swatch", fill: "#5f8ca8", stroke: "#b6e2ec"}),
    Object.freeze({id: "overcast", label: "100% (overcast)", kind: "swatch", fill: "#b6e2ec", stroke: "#dceef4"}),
    Object.freeze({id: "missing", label: "Missing / masked", kind: "hatch", fill: "#394852", stroke: "#ffce81"}),
]);

const COMPASS_POINTS = Object.freeze(["N", "NE", "E", "SE", "S", "SW", "W", "NW"]);
const DEFAULT_SITE_COORDS = Object.freeze({
    "st-johns": Object.freeze([-52.71, 47.56]),
    stjohns: Object.freeze([-52.71, 47.56]),
    whitbourne: Object.freeze([-53.53, 47.42]),
});

const stJohnsFormatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIMEZONE,
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
    timeZoneName: "shortOffset",
});

const stJohnsCompactFormatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIMEZONE,
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZoneName: "shortOffset",
});

// Explicit event fixtures used strictly when the user selects them from the
// event picker UI (never silently loaded on startup or used as fallbacks).
export const BRIDGE_EVENT_FIXTURES = Object.freeze([
    Object.freeze({
        event_id: "distant-solar-eclipse-2027-08-02",
        title: "Solar eclipse (distant geometry-only example)",
        event_class: "solar-eclipse",
        category: "eclipse",
        evidence_kind: "simulation",
        evidence_label: "Simulation · distant geometry only (not live)",
        valid_start_utc: "2027-08-02T09:00:00Z",
        valid_end_utc: "2027-08-02T11:30:00Z",
        arrival_utc: "2027-08-02T08:15:00Z",
        observe_start_utc: "2027-08-02T08:45:00Z",
        setup_seconds: 1800,
        outbound_seconds: 1800,
        is_drive: true,
        central_type: "total",
        contact_uncertainty_seconds: 4,
        contacts: Object.freeze({
            C1: "2027-08-02T09:00:00Z",
            C2: "2027-08-02T09:58:00Z",
            MAX: "2027-08-02T10:07:00Z",
            C3: "2027-08-02T10:16:00Z",
            C4: "2027-08-02T11:30:00Z",
        }),
        site_visibility: Object.freeze({
            "st-johns": Object.freeze({visibility: "partial", max_obscuration_fraction: 0.42}),
            whitbourne: Object.freeze({visibility: "partial", max_obscuration_fraction: 0.41}),
        }),
        path: Object.freeze({
            north_limit: Object.freeze([[-54.0, 48.0], [-53.2, 47.75], [-52.2, 47.55]]),
            centreline: Object.freeze([[-54.0, 47.6], [-53.2, 47.38], [-52.2, 47.2]]),
            south_limit: Object.freeze([[-54.0, 47.2], [-53.2, 47.0], [-52.2, 46.85]]),
            shadow_track: Object.freeze([
                Object.freeze({valid_utc: "2027-08-02T09:00:00Z", lon: -54.0, lat: 47.6, radius_km: 34}),
                Object.freeze({valid_utc: "2027-08-02T10:07:00Z", lon: -53.2, lat: 47.38, radius_km: 38}),
                Object.freeze({valid_utc: "2027-08-02T11:30:00Z", lon: -52.2, lat: 47.2, radius_km: 34}),
            ]),
        }),
        attribution: "Synthetic distant solar eclipse path fixture (geometry only)",
        uncertainty_note: "Illustrative path ±4 s contact uncertainty; not a live NASA/JPL Besselian element solution.",
    }),
    Object.freeze({
        event_id: "solar-eclipse-total-sim",
        title: "Solar eclipse · total contact fixture (#709)",
        event_class: "solar-eclipse",
        category: "eclipse",
        evidence_kind: "simulation",
        evidence_label: "Simulation (#709 fixture)",
        valid_start_utc: "2026-12-23T21:00:00Z",
        valid_end_utc: "2026-12-23T23:00:00Z",
        arrival_utc: "2026-12-23T20:20:00Z",
        observe_start_utc: "2026-12-23T20:50:00Z",
        setup_seconds: 1800,
        outbound_seconds: 1800,
        is_drive: true,
        central_type: "total",
        contact_uncertainty_seconds: 2,
        contacts: Object.freeze({
            C1: "2026-12-23T21:05:00Z",
            C2: "2026-12-23T21:55:00Z",
            MAX: "2026-12-23T22:00:00Z",
            C3: "2026-12-23T22:05:00Z",
            C4: "2026-12-23T22:55:00Z",
        }),
        site_visibility: Object.freeze({
            "st-johns": Object.freeze({visibility: "total", max_obscuration_fraction: 1.0}),
            whitbourne: Object.freeze({visibility: "partial", max_obscuration_fraction: 0.94}),
        }),
        path: Object.freeze({
            north_limit: Object.freeze([[-53.8, 47.92], [-53.1, 47.82], [-52.3, 47.72]]),
            centreline: Object.freeze([[-53.8, 47.64], [-53.1, 47.58], [-52.3, 47.52]]),
            south_limit: Object.freeze([[-53.8, 47.36], [-53.1, 47.34], [-52.3, 47.32]]),
            shadow_track: Object.freeze([
                Object.freeze({valid_utc: "2026-12-23T21:00:00Z", lon: -53.8, lat: 47.64, radius_km: 22}),
                Object.freeze({valid_utc: "2026-12-23T22:00:00Z", lon: -53.1, lat: 47.58, radius_km: 26}),
                Object.freeze({valid_utc: "2026-12-23T23:00:00Z", lon: -52.3, lat: 47.52, radius_km: 22}),
            ]),
        }),
        attribution: "Synthetic Avalon #709 fixture",
        uncertainty_note: "Simulated contact timing (±2 s); not a live prediction.",
    }),
    Object.freeze({
        event_id: "lunar-eclipse-sim",
        title: "Lunar eclipse · local phase fixture (#709)",
        event_class: "lunar-eclipse",
        category: "eclipse",
        evidence_kind: "simulation",
        evidence_label: "Simulation (#709 fixture)",
        valid_start_utc: "2026-12-24T17:58:00Z",
        valid_end_utc: "2026-12-24T18:06:00Z",
        arrival_utc: "2026-12-24T17:30:00Z",
        observe_start_utc: "2026-12-24T17:58:00Z",
        setup_seconds: 1680,
        outbound_seconds: 1800,
        is_drive: true,
        contact_uncertainty_seconds: 5,
        altitude_uncertainty_deg: 0.2,
        horizon_status: "below-horizon",
        phases: Object.freeze([
            Object.freeze({phase: "penumbral", start_utc: "2026-12-24T17:59:00Z", end_utc: "2026-12-24T18:05:00Z", horizon: "below-horizon"}),
        ]),
        attribution: "Synthetic Avalon #709 lunar fixture",
        uncertainty_note: "Synthetic local phase & mathematical horizon check (±0.2°).",
    }),
    Object.freeze({
        event_id: "aurora-ovation-expired-sim",
        title: "Aurora · NOAA OVATION (expired example)",
        event_class: "aurora",
        category: "aurora",
        evidence_kind: "retained",
        evidence_label: "Expired OVATION snapshot",
        provider_id: "swpc-ovation",
        valid_start_utc: "2026-12-22T16:25:00Z",
        valid_end_utc: "2026-12-22T16:55:00Z",
        observed_utc: "2026-12-22T16:20:00Z",
        received_utc: "2026-12-22T16:22:00Z",
        expires_utc: "2026-12-22T16:55:00Z",
        recheck_utc: "2026-12-23T21:30:00Z",
        northern_sector: Object.freeze({azimuth_deg: 0, spread_deg: 45, activity_index: 4}),
        sectors: Object.freeze([
            Object.freeze({height_km: 110, azimuth_deg: 355, altitude_deg: 12.5, compass_sector: "N"}),
            Object.freeze({height_km: 200, azimuth_deg: 355, altitude_deg: 22.0, compass_sector: "N"}),
            Object.freeze({height_km: 230, azimuth_deg: 355, altitude_deg: 25.0, compass_sector: "N"}),
        ]),
        attribution: "NOAA/NWS Space Weather Prediction Center (retained/expired test record)",
        uncertainty_note: "OVATION short-term 30 min product; expired activity must remain hidden.",
    }),
    Object.freeze({
        event_id: "jupiter-bearing-sim",
        title: "Jupiter · target bearing vector (Jan 2027)",
        event_class: "planet",
        category: "planets",
        evidence_kind: "simulation",
        evidence_label: "Computed reference (simulated bearing)",
        valid_start_utc: "2027-01-10T01:00:00Z",
        valid_end_utc: "2027-01-10T03:00:00Z",
        arrival_utc: "2027-01-10T00:30:00Z",
        observe_start_utc: "2027-01-10T01:00:00Z",
        setup_seconds: 1800,
        outbound_seconds: 1800,
        is_drive: true,
        sky_track: Object.freeze([
            Object.freeze({valid_utc: "2027-01-10T01:00:00Z", azimuth_deg: 118.4, altitude_deg: 34.2}),
            Object.freeze({valid_utc: "2027-01-10T02:00:00Z", azimuth_deg: 136.8, altitude_deg: 43.7}),
            Object.freeze({valid_utc: "2027-01-10T03:00:00Z", azimuth_deg: 158.2, altitude_deg: 49.5}),
        ]),
        uncertainty_deg: 0.05,
        attribution: "Synthetic Horizons-style bearing fixture",
        uncertainty_note: "Airless topocentric azimuth/altitude (±0.05°).",
    }),
    Object.freeze({
        event_id: "meteor-radiant-sim",
        title: "Meteor shower · radiant direction fixture (#711)",
        event_class: "radiant",
        category: "meteor_shower",
        evidence_kind: "simulation",
        evidence_label: "Simulation (#711 fixture)",
        valid_start_utc: "2027-01-10T01:00:00Z",
        valid_end_utc: "2027-01-10T05:00:00Z",
        sky_track: Object.freeze([
            Object.freeze({valid_utc: "2027-01-10T01:00:00Z", azimuth_deg: 38.0, altitude_deg: 21.0}),
            Object.freeze({valid_utc: "2027-01-10T05:00:00Z", azimuth_deg: 56.0, altitude_deg: 48.0}),
        ]),
        uncertainty_deg: 2.0,
        attribution: "Synthetic meteor radiant fixture",
        uncertainty_note: "Radiant direction ±2°; meteors appear across the sky, not only at the radiant.",
    }),
    Object.freeze({
        event_id: "comet-bearing-sim",
        title: "Comet · target bearing fixture (#711)",
        event_class: "comet",
        category: "comet",
        evidence_kind: "simulation",
        evidence_label: "Simulation (#711 fixture)",
        valid_start_utc: "2027-01-10T00:00:00Z",
        valid_end_utc: "2027-01-10T03:00:00Z",
        sky_track: Object.freeze([
            Object.freeze({valid_utc: "2027-01-10T00:00:00Z", azimuth_deg: 282.5, altitude_deg: 18.0}),
            Object.freeze({valid_utc: "2027-01-10T03:00:00Z", azimuth_deg: 304.0, altitude_deg: 11.5}),
        ]),
        uncertainty_deg: 0.5,
        attribution: "Synthetic comet fixture",
        uncertainty_note: "Simulated airless bearing (±0.5°).",
    }),
    Object.freeze({
        event_id: "occultation-track-sim",
        title: "Occultation · shadow track fixture (#712)",
        event_class: "occultation",
        category: "occultation",
        evidence_kind: "simulation",
        evidence_label: "Simulation (#712 fixture)",
        valid_start_utc: "2027-01-10T01:00:00Z",
        valid_end_utc: "2027-01-10T02:00:00Z",
        track: Object.freeze([
            Object.freeze({valid_utc: "2027-01-10T01:00:00Z", lon: -53.9, lat: 47.62}),
            Object.freeze({valid_utc: "2027-01-10T01:30:00Z", lon: -53.1, lat: 47.50}),
            Object.freeze({valid_utc: "2027-01-10T02:00:00Z", lon: -52.3, lat: 47.38}),
        ]),
        timing_uncertainty_seconds: 1.5,
        attribution: "Synthetic #712 occultation fixture",
        uncertainty_note: "Single realization (±1.5 s timing uncertainty).",
    }),
]);

function deepFreezeClone(value) {
    if (value === null || typeof value !== "object") return value;
    const copy = structuredClone(value);
    const freezeAll = obj => {
        if (obj && typeof obj === "object") {
            Object.freeze(obj);
            for (const val of Object.values(obj)) freezeAll(val);
        }
        return obj;
    };
    return freezeAll(copy);
}

/** Strictly parse an ISO 8601 timestamp with explicit UTC or offset into epoch ms. */
export function parseStrictUtcMs(value, label = "timestamp") {
    if (typeof value !== "string" || !value.trim()) return null;
    const text = value.trim();
    if (!/(Z|[+-]\d{2}:\d{2})$/i.test(text)) {
        return null;
    }
    const ms = Date.parse(text);
    return Number.isFinite(ms) ? ms : null;
}

/** Format epoch ms as canonical UTC ISO string without trailing .000. */
export function formatUtcIso(ms) {
    if (!Number.isFinite(ms)) return null;
    return new Date(ms).toISOString().replace(".000Z", "Z");
}

/** Format epoch ms or ISO string in America/St_Johns with explicit zone/offset. */
export function formatStJohns(input, {compact = false} = {}) {
    const ms = typeof input === "number" ? input : parseStrictUtcMs(input);
    if (!Number.isFinite(ms)) return "Unavailable";
    const formatter = compact ? stJohnsCompactFormatter : stJohnsFormatter;
    return formatter.format(new Date(ms));
}

function compassLabel(azimuthDeg) {
    if (!Number.isFinite(azimuthDeg)) return null;
    const norm = ((azimuthDeg % 360) + 360) % 360;
    return COMPASS_POINTS[Math.floor((norm + 22.5) / 45) % 8];
}

function el(tag, props = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
        if (k === "className") node.className = v;
        else if (k === "textContent") node.textContent = v;
        else if (k === "hidden") node.hidden = Boolean(v);
        else if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    }
    for (const child of children) {
        if (child !== null && child !== undefined) node.append(child);
    }
    return node;
}

/** Normalize an event or observing plan into a unified event-class key. */
export function normalizeEventClass(input) {
    const raw = String(
        input?.event_class ??
        input?.event?.event_class ??
        input?.target_id ??
        input?.event?.target_id ??
        input?.category ??
        "",
    ).toLowerCase().trim();
    const targetId = String(input?.target_id ?? input?.event?.target_id ?? "").toLowerCase().trim();
    if (raw === "solar-eclipse" || targetId === "solar-eclipse" || targetId.includes("solar-eclipse")) return "solar-eclipse";
    if (raw === "lunar-eclipse" || targetId === "lunar-eclipse" || targetId.includes("lunar-eclipse")) return "lunar-eclipse";
    if (raw === "eclipse") return targetId.includes("lunar") ? "lunar-eclipse" : "solar-eclipse";
    if (raw === "aurora" || targetId.includes("aurora")) return "aurora";
    if (raw === "radiant" || raw === "meteor_shower" || raw === "meteor-shower") return "radiant";
    if (raw === "comet" || targetId.includes("comet")) return "comet";
    if (raw === "occultation" || targetId.includes("occult")) return "occultation";
    if (raw === "illuminated-pass" || raw === "satellite_pass" || raw === "satellite-pass") return "illuminated-pass";
    if (raw === "field" || raw === "deep_sky" || raw === "deep-sky" || raw === "moon-dark-sky" || raw === "moon_dark_sky" || raw === "custom") return "field";
    if (raw === "planet" || raw === "planets" || targetId === "jupiter" || targetId === "moon") return "planet";
    return "field";
}

/**
 * Compute setup/arrival/observe/end bounds for a plan or event.
 * Design A rule: default to ARRIVAL for a drive trip, else observe start.
 */
export function computeTimelineBounds(eventOrPlan, {setupSeconds = null, travelSeconds = null} = {}) {
    if (!eventOrPlan || typeof eventOrPlan !== "object") {
        return {
            valid: false,
            isDrive: false,
            arrivalUtc: null,
            setupStartUtc: null,
            setupEndUtc: null,
            observeStartUtc: null,
            observeEndUtc: null,
            eventStartUtc: null,
            eventEndUtc: null,
            defaultInstantUtc: null,
        };
    }

    const startRaw =
        eventOrPlan.interval?.start_utc ??
        eventOrPlan.observe_start_utc ??
        eventOrPlan.valid_start_utc ??
        null;
    const endRaw =
        eventOrPlan.interval?.end_utc ??
        eventOrPlan.observe_end_utc ??
        eventOrPlan.valid_end_utc ??
        null;
    const eventStartRaw = eventOrPlan.valid_start_utc ?? startRaw;
    const eventEndRaw = eventOrPlan.valid_end_utc ?? endRaw;

    const startMs = parseStrictUtcMs(startRaw);
    const endMs = parseStrictUtcMs(endRaw);
    const eventStartMs = parseStrictUtcMs(eventStartRaw);
    const eventEndMs = parseStrictUtcMs(eventEndRaw);
    if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs < startMs) {
        return {
            valid: false,
            isDrive: false,
            arrivalUtc: null,
            setupStartUtc: null,
            setupEndUtc: null,
            observeStartUtc: null,
            observeEndUtc: null,
            eventStartUtc: null,
            eventEndUtc: null,
            defaultInstantUtc: null,
        };
    }

    const explicitSetup = Number.isFinite(setupSeconds)
        ? setupSeconds
        : Number.isFinite(eventOrPlan.setup_seconds)
            ? eventOrPlan.setup_seconds
            : Number.isFinite(eventOrPlan.observer?.setup_seconds)
                ? eventOrPlan.observer.setup_seconds
                : 0;
    const outbound = Number.isFinite(travelSeconds)
        ? travelSeconds
        : Number.isFinite(eventOrPlan.outbound_seconds)
            ? eventOrPlan.outbound_seconds
            : Number.isFinite(eventOrPlan.observer?.max_outbound_drive_seconds)
                ? eventOrPlan.observer.max_outbound_drive_seconds
                : 0;
    const explicitArrivalMs = parseStrictUtcMs(eventOrPlan.arrival_utc);
    const isDrive = Boolean(
        eventOrPlan.is_drive === true ||
        outbound > 0 ||
        Number.isFinite(explicitArrivalMs),
    );

    const observeStartMs = parseStrictUtcMs(eventOrPlan.observe_start_utc) ?? startMs;
    const observeEndMs = endMs;
    let arrivalMs = null;
    if (Number.isFinite(explicitArrivalMs)) {
        arrivalMs = explicitArrivalMs;
    } else if (isDrive) {
        arrivalMs = explicitSetup > 0 ? observeStartMs - explicitSetup * 1000 : observeStartMs - 1800 * 1000;
    } else {
        arrivalMs = explicitSetup > 0 ? observeStartMs - explicitSetup * 1000 : observeStartMs;
    }
    const setupStartMs = arrivalMs;
    const setupEndMs = observeStartMs;
    const defaultMs = isDrive ? arrivalMs : observeStartMs;

    return {
        valid: true,
        isDrive,
        arrivalUtc: formatUtcIso(arrivalMs),
        setupStartUtc: formatUtcIso(setupStartMs),
        setupEndUtc: formatUtcIso(setupEndMs),
        observeStartUtc: formatUtcIso(observeStartMs),
        observeEndUtc: formatUtcIso(observeEndMs),
        eventStartUtc: formatUtcIso(eventStartMs ?? startMs),
        eventEndUtc: formatUtcIso(eventEndMs ?? endMs),
        defaultInstantUtc: formatUtcIso(defaultMs),
    };
}

/**
 * Evaluate whether selectedUtc has an EXACT weather forecast match in weatherInstants.
 * CRITICAL ADR 0001/0002: NEVER clamps to nearest forecast hour and NEVER fabricates weather.
 */
export function evaluateWeatherCoverageGap(selectedUtc, weatherInstants = []) {
    const selectedMs = parseStrictUtcMs(selectedUtc);
    const normalized = Array.isArray(weatherInstants)
        ? weatherInstants.map(t => ({iso: typeof t === "string" ? t : formatUtcIso(t), ms: parseStrictUtcMs(t)})).filter(x => Number.isFinite(x.ms))
        : [];
    if (!Number.isFinite(selectedMs)) {
        return {
            inCoverage: false,
            exactMatchIndex: -1,
            weatherValidUtc: null,
            weatherValidLocal: null,
            mode: "geometry-only",
            gapReason: "invalid_selected_instant",
            rangeStartUtc: normalized.length ? formatUtcIso(normalized[0].ms) : null,
            rangeEndUtc: normalized.length ? formatUtcIso(normalized.at(-1).ms) : null,
            clampedToNearestForecast: false,
            fabricatedWeather: false,
        };
    }
    if (normalized.length === 0) {
        return {
            inCoverage: false,
            exactMatchIndex: -1,
            weatherValidUtc: null,
            weatherValidLocal: null,
            mode: "geometry-only",
            gapReason: "no_weather_timeline",
            rangeStartUtc: null,
            rangeEndUtc: null,
            clampedToNearestForecast: false,
            fabricatedWeather: false,
        };
    }
    const minMs = Math.min(...normalized.map(x => x.ms));
    const maxMs = Math.max(...normalized.map(x => x.ms));
    const exactIdx = normalized.findIndex(x => x.ms === selectedMs);
    if (exactIdx >= 0) {
        const matchedIso = formatUtcIso(normalized[exactIdx].ms);
        return {
            inCoverage: true,
            exactMatchIndex: exactIdx,
            weatherValidUtc: matchedIso,
            weatherValidLocal: formatStJohns(normalized[exactIdx].ms),
            mode: "weather-and-geometry",
            gapReason: null,
            rangeStartUtc: formatUtcIso(minMs),
            rangeEndUtc: formatUtcIso(maxMs),
            clampedToNearestForecast: false,
            fabricatedWeather: false,
        };
    }
    const gapReason = selectedMs < minMs
        ? "before_weather_coverage"
        : selectedMs > maxMs
            ? "beyond_weather_coverage"
            : "missing_forecast_hour";
    return {
        inCoverage: false,
        exactMatchIndex: -1,
        weatherValidUtc: null,
        weatherValidLocal: null,
        mode: "geometry-only",
        gapReason,
        rangeStartUtc: formatUtcIso(minMs),
        rangeEndUtc: formatUtcIso(maxMs),
        clampedToNearestForecast: false,
        fabricatedWeather: false,
    };
}

/** Format selected instant and actual weather valid time side-by-side without clamping. */
export function formatSideBySideTimes(selectedUtc, coverage) {
    const selectedMs = parseStrictUtcMs(selectedUtc);
    const aligned = Boolean(
        coverage?.inCoverage &&
        Number.isFinite(selectedMs) &&
        parseStrictUtcMs(coverage.weatherValidUtc) === selectedMs,
    );
    return {
        selectedUtc: Number.isFinite(selectedMs) ? formatUtcIso(selectedMs) : null,
        selectedLocal: Number.isFinite(selectedMs) ? formatStJohns(selectedMs) : "Unavailable",
        weatherValidUtc: aligned ? coverage.weatherValidUtc : null,
        weatherValidLocal: aligned ? coverage.weatherValidLocal : null,
        aligned,
        statusLabel: aligned
            ? `Aligned · ${coverage.weatherValidLocal} (${coverage.weatherValidUtc})`
            : "Weather valid: Unavailable (outside coverage — not clamped)",
        clampedToNearestForecast: false,
    };
}

/** Position an instant relative to the active scrubber range for rendering bounds. */
export function computeTimelinePercent(instantUtc, rangeStartUtc, rangeEndUtc) {
    const t = parseStrictUtcMs(instantUtc);
    const a = parseStrictUtcMs(rangeStartUtc);
    const b = parseStrictUtcMs(rangeEndUtc);
    if (!Number.isFinite(t) || !Number.isFinite(a) || !Number.isFinite(b) || b <= a) {
        return {pct: null, clamped: false, position: "unknown"};
    }
    if (t < a) return {pct: 0, clamped: true, position: "before"};
    if (t > b) return {pct: 100, clamped: true, position: "after"};
    return {pct: ((t - a) / (b - a)) * 100, clamped: false, position: "inside"};
}

/** Classify a cloud grid cell so missing/masked cells NEVER look like 0% clear sky. */
export function classifyCloudCell(cell) {
    if (!cell || typeof cell !== "object") return "missing";
    if (cell.masked === true) return "missing";
    if (cell.value === null || cell.value === undefined) return "missing";
    if (typeof cell.value !== "number" || !Number.isFinite(cell.value)) return "missing";
    if (cell.value < 0 || cell.value > 100) return "invalid";
    if (cell.value === 0) return "clear-zero";
    return "cloudy";
}

/** Build a single-model cloud field legend distinguishing missing cells from 0% clear. */
export function buildCloudLegendDescriptor({
    active = false,
    model = null,
    level = "cloud",
    cells = null,
    weatherValidUtc = null,
    inCoverage = false,
} = {}) {
    const modelLabel = model === "wn" ? "WeatherNext 3" : model === "hr" ? "HRDPS" : model ? String(model) : "Unavailable";
    const levelLabel = {cloud: "Total cloud", low: "Low cloud", mid: "Middle cloud", high: "High cloud"}[level] ?? "Cloud cover";
    let clearZeroCount = 0;
    let cloudyCount = 0;
    let missingCount = 0;
    let invalidCount = 0;
    if (inCoverage && Array.isArray(cells)) {
        for (const c of cells) {
            const cls = classifyCloudCell(c);
            if (cls === "clear-zero") clearZeroCount++;
            else if (cls === "cloudy") cloudyCount++;
            else if (cls === "invalid") invalidCount++;
            else missingCount++;
        }
    }
    return {
        active: Boolean(active),
        oneModelPerVariable: true,
        variable: "cloud_cover",
        model: model ?? null,
        modelLabel,
        level,
        levelLabel,
        inCoverage: Boolean(inCoverage),
        weatherValidUtc: inCoverage ? weatherValidUtc : null,
        clearZeroCount,
        cloudyCount,
        missingCount,
        invalidCount,
        distinguishesMissingFromZero: true,
        entries: CLOUD_LEGEND_ENTRIES,
        summaryText: !active
            ? "Cloud field hidden"
            : !inCoverage
                ? `${levelLabel} · ${modelLabel} · Outside weather coverage (no cells fabricated)`
                : `${levelLabel} · ${modelLabel} · ${clearZeroCount} clear (0%), ${cloudyCount} cloudy, ${missingCount} missing`,
    };
}

/**
 * Compare home and all candidate pins at the EXACT SAME absolute UTC instant.
 * Never mixes hours across sites and never fabricates cloud values out of coverage.
 */
export function comparePinsAtInstant({
    selectedUtc,
    sites = [],
    coverage = null,
    cloudModel = null,
    cloudFrame = null,
} = {}) {
    const selectedMs = parseStrictUtcMs(selectedUtc);
    const aligned = Boolean(
        coverage?.inCoverage &&
        Number.isFinite(selectedMs) &&
        parseStrictUtcMs(coverage.weatherValidUtc) === selectedMs,
    );
    const frameValidMs = parseStrictUtcMs(cloudFrame?.valid ?? cloudFrame?.valid_utc);
    const frameAligned = aligned && (!Number.isFinite(frameValidMs) || frameValidMs === selectedMs);
    const rows = sites.map(site => {
        const siteId = site.id ?? site.siteId ?? site.presetId;
        const label = site.label ?? siteId;
        if (!frameAligned || !cloudFrame || !Array.isArray(cloudFrame.cells)) {
            return {
                siteId,
                label,
                comparedAtUtc: Number.isFinite(selectedMs) ? formatUtcIso(selectedMs) : null,
                weatherValidUtc: null,
                status: aligned ? "missing" : "outside_coverage",
                cloudPercent: null,
                cellClass: "missing",
                model: cloudModel ?? null,
                display: aligned ? "Missing" : "— (no weather)",
            };
        }
        const keyMap = cloudFrame.sites ?? {};
        const cellIdx = keyMap[siteId] ?? keyMap[siteId?.replace("-", "")] ?? keyMap[site.presetId];
        const cell = cloudFrame.cells.find(c => c.index === cellIdx);
        const cls = classifyCloudCell(cell);
        if (cls === "missing" || cls === "invalid") {
            return {
                siteId,
                label,
                comparedAtUtc: formatUtcIso(selectedMs),
                weatherValidUtc: coverage.weatherValidUtc,
                status: cls === "invalid" ? "invalid" : "missing",
                cloudPercent: null,
                cellClass: cls,
                model: cloudModel ?? null,
                display: cls === "invalid" ? "Invalid" : "Missing",
            };
        }
        return {
            siteId,
            label,
            comparedAtUtc: formatUtcIso(selectedMs),
            weatherValidUtc: coverage.weatherValidUtc,
            status: cls === "clear-zero" ? "clear-zero" : "available",
            cloudPercent: cell.value,
            cellClass: cls,
            model: cloudModel ?? null,
            display: cls === "clear-zero" ? "0.0% (clear)" : `${cell.value.toFixed(1)}%`,
        };
    });
    return {
        comparedAtUtc: Number.isFinite(selectedMs) ? formatUtcIso(selectedMs) : null,
        comparedAtLocal: Number.isFinite(selectedMs) ? formatStJohns(selectedMs) : "Unavailable",
        weatherValidUtc: frameAligned ? coverage.weatherValidUtc : null,
        sameInstantGuaranteed: true,
        rows,
    };
}

function interpolateTimedGeoPoint(track, selectedMs) {
    if (!Array.isArray(track) || track.length === 0 || !Number.isFinite(selectedMs)) return null;
    const pts = track
        .map(p => ({...p, ms: parseStrictUtcMs(p.valid_utc)}))
        .filter(p => Number.isFinite(p.ms) && Number.isFinite(p.lon) && Number.isFinite(p.lat))
        .sort((a, b) => a.ms - b.ms);
    if (!pts.length) return null;
    if (selectedMs < pts[0].ms || selectedMs > pts.at(-1).ms) return null;
    if (pts.length === 1) return pts[0];
    for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i];
        const b = pts[i + 1];
        if (selectedMs === a.ms) {
            return {
                valid_utc: formatUtcIso(selectedMs),
                lon: a.lon,
                lat: a.lat,
                radius_km: a.radius_km ?? null,
                interpolated: false,
            };
        }
        if (selectedMs === b.ms) {
            return {
                valid_utc: formatUtcIso(selectedMs),
                lon: b.lon,
                lat: b.lat,
                radius_km: b.radius_km ?? null,
                interpolated: false,
            };
        }
        if (selectedMs > a.ms && selectedMs < b.ms) {
            const span = b.ms - a.ms;
            const t = span > 0 ? (selectedMs - a.ms) / span : 0;
            const radiusKm = Number.isFinite(a.radius_km) && Number.isFinite(b.radius_km)
                ? a.radius_km + (b.radius_km - a.radius_km) * t
                : a.radius_km ?? b.radius_km ?? null;
            return {
                valid_utc: formatUtcIso(selectedMs),
                lon: a.lon + (b.lon - a.lon) * t,
                lat: a.lat + (b.lat - a.lat) * t,
                radius_km: radiusKm,
                interpolated: span > 0 && t > 0 && t < 1,
            };
        }
    }
    return null;
}

function interpolateTimedSkyPoint(track, selectedMs) {
    if (!Array.isArray(track) || track.length === 0 || !Number.isFinite(selectedMs)) return null;
    const pts = track
        .map(p => ({...p, ms: parseStrictUtcMs(p.valid_utc)}))
        .filter(p => Number.isFinite(p.ms) && Number.isFinite(p.azimuth_deg) && Number.isFinite(p.altitude_deg))
        .sort((a, b) => a.ms - b.ms);
    if (!pts.length) return null;
    if (selectedMs < pts[0].ms || selectedMs > pts.at(-1).ms) return null;
    if (pts.length === 1) return pts[0];
    for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i];
        const b = pts[i + 1];
        if (selectedMs === a.ms) {
            return {
                valid_utc: formatUtcIso(selectedMs),
                azimuth_deg: a.azimuth_deg,
                altitude_deg: a.altitude_deg,
                compass: compassLabel(a.azimuth_deg),
                interpolated: false,
            };
        }
        if (selectedMs === b.ms) {
            return {
                valid_utc: formatUtcIso(selectedMs),
                azimuth_deg: b.azimuth_deg,
                altitude_deg: b.altitude_deg,
                compass: compassLabel(b.azimuth_deg),
                interpolated: false,
            };
        }
        if (selectedMs > a.ms && selectedMs < b.ms) {
            const span = b.ms - a.ms;
            const t = span > 0 ? (selectedMs - a.ms) / span : 0;
            const deltaAz = (((b.azimuth_deg - a.azimuth_deg) + 540) % 360) - 180;
            const az = (((a.azimuth_deg + deltaAz * t) % 360) + 360) % 360;
            const alt = a.altitude_deg + (b.altitude_deg - a.altitude_deg) * t;
            return {
                valid_utc: formatUtcIso(selectedMs),
                azimuth_deg: az,
                altitude_deg: alt,
                compass: compassLabel(az),
                interpolated: span > 0 && t > 0 && t < 1,
            };
        }
    }
    return null;
}

function baseOverlayMeta(event, eventClass) {
    const evidenceKind = event?.evidence_kind ?? "unknown";
    return {
        eventId: event?.event_id ?? event?.id ?? "unknown-event",
        title: event?.title ?? event?.event?.target_id ?? eventClass,
        eventClass,
        evidence_kind: evidenceKind,
        evidenceLabel: event?.evidence_label ?? evidenceKind,
        attribution: event?.attribution ?? null,
        uncertaintyLabel: event?.uncertainty_note ?? null,
        probability_claim_status: PROBABILITY_CLAIM_STATUS,
        silent_fallback_permitted: SILENT_FALLBACK_PERMITTED,
    };
}

/** Build solar eclipse overlay distinguishing partial, annular, and total visibility. */
export function buildSolarEclipseOverlay(event, selectedUtc) {
    const meta = baseOverlayMeta(event, "solar-eclipse");
    const selectedMs = parseStrictUtcMs(selectedUtc);
    const contacts = event?.contacts && typeof event.contacts === "object" ? event.contacts : {};
    const c1 = parseStrictUtcMs(contacts.C1);
    const c2 = parseStrictUtcMs(contacts.C2);
    const maxMs = parseStrictUtcMs(contacts.MAX);
    const c3 = parseStrictUtcMs(contacts.C3);
    const c4 = parseStrictUtcMs(contacts.C4);
    const rawCentral = String(event?.central_type ?? "unknown").toLowerCase();
    const centralType = ["partial", "annular", "total"].includes(rawCentral) ? rawCentral : "unknown";

    let activePhase = "unknown";
    if (Number.isFinite(selectedMs) && Number.isFinite(c1) && Number.isFinite(c4)) {
        if (selectedMs < c1) activePhase = "before-contact";
        else if (selectedMs > c4) activePhase = "after-contact";
        else if (centralType === "total" && Number.isFinite(c2) && Number.isFinite(c3) && selectedMs >= c2 && selectedMs <= c3) {
            activePhase = "totality";
        } else if (centralType === "annular" && Number.isFinite(c2) && Number.isFinite(c3) && selectedMs >= c2 && selectedMs <= c3) {
            activePhase = "annularity";
        } else if (Number.isFinite(maxMs) && Math.abs(selectedMs - maxMs) <= 60_000) {
            activePhase = "maximum";
        } else {
            activePhase = "partial";
        }
    }

    const path = event?.path ?? {};
    const hasLimits = Array.isArray(path.north_limit) && path.north_limit.length >= 2 &&
        Array.isArray(path.south_limit) && path.south_limit.length >= 2;
    const hasCentreline = Array.isArray(path.centreline) && path.centreline.length >= 2;
    const shadowMarker = interpolateTimedGeoPoint(path.shadow_track, selectedMs);
    const unavailableGeometry = [];
    if (!hasLimits) unavailableGeometry.push("path_limits");
    if (!hasCentreline) unavailableGeometry.push("centreline");
    if (!shadowMarker) unavailableGeometry.push("shadow_position_at_instant");
    if (!Object.keys(contacts).length) unavailableGeometry.push("site_contacts");

    const siteVisibility = {};
    for (const [siteId, info] of Object.entries(event?.site_visibility ?? {})) {
        const vis = String(info?.visibility ?? "unknown").toLowerCase();
        siteVisibility[siteId] = {
            visibility: ["partial", "annular", "total", "none"].includes(vis) ? vis : "unknown",
            maxObscurationFraction: Number.isFinite(info?.max_obscuration_fraction) ? info.max_obscuration_fraction : null,
        };
    }

    const uncertainty = Number.isFinite(event?.contact_uncertainty_seconds)
        ? `±${event.contact_uncertainty_seconds} s contact uncertainty`
        : meta.uncertaintyLabel ?? "Contact uncertainty unavailable";

    return {
        ...meta,
        overlayVisible: hasLimits || hasCentreline || Boolean(shadowMarker) || Object.keys(contacts).length > 0,
        status: centralType === "unknown" && unavailableGeometry.length >= 3 ? "unavailable" : "available",
        centralType,
        activePhase,
        contacts: Object.entries(contacts).map(([code, utc]) => ({
            code,
            utc,
            local: formatStJohns(utc, {compact: true}),
        })),
        pathLimits: hasLimits ? {north: path.north_limit, south: path.south_limit} : null,
        centreline: hasCentreline ? path.centreline : null,
        shadowMarker,
        siteVisibility,
        uncertaintyLabel: uncertainty,
        unavailableGeometry,
        summaryText: `${centralType === "unknown" ? "Solar eclipse" : `${centralType[0].toUpperCase()}${centralType.slice(1)} solar eclipse`} · phase: ${activePhase}${unavailableGeometry.length ? ` · missing: ${unavailableGeometry.join(", ")}` : ""}`,
    };
}

/** Build lunar eclipse overlay with local phase and horizon visibility indicator. */
export function buildLunarEclipseOverlay(event, selectedUtc) {
    const meta = baseOverlayMeta(event, "lunar-eclipse");
    const selectedMs = parseStrictUtcMs(selectedUtc);
    const phases = Array.isArray(event?.phases) ? event.phases : [];
    let localPhase = "outside-eclipse";
    let horizonStatus = event?.horizon_status ?? "unknown";
    let activeInterval = null;
    if (!phases.length) {
        localPhase = "unknown";
    } else if (Number.isFinite(selectedMs)) {
        for (const p of phases) {
            const a = parseStrictUtcMs(p.start_utc);
            const b = parseStrictUtcMs(p.end_utc);
            if (Number.isFinite(a) && Number.isFinite(b) && selectedMs >= a && selectedMs <= b) {
                localPhase = p.phase ?? "unknown";
                if (p.horizon) horizonStatus = p.horizon;
                activeInterval = {start_utc: p.start_utc, end_utc: p.end_utc};
                break;
            }
        }
    }
    const unavailableGeometry = [];
    if (!phases.length) unavailableGeometry.push("lunar_phase_intervals");
    if (horizonStatus === "unknown") unavailableGeometry.push("horizon_visibility");

    const parts = [];
    if (Number.isFinite(event?.contact_uncertainty_seconds)) parts.push(`±${event.contact_uncertainty_seconds} s`);
    if (Number.isFinite(event?.altitude_uncertainty_deg)) parts.push(`±${event.altitude_uncertainty_deg}° alt`);
    const uncertaintyLabel = parts.length ? parts.join(" · ") : meta.uncertaintyLabel ?? "Uncertainty unavailable";

    return {
        ...meta,
        overlayVisible: phases.length > 0 || horizonStatus !== "unknown",
        status: phases.length ? "available" : "unavailable",
        localPhase,
        horizonStatus,
        activeInterval,
        phases: phases.map(p => ({
            phase: p.phase ?? "unknown",
            start_utc: p.start_utc,
            end_utc: p.end_utc,
            start_local: formatStJohns(p.start_utc, {compact: true}),
            end_local: formatStJohns(p.end_utc, {compact: true}),
            horizon: p.horizon ?? horizonStatus,
        })),
        uncertaintyLabel,
        unavailableGeometry,
        summaryText: `Lunar eclipse · phase: ${localPhase} · horizon: ${horizonStatus}`,
    };
}

/**
 * Build NOAA OVATION aurora overlay.
 * CRITICAL: hides EXPIRED activity and displays explicit recheck time!
 */
export function buildAuroraOverlay(event, selectedUtc, {referenceNowUtc = null} = {}) {
    const meta = baseOverlayMeta(event, "aurora");
    const selectedMs = parseStrictUtcMs(selectedUtc);
    const refMs = parseStrictUtcMs(referenceNowUtc) ?? selectedMs;
    const expiresMs = parseStrictUtcMs(event?.expires_utc);
    const validEndMs = parseStrictUtcMs(event?.valid_end_utc);
    const observedMs = parseStrictUtcMs(event?.observed_utc);
    const explicitRecheckMs = parseStrictUtcMs(event?.recheck_utc);
    const recheckMs = Number.isFinite(explicitRecheckMs)
        ? explicitRecheckMs
        : Number.isFinite(refMs)
            ? refMs + 30 * 60_000
            : null;
    const recheckUtc = Number.isFinite(recheckMs) ? formatUtcIso(recheckMs) : null;
    const recheckLocal = Number.isFinite(recheckMs) ? formatStJohns(recheckMs) : "Unavailable";

    const isExpired =
        (Number.isFinite(expiresMs) && Number.isFinite(refMs) && refMs >= expiresMs) ||
        (Number.isFinite(expiresMs) && Number.isFinite(selectedMs) && selectedMs >= expiresMs) ||
        (Number.isFinite(validEndMs) && Number.isFinite(selectedMs) && selectedMs > validEndMs);
    const hasFreshness = Number.isFinite(expiresMs) && Number.isFinite(observedMs);
    const hasSector = Boolean(event?.northern_sector || (Array.isArray(event?.sectors) && event.sectors.length > 0));

    if (isExpired) {
        return {
            ...meta,
            overlayVisible: false,
            expired: true,
            status: "expired",
            observedUtc: event?.observed_utc ?? null,
            expiresUtc: event?.expires_utc ?? null,
            recheckUtc,
            recheckLocal,
            northernSector: null,
            sectors: [],
            unavailableGeometry: ["expired_ovation_activity_hidden"],
            uncertaintyLabel: meta.uncertaintyLabel ?? "Expired NOAA OVATION snapshot hidden.",
            summaryText: `Aurora activity expired (hidden) · recheck ${recheckLocal} (${recheckUtc ?? "unknown"})`,
        };
    }

    if (!hasSector || !hasFreshness) {
        return {
            ...meta,
            overlayVisible: false,
            expired: false,
            status: "unavailable",
            observedUtc: event?.observed_utc ?? null,
            expiresUtc: event?.expires_utc ?? null,
            recheckUtc,
            recheckLocal,
            northernSector: null,
            sectors: [],
            unavailableGeometry: !hasSector ? ["viewing_sector"] : ["freshness_expiry"],
            uncertaintyLabel: meta.uncertaintyLabel ?? "OVATION freshness/expiry unavailable — activity hidden.",
            summaryText: `Aurora unavailable (missing ${!hasSector ? "sector" : "expiry"}) · recheck ${recheckLocal}`,
        };
    }

    return {
        ...meta,
        overlayVisible: true,
        expired: false,
        status: "available",
        observedUtc: event.observed_utc,
        observedLocal: formatStJohns(event.observed_utc),
        expiresUtc: event.expires_utc,
        expiresLocal: formatStJohns(event.expires_utc),
        recheckUtc,
        recheckLocal,
        northernSector: event.northern_sector ?? {
            azimuth_deg: event.sectors[0].azimuth_deg ?? 0,
            spread_deg: 45,
            activity_index: event.activity_index ?? null,
        },
        sectors: event.sectors ?? [],
        unavailableGeometry: [],
        uncertaintyLabel: meta.uncertaintyLabel ?? "NOAA OVATION short-term (~30 min) activity.",
        summaryText: `Aurora · OVATION active until ${formatStJohns(event.expires_utc, {compact: true})} · northern sector`,
    };
}

/** Build bearing vector & altitude overlay for planets, comets, deep-sky fields, and meteor radiants. */
export function buildBearingOverlay(event, selectedUtc, eventClass) {
    const meta = baseOverlayMeta(event, eventClass);
    const selectedMs = parseStrictUtcMs(selectedUtc);
    const pt = interpolateTimedSkyPoint(event?.sky_track, selectedMs);
    const unavailableGeometry = [];
    if (!pt) unavailableGeometry.push("sky_track_at_instant");
    const horizonStatus = !pt
        ? "unknown"
        : pt.altitude_deg > 0
            ? "above-horizon"
            : "below-horizon";
    const kindLabel = {
        planet: "Target bearing",
        comet: "Comet bearing",
        field: "Field bearing",
        radiant: "Radiant direction",
    }[eventClass] ?? "Target bearing";

    const uncertaintyLabel = Number.isFinite(event?.uncertainty_deg)
        ? `±${event.uncertainty_deg}° bearing uncertainty`
        : meta.uncertaintyLabel ?? "Bearing uncertainty unavailable";

    return {
        ...meta,
        overlayVisible: Boolean(pt),
        status: pt ? "available" : "unavailable",
        kindLabel,
        isRadiant: eventClass === "radiant",
        azimuthDeg: pt?.azimuth_deg ?? null,
        altitudeDeg: pt?.altitude_deg ?? null,
        compass: pt?.compass ?? null,
        horizonStatus,
        uncertaintyLabel,
        unavailableGeometry,
        summaryText: pt
            ? `${kindLabel}: Az ${pt.azimuth_deg.toFixed(1)}° ${pt.compass} · Alt ${pt.altitude_deg.toFixed(1)}° (${horizonStatus})`
            : `${kindLabel}: unavailable at ${formatStJohns(selectedUtc, {compact: true})}`,
    };
}

/** Build time-resolved ground/shadow track overlay for occultations and illuminated passes. */
export function buildTrackOverlay(event, selectedUtc, eventClass) {
    const meta = baseOverlayMeta(event, eventClass);
    const selectedMs = parseStrictUtcMs(selectedUtc);
    const track = Array.isArray(event?.track)
        ? event.track.filter(p => Number.isFinite(p?.lon) && Number.isFinite(p?.lat))
        : [];
    const marker = interpolateTimedGeoPoint(track, selectedMs);
    const unavailableGeometry = [];
    if (track.length < 2) unavailableGeometry.push("time_resolved_track");
    if (track.length >= 2 && !marker) unavailableGeometry.push("position_at_instant");
    const uncertaintyLabel = Number.isFinite(event?.timing_uncertainty_seconds)
        ? `±${event.timing_uncertainty_seconds} s timing uncertainty`
        : meta.uncertaintyLabel ?? "Timing uncertainty unavailable";
    return {
        ...meta,
        overlayVisible: track.length >= 2,
        status: track.length >= 2 ? "available" : "unavailable",
        track: track.length >= 2 ? track : null,
        marker,
        uncertaintyLabel,
        unavailableGeometry,
        summaryText: track.length >= 2
            ? `${eventClass} track${marker ? ` · ${marker.lat.toFixed(2)}°N, ${Math.abs(marker.lon).toFixed(2)}°W` : " · outside instant"}`
            : `${eventClass}: time-resolved track unavailable`,
    };
}

/** Build the appropriate Design A map overlay descriptor for any event class. */
export function buildEventOverlay(event, selectedUtc, {referenceNowUtc = null} = {}) {
    if (!event || typeof event !== "object") {
        return {
            eventId: null,
            title: "No event selected",
            eventClass: null,
            evidence_kind: "unknown",
            overlayVisible: false,
            status: "unavailable",
            unavailableGeometry: ["no_event_selected"],
            uncertaintyLabel: null,
            probability_claim_status: PROBABILITY_CLAIM_STATUS,
            silent_fallback_permitted: SILENT_FALLBACK_PERMITTED,
            summaryText: "Select an event to inspect geometry on the map.",
        };
    }
    const eventClass = normalizeEventClass(event);
    if (eventClass === "solar-eclipse") return buildSolarEclipseOverlay(event, selectedUtc);
    if (eventClass === "lunar-eclipse") return buildLunarEclipseOverlay(event, selectedUtc);
    if (eventClass === "aurora") return buildAuroraOverlay(event, selectedUtc, {referenceNowUtc});
    if (eventClass === "occultation" || eventClass === "illuminated-pass") {
        return buildTrackOverlay(event, selectedUtc, eventClass);
    }
    return buildBearingOverlay(event, selectedUtc, eventClass);
}

/**
 * Headless state machine coordinating ONE synchronized timeline, independent
 * event/weather overlay toggles, distant-event check schedule, hide/restore,
 * and immutable observing window bounds.
 */
export function createEventTimelineController({
    fetchFn = typeof fetch === "function" ? fetch : null,
    scheduleUrl = "/avalon/weather/check-schedule",
    nowFn = () => new Date().toISOString().replace(".000Z", "Z"),
    weatherInstants = [],
} = {}) {
    const listeners = new Set();
    let activePlan = null;
    let activeEvent = null;
    let bounds = computeTimelineBounds(null);
    let instants = Array.isArray(weatherInstants) ? [...weatherInstants] : [];
    let selectedInstantUtc = null;
    let savedBeforeHideInstantUtc = null;
    let timelineVisible = true;
    let eventOverlayEnabled = true;
    let weatherOverlayEnabled = true;
    let cloudFieldEnabled = true;
    let weatherSchedule = null;
    let scheduleStatus = "idle";
    let scheduleSeq = 0;
    let scheduleAbort = null;
    let lastError = null;

    const emit = (reason = "update") => {
        const snapshot = getState();
        for (const fn of [...listeners]) fn(snapshot, {reason});
    };

    function getState() {
        const referenceNowUtc = nowFn();
        const coverage = evaluateWeatherCoverageGap(selectedInstantUtc, instants);
        const timeReadout = formatSideBySideTimes(selectedInstantUtc, coverage);
        const overlay = buildEventOverlay(activeEvent ?? activePlan, selectedInstantUtc, {referenceNowUtc});
        return {
            version: BRIDGE_VERSION,
            activePlan: activePlan ? deepFreezeClone(activePlan) : null,
            activeEvent: activeEvent ? deepFreezeClone(activeEvent) : null,
            bounds: {...bounds},
            selectedInstantUtc,
            selectedInstantLocal: selectedInstantUtc ? formatStJohns(selectedInstantUtc) : "Unavailable",
            savedBeforeHideInstantUtc,
            timelineVisible,
            eventOverlayEnabled,
            weatherOverlayEnabled,
            cloudFieldEnabled,
            coverage,
            timeReadout,
            overlay,
            weatherSchedule,
            scheduleStatus,
            lastError,
            singleTimelineEnforced: true,
            probability_claim_status: PROBABILITY_CLAIM_STATUS,
            silent_fallback_permitted: SILENT_FALLBACK_PERMITTED,
        };
    }

    function cancelSchedule() {
        scheduleSeq++;
        if (scheduleAbort) {
            scheduleAbort.abort();
            scheduleAbort = null;
        }
    }

    async function fetchScheduleForActiveEvent({offline = false} = {}) {
        const target = activeEvent ?? activePlan;
        if (!target || !fetchFn) {
            weatherSchedule = null;
            scheduleStatus = "unavailable";
            emit("schedule_unavailable");
            return null;
        }
        const b = bounds;
        if (!b.valid) {
            weatherSchedule = null;
            scheduleStatus = "unavailable";
            emit("schedule_invalid_bounds");
            return null;
        }
        cancelSchedule();
        const seq = ++scheduleSeq;
        const controller = new AbortController();
        scheduleAbort = controller;
        scheduleStatus = "loading";
        lastError = null;
        emit("schedule_loading");
        try {
            const payload = {
                event_id: target.event_id ?? target.event?.event_id ?? "event",
                event_class: (() => {
                    const c = normalizeEventClass(target);
                    if (c === "solar-eclipse" || c === "lunar-eclipse") return "eclipse";
                    if (c === "illuminated-pass" || c === "occultation") return c;
                    return c;
                })(),
                valid_start_utc: b.eventStartUtc,
                valid_end_utc: b.eventEndUtc,
                now_utc: nowFn(),
                decision_cutoff_utc: target.decision_cutoff?.cutoff_utc ?? nowFn(),
                site_ids: ["st-johns", "whitbourne"],
                offline: Boolean(offline),
            };
            const resp = await fetchFn(scheduleUrl, {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify(payload),
                signal: controller.signal,
            });
            if (seq !== scheduleSeq) return null;
            if (!resp.ok) {
                weatherSchedule = null;
                scheduleStatus = "unavailable";
                lastError = `Schedule unavailable (HTTP ${resp.status})`;
                emit("schedule_error");
                return null;
            }
            const data = await resp.json();
            if (seq !== scheduleSeq) return null;
            weatherSchedule = data;
            scheduleStatus = data?.state ?? "available";
            emit("schedule_loaded");
            return data;
        } catch (err) {
            if (seq !== scheduleSeq || err?.name === "AbortError") return null;
            weatherSchedule = null;
            scheduleStatus = "unavailable";
            lastError = "Weather check schedule unavailable offline — no weather fabricated.";
            emit("schedule_error");
            return null;
        } finally {
            if (scheduleAbort === controller) scheduleAbort = null;
        }
    }

    function setWeatherInstants(list) {
        instants = Array.isArray(list) ? [...list] : [];
        emit("weather_instants");
    }

    function setPlan(plan, {travelSeconds = null, setupSeconds = null, autoSchedule = false} = {}) {
        cancelSchedule();
        activePlan = plan ? deepFreezeClone(plan) : null;
        if (!activePlan) {
            if (!activeEvent) {
                bounds = computeTimelineBounds(null);
                selectedInstantUtc = null;
            }
            weatherSchedule = null;
            scheduleStatus = "idle";
            emit("plan_cleared");
            return getState();
        }
        const nextBounds = computeTimelineBounds(activePlan, {travelSeconds, setupSeconds});
        bounds = nextBounds;
        selectedInstantUtc = nextBounds.defaultInstantUtc;
        weatherSchedule = null;
        scheduleStatus = "idle";
        emit("plan_changed");
        if (autoSchedule && !evaluateWeatherCoverageGap(selectedInstantUtc, instants).inCoverage) {
            void fetchScheduleForActiveEvent();
        }
        return getState();
    }

    function setEvent(event, {autoSchedule = false} = {}) {
        cancelSchedule();
        activeEvent = event ? deepFreezeClone(event) : null;
        const source = activeEvent ?? activePlan;
        bounds = computeTimelineBounds(source);
        selectedInstantUtc = bounds.defaultInstantUtc;
        weatherSchedule = null;
        scheduleStatus = "idle";
        emit("event_changed");
        if (autoSchedule && selectedInstantUtc && !evaluateWeatherCoverageGap(selectedInstantUtc, instants).inCoverage) {
            void fetchScheduleForActiveEvent();
        }
        return getState();
    }

    /**
     * Scrub the synchronized instant WITHOUT mutating activePlan.interval!
     * Accepts any valid UTC ISO instant — including distant dates beyond weather coverage.
     */
    function scrubToInstant(utcIso) {
        const ms = parseStrictUtcMs(utcIso);
        if (!Number.isFinite(ms)) return {ok: false, reason: "invalid_instant"};
        selectedInstantUtc = formatUtcIso(ms);
        emit("scrub");
        return {ok: true, selectedInstantUtc, intervalMutated: false};
    }

    /** Jump to Arrival, Observe, or End without mutating the observing window. */
    function jumpTo(target) {
        if (!bounds.valid) return {ok: false, reason: "no_active_bounds"};
        const map = {
            arrival: bounds.arrivalUtc,
            observe: bounds.observeStartUtc,
            end: bounds.observeEndUtc,
            event: bounds.eventStartUtc,
        };
        const dest = map[target];
        if (!dest) return {ok: false, reason: "unknown_jump_target"};
        selectedInstantUtc = dest;
        emit(`jump_${target}`);
        return {ok: true, target, selectedInstantUtc, intervalMutated: false};
    }

    /** Save exact instant on hide; restore exact instant on reopen. */
    function setTimelineVisibility(visible) {
        const next = Boolean(visible);
        if (timelineVisible && !next) {
            savedBeforeHideInstantUtc = selectedInstantUtc;
            timelineVisible = false;
            emit("timeline_hidden");
        } else if (!timelineVisible && next) {
            timelineVisible = true;
            if (savedBeforeHideInstantUtc) {
                selectedInstantUtc = savedBeforeHideInstantUtc;
            }
            emit("timeline_restored");
        }
        return getState();
    }

    function setEventOverlayEnabled(enabled) {
        eventOverlayEnabled = Boolean(enabled);
        emit("toggle_event_overlay");
        return getState();
    }

    function setWeatherOverlayEnabled(enabled) {
        weatherOverlayEnabled = Boolean(enabled);
        emit("toggle_weather_overlay");
        return getState();
    }

    function setCloudFieldEnabled(enabled) {
        cloudFieldEnabled = Boolean(enabled);
        emit("toggle_cloud_field");
        return getState();
    }

    return {
        getState,
        subscribe(fn) {
            listeners.add(fn);
            return () => listeners.delete(fn);
        },
        setWeatherInstants,
        setPlan,
        setEvent,
        scrubToInstant,
        jumpTo,
        setTimelineVisibility,
        setEventOverlayEnabled,
        setWeatherOverlayEnabled,
        setCloudFieldEnabled,
        fetchScheduleForActiveEvent,
        destroy() {
            cancelSchedule();
            listeners.clear();
        },
    };
}

function drawHatchPattern(ctx) {
    const pCanvas = document.createElement("canvas");
    pCanvas.width = 10;
    pCanvas.height = 10;
    const pCtx = pCanvas.getContext("2d");
    pCtx.fillStyle = "rgba(57, 72, 82, 0.45)";
    pCtx.fillRect(0, 0, 10, 10);
    pCtx.strokeStyle = "rgba(255, 206, 129, 0.72)";
    pCtx.lineWidth = 1.4;
    pCtx.beginPath();
    pCtx.moveTo(-2, 10);
    pCtx.lineTo(10, -2);
    pCtx.moveTo(0, 12);
    pCtx.lineTo(12, 0);
    pCtx.stroke();
    return ctx.createPattern(pCanvas, "repeat");
}

function drawPolyline(ctx, points, project, {stroke, width = 2, dash = []} = {}) {
    if (!Array.isArray(points) || points.length < 2) return;
    ctx.save();
    ctx.strokeStyle = stroke;
    ctx.lineWidth = width;
    ctx.setLineDash(dash);
    ctx.beginPath();
    points.forEach((pt, idx) => {
        const [x, y] = project(pt);
        if (idx === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
    });
    ctx.stroke();
    ctx.restore();
}

/** Paint Design A missing-cloud hatches and event-class overlays directly on the Avalon canvas. */
export function paintEventTimelineOverlay(ctx, state, mapView) {
    if (!ctx || !state || !mapView?.project) return;
    const {width, height, project, presets = [], cloudFrame = null} = mapView;

    // 1. Missing/masked cloud cells — visually unmistakable from 0% clear sky.
    if (state.weatherOverlayEnabled && state.cloudFieldEnabled && state.coverage?.inCoverage && Array.isArray(cloudFrame?.cells)) {
        const missingCells = cloudFrame.cells.filter(c => classifyCloudCell(c) === "missing");
        if (missingCells.length > 0) {
            const pattern = drawHatchPattern(ctx);
            ctx.save();
            ctx.fillStyle = pattern;
            ctx.strokeStyle = "rgba(255, 206, 129, 0.65)";
            ctx.lineWidth = 1;
            ctx.setLineDash([3, 3]);
            for (const c of missingCells) {
                const corners = c.corners || [
                    [c.lon - 0.05, c.lat - 0.05],
                    [c.lon + 0.05, c.lat - 0.05],
                    [c.lon + 0.05, c.lat + 0.05],
                    [c.lon - 0.05, c.lat + 0.05],
                ];
                ctx.beginPath();
                corners.forEach(([lon, lat], i) => {
                    const [x, y] = project([lon, lat]);
                    if (i === 0) ctx.moveTo(x, y);
                    else ctx.lineTo(x, y);
                });
                ctx.closePath();
                ctx.fill();
                ctx.stroke();
            }
            ctx.restore();
        }
    }

    // 2. Event-class overlay (independent of weather overlay toggle).
    const overlay = state.overlay;
    if (!state.eventOverlayEnabled || !overlay || !overlay.overlayVisible) return;

    const activePreset = mapView.selection?.presetId
        ? presets.find(p => p.presetId === mapView.selection.presetId)
        : presets[0];
    const anchorCoords = mapView.selection?.coordinates ?? activePreset?.coordinates ?? DEFAULT_SITE_COORDS["st-johns"];
    const [ax, ay] = project(anchorCoords);

    if (overlay.eventClass === "solar-eclipse") {
        if (overlay.pathLimits) {
            drawPolyline(ctx, overlay.pathLimits.north, project, {stroke: "#69e2c4", width: 2, dash: [6, 4]});
            drawPolyline(ctx, overlay.pathLimits.south, project, {stroke: "#69e2c4", width: 2, dash: [6, 4]});
        }
        if (overlay.centreline) {
            drawPolyline(ctx, overlay.centreline, project, {stroke: "#ffce81", width: 2.4, dash: [10, 6]});
        }
        if (overlay.shadowMarker) {
            const [sx, sy] = project([overlay.shadowMarker.lon, overlay.shadowMarker.lat]);
            ctx.save();
            const r = overlay.centralType === "total" ? 20 : overlay.centralType === "annular" ? 18 : 16;
            if (overlay.centralType === "total") {
                ctx.fillStyle = "rgba(8, 12, 18, 0.72)";
                ctx.strokeStyle = "#ffce81";
                ctx.lineWidth = 2.5;
                ctx.beginPath();
                ctx.arc(sx, sy, r, 0, Math.PI * 2);
                ctx.fill();
                ctx.stroke();
            } else if (overlay.centralType === "annular") {
                ctx.strokeStyle = "#ffce81";
                ctx.lineWidth = 4;
                ctx.beginPath();
                ctx.arc(sx, sy, r, 0, Math.PI * 2);
                ctx.stroke();
            } else {
                ctx.fillStyle = "rgba(255, 206, 129, 0.28)";
                ctx.strokeStyle = "#ffce81";
                ctx.lineWidth = 2;
                ctx.beginPath();
                ctx.arc(sx, sy, r, -Math.PI * 0.4, Math.PI * 0.8);
                ctx.stroke();
            }
            ctx.font = "600 11px system-ui";
            ctx.fillStyle = "#ffce81";
            ctx.textAlign = "center";
            ctx.fillText(`${overlay.centralType} · ${overlay.activePhase}`, sx, sy - r - 6);
            ctx.restore();
        }
    } else if (overlay.eventClass === "lunar-eclipse") {
        ctx.save();
        const badgeColor = overlay.horizonStatus === "below-horizon" ? "#ff9989" : "#69e2c4";
        ctx.strokeStyle = badgeColor;
        ctx.fillStyle = "rgba(16, 33, 45, 0.85)";
        ctx.lineWidth = 2;
        ctx.setLineDash(overlay.horizonStatus === "below-horizon" ? [4, 4] : []);
        ctx.beginPath();
        ctx.arc(ax, ay - 36, 14, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.font = "600 11px system-ui";
        ctx.fillStyle = badgeColor;
        ctx.textAlign = "center";
        ctx.fillText(`Lunar: ${overlay.localPhase} (${overlay.horizonStatus})`, ax, ay - 56);
        ctx.restore();
    } else if (overlay.eventClass === "aurora") {
        // Guard: NEVER draw expired aurora activity.
        if (!overlay.expired && overlay.northernSector) {
            const az = overlay.northernSector.azimuth_deg ?? 0;
            const spread = overlay.northernSector.spread_deg ?? 45;
            const startAngle = ((az - spread - 90) * Math.PI) / 180;
            const endAngle = ((az + spread - 90) * Math.PI) / 180;
            const radius = Math.min(width, height) * 0.24;
            ctx.save();
            ctx.fillStyle = "rgba(105, 226, 196, 0.16)";
            ctx.strokeStyle = "#69e2c4";
            ctx.lineWidth = 2;
            ctx.beginPath();
            ctx.moveTo(ax, ay);
            ctx.arc(ax, ay, radius, startAngle, endAngle);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();
            ctx.font = "600 11px system-ui";
            ctx.fillStyle = "#69e2c4";
            ctx.textAlign = "center";
            ctx.fillText("OVATION N sector", ax, ay - radius - 8);
            ctx.restore();
        }
    } else if (overlay.eventClass === "occultation" || overlay.eventClass === "illuminated-pass") {
        if (overlay.track) {
            drawPolyline(
                ctx,
                overlay.track.map(p => [p.lon, p.lat]),
                project,
                {stroke: "#ffce81", width: 2.2, dash: [7, 4]},
            );
        }
        if (overlay.marker) {
            const [mx, my] = project([overlay.marker.lon, overlay.marker.lat]);
            ctx.save();
            ctx.fillStyle = "#ffce81";
            ctx.strokeStyle = "#0b1c29";
            ctx.lineWidth = 2;
            ctx.beginPath();
            ctx.arc(mx, my, 7, 0, Math.PI * 2);
            ctx.fill();
            ctx.stroke();
            ctx.restore();
        }
    } else if (Number.isFinite(overlay.azimuthDeg)) {
        // Planet, comet, deep-sky field, or meteor shower radiant bearing vector.
        const rad = ((overlay.azimuthDeg - 90) * Math.PI) / 180;
        const len = Math.max(54, Math.min(120, Math.min(width, height) * 0.22));
        const ex = ax + Math.cos(rad) * len;
        const ey = ay + Math.sin(rad) * len;
        ctx.save();
        ctx.strokeStyle = overlay.isRadiant ? "#c3a5ff" : "#ffce81";
        ctx.fillStyle = overlay.isRadiant ? "#c3a5ff" : "#ffce81";
        ctx.lineWidth = 2.6;
        if (overlay.horizonStatus === "below-horizon") ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.moveTo(ax, ay);
        ctx.lineTo(ex, ey);
        ctx.stroke();
        ctx.setLineDash([]);
        // Arrowhead
        const head = 9;
        ctx.beginPath();
        ctx.moveTo(ex, ey);
        ctx.lineTo(ex - Math.cos(rad - 0.4) * head, ey - Math.sin(rad - 0.4) * head);
        ctx.lineTo(ex - Math.cos(rad + 0.4) * head, ey - Math.sin(rad + 0.4) * head);
        ctx.closePath();
        ctx.fill();
        if (overlay.isRadiant) {
            for (let k = 0; k < 6; k++) {
                const a = (k * Math.PI) / 3;
                ctx.beginPath();
                ctx.moveTo(ex + Math.cos(a) * 4, ey + Math.sin(a) * 4);
                ctx.lineTo(ex + Math.cos(a) * 11, ey + Math.sin(a) * 11);
                ctx.stroke();
            }
        }
        ctx.font = "600 11px system-ui";
        ctx.textAlign = "left";
        const label = `${overlay.isRadiant ? "Radiant" : overlay.eventClass} ${overlay.azimuthDeg.toFixed(0)}° ${overlay.compass} · ${overlay.altitudeDeg.toFixed(1)}°`;
        ctx.strokeStyle = "#0b1c29";
        ctx.lineWidth = 3;
        ctx.strokeText(label, ex + 8, ey + 4);
        ctx.fillText(label, ex + 8, ey + 4);
        ctx.restore();
    }
}

/**
 * Mount the event-to-map and synchronized timeline bridge into the Avalon page.
 * Strictly extends the existing .clock scrubber — NEVER creates a second time bar.
 */
export function mountEventTimelineBridge({
    root = document.body,
    planApi = window.AvalonPlan ?? null,
    getWeatherContext = () => ({instants: [], hour: 0, active: {}, model: () => "wn", field: () => "cloud", get: () => null}),
    setWeatherHour = null,
    setCloudLayerActive = null,
    onRepaint = () => {},
    fetchFn = typeof fetch === "function" ? fetch : null,
} = {}) {
    const controller = createEventTimelineController({fetchFn});
    const clock = root.querySelector(".clock");
    const geo = root.querySelector("#geo");

    // Independent Map Overlay controls (Event, Weather, Cloud field, Event list picker).
    const controlsBar = el("div", {
        id: "event-overlay-controls",
        className: "event-overlay-controls",
        role: "region",
        "aria-label": "Event and weather overlay toggles",
    });

    const eventToggleInput = el("input", {type: "checkbox", id: "toggle-event-overlay", checked: "checked"});
    const weatherToggleInput = el("input", {type: "checkbox", id: "toggle-weather-overlay", checked: "checked"});
    const cloudToggleInput = el("input", {type: "checkbox", id: "toggle-cloud-field", checked: "checked"});
    const eventPickerBtn = el("button", {
        type: "button",
        id: "event-list-open",
        className: "event-list-open",
        "aria-haspopup": "dialog",
        "aria-expanded": "false",
        textContent: "Events",
    });

    controlsBar.append(
        el("label", {className: "event-toggle-pill"}, [eventToggleInput, "Event overlay"]),
        el("label", {className: "event-toggle-pill"}, [weatherToggleInput, "Weather overlay"]),
        el("label", {className: "event-toggle-pill"}, [cloudToggleInput, "Cloud field"]),
        eventPickerBtn,
    );
    (geo ?? root).after(controlsBar);

    // Synchronized strip mounted INSIDE the existing .clock (NO second time bar!).
    const timelineStrip = el("section", {
        id: "event-timeline-strip",
        className: "event-timeline-strip",
        "aria-label": "Event timeline controls and coverage",
    });
    const jumpGroup = el("div", {className: "event-jump-group"});
    const arrivalBtn = el("button", {type: "button", id: "jump-arrival", "data-jump": "arrival", textContent: "Arrival"});
    const observeBtn = el("button", {type: "button", id: "jump-observe", "data-jump": "observe", textContent: "Observe"});
    const endBtn = el("button", {type: "button", id: "jump-end", "data-jump": "end", textContent: "End"});
    jumpGroup.append(arrivalBtn, observeBtn, endBtn);

    const boundsTrack = el("div", {
        id: "event-bounds-track",
        className: "event-bounds-track",
        "aria-label": "Setup and event bounds",
    });
    const setupBand = el("span", {className: "event-bound-setup", title: "Setup window"});
    const eventBand = el("span", {className: "event-bound-window", title: "Observing / event window"});
    boundsTrack.append(setupBand, eventBand);

    const timeReadoutEl = el("div", {id: "event-time-readout", className: "event-time-readout"});
    const gapBannerEl = el("p", {id: "event-weather-gap", className: "event-weather-gap", role: "status", hidden: true});
    const overlayStatusEl = el("div", {id: "event-overlay-status", className: "event-overlay-status"});
    const pinCompareEl = el("div", {id: "event-pin-compare", className: "event-pin-compare"});

    timelineStrip.append(
        el("div", {className: "event-timeline-row"}, [jumpGroup, timeReadoutEl]),
        boundsTrack,
        gapBannerEl,
        overlayStatusEl,
        pinCompareEl,
    );
    if (clock) clock.append(timelineStrip);

    // Compact native modal Event List dialog (no unrequested network call on load).
    const dialog = el("dialog", {id: "event-list-dialog", className: "event-list-dialog", "aria-labelledby": "event-list-title"});
    const dlgHeader = el("div", {className: "event-dlg-row"}, [
        el("h2", {id: "event-list-title", textContent: "Event list · Design A"}),
        el("button", {type: "button", id: "event-list-close", textContent: "Close"}),
    ]);
    const dlgNote = el("p", {
        className: "event-dlg-note",
        textContent: "Select a dated event to link to the map and single synchronized timeline. Distant events show geometry only with zero fabricated weather.",
    });
    const dlgQueryBtn = el("button", {type: "button", id: "event-index-query-btn", textContent: "Query local event index"});
    const dlgQueryStatus = el("p", {id: "event-index-status", role: "status", className: "event-dlg-note"});
    const dlgList = el("div", {id: "event-list-items", className: "event-list-items"});
    dialog.append(dlgHeader, dlgNote, dlgQueryBtn, dlgQueryStatus, dlgList);
    root.append(dialog);

    // Dedicated Cloud & Event legend section inside #legend.
    const legendContainer = el("div", {id: "event-cloud-legend", className: "event-cloud-legend"});

    function renderLegend(state) {
        const legendHost = root.querySelector("#legend");
        if (!legendHost) return;
        if (legendContainer.parentNode !== legendHost) legendHost.append(legendContainer);
        const w = getWeatherContext();
        const cloudFrame = w.get?.("cloud");
        const desc = buildCloudLegendDescriptor({
            active: state.weatherOverlayEnabled && state.cloudFieldEnabled && Boolean(w.active?.cloud),
            model: w.model?.("cloud") ?? null,
            level: w.field?.("cloud") ?? "cloud",
            cells: cloudFrame?.cells ?? null,
            weatherValidUtc: state.coverage.weatherValidUtc,
            inCoverage: state.coverage.inCoverage,
        });
        const swatches = desc.entries.map(entry => {
            const box = el("i", {
                className: entry.kind === "hatch" ? "cloud-swatch cloud-swatch-hatch" : "cloud-swatch",
                "aria-hidden": "true",
            });
            if (entry.kind === "swatch") {
                box.style.background = entry.fill;
                box.style.borderColor = entry.stroke;
            }
            return el("span", {className: "cloud-legend-item"}, [box, entry.label]);
        });
        const header = el("strong", {textContent: desc.summaryText});
        const eventTag = state.overlay?.eventId
            ? el("span", {
                className: `event-evidence-badge event-evidence-${state.overlay.evidence_kind}`,
                textContent: `${state.overlay.evidenceLabel} · ${state.overlay.uncertaintyLabel ?? "uncertainty n/a"}`,
            })
            : null;
        legendContainer.replaceChildren(
            el("div", {className: "cloud-legend-row"}, [header, ...swatches]),
            ...(eventTag ? [eventTag] : []),
        );
    }

    function syncClockScrubber(state) {
        const w = getWeatherContext();
        const input = clock?.querySelector('input[type="range"]');
        if (!input || !Array.isArray(w.instants) || !w.instants.length) return;
        if (state.coverage.inCoverage && state.coverage.exactMatchIndex >= 0) {
            if (typeof setWeatherHour === "function" && w.hour !== state.coverage.exactMatchIndex) {
                ignoreScrub = true;
                try { setWeatherHour(state.coverage.exactMatchIndex); } finally { ignoreScrub = false; }
            }
            input.dataset.outOfCoverage = "false";
            input.setAttribute("aria-valuetext", `${state.selectedInstantLocal} · Weather valid ${state.coverage.weatherValidLocal}`);
        } else {
            // Do NOT clamp the forecast hour to a misleading nearby value!
            input.dataset.outOfCoverage = "true";
            input.setAttribute("aria-valuetext", `${state.selectedInstantLocal} · outside weather coverage (geometry only)`);
        }
    }

    function render(state) {
        const currentClock = root.querySelector(".clock");
        if (currentClock && timelineStrip.parentNode !== currentClock) {
            currentClock.append(timelineStrip);
        }
        eventToggleInput.checked = state.eventOverlayEnabled;
        weatherToggleInput.checked = state.weatherOverlayEnabled;
        const w = getWeatherContext();
        cloudToggleInput.checked = state.cloudFieldEnabled && Boolean(w.active?.cloud ?? true);

        const hasBounds = state.bounds.valid;
        arrivalBtn.disabled = !hasBounds;
        observeBtn.disabled = !hasBounds;
        endBtn.disabled = !hasBounds;
        if (hasBounds) {
            arrivalBtn.title = `Jump to arrival: ${formatStJohns(state.bounds.arrivalUtc)}`;
            observeBtn.title = `Jump to observe start: ${formatStJohns(state.bounds.observeStartUtc)}`;
            endBtn.title = `Jump to end: ${formatStJohns(state.bounds.observeEndUtc)}`;
        }

        // Side-by-side Newfoundland time & actual weather valid time (never clamped).
        const tr = state.timeReadout;
        const selectedSpan = el("span", {className: "event-time-selected"}, [
            el("b", {textContent: "Selected: "}),
            `${tr.selectedLocal} `,
            el("small", {textContent: tr.selectedUtc ? `(${tr.selectedUtc})` : ""}),
        ]);
        const weatherSpan = el("span", {
            className: tr.aligned ? "event-time-weather aligned" : "event-time-weather gap",
        }, [
            el("b", {textContent: "Weather valid: "}),
            tr.aligned ? `${tr.weatherValidLocal} (${tr.weatherValidUtc})` : "Unavailable (not clamped)",
        ]);
        timeReadoutEl.replaceChildren(selectedSpan, weatherSpan);

        // Setup & Event bounds bar mapped onto the existing scrubber range (or marked out of range).
        if (hasBounds && state.coverage.rangeStartUtc && state.coverage.rangeEndUtc) {
            const sA = computeTimelinePercent(state.bounds.setupStartUtc, state.coverage.rangeStartUtc, state.coverage.rangeEndUtc);
            const sB = computeTimelinePercent(state.bounds.setupEndUtc, state.coverage.rangeStartUtc, state.coverage.rangeEndUtc);
            const eA = computeTimelinePercent(state.bounds.eventStartUtc, state.coverage.rangeStartUtc, state.coverage.rangeEndUtc);
            const eB = computeTimelinePercent(state.bounds.eventEndUtc, state.coverage.rangeStartUtc, state.coverage.rangeEndUtc);
            boundsTrack.dataset.outOfRange = String(eA.position === "after" || eB.position === "before");
            if (sA.pct !== null && sB.pct !== null && !(sA.position === sB.position && sA.clamped)) {
                setupBand.style.left = `${sA.pct}%`;
                setupBand.style.width = `${Math.max(1.5, sB.pct - sA.pct)}%`;
                setupBand.hidden = false;
            } else {
                setupBand.hidden = true;
            }
            if (eA.pct !== null && eB.pct !== null && !(eA.position === eB.position && eA.clamped)) {
                eventBand.style.left = `${eA.pct}%`;
                eventBand.style.width = `${Math.max(2, eB.pct - eA.pct)}%`;
                eventBand.hidden = false;
            } else {
                eventBand.hidden = true;
            }
        } else {
            setupBand.hidden = true;
            eventBand.hidden = true;
        }

        // Distant event / weather gap banner with next useful check time.
        if (state.selectedInstantUtc && !state.coverage.inCoverage) {
            const nextUtc = state.weatherSchedule?.next_useful_check_utc ?? null;
            const nextLocal = nextUtc ? formatStJohns(nextUtc) : null;
            gapBannerEl.textContent = nextUtc
                ? `Geometry only — outside weather coverage (no weather fabricated, not clamped). Next useful check: ${nextLocal} (${nextUtc}).`
                : state.scheduleStatus === "loading"
                    ? "Geometry only — outside weather coverage. Checking next useful weather window…"
                    : "Geometry only — outside weather coverage (no weather fabricated, not clamped to nearest forecast hour).";
            gapBannerEl.hidden = false;
        } else {
            gapBannerEl.hidden = true;
            gapBannerEl.textContent = "";
        }

        // Event overlay summary + expired aurora / unavailable geometry messages.
        const ov = state.overlay;
        if (ov?.eventId) {
            const parts = [ov.summaryText];
            if (ov.evidence_kind) parts.push(`[${ov.evidence_kind}]`);
            if (ov.unavailableGeometry?.length && !ov.expired) {
                parts.push(`Unavailable geometry: ${ov.unavailableGeometry.join(", ")}`);
            }
            overlayStatusEl.textContent = parts.join(" · ");
            overlayStatusEl.dataset.status = ov.status;
            overlayStatusEl.hidden = false;
        } else {
            overlayStatusEl.textContent = "";
            overlayStatusEl.hidden = true;
        }

        // Home + candidate pins compared at the SAME absolute UTC instant.
        const pinComparison = comparePinsAtInstant({
            selectedUtc: state.selectedInstantUtc,
            sites: [
                {id: "st-johns", presetId: "stjohns", label: "St. John’s"},
                {id: "whitbourne", presetId: "whitbourne", label: "Whitbourne"},
            ],
            coverage: state.coverage,
            cloudModel: w.model?.("cloud") ?? null,
            cloudFrame: w.get?.("cloud") ?? null,
        });
        pinCompareEl.replaceChildren(
            ...pinComparison.rows.map(r => el("span", {
                className: `pin-compare-badge pin-compare-${r.cellClass}`,
                title: `Compared at ${pinComparison.comparedAtUtc ?? "n/a"}`,
                textContent: `${r.label}: ${r.display}`,
            })),
        );

        renderLegend(state);
        onRepaint();
    }

    function renderEventList(extraEvents = []) {
        const all = [...BRIDGE_EVENT_FIXTURES, ...extraEvents];
        dlgList.replaceChildren(...all.map(ev => {
            const btn = el("button", {type: "button", className: "event-list-item"});
            btn.append(
                el("strong", {textContent: ev.title ?? ev.event_id}),
                el("small", {
                    textContent: `${normalizeEventClass(ev)} · ${ev.evidence_kind ?? "unknown"} · ${ev.valid_start_utc ?? "?"} (${formatStJohns(ev.valid_start_utc, {compact: true})})`,
                }),
            );
            btn.addEventListener("click", () => {
                controller.setEvent(ev, {autoSchedule: true});
                syncClockScrubber(controller.getState());
                dialog.close();
            });
            return btn;
        }));
    }

    // Listen to the EXISTING .clock range scrubber without mutating plan.interval!
    let ignoreScrub = false;
    function onClockInput(e) {
        if (ignoreScrub) return;
        const input = e.target;
        if (!(input instanceof HTMLInputElement) || input.type !== "range") return;
        if (!clock?.contains(input)) return;
        const w = getWeatherContext();
        const idx = Number(input.value);
        if (!Number.isInteger(idx) || !w.instants?.[idx]) return;
        controller.scrubToInstant(w.instants[idx]);
    }
    clock?.addEventListener("input", onClockInput);

    // Observe hide/reopen of the existing timeline panel (overlay/timeline.js).
    let lastTimelineAttr = root.dataset.avalonTimeline ?? "compact";
    const timelineObserver = new MutationObserver(() => {
        const next = root.dataset.avalonTimeline ?? "compact";
        if (next === lastTimelineAttr) return;
        const wasHidden = lastTimelineAttr === "hidden";
        const isHidden = next === "hidden";
        lastTimelineAttr = next;
        if (!wasHidden && isHidden) {
            controller.setTimelineVisibility(false);
        } else if (wasHidden && !isHidden) {
            const restored = controller.setTimelineVisibility(true);
            syncClockScrubber(restored);
        }
    });
    timelineObserver.observe(root, {attributes: true, attributeFilter: ["data-avalon-timeline"]});

    // Wire jump buttons (Arrival / Observe / End).
    for (const btn of [arrivalBtn, observeBtn, endBtn]) {
        btn.addEventListener("click", () => {
            const result = controller.jumpTo(btn.dataset.jump);
            if (result.ok) syncClockScrubber(controller.getState());
        });
    }

    // Wire independent overlay toggles.
    eventToggleInput.addEventListener("change", () => {
        controller.setEventOverlayEnabled(eventToggleInput.checked);
    });
    weatherToggleInput.addEventListener("change", () => {
        controller.setWeatherOverlayEnabled(weatherToggleInput.checked);
    });
    cloudToggleInput.addEventListener("change", () => {
        controller.setCloudFieldEnabled(cloudToggleInput.checked);
        if (typeof setCloudLayerActive === "function") setCloudLayerActive(cloudToggleInput.checked);
    });

    // Wire Event list dialog.
    eventPickerBtn.addEventListener("click", () => {
        renderEventList();
        if (!dialog.open) {
            dialog.showModal();
            eventPickerBtn.setAttribute("aria-expanded", "true");
        }
    });
    dialog.querySelector("#event-list-close")?.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => eventPickerBtn.setAttribute("aria-expanded", "false"));

    dlgQueryBtn.addEventListener("click", async () => {
        if (!fetchFn) {
            dlgQueryStatus.textContent = "Event index query unavailable offline.";
            return;
        }
        dlgQueryStatus.textContent = "Querying local event index…";
        try {
            const params = new URLSearchParams({
                start_utc: "2026-12-22T00:00:00Z",
                end_utc: "2027-01-12T00:00:00Z",
                decision_cutoff_utc: "2026-12-23T21:00:00Z",
                site_ids: "st-johns,whitbourne",
            });
            const resp = await fetchFn(`/avalon/events/query?${params}`);
            if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
            const data = await resp.json();
            const fetched = (data.events ?? []).map(ev => ({
                ...ev,
                event_class: normalizeEventClass(ev),
                evidence_label: `${ev.evidence_kind ?? "unknown"} (${ev.provider_id ?? "local"})`,
            }));
            dlgQueryStatus.textContent = `Loaded ${fetched.length} record(s) from local event index (${data.status ?? "ok"}).`;
            renderEventList(fetched);
        } catch {
            dlgQueryStatus.textContent = "Local event index unavailable — no fixture substituted.";
        }
    });

    // Subscribe to window.AvalonPlan (M6.1.2) without mutating it.
    let unsubPlan = null;
    if (planApi && typeof planApi.subscribe === "function") {
        unsubPlan = planApi.subscribe(planState => {
            const w = getWeatherContext();
            if (Array.isArray(w.instants) && w.instants.length) {
                controller.setWeatherInstants(w.instants);
            }
            if (planState?.plan) {
                controller.setPlan(planState.plan, {autoSchedule: true});
            }
        });
    }

    const unsubCtrl = controller.subscribe(render);
    render(controller.getState());

    return Object.freeze({
        version: BRIDGE_VERSION,
        controller,
        getState: controller.getState,
        setEvent: (ev, opts) => {
            const st = controller.setEvent(ev, opts);
            syncClockScrubber(st);
            return st;
        },
        setPlan: (plan, opts) => {
            const st = controller.setPlan(plan, opts);
            syncClockScrubber(st);
            return st;
        },
        setWeatherInstants: list => controller.setWeatherInstants(list),
        scrubToInstant: utc => {
            const r = controller.scrubToInstant(utc);
            if (r.ok) syncClockScrubber(controller.getState());
            return r;
        },
        jumpTo: target => {
            const r = controller.jumpTo(target);
            if (r.ok) syncClockScrubber(controller.getState());
            return r;
        },
        isWeatherOverlayEnabled: () => controller.getState().weatherOverlayEnabled,
        isEventOverlayEnabled: () => controller.getState().eventOverlayEnabled,
        onWeatherHourChange(hourIdx) {
            if (ignoreScrub) return;
            const w = getWeatherContext();
            if (Array.isArray(w.instants) && w.instants.length) {
                if (!controller.getState().coverage.rangeStartUtc) {
                    controller.setWeatherInstants(w.instants);
                }
                const targetIso = w.instants[hourIdx];
                if (targetIso && controller.getState().coverage.inCoverage) {
                    controller.scrubToInstant(targetIso);
                }
            }
        },
        paintOverlay(ctx, mapView) {
            const w = getWeatherContext();
            if (Array.isArray(w.instants) && w.instants.length && !controller.getState().coverage.rangeStartUtc) {
                controller.setWeatherInstants(w.instants);
            }
            paintEventTimelineOverlay(ctx, controller.getState(), {
                ...mapView,
                cloudFrame: w.get?.("cloud") ?? null,
            });
        },
        destroy() {
            unsubCtrl();
            unsubPlan?.();
            timelineObserver.disconnect();
            clock?.removeEventListener("input", onClockInput);
            controller.destroy();
            controlsBar.remove();
            timelineStrip.remove();
            legendContainer.remove();
            dialog.remove();
        },
    });
}
