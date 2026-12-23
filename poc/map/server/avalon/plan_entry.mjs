// "Plan an observation" entry point for the Avalon map app (M6.1.2 / #825).
// Emits validated avalon-observing-plan/v1 payloads via observing_plan.mjs,
// distinguishes upcoming / tonight / custom / explicit pinned-replay (#739),
// cancels and discards superseded in-flight requests (AbortController + monotonic
// sequence token + revision guard), and invalidates decisions across Map,
// Compare, and Trip whenever target, time, mode, or plan kind changes.
//
// Privacy & ADR 0001 / ADR 0002:
// - Joins on UTC; displays America/St_Johns with explicit zone/offset.
// - Never writes private coordinates, raw payloads, or session data to URLs,
//   logs, localStorage, sessionStorage, cookies, IndexedDB, or Cache Storage.
// - Never silently falls back to #739 pinned replay or fixtures.
// - Never emits uncalibrated trip-success probability claims.

import {
    DISPLAY_TIMEZONE,
    OBSERVING_METHODS,
    PLAN_SCHEMA_VERSION,
    TIMING_MODES,
    VIEW_NAMES,
    PlanValidationError,
    buildObservingPlan,
    checkDecisionBinding,
    createObservingPlanStore,
    parseLocalWallTime,
    toStJohnsDisplay,
} from "./observing_plan.mjs";

export const ENTRY_PLAN_KINDS = Object.freeze(["upcoming", "tonight", "custom", "pinned-replay"]);

export const PLAN_CATEGORIES = Object.freeze([
    Object.freeze({id: "all", label: "All categories"}),
    Object.freeze({id: "planet", label: "Planets"}),
    Object.freeze({id: "moon-dark-sky", label: "Moon / dark sky"}),
    Object.freeze({id: "eclipse", label: "Eclipses"}),
    Object.freeze({id: "radiant", label: "Meteor showers"}),
    Object.freeze({id: "field", label: "Deep sky / custom"}),
    Object.freeze({id: "brief", label: "Comets / occultations / passes"}),
    Object.freeze({id: "aurora", label: "Aurora"}),
]);

export const PINNED_REPLAY_739 = Object.freeze({
    issue: 739,
    pin_id: "wn3-360-lead-pin",
    source_receipt_utc: "2026-12-23T03:36:28.113539Z",
    expires_utc: "2026-12-30T03:22:10Z",
    explicit_selection: true,
});

export const NEGATIVE_REPLAY_CUTOFF_UTC = "2026-12-23T21:00:00Z";

export const DEFAULT_PUBLIC_SITES = Object.freeze([
    Object.freeze({id: "st-johns", label: "St. John's"}),
    Object.freeze({id: "whitbourne", label: "Whitbourne"}),
]);

// All entries reference repo-grounded public/synthetic records only.
// No raw provider payloads, private coordinates, or probability claims.
export const TARGET_CATALOGUE = Object.freeze([
    Object.freeze({
        id: "jupiter-jan-2027",
        label: "Jupiter (Jan 2027 reference)",
        category: "planet",
        event_class: "planet",
        target_id: "jupiter",
        supported_plan_kinds: Object.freeze(["upcoming", "custom"]),
        evidence_kind: "simulation",
        evidence_label: "Computed reference (no expiry)",
        summary: "Bundled JPL Horizons reference window from event_geometry.JANUARY. No expiry recorded, so freshness is explicitly stale.",
        default_interval: Object.freeze({
            start_utc: "2027-01-10T01:30:00Z",
            end_utc: "2027-01-10T02:00:00Z",
        }),
        default_cutoff_utc: "2027-01-10T00:00:00Z",
        default_return_deadline_utc: "2027-01-10T04:30:00Z",
        provider: Object.freeze({
            source_id: "jpl-horizons-reference",
            edition: "eop.261218.p270316",
            release_utc: "2026-12-18T00:00:00Z",
            receipt_utc: "2026-12-22T00:00:00Z",
            expires_utc: null,
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "moon-dark-sky-dec-2026",
        label: "Moon / dark sky (Dec 2026 retained)",
        category: "moon-dark-sky",
        event_class: "field",
        target_id: "moon",
        supported_plan_kinds: Object.freeze(["tonight", "upcoming", "custom"]),
        evidence_kind: "retained",
        evidence_label: "Retained computed reference",
        summary: "Bundled Horizons lunar reference window from event_geometry.DECEMBER with recorded retention expiry.",
        default_interval: Object.freeze({
            start_utc: "2026-12-23T00:00:00Z",
            end_utc: "2026-12-23T03:00:00Z",
        }),
        default_cutoff_utc: "2026-12-22T23:30:00Z",
        default_return_deadline_utc: "2026-12-23T05:00:00Z",
        provider: Object.freeze({
            source_id: "jpl-horizons-reference",
            edition: "december-retained-bundle",
            release_utc: "2026-12-22T18:00:00Z",
            receipt_utc: "2026-12-22T18:11:12Z",
            expires_utc: "2026-12-29T18:11:12Z",
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "solar-eclipse-sim",
        label: "Solar eclipse (synthetic contact fixture)",
        category: "eclipse",
        event_class: "eclipse",
        target_id: "solar-eclipse",
        supported_plan_kinds: Object.freeze(["upcoming", "custom"]),
        evidence_kind: "simulation",
        evidence_label: "Simulation (#709 fixture)",
        summary: "Synthetic solar disc contact fixture from event_catalogue.py; not a live eclipse prediction.",
        default_interval: Object.freeze({
            start_utc: "2026-12-24T17:58:00Z",
            end_utc: "2026-12-24T18:06:00Z",
        }),
        default_cutoff_utc: "2026-12-23T01:00:00Z",
        default_return_deadline_utc: "2026-12-24T20:00:00Z",
        provider: Object.freeze({
            source_id: "avalon-event-catalogue",
            edition: "fixture-v1-709",
            release_utc: null,
            receipt_utc: "2026-12-22T00:01:00Z",
            expires_utc: null,
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "lunar-eclipse-sim",
        label: "Lunar eclipse (synthetic contact fixture)",
        category: "eclipse",
        event_class: "eclipse",
        target_id: "lunar-eclipse",
        supported_plan_kinds: Object.freeze(["upcoming", "custom"]),
        evidence_kind: "simulation",
        evidence_label: "Simulation (#709 fixture)",
        summary: "Synthetic lunar phase contact fixture from event_catalogue.py; not a live eclipse prediction.",
        default_interval: Object.freeze({
            start_utc: "2026-12-24T17:58:00Z",
            end_utc: "2026-12-24T18:06:00Z",
        }),
        default_cutoff_utc: "2026-12-23T01:00:00Z",
        default_return_deadline_utc: "2026-12-24T20:00:00Z",
        provider: Object.freeze({
            source_id: "avalon-event-catalogue",
            edition: "fixture-v1-709",
            release_utc: null,
            receipt_utc: "2026-12-22T00:01:00Z",
            expires_utc: null,
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "meteor-radiant-sim",
        label: "Meteor shower radiant (synthetic fixture)",
        category: "radiant",
        event_class: "radiant",
        target_id: "radiant",
        supported_plan_kinds: Object.freeze(["upcoming", "custom"]),
        evidence_kind: "simulation",
        evidence_label: "Simulation (#711 fixture)",
        summary: "Synthetic meteor radiant activity window from event_catalogue.py.",
        default_interval: Object.freeze({
            start_utc: "2027-01-10T18:00:00Z",
            end_utc: "2027-01-11T06:00:00Z",
        }),
        default_cutoff_utc: "2027-01-09T21:00:00Z",
        default_return_deadline_utc: "2027-01-11T08:00:00Z",
        provider: Object.freeze({
            source_id: "avalon-event-catalogue",
            edition: "fixture-v1-711",
            release_utc: null,
            receipt_utc: "2027-01-09T21:00:00Z",
            expires_utc: null,
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "deep-sky-field-sim",
        label: "Deep sky field (synthetic fixture)",
        category: "field",
        event_class: "field",
        target_id: "field",
        supported_plan_kinds: Object.freeze(["upcoming", "tonight", "custom"]),
        evidence_kind: "simulation",
        evidence_label: "Simulation (#711 fixture)",
        summary: "Synthetic catalogue field from event_catalogue.py; no calibrated sky brightness claim.",
        default_interval: Object.freeze({
            start_utc: "2027-01-10T00:00:00Z",
            end_utc: "2027-01-10T04:00:00Z",
        }),
        default_cutoff_utc: "2027-01-09T21:00:00Z",
        default_return_deadline_utc: "2027-01-10T06:00:00Z",
        provider: Object.freeze({
            source_id: "avalon-event-catalogue",
            edition: "fixture-v1-711",
            release_utc: null,
            receipt_utc: "2027-01-09T21:00:00Z",
            expires_utc: null,
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "comet-sim",
        label: "Comet (synthetic orbit fixture)",
        category: "brief",
        event_class: "comet",
        target_id: "comet",
        supported_plan_kinds: Object.freeze(["upcoming", "custom"]),
        evidence_kind: "simulation",
        evidence_label: "Simulation (#711 fixture)",
        summary: "Synthetic comet window from event_catalogue.py.",
        default_interval: Object.freeze({
            start_utc: "2027-01-10T00:00:00Z",
            end_utc: "2027-01-10T03:00:00Z",
        }),
        default_cutoff_utc: "2027-01-09T21:00:00Z",
        default_return_deadline_utc: "2027-01-10T05:00:00Z",
        provider: Object.freeze({
            source_id: "avalon-event-catalogue",
            edition: "fixture-v1-711",
            release_utc: null,
            receipt_utc: "2027-01-09T21:00:00Z",
            expires_utc: null,
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "occultation-sim",
        label: "Occultation (synthetic shadow fixture)",
        category: "brief",
        event_class: "occultation",
        target_id: "occultation",
        supported_plan_kinds: Object.freeze(["upcoming", "custom"]),
        evidence_kind: "simulation",
        evidence_label: "Simulation (#712 fixture)",
        summary: "Synthetic star occultation shadow realization from event_catalogue.py.",
        default_interval: Object.freeze({
            start_utc: "2027-01-10T01:00:00Z",
            end_utc: "2027-01-10T02:00:00Z",
        }),
        default_cutoff_utc: "2027-01-10T00:00:00Z",
        default_return_deadline_utc: "2027-01-10T04:00:00Z",
        provider: Object.freeze({
            source_id: "avalon-event-catalogue",
            edition: "fixture-v1-712",
            release_utc: null,
            receipt_utc: "2027-01-10T00:00:00Z",
            expires_utc: null,
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "illuminated-pass-sim",
        label: "Illuminated pass (synthetic fixture)",
        category: "brief",
        event_class: "illuminated-pass",
        target_id: "illuminated-pass",
        supported_plan_kinds: Object.freeze(["upcoming", "custom"]),
        evidence_kind: "simulation",
        evidence_label: "Simulation (#712 fixture)",
        summary: "Synthetic illuminated satellite pass from event_catalogue.py.",
        default_interval: Object.freeze({
            start_utc: "2027-01-10T01:20:00Z",
            end_utc: "2027-01-10T01:22:00Z",
        }),
        default_cutoff_utc: "2027-01-10T00:30:00Z",
        default_return_deadline_utc: "2027-01-10T03:00:00Z",
        provider: Object.freeze({
            source_id: "avalon-event-catalogue",
            edition: "fixture-v1-712",
            release_utc: null,
            receipt_utc: "2027-01-10T00:00:00Z",
            expires_utc: null,
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "aurora-retained",
        label: "Aurora (Dec 2026 retained)",
        category: "aurora",
        event_class: "aurora",
        target_id: "aurora",
        supported_plan_kinds: Object.freeze(["tonight", "upcoming", "custom"]),
        evidence_kind: "retained",
        evidence_label: "Retained reference (no expiry)",
        summary: "Retained aurora sightline reference from event_catalogue.AURORA_RETAINED; missing expiry is surfaced explicitly.",
        default_interval: Object.freeze({
            start_utc: "2026-12-22T16:25:00Z",
            end_utc: "2026-12-22T17:25:00Z",
        }),
        default_cutoff_utc: "2026-12-22T15:10:00Z",
        default_return_deadline_utc: "2026-12-22T19:00:00Z",
        provider: Object.freeze({
            source_id: "ovation-retained-reference",
            edition: "ovation-2026-12-22",
            release_utc: null,
            receipt_utc: "2026-12-22T15:10:00Z",
            expires_utc: null,
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "jupiter-replay-739",
        label: "Pinned #739 replay · WeatherNext 3 (St. John's / Whitbourne)",
        category: "planet",
        event_class: "planet",
        target_id: "jupiter",
        supported_plan_kinds: Object.freeze(["pinned-replay"]),
        evidence_kind: "retained",
        evidence_label: "Retained pinned replay (#739)",
        summary: "Explicitly opt-in M5 #739 WeatherNext 3 360-lead replay snapshot (not live weather; never silently selected).",
        default_interval: Object.freeze({
            start_utc: "2026-12-23T21:00:00Z",
            end_utc: "2026-12-23T23:00:00Z",
        }),
        default_cutoff_utc: NEGATIVE_REPLAY_CUTOFF_UTC,
        default_return_deadline_utc: "2026-12-24T04:30:00Z",
        provider: Object.freeze({
            source_id: "weathernext-3",
            edition: "wn3-rev-739",
            release_utc: "2026-12-22T18:00:00Z",
            receipt_utc: "2026-12-23T03:36:28.113539Z",
            expires_utc: "2026-12-30T03:22:10Z",
            content_sha256: null,
        }),
    }),
    Object.freeze({
        id: "missing-provider-check",
        label: "Unavailable provider check (negative fixture)",
        category: "field",
        event_class: "custom",
        target_id: "unavailable-target",
        supported_plan_kinds: Object.freeze(["upcoming", "tonight", "custom"]),
        evidence_kind: "unknown",
        evidence_label: "Unavailable (no provider receipt)",
        summary: "Negative check with missing receipt, edition, and expiry. Must stay unavailable without silent fallback to #739 replay.",
        default_interval: Object.freeze({
            start_utc: "2026-12-23T21:00:00Z",
            end_utc: "2026-12-23T23:00:00Z",
        }),
        default_cutoff_utc: NEGATIVE_REPLAY_CUTOFF_UTC,
        default_return_deadline_utc: "2026-12-24T04:30:00Z",
        provider: Object.freeze({
            source_id: "unavailable-provider",
            edition: null,
            release_utc: null,
            receipt_utc: null,
            expires_utc: null,
            content_sha256: null,
        }),
    }),
]);

export function filterTargets({query = "", category = "all", planKind = null} = {}) {
    const q = String(query ?? "").trim().toLowerCase();
    return TARGET_CATALOGUE.filter(item => {
        if (planKind && !item.supported_plan_kinds.includes(planKind)) return false;
        if (category && category !== "all" && item.category !== category) return false;
        if (!q) return true;
        return [
            item.id,
            item.label,
            item.target_id,
            item.event_class,
            item.category,
            item.evidence_label,
            item.summary,
        ].some(field => String(field).toLowerCase().includes(q));
    });
}

function sanitizeId(value, fallback = "custom-target") {
    const cleaned = String(value ?? "")
        .trim()
        .toLowerCase()
        .replace(/[^a-z0-9._:-]+/g, "-")
        .replace(/^-+|-+$/g, "")
        .slice(0, 64);
    return cleaned && /^[a-z0-9]/.test(cleaned) ? cleaned : fallback;
}

function normalizeInstantInput(raw, label) {
    const trimmed = String(raw ?? "").trim();
    if (!trimmed) {
        throw new PlanValidationError("missing_timestamp", `'${label}' is required.`);
    }
    // Reject naive local wall times with seconds directly via parseLocalWallTime
    // so ambiguous DST fall-back / nonexistent spring-forward times fail explicitly.
    const hasOffset = /(?:Z|z|[+-]\d{2}:\d{2})$/.test(trimmed);
    const expanded = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(trimmed)
        ? `${trimmed}:00`
        : trimmed;
    const micros = parseLocalWallTime(hasOffset ? expanded : expanded, DISPLAY_TIMEZONE, label);
    const ms = Number(micros / 1000n);
    const subMs = Number((micros < 0n ? -micros : micros) % 1000n);
    const dt = new Date(ms);
    const pad = (n, w = 2) => String(n).padStart(w, "0");
    const base = `${pad(dt.getUTCFullYear(), 4)}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())}` +
        `T${pad(dt.getUTCHours())}:${pad(dt.getUTCMinutes())}:${pad(dt.getUTCSeconds())}`;
    const rem = dt.getUTCMilliseconds() * 1000 + subMs;
    return rem === 0 ? `${base}Z` : `${base}.${String(rem).padStart(6, "0").replace(/0+$/, "")}Z`;
}

export function formatLocalSummary(utcIso) {
    try {
        const local = toStJohnsDisplay(utcIso);
        return `${local.iso} (${local.zone})`;
    } catch {
        return "Invalid time";
    }
}

export function buildRawPlanFromEntry({
    planKind,
    targetEntry = null,
    customTargetId = "",
    startUtc,
    endUtc,
    cutoffUtc,
    returnDeadlineUtc = undefined,
    method = "visual",
    timingMode = "continuous",
    minimumContinuousSeconds = 600,
    scheduledExposureSeconds = null,
    originSiteId = undefined,
    candidateSiteIds = undefined,
    mapPinSiteId = undefined,
    observer = null,
    constraints = null,
    explicitReplayConfirmed = false,
    replayRef = null,
    planId = null,
} = {}) {
    if (!ENTRY_PLAN_KINDS.includes(planKind)) {
        throw new PlanValidationError(
            "invalid_plan_kind",
            `Plan kind must be one of: ${ENTRY_PLAN_KINDS.join(", ")}.`,
        );
    }
    if (!OBSERVING_METHODS.includes(method)) {
        throw new PlanValidationError(
            "invalid_observing_method",
            `Observing mode must be one of: ${OBSERVING_METHODS.join(", ")}.`,
        );
    }
    if (!TIMING_MODES.includes(timingMode)) {
        throw new PlanValidationError(
            "invalid_timing_mode",
            `Timing mode must be one of: ${TIMING_MODES.join(", ")}.`,
        );
    }

    const isReplay = planKind === "pinned-replay";
    if (isReplay && explicitReplayConfirmed !== true) {
        throw new PlanValidationError(
            "implicit_replay_forbidden",
            "Pinned #739 replay requires explicit opt-in confirmation; silent replay loading is disabled.",
        );
    }
    if (!isReplay && replayRef !== null) {
        throw new PlanValidationError(
            "unexpected_replay_ref",
            `Plan kind '${planKind}' cannot carry a pinned replay reference.`,
        );
    }
    if (!isReplay && targetEntry && !targetEntry.supported_plan_kinds.includes(planKind)) {
        throw new PlanValidationError(
            "replay_target_requires_opt_in",
            `Target '${targetEntry.label}' is a pinned replay record and requires plan kind 'pinned-replay' with explicit opt-in.`,
        );
    }

    let event;
    if (targetEntry) {
        event = {
            event_id: targetEntry.id,
            event_class: targetEntry.event_class,
            target_id: targetEntry.target_id,
            evidence_kind: targetEntry.evidence_kind,
            provider: {...targetEntry.provider},
        };
    } else if (planKind === "custom" && String(customTargetId ?? "").trim()) {
        const cleanTarget = sanitizeId(customTargetId, "custom-target");
        event = {
            event_id: `custom-${cleanTarget}`,
            event_class: "custom",
            target_id: cleanTarget,
            evidence_kind: "unknown",
            provider: {
                source_id: "user-custom-target",
                edition: null,
                release_utc: null,
                receipt_utc: null,
                expires_utc: null,
                content_sha256: null,
            },
        };
    } else {
        throw new PlanValidationError("missing_target", "Select a target or enter a custom target ID.");
    }

    const normStart = normalizeInstantInput(startUtc, "start_utc");
    const normEnd = normalizeInstantInput(endUtc, "end_utc");
    const normCutoff = normalizeInstantInput(cutoffUtc, "cutoff_utc");
    const hasExplicitReturn = returnDeadlineUtc !== undefined;
    const hasExplicitOrigin = originSiteId !== undefined && originSiteId !== null;
    const hasExplicitCandidates = candidateSiteIds !== undefined;
    const hasExplicitMapPin = mapPinSiteId !== undefined;
    const useBaseObserver = Boolean(observer && typeof observer === "object");

    let resolvedObserver;
    if (useBaseObserver && !hasExplicitOrigin && !hasExplicitCandidates && !hasExplicitMapPin) {
        resolvedObserver = {
            origin_ref: structuredClone(observer.origin_ref),
            candidate_site_ids: [...observer.candidate_site_ids],
            map_pin_ref: observer.map_pin_ref === null ? null : structuredClone(observer.map_pin_ref),
            display_timezone: DISPLAY_TIMEZONE,
        };
    } else {
        const baseOriginRef = useBaseObserver && observer.origin_ref && !hasExplicitOrigin
            ? structuredClone(observer.origin_ref)
            : (() => {
                const originEntry = DEFAULT_PUBLIC_SITES.find(s => s.id === (originSiteId ?? "st-johns")) ?? DEFAULT_PUBLIC_SITES[0];
                return {
                    kind: "public-site",
                    id: originEntry.id,
                    label: originEntry.label,
                    private_coordinates_redacted: true,
                };
            })();
        const baseCandidates = hasExplicitCandidates
            ? [...new Set(
                (Array.isArray(candidateSiteIds) ? candidateSiteIds : ["st-johns", "whitbourne"])
                    .filter(id => DEFAULT_PUBLIC_SITES.some(s => s.id === id)),
            )]
            : (useBaseObserver && Array.isArray(observer.candidate_site_ids)
                ? [...observer.candidate_site_ids]
                : ["st-johns", "whitbourne"]);
        if (!baseCandidates.length) baseCandidates.push("st-johns", "whitbourne");
        const baseMapPin = hasExplicitMapPin
            ? (mapPinSiteId === null
                ? null
                : {kind: "public-site", ref_id: DEFAULT_PUBLIC_SITES.some(s => s.id === mapPinSiteId) ? mapPinSiteId : baseCandidates[0]})
            : (useBaseObserver && Object.hasOwn(observer, "map_pin_ref")
                ? (observer.map_pin_ref === null ? null : structuredClone(observer.map_pin_ref))
                : {kind: "public-site", ref_id: "whitbourne"});
        const mergedCandidates = [...new Set(
            hasExplicitOrigin && !hasExplicitCandidates && baseOriginRef.kind === "public-site"
                ? [baseOriginRef.id, ...baseCandidates.filter(id => DEFAULT_PUBLIC_SITES.some(s => s.id === id) || id === baseMapPin?.ref_id)]
                : baseCandidates,
        )];
        if (!mergedCandidates.length) mergedCandidates.push("st-johns", "whitbourne");
        resolvedObserver = {
            origin_ref: baseOriginRef,
            candidate_site_ids: mergedCandidates,
            map_pin_ref: baseMapPin,
            display_timezone: DISPLAY_TIMEZONE,
        };
    }

    let resolvedConstraints;
    if (constraints && typeof constraints === "object") {
        resolvedConstraints = structuredClone(constraints);
        if (hasExplicitReturn) {
            resolvedConstraints.return_deadline_utc = returnDeadlineUtc
                ? normalizeInstantInput(returnDeadlineUtc, "return_deadline_utc")
                : null;
        } else if (resolvedConstraints.return_deadline_utc !== null &&
            resolvedConstraints.return_deadline_utc !== undefined) {
            const cutoffMicros = parseLocalWallTime(normCutoff, DISPLAY_TIMEZONE, "cutoff_utc");
            const existingReturnMicros = parseLocalWallTime(
                resolvedConstraints.return_deadline_utc,
                DISPLAY_TIMEZONE,
                "return_deadline_utc",
            );
            if (existingReturnMicros < cutoffMicros) {
                resolvedConstraints.return_deadline_utc = null;
            }
        }
    } else {
        const normReturn = returnDeadlineUtc ? normalizeInstantInput(returnDeadlineUtc, "return_deadline_utc") : null;
        resolvedConstraints = {
            setup_minutes: 15,
            pack_up_minutes: 10,
            cooldown_minutes: 0,
            max_outbound_drive_seconds: 3600,
            preferred_round_trip_drive_hours: 1,
            return_deadline_utc: normReturn,
            darkness_preference: "astronomical",
            min_horizon_clearance_deg: 15,
            switch_hurdle: 0.15,
            prices: {drive: 0.08, excess: 0, wait: 0, regret: 0},
            legacy_sensitivity: {strictness: 1, goal_minutes: 20, delay_weight: 0},
        };
    }

    const resolvedPlanId = planId
        ? sanitizeId(planId, "avalon-plan")
        : `avalon-${planKind}-${sanitizeId(event.target_id, "target")}`;

    const minCont = Number(minimumContinuousSeconds);
    const schedSec = timingMode === "scheduled" ? Number(scheduledExposureSeconds) : null;

    return {
        schema_version: PLAN_SCHEMA_VERSION,
        plan_id: resolvedPlanId,
        plan_kind: planKind,
        replay_ref: isReplay ? {...(replayRef ?? PINNED_REPLAY_739), explicit_selection: true} : null,
        event,
        observer: resolvedObserver,
        observing_mode: {
            method,
            timing_mode: timingMode,
            minimum_continuous_seconds: Number.isFinite(minCont) && minCont > 0 ? minCont : 600,
            scheduled_exposure_seconds: schedSec,
            band: method === "visual" ? "visible" : null,
            path_models: ["stationary", "advected", "advected-wide", "strips"],
        },
        interval: {
            start_utc: normStart,
            end_utc: normEnd,
            display_timezone: DISPLAY_TIMEZONE,
        },
        decision_cutoff: {
            cutoff_utc: normCutoff,
        },
        constraints: resolvedConstraints,
    };
}

function defaultViewStatuses(status = "unavailable", reason = "plan_not_applied") {
    return Object.fromEntries(
        VIEW_NAMES.map(view => [
            view,
            {status, reason, bound_revision: null, decision_id: null},
        ]),
    );
}

/**
 * Headless controller coordinating createObservingPlanStore(), AbortController
 * cancellation, monotonic request sequence gating, and cross-view invalidation.
 */
export function createPlanController({
    fetchFn = (...args) => globalThis.fetch(...args),
    validateUrl = "/avalon/observing-plan/validate",
    eventTarget = typeof document !== "undefined" ? document : new EventTarget(),
    nowProvider = () => new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
    store = createObservingPlanStore(),
} = {}) {
    let requestSeq = 0;
    let activeRequestId = 0;
    let activeAbort = null;
    let status = "idle"; // idle | loading | validated | unavailable | stale | expired | error
    let statusMessage = "No observing plan applied yet.";
    let lastReceiptAudit = null;
    let lastError = null;
    let cancelledCount = 0;
    let ignoredCount = 0;
    let lastIgnored = null;
    let viewStatuses = defaultViewStatuses("unavailable", "plan_not_applied");
    const listeners = new Set();

    function snapshot() {
        const plan = store.current();
        return {
            status,
            statusMessage,
            plan,
            revision: plan?.revision ?? null,
            activeRequestId,
            cancelledCount,
            ignoredCount,
            lastIgnored: lastIgnored ? {...lastIgnored} : null,
            lastReceiptAudit: lastReceiptAudit ? structuredClone(lastReceiptAudit) : null,
            lastError: lastError ? {...lastError} : null,
            views: structuredClone(viewStatuses),
            decisions: Object.fromEntries(VIEW_NAMES.map(v => [v, store.getViewDecision(v)])),
            silentFallbackPermitted: false,
            probabilityClaimStatus: plan?.evidence_state.probability_claim_status ?? "uncalibrated-withheld",
        };
    }

    function emit(eventName = "avalon:planchange", extra = {}) {
        const state = snapshot();
        for (const fn of [...listeners]) fn(state, extra);
        if (eventTarget && typeof eventTarget.dispatchEvent === "function" && typeof CustomEvent === "function") {
            eventTarget.dispatchEvent(new CustomEvent(eventName, {detail: {...state, ...extra}}));
        }
    }

    function syncViewsFromPlan(plan, changed = [], forceReason = null) {
        const next = {};
        for (const view of VIEW_NAMES) {
            const pv = plan.evidence_state.views[view];
            const bound = store.getViewDecision(view);
            next[view] = {
                status: forceReason ? "unavailable" : (bound ? "fresh" : pv.status),
                reason: forceReason ?? (bound ? null : (pv.invalidated_reason ?? null)),
                changed_fields: changed,
                bound_revision: bound?.revision ?? pv.bound_revision,
                decision_id: bound?.decision_id ?? null,
            };
        }
        viewStatuses = next;
    }

    function cancelPending(reason = "cancelled") {
        if (activeAbort) {
            const abortCtrl = activeAbort;
            activeAbort = null;
            cancelledCount += 1;
            abortCtrl.abort(new DOMException(reason, "AbortError"));
            activeRequestId = ++requestSeq;
            return true;
        }
        return false;
    }

    function bindViewDecision(view, {revision, decisionId, payload = null}) {
        const entry = store.bindDecision(view, {revision, decisionId, payload});
        const plan = store.current();
        syncViewsFromPlan(plan);
        emit("avalon:planchange", {boundView: view, decisionId});
        return entry;
    }

    function clearPlan(reason = "plan_cleared") {
        cancelPending(reason);
        status = "idle";
        statusMessage = "Observing plan cleared. Previous decisions invalidated.";
        lastReceiptAudit = null;
        lastError = null;
        viewStatuses = defaultViewStatuses("invalidated", reason);
        emit("avalon:planinvalidated", {reason, changedFields: ["cleared"]});
        return snapshot();
    }

    async function applySelection(selectionInput, {nowUtc = null, receipts = null} = {}) {
        const prev = store.current();
        const effectiveNow = nowUtc ?? selectionInput?.cutoffUtc ?? nowProvider();

        // Build & validate locally first so invalid wall times or implicit replay
        // attempts are rejected explicitly without sending bad data or falling back.
        let rawPlan;
        try {
            rawPlan = buildRawPlanFromEntry({
                ...selectionInput,
                observer: selectionInput?.observer ?? prev?.observer ?? null,
                constraints: selectionInput?.constraints ?? prev?.constraints ?? null,
            });
            // Local dry-run check ensures schema/interval/cutoff invariants hold before
            // mutating the store or aborting a valid request.
            buildObservingPlan(rawPlan, {nowUtc: effectiveNow, receipts, previousPlan: prev});
        } catch (err) {
            lastError = {
                code: err?.code ?? "invalid_plan",
                message: err?.message ?? String(err),
            };
            status = "error";
            statusMessage = lastError.message;
            emit("avalon:planerror", {error: lastError});
            return {ok: false, error: lastError, state: snapshot()};
        }

        // Cancel any previous in-flight request BEFORE committing the new revision.
        if (activeAbort) {
            const oldAbort = activeAbort;
            activeAbort = null;
            cancelledCount += 1;
            oldAbort.abort(new DOMException("Superseded by newer selection", "AbortError"));
        }

        const seq = ++requestSeq;
        activeRequestId = seq;
        const abortCtrl = new AbortController();
        activeAbort = abortCtrl;
        lastError = null;
        lastReceiptAudit = null;

        // Immediately advance the store and invalidate Map, Compare, and Trip decisions.
        const committed = store.update(rawPlan, {nowUtc: effectiveNow, receipts});
        const changed = prev && prev.revision !== committed.revision
            ? VIEW_NAMES.flatMap(v => committed.evidence_state.views[v].changed_fields)
            : [];
        const uniqueChanged = [...new Set(changed)].sort();
        syncViewsFromPlan(committed, uniqueChanged);

        status = "loading";
        statusMessage = `Validating ${committed.event.target_id} (${committed.plan_kind})… previous decisions invalidated.`;
        emit("avalon:planinvalidated", {
            seq,
            previousRevision: prev?.revision ?? null,
            revision: committed.revision,
            changedFields: uniqueChanged,
        });

        let response;
        try {
            response = await fetchFn(validateUrl, {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({
                    plan: rawPlan,
                    now_utc: effectiveNow,
                    ...(receipts !== null ? {receipts} : {}),
                }),
                signal: abortCtrl.signal,
            });
        } catch (err) {
            if (seq !== activeRequestId || abortCtrl.signal.aborted) {
                ignoredCount += 1;
                lastIgnored = {
                    seq,
                    target_id: rawPlan.event.target_id,
                    revision: committed.revision,
                    reason: err?.name === "AbortError" ? "aborted" : "superseded",
                };
                return {ok: false, ignored: true, reason: lastIgnored.reason, seq, state: snapshot()};
            }
            activeAbort = null;
            const reason = "validation_transport_unavailable";
            lastError = {code: reason, message: "Observing plan validation unavailable. No silent fallback applied."};
            status = "unavailable";
            statusMessage = lastError.message;
            syncViewsFromPlan(committed, uniqueChanged, reason);
            emit("avalon:planchange", {seq, error: lastError});
            return {ok: false, unavailable: true, error: lastError, seq, state: snapshot()};
        }

        let body;
        try {
            body = await response.json();
        } catch {
            body = null;
        }

        // CRITICAL STALE-RESPONSE GUARD:
        // Even if the transport ignored AbortSignal and resolved out of order
        // (target A started first, target B selected & resolved, then target A arrives),
        // seq !== activeRequestId MUST discard target A unconditionally.
        if (seq !== activeRequestId || abortCtrl.signal.aborted) {
            ignoredCount += 1;
            lastIgnored = {
                seq,
                target_id: rawPlan.event.target_id,
                revision: body?.plan?.revision ?? committed.revision,
                reason: "superseded_response",
            };
            return {ok: false, ignored: true, reason: "superseded_response", seq, state: snapshot()};
        }
        activeAbort = null;

        if (!response.ok || body?.status !== "valid" || !body?.plan) {
            const code = body?.code ?? "validation_rejected";
            const message = body?.message ?? `Validation failed (HTTP ${response.status}). No silent fallback applied.`;
            lastError = {code, message};
            status = "unavailable";
            statusMessage = message;
            syncViewsFromPlan(committed, uniqueChanged, code);
            emit("avalon:planchange", {seq, error: lastError});
            return {ok: false, unavailable: true, error: lastError, seq, state: snapshot()};
        }

        const serverPlan = body.plan;
        if (serverPlan.revision !== committed.revision) {
            ignoredCount += 1;
            lastIgnored = {
                seq,
                target_id: rawPlan.event.target_id,
                revision: serverPlan.revision,
                reason: "revision_mismatch",
            };
            return {ok: false, ignored: true, reason: "revision_mismatch", seq, state: snapshot()};
        }

        lastReceiptAudit = body.receipt_audit ?? null;
        const evStatus = serverPlan.evidence_state.status;
        if (evStatus === "unavailable" || evStatus === "expired" || evStatus === "stale") {
            const reasons = [
                ...serverPlan.evidence_state.unavailable_reasons,
                ...serverPlan.decision_cutoff.stale_reasons,
            ];
            const uniqueReasons = [...new Set(reasons)];
            status = evStatus;
            statusMessage = `${serverPlan.event.target_id} marked ${evStatus} (${uniqueReasons.join(", ") || "no eligible evidence"}). No silent fallback applied.`;
            syncViewsFromPlan(serverPlan, uniqueChanged, uniqueReasons[0] ?? evStatus);
        } else {
            status = "validated";
            statusMessage = `${serverPlan.event.target_id} (${serverPlan.plan_kind}) validated · ${serverPlan.event.evidence_kind} evidence · revision ${serverPlan.revision.slice(0, 12)}.`;
            syncViewsFromPlan(serverPlan, uniqueChanged);
        }

        emit("avalon:planchange", {seq, revision: serverPlan.revision, receiptAudit: lastReceiptAudit});
        return {
            ok: true,
            ignored: false,
            seq,
            plan: serverPlan,
            receiptAudit: lastReceiptAudit,
            state: snapshot(),
        };
    }

    function checkViewBinding(view, {decisionRevision, decisionId = null}) {
        const plan = store.current();
        if (!plan) {
            return {
                valid: false,
                view,
                status: "unavailable",
                reason: "no_active_plan",
                active_revision: null,
                decision_revision: decisionRevision ?? null,
                decision_id: decisionId,
            };
        }
        return checkDecisionBinding(plan, {view, decisionRevision, decisionId});
    }

    function subscribe(listener) {
        if (typeof listener !== "function") throw new TypeError("Expected plan controller listener function");
        listeners.add(listener);
        return () => listeners.delete(listener);
    }

    return Object.freeze({
        store,
        applySelection,
        bindViewDecision,
        cancelPending,
        checkViewBinding,
        clearPlan,
        getState: snapshot,
        subscribe,
    });
}

function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        if (k === "textContent") node.textContent = v;
        else if (k === "className") node.className = v;
        else if (k === "checked" || k === "disabled" || k === "selected" || k === "required" || k === "hidden") {
            node[k] = Boolean(v);
        } else {
            node.setAttribute(k, String(v));
        }
    }
    for (const child of children) {
        if (child !== null && child !== undefined) node.append(child);
    }
    return node;
}

/**
 * Mount the accessible "Plan an observation" entry point into the Avalon app.
 * Uses a native <dialog> opened via showModal(), stores zero data in browser
 * persistence, and exposes window.AvalonPlan for Map/Compare/Trip consumers.
 */
export function mountPlanEntry({
    root = document.body,
    triggerParent = null,
    store = undefined,
    controller = createPlanController(store ? {store} : {}),
    onInvalidate = null,
} = {}) {
    // Persistent entry bar (outside <header> and <article> so existing shell.js
    // header links and Trip's article.firstElementChild (#trip-v4-slot) are untouched).
    const bar = el("section", {
        id: "plan-entry-bar",
        className: "plan-entry-bar",
        "aria-label": "Observation plan",
    });
    const openBtn = el("button", {
        type: "button",
        id: "plan-entry-open",
        className: "plan-entry-open",
        "aria-controls": "plan-entry-dialog",
        "aria-expanded": "false",
        textContent: "Plan an observation",
    });
    const statusChip = el("span", {
        id: "plan-entry-chip",
        className: "plan-entry-chip",
        role: "status",
        "aria-live": "polite",
        textContent: "No plan selected",
    });
    const viewsChip = el("span", {
        id: "plan-entry-views-chip",
        className: "plan-entry-views-chip",
        hidden: true,
    });
    bar.append(openBtn, statusChip, viewsChip);

    if (triggerParent) triggerParent.append(bar);
    else {
        const header = root.querySelector("header");
        if (header) header.after(bar);
        else root.prepend(bar);
    }

    // Native <dialog> — no role="dialog", aria-modal, or manual focus trap.
    const dialog = el("dialog", {
        id: "plan-entry-dialog",
        className: "plan-entry-dialog",
        "aria-labelledby": "plan-entry-title",
    });

    const title = el("h1", {id: "plan-entry-title", textContent: "Plan an observation"});
    const closeBtn = el("button", {type: "button", "data-plan-close": "", textContent: "Close"});
    const headerRow = el("div", {className: "plan-entry-head"}, [title, closeBtn]);

    const notice = el("p", {
        className: "plan-entry-notice",
        textContent: "Times join on UTC and display in America/St_Johns. Missing, stale, or expired inputs stay unavailable — never a silent fallback to #739 replay or uncalibrated probabilities.",
    });

    const form = el("form", {id: "plan-entry-form", className: "plan-entry-form", novalidate: "novalidate"});

    // 1. Plan kind selector
    const planKindSelect = el("select", {id: "plan-kind", name: "plan_kind"}, [
        el("option", {value: "upcoming", textContent: "Upcoming event"}),
        el("option", {value: "tonight", textContent: "Tonight (local window)"}),
        el("option", {value: "custom", textContent: "Custom target & window"}),
        el("option", {value: "pinned-replay", textContent: "Explicit pinned replay (#739)"}),
    ]);

    // 2. Observer mode controls
    const methodSelect = el("select", {id: "plan-method", name: "method"}, [
        el("option", {value: "visual", textContent: "Visual"}),
        el("option", {value: "camera", textContent: "Camera"}),
        el("option", {value: "telescope", textContent: "Telescope"}),
    ]);
    const timingSelect = el("select", {id: "plan-timing-mode", name: "timing_mode"}, [
        el("option", {value: "continuous", textContent: "Continuous"}),
        el("option", {value: "scheduled", textContent: "Scheduled exposure"}),
    ]);
    const minContInput = el("input", {
        id: "plan-min-continuous", name: "minimum_continuous_seconds",
        type: "number", min: "1", step: "1", value: "600",
    });
    const schedInput = el("input", {
        id: "plan-scheduled-exposure", name: "scheduled_exposure_seconds",
        type: "number", min: "1", step: "1", value: "60",
    });
    const schedWrap = el("label", {hidden: true}, ["Scheduled exposure (s)", schedInput]);

    // 3. Search & category filter
    const searchInput = el("input", {
        id: "plan-search", name: "search", type: "search",
        placeholder: "Search targets, classes, or sources…", autofocus: "",
    });
    const categorySelect = el("select", {id: "plan-category", name: "category"},
        PLAN_CATEGORIES.map(c => el("option", {value: c.id, textContent: c.label})),
    );
    const matchCount = el("p", {id: "plan-match-count", className: "plan-entry-meta", role: "status"});
    const targetList = el("fieldset", {id: "plan-target-list", className: "plan-target-list"}, [
        el("legend", {textContent: "Targets"}),
    ]);

    // 4. Custom target input (shown only for custom plan kind)
    const customTargetInput = el("input", {
        id: "plan-custom-target", name: "custom_target", type: "text",
        maxlength: "64", placeholder: "e.g. ngc-7000", spellcheck: "false",
    });
    const customWrap = el("div", {id: "plan-custom-wrap", className: "plan-entry-box", hidden: true}, [
        el("label", {}, ["Custom target ID (marked unavailable until provider-backed)", customTargetInput]),
    ]);

    // 5. Explicit #739 pinned replay opt-in (unchecked by default!)
    const replayConfirmCheck = el("input", {
        id: "plan-replay-confirm", name: "replay_confirm", type: "checkbox",
    });
    const replayWrap = el("div", {id: "plan-replay-wrap", className: "plan-entry-box plan-entry-warn", hidden: true}, [
        el("p", {
            textContent: `Pinned replay #${PINNED_REPLAY_739.issue} (${PINNED_REPLAY_739.pin_id}) · Receipt ${PINNED_REPLAY_739.source_receipt_utc} · Expires ${PINNED_REPLAY_739.expires_utc}. This is retained replay data, not live weather.`,
        }),
        el("label", {className: "plan-entry-check"}, [
            replayConfirmCheck,
            el("span", {textContent: "I explicitly choose to load the pinned #739 WeatherNext 3 replay"}),
        ]),
    ]);

    // 6. Date range + decision cutoff
    const startInput = el("input", {
        id: "plan-start-utc", name: "start_utc", type: "text",
        value: "2027-01-10T01:30:00Z", spellcheck: "false", maxlength: "32", required: true,
    });
    const endInput = el("input", {
        id: "plan-end-utc", name: "end_utc", type: "text",
        value: "2027-01-10T02:00:00Z", spellcheck: "false", maxlength: "32", required: true,
    });
    const cutoffInput = el("input", {
        id: "plan-cutoff-utc", name: "cutoff_utc", type: "text",
        value: "2027-01-10T00:00:00Z", spellcheck: "false", maxlength: "32", required: true,
    });
    const localPreview = el("p", {id: "plan-local-preview", className: "plan-entry-meta"});

    const originSelect = el("select", {id: "plan-origin-site", name: "origin_site"},
        DEFAULT_PUBLIC_SITES.map(s => el("option", {value: s.id, textContent: s.label})),
    );

    const gridTop = el("div", {className: "plan-entry-grid"}, [
        el("label", {}, ["Plan kind", planKindSelect]),
        el("label", {}, ["Observer mode", methodSelect]),
        el("label", {}, ["Timing mode", timingSelect]),
        el("label", {}, ["Min continuous (s)", minContInput]),
        schedWrap,
        el("label", {}, ["Public origin anchor", originSelect]),
    ]);

    const gridFilter = el("div", {className: "plan-entry-grid"}, [
        el("label", {}, ["Search targets", searchInput]),
        el("label", {}, ["Category", categorySelect]),
    ]);

    const gridTime = el("div", {className: "plan-entry-grid"}, [
        el("label", {}, ["Start (UTC RFC 3339)", startInput]),
        el("label", {}, ["End (UTC RFC 3339)", endInput]),
        el("label", {}, ["Decision cutoff (UTC)", cutoffInput]),
    ]);

    const applyBtn = el("button", {type: "submit", id: "plan-apply-btn", className: "plan-entry-primary", textContent: "Apply plan"});
    const clearBtn = el("button", {type: "button", id: "plan-clear-btn", textContent: "Clear plan"});
    const actions = el("div", {className: "plan-entry-actions"}, [applyBtn, clearBtn]);

    const statusOut = el("p", {id: "plan-status", className: "plan-entry-status", role: "status", "aria-live": "polite"});
    const errorOut = el("p", {id: "plan-error", className: "plan-entry-error", role: "alert", hidden: true});
    const viewsOut = el("div", {id: "plan-views-status", className: "plan-views-status", "aria-label": "View decision status"});

    form.append(
        gridTop,
        replayWrap,
        gridFilter,
        matchCount,
        targetList,
        customWrap,
        gridTime,
        localPreview,
        actions,
    );
    dialog.append(headerRow, notice, form, errorOut, statusOut, viewsOut);
    root.append(dialog);

    let selectedTargetId = "jupiter-jan-2027";
    let originDirty = false;
    originSelect.addEventListener("change", () => { originDirty = true; });

    function updateLocalPreview() {
        const s = startInput.value.trim();
        const e = endInput.value.trim();
        const c = cutoffInput.value.trim();
        const sTxt = s ? formatLocalSummary(s) : "—";
        const eTxt = e ? formatLocalSummary(e) : "—";
        const cTxt = c ? formatLocalSummary(c) : "—";
        localPreview.textContent = `America/St_Johns: ${sTxt} → ${eTxt} · Cutoff: ${cTxt}`;
    }

    function selectTargetPreset(entry) {
        if (!entry) return;
        selectedTargetId = entry.id;
        startInput.value = entry.default_interval.start_utc;
        endInput.value = entry.default_interval.end_utc;
        cutoffInput.value = entry.default_cutoff_utc;
        updateLocalPreview();
    }

    function renderTargetList() {
        const planKind = planKindSelect.value;
        const matches = filterTargets({
            query: searchInput.value,
            category: categorySelect.value,
            planKind,
        });
        replayWrap.hidden = planKind !== "pinned-replay";
        if (planKind !== "pinned-replay") replayConfirmCheck.checked = false;
        customWrap.hidden = planKind !== "custom";
        schedWrap.hidden = timingSelect.value !== "scheduled";

        if (selectedTargetId && !matches.some(m => m.id === selectedTargetId)) {
            selectedTargetId = matches[0]?.id ?? null;
        }
        if (!selectedTargetId && matches.length && planKind !== "custom") {
            selectedTargetId = matches[0].id;
        }

        matchCount.textContent = `${matches.length} target${matches.length === 1 ? "" : "s"} matching (${planKind}).`;

        const legend = el("legend", {textContent: "Targets"});
        const children = [legend];
        if (!matches.length) {
            children.push(el("p", {
                className: "plan-entry-meta",
                textContent: planKind === "custom"
                    ? "No catalogue match — enter a custom target ID below."
                    : "No targets match this filter.",
            }));
        } else {
            for (const entry of matches) {
                const radio = el("input", {
                    type: "radio",
                    name: "plan_target",
                    value: entry.id,
                    checked: entry.id === selectedTargetId,
                });
                radio.addEventListener("change", () => {
                    selectTargetPreset(entry);
                    applyCurrentSelection({fromRadio: true});
                });
                const badgeClass = `plan-badge plan-badge-${entry.evidence_kind}`;
                const card = el("label", {className: "plan-target-option"}, [
                    radio,
                    el("span", {className: "plan-target-body"}, [
                        el("strong", {textContent: entry.label}),
                        el("span", {className: badgeClass, textContent: entry.evidence_label}),
                        el("small", {
                            textContent: `${entry.event_class} · ${entry.default_interval.start_utc} → ${entry.default_interval.end_utc}`,
                        }),
                    ]),
                ]);
                children.push(card);
            }
        }
        targetList.replaceChildren(...children);
    }

    function renderState(state) {
        const plan = state.plan;
        if (!plan) {
            statusChip.textContent = "No plan selected";
            statusChip.dataset.status = state.status;
        } else {
            const label = `${plan.event.target_id} · ${plan.plan_kind} · ${state.status}`;
            statusChip.textContent = label;
            statusChip.dataset.status = state.status;
            if (!originDirty && plan.observer?.origin_ref?.kind === "public-site" &&
                DEFAULT_PUBLIC_SITES.some(s => s.id === plan.observer.origin_ref.id)) {
                originSelect.value = plan.observer.origin_ref.id;
            }
        }

        statusOut.textContent = state.statusMessage;
        statusOut.dataset.status = state.status;

        if (state.lastError && (state.status === "error" || state.status === "unavailable")) {
            errorOut.textContent = state.lastError.message;
            errorOut.hidden = false;
        } else {
            errorOut.textContent = "";
            errorOut.hidden = true;
        }

        const cards = VIEW_NAMES.map(view => {
            const vs = state.views[view] ?? {status: "unavailable", reason: "unknown"};
            const reasonTxt = vs.reason ? ` (${vs.reason})` : vs.decision_id ? ` · ${vs.decision_id}` : "";
            return el("span", {
                className: `plan-view-pill plan-view-${vs.status}`,
                "data-plan-view": view,
                "data-plan-view-status": vs.status,
                textContent: `${view[0].toUpperCase()}${view.slice(1)}: ${vs.status}${reasonTxt}`,
            });
        });
        viewsOut.replaceChildren(...cards);

        if (!plan) {
            viewsChip.hidden = true;
            viewsChip.textContent = "";
        } else {
            const summary = VIEW_NAMES.map(v => `${v[0].toUpperCase()}${v.slice(1)}:${state.views[v]?.status ?? "unavailable"}`).join(" · ");
            viewsChip.textContent = summary;
            viewsChip.dataset.status = state.status;
            viewsChip.hidden = false;
        }
    }

    async function applyCurrentSelection({fromRadio = false} = {}) {
        const planKind = planKindSelect.value;
        const entry = TARGET_CATALOGUE.find(t => t.id === selectedTargetId) ?? null;
        const customId = customTargetInput.value.trim();
        const selection = {
            planKind,
            targetEntry: (planKind === "custom" && customId) ? null : entry,
            customTargetId: customId,
            startUtc: startInput.value.trim(),
            endUtc: endInput.value.trim(),
            cutoffUtc: cutoffInput.value.trim(),
            method: methodSelect.value,
            timingMode: timingSelect.value,
            minimumContinuousSeconds: Number(minContInput.value),
            scheduledExposureSeconds: timingSelect.value === "scheduled" ? Number(schedInput.value) : null,
            ...(originDirty ? {originSiteId: originSelect.value} : {}),
            explicitReplayConfirmed: replayConfirmCheck.checked,
            replayRef: planKind === "pinned-replay" ? PINNED_REPLAY_739 : null,
        };
        if (fromRadio && planKind === "pinned-replay" && !replayConfirmCheck.checked) {
            errorOut.textContent = "Check the explicit #739 pinned replay opt-in box, then click Apply plan.";
            errorOut.hidden = false;
            return null;
        }
        const result = await controller.applySelection(selection, {nowUtc: selection.cutoffUtc || null});
        if (result?.ok) originDirty = false;
        return result;
    }

    const unsubscribe = controller.subscribe((state, extra) => {
        renderState(state);
        if (extra?.changedFields && typeof onInvalidate === "function") {
            onInvalidate(state, extra);
        }
    });

    planKindSelect.addEventListener("change", () => {
        const kind = planKindSelect.value;
        renderTargetList();
        const first = filterTargets({planKind: kind, category: categorySelect.value, query: searchInput.value})[0];
        if (first) selectTargetPreset(first);
    });
    categorySelect.addEventListener("change", renderTargetList);
    searchInput.addEventListener("input", renderTargetList);
    timingSelect.addEventListener("change", () => {
        schedWrap.hidden = timingSelect.value !== "scheduled";
    });
    for (const input of [startInput, endInput, cutoffInput]) {
        input.addEventListener("input", updateLocalPreview);
    }
    form.addEventListener("submit", event => {
        event.preventDefault();
        applyCurrentSelection();
    });
    clearBtn.addEventListener("click", () => {
        controller.clearPlan("user_cleared");
    });

    function open() {
        renderTargetList();
        updateLocalPreview();
        renderState(controller.getState());
        if (!dialog.open) {
            dialog.showModal();
            openBtn.setAttribute("aria-expanded", "true");
        }
    }

    function close() {
        if (dialog.open) dialog.close();
    }

    openBtn.addEventListener("click", open);
    closeBtn.addEventListener("click", close);
    dialog.addEventListener("close", () => {
        dialog.returnValue = "";
        openBtn.setAttribute("aria-expanded", "false");
    });

    renderTargetList();
    updateLocalPreview();
    renderState(controller.getState());

    const api = Object.freeze({
        controller,
        store: controller.store,
        open,
        close,
        current: () => controller.getState().plan,
        getState: controller.getState,
        getViewStatus: view => controller.getState().views[view] ?? null,
        subscribe: controller.subscribe,
        bindViewDecision: controller.bindViewDecision,
        destroy() {
            unsubscribe();
            controller.cancelPending("destroyed");
            bar.remove();
            dialog.remove();
        },
    });
    return api;
}
