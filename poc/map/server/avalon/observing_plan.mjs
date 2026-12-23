// Versioned Avalon observing plan contract, validators, and revision store.
// Parity module with poc/map/server/avalon/observing_plan.py.
// Follows ADR 0001 (UTC joins, America/St_Johns display, decision-cutoff freeze)
// and ADR 0002 (provenance, explicit unavailable/stale/expired states, no silent
// fixture fallback, no uncalibrated trip-success probability claims).

export const PLAN_SCHEMA_VERSION = "avalon-observing-plan/v1";
export const DISPLAY_TIMEZONE = "America/St_Johns";

export const PLAN_KINDS = Object.freeze(["live", "upcoming", "tonight", "custom", "pinned-replay"]);
export const EVENT_CLASSES = Object.freeze([
    "planet",
    "eclipse",
    "aurora",
    "field",
    "radiant",
    "comet",
    "occultation",
    "illuminated-pass",
    "custom",
]);
export const EVIDENCE_KINDS = Object.freeze(["provider", "retained", "simulation", "unknown"]);
export const OBSERVING_METHODS = Object.freeze(["visual", "camera", "telescope"]);
export const TIMING_MODES = Object.freeze(["continuous", "scheduled"]);
export const PATH_MODELS = Object.freeze(["stationary", "advected", "advected-wide", "strips"]);
export const ORIGIN_KINDS = Object.freeze(["public-site", "session-alias"]);
export const MAP_PIN_KINDS = Object.freeze(["public-site", "session-pin"]);
export const DARKNESS_PREFERENCES = Object.freeze(["astronomical", "nautical", "civil", "any"]);
export const FRESHNESS_STATUSES = Object.freeze(["current", "stale", "expired", "unavailable", "unverified"]);
export const EVIDENCE_STATUSES = Object.freeze(["ready", "partial", "unavailable", "stale", "expired"]);
export const PROBABILITY_CLAIM_STATUSES = Object.freeze([
    "none",
    "provider-attributed-only",
    "uncalibrated-withheld",
]);
export const VIEW_NAMES = Object.freeze(["map", "compare", "trip"]);
export const VIEW_STATUSES = Object.freeze(["fresh", "invalidated", "unavailable"]);

const ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
const SITE_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/;
const SHA256_RE = /^[0-9a-f]{64}$/;
const RFC3339_OFFSET_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?(Z|z|([+-])(\d{2}):(\d{2}))$/;
const LOCAL_WALL_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?$/;
const FORBIDDEN_COORDINATE_KEYS = new Set([
    "lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps",
]);
const REVISION_FIELDS = [
    "schema_version",
    "plan_id",
    "plan_kind",
    "replay_ref",
    "event",
    "observer",
    "observing_mode",
    "interval",
    "decision_cutoff",
    "constraints",
];

// Pure synchronous SHA-256 (FIPS 180-4) for browser + Node parity without async APIs.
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

    for (let offset = 0; offset < paddedLen; offset += 64) {
        for (let i = 0; i < 16; i++) w[i] = view.getUint32(offset + i * 4, false);
        for (let i = 16; i < 64; i++) {
            const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
            const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
            w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
        }
        let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
        for (let i = 0; i < 64; i++) {
            const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
            const ch = (e & f) ^ (~e & g);
            const temp1 = (h + S1 + ch + SHA256_K[i] + w[i]) >>> 0;
            const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
            const maj = (a & b) ^ (a & c) ^ (b & c);
            const temp2 = (S0 + maj) >>> 0;
            h = g; g = f; f = e; e = (d + temp1) >>> 0;
            d = c; c = b; b = a; a = (temp1 + temp2) >>> 0;
        }
        h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
        h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
    }
    return [h0, h1, h2, h3, h4, h5, h6, h7].map(v => v.toString(16).padStart(8, "0")).join("");
}

export class PlanValidationError extends Error {
    constructor(code, message) {
        super(message);
        this.name = "PlanValidationError";
        this.code = code;
    }
}

function isPlainObject(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value) &&
        [Object.prototype, null].includes(Object.getPrototypeOf(value));
}

function checkNoForbiddenKeys(obj, path) {
    for (const key of Reflect.ownKeys(obj)) {
        if (typeof key === "string" && FORBIDDEN_COORDINATE_KEYS.has(key.toLowerCase())) {
            throw new PlanValidationError(
                "private_coordinates_forbidden",
                `Private coordinate field '${path}${key}' is not permitted in an observing plan.`,
            );
        }
    }
}

function requireDict(value, allowedKeys, path) {
    if (!isPlainObject(value)) {
        throw new PlanValidationError("invalid_type", `Expected object at '${path}'.`);
    }
    checkNoForbiddenKeys(value, `${path}.`);
    const expected = new Set(allowedKeys);
    const actual = Object.keys(value);
    const extra = actual.filter(k => !expected.has(k)).sort();
    if (extra.length) {
        throw new PlanValidationError("unexpected_field", `Unexpected field(s) at '${path}': ${extra.join(", ")}.`);
    }
    const missing = allowedKeys.filter(k => !Object.hasOwn(value, k)).sort();
    if (missing.length) {
        throw new PlanValidationError("missing_field", `Missing required field(s) at '${path}': ${missing.join(", ")}.`);
    }
    return value;
}

function requireStr(value, label, {minLen = 1, maxLen = 128, pattern = null} = {}) {
    if (typeof value !== "string" || value.length < minLen || value.length > maxLen) {
        throw new PlanValidationError("invalid_string", `'${label}' must be a bounded non-empty string.`);
    }
    if (pattern && !pattern.test(value)) {
        throw new PlanValidationError("invalid_format", `'${label}' does not match required format.`);
    }
    return value;
}

function requireNullableStr(value, label, opts = {}) {
    return value === null ? null : requireStr(value, label, opts);
}

function requireEnum(value, allowed, label) {
    if (typeof value !== "string" || !allowed.includes(value)) {
        throw new PlanValidationError("invalid_enum", `'${label}' must be one of: ${allowed.join(", ")}.`);
    }
    return value;
}

function requireBool(value, label) {
    if (typeof value !== "boolean") {
        throw new PlanValidationError("invalid_boolean", `'${label}' must be a boolean.`);
    }
    return value;
}

function requireNumber(value, label, {positive = false, minimum = 0, maximum = null} = {}) {
    if (typeof value !== "number" || !Number.isFinite(value)) {
        throw new PlanValidationError("invalid_number", `'${label}' must be a finite number.`);
    }
    if (positive && value <= 0) {
        throw new PlanValidationError("invalid_range", `'${label}' must be positive.`);
    }
    if (!positive && value < minimum) {
        throw new PlanValidationError("invalid_range", `'${label}' must be >= ${minimum}.`);
    }
    if (maximum !== null && value > maximum) {
        throw new PlanValidationError("invalid_range", `'${label}' must be <= ${maximum}.`);
    }
    return value === 0 ? 0 : value;
}

// Represent parsed instants with exact microsecond precision (BigInt epoch microseconds).
function formatUtcMicros(epochMicros) {
    const neg = epochMicros < 0n;
    const abs = neg ? -epochMicros : epochMicros;
    const ms = Number(abs / 1000n) * (neg ? -1 : 1);
    const subMs = Number(abs % 1000n);
    const dt = new Date(ms);
    const pad = (n, w = 2) => String(n).padStart(w, "0");
    const base = `${pad(dt.getUTCFullYear(), 4)}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())}` +
        `T${pad(dt.getUTCHours())}:${pad(dt.getUTCMinutes())}:${pad(dt.getUTCSeconds())}`;
    const remMicros = ((dt.getUTCMilliseconds() * 1000) + subMs);
    if (remMicros === 0) return `${base}Z`;
    const frac = String(remMicros).padStart(6, "0").replace(/0+$/, "");
    return `${base}.${frac}Z`;
}

function formatOffsetMinutes(offsetMinutes) {
    const sign = offsetMinutes >= 0 ? "+" : "-";
    const abs = Math.abs(offsetMinutes);
    return `${sign}${String(Math.floor(abs / 60)).padStart(2, "0")}:${String(abs % 60).padStart(2, "0")}`;
}

function isValidCalendarDate(year, month, day, hour, minute, second) {
    if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second > 59) {
        return false;
    }
    const probe = new Date(Date.UTC(year, month - 1, day, hour, minute, second));
    return probe.getUTCFullYear() === year &&
        probe.getUTCMonth() === month - 1 &&
        probe.getUTCDate() === day &&
        probe.getUTCHours() === hour &&
        probe.getUTCMinutes() === minute &&
        probe.getUTCSeconds() === second;
}

/**
 * Strictly parse an RFC 3339 timestamp with explicit UTC offset.
 * Returns epoch microseconds as BigInt to match Python microsecond precision.
 */
export function parseRfc3339Instant(value, label = "timestamp") {
    if (typeof value !== "string") {
        throw new PlanValidationError("invalid_timestamp", `'${label}' must be an RFC 3339 string with offset.`);
    }
    const match = RFC3339_OFFSET_RE.exec(value);
    if (!match) {
        throw new PlanValidationError(
            "missing_or_invalid_offset",
            `'${label}' must be RFC 3339 with explicit UTC offset (Z or ±HH:MM).`,
        );
    }
    const [year, month, day, hour, minute, second] = match.slice(1, 7).map(Number);
    if (!isValidCalendarDate(year, month, day, hour, minute, second)) {
        throw new PlanValidationError("invalid_timestamp", `'${label}' is not a valid calendar instant.`);
    }
    const fracStr = match[7] ?? "";
    const micros = fracStr ? Number(fracStr.padEnd(6, "0")) : 0;
    let offsetMinutes = 0;
    if (match[8] !== "Z" && match[8] !== "z") {
        const sign = match[9] === "+" ? 1 : -1;
        const offH = Number(match[10]);
        const offM = Number(match[11]);
        if (offH > 23 || offM > 59) {
            throw new PlanValidationError("invalid_offset", `'${label}' has an out-of-range UTC offset.`);
        }
        offsetMinutes = sign * (offH * 60 + offM);
    }
    const epochMs = Date.UTC(year, month - 1, day, hour, minute, second) - offsetMinutes * 60_000;
    return BigInt(epochMs) * 1000n + BigInt(micros);
}

function getZoneParts(epochMicros, tzName) {
    const ms = Number(epochMicros / 1000n);
    const d = new Date(ms);
    const parts = Object.fromEntries(
        new Intl.DateTimeFormat("en-CA", {
            timeZone: tzName,
            hourCycle: "h23",
            year: "numeric",
            month: "2-digit",
            day: "2-digit",
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
            timeZoneName: "shortOffset",
        }).formatToParts(d).map(p => [p.type, p.value]),
    );
    const zoneShort = Object.fromEntries(
        new Intl.DateTimeFormat("en-CA", {
            timeZone: tzName,
            timeZoneName: "short",
        }).formatToParts(d).map(p => [p.type, p.value]),
    ).timeZoneName || tzName;

    const tzOff = parts.timeZoneName || "GMT";
    const offMatch = /^GMT([+-])(\d{1,2})(?::(\d{2}))?$/.exec(tzOff);
    const offsetMinutes = offMatch
        ? (offMatch[1] === "+" ? 1 : -1) * (Number(offMatch[2]) * 60 + Number(offMatch[3] ?? 0))
        : 0;

    return {
        year: Number(parts.year),
        month: Number(parts.month),
        day: Number(parts.day),
        hour: Number(parts.hour === "24" ? 0 : parts.hour),
        minute: Number(parts.minute),
        second: Number(parts.second),
        offsetMinutes,
        zone: zoneShort,
        localDate: `${parts.year}-${parts.month}-${parts.day}`,
    };
}

function matchesWall(parts, year, month, day, hour, minute, second) {
    return parts.year === year && parts.month === month && parts.day === day &&
        parts.hour === hour && parts.minute === minute && parts.second === second;
}

/**
 * Parse a timestamp in tzName, rejecting ambiguous DST fall-back wall times
 * and nonexistent spring-forward gap wall times when no offset is supplied.
 */
export function parseLocalWallTime(value, tzName = DISPLAY_TIMEZONE, label = "local_time") {
    if (typeof value !== "string") {
        throw new PlanValidationError("invalid_timestamp", `'${label}' must be a string.`);
    }
    const offsetMatch = RFC3339_OFFSET_RE.exec(value);
    if (offsetMatch) {
        const utcMicros = parseRfc3339Instant(value, label);
        if (offsetMatch[8] !== "Z" && offsetMatch[8] !== "z") {
            const sign = offsetMatch[9] === "+" ? 1 : -1;
            const suppliedOffset = sign * (Number(offsetMatch[10]) * 60 + Number(offsetMatch[11]));
            const actualOffset = getZoneParts(utcMicros, tzName).offsetMinutes;
            if (suppliedOffset !== actualOffset) {
                throw new PlanValidationError(
                    "dst_offset_mismatch",
                    `'${label}' offset ${formatOffsetMinutes(suppliedOffset)} does not match ` +
                    `${tzName} (${formatOffsetMinutes(actualOffset)}) at that instant.`,
                );
            }
        }
        return utcMicros;
    }

    const wallMatch = LOCAL_WALL_RE.exec(value);
    if (!wallMatch) {
        throw new PlanValidationError(
            "missing_or_invalid_offset",
            `'${label}' must include an explicit UTC offset (Z or ±HH:MM).`,
        );
    }
    const [year, month, day, hour, minute, second] = wallMatch.slice(1, 7).map(Number);
    if (!isValidCalendarDate(year, month, day, hour, minute, second)) {
        throw new PlanValidationError("invalid_timestamp", `'${label}' is not a valid calendar date/time.`);
    }
    const fracStr = wallMatch[7] ?? "";
    const micros = fracStr ? Number(fracStr.padEnd(6, "0")) : 0;
    const asUtcMs = Date.UTC(year, month - 1, day, hour, minute, second);

    // Probe candidate offsets surrounding the wall time (-24h to +24h) to find all
    // exact UTC instants that format to the requested wall clock in tzName.
    const candidateOffsets = new Set();
    for (const deltaHours of [-24, -6, -1, 0, 1, 6, 24]) {
        const probeMicros = BigInt(asUtcMs + deltaHours * 3_600_000) * 1000n;
        candidateOffsets.add(getZoneParts(probeMicros, tzName).offsetMinutes);
    }
    const matches = [];
    for (const offMin of [...candidateOffsets].sort((a, b) => b - a)) {
        const candidateMicros = BigInt(asUtcMs - offMin * 60_000) * 1000n + BigInt(micros);
        const parts = getZoneParts(candidateMicros, tzName);
        if (matchesWall(parts, year, month, day, hour, minute, second) && parts.offsetMinutes === offMin) {
            matches.push(candidateMicros);
        }
    }
    if (matches.length === 0) {
        throw new PlanValidationError(
            "nonexistent_dst_instant",
            `'${label}' (${value}) does not exist in ${tzName} (spring-forward gap).`,
        );
    }
    if (matches.length > 1) {
        throw new PlanValidationError(
            "ambiguous_dst_instant",
            `'${label}' (${value}) is ambiguous in ${tzName} (fall-back overlap); explicit UTC offset required.`,
        );
    }
    return matches[0];
}

export function toStJohnsDisplay(utcIso) {
    const utcMicros = parseRfc3339Instant(utcIso, "utcIso");
    const subMs = Number((utcMicros >= 0n ? utcMicros : -utcMicros) % 1000n);
    const ms = Number(utcMicros / 1000n);
    const parts = getZoneParts(utcMicros, DISPLAY_TIMEZONE);
    const offsetStr = formatOffsetMinutes(parts.offsetMinutes);
    const pad = (n, w = 2) => String(n).padStart(w, "0");
    const base = `${pad(parts.year, 4)}-${pad(parts.month)}-${pad(parts.day)}` +
        `T${pad(parts.hour)}:${pad(parts.minute)}:${pad(parts.second)}`;
    const remMicros = new Date(ms).getUTCMilliseconds() * 1000 + subMs;
    const iso = remMicros === 0
        ? `${base}${offsetStr}`
        : `${base}.${String(remMicros).padStart(6, "0").replace(/0+$/, "")}${offsetStr}`;

    // Determine DST fold: 1 if an earlier instant (within 3h) displays the same wall clock.
    let fold = 0;
    const earlier = getZoneParts(utcMicros - 3_600_000_000n, DISPLAY_TIMEZONE);
    if (matchesWall(earlier, parts.year, parts.month, parts.day, parts.hour, parts.minute, parts.second)) {
        fold = 1;
    }

    if (parseRfc3339Instant(iso, "roundtrip") !== utcMicros) {
        throw new PlanValidationError("roundtrip_mismatch", "America/St_Johns conversion failed round-trip check.");
    }
    return {
        iso,
        zone: parts.zone,
        offset: offsetStr,
        fold,
        local_date: parts.localDate,
    };
}

function canonicalize(value) {
    if (Array.isArray(value)) return value.map(canonicalize);
    if (isPlainObject(value)) {
        const out = {};
        for (const key of Object.keys(value).sort()) out[key] = canonicalize(value[key]);
        return out;
    }
    return value === 0 ? 0 : value;
}

export function canonicalJson(value) {
    // Match Python json.dumps(..., ensure_ascii=True) byte-for-byte for Unicode labels (e.g. "St. John’s").
    return JSON.stringify(canonicalize(value)).replace(
        /[\u007f-\uffff]/g,
        ch => `\\u${ch.charCodeAt(0).toString(16).padStart(4, "0")}`,
    );
}

export function revisionPayload(plan) {
    return {
        schema_version: plan.schema_version,
        plan_id: plan.plan_id,
        plan_kind: plan.plan_kind,
        replay_ref: plan.replay_ref,
        event: plan.event,
        observer: plan.observer,
        observing_mode: plan.observing_mode,
        interval: {
            start_utc: plan.interval.start_utc,
            end_utc: plan.interval.end_utc,
            display_timezone: plan.interval.display_timezone,
        },
        decision_cutoff: {
            cutoff_utc: plan.decision_cutoff.cutoff_utc,
        },
        constraints: plan.constraints,
    };
}

export function computePlanRevision(plan) {
    return sha256Hex(canonicalJson(revisionPayload(plan)));
}

function changedFields(previous, current) {
    const prevP = revisionPayload(previous);
    const currP = revisionPayload(current);
    const keys = new Set([...Object.keys(prevP), ...Object.keys(currP)]);
    return [...keys].filter(k => canonicalJson(prevP[k]) !== canonicalJson(currP[k])).sort();
}

function requireUtcStr(value, label) {
    return formatUtcMicros(parseRfc3339Instant(value, label));
}

function requireNullableUtcStr(value, label) {
    return value === null ? null : requireUtcStr(value, label);
}

function validateReplayRef(raw, planKind) {
    if (planKind === "pinned-replay") {
        if (raw === null || raw === undefined) {
            throw new PlanValidationError(
                "missing_replay_ref",
                "plan_kind 'pinned-replay' requires an explicit replay_ref with explicit_selection=true.",
            );
        }
        const rec = requireDict(
            raw,
            ["issue", "pin_id", "source_receipt_utc", "expires_utc", "explicit_selection"],
            "replay_ref",
        );
        if (!Number.isSafeInteger(rec.issue) || rec.issue < 1) {
            throw new PlanValidationError("invalid_issue", "'replay_ref.issue' must be a positive integer.");
        }
        if (rec.explicit_selection !== true) {
            throw new PlanValidationError(
                "implicit_replay_forbidden",
                "Pinned replay must be explicitly selected (replay_ref.explicit_selection must be true).",
            );
        }
        return {
            issue: rec.issue,
            pin_id: requireStr(rec.pin_id, "replay_ref.pin_id"),
            source_receipt_utc: requireUtcStr(rec.source_receipt_utc, "replay_ref.source_receipt_utc"),
            expires_utc: requireNullableUtcStr(rec.expires_utc, "replay_ref.expires_utc"),
            explicit_selection: true,
        };
    }
    if (raw !== null && raw !== undefined) {
        throw new PlanValidationError(
            "unexpected_replay_ref",
            `plan_kind '${planKind}' must set replay_ref to null (pinned replays cannot load silently).`,
        );
    }
    return null;
}

function validateEvent(raw) {
    const rec = requireDict(raw, ["event_id", "event_class", "target_id", "evidence_kind", "provider"], "event");
    const prov = requireDict(
        rec.provider,
        ["source_id", "edition", "release_utc", "receipt_utc", "expires_utc", "content_sha256"],
        "event.provider",
    );
    return {
        event_id: requireStr(rec.event_id, "event.event_id"),
        event_class: requireEnum(rec.event_class, EVENT_CLASSES, "event.event_class"),
        target_id: requireStr(rec.target_id, "event.target_id"),
        evidence_kind: requireEnum(rec.evidence_kind, EVIDENCE_KINDS, "event.evidence_kind"),
        provider: {
            source_id: requireStr(prov.source_id, "event.provider.source_id"),
            edition: requireNullableStr(prov.edition, "event.provider.edition"),
            release_utc: requireNullableUtcStr(prov.release_utc, "event.provider.release_utc"),
            receipt_utc: requireNullableUtcStr(prov.receipt_utc, "event.provider.receipt_utc"),
            expires_utc: requireNullableUtcStr(prov.expires_utc, "event.provider.expires_utc"),
            content_sha256: requireNullableStr(
                prov.content_sha256,
                "event.provider.content_sha256",
                {maxLen: 64, pattern: SHA256_RE},
            ),
        },
    };
}

function validateObserver(raw) {
    const rec = requireDict(
        raw,
        ["origin_ref", "candidate_site_ids", "map_pin_ref", "display_timezone"],
        "observer",
    );
    const origin = requireDict(
        rec.origin_ref,
        ["kind", "id", "label", "private_coordinates_redacted"],
        "observer.origin_ref",
    );
    const originKind = requireEnum(origin.kind, ORIGIN_KINDS, "observer.origin_ref.kind");
    const originId = requireStr(origin.id, "observer.origin_ref.id");
    const originLabel = requireStr(origin.label, "observer.origin_ref.label");
    const redacted = requireBool(origin.private_coordinates_redacted, "observer.origin_ref.private_coordinates_redacted");
    if (originKind === "session-alias" && !redacted) {
        throw new PlanValidationError(
            "private_origin_not_redacted",
            "Session-alias origins must set private_coordinates_redacted=true in shared plans.",
        );
    }
    if (!Array.isArray(rec.candidate_site_ids) || rec.candidate_site_ids.length < 1 || rec.candidate_site_ids.length > 32) {
        throw new PlanValidationError(
            "invalid_candidates",
            "'observer.candidate_site_ids' must be a non-empty list of at most 32 site IDs.",
        );
    }
    const candidates = rec.candidate_site_ids.map(
        s => requireStr(s, "observer.candidate_site_ids[]", {maxLen: 64, pattern: SITE_ID_RE}),
    );
    if (new Set(candidates).size !== candidates.length) {
        throw new PlanValidationError("duplicate_candidates", "'observer.candidate_site_ids' must be distinct.");
    }
    let mapPin = null;
    if (rec.map_pin_ref !== null) {
        const pin = requireDict(rec.map_pin_ref, ["kind", "ref_id"], "observer.map_pin_ref");
        mapPin = {
            kind: requireEnum(pin.kind, MAP_PIN_KINDS, "observer.map_pin_ref.kind"),
            ref_id: requireStr(pin.ref_id, "observer.map_pin_ref.ref_id"),
        };
    }
    if (rec.display_timezone !== DISPLAY_TIMEZONE) {
        throw new PlanValidationError("invalid_display_timezone", `'observer.display_timezone' must be '${DISPLAY_TIMEZONE}'.`);
    }
    return {
        origin_ref: {kind: originKind, id: originId, label: originLabel, private_coordinates_redacted: redacted},
        candidate_site_ids: candidates,
        map_pin_ref: mapPin,
        display_timezone: DISPLAY_TIMEZONE,
    };
}

function validateObservingMode(raw) {
    const rec = requireDict(
        raw,
        ["method", "timing_mode", "minimum_continuous_seconds", "scheduled_exposure_seconds", "band", "path_models"],
        "observing_mode",
    );
    const method = requireEnum(rec.method, OBSERVING_METHODS, "observing_mode.method");
    const timingMode = requireEnum(rec.timing_mode, TIMING_MODES, "observing_mode.timing_mode");
    const minCont = requireNumber(
        rec.minimum_continuous_seconds,
        "observing_mode.minimum_continuous_seconds",
        {positive: true},
    );
    let schedSec = null;
    if (timingMode === "scheduled") {
        schedSec = requireNumber(
            rec.scheduled_exposure_seconds,
            "observing_mode.scheduled_exposure_seconds",
            {positive: true},
        );
    } else if (rec.scheduled_exposure_seconds !== null) {
        throw new PlanValidationError(
            "unexpected_scheduled_exposure",
            "scheduled_exposure_seconds must be null when timing_mode is 'continuous'.",
        );
    }
    const band = requireNullableStr(rec.band, "observing_mode.band", {maxLen: 64});
    if (!Array.isArray(rec.path_models) || rec.path_models.length === 0 ||
        rec.path_models.some(m => typeof m !== "string" || !PATH_MODELS.includes(m))) {
        throw new PlanValidationError(
            "invalid_path_models",
            `'observing_mode.path_models' entries must be in: ${PATH_MODELS.join(", ")}.`,
        );
    }
    if (new Set(rec.path_models).size !== rec.path_models.length) {
        throw new PlanValidationError("duplicate_path_models", "'observing_mode.path_models' must be distinct.");
    }
    return {
        method,
        timing_mode: timingMode,
        minimum_continuous_seconds: minCont,
        scheduled_exposure_seconds: schedSec,
        band,
        path_models: PATH_MODELS.filter(m => rec.path_models.includes(m)),
    };
}

function normalizeInterval(raw) {
    if (!isPlainObject(raw)) {
        throw new PlanValidationError("invalid_type", "Expected object at 'interval'.");
    }
    checkNoForbiddenKeys(raw, "interval.");
    if (!Object.hasOwn(raw, "start_utc") || !Object.hasOwn(raw, "end_utc")) {
        throw new PlanValidationError("missing_field", "'interval' requires 'start_utc' and 'end_utc'.");
    }
    const allowed = new Set([
        "start_utc", "end_utc", "display_timezone", "start_local",
        "end_local", "crosses_local_midnight", "duration_seconds",
    ]);
    const extra = Object.keys(raw).filter(k => !allowed.has(k)).sort();
    if (extra.length) {
        throw new PlanValidationError("unexpected_field", `Unexpected field(s) at 'interval': ${extra.join(", ")}.`);
    }
    const tzName = raw.display_timezone ?? DISPLAY_TIMEZONE;
    if (tzName !== DISPLAY_TIMEZONE) {
        throw new PlanValidationError("invalid_display_timezone", `'interval.display_timezone' must be '${DISPLAY_TIMEZONE}'.`);
    }
    const startMicros = parseLocalWallTime(raw.start_utc, tzName, "interval.start_utc");
    const endMicros = parseLocalWallTime(raw.end_utc, tzName, "interval.end_utc");
    if (endMicros <= startMicros) {
        throw new PlanValidationError("invalid_interval", "'interval.end_utc' must be strictly after 'interval.start_utc'.");
    }
    const startUtc = formatUtcMicros(startMicros);
    const endUtc = formatUtcMicros(endMicros);
    const startLocal = toStJohnsDisplay(startUtc);
    const endLocal = toStJohnsDisplay(endUtc);
    return {
        start_utc: startUtc,
        end_utc: endUtc,
        display_timezone: DISPLAY_TIMEZONE,
        start_local: startLocal,
        end_local: endLocal,
        crosses_local_midnight: startLocal.local_date !== endLocal.local_date,
        duration_seconds: Number(endMicros - startMicros) / 1_000_000,
    };
}

function validateConstraints(raw) {
    const rec = requireDict(
        raw,
        [
            "setup_minutes",
            "pack_up_minutes",
            "cooldown_minutes",
            "max_outbound_drive_seconds",
            "preferred_round_trip_drive_hours",
            "return_deadline_utc",
            "darkness_preference",
            "min_horizon_clearance_deg",
            "switch_hurdle",
            "prices",
            "legacy_sensitivity",
        ],
        "constraints",
    );
    let prices = null;
    if (rec.prices !== null) {
        const p = requireDict(rec.prices, ["drive", "excess", "wait", "regret"], "constraints.prices");
        prices = Object.fromEntries(
            ["drive", "excess", "wait", "regret"].map(k => [k, requireNumber(p[k], `constraints.prices.${k}`)]),
        );
    }
    const sens = requireDict(
        rec.legacy_sensitivity,
        ["strictness", "goal_minutes", "delay_weight"],
        "constraints.legacy_sensitivity",
    );
    return {
        setup_minutes: requireNumber(rec.setup_minutes, "constraints.setup_minutes"),
        pack_up_minutes: requireNumber(rec.pack_up_minutes, "constraints.pack_up_minutes"),
        cooldown_minutes: requireNumber(rec.cooldown_minutes, "constraints.cooldown_minutes"),
        max_outbound_drive_seconds: requireNumber(rec.max_outbound_drive_seconds, "constraints.max_outbound_drive_seconds"),
        preferred_round_trip_drive_hours: requireNumber(
            rec.preferred_round_trip_drive_hours,
            "constraints.preferred_round_trip_drive_hours",
        ),
        return_deadline_utc: requireNullableUtcStr(rec.return_deadline_utc, "constraints.return_deadline_utc"),
        darkness_preference: requireEnum(rec.darkness_preference, DARKNESS_PREFERENCES, "constraints.darkness_preference"),
        min_horizon_clearance_deg: requireNumber(
            rec.min_horizon_clearance_deg,
            "constraints.min_horizon_clearance_deg",
            {minimum: 0, maximum: 90},
        ),
        switch_hurdle: requireNumber(rec.switch_hurdle, "constraints.switch_hurdle"),
        prices,
        legacy_sensitivity: {
            strictness: requireNumber(sens.strictness, "constraints.legacy_sensitivity.strictness"),
            goal_minutes: requireNumber(sens.goal_minutes, "constraints.legacy_sensitivity.goal_minutes", {positive: true}),
            delay_weight: requireNumber(sens.delay_weight, "constraints.legacy_sensitivity.delay_weight"),
        },
    };
}

export function evaluateReceipts(receipts, cutoffUtc, asOfUtc = null) {
    const cutoffMicros = parseRfc3339Instant(cutoffUtc, "cutoff_utc");
    const asOfMicros = asOfUtc !== null ? parseRfc3339Instant(asOfUtc, "as_of_utc") : cutoffMicros;
    const accepted = [];
    const excluded = [];
    if (!receipts) return {accepted, excluded};
    receipts.forEach((item, idx) => {
        const rec = requireDict(
            item,
            ["source_id", "edition", "release_utc", "receipt_utc", "valid_utc", "expires_utc"],
            `receipts[${idx}]`,
        );
        const norm = {
            source_id: requireStr(rec.source_id, `receipts[${idx}].source_id`),
            edition: requireNullableStr(rec.edition, `receipts[${idx}].edition`),
            release_utc: requireNullableUtcStr(rec.release_utc, `receipts[${idx}].release_utc`),
            receipt_utc: requireNullableUtcStr(rec.receipt_utc, `receipts[${idx}].receipt_utc`),
            valid_utc: requireNullableUtcStr(rec.valid_utc, `receipts[${idx}].valid_utc`),
            expires_utc: requireNullableUtcStr(rec.expires_utc, `receipts[${idx}].expires_utc`),
        };
        let reason = null;
        if (norm.receipt_utc === null) reason = "missing_receipt";
        else if (parseRfc3339Instant(norm.receipt_utc, "receipt_utc") > cutoffMicros) reason = "receipt_after_cutoff";
        else if (norm.release_utc !== null && parseRfc3339Instant(norm.release_utc, "release_utc") > cutoffMicros) reason = "release_after_cutoff";
        else if (norm.release_utc !== null && parseRfc3339Instant(norm.release_utc, "release_utc") > parseRfc3339Instant(norm.receipt_utc, "receipt_utc")) reason = "clock_conflict";
        else if (norm.valid_utc === null) reason = "missing_valid_time";
        else if (norm.expires_utc !== null && parseRfc3339Instant(norm.expires_utc, "expires_utc") <= asOfMicros) reason = "snapshot_expired";
        else if (norm.edition === null) reason = "missing_provider_edition";
        if (reason !== null) excluded.push({...norm, reason});
        else accepted.push(norm);
    });
    return {accepted, excluded};
}

function evaluateFreshness(event, replayRef, cutoffUtc, asOfUtc, receiptAudit) {
    const cutoffMicros = parseRfc3339Instant(cutoffUtc, "decision_cutoff.cutoff_utc");
    const asOfMicros = asOfUtc !== null ? parseRfc3339Instant(asOfUtc, "decision_cutoff.as_of_utc") : cutoffMicros;
    const {provider} = event;
    const expiresUtc = replayRef ? replayRef.expires_utc : provider.expires_utc;
    const staleReasons = new Set();
    const unavailableReasons = new Set();

    if (event.evidence_kind === "unknown") unavailableReasons.add("provider_unavailable");
    if (provider.edition === null) staleReasons.add("missing_provider_edition");
    if (provider.receipt_utc === null) staleReasons.add("missing_receipt");
    else if (parseRfc3339Instant(provider.receipt_utc, "event.provider.receipt_utc") > cutoffMicros) {
        staleReasons.add("receipt_after_cutoff");
        unavailableReasons.add("receipt_after_cutoff");
    }
    if (provider.release_utc !== null && parseRfc3339Instant(provider.release_utc, "event.provider.release_utc") > cutoffMicros) {
        staleReasons.add("release_after_cutoff");
        unavailableReasons.add("release_after_cutoff");
    }
    if (expiresUtc === null) staleReasons.add("missing_expires");
    else if (parseRfc3339Instant(expiresUtc, "expires_utc") <= asOfMicros) {
        staleReasons.add("snapshot_expired");
        unavailableReasons.add("snapshot_expired");
    }

    if (receiptAudit !== null) {
        for (const ex of receiptAudit.excluded) staleReasons.add(ex.reason);
        if (receiptAudit.accepted.length === 0 && receiptAudit.excluded.length > 0) {
            unavailableReasons.add("no_eligible_receipts");
        }
    }

    const stale = [...staleReasons].sort();
    const unavailable = [...unavailableReasons].sort();
    let freshness = "current";
    let evStatus = "ready";
    if (unavailable.includes("snapshot_expired")) {
        freshness = "expired"; evStatus = "expired";
    } else if (unavailable.includes("provider_unavailable") || unavailable.includes("receipt_after_cutoff") ||
            unavailable.includes("no_eligible_receipts")) {
        freshness = "unavailable"; evStatus = "unavailable";
    } else if (stale.includes("missing_receipt") || stale.includes("missing_provider_edition")) {
        freshness = "unverified"; evStatus = "unavailable";
    } else if (stale.includes("missing_expires")) {
        freshness = "stale"; evStatus = "stale";
    } else if (stale.length) {
        freshness = "stale"; evStatus = "partial";
    }
    return {freshness, staleReasons: stale, expiresUtc, evStatus, unavailableReasons: unavailable};
}

function deepClone(value) {
    return structuredClone(value);
}

export function buildObservingPlan(
    raw,
    {receipts = null, nowUtc = null, previousPlan = null, probabilityClaimStatus = "uncalibrated-withheld"} = {},
) {
    if (!isPlainObject(raw)) {
        throw new PlanValidationError("invalid_type", "Observing plan must be a JSON object.");
    }
    checkNoForbiddenKeys(raw, "");
    const allowedTop = new Set([
        "schema_version", "plan_id", "plan_kind", "revision", "replay_ref", "event",
        "observer", "observing_mode", "interval", "decision_cutoff", "constraints", "evidence_state",
    ]);
    const extra = Object.keys(raw).filter(k => !allowedTop.has(k)).sort();
    if (extra.length) {
        throw new PlanValidationError("unexpected_field", `Unexpected top-level field(s): ${extra.join(", ")}.`);
    }
    for (const req of [
        "schema_version", "plan_id", "plan_kind", "event", "observer",
        "observing_mode", "interval", "decision_cutoff", "constraints",
    ]) {
        if (!Object.hasOwn(raw, req)) {
            throw new PlanValidationError("missing_field", `Missing required top-level field '${req}'.`);
        }
    }
    if (raw.schema_version !== PLAN_SCHEMA_VERSION) {
        throw new PlanValidationError(
            "unsupported_schema_version",
            `Unsupported schema_version '${raw.schema_version}'; expected '${PLAN_SCHEMA_VERSION}'.`,
        );
    }

    const planId = requireStr(raw.plan_id, "plan_id", {pattern: ID_RE});
    const planKind = requireEnum(raw.plan_kind, PLAN_KINDS, "plan_kind");
    const replayRef = validateReplayRef(raw.replay_ref, planKind);
    const event = validateEvent(raw.event);
    const observer = validateObserver(raw.observer);
    const observingMode = validateObservingMode(raw.observing_mode);
    const interval = normalizeInterval(raw.interval);

    if (!isPlainObject(raw.decision_cutoff)) {
        throw new PlanValidationError("invalid_type", "Expected object at 'decision_cutoff'.");
    }
    checkNoForbiddenKeys(raw.decision_cutoff, "decision_cutoff.");
    if (!Object.hasOwn(raw.decision_cutoff, "cutoff_utc")) {
        throw new PlanValidationError("missing_field", "'decision_cutoff.cutoff_utc' is required.");
    }
    const cutoffUtc = requireUtcStr(raw.decision_cutoff.cutoff_utc, "decision_cutoff.cutoff_utc");
    const cutoffMicros = parseRfc3339Instant(cutoffUtc, "decision_cutoff.cutoff_utc");
    const endMicros = parseRfc3339Instant(interval.end_utc, "interval.end_utc");
    if (cutoffMicros > endMicros) {
        throw new PlanValidationError(
            "cutoff_after_interval_end",
            "'decision_cutoff.cutoff_utc' cannot be after 'interval.end_utc'.",
        );
    }
    const asOfRaw = nowUtc !== null ? nowUtc : (raw.decision_cutoff.as_of_utc ?? null);
    const asOfUtc = requireNullableUtcStr(asOfRaw, "decision_cutoff.as_of_utc");

    const constraints = validateConstraints(raw.constraints);
    if (constraints.return_deadline_utc !== null &&
        parseRfc3339Instant(constraints.return_deadline_utc, "constraints.return_deadline_utc") < cutoffMicros) {
        throw new PlanValidationError(
            "return_deadline_before_cutoff",
            "'constraints.return_deadline_utc' cannot precede 'decision_cutoff.cutoff_utc'.",
        );
    }

    let claimStatus = requireEnum(
        probabilityClaimStatus,
        PROBABILITY_CLAIM_STATUSES,
        "probability_claim_status",
    );
    if (raw.evidence_state !== undefined && raw.evidence_state !== null) {
        if (!isPlainObject(raw.evidence_state)) {
            throw new PlanValidationError("invalid_type", "Expected object at 'evidence_state'.");
        }
        if (raw.evidence_state.silent_fallback_permitted === true) {
            throw new PlanValidationError(
                "silent_fallback_forbidden",
                "Observing plan forbids silent fixture fallback (silent_fallback_permitted must be false).",
            );
        }
        if (Object.hasOwn(raw.evidence_state, "probability_claim_status")) {
            claimStatus = requireEnum(
                raw.evidence_state.probability_claim_status,
                PROBABILITY_CLAIM_STATUSES,
                "evidence_state.probability_claim_status",
            );
        }
    }

    const receiptAudit = receipts !== null ? evaluateReceipts(receipts, cutoffUtc, asOfUtc) : null;
    const {freshness, staleReasons, expiresUtc, evStatus, unavailableReasons} = evaluateFreshness(
        event, replayRef, cutoffUtc, asOfUtc, receiptAudit,
    );

    const plan = {
        schema_version: PLAN_SCHEMA_VERSION,
        plan_id: planId,
        plan_kind: planKind,
        revision: "",
        replay_ref: replayRef,
        event,
        observer,
        observing_mode: observingMode,
        interval,
        decision_cutoff: {
            cutoff_utc: cutoffUtc,
            as_of_utc: asOfUtc,
            expires_utc: expiresUtc,
            freshness_status: freshness,
            stale_reasons: staleReasons,
        },
        constraints,
        evidence_state: {},
    };
    plan.revision = computePlanRevision(plan);

    if (raw.revision !== undefined && raw.revision !== null) {
        const supplied = requireStr(raw.revision, "revision", {maxLen: 64, pattern: SHA256_RE});
        if (supplied !== plan.revision) {
            throw new PlanValidationError(
                "revision_mismatch",
                `Supplied revision '${supplied}' does not match canonical revision '${plan.revision}'.`,
            );
        }
    }

    let changed = [];
    let prevRev = null;
    if (previousPlan !== null) {
        validateObservingPlan(previousPlan);
        prevRev = previousPlan.revision;
        if (prevRev !== plan.revision) changed = changedFields(previousPlan, plan);
    }

    const views = {};
    for (const view of VIEW_NAMES) {
        if (changed.length) {
            views[view] = {
                status: "invalidated",
                bound_revision: prevRev,
                invalidated_reason: "plan_revision_changed",
                changed_fields: [...changed],
                decision_id: null,
            };
        } else if (evStatus === "unavailable" || evStatus === "expired" || evStatus === "stale") {
            views[view] = {
                status: "unavailable",
                bound_revision: plan.revision,
                invalidated_reason: unavailableReasons[0] ?? staleReasons[0],
                changed_fields: [],
                decision_id: null,
            };
        } else {
            views[view] = {
                status: "fresh",
                bound_revision: plan.revision,
                invalidated_reason: null,
                changed_fields: [],
                decision_id: null,
            };
        }
    }

    plan.evidence_state = {
        status: evStatus,
        unavailable_reasons: unavailableReasons,
        silent_fallback_permitted: false,
        probability_claim_status: claimStatus,
        views,
    };
    return plan;
}

export function validateObservingPlan(plan, {expectedRevision = null} = {}) {
    requireDict(
        plan,
        [
            "schema_version", "plan_id", "plan_kind", "revision", "replay_ref", "event",
            "observer", "observing_mode", "interval", "decision_cutoff", "constraints", "evidence_state",
        ],
        "",
    );
    requireStr(plan.revision, "revision", {maxLen: 64, pattern: SHA256_RE});
    const cutoff = requireDict(
        plan.decision_cutoff,
        ["cutoff_utc", "as_of_utc", "expires_utc", "freshness_status", "stale_reasons"],
        "decision_cutoff",
    );
    requireEnum(cutoff.freshness_status, FRESHNESS_STATUSES, "decision_cutoff.freshness_status");
    const ev = requireDict(
        plan.evidence_state,
        ["status", "unavailable_reasons", "silent_fallback_permitted", "probability_claim_status", "views"],
        "evidence_state",
    );
    requireEnum(ev.status, EVIDENCE_STATUSES, "evidence_state.status");
    if (ev.silent_fallback_permitted !== false) {
        throw new PlanValidationError(
            "silent_fallback_forbidden",
            "'evidence_state.silent_fallback_permitted' must be false.",
        );
    }
    requireEnum(ev.probability_claim_status, PROBABILITY_CLAIM_STATUSES, "evidence_state.probability_claim_status");
    const views = requireDict(ev.views, VIEW_NAMES, "evidence_state.views");
    for (const viewName of VIEW_NAMES) {
        const vs = requireDict(
            views[viewName],
            ["status", "bound_revision", "invalidated_reason", "changed_fields", "decision_id"],
            `evidence_state.views.${viewName}`,
        );
        requireEnum(vs.status, VIEW_STATUSES, `evidence_state.views.${viewName}.status`);
    }
    const intervalIn = requireDict(
        plan.interval,
        ["start_utc", "end_utc", "display_timezone", "start_local", "end_local", "crosses_local_midnight", "duration_seconds"],
        "interval",
    );
    const input = Object.fromEntries(REVISION_FIELDS.map(k => [k, plan[k]]));
    const normalized = buildObservingPlan({...input, revision: plan.revision, evidence_state: ev});
    if (expectedRevision !== null && plan.revision !== expectedRevision) {
        throw new PlanValidationError(
            "stale_plan_revision",
            `Plan revision '${plan.revision}' does not match expected revision '${expectedRevision}'.`,
        );
    }
    if (canonicalJson(intervalIn.start_local) !== canonicalJson(normalized.interval.start_local) ||
        canonicalJson(intervalIn.end_local) !== canonicalJson(normalized.interval.end_local)) {
        throw new PlanValidationError("local_display_mismatch", "Interval America/St_Johns display does not match UTC bounds.");
    }
    if (intervalIn.crosses_local_midnight !== normalized.interval.crosses_local_midnight) {
        throw new PlanValidationError("midnight_flag_mismatch", "crosses_local_midnight flag disagrees with local dates.");
    }
    if (intervalIn.duration_seconds !== normalized.interval.duration_seconds) {
        throw new PlanValidationError("duration_mismatch", "interval.duration_seconds disagrees with UTC bounds.");
    }
    return normalized;
}

export function checkDecisionBinding(plan, {view, decisionRevision, decisionId = null}) {
    if (!VIEW_NAMES.includes(view)) {
        throw new PlanValidationError("invalid_view", `Unknown view '${view}'.`);
    }
    const activeRevision = plan.revision;
    if (!decisionRevision || decisionRevision !== activeRevision) {
        return {
            valid: false,
            view,
            status: "invalidated",
            reason: "stale_revision",
            active_revision: activeRevision,
            decision_revision: decisionRevision ?? null,
            decision_id: decisionId,
        };
    }
    const evStatus = plan.evidence_state.status;
    if (evStatus === "unavailable" || evStatus === "stale" || evStatus === "expired") {
        return {
            valid: false,
            view,
            status: "unavailable",
            reason: evStatus,
            active_revision: activeRevision,
            decision_revision: decisionRevision,
            decision_id: decisionId,
        };
    }
    return {
        valid: true,
        view,
        status: "fresh",
        reason: null,
        active_revision: activeRevision,
        decision_revision: decisionRevision,
        decision_id: decisionId,
    };
}

export function fromV4Settings(
    settings,
    {
        planId,
        planKind,
        event,
        observer,
        interval,
        decisionCutoffUtc,
        method = "visual",
        scheduledExposureSeconds = null,
        band = null,
        replayRef = null,
        setupMinutes = 15,
        packUpMinutes = 10,
        cooldownMinutes = 0,
        returnDeadlineUtc = null,
        darknessPreference = "astronomical",
        minHorizonClearanceDeg = 15,
        receipts = null,
        nowUtc = null,
    },
) {
    if (!isPlainObject(settings) || settings.version !== 1) {
        throw new PlanValidationError("unsupported_v4_settings", "Expected M5 v4 settings version 1.");
    }
    const {timing, preferences, assumptions} = settings;
    const sens = preferences.legacySensitivity;
    return buildObservingPlan(
        {
            schema_version: PLAN_SCHEMA_VERSION,
            plan_id: planId,
            plan_kind: planKind,
            replay_ref: replayRef,
            event,
            observer,
            observing_mode: {
                method,
                timing_mode: timing.mode,
                minimum_continuous_seconds: timing.minimumContinuousSeconds,
                scheduled_exposure_seconds: scheduledExposureSeconds,
                band,
                path_models: [...assumptions.pathModels],
            },
            interval,
            decision_cutoff: {cutoff_utc: decisionCutoffUtc},
            constraints: {
                setup_minutes: setupMinutes,
                pack_up_minutes: packUpMinutes,
                cooldown_minutes: cooldownMinutes,
                max_outbound_drive_seconds: timing.maxOutboundDriveSeconds,
                preferred_round_trip_drive_hours: preferences.preferredDriveHours,
                return_deadline_utc: returnDeadlineUtc,
                darkness_preference: darknessPreference,
                min_horizon_clearance_deg: minHorizonClearanceDeg,
                switch_hurdle: preferences.switchHurdle,
                prices: preferences.prices === null ? null : deepClone(preferences.prices),
                legacy_sensitivity: {
                    strictness: sens.strictness,
                    goal_minutes: sens.goalMinutes,
                    delay_weight: sens.delayWeight,
                },
            },
        },
        {receipts, nowUtc},
    );
}

export function toV4Settings(plan) {
    const mode = plan.observing_mode;
    const constraints = plan.constraints;
    const sens = constraints.legacy_sensitivity;
    return {
        version: 1,
        timing: {
            mode: mode.timing_mode,
            minimumContinuousSeconds: mode.minimum_continuous_seconds,
            maxOutboundDriveSeconds: constraints.max_outbound_drive_seconds,
        },
        preferences: {
            preferredDriveHours: constraints.preferred_round_trip_drive_hours,
            prices: constraints.prices === null ? null : deepClone(constraints.prices),
            switchHurdle: constraints.switch_hurdle,
            legacySensitivity: {
                strictness: sens.strictness,
                goalMinutes: sens.goal_minutes,
                delayWeight: sens.delay_weight,
            },
        },
        assumptions: {pathModels: [...mode.path_models]},
    };
}

function sameReceiptScope(prevPlan, raw) {
    if (prevPlan === null || !isPlainObject(raw)) return false;
    try {
        const rawEvent = validateEvent(raw.event);
        const rawCutoff = requireUtcStr(raw.decision_cutoff?.cutoff_utc, "decision_cutoff.cutoff_utc");
        return canonicalJson(prevPlan.event) === canonicalJson(rawEvent) &&
            prevPlan.decision_cutoff.cutoff_utc === rawCutoff;
    } catch {
        return false;
    }
}

export function createObservingPlanStore(initialPlan = null) {
    let plan = null;
    let lastReceipts = null;
    const decisions = new Map();
    const listeners = new Set();

    function current() {
        return plan === null ? null : deepClone(plan);
    }

    function currentReceipts() {
        return lastReceipts === null ? null : deepClone(lastReceipts);
    }

    function subscribe(listener) {
        if (typeof listener !== "function") throw new TypeError("Expected a plan store listener function");
        listeners.add(listener);
        return () => listeners.delete(listener);
    }

    function update(raw, options = {}) {
        const safeOpts = options && typeof options === "object" ? options : {};
        const nowUtc = safeOpts.nowUtc ?? null;
        const hasReceipts = Object.hasOwn(safeOpts, "receipts") && safeOpts.receipts !== undefined;
        const effectiveReceipts = hasReceipts
            ? safeOpts.receipts
            : (sameReceiptScope(plan, raw) ? lastReceipts : null);
        const next = buildObservingPlan(raw, {receipts: effectiveReceipts, nowUtc, previousPlan: plan});
        const changed = plan !== null ? changedFields(plan, next) : [];
        if (plan === null || plan.revision !== next.revision) {
            decisions.clear();
        }
        plan = next;
        lastReceipts = effectiveReceipts === null ? null : deepClone(effectiveReceipts);
        const snapshot = deepClone(next);
        for (const listener of [...listeners]) listener(deepClone(snapshot), [...changed]);
        return snapshot;
    }

    function bindDecision(view, {revision, decisionId, payload = null}) {
        if (plan === null) {
            throw new PlanValidationError("no_active_plan", "Cannot bind a decision without an active observing plan.");
        }
        const check = checkDecisionBinding(plan, {view, decisionRevision: revision, decisionId});
        if (!check.valid) {
            throw new PlanValidationError(
                check.reason ?? "stale_revision",
                `Decision '${decisionId}' for view '${view}' rejected (${check.reason}).`,
            );
        }
        const entry = {view, decision_id: decisionId, revision, payload: deepClone(payload)};
        decisions.set(view, entry);
        plan.evidence_state.views[view] = {
            status: "fresh",
            bound_revision: revision,
            invalidated_reason: null,
            changed_fields: [],
            decision_id: decisionId,
        };
        return deepClone(entry);
    }

    function getViewDecision(view) {
        if (!VIEW_NAMES.includes(view)) {
            throw new PlanValidationError("invalid_view", `Unknown view '${view}'.`);
        }
        if (plan === null) return null;
        const entry = decisions.get(view);
        if (!entry) return null;
        const check = checkDecisionBinding(plan, {
            view,
            decisionRevision: entry.revision,
            decisionId: entry.decision_id,
        });
        return check.valid ? deepClone(entry) : null;
    }

    if (initialPlan !== null) update(initialPlan);
    return Object.freeze({current, currentReceipts, subscribe, update, bindDecision, getViewDecision});
}
