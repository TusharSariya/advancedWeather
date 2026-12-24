// Island of Newfoundland archive, freshness/sync pill and date scrubbing UI (M7.5.2 / #909).
//
// Strict guarantees (ADR 0001 / ADR 0002 / ADR 0003):
// - Zero writes to localStorage, sessionStorage, cookies, IndexedDB, or Cache Storage.
// - Never echoes or logs raw lat/lon coordinates or local filesystem paths.
// - Explicit "Historical Archive Replay" vs "Live Forecast" tier badging — never
//   presents past forecasts or observations as live observing advice.
// - Explicit probability_claim_status="uncalibrated-withheld" and never emits
//   uncalibrated trip-success probability percentages.
// - Never infers access_status="verified_open" from terrain/horizon coverage.
// - Degrades gracefully with explicit coverage-gap notices when offline or before
//   historical backfill runs (no crashes, no silent demo fallback).
// - Joins on UTC; displays America/St_Johns alongside provider meaning/attribution.

export const DISPLAY_TIMEZONE = "America/St_Johns";
export const PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld";
export const SILENT_FALLBACK_PERMITTED = false;
export const DATE_RANGE_PAST_DAYS = 365;
export const DATE_RANGE_FUTURE_DAYS = 15;

export const NL_ISLAND_BBOX = Object.freeze({
    lat_min: 46.5,
    lat_max: 51.7,
    lon_min: -59.5,
    lon_max: -52.5,
});

export const NL_ISLAND_FIT_BOUNDS = Object.freeze([
    NL_ISLAND_BBOX.lon_min,
    NL_ISLAND_BBOX.lat_min,
    NL_ISLAND_BBOX.lon_max,
    NL_ISLAND_BBOX.lat_max,
]);

// The 7 public regional Island of Newfoundland anchors matching avalon.nl_context_ingest.NL_ANCHORS.
export const NL_ISLAND_ANCHORS = Object.freeze([
    Object.freeze({id: "st-johns", label: "St. John’s", region: "Avalon Peninsula", lon: -52.71, lat: 47.56, presetId: "stjohns"}),
    Object.freeze({id: "whitbourne", label: "Whitbourne", region: "Avalon Peninsula", lon: -53.55, lat: 47.42, presetId: "whitbourne"}),
    Object.freeze({id: "terra-nova", label: "Terra Nova", region: "Eastern NL", lon: -53.97, lat: 48.55, presetId: null}),
    Object.freeze({id: "gander", label: "Gander", region: "Central NL", lon: -54.57, lat: 48.95, presetId: null}),
    Object.freeze({id: "grand-falls", label: "Grand Falls-Windsor", region: "Central NL", lon: -55.66, lat: 48.93, presetId: null}),
    Object.freeze({id: "corner-brook", label: "Corner Brook", region: "Western NL", lon: -57.95, lat: 48.95, presetId: null}),
    Object.freeze({id: "st-anthony", label: "St. Anthony", region: "Northern Peninsula", lon: -55.59, lat: 51.37, presetId: null}),
]);

// Reasons and gap codes with friendlier wording. Anything else is made readable by
// readableCode(); forecast sources are named from the payload, never from this table.
const GAP_LABELS = Object.freeze({
    archive_not_initialized: "Local NL archive has not been initialized yet.",
    outside_nl_island_bbox: "Selected point lies outside the Island of Newfoundland coverage bounds.",
    goes19_missing: "GOES-19 satellite cloud truth unavailable for this time.",
    station_obs_missing: "Nearest airport station observation unavailable for this time.",
    horizons_missing: "JPL Horizons ephemeris unavailable for this anchor and time.",
    mrdem_missing: "MRDEM 30 m terrain tile unavailable for this point.",
});

// ``readings`` entries with their own cards below. Only used to find the forecast
// readings in a payload from before ``forecast_readings``.
const CUSTOM_READING_KEYS = new Set(["goes19_truth", "station_obs", "horizons"]);

const RAW_COORD_RE = /[+-]?\d{1,3}\.\d{3,}\s*,\s*[+-]?\d{1,3}\.\d{3,}/g;
const ABS_PATH_RE = /(?:\/Users\/|\/home\/|\/tmp\/|\/var\/|\/private\/|\/opt\/|[A-Za-z]:\\)[^\s'")\]]+/g;
const DATE_LOCAL_RE = /^\d{4}-\d{2}-\d{2}$/;

const stJohnsDisplayFmt = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIMEZONE,
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZoneName: "shortOffset",
});

const stJohnsTimeOnlyFmt = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIMEZONE,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZoneName: "shortOffset",
});

const stJohnsDatePartsFmt = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIMEZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
});

const SQLITE_PATH_RE = /(?:catalogs[/\\])?[A-Za-z0-9._-]+\.sqlite(?:-(?:wal|shm|journal)|\.legacy-bak)?/gi;

export function redactSensitiveText(value) {
    if (value == null) return "";
    return String(value)
        .replace(ABS_PATH_RE, "<path>")
        .replace(SQLITE_PATH_RE, "<catalog>")
        .replace(RAW_COORD_RE, "<redacted>")
        .replace(/\b(?:lat|lon|latitude|longitude)\s*[=:]\s*-?\d+(?:\.\d+)?/gi, "<redacted>")
        .trim();
}

export function isWithinIslandBbox(coordinates) {
    if (!Array.isArray(coordinates) || coordinates.length !== 2) return false;
    const [lon, lat] = coordinates;
    if (!Number.isFinite(lon) || !Number.isFinite(lat)) return false;
    return (
        lat >= NL_ISLAND_BBOX.lat_min &&
        lat <= NL_ISLAND_BBOX.lat_max &&
        lon >= NL_ISLAND_BBOX.lon_min &&
        lon <= NL_ISLAND_BBOX.lon_max
    );
}

export function formatStJohnsTime(isoUtc) {
    if (!isoUtc || typeof isoUtc !== "string") return null;
    const ms = Date.parse(isoUtc);
    if (!Number.isFinite(ms)) return null;
    return stJohnsDisplayFmt.format(new Date(ms));
}

export function formatStJohnsShortTime(isoUtc) {
    if (!isoUtc || typeof isoUtc !== "string") return null;
    const ms = Date.parse(isoUtc);
    if (!Number.isFinite(ms)) return null;
    return stJohnsTimeOnlyFmt.format(new Date(ms));
}

export function formatStJohnsDate(input = new Date()) {
    const dt = input instanceof Date ? input : new Date(input);
    if (!Number.isFinite(dt.getTime())) return null;
    const parts = Object.fromEntries(stJohnsDatePartsFmt.formatToParts(dt).map(p => [p.type, p.value]));
    if (!parts.year || !parts.month || !parts.day) return null;
    return `${parts.year}-${parts.month}-${parts.day}`;
}

export function shiftLocalDate(baseDateLocal, offsetDays) {
    if (typeof baseDateLocal !== "string" || !DATE_LOCAL_RE.test(baseDateLocal)) return null;
    const [y, m, d] = baseDateLocal.split("-").map(Number);
    const shifted = new Date(Date.UTC(y, m - 1, d + Math.trunc(Number(offsetDays) || 0)));
    const yy = String(shifted.getUTCFullYear()).padStart(4, "0");
    const mm = String(shifted.getUTCMonth() + 1).padStart(2, "0");
    const dd = String(shifted.getUTCDate()).padStart(2, "0");
    return `${yy}-${mm}-${dd}`;
}

export function diffLocalDateDays(baseDateLocal, targetDateLocal) {
    if (!DATE_LOCAL_RE.test(baseDateLocal || "") || !DATE_LOCAL_RE.test(targetDateLocal || "")) return 0;
    const [y1, m1, d1] = baseDateLocal.split("-").map(Number);
    const [y2, m2, d2] = targetDateLocal.split("-").map(Number);
    const diffMs = Date.UTC(y2, m2 - 1, d2) - Date.UTC(y1, m1 - 1, d1);
    return Math.round(diffMs / 86400000);
}

export function clampDateOffset(offsetDays) {
    const n = Math.trunc(Number(offsetDays));
    if (!Number.isFinite(n)) return 0;
    return Math.max(-DATE_RANGE_PAST_DAYS, Math.min(DATE_RANGE_FUTURE_DAYS, n));
}

export function localDateHourToUtcIso(dateLocal, hourLocal = 21) {
    if (typeof dateLocal !== "string" || !DATE_LOCAL_RE.test(dateLocal)) return null;
    const h = Math.max(0, Math.min(23, Math.trunc(Number(hourLocal))));
    const [y, m, d] = dateLocal.split("-").map(Number);
    // Start with UTC guess and refine against America/St_Johns wall clock (handles NST -03:30 / NDT -02:30).
    let guessMs = Date.UTC(y, m - 1, d, h, 0, 0);
    for (let i = 0; i < 2; i++) {
        const parts = Object.fromEntries(
            new Intl.DateTimeFormat("en-CA", {
                timeZone: DISPLAY_TIMEZONE,
                year: "numeric",
                month: "2-digit",
                day: "2-digit",
                hour: "2-digit",
                minute: "2-digit",
                hour12: false,
            }).formatToParts(new Date(guessMs)).map(p => [p.type, p.value]),
        );
        const hr = parts.hour === "24" ? 0 : Number(parts.hour);
        const observedAsUtc = Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day), hr, Number(parts.minute), 0);
        const desiredAsUtc = Date.UTC(y, m - 1, d, h, 0, 0);
        const delta = desiredAsUtc - observedAsUtc;
        if (delta === 0) break;
        guessMs += delta;
    }
    return new Date(guessMs).toISOString().replace(".000Z", "Z");
}

export function shouldAutoSync(statusPayload) {
    return Boolean(
        statusPayload &&
        typeof statusPayload === "object" &&
        statusPayload.auto_sync_enabled === true &&
        statusPayload.offline_mode === false,
    );
}

// The server sends ``*_local`` as an object ({iso, zone, ...}), so format the UTC
// instant unless the field is already display text.
function localTime(local, utc) {
    return (typeof local === "string" && redactSensitiveText(local))
        || formatStJohnsTime(utc ?? local?.iso)
        || null;
}

export function classifySyncPill(statusPayload, {fetchError = false} = {}) {
    if (fetchError || !statusPayload || typeof statusPayload !== "object") {
        return {
            state: "offline",
            label: "Archive: Offline",
            compactLabel: "Archive: Off",
            lastCheckedLocal: null,
            ariaLabel: "Archive: Offline. Open Island of Newfoundland archive and sync panel.",
        };
    }
    const rawState = String(statusPayload.overall_state || (statusPayload.offline_mode ? "offline" : "idle"));
    const lastCheckedLocal = localTime(statusPayload.last_checked_local, statusPayload.last_checked_utc);
    const shortChecked = statusPayload.last_checked_utc ? formatStJohnsShortTime(statusPayload.last_checked_utc) : null;
    let label = "Archive: Idle";
    let compactLabel = "Archive: Idle";
    let state = rawState;
    if (rawState === "offline" || statusPayload.offline_mode === true) {
        state = "offline";
        label = "Archive: Offline";
        compactLabel = "Archive: Off";
    } else if (rawState === "syncing") {
        state = "syncing";
        label = "Syncing…";
        compactLabel = "Syncing…";
    } else if (rawState === "degraded" || rawState === "error") {
        state = "degraded";
        label = "Archive: Degraded";
        compactLabel = "Archive: !";
    } else if (rawState === "not_published") {
        label = "Archive: Newest run not published yet";
        compactLabel = "Archive: Waiting";
    } else if (rawState === "up_to_date") {
        state = "up_to_date";
        label = shortChecked ? `Archive: Up to date · ${shortChecked}` : "Archive: Up to date";
        compactLabel = "Archive: OK";
    } else if (statusPayload.archive_available === false) {
        state = "idle";
        label = "Archive: Not initialized";
        compactLabel = "Archive: New";
    }
    const checkedSuffix = lastCheckedLocal ? ` Last checked ${lastCheckedLocal}.` : "";
    return {
        state,
        label,
        compactLabel,
        lastCheckedLocal,
        ariaLabel: `${label}.${checkedSuffix} Open Island of Newfoundland archive and sync panel.`,
    };
}

export function classifyInspectTier(tier, validUtc = null, nowUtc = null) {
    let resolved = tier;
    if (resolved !== "historical_archive" && resolved !== "live") {
        const vMs = typeof validUtc === "string" ? Date.parse(validUtc) : NaN;
        const nMs = typeof nowUtc === "string" ? Date.parse(nowUtc) : Date.now();
        resolved = Number.isFinite(vMs) && Number.isFinite(nMs) && vMs < nMs ? "historical_archive" : "live";
    }
    if (resolved === "historical_archive") {
        return {
            tier: "historical_archive",
            isHistorical: true,
            badgeLabel: "Historical Archive Replay",
            warningText: "Past run or observation — shown for replay only, never as live observing advice.",
        };
    }
    return {
        tier: "live",
        isHistorical: false,
        badgeLabel: "Live Forecast",
        warningText: "Current/future window. Provider values retain native meaning; app trip-success probabilities are withheld.",
    };
}

function fmtPct(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    const pct = value <= 1 ? value * 100 : value;
    return `${Math.round(pct)}%`;
}

function fmtNum(value, decimals = 1, unit = "") {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    return `${value.toFixed(decimals)}${unit}`;
}

// Provider text is untrusted: only strings and finite numbers are ever shown.
function text(value) {
    if (typeof value === "string") return redactSensitiveText(value);
    return Number.isFinite(value) ? String(value) : "";
}

function readableCode(code) {
    const words = text(code)
        .replace(/(\d{4})_(\d{2})_(\d{2})/g, "$1-$2-$3")
        .replace(/_+/g, " ")
        .replace(/:(?=[A-Za-z])/g, ": ")
        .trim();
    return words.charAt(0).toUpperCase() + words.slice(1);
}

function describeReason(code, fallback) {
    const key = text(code);
    if (!key) return fallback;
    return Object.hasOwn(GAP_LABELS, key) ? GAP_LABELS[key] : readableCode(key);
}

function isRecord(value) {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function fmtValue(value, units) {
    const unit = text(units);
    if (!unit || unit === "1" || unit === "fraction") return fmtPct(value);
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    if (unit === "%" || unit === "percent") return `${Math.round(value)}%`;
    return `${Number(value.toFixed(2))} ${unit}`;
}

function quantityLabel(field) {
    return !text(field) || /cloud/i.test(text(field)) ? "Cloud" : readableCode(field);
}

function formatEnsembleSummary(reading, memberCount) {
    const summary = isRecord(reading.summary) ? reading.summary : {};
    const expected = [reading.expected_member_count, memberCount].find(n => Number.isInteger(n) && n > 0) ?? null;
    // Members holding a finite value, which can be fewer than the members archived.
    const present = [summary.available_count, reading.member_count].find(n => Number.isInteger(n) && n >= 0) ?? 0;
    const hasRange = present > 0 && Number.isFinite(summary.min) && Number.isFinite(summary.max);
    const pct = v => fmtValue(v, reading.units);
    const primary = hasRange
        ? `${quantityLabel(reading.field)} ${pct(summary.min)}–${pct(summary.max)} (median ${pct(summary.median)})`
        : "No finite member values";
    const memberLabel = expected == null ? `${present} members (expected count not reported)` : `${present}/${expected} members`;
    const missing = expected == null
        ? (Number.isInteger(summary.missing_count) ? summary.missing_count : 0)
        : Math.max(0, expected - present);
    const warning = missing > 0
        ? `Incomplete ensemble: ${missing}${expected == null ? "" : ` of ${expected} expected`} members missing`
        : null;
    const agreement = hasRange && Number.isFinite(summary.p10) && Number.isFinite(summary.p90)
        ? `Member agreement (app-computed spread): p10–p90 ${pct(summary.p10)}–${pct(summary.p90)}`
        : "Member agreement: not available";
    return {available: hasRange, primary, memberLabel, agreement, warning};
}

function weatherNextNote(reading, entryId) {
    const parts = [];
    const tier = isRecord(reading.adr0003_licence_tier) ? reading.adr0003_licence_tier : {};
    if (text(tier.tier) || text(tier.licence)) {
        parts.push(`ADR 0003: ${[text(tier.tier), text(tier.licence)].filter(Boolean).join(" · ")}`);
    }
    if (text(reading.disclaimer)) parts.push(text(reading.disclaimer));
    if (parts.length) return parts.join(" — ");
    return entryId === "nl-wn3" || reading.source_id === "weathernext-3"
        ? "ADR 0003 experimental research/real-time terms apply."
        : null;
}

function buildForecastCard(entry, sourceMeta) {
    if (!isRecord(entry) || !isRecord(entry.reading) || !(text(entry.id) || text(entry.label))) {
        const name = isRecord(entry) ? text(entry.label) || text(entry.id) : "";
        return {
            id: (isRecord(entry) && text(entry.id)) || "unreadable",
            title: name || "Unreadable forecast entry",
            available: false,
            primary: "Unavailable",
            details: ["This forecast entry could not be read."],
            detail: "This forecast entry could not be read.",
            warning: null,
            note: null,
        };
    }
    const reading = entry.reading;
    const id = text(entry.id) || text(entry.label);
    const meta = sourceMeta.get(entry.id) || {};
    const kind = text(entry.kind);
    const isAvailable = (entry.status ?? reading.status) === "available" && reading.status !== "unavailable";

    let available = false;
    let primary = "Unavailable";
    let warning = null;
    let body;
    if (!isAvailable) {
        const expected = reading.expected_member_count ?? meta.member_count;
        body = [
            describeReason(entry.reason ?? reading.reason, "No reason reported"),
            kind === "ensemble" && Number.isInteger(expected) ? `Ensemble of ${expected} expected members` : null,
        ];
    } else if (kind === "ensemble") {
        const vm = formatEnsembleSummary(reading, meta.member_count);
        ({available, primary, warning} = vm);
        body = [vm.memberLabel, vm.agreement];
    } else if (kind === "deterministic") {
        available = Number.isFinite(reading.value);
        primary = available
            ? `${quantityLabel(reading.field)} ${fmtValue(reading.value, reading.units)}`
            : "No finite value";
        body = ["Deterministic · single run"];
    } else {
        primary = "Value not shown";
        body = [`Unsupported forecast kind: ${readableCode(kind) || "not reported"}`];
    }

    if (isAvailable) {
        const run = formatStJohnsTime(reading.run_utc);
        const valid = localTime(reading.valid_local, reading.valid_utc);
        body.push(
            run ? `Run ${run}` : "Run time not reported",
            valid ? `Valid ${valid}` : null,
            `Freshness: ${readableCode(reading.freshness_status).toLowerCase() || "not reported"}`,
        );
    }
    // An unavailable reading carries no provenance, so fall back to the registry's.
    body.push(
        `Attribution: ${text(reading.provider_attribution) || text(meta.attribution) || "not reported"}`,
        `Licence: ${text(reading.licence) || text(meta.licence) || "not reported"}`,
    );
    const details = body.filter(Boolean);
    return {
        id,
        title: text(entry.label) || id,
        available,
        primary,
        details,
        detail: details.join(" · "),
        warning,
        note: weatherNextNote(reading, id),
    };
}

// A server from before ``forecast_readings`` only sends ``readings``.
function forecastEntries(payload) {
    if (Array.isArray(payload.forecast_readings)) return payload.forecast_readings;
    return Object.entries(isRecord(payload.readings) ? payload.readings : {})
        .filter(([key]) => !CUSTOM_READING_KEYS.has(key))
        .map(([key, reading]) => ({
            id: key,
            label: readableCode(key),
            kind: isRecord(reading?.summary) || reading?.expected_member_count ? "ensemble" : "deterministic",
            status: reading?.status,
            reading,
        }));
}

function cadenceFromSeconds(seconds) {
    if (!Number.isFinite(seconds) || seconds <= 0) return "";
    return seconds >= 3600 ? `${Number((seconds / 3600).toFixed(1))} h` : `${Math.round(seconds / 60)} min`;
}

export function buildSyncSourcesViewModel(statusPayload) {
    const rows = Array.isArray(statusPayload?.sources) ? statusPayload.sources : [];
    // Order, labels and cadence are the registry's, as sent by the status endpoint.
    const sources = rows.filter(row => isRecord(row) && text(row.source_id)).map(row => {
        const sourceId = text(row.source_id);
        const state = text(row.state) || (statusPayload.offline_mode ? "offline" : "idle");
        const span = isRecord(row.valid_span) ? row.valid_span : {};
        return {
            sourceId,
            label: text(row.label) || sourceId,
            cadenceLabel: text(row.cadence_label) || cadenceFromSeconds(row.cadence_seconds),
            billable: Boolean(row.billable || sourceId === "nl-wn3"),
            state,
            stateLabel: state === "not_published" ? "not published yet" : state.replaceAll("_", " "),
            note: text(row.note) || null,
            lastCheckedLocal: localTime(row.last_checked_local, row.last_checked_utc) || "Never",
            lastSuccessLocal: localTime(row.last_success_local, row.last_success_utc),
            latestRunLocal: localTime(row.latest_run_local, row.latest_run_utc),
            validSpanMin: localTime(span.min_valid_local, span.min_valid_utc),
            validSpanMax: localTime(span.max_valid_local, span.max_valid_utc),
            error: text(row.error) || null,
            recordsAdded: Number.isFinite(row.records_added) ? row.records_added : 0,
        };
    });
    const b = statusPayload?.budget || {};
    return {
        sources,
        budget: {
            capUsd: redactSensitiveText(b.wn3_cap_usd ?? "10.00"),
            spentUsd: redactSensitiveText(b.wn3_spent_usd ?? "0.000000"),
            remainingUsd: redactSensitiveText(b.wn3_remaining_usd ?? "10.000000"),
            headroom: b.wn3_headroom !== false,
            notice: `ADR 0003 Requester Pays · Cap $${redactSensitiveText(b.wn3_cap_usd ?? "10.00")} USD · Spent $${redactSensitiveText(b.wn3_spent_usd ?? "0.000000")} · Remaining $${redactSensitiveText(b.wn3_remaining_usd ?? "10.000000")}`,
        },
    };
}

export function buildInspectViewModel(payload, {nowUtc = null, statusSources = []} = {}) {
    if (!payload || typeof payload !== "object") {
        return {
            ok: false,
            archiveAvailable: false,
            isEmptyArchive: true,
            tier: classifyInspectTier("historical_archive", null, nowUtc),
            anchorLabel: "Unavailable",
            nearestStationLabel: null,
            validLocal: null,
            dateLocal: null,
            coverageGaps: [{code: "inspect_unavailable", message: "Archive inspection is currently unavailable."}],
            cards: [],
            horizon: {
                available: false,
                resolution: "unavailable",
                tierLabel: "Terrain unavailable",
                hrdemUpgraded: false,
                accessStatus: "unknown",
                accessNote: "Access status is unknown. Terrain coverage never verifies legal or physical access.",
                summary: "Unavailable",
                uncertaintyNote: "No CGVD2013 MRDEM/HRDEM tile is available for this point.",
            },
            probabilityClaimStatus: PROBABILITY_CLAIM_STATUS,
            silentFallbackPermitted: SILENT_FALLBACK_PERMITTED,
        };
    }

    const tierInfo = classifyInspectTier(payload.tier, payload.valid_utc, nowUtc);
    const anchorRef = payload.anchor || {};
    const anchorMatch = NL_ISLAND_ANCHORS.find(a => a.id === anchorRef.anchor_id);
    const anchorLabel = anchorMatch
        ? anchorMatch.label
        : redactSensitiveText(anchorRef.anchor_id || "Island point");
    const nearestDist = typeof anchorRef.distance_km === "number" && Number.isFinite(anchorRef.distance_km)
        ? `${anchorRef.distance_km.toFixed(1)} km from ${anchorLabel}`
        : `Nearest anchor: ${anchorLabel}`;

    const stn = payload.nearest_station || {};
    const nearestStationLabel = stn.station_id
        ? `${redactSensitiveText(stn.station_id)}${Number.isFinite(stn.distance_km) ? ` (${stn.distance_km.toFixed(1)} km)` : ""}`
        : null;

    const readings = payload.readings || {};
    const sourceMeta = new Map(
        (Array.isArray(statusSources) ? statusSources : []).filter(isRecord).map(row => [row.source_id, row]),
    );
    const entries = forecastEntries(payload);
    const forecastCards = entries.map(entry => buildForecastCard(entry, sourceMeta));

    const goes = readings.goes19_truth || {};
    const goesParts = [];
    if (goes.status === "available") {
        if (text(goes.acm_category)) goesParts.push(`ACM: ${text(goes.acm_category).replaceAll("_", " ")}`);
        if (Number.isFinite(goes.cod_value)) goesParts.push(`COD: ${goes.cod_value.toFixed(2)}`);
    }
    const goesCard = {
        id: "goes19_truth",
        title: "GOES-19 Satellite Truth",
        available: goes.status === "available",
        primary: goesParts.length ? goesParts.join(" · ") : (goes.status === "available" ? "Scene archived" : "Unavailable"),
        detail: goes.status === "available"
            ? [localTime(goes.valid_local, goes.valid_utc), redactSensitiveText(goes.provider_attribution || "")].filter(Boolean).join(" · ")
            : describeReason(goes.reason, "No archived GOES-19 scene"),
        note: goes.licence ? redactSensitiveText(goes.licence) : null,
    };

    const obs = readings.station_obs || {};
    const obsPrimary = [];
    if (obs.status === "available") {
        if (text(obs.cloud_category)) obsPrimary.push(text(obs.cloud_category).replaceAll("_", " "));
        if (Number.isFinite(obs.temperature_c)) obsPrimary.push(fmtNum(obs.temperature_c, 1, "°C"));
        if (Number.isFinite(obs.wind_speed_kmh)) obsPrimary.push(`Wind ${fmtNum(obs.wind_speed_kmh, 0, " km/h")}`);
    }
    const obsDetails = [];
    if (obs.status === "available") {
        if (obs.station_id) obsDetails.push(`Station ${redactSensitiveText(obs.station_id)}`);
        if (Number.isFinite(obs.relative_humidity_pct)) obsDetails.push(`RH ${fmtNum(obs.relative_humidity_pct, 0, "%")}`);
        if (Number.isFinite(obs.visibility_km)) obsDetails.push(`Vis ${fmtNum(obs.visibility_km, 1, " km")}`);
        if (Number.isFinite(obs.ceiling_m)) obsDetails.push(`Ceiling ${fmtNum(obs.ceiling_m, 0, " m")}`);
        if (obs.provider_attribution) obsDetails.push(redactSensitiveText(obs.provider_attribution));
    }
    const stationCard = {
        id: "station_obs",
        title: "Nearest Station Obs",
        available: obs.status === "available",
        primary: obs.status === "available" ? (obsPrimary.join(" · ") || "Observation archived") : "Unavailable",
        detail: obs.status === "available"
            ? obsDetails.join(" · ")
            : `${text(obs.station_id) ? `Station ${text(obs.station_id)} · ` : ""}${describeReason(obs.reason, "No archived station obs")}`,
        note: obs.licence ? redactSensitiveText(obs.licence) : null,
    };

    const horiz = readings.horizons || {};
    const targetEntries = horiz.status === "available" && horiz.targets && typeof horiz.targets === "object"
        ? Object.entries(horiz.targets)
        : [];
    const horizPrimary = targetEntries.slice(0, 3).map(([tgt, row]) => {
        const alt = Number.isFinite(row?.altitude_deg) ? `${row.altitude_deg.toFixed(1)}°` : "—";
        const az = Number.isFinite(row?.azimuth_deg) ? `${row.azimuth_deg.toFixed(0)}°` : "—";
        return `${tgt}: alt ${alt} / az ${az}`;
    }).join(" · ");
    const horizonsCard = {
        id: "horizons",
        title: "Horizons Anchor Ephemeris",
        available: horiz.status === "available" && targetEntries.length > 0,
        primary: horizPrimary || "Unavailable",
        detail: horiz.status === "available"
            ? `${targetEntries.length} target(s) archived at ${anchorLabel}`
            : describeReason(horiz.reason, "No archived ephemeris"),
        note: "Public anchor ephemeris; not adjusted for private observer elevation.",
    };

    const hp = payload.horizon_profile || {};
    const hpAvailable = hp.status === "available";
    const hrdemUpgraded = Boolean(hp.hrdem_upgraded);
    const tierLabel = hrdemUpgraded
        ? "HRDEM 1 m cached (upgraded)"
        : hpAvailable
            ? `${redactSensitiveText(hp.resolution || "mrdem-30m")} (HRDEM 1 m on-demand)`
            : "Terrain unavailable";
    const hpSummary = hpAvailable && Number.isFinite(hp.min_horizon_deg) && Number.isFinite(hp.max_horizon_deg)
        ? `Horizon ${hp.min_horizon_deg.toFixed(1)}°–${hp.max_horizon_deg.toFixed(1)}° (mean ${Number.isFinite(hp.mean_horizon_deg) ? hp.mean_horizon_deg.toFixed(1) : "—"}°)`
        : "Horizon clearance unavailable";

    const rawGaps = Array.isArray(payload.coverage_gaps) ? payload.coverage_gaps : [];
    // A "<reading key>_missing" gap is named after the forecast reading it belongs to.
    const gapMessage = code => {
        const source = readings[code.replace(/_missing$/, "")]?.source_id;
        const entry = code.endsWith("_missing") && source
            ? entries.find(item => item?.reading?.source_id === source)
            : null;
        return entry && text(entry.label)
            ? `${text(entry.label)} forecast unavailable for this time.`
            : describeReason(code, "Unnamed coverage gap");
    };
    const coverageGaps = rawGaps.map(code => ({code: text(code), message: gapMessage(text(code))}));

    const archiveAvailable = Boolean(payload.archive_available);
    const cards = [...forecastCards, goesCard, stationCard, horizonsCard];
    const isEmptyArchive = !archiveAvailable || cards.every(c => !c.available);

    return {
        ok: true,
        archiveAvailable,
        isEmptyArchive,
        tier: tierInfo,
        anchorId: anchorRef.anchor_id || null,
        anchorLabel,
        anchorSummary: nearestDist,
        nearestStationLabel,
        validUtc: payload.valid_utc || null,
        validLocal: localTime(payload.valid_local, payload.valid_utc),
        dateLocal: payload.date_local || null,
        decisionCutoffLocal: localTime(payload.decision_cutoff_local, payload.decision_cutoff_utc),
        coverageGaps,
        cards,
        horizon: {
            available: hpAvailable,
            resolution: redactSensitiveText(hp.resolution || "unavailable"),
            tierLabel,
            hrdemUpgraded,
            // Never infer verified_open from terrain/horizon coverage.
            accessStatus: "unknown",
            accessNote: "access_status=\"unknown\" — terrain clearance never verifies legal or physical site access.",
            summary: hpSummary,
            verticalDatum: hp.vertical_datum ? redactSensitiveText(hp.vertical_datum) : null,
            uncertaintyNote: redactSensitiveText(
                hp.near_field_uncertainty_note ||
                "MRDEM 30 m provides island-wide screening; HRDEM 1 m is fetched on-demand when available.",
            ),
        },
        probabilityClaimStatus: PROBABILITY_CLAIM_STATUS,
        silentFallbackPermitted: SILENT_FALLBACK_PERMITTED,
    };
}

export function createSyncController({
    fetchImpl = (...args) => globalThis.fetch(...args),
    onUpdate = () => {},
    pollIntervalMs = 750,
    maxPollAttempts = 40,
} = {}) {
    let status = null;
    let fetchError = false;
    let autoSyncTriggered = false;
    let pollTimer = null;
    let pollCount = 0;
    let destroyed = false;
    let busyAction = false;

    const emit = () => {
        if (destroyed) return;
        onUpdate({status, fetchError, busyAction, pill: classifySyncPill(status, {fetchError})});
    };

    const stopPolling = () => {
        if (pollTimer != null) {
            clearTimeout(pollTimer);
            pollTimer = null;
        }
        pollCount = 0;
    };

    const schedulePoll = () => {
        stopPolling();
        if (destroyed || pollCount >= maxPollAttempts) return;
        const tick = async () => {
            if (destroyed) return;
            pollCount += 1;
            const current = await fetchStatus();
            if (current?.overall_state === "syncing" && pollCount < maxPollAttempts && !destroyed) {
                pollTimer = setTimeout(tick, pollIntervalMs);
            } else {
                stopPolling();
            }
        };
        pollTimer = setTimeout(tick, pollIntervalMs);
    };

    async function fetchStatus() {
        try {
            const resp = await fetchImpl("/avalon/sync/status", {method: "GET", headers: {Accept: "application/json"}});
            if (!resp || !resp.ok) {
                fetchError = true;
                emit();
                return null;
            }
            const data = await resp.json();
            status = data;
            fetchError = false;
            emit();
            return data;
        } catch {
            fetchError = true;
            emit();
            return null;
        }
    }

    async function triggerRefresh({force = false, includeBillable = false, sources = undefined} = {}) {
        busyAction = true;
        emit();
        try {
            const body = {force: Boolean(force), include_billable: Boolean(includeBillable)};
            if (Array.isArray(sources) && sources.length > 0) body.sources = sources;
            const resp = await fetchImpl("/avalon/sync/refresh", {
                method: "POST",
                headers: {"Content-Type": "application/json", Accept: "application/json"},
                body: JSON.stringify(body),
            });
            if (!resp || !resp.ok) {
                fetchError = true;
                return null;
            }
            const result = await resp.json();
            if (result?.overall_state === "syncing" || result?.status === "started" || result?.status === "already_syncing") {
                if (status && typeof status === "object") {
                    status = {...status, overall_state: "syncing"};
                }
                emit();
                schedulePoll();
            } else {
                await fetchStatus();
            }
            return result;
        } catch {
            fetchError = true;
            emit();
            return null;
        } finally {
            busyAction = false;
            emit();
        }
    }

    async function loadOnOpen() {
        const current = await fetchStatus();
        if (current && shouldAutoSync(current) && !autoSyncTriggered) {
            autoSyncTriggered = true;
            void triggerRefresh({force: false, includeBillable: false});
        }
        return current;
    }

    return {
        loadOnOpen,
        fetchStatus,
        triggerRefresh,
        stopPolling,
        getState: () => ({status, fetchError, autoSyncTriggered, busyAction}),
        destroy() {
            destroyed = true;
            stopPolling();
        },
    };
}

function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
        if (v == null || v === false) continue;
        if (k === "textContent") node.textContent = v;
        else if (k === "className") node.className = v;
        else node.setAttribute(k, v === true ? "" : String(v));
    }
    for (const child of children) {
        if (child == null || child === false) continue;
        node.append(typeof child === "string" ? document.createTextNode(child) : child);
    }
    return node;
}

export function mountNlSyncIsland({
    selectionApi = globalThis.window?.AvalonSelection,
    fetchImpl = (...args) => globalThis.fetch(...args),
    nowFn = () => new Date(),
    pollIntervalMs = 750,
    root = globalThis.document?.body,
} = {}) {
    if (!root || typeof document === "undefined") {
        throw new Error("mountNlSyncIsland requires a browser DOM.");
    }

    const existingRoot = document.querySelector("#nl-sync-root");
    if (existingRoot) existingRoot.remove();
    const existingDialog = document.querySelector("#nl-archive-dialog");
    if (existingDialog) existingDialog.remove();

    const syncRoot = el("div", {id: "nl-sync-root", className: "nl-sync-root"});
    const pillBtn = el("button", {
        type: "button",
        id: "nl-sync-pill",
        className: "nl-sync-pill",
        "data-state": "offline",
        "aria-haspopup": "dialog",
        "aria-expanded": "false",
        "aria-controls": "nl-archive-dialog",
        "aria-label": "Archive: Checking… Open Island of Newfoundland archive and sync panel.",
    },
    el("span", {className: "nl-sync-dot", "aria-hidden": "true"}),
    el("span", {className: "nl-sync-label-full", textContent: "Archive: Checking…"}),
    el("span", {className: "nl-sync-label-compact", textContent: "Archive…"}),
    );
    syncRoot.append(pillBtn);

    const header = root.querySelector("header");
    if (header && header.parentNode) {
        header.after(syncRoot);
    } else {
        root.prepend(syncRoot);
    }

    const dialog = el("dialog", {
        id: "nl-archive-dialog",
        className: "nl-archive-dialog",
        "aria-labelledby": "nl-archive-title",
    });

    const closeBtn = el("button", {type: "button", id: "nl-archive-close", className: "nl-btn", textContent: "Close"});
    const syncSummaryEl = el("p", {id: "nl-sync-summary", className: "nl-meta", role: "status", textContent: "Checking local archive status…"});
    const syncSourcesGrid = el("div", {id: "nl-sync-sources", className: "nl-sources-grid"});
    const syncSourcesSummaryEl = el("summary", {id: "nl-sync-sources-summary", textContent: "Source details"});
    // Closed by default on phones so ten or more sources do not bury the date controls.
    const syncSourcesDetails = el("details", {
        id: "nl-sync-sources-details",
        className: "nl-sources-details",
        open: globalThis.matchMedia?.("(max-width: 700px)").matches !== true,
    }, syncSourcesSummaryEl, syncSourcesGrid);
    const refreshFreeBtn = el("button", {type: "button", id: "nl-sync-refresh-free", className: "nl-btn nl-btn-primary", textContent: "Refresh Free"});
    const syncWn3Btn = el("button", {type: "button", id: "nl-sync-wn3", className: "nl-btn nl-btn-warn", textContent: "Sync WN3 (18Z)"});
    const wn3BudgetEl = el("p", {id: "nl-wn3-budget-note", className: "nl-note", textContent: "ADR 0003 Requester Pays · Cap $10.00 USD. Explicit click required for billable WeatherNext 3 sync."});

    const anchorSelect = el("select", {id: "nl-anchor-select", "aria-label": "Island of Newfoundland anchor"});
    for (const anchor of NL_ISLAND_ANCHORS) {
        anchorSelect.append(el("option", {value: anchor.id, textContent: `${anchor.label} · ${anchor.region}`}));
    }
    anchorSelect.append(el("option", {value: "__map_point__", textContent: "Selected map point (ephemeral)"}));

    const fitIslandBtn = el("button", {type: "button", id: "nl-fit-island", className: "nl-btn", textContent: "Fit Island"});
    const inspectNowBtn = el("button", {type: "button", id: "nl-inspect-run", className: "nl-btn", textContent: "Inspect"});

    const todayLocal = formatStJohnsDate(nowFn()) || "2026-12-24";
    const minLocal = shiftLocalDate(todayLocal, -DATE_RANGE_PAST_DAYS);
    const maxLocal = shiftLocalDate(todayLocal, DATE_RANGE_FUTURE_DAYS);

    const dateScrubber = el("input", {
        type: "range",
        id: "nl-date-scrubber",
        min: String(-DATE_RANGE_PAST_DAYS),
        max: String(DATE_RANGE_FUTURE_DAYS),
        step: "1",
        value: "0",
        "aria-label": "Archive date offset in days (-365 to +15)",
    });
    const dateInput = el("input", {
        type: "date",
        id: "nl-date-input",
        min: minLocal,
        max: maxLocal,
        value: todayLocal,
        "aria-label": "Archive date (America/St_Johns)",
    });
    const hourSelect = el("select", {
        id: "nl-hour-select",
        "aria-label": "Archive hour (America/St_Johns)",
    });
    for (let h = 0; h < 24; h++) {
        const lbl = `${String(h).padStart(2, "0")}:00`;
        const opt = el("option", {value: String(h), textContent: lbl});
        if (h === 21) opt.selected = true;
        hourSelect.append(opt);
    }
    const dateReadout = el("span", {id: "nl-date-readout", className: "nl-date-readout", textContent: `${todayLocal} 21:00 (Today · NST/NDT)`});

    const quickJumps = el("div", {className: "nl-quick-jumps"});
    for (const [label, offset] of [["−1y", -365], ["−30d", -30], ["−7d", -7], ["Today", 0], ["+7d", 7], ["+15d", 15]]) {
        const b = el("button", {type: "button", className: "nl-chip-btn", "data-offset": String(offset), textContent: label});
        quickJumps.append(b);
    }

    const inspectStatusEl = el("p", {id: "nl-inspect-status", className: "nl-meta", role: "status", textContent: "Select an anchor and date to inspect the Island of Newfoundland archive."});
    const tierBadgeRow = el("div", {id: "nl-tier-row", className: "nl-tier-row", hidden: true});
    const tierBadgeEl = el("span", {id: "nl-tier-badge", className: "nl-tier-badge"});
    const tierWarnEl = el("span", {id: "nl-tier-warn", className: "nl-note"});
    tierBadgeRow.append(tierBadgeEl, tierWarnEl);

    const gapBannerEl = el("div", {id: "nl-gap-banner", className: "nl-gap-banner", hidden: true});
    const cardsGridEl = el("div", {id: "nl-inspect-cards", className: "nl-cards-grid"});
    const horizonBoxEl = el("div", {id: "nl-horizon-box", className: "nl-horizon-box", hidden: true});

    dialog.append(
        el("div", {className: "nl-dlg-head"},
            el("div", {},
                el("h2", {id: "nl-archive-title", textContent: "Island of Newfoundland Archive & Sync"}),
                el("p", {className: "nl-note", textContent: "Times shown in America/St_Johns (NST/NDT). Joined on UTC. Private coordinates are never echoed or persisted."}),
            ),
            closeBtn,
        ),
        el("section", {className: "nl-section", "aria-labelledby": "nl-sync-heading"},
            el("div", {className: "nl-section-head"},
                el("h3", {id: "nl-sync-heading", textContent: "Source Freshness & Sync"}),
                el("div", {className: "nl-btn-row"}, refreshFreeBtn, syncWn3Btn),
            ),
            syncSummaryEl,
            wn3BudgetEl,
            syncSourcesDetails,
        ),
        el("section", {className: "nl-section", "aria-labelledby": "nl-island-heading"},
            el("div", {className: "nl-section-head"},
                el("h3", {id: "nl-island-heading", textContent: "Island Archive Replay & Date Scrubber (−1y → +15d)"}),
                fitIslandBtn,
            ),
            el("div", {className: "nl-control-row"},
                el("label", {className: "nl-field-label"},
                    el("span", {textContent: "Observing anchor"}),
                    anchorSelect,
                ),
                el("label", {className: "nl-field-label"},
                    el("span", {textContent: "Local date (America/St_Johns)"}),
                    dateInput,
                ),
                el("label", {className: "nl-field-label nl-field-hour"},
                    el("span", {textContent: "Hour (NST/NDT)"}),
                    hourSelect,
                ),
                inspectNowBtn,
            ),
            el("div", {className: "nl-scrubber-wrap"},
                dateScrubber,
                el("div", {className: "nl-scrubber-meta"}, dateReadout, quickJumps),
            ),
            tierBadgeRow,
            gapBannerEl,
            inspectStatusEl,
            horizonBoxEl,
            cardsGridEl,
        ),
        el("p", {
            className: "nl-adr-footer",
            textContent: "ADR 0002: probability_claim_status=\"uncalibrated-withheld\" · Provider metrics retain native units and attribution. Never infer access_status=\"verified_open\".",
        }),
    );
    root.append(dialog);

    let inspectAbort = null;
    let inspectSeq = 0;
    let inspectDebounce = null;
    let lastOpened = false;

    const getCurrentBaseDate = () => formatStJohnsDate(nowFn()) || todayLocal;

    function updateDateDisplay(offsetDays) {
        const baseDate = getCurrentBaseDate();
        const clamped = clampDateOffset(offsetDays);
        const dateLocal = shiftLocalDate(baseDate, clamped) || baseDate;
        dateScrubber.value = String(clamped);
        dateInput.min = shiftLocalDate(baseDate, -DATE_RANGE_PAST_DAYS) || minLocal;
        dateInput.max = shiftLocalDate(baseDate, DATE_RANGE_FUTURE_DAYS) || maxLocal;
        dateInput.value = dateLocal;
        const hrLbl = `${String(Number(hourSelect.value) || 0).padStart(2, "0")}:00`;
        const rel = clamped === 0 ? "Today" : clamped < 0 ? `${clamped}d (Past)` : `+${clamped}d (Forecast)`;
        dateReadout.textContent = `${dateLocal} ${hrLbl} · ${rel} · America/St_Johns`;
        return {clamped, dateLocal};
    }

    function renderSyncState({status, fetchError, busyAction, pill}) {
        pillBtn.dataset.state = pill.state;
        pillBtn.setAttribute("aria-label", pill.ariaLabel);
        pillBtn.querySelector(".nl-sync-label-full").textContent = pill.label;
        pillBtn.querySelector(".nl-sync-label-compact").textContent = pill.compactLabel;

        const vm = buildSyncSourcesViewModel(status);
        if (fetchError) {
            syncSummaryEl.textContent = "Archive status endpoint unreachable — running offline with zero fabricated data.";
        } else if (status) {
            const avail = status.archive_available ? "Archive readable" : "Archive not initialized yet";
            const checked = pill.lastCheckedLocal ? `Last checked ${pill.lastCheckedLocal}` : "Not checked this session";
            syncSummaryEl.textContent = `${pill.label} · ${avail} · ${checked}`;
        }
        wn3BudgetEl.textContent = vm.budget.notice;
        const offline = Boolean(fetchError || status?.offline_mode);
        refreshFreeBtn.disabled = Boolean(busyAction || offline);
        syncWn3Btn.disabled = Boolean(busyAction || offline || !vm.budget.headroom);

        const errors = vm.sources.filter(src => src.state === "error").length;
        syncSourcesSummaryEl.textContent = vm.sources.length
            ? `Source details (${vm.sources.length}${errors ? `, ${errors} with errors` : ""})`
            : "Source details (list unavailable)";
        syncSourcesGrid.replaceChildren(...vm.sources.map(src =>
            el("div", {className: "nl-source-card", "data-source-id": src.sourceId, "data-state": src.state},
                el("div", {className: "nl-source-top"},
                    el("strong", {textContent: src.label}),
                    el("span", {className: "nl-state-tag", "data-state": src.state, textContent: src.stateLabel}),
                ),
                el("small", {textContent: [src.cadenceLabel, src.billable ? "billable" : ""].filter(Boolean).join(" · ")}),
                el("small", {textContent: `Checked: ${src.lastCheckedLocal}`}),
                src.latestRunLocal ? el("small", {textContent: `Latest run: ${src.latestRunLocal}`}) : null,
                src.validSpanMin && src.validSpanMax
                    ? el("small", {textContent: `Span: ${src.validSpanMin} → ${src.validSpanMax}`})
                    : null,
                src.note ? el("small", {textContent: src.note}) : null,
                src.error ? el("small", {className: "nl-err-text", textContent: src.error}) : null,
            ),
        ));
    }

    function renderInspectResult(vm) {
        tierBadgeRow.hidden = false;
        tierBadgeEl.dataset.tier = vm.tier.tier;
        tierBadgeEl.textContent = vm.tier.badgeLabel;
        tierWarnEl.textContent = vm.tier.warningText;

        if (!vm.archiveAvailable || vm.coverageGaps.length > 0) {
            gapBannerEl.hidden = false;
            const heading = !vm.archiveAvailable
                ? "Coverage Gap — Local NL archive is empty or not initialized yet."
                : `Coverage Notice — ${vm.coverageGaps.length} gap(s) reported for this point/date.`;
            gapBannerEl.replaceChildren(
                el("strong", {textContent: heading}),
                el("ul", {className: "nl-gap-list"},
                    ...vm.coverageGaps.slice(0, 8).map(g => el("li", {textContent: g.message})),
                ),
            );
        } else {
            gapBannerEl.hidden = true;
            gapBannerEl.replaceChildren();
        }

        const stnText = vm.nearestStationLabel ? ` · Nearest airport ${vm.nearestStationLabel}` : "";
        const timeText = vm.validLocal ? ` · Valid ${vm.validLocal}` : "";
        inspectStatusEl.textContent = `${vm.anchorSummary}${stnText}${timeText}`;

        horizonBoxEl.hidden = false;
        horizonBoxEl.dataset.available = String(vm.horizon.available);
        horizonBoxEl.replaceChildren(
            el("div", {className: "nl-source-top"},
                el("strong", {textContent: `Terrain Horizon · ${vm.horizon.tierLabel}`}),
                el("span", {className: "nl-access-pill", textContent: 'access_status="unknown"'}),
            ),
            el("p", {textContent: vm.horizon.summary}),
            el("small", {textContent: vm.horizon.accessNote}),
            el("small", {textContent: vm.horizon.uncertaintyNote}),
        );

        cardsGridEl.replaceChildren(...vm.cards.map(card =>
            el("article", {className: "nl-provider-card", "data-provider": card.id, "data-available": String(card.available)},
                el("div", {className: "nl-source-top"},
                    el("h4", {textContent: card.title}),
                    el("span", {className: "nl-state-tag", "data-state": card.available ? "up_to_date" : "offline", textContent: card.available ? "available" : "gap"}),
                ),
                el("p", {className: "nl-card-primary", textContent: card.primary}),
                card.warning ? el("small", {className: "nl-card-warning", textContent: card.warning}) : null,
                ...(card.details ?? [card.detail]).filter(Boolean).map(line => el("small", {textContent: line})),
                card.note ? el("small", {className: "nl-card-note", textContent: card.note}) : null,
            ),
        ));
    }

    async function runInspect() {
        inspectAbort?.abort();
        const ac = new AbortController();
        inspectAbort = ac;
        const seq = ++inspectSeq;
        const dateLocal = dateInput.value || getCurrentBaseDate();
        const hourLocal = Number(hourSelect.value);
        const validUtc = localDateHourToUtcIso(dateLocal, Number.isFinite(hourLocal) ? hourLocal : 21);
        const chosen = anchorSelect.value;
        const body = {now_utc: nowFn().toISOString()};
        if (validUtc) body.valid_utc = validUtc;
        else body.date_local = dateLocal;

        if (chosen === "__map_point__") {
            const sel = selectionApi?.current?.();
            if (!sel || !Array.isArray(sel.coordinates) || !isWithinIslandBbox(sel.coordinates)) {
                inspectStatusEl.textContent = "Select a point inside the Island of Newfoundland bounds (46.5°–51.7°N, -59.5° to -52.5°W) or choose a public anchor.";
                gapBannerEl.hidden = false;
                gapBannerEl.replaceChildren(el("strong", {textContent: "Selected map point is outside the Island of Newfoundland bounding box."}));
                tierBadgeRow.hidden = true;
                horizonBoxEl.hidden = true;
                cardsGridEl.replaceChildren();
                return;
            }
            body.lon = sel.coordinates[0];
            body.lat = sel.coordinates[1];
        } else {
            body.anchor_id = chosen;
        }

        inspectStatusEl.textContent = "Inspecting local NL archive…";
        try {
            const resp = await fetchImpl("/avalon/nl/inspect", {
                method: "POST",
                signal: ac.signal,
                headers: {"Content-Type": "application/json", Accept: "application/json"},
                body: JSON.stringify(body),
            });
            if (seq !== inspectSeq) return;
            if (!resp || !resp.ok) {
                const vm = buildInspectViewModel(null, {nowUtc: nowFn().toISOString()});
                renderInspectResult(vm);
                return;
            }
            const data = await resp.json();
            if (seq !== inspectSeq) return;
            const vm = buildInspectViewModel(data, {
                nowUtc: nowFn().toISOString(),
                statusSources: syncController.getState().status?.sources,
            });
            renderInspectResult(vm);
        } catch (err) {
            if (err?.name === "AbortError" || seq !== inspectSeq) return;
            renderInspectResult(buildInspectViewModel(null, {nowUtc: nowFn().toISOString()}));
        }
    }

    function scheduleInspect() {
        clearTimeout(inspectDebounce);
        inspectDebounce = setTimeout(() => {
            if (dialog.open) void runInspect();
        }, 120);
    }

    function openDialog() {
        if (dialog.open) return;
        lastOpened = true;
        updateDateDisplay(Number(dateScrubber.value) || 0);
        pillBtn.setAttribute("aria-expanded", "true");
        if (typeof dialog.showModal === "function") dialog.showModal();
        else dialog.setAttribute("open", "");
        void syncController.fetchStatus();
        void runInspect();
    }

    function closeDialog() {
        if (!dialog.open) return;
        inspectAbort?.abort();
        clearTimeout(inspectDebounce);
        if (typeof dialog.close === "function") dialog.close();
        else dialog.removeAttribute("open");
    }

    dialog.addEventListener("close", () => {
        pillBtn.setAttribute("aria-expanded", "false");
        if (lastOpened && pillBtn.isConnected) {
            pillBtn.focus({preventScroll: true});
        }
    });

    // Prevent arrow-key scrubbing inside the dialog from cycling Map/Compare/Trip behind it.
    dialog.addEventListener("keydown", e => {
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") e.stopPropagation();
    });

    pillBtn.addEventListener("click", openDialog);
    closeBtn.addEventListener("click", closeDialog);

    refreshFreeBtn.addEventListener("click", () => {
        void syncController.triggerRefresh({force: true, includeBillable: false});
    });
    syncWn3Btn.addEventListener("click", () => {
        void syncController.triggerRefresh({force: true, includeBillable: true, sources: ["nl-wn3"]});
    });

    fitIslandBtn.addEventListener("click", () => {
        if (typeof selectionApi?.fitBounds === "function") {
            selectionApi.fitBounds(NL_ISLAND_FIT_BOUNDS);
        }
        closeDialog();
    });

    anchorSelect.addEventListener("change", () => {
        const val = anchorSelect.value;
        const anchor = NL_ISLAND_ANCHORS.find(a => a.id === val);
        if (anchor && selectionApi) {
            if (anchor.presetId && typeof selectionApi.selectPreset === "function") {
                selectionApi.selectPreset(anchor.presetId);
            } else if (typeof selectionApi.selectMap === "function") {
                selectionApi.selectMap([anchor.lon, anchor.lat]);
            }
        }
        scheduleInspect();
    });

    dateScrubber.addEventListener("input", () => {
        updateDateDisplay(Number(dateScrubber.value));
        scheduleInspect();
    });

    dateInput.addEventListener("change", () => {
        const baseDate = getCurrentBaseDate();
        const offset = clampDateOffset(diffLocalDateDays(baseDate, dateInput.value));
        updateDateDisplay(offset);
        scheduleInspect();
    });

    hourSelect.addEventListener("change", () => {
        updateDateDisplay(Number(dateScrubber.value));
        scheduleInspect();
    });

    quickJumps.addEventListener("click", e => {
        const btn = e.target.closest("button[data-offset]");
        if (!btn) return;
        updateDateDisplay(Number(btn.dataset.offset));
        void runInspect();
    });

    inspectNowBtn.addEventListener("click", () => {
        void runInspect();
    });

    const syncController = createSyncController({
        fetchImpl,
        onUpdate: renderSyncState,
        pollIntervalMs,
    });
    void syncController.loadOnOpen();

    return Object.freeze({
        open: openDialog,
        close: closeDialog,
        inspect: runInspect,
        syncController,
        getAnchorList: () => NL_ISLAND_ANCHORS,
        destroy() {
            clearTimeout(inspectDebounce);
            inspectAbort?.abort();
            syncController.destroy();
            dialog.remove();
            syncRoot.remove();
        },
    });
}
