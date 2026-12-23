// M6.6.3 (#848): Opt-in private local plan persistence, expiry gate, delete,
// and immutable revision recheck wired to `POST /avalon/v4/recompute` (#846)
// and `window.AvalonTripDecision` (#847).
//
// Follows:
// - ADR 0001: UTC joins, `America/St_Johns` display, explicit release/receipt/
//   valid/expiry times, decision-cutoff freeze, no late info leaking into D0.
// - ADR 0002: traceable provider provenance, explicit unknown/unavailable/
//   stale/expired states, zero silent fixture fallback, clear distinction
//   between provider/retained evidence and simulations, no uncalibrated
//   trip-success probability claims.
// - Privacy invariant: precise GPS / custom origin coordinates are strictly
//   session-only by default. Initial page load and normal browsing write ZERO
//   bytes to localStorage, sessionStorage, cookies, or IndexedDB. Reloading
//   discards any unsaved GPS fix. Opt-in saved plans redact session origins and
//   block forbidden coordinate keys/pairs before serialization.

import {
    DISPLAY_TIMEZONE,
    PLAN_SCHEMA_VERSION,
    parseRfc3339Instant,
    toStJohnsDisplay,
} from "./observing_plan.mjs";

export const SAVED_PLANS_STORAGE_KEY = "avalon.m6.savedPlans.v1";
export const SAVED_PLANS_SCHEMA_VERSION = "avalon-saved-plans/v1";
export const RECOMPUTE_ENDPOINT = "/avalon/v4/recompute";
export const EXPECTED_RECOMPUTE_SCHEMA = "avalon-v4-recompute/v1";
export const PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld";
export const NON_PROBABILITY_NOTICE = "Cloud cover is not a success probability (uncalibrated withheld).";
export const SILENT_FALLBACK_PERMITTED = false;
export const MAX_SAVED_PLANS = 20;

export const VALID_STAGES = Object.freeze(["home_departure", "parked_stop"]);
export const VALID_EVIDENCE_KINDS = Object.freeze(["provider", "retained", "simulation", "unknown"]);

const FORBIDDEN_COORD_KEYS = new Set([
    "lat", "lon", "lng", "latitude", "longitude",
    "coordinates", "coord", "coords", "gps",
    "accuracy_m", "accuracym",
]);
const FORBIDDEN_PROB_KEYS = new Set([
    "success_probability", "success_probability_pct", "go_probability",
    "probability_pct", "trip_probability", "confidence_pct",
    "trip_success_probability", "chance_pct",
]);
const RAW_COORD_PAIR_RE = /(?<!\d)-?\d{1,3}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,}(?!\d)/;
const UNCALIBRATED_PROB_TEXT_RE = /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i;

const localDateTimeFormatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIMEZONE,
    dateStyle: "medium",
    timeStyle: "short",
    hour12: false,
});

function el(doc, tag, text, attrs = {}) {
    const node = doc.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    }
    return node;
}

function isPlainObject(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
}

function deepClone(value) {
    return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
}

export function parseInstantMs(value) {
    if (typeof value === "number" && Number.isFinite(value)) {
        return value > 1e12 ? value : value * 1000;
    }
    if (typeof value !== "string" || !value.trim()) return NaN;
    try {
        return Number(parseRfc3339Instant(value.trim(), "timestamp") / 1000n);
    } catch {
        return Date.parse(value.trim());
    }
}

export function formatUtcToStJohns(utcIso) {
    if (!utcIso || typeof utcIso !== "string") return "Unavailable";
    let zone = null;
    try {
        zone = toStJohnsDisplay(utcIso)?.zone ?? null;
    } catch {
        // Fallback to Intl directly below.
    }
    const ms = parseInstantMs(utcIso);
    if (!Number.isFinite(ms)) return "Unavailable";
    const formatted = localDateTimeFormatter.format(new Date(ms));
    return zone ? `${formatted} ${zone}` : `${formatted} (${DISPLAY_TIMEZONE})`;
}

export function formatSiteLabel(siteId, fallback = null) {
    if (!siteId) return fallback ?? "Unset";
    const key = String(siteId).trim().toLowerCase();
    if (key === "st-johns" || key === "stjohns" || key === "home") return "St. John’s";
    if (key === "whitbourne") return "Whitbourne";
    return fallback ?? String(siteId).replaceAll("-", " ").replaceAll("_", " ")
        .replace(/\b\w/g, ch => ch.toUpperCase());
}

/**
 * Recursively reject forbidden coordinate keys, raw coordinate pairs, and
 * uncalibrated probability fields/text before persisting or transmitting.
 */
export function assertNoForbiddenData(value, path = "") {
    if (value === null || value === undefined) return;
    if (typeof value === "string") {
        if (RAW_COORD_PAIR_RE.test(value)) {
            throw new Error(`Private coordinate pair forbidden at '${path || "root"}'.`);
        }
        if (UNCALIBRATED_PROB_TEXT_RE.test(value)) {
            throw new Error(`Uncalibrated probability claim forbidden at '${path || "root"}'.`);
        }
        return;
    }
    if (Array.isArray(value)) {
        for (let i = 0; i < value.length; i++) {
            assertNoForbiddenData(value[i], `${path}[${i}]`);
        }
        return;
    }
    if (typeof value === "object") {
        for (const [k, v] of Object.entries(value)) {
            const lower = k.toLowerCase();
            if (FORBIDDEN_COORD_KEYS.has(lower)) {
                throw new Error(`Private coordinate field '${path}${k}' is forbidden in saved plans.`);
            }
            if (FORBIDDEN_PROB_KEYS.has(lower)) {
                throw new Error(`Uncalibrated probability field '${path}${k}' is forbidden (ADR 0002).`);
            }
            assertNoForbiddenData(v, `${path}${k}.`);
        }
    }
}

export function assertNoCoordinateLeak(serializedText, coordinatePairs = []) {
    if (typeof serializedText !== "string") return;
    for (const pair of coordinatePairs) {
        if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(Number.isFinite)) continue;
        for (const value of pair) {
            const tokens = new Set([String(value), value.toFixed(4), value.toFixed(3)]);
            for (const token of tokens) {
                if (token.includes(".") && token.split(".")[1].length >= 3 && serializedText.includes(token)) {
                    throw new Error("Exact session coordinate leaked into saved plan payload.");
                }
            }
        }
    }
}

/**
 * Redact an observing plan snapshot strictly for local persistence:
 * - Preserves target, event class, observing mode, interval, cutoff, constraints.
 * - Redacts session-alias origins and session-pins (never writes GPS coords).
 * - Flags `requiresLocationReconfirm` whenever the saved plan depended on a
 *   session-only origin or custom map pin.
 */
export function redactPlanForStorage(rawPlan) {
    if (!isPlainObject(rawPlan)) {
        throw new Error("Cannot save plan: observing plan snapshot must be an object.");
    }
    assertNoForbiddenData(rawPlan, "plan.");

    const schemaVersion = rawPlan.schema_version ?? PLAN_SCHEMA_VERSION;
    if (schemaVersion !== PLAN_SCHEMA_VERSION) {
        throw new Error(`Unsupported observing plan schema_version '${schemaVersion}'.`);
    }

    const observer = isPlainObject(rawPlan.observer) ? deepClone(rawPlan.observer) : {};
    const originRef = isPlainObject(observer.origin_ref) ? observer.origin_ref : {
        kind: "session-alias",
        id: "session-origin-unset",
        label: "Origin unset",
        private_coordinates_redacted: true,
    };
    const isSessionOrigin = originRef.kind !== "public-site";
    const redactedOriginRef = isSessionOrigin
        ? {
            kind: "session-alias",
            id: typeof originRef.id === "string" && originRef.id ? originRef.id : "session-origin-redacted",
            label: "Session origin (redacted — re-confirm on reopen)",
            private_coordinates_redacted: true,
        }
        : {
            kind: "public-site",
            id: originRef.id,
            label: originRef.label ?? formatSiteLabel(originRef.id),
            private_coordinates_redacted: true,
        };

    const mapPinRef = isPlainObject(observer.map_pin_ref) ? observer.map_pin_ref : null;
    const isSessionPin = mapPinRef !== null && mapPinRef.kind !== "public-site";
    const redactedMapPinRef = mapPinRef
        ? (isSessionPin
            ? {
                kind: "session-pin",
                ref_id: typeof mapPinRef.ref_id === "string" && mapPinRef.ref_id
                    ? mapPinRef.ref_id
                    : "session-site-redacted",
            }
            : {kind: "public-site", ref_id: mapPinRef.ref_id})
        : null;

    const redacted = {
        schema_version: PLAN_SCHEMA_VERSION,
        plan_id: String(rawPlan.plan_id ?? "avalon-saved-plan"),
        plan_kind: String(rawPlan.plan_kind ?? "custom"),
        replay_ref: rawPlan.replay_ref ? deepClone(rawPlan.replay_ref) : null,
        event: isPlainObject(rawPlan.event) ? deepClone(rawPlan.event) : null,
        observer: {
            origin_ref: redactedOriginRef,
            candidate_site_ids: Array.isArray(observer.candidate_site_ids)
                ? observer.candidate_site_ids.map(String)
                : [redactedOriginRef.id],
            map_pin_ref: redactedMapPinRef,
            display_timezone: DISPLAY_TIMEZONE,
        },
        observing_mode: isPlainObject(rawPlan.observing_mode) ? deepClone(rawPlan.observing_mode) : null,
        interval: isPlainObject(rawPlan.interval) ? deepClone(rawPlan.interval) : null,
        decision_cutoff: isPlainObject(rawPlan.decision_cutoff) ? deepClone(rawPlan.decision_cutoff) : null,
        constraints: isPlainObject(rawPlan.constraints) ? deepClone(rawPlan.constraints) : null,
        evidence_state: isPlainObject(rawPlan.evidence_state) ? deepClone(rawPlan.evidence_state) : null,
        revision: typeof rawPlan.revision === "string" ? rawPlan.revision : null,
    };

    assertNoForbiddenData(redacted, "redactedPlan.");
    return {
        plan: redacted,
        requiresLocationReconfirm: isSessionOrigin || isSessionPin,
    };
}

/**
 * Strip heavy or redundant fields while keeping the immutable hash-verifiable
 * decision record intact for `POST /avalon/v4/recompute` chaining (`D0 -> D1`).
 */
export function sanitizeDecisionNode(node) {
    if (!isPlainObject(node)) {
        throw new Error("Decision record must be a plain object.");
    }
    assertNoForbiddenData(node, "decision.");
    if (node.demo_fallback_used === true || node.silent_fallback_permitted === true) {
        throw new Error("Decision node violated ADR 0002 anti-fallback invariant.");
    }
    if (node.probability_claim_status && node.probability_claim_status !== PROBABILITY_CLAIM_STATUS) {
        throw new Error(`Unexpected probability_claim_status '${node.probability_claim_status}'.`);
    }
    const copy = deepClone(node);
    // Keep prior_snapshot minimal if already present in chain array to avoid quadratic growth,
    // WITHOUT touching any field included in `_compute_record_sha256` (note: v4_live_recompute
    // excludes `prior_snapshot`, `decision_sha256`, and `integrity_note` from the hash core!).
    delete copy.prior_snapshot;
    return copy;
}

/**
 * Determine whether a saved plan's decision snapshot is expired, stale, or
 * missing required expiry/evidence so active advice MUST be withheld until
 * an explicit Refresh/Recheck runs.
 */
export function evaluateSnapshotExpiry(record, nowMs = Date.now()) {
    if (!isPlainObject(record)) {
        return {
            expired: true,
            stale: true,
            requiresRefresh: true,
            adviceWithheld: true,
            reason: "Saved plan record is missing or invalid.",
            expiresUtc: null,
            nextUsefulCheckUtc: null,
        };
    }

    const head = Array.isArray(record.decision_chain) && record.decision_chain.length > 0
        ? record.decision_chain[record.decision_chain.length - 1]
        : null;
    const nextCheckUtc =
        record.next_useful_check_utc ??
        head?.weather_schedule?.next_useful_check_utc ??
        null;

    const expiryCandidates = [];
    const push = (label, raw) => {
        const ms = parseInstantMs(raw);
        if (Number.isFinite(ms)) expiryCandidates.push({label, ms, utc: new Date(ms).toISOString()});
    };
    const isRecomputedHead = head?.schema_version === EXPECTED_RECOMPUTE_SCHEMA;
    push("saved_snapshot", record.expires_utc);
    push("decision", head?.expires_utc);
    push("weather_schedule", head?.weather_schedule?.expires_utc);
    push("recompute_weather_schedule", head?.v4_live_decision?.weather_schedule?.expires_utc);
    if (!isRecomputedHead) {
        push("provider", record.plan?.event?.provider?.expires_utc);
        push("replay_ref", record.plan?.replay_ref?.expires_utc);
    }
    expiryCandidates.sort((a, b) => a.ms - b.ms);

    const earliest = expiryCandidates[0] ?? null;
    const windowEndMs = parseInstantMs(record.plan?.interval?.end_utc);
    const recomputeWindowEndMs = isRecomputedHead ? parseInstantMs(head?.common_window?.end_utc) : NaN;
    if (earliest && earliest.ms <= nowMs) {
        return {
            expired: true,
            stale: true,
            requiresRefresh: true,
            adviceWithheld: true,
            reason: `Snapshot expired (${earliest.label} at ${formatUtcToStJohns(earliest.utc)}). Refresh required before showing advice.`,
            expiresUtc: earliest.utc,
            nextUsefulCheckUtc: nextCheckUtc,
        };
    }
    if (!earliest && Number.isFinite(recomputeWindowEndMs) && recomputeWindowEndMs <= nowMs) {
        const utc = new Date(recomputeWindowEndMs).toISOString();
        return {
            expired: true,
            stale: true,
            requiresRefresh: true,
            adviceWithheld: true,
            reason: `Snapshot expired (recompute_window_end at ${formatUtcToStJohns(utc)}). Refresh required before showing advice.`,
            expiresUtc: utc,
            nextUsefulCheckUtc: nextCheckUtc,
        };
    }
    if (!earliest && !isRecomputedHead && Number.isFinite(windowEndMs) && windowEndMs <= nowMs) {
        const utc = new Date(windowEndMs).toISOString();
        return {
            expired: true,
            stale: true,
            requiresRefresh: true,
            adviceWithheld: true,
            reason: `Snapshot expired (observing_window_end at ${formatUtcToStJohns(utc)}). Refresh required before showing advice.`,
            expiresUtc: utc,
            nextUsefulCheckUtc: nextCheckUtc,
        };
    }
    if (head?.status === "expired" || record.plan?.evidence_state?.status === "expired") {
        return {
            expired: true,
            stale: true,
            requiresRefresh: true,
            adviceWithheld: true,
            reason: "Saved plan snapshot is marked expired. Refresh required before showing advice.",
            expiresUtc: earliest?.utc ?? null,
            nextUsefulCheckUtc: nextCheckUtc,
        };
    }
    if (head?.status === "unavailable" || record.plan?.evidence_state?.status === "stale") {
        return {
            expired: false,
            stale: true,
            requiresRefresh: true,
            adviceWithheld: true,
            reason: "Saved evidence is stale or unavailable. Refresh required before showing advice.",
            expiresUtc: earliest?.utc ?? null,
            nextUsefulCheckUtc: nextCheckUtc,
        };
    }
    if (!earliest && !head) {
        return {
            expired: false,
            stale: true,
            requiresRefresh: true,
            adviceWithheld: true,
            reason: "Saved plan has no evaluated decision or expiry timestamp. Refresh required before showing advice.",
            expiresUtc: null,
            nextUsefulCheckUtc: nextCheckUtc,
        };
    }
    if (!head) {
        return {
            expired: false,
            stale: true,
            requiresRefresh: true,
            adviceWithheld: true,
            reason: "Saved plan has no evaluated decision snapshot yet. Refresh required before showing advice.",
            expiresUtc: earliest?.utc ?? null,
            nextUsefulCheckUtc: nextCheckUtc,
        };
    }
    if (!earliest && !isRecomputedHead) {
        return {
            expired: false,
            stale: true,
            requiresRefresh: true,
            adviceWithheld: true,
            reason: "Saved decision is missing an explicit expiry timestamp. Refresh required before showing advice.",
            expiresUtc: null,
            nextUsefulCheckUtc: nextCheckUtc,
        };
    }
    return {
        expired: false,
        stale: false,
        requiresRefresh: false,
        adviceWithheld: false,
        reason: null,
        expiresUtc: earliest?.utc ?? null,
        nextUsefulCheckUtc: nextCheckUtc,
    };
}

/**
 * Strictly validate a parsed or serialized saved-plans storage payload.
 * Rejects corrupt JSON, unknown schema versions, duplicate IDs, forbidden
 * coordinates, and uncalibrated probability claims (NO silent fallback).
 */
export function validateSavedPlansEnvelope(raw) {
    let parsed = raw;
    if (typeof raw === "string") {
        try {
            parsed = JSON.parse(raw);
        } catch (err) {
            throw new Error(`Corrupt saved plans JSON: ${err.message}`);
        }
    }
    if (!isPlainObject(parsed)) {
        throw new Error("Saved plans storage value must be a JSON object.");
    }
    assertNoForbiddenData(parsed, "storage.");
    if (parsed.schema_version !== SAVED_PLANS_SCHEMA_VERSION) {
        throw new Error(
            `Unsupported saved plans schema_version '${String(parsed.schema_version)}' ` +
            `(expected '${SAVED_PLANS_SCHEMA_VERSION}').`,
        );
    }
    if (!Array.isArray(parsed.plans)) {
        throw new Error("Saved plans storage field 'plans' must be an array.");
    }
    if (parsed.plans.length > MAX_SAVED_PLANS) {
        throw new Error(`Saved plans storage exceeds maximum of ${MAX_SAVED_PLANS} entries.`);
    }
    const seenIds = new Set();
    const validatedPlans = parsed.plans.map((entry, idx) => {
        if (!isPlainObject(entry)) {
            throw new Error(`saved plans[${idx}] must be an object.`);
        }
        if (typeof entry.saved_plan_id !== "string" || !entry.saved_plan_id.trim()) {
            throw new Error(`saved plans[${idx}] missing saved_plan_id.`);
        }
        if (seenIds.has(entry.saved_plan_id)) {
            throw new Error(`Duplicate saved_plan_id '${entry.saved_plan_id}'.`);
        }
        seenIds.add(entry.saved_plan_id);
        if (entry.privacy_notice_ack !== true) {
            throw new Error(`saved plans[${idx}] missing explicit privacy opt-in acknowledgement.`);
        }
        if (entry.probability_claim_status !== PROBABILITY_CLAIM_STATUS) {
            throw new Error(`saved plans[${idx}] violated probability_claim_status invariant.`);
        }
        if (entry.silent_fallback_permitted !== false) {
            throw new Error(`saved plans[${idx}] violated silent_fallback_permitted invariant.`);
        }
        const {plan} = redactPlanForStorage(entry.plan);
        if (!Array.isArray(entry.decision_chain)) {
            throw new Error(`saved plans[${idx}].decision_chain must be an array.`);
        }
        const chain = entry.decision_chain.map(sanitizeDecisionNode);
        return {
            saved_plan_id: entry.saved_plan_id,
            label: typeof entry.label === "string" && entry.label.trim()
                ? entry.label.trim().slice(0, 120)
                : `Saved plan ${idx + 1}`,
            saved_at_utc: typeof entry.saved_at_utc === "string" ? entry.saved_at_utc : null,
            updated_at_utc: typeof entry.updated_at_utc === "string" ? entry.updated_at_utc : null,
            decision_cutoff_utc: typeof entry.decision_cutoff_utc === "string" ? entry.decision_cutoff_utc : null,
            expires_utc: typeof entry.expires_utc === "string" ? entry.expires_utc : null,
            next_useful_check_utc: typeof entry.next_useful_check_utc === "string"
                ? entry.next_useful_check_utc
                : null,
            next_useful_check_provider: typeof entry.next_useful_check_provider === "string"
                ? entry.next_useful_check_provider
                : null,
            evidence_kind: VALID_EVIDENCE_KINDS.includes(entry.evidence_kind) ? entry.evidence_kind : "unknown",
            requires_location_reconfirm: Boolean(entry.requires_location_reconfirm),
            privacy_notice_ack: true,
            probability_claim_status: PROBABILITY_CLAIM_STATUS,
            silent_fallback_permitted: false,
            plan,
            decision_chain: chain,
        };
    });
    return {
        schema_version: SAVED_PLANS_SCHEMA_VERSION,
        plans: validatedPlans,
    };
}

/**
 * Strictly validate a response from `POST /avalon/v4/recompute` (#846) and
 * verify hash/parent link invariants against `priorDecision`.
 */
export function validateRecomputeResponse(payload, priorDecision = null) {
    if (!isPlainObject(payload)) {
        throw new Error("Recompute response must be a JSON object.");
    }
    assertNoForbiddenData(payload, "recompute.");
    if (payload.schema_version !== EXPECTED_RECOMPUTE_SCHEMA) {
        throw new Error(`Unexpected recompute schema_version '${String(payload.schema_version)}'.`);
    }
    if (payload.prior_decision_preserved !== true) {
        throw new Error("Recompute response did not confirm prior_decision_preserved=true.");
    }
    if (payload.demo_fallback_used === true || payload.silent_fallback_permitted === true) {
        throw new Error("Recompute response violated ADR 0002 anti-fallback invariant.");
    }
    if (payload.probability_claim_status !== PROBABILITY_CLAIM_STATUS) {
        throw new Error(`Unexpected probability_claim_status '${String(payload.probability_claim_status)}'.`);
    }
    if (priorDecision) {
        if (payload.parent_decision_id !== priorDecision.decision_id) {
            throw new Error(
                `Broken decision chain: parent_decision_id '${payload.parent_decision_id}' != '${priorDecision.decision_id}'.`,
            );
        }
        if (priorDecision.decision_sha256 && payload.prior_decision_sha256 !== priorDecision.decision_sha256) {
            throw new Error("Broken decision chain: prior_decision_sha256 mismatch.");
        }
    }
    if (!isPlainObject(payload.revision_diff)) {
        throw new Error("Recompute response missing structured revision_diff.");
    }
    return payload;
}

/**
 * Resolve the next useful weather check timestamp from a recompute response or
 * saved plan record.
 */
export function resolveRecomputeNextCheck(response, fallback = null) {
    const candidates = [
        response?.next_useful_check_utc,
        response?.weather_schedule?.next_useful_check_utc,
        response?.v4_live_decision?.weather_schedule?.next_useful_check_utc,
        fallback?.next_useful_check_utc,
    ];
    for (const raw of candidates) {
        if (typeof raw === "string" && Number.isFinite(parseInstantMs(raw))) {
            return {
                utc: raw,
                local: formatUtcToStJohns(raw),
                provider: response?.next_useful_check_provider ??
                    response?.weather_schedule?.next_useful_check_provider ??
                    response?.v4_live_decision?.weather_schedule?.next_useful_check_provider ??
                    fallback?.next_useful_check_provider ??
                    null,
            };
        }
    }
    // Check next_recheck_utc in explicit_choices (home_departure recheck choice).
    const explicitChoices = Array.isArray(response?.explicit_choices) ? response.explicit_choices : [];
    const recheckChoice = explicitChoices.find(c => c?.choice === "recheck" && c?.next_recheck_utc);
    if (recheckChoice && Number.isFinite(parseInstantMs(recheckChoice.next_recheck_utc))) {
        return {
            utc: recheckChoice.next_recheck_utc,
            local: formatUtcToStJohns(recheckChoice.next_recheck_utc),
            provider: fallback?.next_useful_check_provider ?? null,
        };
    }
    return {utc: null, local: null, provider: null};
}

// ---------------------------------------------------------------------------
// Headless Controller (fully unit-testable in Node without DOM)
// ---------------------------------------------------------------------------

export function createPlanPersistenceController({
    storage = typeof globalThis.localStorage === "object" ? globalThis.localStorage : null,
    storageKey = SAVED_PLANS_STORAGE_KEY,
    fetchFn = typeof globalThis.fetch === "function" ? globalThis.fetch.bind(globalThis) : null,
    endpoint = RECOMPUTE_ENDPOINT,
    clock = () => Date.now(),
    planStore = null,
    planBinding = null,
    getSelection = null,
    tripDecision = null,
    recheckRequestBuilder = null,
} = {}) {
    const listeners = new Set();
    let seq = 0;
    let activeAbort = null;
    let savedPlans = [];
    let storageError = null;
    let lastError = null;
    let lastStatus = null;
    let activePlanId = null;
    let rechecking = false;
    let builder = typeof recheckRequestBuilder === "function" ? recheckRequestBuilder : null;
    let counter = 0;

    // Initial read-only load (NEVER writes to storage on init!).
    function readStorageReadOnly() {
        savedPlans = [];
        storageError = null;
        if (!storage || typeof storage.getItem !== "function") return;
        let raw = null;
        try {
            raw = storage.getItem(storageKey);
        } catch (err) {
            storageError = `Local storage read failed (${err?.message ?? "unavailable"}). No silent fallback used.`;
            return;
        }
        if (raw === null || raw === undefined) return;
        try {
            const envelope = validateSavedPlansEnvelope(raw);
            savedPlans = envelope.plans;
        } catch (err) {
            // Do NOT silently overwrite or substitute fixtures!
            storageError = `Saved plan storage rejected: ${err.message} Clear corrupt storage to continue.`;
        }
    }
    readStorageReadOnly();

    function writeEnvelope() {
        if (!storage || typeof storage.setItem !== "function") {
            throw new Error("Local storage is unavailable in this browser.");
        }
        const envelope = {
            schema_version: SAVED_PLANS_SCHEMA_VERSION,
            plans: savedPlans,
        };
        const serialized = JSON.stringify(envelope);
        // Re-validate zero forbidden fields and zero leak of current session GPS coordinates.
        assertNoForbiddenData(envelope, "envelope.");
        const leaks = [];
        if (planBinding && typeof planBinding.getSessionCoordinates === "function") {
            try {
                leaks.push(planBinding.getSessionCoordinates("origin"));
                leaks.push(planBinding.getSessionCoordinates("destination"));
            } catch {
                // ignore if unavailable
            }
        }
        if (typeof getSelection === "function") {
            try {
                const sel = getSelection();
                if (sel?.origin === "device" && Array.isArray(sel.coordinates)) {
                    leaks.push(sel.coordinates);
                }
            } catch {
                // ignore if unavailable
            }
        }
        assertNoCoordinateLeak(serialized, leaks);
        storage.setItem(storageKey, serialized);
        storageError = null;
    }

    function removeStorageKeyCompletely() {
        if (storage && typeof storage.removeItem === "function") {
            storage.removeItem(storageKey);
        }
    }

    function getActiveRecord() {
        if (!activePlanId) return null;
        return savedPlans.find(p => p.saved_plan_id === activePlanId) ?? null;
    }

    function buildState() {
        const nowMs = clock();
        const active = getActiveRecord();
        const activeExpiry = active ? evaluateSnapshotExpiry(active, nowMs) : null;
        const head = active?.decision_chain?.length
            ? active.decision_chain[active.decision_chain.length - 1]
            : null;
        const nextCheck = active
            ? resolveRecomputeNextCheck(head, {
                next_useful_check_utc: active.next_useful_check_utc,
                next_useful_check_provider: active.next_useful_check_provider,
            })
            : {utc: null, local: null, provider: null};
        const list = savedPlans.map(entry => {
            const expiry = evaluateSnapshotExpiry(entry, nowMs);
            return Object.freeze({
                ...deepClone(entry),
                expiry,
                revisionCount: entry.decision_chain.length,
                headDecision: entry.decision_chain.length
                    ? deepClone(entry.decision_chain[entry.decision_chain.length - 1])
                    : null,
            });
        });
        return Object.freeze({
            storageKey,
            storageError,
            lastError,
            lastStatus,
            rechecking,
            savedPlans: Object.freeze(list),
            activePlanId,
            activePlan: active ? Object.freeze(deepClone(active)) : null,
            activeExpiry,
            requiresRefresh: activeExpiry ? activeExpiry.requiresRefresh : false,
            adviceWithheld: activeExpiry ? activeExpiry.adviceWithheld : false,
            nextCheck,
            decisionChain: active ? Object.freeze(deepClone(active.decision_chain)) : Object.freeze([]),
            hasSavedPlans: savedPlans.length > 0,
            probabilityClaimStatus: PROBABILITY_CLAIM_STATUS,
            nonProbabilityNotice: NON_PROBABILITY_NOTICE,
            silentFallbackPermitted: SILENT_FALLBACK_PERMITTED,
        });
    }

    function emit() {
        const snapshot = buildState();
        for (const fn of [...listeners]) fn(snapshot);
        return snapshot;
    }

    function nextId() {
        counter += 1;
        return `saved-${new Date(clock()).getTime().toString(36)}-${counter}`;
    }

    function notifyTripDecisionWithheld(record, expiry) {
        if (!tripDecision || typeof tripDecision.invalidate !== "function") return;
        const nextCheckUtc = expiry?.nextUsefulCheckUtc ?? record?.next_useful_check_utc ?? null;
        tripDecision.invalidate(
            expiry?.reason ?? "Saved plan snapshot expired. Refresh required before showing advice.",
            {
                nextCheckUtc,
                provider: record?.next_useful_check_provider ?? null,
                status: expiry?.expired ? "expired" : "stale",
            },
        );
    }

    /**
     * Explicitly opt in to saving the current redacted plan snapshot locally.
     * Session GPS coordinates are NEVER written to storage.
     */
    function saveCurrentPlan({
        label = null,
        plan = null,
        decision = null,
        expiresUtc = null,
        nextUsefulCheckUtc = null,
        nextUsefulCheckProvider = null,
        evidenceKind = null,
        privacyNoticeAck = true,
    } = {}) {
        lastError = null;
        if (privacyNoticeAck !== true) {
            const err = new Error("Explicit opt-in acknowledgement is required to save a plan locally.");
            lastError = err.message;
            emit();
            throw err;
        }
        if (storageError) {
            const err = new Error("Cannot save while storage contains corrupt data. Clear corrupt storage first.");
            lastError = err.message;
            emit();
            throw err;
        }
        if (savedPlans.length >= MAX_SAVED_PLANS) {
            const err = new Error(`Maximum of ${MAX_SAVED_PLANS} saved plans reached. Delete one before saving.`);
            lastError = err.message;
            emit();
            throw err;
        }
        const sourcePlan = plan ?? planStore?.current?.() ?? null;
        if (!sourcePlan) {
            const err = new Error("No active observing plan available to save.");
            lastError = err.message;
            emit();
            throw err;
        }
        const {plan: redactedPlan, requiresLocationReconfirm} = redactPlanForStorage(sourcePlan);

        // Also detect if live session binding currently holds unsaved GPS coords for origin/destination.
        const hasSessionOriginCoords = Boolean(
        planBinding?.getSessionCoordinates?.("origin") ||
        getSelection?.()?.origin === "device",
    );
        const hasSessionDestCoords = Boolean(planBinding?.getSessionCoordinates?.("destination"));
        const needsReconfirm = requiresLocationReconfirm || hasSessionOriginCoords || hasSessionDestCoords;

        const sourceDecision = decision ?? tripDecision?.getState?.()?.decision ?? null;
        const chain = sourceDecision ? [sanitizeDecisionNode(sourceDecision)] : [];

        const nowIso = new Date(clock()).toISOString();
        const inferredExpiry =
            expiresUtc ??
            sourceDecision?.weather_schedule?.expires_utc ??
            sourceDecision?.expires_utc ??
            redactedPlan.event?.provider?.expires_utc ??
            redactedPlan.replay_ref?.expires_utc ??
            null;
        const inferredNextCheck =
            nextUsefulCheckUtc ??
            sourceDecision?.weather_schedule?.next_useful_check_utc ??
            null;
        const inferredProvider =
            nextUsefulCheckProvider ??
            sourceDecision?.weather_schedule?.next_useful_check_provider ??
            null;
        const inferredKind = VALID_EVIDENCE_KINDS.includes(evidenceKind)
            ? evidenceKind
            : VALID_EVIDENCE_KINDS.includes(sourceDecision?.evidence_kind)
                ? sourceDecision.evidence_kind
                : VALID_EVIDENCE_KINDS.includes(redactedPlan.event?.evidence_kind)
                    ? redactedPlan.event.evidence_kind
                    : "unknown";

        const savedId = nextId();
        const defaultLabel = `${redactedPlan.event?.target_id ?? "Observing plan"} · ${formatSiteLabel(redactedPlan.observer?.map_pin_ref?.ref_id ?? redactedPlan.observer?.origin_ref?.id)}`;
        const entry = {
            saved_plan_id: savedId,
            label: typeof label === "string" && label.trim() ? label.trim().slice(0, 120) : defaultLabel,
            saved_at_utc: nowIso,
            updated_at_utc: nowIso,
            decision_cutoff_utc: sourceDecision?.decision_cutoff_utc ?? redactedPlan.decision_cutoff?.cutoff_utc ?? nowIso,
            expires_utc: inferredExpiry,
            next_useful_check_utc: inferredNextCheck,
            next_useful_check_provider: inferredProvider,
            evidence_kind: inferredKind,
            requires_location_reconfirm: needsReconfirm,
            privacy_notice_ack: true,
            probability_claim_status: PROBABILITY_CLAIM_STATUS,
            silent_fallback_permitted: false,
            plan: redactedPlan,
            decision_chain: chain,
        };

        // Validate leak resistance before committing to memory or storage.
        savedPlans = [...savedPlans, entry];
        try {
            writeEnvelope();
        } catch (err) {
            savedPlans = savedPlans.slice(0, -1);
            lastError = err.message;
            emit();
            throw err;
        }
        activePlanId = savedId;
        lastStatus = needsReconfirm
            ? `Saved locally as "${entry.label}" (raw GPS coordinates redacted — session-only).`
            : `Saved locally as "${entry.label}".`;
        return emit();
    }

    /**
     * Reopen a saved plan by ID. Applies the strict expiry gate BEFORE showing advice!
     */
    function reopenPlan(savedPlanId, {nowMs = clock()} = {}) {
        lastError = null;
        const record = savedPlans.find(p => p.saved_plan_id === savedPlanId);
        if (!record) {
            lastError = `Saved plan '${String(savedPlanId)}' not found.`;
            lastStatus = null;
            return emit();
        }
        activePlanId = savedPlanId;
        const expiry = evaluateSnapshotExpiry(record, nowMs);

        if (expiry.requiresRefresh || expiry.adviceWithheld) {
            notifyTripDecisionWithheld(record, expiry);
            lastStatus = expiry.reason;
        } else {
            lastStatus = `Reopened "${record.label}".` +
                (record.requires_location_reconfirm
                    ? " Re-confirm origin location before relying on travel times."
                    : "");
        }
        return emit();
    }

    /**
     * Delete one saved plan immediately from storage and retained memory.
     * Removes the storage key completely when no saved plans remain!
     */
    function deletePlan(savedPlanId) {
        lastError = null;
        const existed = savedPlans.some(p => p.saved_plan_id === savedPlanId);
        savedPlans = savedPlans.filter(p => p.saved_plan_id !== savedPlanId);
        if (activePlanId === savedPlanId) {
            activePlanId = null;
            if (tripDecision && typeof tripDecision.invalidate === "function") {
                tripDecision.invalidate("Saved plan deleted — retained decision history cleared.", {status: "stale"});
            }
        }
        if (savedPlans.length === 0) {
            removeStorageKeyCompletely();
        } else {
            writeEnvelope();
        }
        lastStatus = existed ? "Saved plan deleted from local storage." : "Saved plan already removed.";
        return emit();
    }

    /**
     * Completely clear all saved plans, corrupt storage entries, and retained memory.
     */
    function clearAllPlans() {
        if (activeAbort) {
            try { activeAbort.abort(); } catch { /* ignore */ }
            activeAbort = null;
        }
        seq += 1;
        rechecking = false;
        savedPlans = [];
        activePlanId = null;
        storageError = null;
        lastError = null;
        removeStorageKeyCompletely();
        if (tripDecision && typeof tripDecision.invalidate === "function") {
            tripDecision.invalidate("All saved plans cleared from local storage.", {status: "stale"});
        }
        lastStatus = "All saved plans and retained local data cleared.";
        return emit();
    }

    /**
     * Re-check the active (or specified) saved plan against `POST /avalon/v4/recompute`.
     * Never mutates D0 — appends linked D1 with `prior_decision_preserved` and `revision_diff`.
     */
    async function recheckPlan({
        savedPlanId = activePlanId,
        requestPayload = null,
        expiresUtc = null,
        nextUsefulCheckUtc = null,
        nextUsefulCheckProvider = null,
        stage = "home_departure",
        locationStatus = "home",
    } = {}) {
        const record = savedPlans.find(p => p.saved_plan_id === savedPlanId);
        if (!record) {
            lastError = "Select or reopen a saved plan before rechecking.";
            return emit();
        }
        activePlanId = record.saved_plan_id;
        if (!fetchFn) {
            lastError = "Fetch unavailable — cannot recheck against /avalon/v4/recompute.";
            return emit();
        }
        const priorDecision = record.decision_chain.length
            ? record.decision_chain[record.decision_chain.length - 1]
            : null;

        let payload = requestPayload;
        if (!payload && builder) {
            try {
                payload = await builder({
                    record: deepClone(record),
                    priorDecision: priorDecision ? deepClone(priorDecision) : null,
                    stage,
                    locationStatus,
                });
            } catch (err) {
                lastError = `Recheck request unavailable: ${err.message}. No silent fallback used.`;
                return emit();
            }
        }
        if (!payload) {
            lastError = "No live recompute request available for this plan. No silent fixture fallback used.";
            return emit();
        }

        try {
            assertNoForbiddenData(payload, "recomputeRequest.");
        } catch (err) {
            lastError = err.message;
            return emit();
        }

        if (activeAbort) {
            try { activeAbort.abort(); } catch { /* ignore */ }
        }
        const mySeq = ++seq;
        const abort = typeof AbortController === "function" ? new AbortController() : null;
        activeAbort = abort;
        rechecking = true;
        lastError = null;
        lastStatus = "Rechecking plan against /avalon/v4/recompute…";
        emit();

        try {
            const response = await fetchFn(endpoint, {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                credentials: "same-origin",
                cache: "no-store",
                ...(abort ? {signal: abort.signal} : {}),
                body: JSON.stringify(payload),
            });
            if (mySeq !== seq) return buildState();
            if (!response.ok) {
                let message = `Recheck unavailable (HTTP ${response.status}). Prior decision preserved; no silent fallback used.`;
                try {
                    const errBody = await response.json();
                    if (errBody?.message) message = `${errBody.message} (prior decision preserved; no silent fallback)`;
                } catch {
                    // keep default
                }
                lastError = message;
                rechecking = false;
                return emit();
            }
            const data = await response.json();
            if (mySeq !== seq) return buildState();

            const validated = validateRecomputeResponse(data, payload.prior_decision ?? priorDecision);
            const sanitizedNode = sanitizeDecisionNode(validated);

            // Immutability check: append D1 WITHOUT mutating D0 (or any earlier revision)!
            const idx = savedPlans.findIndex(p => p.saved_plan_id === record.saved_plan_id);
            if (idx === -1) {
                // Plan was deleted while recheck was in flight — discard silently without recreating!
                rechecking = false;
                return emit();
            }
            const current = savedPlans[idx];
            const nextChain = [...current.decision_chain, sanitizedNode];
            const nextCheck = resolveRecomputeNextCheck(validated, {
                next_useful_check_utc: nextUsefulCheckUtc ?? current.next_useful_check_utc,
                next_useful_check_provider: nextUsefulCheckProvider ?? current.next_useful_check_provider,
            });
            const historyExpiries = Array.isArray(validated.received_history?.support)
                ? validated.received_history.support
                    .map(s => s?.expires_utc)
                    .filter(ts => typeof ts === "string" && Number.isFinite(parseInstantMs(ts)))
                    .sort((a, b) => parseInstantMs(a) - parseInstantMs(b))
                : [];
            const nextExpiresUtc =
                expiresUtc ??
                validated.expires_utc ??
                validated.weather_schedule?.expires_utc ??
                validated.v4_live_decision?.weather_schedule?.expires_utc ??
                historyExpiries[0] ??
                (parseInstantMs(validated.common_window?.end_utc) > clock() ? validated.common_window.end_utc : null);
            const updatedRecord = {
                ...current,
                updated_at_utc: new Date(clock()).toISOString(),
                decision_cutoff_utc: validated.decision_cutoff_utc,
                expires_utc: nextExpiresUtc,
                next_useful_check_utc: nextCheck.utc,
                next_useful_check_provider: nextCheck.provider,
                evidence_kind: VALID_EVIDENCE_KINDS.includes(validated.evidence_kind)
                    ? validated.evidence_kind
                    : current.evidence_kind,
                decision_chain: nextChain,
            };
            const prevPlans = savedPlans;
            savedPlans = savedPlans.map((p, i) => (i === idx ? updatedRecord : p));
            try {
                writeEnvelope();
            } catch (err) {
                savedPlans = prevPlans;
                lastError = err.message;
                rechecking = false;
                return emit();
            }
            rechecking = false;
            lastStatus = `Rechecked: linked revision ${validated.decision_id.slice(0, 14)} appended (prior decision preserved).`;
            const postExpiry = evaluateSnapshotExpiry(updatedRecord, clock());
            if (postExpiry.requiresRefresh || postExpiry.adviceWithheld) {
                notifyTripDecisionWithheld(updatedRecord, postExpiry);
            } else if (
                validated.v4_live_decision?.schema_version === "avalon-v4-live-decision/v1" &&
                typeof tripDecision?.applyDecision === "function"
            ) {
                try {
                    tripDecision.applyDecision(validated.v4_live_decision, {trigger: "recheck"});
                } catch {
                    // Keep persisted D1 intact even if live-decision view declines optional sync.
                }
            }
            return emit();
        } catch (err) {
            if (mySeq !== seq || err?.name === "AbortError") return buildState();
            lastError = `Recheck request failed (${err?.message ?? "network error"}). Prior decision preserved; no silent fallback used.`;
            rechecking = false;
            return emit();
        } finally {
            if (activeAbort === abort) activeAbort = null;
        }
    }

    function checkExpiry() {
        const active = getActiveRecord();
        if (!active) return false;
        const expiry = evaluateSnapshotExpiry(active, clock());
        if (expiry.requiresRefresh || expiry.adviceWithheld) {
            notifyTripDecisionWithheld(active, expiry);
            emit();
            return true;
        }
        return false;
    }

    return Object.freeze({
        getState: buildState,
        subscribe(fn) {
            listeners.add(fn);
            return () => listeners.delete(fn);
        },
        setRecheckRequestBuilder(fn) {
            builder = typeof fn === "function" ? fn : null;
        },
        reloadFromStorage() {
            readStorageReadOnly();
            return emit();
        },
        saveCurrentPlan,
        reopenPlan,
        recheckPlan,
        deletePlan,
        clearAllPlans,
        checkExpiry,
        destroy() {
            if (activeAbort) {
                try { activeAbort.abort(); } catch { /* ignore */ }
                activeAbort = null;
            }
            listeners.clear();
        },
    });
}

// ---------------------------------------------------------------------------
// DOM Rendering (`#plan-persistence-slot` inside Trip view)
// ---------------------------------------------------------------------------

function renderRevisionDiff(doc, diff) {
    if (!isPlainObject(diff)) return null;
    const box = el(doc, "div", null, {class: "pp-diff", "data-testid": "pp-revision-diff"});
    box.append(el(doc, "h5", "Revision diff vs prior decision"));
    const ul = el(doc, "ul", null, {class: "pp-diff-list"});

    if (Array.isArray(diff.explanation) && diff.explanation.length) {
        for (const line of diff.explanation) {
            ul.append(el(doc, "li", line));
        }
    }
    if (diff.cutoff_changed?.from_utc && diff.cutoff_changed?.to_utc) {
        ul.append(el(
            doc,
            "li",
            `Cutoff: ${formatUtcToStJohns(diff.cutoff_changed.from_utc)} → ${formatUtcToStJohns(diff.cutoff_changed.to_utc)}`,
        ));
    }
    if (diff.received_updates_delta) {
        const d = diff.received_updates_delta;
        if (d.signal_changed) {
            ul.append(el(doc, "li", `Signal changed: ${d.from_signal ?? "none"} → ${d.to_signal ?? "none"}`));
        }
        if (d.excluded_late_snapshot_ids?.length) {
            ul.append(el(doc, "li", `Late updates excluded: ${d.excluded_late_snapshot_ids.join(", ")}`));
        }
        if (d.expired_snapshot_ids?.length) {
            ul.append(el(doc, "li", `Expired snapshots excluded: ${d.expired_snapshot_ids.join(", ")}`));
        }
    }
    if (diff.action_changed?.changed) {
        ul.append(el(
            doc,
            "li",
            `Action changed: ${diff.action_changed.from_action} → ${diff.action_changed.to_action}`,
        ));
    }
    if (diff.drive_hours_delta && Number.isFinite(diff.drive_hours_delta.delta_hours) && diff.drive_hours_delta.delta_hours !== 0) {
        ul.append(el(
            doc,
            "li",
            `Drive hours: ${diff.drive_hours_delta.from_hours} h → ${diff.drive_hours_delta.to_hours} h`,
        ));
    }
    if (!ul.children.length) {
        ul.append(el(doc, "li", "No material field changes recorded."));
    }
    box.append(ul);
    return box;
}

function renderPanel(doc, host, controller, state, {planBinding = null, getSelection = () => null, getStage = () => "home_departure", setStage = () => {}} = {}) {
    host.replaceChildren();
    const section = el(doc, "section", null, {
        class: "pp-panel",
        id: "plan-persistence-panel",
        "aria-labelledby": "pp-title",
    });

    const head = el(doc, "div", null, {class: "pp-head"});
    head.append(el(doc, "h3", "Saved plans & recheck", {id: "pp-title"}));
    head.append(el(doc, "span", "Opt-in local · GPS session-only", {class: "pp-privacy-badge"}));
    section.append(head);

    section.append(el(
        doc,
        "p",
        "Precise GPS/origin location stays strictly in this session and is discarded on reload. " +
        "Clicking Save stores only redacted plan targets, constraints, and immutable decision history in local browser storage.",
        {class: "pp-privacy-note"},
    ));

    // Check if an unsaved GPS fix is currently active in session (either bound origin or map selection).
    const hasUnsavedGps = Boolean(
        planBinding?.getSessionCoordinates?.("origin") ||
        getSelection?.()?.origin === "device",
    );
    if (hasUnsavedGps) {
        section.append(el(
            doc,
            "p",
            "Active session GPS fix detected (unsaved — reloading discards it; saving redacts raw coordinates).",
            {class: "pp-session-gps-note", "data-testid": "pp-unsaved-gps"},
        ));
    }

    // Corrupt storage alert (NO silent fallback!).
    if (state.storageError) {
        const errBox = el(doc, "div", null, {class: "pp-error", role: "alert", "data-testid": "pp-storage-error"});
        errBox.append(el(doc, "p", state.storageError));
        const wipeBtn = el(doc, "button", "Clear corrupt storage", {
            type: "button",
            class: "pp-btn pp-btn-danger",
            id: "pp-clear-corrupt-btn",
        });
        wipeBtn.addEventListener("click", () => controller.clearAllPlans());
        errBox.append(wipeBtn);
        section.append(errBox);
    }

    // Opt-in Save controls.
    const saveRow = el(doc, "div", null, {class: "pp-save-row"});
    const labelInput = el(doc, "input", null, {
        type: "text",
        id: "pp-save-label",
        placeholder: "Plan label (optional, no coordinates)",
        maxlength: "100",
        "aria-label": "Saved plan label",
    });
    const saveBtn = el(doc, "button", "Save plan locally", {
        type: "button",
        class: "pp-btn pp-btn-primary",
        id: "pp-save-btn",
    });
    saveBtn.disabled = Boolean(state.storageError);
    saveBtn.addEventListener("click", () => {
        try {
            controller.saveCurrentPlan({
                label: labelInput.value.trim() || null,
                privacyNoticeAck: true,
            });
            labelInput.value = "";
        } catch {
            // error surfaced via state.lastError
        }
    });
    saveRow.append(labelInput, saveBtn);
    section.append(saveRow);

    if (state.lastError) {
        section.append(el(doc, "p", state.lastError, {
            class: "pp-error",
            role: "alert",
            "data-testid": "pp-error",
        }));
    }
    if (state.lastStatus) {
        section.append(el(doc, "p", state.lastStatus, {
            class: "pp-status",
            role: "status",
            "data-testid": "pp-status",
        }));
    }

    // Saved plans list.
    if (state.savedPlans.length > 0) {
        const listHead = el(doc, "div", null, {class: "pp-list-head"});
        listHead.append(el(doc, "h4", `Saved locally (${state.savedPlans.length})`));
        const clearAllBtn = el(doc, "button", "Clear all saved plans", {
            type: "button",
            class: "pp-btn pp-btn-danger pp-btn-sm",
            id: "pp-clear-all-btn",
        });
        clearAllBtn.addEventListener("click", () => controller.clearAllPlans());
        listHead.append(clearAllBtn);
        section.append(listHead);

        const ul = el(doc, "ul", null, {class: "pp-list", id: "pp-saved-list"});
        for (const item of state.savedPlans) {
            const li = el(doc, "li", null, {
                class: `pp-item${item.saved_plan_id === state.activePlanId ? " pp-item-active" : ""}`,
                "data-saved-plan-id": item.saved_plan_id,
                "data-expired": String(item.expiry.expired),
                "data-requires-refresh": String(item.expiry.requiresRefresh),
            });
            const meta = el(doc, "div", null, {class: "pp-item-meta"});
            meta.append(el(doc, "strong", item.label));
            const badgeText = item.expiry.expired
                ? "Expired · Refresh required"
                : item.expiry.requiresRefresh
                    ? "Refresh required"
                    : "Current snapshot";
            meta.append(el(doc, "span", badgeText, {
                class: `pp-badge ${item.expiry.requiresRefresh ? "pp-badge-warn" : "pp-badge-ok"}`,
            }));
            meta.append(el(doc, "span", `${item.evidence_kind} · ${item.revisionCount} rev`, {
                class: "pp-badge",
            }));
            li.append(meta);

            const targetId = item.plan?.event?.target_id ?? "unknown";
            const savedAt = item.saved_at_utc ? formatUtcToStJohns(item.saved_at_utc) : "Unknown";
            li.append(el(
                doc,
                "small",
                `Target: ${targetId} · Saved: ${savedAt}` +
                (item.requires_location_reconfirm ? " · Location redacted" : ""),
            ));

            const actions = el(doc, "div", null, {class: "pp-item-actions"});
            const reopenBtn = el(doc, "button", "Reopen", {
                type: "button",
                class: "pp-btn pp-btn-sm",
                "data-action": "reopen",
            });
            reopenBtn.addEventListener("click", () => controller.reopenPlan(item.saved_plan_id));

            const deleteBtn = el(doc, "button", "Delete saved plan", {
                type: "button",
                class: "pp-btn pp-btn-danger pp-btn-sm",
                "data-action": "delete",
            });
            deleteBtn.addEventListener("click", () => controller.deletePlan(item.saved_plan_id));

            actions.append(reopenBtn, deleteBtn);
            li.append(actions);
            ul.append(li);
        }
        section.append(ul);
    } else if (!state.storageError) {
        section.append(el(doc, "p", "No saved plans stored locally.", {
            class: "pp-empty",
            "data-testid": "pp-empty",
        }));
    }

    // Active reopened plan detail panel & expiry gate.
    if (state.activePlan) {
        const active = state.activePlan;
        const expiry = state.activeExpiry;
        const detail = el(doc, "section", null, {
            class: "pp-active",
            id: "pp-active-plan",
            "data-requires-refresh": String(Boolean(expiry?.requiresRefresh)),
            "data-advice-withheld": String(Boolean(expiry?.adviceWithheld)),
        });
        detail.append(el(doc, "h4", `Active saved plan: ${active.label}`));

        if (active.requires_location_reconfirm) {
            detail.append(el(
                doc,
                "p",
                "Location was session-only and was not saved. Re-confirm your origin on the map or select a public town before relying on travel times.",
                {class: "pp-reconfirm-note", "data-testid": "pp-location-reconfirm"},
            ));
        }

        // CRITICAL expiry gate: hide advice & departure CTA until explicit Refresh/Recheck!
        if (expiry?.adviceWithheld) {
            const gate = el(doc, "div", null, {
                class: "pp-expiry-gate",
                id: "pp-expiry-gate",
                role: "alert",
            });
            gate.append(el(doc, "strong", "Advice withheld — Refresh required"));
            gate.append(el(doc, "p", expiry.reason ?? "This saved snapshot is expired or stale."));
            const nextText = state.nextCheck?.local
                ? `Next useful weather check: ${state.nextCheck.local} (${state.nextCheck.utc})`
                : "Next useful weather check: unavailable until refreshed.";
            gate.append(el(doc, "p", nextText, {class: "pp-next-check", "data-testid": "pp-next-check"}));
            detail.append(gate);
        } else if (state.nextCheck?.local) {
            detail.append(el(
                doc,
                "p",
                `Next useful weather check: ${state.nextCheck.local} (${state.nextCheck.utc})`,
                {class: "pp-next-check", "data-testid": "pp-next-check"},
            ));
        }

        // Recheck controls wired to POST /avalon/v4/recompute (#846).
        const recheckRow = el(doc, "div", null, {class: "pp-recheck-row"});
        const stageSel = el(doc, "select", null, {
            id: "pp-recheck-stage",
            "aria-label": "Recheck stage",
        });
        for (const [val, lbl] of [
            ["home_departure", "Home departure"],
            ["parked_stop", "Legal parked stop"],
        ]) {
            const opt = el(doc, "option", lbl, {value: val});
            if (getStage() === val) opt.selected = true;
            stageSel.append(opt);
        }
        stageSel.addEventListener("change", () => setStage(stageSel.value));

        const recheckBtn = el(
            doc,
            "button",
            expiry?.requiresRefresh ? "Refresh / Recheck now" : "Recheck plan",
            {
                type: "button",
                class: "pp-btn pp-btn-primary",
                id: "pp-recheck-btn",
                disabled: state.rechecking ? "" : null,
            },
        );
        recheckBtn.addEventListener("click", () => {
            const st = stageSel.value;
            void controller.recheckPlan({
                savedPlanId: active.saved_plan_id,
                stage: st,
                locationStatus: st === "parked_stop" ? "legal_parked_stop" : "home",
            });
        });
        recheckRow.append(stageSel, recheckBtn);
        detail.append(recheckRow);

        // Immutable decision history chain (D0 -> D1 -> ...).
        if (state.decisionChain.length > 0) {
            const hist = el(doc, "div", null, {class: "pp-history", id: "pp-decision-history"});
            hist.append(el(doc, "h5", `Immutable decision history (${state.decisionChain.length})`));
            state.decisionChain.forEach((node, idx) => {
                const card = el(doc, "article", null, {
                    class: "pp-rev-card",
                    "data-revision-index": String(idx),
                    "data-decision-id": node.decision_id ?? "",
                });
                const cardHead = el(doc, "div", null, {class: "pp-rev-head"});
                cardHead.append(el(doc, "strong", `D${idx} · ${node.action ?? "abstain"}`));
                if (node.prior_decision_preserved) {
                    cardHead.append(el(doc, "span", "prior_decision_preserved", {
                        class: "pp-badge pp-badge-ok",
                        "data-testid": "pp-prior-preserved",
                    }));
                }
                if (node.has_simulation || node.evidence_kind === "simulation") {
                    cardHead.append(el(doc, "span", "Simulated", {class: "pp-badge pp-badge-warn"}));
                }
                card.append(cardHead);
                const cutoffLocal = node.decision_cutoff_utc
                    ? formatUtcToStJohns(node.decision_cutoff_utc)
                    : "Unavailable";
                card.append(el(
                    doc,
                    "small",
                    `ID: ${node.decision_id ?? "unassigned"} · Cutoff: ${cutoffLocal}` +
                    (node.signal ? ` · Signal: ${node.signal}` : "") +
                    (node.parent_decision_id ? ` · Parent: ${node.parent_decision_id}` : ""),
                ));
                if (node.revision_diff) {
                    const diffEl = renderRevisionDiff(doc, node.revision_diff);
                    if (diffEl) card.append(diffEl);
                }
                hist.append(card);
            });
            detail.append(hist);
        }

        detail.append(el(doc, "small", NON_PROBABILITY_NOTICE, {class: "pp-prob-note"}));
        section.append(detail);
    }

    host.append(section);
}

export function mountPlanPersistence({
    doc = document,
    win = window,
    planStore = win.AvalonPlanStore ?? null,
    planBinding = win.AvalonPlanBinding ?? null,
    tripDecision = win.AvalonTripDecision ?? null,
    storage = win.localStorage ?? null,
    fetchFn = win.fetch?.bind(win),
    recheckRequestBuilder = null,
} = {}) {
    const getSelection = () => win.AvalonSelection?.current?.() ?? null;
    const controller = createPlanPersistenceController({
        storage,
        fetchFn,
        clock: () => Date.now(),
        planStore,
        planBinding,
        getSelection,
        tripDecision,
        recheckRequestBuilder,
    });

    let currentStage = "home_departure";
    const render = () => {
        const slot = doc.getElementById("plan-persistence-slot");
        if (!slot) return;
        renderPanel(doc, slot, controller, controller.getState(), {
            planBinding,
            getSelection,
            getStage: () => currentStage,
            setStage: st => { currentStage = VALID_STAGES.includes(st) ? st : "home_departure"; },
        });
    };

    const unsubscribe = controller.subscribe(render);
    const onArticleChange = () => render();
    const onSelectionChange = () => render();
    const onVisibility = () => {
        if (!doc.hidden) controller.checkExpiry();
    };
    const onPageShow = () => controller.checkExpiry();

    doc.addEventListener("avalon:articlechange", onArticleChange);
    doc.addEventListener("avalon:selectionchange", onSelectionChange);
    doc.addEventListener("visibilitychange", onVisibility);
    win.addEventListener?.("pageshow", onPageShow);

    render();

    return Object.freeze({
        version: SAVED_PLANS_SCHEMA_VERSION,
        storageKey: SAVED_PLANS_STORAGE_KEY,
        controller,
        getState: () => controller.getState(),
        saveCurrentPlan: opts => controller.saveCurrentPlan(opts),
        reopenPlan: (id, opts) => controller.reopenPlan(id, opts),
        recheckPlan: opts => controller.recheckPlan(opts),
        deletePlan: id => controller.deletePlan(id),
        clearAllPlans: () => controller.clearAllPlans(),
        setRecheckRequestBuilder: fn => controller.setRecheckRequestBuilder(fn),
        refresh: () => {
            controller.checkExpiry();
            render();
        },
        destroy() {
            unsubscribe();
            doc.removeEventListener("avalon:articlechange", onArticleChange);
            doc.removeEventListener("avalon:selectionchange", onSelectionChange);
            doc.removeEventListener("visibilitychange", onVisibility);
            win.removeEventListener?.("pageshow", onPageShow);
            controller.destroy();
        },
    });
}
