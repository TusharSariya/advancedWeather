// Bind browser GPS status, map selections, and trip preferences to the shared
// avalon-observing-plan/v1 store.
// Follows ADR 0001 (UTC joins, America/St_Johns display, strict RFC 3339 / DST
// validation, cutoff freeze) and ADR 0002 (explicit unavailable/stale/expired
// states, no silent fixture fallback, no uncalibrated probability claims).
// Privacy invariant: exact GPS and custom map coordinates stay strictly in
// in-memory session state and NEVER enter serialized plans, browser storage,
// URLs, or logs.

import {
    DARKNESS_PREFERENCES,
    DISPLAY_TIMEZONE,
    OBSERVING_METHODS,
    PATH_MODELS,
    PLAN_SCHEMA_VERSION,
    PROBABILITY_CLAIM_STATUSES,
    TIMING_MODES,
    VIEW_NAMES,
    PlanValidationError,
    buildObservingPlan,
    createObservingPlanStore,
    parseLocalWallTime,
    toStJohnsDisplay,
    toV4Settings,
} from "./observing_plan.mjs";
import {defaultV4Settings, validateV4Settings} from "./v4_settings.mjs";

export const PUBLIC_SITE_PRESETS = Object.freeze([
    Object.freeze({presetId: "stjohns", siteId: "st-johns", label: "St. John’s"}),
    Object.freeze({presetId: "whitbourne", siteId: "whitbourne", label: "Whitbourne"}),
]);

export const GPS_STATUSES = Object.freeze([
    "idle",
    "locating",
    "ready",
    "denied",
    "timeout",
    "unavailable",
    "stale",
    "invalid",
    "canceled",
    "insecure",
]);

export const GPS_FALLBACK_STATUSES = Object.freeze(new Set([
    "denied",
    "timeout",
    "unavailable",
    "stale",
    "invalid",
    "canceled",
    "insecure",
]));

export const DEFAULT_REPLAY_CUTOFF_UTC = "2026-12-23T21:00:00Z";
export const DEFAULT_REPLAY_INTERVAL = Object.freeze({
    start_utc: "2026-12-23T21:00:00Z",
    end_utc: "2026-12-23T23:00:00Z",
    display_timezone: DISPLAY_TIMEZONE,
});

const FORBIDDEN_COORD_KEYS = new Set([
    "lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps",
]);

const GPS_MESSAGES = Object.freeze({
    idle: "No GPS fix requested.",
    locating: "Requesting device location…",
    ready: "Device fix captured for this session only.",
    denied: "GPS permission denied. Select a manual map pin or public town — no location simulated.",
    timeout: "GPS request timed out. Select a manual map pin or public town — no location simulated.",
    unavailable: "GPS unavailable. Select a manual map pin or public town — no location simulated.",
    stale: "GPS fix was stale or invalid. Select a manual map pin or public town — no location simulated.",
    invalid: "GPS returned an invalid location. Select a manual map pin or public town — no location simulated.",
    canceled: "GPS request canceled. Select a manual map pin or public town — no location simulated.",
    insecure: "GPS requires HTTPS or a trusted local address. Select a manual map pin or public town.",
});

const PRESET_BY_ID = new Map(PUBLIC_SITE_PRESETS.map(p => [p.presetId, p]));
const PRESET_BY_SITE_ID = new Map(PUBLIC_SITE_PRESETS.map(p => [p.siteId, p]));
const VIEW_LABELS = Object.freeze({map: "Map", compare: "Compare", trip: "Trip"});

const localFormatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIMEZONE,
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZoneName: "shortOffset",
});

function formatUtcMicros(epochMicros) {
    const neg = epochMicros < 0n;
    const abs = neg ? -epochMicros : epochMicros;
    const ms = Number(abs / 1000n) * (neg ? -1 : 1);
    const subMs = Number(abs % 1000n);
    const dt = new Date(ms);
    const pad = (n, w = 2) => String(n).padStart(w, "0");
    const base = `${pad(dt.getUTCFullYear(), 4)}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())}` +
        `T${pad(dt.getUTCHours())}:${pad(dt.getUTCMinutes())}:${pad(dt.getUTCSeconds())}`;
    const remMicros = dt.getUTCMilliseconds() * 1000 + subMs;
    if (remMicros === 0) return `${base}Z`;
    return `${base}.${String(remMicros).padStart(6, "0").replace(/0+$/, "")}Z`;
}

function validCoordinates(coords) {
    return Array.isArray(coords) &&
        coords.length === 2 &&
        coords.every(v => typeof v === "number" && Number.isFinite(v)) &&
        Math.abs(coords[0]) <= 180 &&
        Math.abs(coords[1]) <= 90;
}

function requireFiniteNonNegative(value, label) {
    if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
        throw new PlanValidationError("invalid_range", `'${label}' must be a finite non-negative number.`);
    }
    return value === 0 ? 0 : value;
}

function requireFinitePositive(value, label) {
    if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
        throw new PlanValidationError("invalid_range", `'${label}' must be a finite positive number.`);
    }
    return value;
}

function requireIsoIfPresent(value, label) {
    if (value === undefined || value === null || value === "") return null;
    if (typeof value !== "string") {
        throw new PlanValidationError("invalid_timestamp", `'${label}' must be an ISO 8601 string.`);
    }
    return formatUtcMicros(parseLocalWallTime(value.trim(), DISPLAY_TIMEZONE, label));
}

function requireCleanLabel(value, fallback) {
    if (typeof value !== "string") return fallback;
    const trimmed = value.trim().slice(0, 128);
    return trimmed.length > 0 ? trimmed : fallback;
}

function deepClone(value) {
    return structuredClone(value);
}

/** Map a picker preset ID ('stjohns') or plan site ID ('st-johns') to a plan site ID. */
export function toPlanSiteId(id) {
    if (typeof id !== "string") return null;
    const preset = PRESET_BY_ID.get(id) ?? PRESET_BY_SITE_ID.get(id);
    return preset ? preset.siteId : null;
}

/** Map a plan site ID ('st-johns') back to a picker preset ID ('stjohns'). */
export function fromPlanSiteId(siteId) {
    if (typeof siteId !== "string") return null;
    const preset = PRESET_BY_SITE_ID.get(siteId) ?? PRESET_BY_ID.get(siteId);
    return preset ? preset.presetId : null;
}

/** Recursively assert that no forbidden coordinate keys exist anywhere in value. */
export function assertNoRawCoordinates(value, path = "") {
    if (Array.isArray(value)) {
        value.forEach((item, i) => assertNoRawCoordinates(item, `${path}[${i}]`));
        return;
    }
    if (value !== null && typeof value === "object") {
        for (const key of Reflect.ownKeys(value)) {
            if (typeof key === "string" && FORBIDDEN_COORD_KEYS.has(key.toLowerCase())) {
                throw new PlanValidationError(
                    "private_coordinates_forbidden",
                    `Private coordinate field '${path}${key}' must not appear in serialized plan state.`,
                );
            }
            assertNoRawCoordinates(value[key], `${path}${String(key)}.`);
        }
    }
}

/** Assert that exact session coordinates do not appear in serialized text. */
export function assertNoCoordinateLeak(serializedText, coordinatePairs = []) {
    if (typeof serializedText !== "string") return;
    for (const pair of coordinatePairs) {
        if (!validCoordinates(pair)) continue;
        for (const value of pair) {
            const full = String(value);
            const fixed4 = value.toFixed(4);
            const fixed3 = value.toFixed(3);
            for (const token of new Set([full, fixed4, fixed3])) {
                // Only check tokens with fractional precision to avoid matching small integers like 47.
                if (token.includes(".") && token.split(".")[1].length >= 3 && serializedText.includes(token)) {
                    throw new PlanValidationError(
                        "private_coordinates_leaked",
                        "Exact session coordinate leaked into serialized output.",
                    );
                }
            }
        }
    }
}

function buildCandidateSiteIds(originRef, mapPinRef) {
    const ids = [];
    if (originRef.kind === "public-site") {
        ids.push(originRef.id);
    }
    if (mapPinRef !== null) {
        if (!ids.includes(mapPinRef.ref_id)) ids.push(mapPinRef.ref_id);
    }
    if (ids.length === 0) {
        ids.push(originRef.id);
    }
    return ids;
}

/**
 * Create a baseline avalon-observing-plan/v1 input with explicit unavailable
 * evidence so no fixture or pinned replay is ever substituted silently.
 */
export function defaultObservingPlanInput({
    planId = "avalon-session-plan-01",
    cutoffUtc = DEFAULT_REPLAY_CUTOFF_UTC,
    interval = DEFAULT_REPLAY_INTERVAL,
    v4Settings = defaultV4Settings(),
} = {}) {
    const settings = validateV4Settings(v4Settings);
    const originRef = {
        kind: "public-site",
        id: "st-johns",
        label: "St. John’s",
        private_coordinates_redacted: true,
    };
    const mapPinRef = {
        kind: "public-site",
        ref_id: "whitbourne",
    };
    return {
        schema_version: PLAN_SCHEMA_VERSION,
        plan_id: planId,
        plan_kind: "tonight",
        replay_ref: null,
        event: {
            event_id: "unassigned-session-target",
            event_class: "custom",
            target_id: "unassigned",
            evidence_kind: "unknown",
            provider: {
                source_id: "unassigned",
                edition: null,
                release_utc: null,
                receipt_utc: null,
                expires_utc: null,
                content_sha256: null,
            },
        },
        observer: {
            origin_ref: originRef,
            candidate_site_ids: buildCandidateSiteIds(originRef, mapPinRef),
            map_pin_ref: mapPinRef,
            display_timezone: DISPLAY_TIMEZONE,
        },
        observing_mode: {
            method: "visual",
            timing_mode: settings.timing.mode,
            minimum_continuous_seconds: settings.timing.minimumContinuousSeconds,
            scheduled_exposure_seconds: settings.timing.mode === "scheduled"
                ? settings.timing.minimumContinuousSeconds
                : null,
            band: null,
            path_models: [...settings.assumptions.pathModels],
        },
        interval: {
            start_utc: interval.start_utc,
            end_utc: interval.end_utc,
            display_timezone: DISPLAY_TIMEZONE,
        },
        decision_cutoff: {
            cutoff_utc: cutoffUtc,
        },
        constraints: {
            setup_minutes: 15,
            pack_up_minutes: 10,
            cooldown_minutes: 0,
            max_outbound_drive_seconds: settings.timing.maxOutboundDriveSeconds,
            preferred_round_trip_drive_hours: settings.preferences.preferredDriveHours,
            return_deadline_utc: null,
            darkness_preference: "astronomical",
            min_horizon_clearance_deg: 15,
            switch_hurdle: settings.preferences.switchHurdle,
            prices: settings.preferences.prices === null ? null : deepClone(settings.preferences.prices),
            legacy_sensitivity: {
                strictness: settings.preferences.legacySensitivity.strictness,
                goal_minutes: settings.preferences.legacySensitivity.goalMinutes,
                delay_weight: settings.preferences.legacySensitivity.delayWeight,
            },
        },
    };
}

function toRawPlanInput(plan) {
    return {
        schema_version: plan.schema_version,
        plan_id: plan.plan_id,
        plan_kind: plan.plan_kind,
        replay_ref: plan.replay_ref,
        event: deepClone(plan.event),
        observer: deepClone(plan.observer),
        observing_mode: deepClone(plan.observing_mode),
        interval: {
            start_utc: plan.interval.start_utc,
            end_utc: plan.interval.end_utc,
            display_timezone: plan.interval.display_timezone,
        },
        decision_cutoff: {
            cutoff_utc: plan.decision_cutoff.cutoff_utc,
            ...(plan.decision_cutoff.as_of_utc !== null && plan.decision_cutoff.as_of_utc !== undefined
                ? {as_of_utc: plan.decision_cutoff.as_of_utc}
                : {}),
        },
        constraints: deepClone(plan.constraints),
    };
}

function normalizeRoleSelection(selection, role, nextSeq) {
    if (!selection || typeof selection !== "object") {
        throw new PlanValidationError("invalid_selection", `Cannot assign missing ${role} selection.`);
    }
    const kind = selection.origin ?? selection.kind;
    if (kind === "preset" || kind === "public-site") {
        const siteId = toPlanSiteId(selection.presetId ?? selection.id ?? selection.siteId);
        if (!siteId) {
            throw new PlanValidationError(
                "unknown_public_site",
                `Unknown public site '${String(selection.presetId ?? selection.id ?? "")}'.`,
            );
        }
        const preset = PRESET_BY_SITE_ID.get(siteId);
        const sessionRecord = validCoordinates(selection.coordinates)
            ? Object.freeze({
                kind: "public-site",
                siteId,
                label: preset.label,
                coordinates: Object.freeze([...selection.coordinates]),
                accuracyM: null,
                fixTimeUtc: null,
            })
            : null;
        if (role === "origin") {
            return {
                ref: {
                    kind: "public-site",
                    id: preset.siteId,
                    label: preset.label,
                    private_coordinates_redacted: true,
                },
                sessionRecord,
            };
        }
        return {
            ref: {
                kind: "public-site",
                ref_id: preset.siteId,
            },
            sessionRecord,
        };
    }

    if (kind === "map" || kind === "device" || kind === "session-alias" || kind === "session-pin") {
        if (!validCoordinates(selection.coordinates)) {
            throw new PlanValidationError(
                "invalid_coordinates",
                `Session ${role} selection requires finite WGS84 [lon, lat] coordinates in memory.`,
            );
        }
        const accuracyM = Number.isFinite(selection.accuracyM) && selection.accuracyM >= 0
            ? selection.accuracyM
            : null;
        const fixTimeUtc = requireIsoIfPresent(selection.fixTimeUtc, `${role}.fixTimeUtc`);
        const isDevice = kind === "device";
        const label = isDevice
            ? (role === "origin" ? "Device origin (session only)" : "Device site (session only)")
            : (role === "origin" ? "Custom map origin (session only)" : "Custom map site (session only)");
        const seqId = nextSeq();
        const sessionRecord = Object.freeze({
            kind: isDevice ? "device" : "map",
            siteId: seqId,
            label,
            coordinates: Object.freeze([...selection.coordinates]),
            accuracyM,
            fixTimeUtc,
        });
        if (role === "origin") {
            return {
                ref: {
                    kind: "session-alias",
                    id: seqId,
                    label,
                    private_coordinates_redacted: true,
                },
                sessionRecord,
            };
        }
        return {
            ref: {
                kind: "session-pin",
                ref_id: seqId,
            },
            sessionRecord,
        };
    }

    throw new PlanValidationError("invalid_selection_kind", `Unsupported ${role} selection kind '${String(kind)}'.`);
}

function summarizeViewStates(plan) {
    const views = plan.evidence_state.views;
    const out = {};
    for (const view of VIEW_NAMES) {
        out[view] = deepClone(views[view]);
    }
    return out;
}

/**
 * Create the session-only plan binding controller wrapping createObservingPlanStore().
 */
export function createPlanBindingController({
    store = null,
    initialPlan = null,
    receipts = null,
    nowUtc = DEFAULT_REPLAY_CUTOFF_UTC,
    eventTarget = null,
    onInvalidate = null,
} = {}) {
    const planStore = store ?? createObservingPlanStore();
    // Exact coordinates live strictly in this private closure (never persisted or serialized).
    const sessionCoords = {origin: null, destination: null};
    const counters = {origin: 0, destination: 0};
    let currentReceipts = receipts ? deepClone(receipts) : null;
    let currentNowUtc = nowUtc ?? null;
    let gpsStatus = Object.freeze({
        state: "idle",
        reason: GPS_MESSAGES.idle,
        timestampUtc: null,
        accuracyM: null,
        fixTimeUtc: null,
    });
    const listeners = new Set();

    function seedInitialPlan() {
        const existing = planStore.current();
        if (existing !== null) {
            if (existing.decision_cutoff?.as_of_utc !== null && existing.decision_cutoff?.as_of_utc !== undefined) {
                currentNowUtc = existing.decision_cutoff.as_of_utc;
            }
            if (typeof planStore.currentReceipts === "function") {
                const storeReceipts = planStore.currentReceipts();
                if (storeReceipts !== null) {
                    currentReceipts = deepClone(storeReceipts);
                }
            }
            return;
        }
        const seed = initialPlan ?? defaultObservingPlanInput({cutoffUtc: currentNowUtc ?? DEFAULT_REPLAY_CUTOFF_UTC});
        planStore.update(seed, {receipts: currentReceipts, nowUtc: currentNowUtc});
    }
    seedInitialPlan();

    function emit(changedFields = [], invalidatedViews = []) {
        const plan = planStore.current();
        const detail = {
            plan,
            revision: plan.revision,
            changedFields: [...changedFields],
            invalidatedViews: [...invalidatedViews],
            viewStates: summarizeViewStates(plan),
            gpsStatus,
        };
        for (const listener of [...listeners]) {
            listener(deepClone(detail));
        }
        if (typeof onInvalidate === "function" && invalidatedViews.length > 0) {
            onInvalidate(deepClone(detail));
        }
        if (eventTarget && typeof eventTarget.dispatchEvent === "function" && typeof CustomEvent === "function") {
            eventTarget.dispatchEvent(new CustomEvent("avalon:planchange", {detail: deepClone(detail)}));
        }
    }

    // Mirror external store updates (e.g. from M6.1.2 plan_entry.mjs) into binding listeners.
    let suppressExternalNotify = false;
    const unsubscribeStore = planStore.subscribe((plan, changed) => {
        if (suppressExternalNotify) return;
        if (plan?.decision_cutoff?.as_of_utc !== null && plan?.decision_cutoff?.as_of_utc !== undefined) {
            currentNowUtc = plan.decision_cutoff.as_of_utc;
        }
        if (typeof planStore.currentReceipts === "function") {
            const storeReceipts = planStore.currentReceipts();
            currentReceipts = storeReceipts === null ? null : deepClone(storeReceipts);
        }
        const invalidated = changed.length > 0 ? [...VIEW_NAMES] : [];
        emit(changed, invalidated);
    });

    function commit(rawNext, {nextReceipts = currentReceipts, nextNowUtc = currentNowUtc} = {}) {
        // Guard against any accidental raw coordinate entering the plan before commit.
        assertNoRawCoordinates(rawNext);
        const before = planStore.current();
        // Validate completely before updating store or mutating session state.
        const candidate = buildObservingPlan(rawNext, {
            receipts: nextReceipts,
            nowUtc: nextNowUtc,
            previousPlan: before,
        });
        assertNoRawCoordinates(candidate);
        assertNoCoordinateLeak(
            JSON.stringify(candidate),
            [sessionCoords.origin?.coordinates, sessionCoords.destination?.coordinates],
        );

        suppressExternalNotify = true;
        let committed;
        try {
            committed = planStore.update(rawNext, {receipts: nextReceipts, nowUtc: nextNowUtc});
        } finally {
            suppressExternalNotify = false;
        }
        currentReceipts = nextReceipts ? deepClone(nextReceipts) : null;
        currentNowUtc = nextNowUtc ?? null;
        const changed = before && before.revision !== committed.revision
            ? committed.evidence_state.views.trip.changed_fields
            : [];
        const invalidated = changed.length > 0 ? [...VIEW_NAMES] : [];
        emit(changed, invalidated);
        return committed;
    }

    function getPlan() {
        const plan = planStore.current();
        assertNoRawCoordinates(plan);
        return plan;
    }

    function getRevision() {
        return planStore.current().revision;
    }

    function serializePlanJson() {
        const plan = getPlan();
        const text = JSON.stringify(plan);
        assertNoRawCoordinates(plan);
        assertNoCoordinateLeak(text, [sessionCoords.origin?.coordinates, sessionCoords.destination?.coordinates]);
        return text;
    }

    function summarizeSlot(role, plan) {
        const record = sessionCoords[role];
        if (role === "origin") {
            const ref = plan.observer.origin_ref;
            return Object.freeze({
                kind: ref.kind,
                id: ref.id,
                label: ref.label,
                hasSessionCoordinates: record !== null,
                accuracyM: record?.accuracyM ?? null,
                fixTimeUtc: record?.fixTimeUtc ?? null,
            });
        }
        const pin = plan.observer.map_pin_ref;
        if (!pin) {
            return Object.freeze({
                kind: null,
                id: null,
                label: "Unset",
                hasSessionCoordinates: false,
                accuracyM: null,
                fixTimeUtc: null,
            });
        }
        const preset = PRESET_BY_SITE_ID.get(pin.ref_id);
        return Object.freeze({
            kind: pin.kind,
            id: pin.ref_id,
            label: preset ? preset.label : (record?.label ?? "Session observing site"),
            hasSessionCoordinates: record !== null,
            accuracyM: record?.accuracyM ?? null,
            fixTimeUtc: record?.fixTimeUtc ?? null,
        });
    }

    function getSessionState() {
        const plan = planStore.current();
        return Object.freeze({
            origin: summarizeSlot("origin", plan),
            destination: summarizeSlot("destination", plan),
            gpsStatus,
            revision: plan.revision,
            evidenceStatus: plan.evidence_state.status,
            probabilityClaimStatus: plan.evidence_state.probability_claim_status,
            viewStates: summarizeViewStates(plan),
        });
    }

    /**
     * Explicit in-memory-only accessor for local map/routing UI.
     * Callers MUST NOT persist, log, or send these coordinates in shared plan JSON or URLs.
     */
    function getSessionCoordinates(role) {
        if (role !== "origin" && role !== "destination") {
            throw new PlanValidationError("invalid_role", "Role must be 'origin' or 'destination'.");
        }
        const rec = sessionCoords[role];
        return rec ? Object.freeze([...rec.coordinates]) : null;
    }

    function recordGpsStatus({state, reason = null, timestampUtc = null, accuracyM = null, fixTimeUtc = null} = {}) {
        if (!GPS_STATUSES.includes(state)) {
            throw new PlanValidationError("invalid_gps_status", `Unknown GPS status '${String(state)}'.`);
        }
        const safeTimestamp = requireIsoIfPresent(timestampUtc, "gps.timestampUtc");
        const safeFixTime = state === "ready" ? requireIsoIfPresent(fixTimeUtc, "gps.fixTimeUtc") : null;
        const safeAccuracy = state === "ready" && Number.isFinite(accuracyM) && accuracyM >= 0 ? accuracyM : null;
        gpsStatus = Object.freeze({
            state,
            reason: requireCleanLabel(reason, GPS_MESSAGES[state]),
            timestampUtc: safeTimestamp,
            accuracyM: safeAccuracy,
            fixTimeUtc: safeFixTime,
        });
        emit([], []);
        return gpsStatus;
    }

    function assignOrigin(selection) {
        const prev = planStore.current();
        const nextOriginSeq = () => `session-origin-${counters.origin + 1}`;
        const {ref, sessionRecord} = normalizeRoleSelection(selection, "origin", nextOriginSeq);
        const raw = toRawPlanInput(prev);
        raw.observer.origin_ref = ref;
        raw.observer.candidate_site_ids = buildCandidateSiteIds(ref, raw.observer.map_pin_ref);

        const prevOriginCoords = sessionCoords.origin;
        const prevCounter = counters.origin;
        // Stage session coords before commit leak check, roll back if validation fails.
        if (ref.kind === "session-alias") counters.origin += 1;
        sessionCoords.origin = sessionRecord;
        try {
            return commit(raw);
        } catch (err) {
            sessionCoords.origin = prevOriginCoords;
            counters.origin = prevCounter;
            throw err;
        }
    }

    function assignObservingSite(selection) {
        const prev = planStore.current();
        const nextSiteSeq = () => `session-site-${counters.destination + 1}`;
        const {ref, sessionRecord} = normalizeRoleSelection(selection, "destination", nextSiteSeq);
        const raw = toRawPlanInput(prev);
        // Preserve origin_ref untouched when destination changes.
        raw.observer.map_pin_ref = ref;
        raw.observer.candidate_site_ids = buildCandidateSiteIds(raw.observer.origin_ref, ref);

        const prevDestCoords = sessionCoords.destination;
        const prevCounter = counters.destination;
        if (ref.kind === "session-pin") counters.destination += 1;
        sessionCoords.destination = sessionRecord;
        try {
            return commit(raw);
        } catch (err) {
            sessionCoords.destination = prevDestCoords;
            counters.destination = prevCounter;
            throw err;
        }
    }

    function clearOrigin() {
        const prev = planStore.current();
        const raw = toRawPlanInput(prev);
        const unsetOrigin = {
            kind: "session-alias",
            id: "session-origin-unset",
            label: "Origin unset",
            private_coordinates_redacted: true,
        };
        raw.observer.origin_ref = unsetOrigin;
        raw.observer.candidate_site_ids = buildCandidateSiteIds(unsetOrigin, raw.observer.map_pin_ref);
        const prevCoords = sessionCoords.origin;
        sessionCoords.origin = null;
        try {
            return commit(raw);
        } catch (err) {
            sessionCoords.origin = prevCoords;
            throw err;
        }
    }

    function clearObservingSite() {
        const prev = planStore.current();
        const raw = toRawPlanInput(prev);
        raw.observer.map_pin_ref = null;
        raw.observer.candidate_site_ids = buildCandidateSiteIds(raw.observer.origin_ref, null);
        const prevCoords = sessionCoords.destination;
        sessionCoords.destination = null;
        try {
            return commit(raw);
        } catch (err) {
            sessionCoords.destination = prevCoords;
            throw err;
        }
    }

    function updatePreferences(patch = {}) {
        if (!patch || typeof patch !== "object" || Array.isArray(patch)) {
            throw new PlanValidationError("invalid_type", "Preferences update must be an object.");
        }
        assertNoRawCoordinates(patch, "preferences.");
        const prev = planStore.current();
        const raw = toRawPlanInput(prev);

        if (Object.hasOwn(patch, "setup_minutes")) {
            raw.constraints.setup_minutes = requireFiniteNonNegative(patch.setup_minutes, "setup_minutes");
        }
        if (Object.hasOwn(patch, "pack_up_minutes")) {
            raw.constraints.pack_up_minutes = requireFiniteNonNegative(patch.pack_up_minutes, "pack_up_minutes");
        }
        if (Object.hasOwn(patch, "cooldown_minutes")) {
            raw.constraints.cooldown_minutes = requireFiniteNonNegative(patch.cooldown_minutes, "cooldown_minutes");
        }
        if (Object.hasOwn(patch, "max_outbound_drive_seconds")) {
            raw.constraints.max_outbound_drive_seconds = requireFiniteNonNegative(
                patch.max_outbound_drive_seconds,
                "max_outbound_drive_seconds",
            );
        }
        if (Object.hasOwn(patch, "preferred_round_trip_drive_hours")) {
            raw.constraints.preferred_round_trip_drive_hours = requireFiniteNonNegative(
                patch.preferred_round_trip_drive_hours,
                "preferred_round_trip_drive_hours",
            );
        }
        if (Object.hasOwn(patch, "return_deadline")) {
            raw.constraints.return_deadline_utc = requireIsoIfPresent(patch.return_deadline, "return_deadline");
        } else if (Object.hasOwn(patch, "return_deadline_utc")) {
            raw.constraints.return_deadline_utc = requireIsoIfPresent(
                patch.return_deadline_utc,
                "return_deadline_utc",
            );
        }
        if (Object.hasOwn(patch, "darkness_preference")) {
            if (!DARKNESS_PREFERENCES.includes(patch.darkness_preference)) {
                throw new PlanValidationError(
                    "invalid_enum",
                    `darkness_preference must be one of: ${DARKNESS_PREFERENCES.join(", ")}.`,
                );
            }
            raw.constraints.darkness_preference = patch.darkness_preference;
        }
        if (Object.hasOwn(patch, "min_horizon_clearance_deg")) {
            const deg = requireFiniteNonNegative(patch.min_horizon_clearance_deg, "min_horizon_clearance_deg");
            if (deg > 90) {
                throw new PlanValidationError("invalid_range", "min_horizon_clearance_deg must be <= 90.");
            }
            raw.constraints.min_horizon_clearance_deg = deg;
        }
        if (Object.hasOwn(patch, "switch_hurdle")) {
            raw.constraints.switch_hurdle = requireFiniteNonNegative(patch.switch_hurdle, "switch_hurdle");
        }
        if (Object.hasOwn(patch, "prices")) {
            raw.constraints.prices = patch.prices === null ? null : deepClone(patch.prices);
        }
        if (Object.hasOwn(patch, "legacy_sensitivity")) {
            raw.constraints.legacy_sensitivity = deepClone(patch.legacy_sensitivity);
        }

        if (Object.hasOwn(patch, "method")) {
            if (!OBSERVING_METHODS.includes(patch.method)) {
                throw new PlanValidationError(
                    "invalid_enum",
                    `observing_mode.method must be one of: ${OBSERVING_METHODS.join(", ")}.`,
                );
            }
            raw.observing_mode.method = patch.method;
        }
        if (Object.hasOwn(patch, "timing_mode")) {
            if (!TIMING_MODES.includes(patch.timing_mode)) {
                throw new PlanValidationError(
                    "invalid_enum",
                    `observing_mode.timing_mode must be one of: ${TIMING_MODES.join(", ")}.`,
                );
            }
            raw.observing_mode.timing_mode = patch.timing_mode;
            if (patch.timing_mode === "continuous") {
                raw.observing_mode.scheduled_exposure_seconds = null;
            } else if (raw.observing_mode.scheduled_exposure_seconds === null &&
                    !Object.hasOwn(patch, "scheduled_exposure_seconds")) {
                raw.observing_mode.scheduled_exposure_seconds = raw.observing_mode.minimum_continuous_seconds;
            }
        }
        if (Object.hasOwn(patch, "minimum_continuous_seconds")) {
            raw.observing_mode.minimum_continuous_seconds = requireFinitePositive(
                patch.minimum_continuous_seconds,
                "minimum_continuous_seconds",
            );
        }
        if (Object.hasOwn(patch, "scheduled_exposure_seconds")) {
            raw.observing_mode.scheduled_exposure_seconds = patch.scheduled_exposure_seconds === null
                ? null
                : requireFinitePositive(patch.scheduled_exposure_seconds, "scheduled_exposure_seconds");
        }
        if (Object.hasOwn(patch, "band")) {
            raw.observing_mode.band = patch.band === null || patch.band === "" ? null : String(patch.band);
        }
        if (Object.hasOwn(patch, "path_models")) {
            if (!Array.isArray(patch.path_models) || patch.path_models.length === 0 ||
                    patch.path_models.some(m => !PATH_MODELS.includes(m))) {
                throw new PlanValidationError(
                    "invalid_path_models",
                    `path_models must be a non-empty subset of: ${PATH_MODELS.join(", ")}.`,
                );
            }
            raw.observing_mode.path_models = [...patch.path_models];
        }

        return commit(raw);
    }

    function applyV4Settings(rawSettings) {
        const validated = validateV4Settings(rawSettings);
        const prev = planStore.current();
        const raw = toRawPlanInput(prev);
        raw.observing_mode.timing_mode = validated.timing.mode;
        raw.observing_mode.minimum_continuous_seconds = validated.timing.minimumContinuousSeconds;
        raw.observing_mode.scheduled_exposure_seconds = validated.timing.mode === "scheduled"
            ? (prev.observing_mode.scheduled_exposure_seconds ?? validated.timing.minimumContinuousSeconds)
            : null;
        raw.observing_mode.path_models = [...validated.assumptions.pathModels];

        raw.constraints.max_outbound_drive_seconds = validated.timing.maxOutboundDriveSeconds;
        raw.constraints.preferred_round_trip_drive_hours = validated.preferences.preferredDriveHours;
        raw.constraints.switch_hurdle = validated.preferences.switchHurdle;
        raw.constraints.prices = validated.preferences.prices === null
            ? null
            : deepClone(validated.preferences.prices);
        raw.constraints.legacy_sensitivity = {
            strictness: validated.preferences.legacySensitivity.strictness,
            goal_minutes: validated.preferences.legacySensitivity.goalMinutes,
            delay_weight: validated.preferences.legacySensitivity.delayWeight,
        };
        return commit(raw);
    }

    function exportV4Settings() {
        return toV4Settings(planStore.current());
    }

    function updateEventAndInterval({
        event = undefined,
        interval = undefined,
        decisionCutoffUtc = undefined,
        planKind = undefined,
        replayRef = undefined,
        nextReceipts = currentReceipts,
        nextNowUtc = currentNowUtc,
    } = {}) {
        const prev = planStore.current();
        const raw = toRawPlanInput(prev);
        if (event !== undefined) raw.event = deepClone(event);
        if (interval !== undefined) raw.interval = deepClone(interval);
        if (decisionCutoffUtc !== undefined) raw.decision_cutoff = {cutoff_utc: decisionCutoffUtc};
        if (planKind !== undefined) raw.plan_kind = planKind;
        if (replayRef !== undefined) raw.replay_ref = deepClone(replayRef);
        return commit(raw, {nextReceipts, nextNowUtc});
    }

    function recordViewScore(view, {
        revision,
        decisionId,
        payload = null,
        probabilityClaimStatus = "uncalibrated-withheld",
    } = {}) {
        if (!PROBABILITY_CLAIM_STATUSES.includes(probabilityClaimStatus)) {
            throw new PlanValidationError(
                "uncalibrated_probability_forbidden",
                `Probability claim status '${String(probabilityClaimStatus)}' is not permitted (ADR 0002).`,
            );
        }
        return planStore.bindDecision(view, {revision, decisionId, payload});
    }

    function getViewScore(view) {
        return planStore.getViewDecision(view);
    }

    function getViewStates() {
        return summarizeViewStates(planStore.current());
    }

    function subscribe(listener) {
        if (typeof listener !== "function") throw new TypeError("Expected a plan binding listener function.");
        listeners.add(listener);
        return () => listeners.delete(listener);
    }

    function destroy() {
        unsubscribeStore();
        listeners.clear();
    }

    return Object.freeze({
        store: planStore,
        getPlan,
        getRevision,
        getSessionState,
        getSessionCoordinates,
        serializePlanJson,
        recordGpsStatus,
        assignOrigin,
        assignObservingSite,
        assignDestination: assignObservingSite,
        clearOrigin,
        clearObservingSite,
        updatePreferences,
        applyV4Settings,
        exportV4Settings,
        updateEventAndInterval,
        recordViewScore,
        getViewScore,
        getViewStates,
        subscribe,
        destroy,
    });
}

function el(doc, tag, text, attrs = {}) {
    const node = doc.createElement(tag);
    if (text !== undefined) node.textContent = text;
    for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    }
    return node;
}

function describeSelection(selection) {
    if (!selection) return "No point selected";
    if (selection.origin === "preset") {
        const preset = PRESET_BY_ID.get(selection.presetId);
        return preset ? preset.label : requireCleanLabel(selection.label, "Public town");
    }
    if (selection.origin === "device") return "Device location (session memory only)";
    if (selection.origin === "map") return "Custom map point (session memory only)";
    return "Selected point";
}

function formatDeadlineDisplay(utcIso) {
    if (!utcIso) return "";
    const local = toStJohnsDisplay(utcIso);
    return local.iso;
}

function formatShortTime(utcIso) {
    if (!utcIso) return "";
    const ms = Date.parse(utcIso);
    if (!Number.isFinite(ms)) return utcIso;
    return localFormatter.format(new Date(ms));
}

/**
 * Mount the Plan Binding panel into the Trip view.
 * Never persists coordinates or plan snapshots to localStorage/sessionStorage/URLs.
 */
export function mountPlanBinding(container, {
    controller,
    getSelection = () => null,
    doc = container.ownerDocument,
} = {}) {
    if (!controller) throw new TypeError("mountPlanBinding requires a controller.");

    const root = el(doc, "section", undefined, {
        class: "plan-binding",
        "aria-labelledby": "plan-binding-title",
    });
    const head = el(doc, "div", undefined, {class: "plan-binding-head"});
    const title = el(doc, "h3", "Session plan binding", {id: "plan-binding-title"});
    const revBadge = el(doc, "span", "", {class: "plan-binding-rev", "data-plan-revision": ""});
    head.append(title, revBadge);
    root.append(head);

    const statusLine = el(doc, "p", "", {class: "plan-binding-status", role: "status", "data-plan-evidence": ""});
    const gpsLine = el(doc, "p", "", {class: "plan-binding-gps", role: "status", "data-gps-status": ""});
    root.append(statusLine, gpsLine);

    // Explicit Origin & Observing Site assignment controls.
    const pointBox = el(doc, "div", undefined, {class: "plan-binding-points"});
    const selectedLine = el(doc, "p", "", {class: "plan-binding-selected", "data-selected-point": ""});
    const originLine = el(doc, "p", "", {"data-bound-origin": ""});
    const siteLine = el(doc, "p", "", {"data-bound-site": ""});
    const actions = el(doc, "div", undefined, {class: "plan-binding-actions"});
    const btnSetOrigin = el(doc, "button", "Use selected point as origin", {
        type: "button",
        "data-action": "assign-origin",
    });
    const btnSetSite = el(doc, "button", "Use selected point as observing site", {
        type: "button",
        "data-action": "assign-site",
    });
    const btnClearOrigin = el(doc, "button", "Clear origin", {
        type: "button",
        "data-action": "clear-origin",
    });
    const btnClearSite = el(doc, "button", "Clear site", {
        type: "button",
        "data-action": "clear-site",
    });
    actions.append(btnSetOrigin, btnSetSite, btnClearOrigin, btnClearSite);
    pointBox.append(selectedLine, originLine, siteLine, actions);
    root.append(pointBox);

    // Cross-view invalidation status strip.
    const viewStrip = el(doc, "ul", undefined, {
        class: "plan-binding-views",
        "aria-label": "View decision freshness",
    });
    const viewItems = {};
    for (const view of VIEW_NAMES) {
        const li = el(doc, "li", "", {"data-view-status": view});
        viewItems[view] = li;
        viewStrip.append(li);
    }
    root.append(viewStrip);

    // Trip preferences & observing mode form.
    const form = el(doc, "form", undefined, {
        class: "plan-binding-form",
        "aria-label": "Trip constraints and observing mode",
    });

    function field(labelText, control) {
        const lbl = el(doc, "label");
        lbl.append(el(doc, "span", labelText), control);
        form.append(lbl);
        return control;
    }

    const methodSel = el(doc, "select", undefined, {name: "method"});
    for (const m of OBSERVING_METHODS) {
        const opt = el(doc, "option", m[0].toUpperCase() + m.slice(1), {value: m});
        methodSel.append(opt);
    }
    field("Observing mode", methodSel);

    const timingSel = el(doc, "select", undefined, {name: "timing_mode"});
    for (const t of TIMING_MODES) {
        timingSel.append(el(doc, "option", t === "continuous" ? "Continuous" : "Scheduled", {value: t}));
    }
    field("Timing mode", timingSel);

    const setupInput = el(doc, "input", undefined, {
        type: "number", name: "setup_minutes", min: "0", step: "any", required: "true",
    });
    field("Setup minutes", setupInput);

    const outboundMinInput = el(doc, "input", undefined, {
        type: "number", name: "max_outbound_drive_minutes", min: "0", step: "any", required: "true",
    });
    field("Max outbound drive (min)", outboundMinInput);

    const roundTripHrInput = el(doc, "input", undefined, {
        type: "number", name: "preferred_round_trip_drive_hours", min: "0", step: "any", required: "true",
    });
    field("Preferred round-trip cap (h)", roundTripHrInput);

    const deadlineInput = el(doc, "input", undefined, {
        type: "text",
        name: "return_deadline",
        placeholder: "2026-12-24T01:00:00-03:30",
        spellcheck: "false",
    });
    field("Return deadline (RFC 3339 / St. John’s)", deadlineInput);

    const darknessSel = el(doc, "select", undefined, {name: "darkness_preference"});
    for (const d of DARKNESS_PREFERENCES) {
        darknessSel.append(el(doc, "option", d[0].toUpperCase() + d.slice(1), {value: d}));
    }
    field("Darkness preference", darknessSel);

    const submitBtn = el(doc, "button", "Apply trip preferences", {type: "submit"});
    const formFeedback = el(doc, "p", "", {class: "plan-binding-feedback", role: "status"});
    const formError = el(doc, "p", "", {class: "plan-binding-error", role: "alert"});
    form.append(submitBtn, formFeedback, formError);
    root.append(form);

    const note = el(doc, "p",
        "Exact GPS and custom map coordinates stay in memory for this session only. " +
        "Changing origin, site, or preferences invalidates prior Map, Compare, and Trip scores. " +
        "Uncalibrated trip-success probabilities are withheld (ADR 0002).",
        {class: "plan-binding-note"},
    );
    root.append(note);

    let formDirty = false;

    function syncFormFromPlan(plan) {
        methodSel.value = plan.observing_mode.method;
        timingSel.value = plan.observing_mode.timing_mode;
        setupInput.value = String(plan.constraints.setup_minutes);
        outboundMinInput.value = String(plan.constraints.max_outbound_drive_seconds / 60);
        roundTripHrInput.value = String(plan.constraints.preferred_round_trip_drive_hours);
        deadlineInput.value = plan.constraints.return_deadline_utc
            ? formatDeadlineDisplay(plan.constraints.return_deadline_utc)
            : "";
        darknessSel.value = plan.constraints.darkness_preference;
    }

    function render() {
        const plan = controller.getPlan();
        const state = controller.getSessionState();
        const sel = getSelection();

        revBadge.textContent = `rev ${plan.revision.slice(0, 10)}`;
        revBadge.setAttribute("title", `Plan revision ${plan.revision}`);

        const evLabel = plan.evidence_state.status;
        const claimLabel = plan.evidence_state.probability_claim_status;
        statusLine.textContent = `Evidence: ${evLabel} · Silent fallback: off · Probability claims: ${claimLabel}.`;
        statusLine.dataset.evidenceStatus = evLabel;

        const gpsSuffix = state.gpsStatus.state === "ready" && state.gpsStatus.fixTimeUtc
            ? ` (fix ${formatShortTime(state.gpsStatus.fixTimeUtc)})`
            : "";
        gpsLine.textContent = `GPS: ${state.gpsStatus.state} · ${state.gpsStatus.reason}${gpsSuffix}`;
        gpsLine.dataset.gpsState = state.gpsStatus.state;

        selectedLine.textContent = `Selected on map: ${describeSelection(sel)}`;
        originLine.textContent = `Origin: ${state.origin.label} (${state.origin.kind === "public-site" ? "public site" : "session alias"})`;
        siteLine.textContent = `Observing site: ${state.destination.label}` +
            (state.destination.kind ? ` (${state.destination.kind === "public-site" ? "public site" : "session pin"})` : "");

        btnSetOrigin.disabled = !sel;
        btnSetSite.disabled = !sel;
        btnClearOrigin.disabled = state.origin.id === "session-origin-unset";
        btnClearSite.disabled = state.destination.kind === null;

        for (const view of VIEW_NAMES) {
            const vs = state.viewStates[view];
            const item = viewItems[view];
            item.dataset.state = vs.status;
            const detail = vs.status === "invalidated"
                ? `cleared (${vs.changed_fields.join(", ") || "plan changed"})`
                : vs.status === "unavailable"
                    ? `unavailable (${vs.invalidated_reason ?? "missing evidence"})`
                    : (vs.decision_id ? `bound ${vs.decision_id}` : "ready");
            item.textContent = `${VIEW_LABELS[view]}: ${detail}`;
        }

        if (!formDirty) syncFormFromPlan(plan);
    }

    btnSetOrigin.addEventListener("click", () => {
        formError.textContent = "";
        try {
            controller.assignOrigin(getSelection());
            formFeedback.textContent = "Origin updated. Prior Map, Compare, and Trip scores cleared.";
        } catch (err) {
            formError.textContent = err.message;
        }
    });

    btnSetSite.addEventListener("click", () => {
        formError.textContent = "";
        try {
            controller.assignObservingSite(getSelection());
            formFeedback.textContent = "Observing site updated (origin preserved). Prior scores cleared.";
        } catch (err) {
            formError.textContent = err.message;
        }
    });

    btnClearOrigin.addEventListener("click", () => {
        formError.textContent = "";
        try {
            controller.clearOrigin();
            formFeedback.textContent = "Origin cleared. Prior scores invalidated.";
        } catch (err) {
            formError.textContent = err.message;
        }
    });

    btnClearSite.addEventListener("click", () => {
        formError.textContent = "";
        try {
            controller.clearObservingSite();
            formFeedback.textContent = "Observing site cleared. Prior scores invalidated.";
        } catch (err) {
            formError.textContent = err.message;
        }
    });

    form.addEventListener("input", () => { formDirty = true; });
    form.addEventListener("change", () => { formDirty = true; });
    form.addEventListener("submit", event => {
        event.preventDefault();
        formError.textContent = "";
        formFeedback.textContent = "";
        try {
            const parseNumInput = (input, label) => {
                const raw = String(input.value ?? "").trim();
                if (!raw) throw new PlanValidationError("invalid_number", `'${label}' is required.`);
                const parsed = Number(raw);
                if (!Number.isFinite(parsed)) throw new PlanValidationError("invalid_number", `'${label}' must be finite.`);
                return parsed;
            };
            const outboundMin = parseNumInput(outboundMinInput, "max_outbound_drive_minutes");
            const patch = {
                method: methodSel.value,
                timing_mode: timingSel.value,
                setup_minutes: parseNumInput(setupInput, "setup_minutes"),
                max_outbound_drive_seconds: outboundMin * 60,
                preferred_round_trip_drive_hours: parseNumInput(roundTripHrInput, "preferred_round_trip_drive_hours"),
                return_deadline: deadlineInput.value.trim() || null,
                darkness_preference: darknessSel.value,
            };
            controller.updatePreferences(patch);
            formDirty = false;
            formFeedback.textContent = "Preferences applied. Prior Map, Compare, and Trip scores cleared.";
        } catch (err) {
            formError.textContent = err.message;
        }
    });

    const onSelectionChange = () => render();
    const onLocationStatus = event => {
        const detail = event?.detail;
        if (!detail || !GPS_STATUSES.includes(detail.state)) return;
        try {
            controller.recordGpsStatus(detail);
        } catch {
            // Keep UI resilient without fabricating status or coordinates.
        }
    };
    doc.addEventListener("avalon:selectionchange", onSelectionChange);
    doc.addEventListener("avalon:locationstatus", onLocationStatus);

    const unsubscribe = controller.subscribe(() => render());
    container.replaceChildren(root);
    render();

    return {
        element: root,
        render,
        destroy() {
            unsubscribe();
            doc.removeEventListener("avalon:selectionchange", onSelectionChange);
            doc.removeEventListener("avalon:locationstatus", onLocationStatus);
            root.remove();
        },
    };
}
