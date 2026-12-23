// M6.6.2 (#847): Live V4 Trip decision view & Design A compact map explanation.
//
// Connects `POST /avalon/v4/live-decision` (#845) to:
// 1. The Trip drawer panel (`#trip-decision-slot`, mounted AFTER `#trip-v4-slot`
//    so `#trip-v4-slot` remains `article.firstElementChild` and the #739 pinned
//    replay stays explicitly separate).
// 2. Design A compact map explanation (`#trip-map-explainer`), visible on the
//    Map view even when the Trip drawer is collapsed.
//
// Follows:
// - ADR 0001: UTC joins, `America/St_Johns` display, explicit release / receipt /
//   valid / expiry timestamps, strict decision-cutoff freeze.
// - ADR 0002: traceable provider provenance, explicit unknown / unavailable /
//   stale / expired handling, zero silent fixture fallback, clear distinction
//   between provider/retained evidence and simulations, no uncalibrated
//   trip-success probability claims.
// - Privacy: private coordinate keys and raw coordinate pairs are rejected and
//   excluded from DOM, URLs, browser storage, and outgoing request payloads.

import {
    DISPLAY_TIMEZONE,
    parseRfc3339Instant,
    toStJohnsDisplay,
} from "./observing_plan.mjs";

export const VIEW_SCHEMA_VERSION = "avalon-trip-decision-view/v1";
export const DECISION_ENDPOINT = "/avalon/v4/live-decision";
export const EXPECTED_DECISION_SCHEMA = "avalon-v4-live-decision/v1";
export const PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld";
export const NON_PROBABILITY_NOTICE = "Cloud cover is not a success probability (uncalibrated withheld).";
export const SILENT_FALLBACK_PERMITTED = false;

export const VALID_ACTIONS = Object.freeze(["drive", "stay", "wait", "abstain"]);
export const ACTION_LABELS = Object.freeze({
    drive: "Drive",
    stay: "Stay home",
    wait: "Wait",
    abstain: "Abstain · Insufficient evidence",
});
export const ACTION_SHORT_LABELS = Object.freeze({
    drive: "Drive",
    stay: "Stay",
    wait: "Wait",
    abstain: "Insufficient evidence",
});
export const ACTION_ICONS = Object.freeze({
    drive: "→",
    stay: "⌂",
    wait: "◔",
    abstain: "⊘",
});

const PUBLIC_SITE_LABELS = Object.freeze({
    "st-johns": "St. John’s",
    stjohns: "St. John’s",
    home: "St. John’s",
    whitbourne: "Whitbourne",
});

const FORBIDDEN_COORD_KEYS = new Set([
    "lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps",
]);
const FORBIDDEN_PROB_KEYS = new Set([
    "success_probability", "success_probability_pct", "go_probability",
    "probability_pct", "trip_probability", "confidence_pct",
    "trip_success_probability", "chance_pct",
]);
const RAW_COORD_PAIR_RE = /(?<!\d)-?\d{1,3}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,}(?!\d)/;
const UNCALIBRATED_PROB_TEXT_RE = /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i;

const REASON_LABELS = Object.freeze({
    access_unknown: "Site access is unknown (verification required)",
    access_unresolved: "Site access is unresolved (verification required)",
    access_denied: "Site access is closed or denied",
    site_excluded: "Site excluded by hard constraint",
    viewing_direction_obstructed: "Viewing direction obstructed",
    viewing_direction_unknown: "Viewing direction terrain/horizon unknown",
    outbound_cap_exceeded: "Outbound drive exceeds cap",
    return_cap_exceeded: "Return drive exceeds cap",
    round_trip_cap_exceeded: "Round-trip drive exceeds cap",
    return_deadline_exceeded: "Cannot return before return deadline",
    departure_before_cutoff: "Departure is before decision cutoff",
    arrival_after_window_end: "Arrival plus setup misses observing window",
    arrival_after_window_start: "Arrival misses start of strict window",
    outside_common_window: "Option falls outside the common observing window",
    release_after_cutoff: "Source release is after decision cutoff (excluded)",
    receipt_after_cutoff: "Source receipt is after decision cutoff (excluded)",
    evidence_expired: "Evidence expired before evaluation",
    event_beyond_provider_horizon: "Event is beyond applicable weather provider horizons",
    zero_weather_downloads_permitted: "Zero weather downloads executed",
    weather_schedule_stale: "Weather schedule is stale",
    weather_schedule_past_window: "Observing window has already passed",
    weather_provider_expired: "Weather provider snapshot expired",
    weather_and_event_scenarios_unavailable: "Qualified weather and event scenarios unavailable",
    simulation_disallowed_for_non_simulation_plan: "Simulation data cannot satisfy a live plan",
    event_success_after_decision_cutoff: "Event-success evaluation is after decision cutoff",
    event_success_unavailable: "Event-success evaluation unavailable",
    event_success_expired: "Event-success evaluation expired",
    home_policy_unavailable: "Home baseline policy unavailable",
    hard_worlds_dropped_renormalization_forbidden: "Hard worlds were dropped (renormalization forbidden)",
    hypothesis_disagreement_abstention: "Physical hypotheses disagree on the winner",
    sole_feasible_option_after_constraints: "Only staying home remains feasible after hard constraints",
    route_unavailable: "Local road routing unavailable (no straight-line fallback)",
    route_excluded: "Local road route excluded",
    missing_road_graph_coverage: "No local road-graph coverage",
    stale_route_evidence: "Route evidence is stale or expired",
    weather_schedule_overlapping_partial_horizon: "Overlapping partial provider horizon",
    weather_schedule_offline_cached_snapshot: "Offline cached snapshot used",
    no_covered_path_models: "No declared physical hypotheses had qualified data",
    no_strict_positive_adjusted_margin: "No option keeps a strict positive adjusted margin",
});

const localDateTimeFormatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: DISPLAY_TIMEZONE,
    dateStyle: "medium",
    timeStyle: "short",
    hour12: false,
});

const COMPASS_POINTS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];

// ---------------------------------------------------------------------------
// Formatting, validation, and privacy guards
// ---------------------------------------------------------------------------

export function formatSiteLabel(siteId, fallback = null) {
    if (!siteId) return fallback ?? "None";
    const key = String(siteId).trim().toLowerCase();
    if (PUBLIC_SITE_LABELS[key]) return PUBLIC_SITE_LABELS[key];
    return fallback ?? String(siteId).replaceAll("-", " ").replaceAll("_", " ")
        .replace(/\b\w/g, ch => ch.toUpperCase());
}

export function formatUtcToStJohns(utcIso) {
    if (!utcIso || typeof utcIso !== "string") return "Unavailable";
    let zone = null;
    try {
        const display = toStJohnsDisplay(utcIso);
        zone = display?.zone ?? null;
    } catch {
        // Fallback to Intl directly for valid ISO strings.
    }
    const ms = parseInstantMs(utcIso);
    if (!Number.isFinite(ms)) return "Unavailable";
    const formatted = localDateTimeFormatter.format(new Date(ms));
    return zone ? `${formatted} ${zone}` : `${formatted} (${DISPLAY_TIMEZONE})`;
}

export function formatDuration(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return "Unavailable";
    const rounded = Math.round(seconds);
    if (rounded < 60) return `${rounded} s`;
    const mins = Math.round(rounded / 60);
    if (mins < 60) return `${mins} min`;
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

export function formatNumber(value, digits = 3) {
    if (!Number.isFinite(value)) return "Unavailable";
    return new Intl.NumberFormat("en-CA", {maximumFractionDigits: digits}).format(value);
}

export function formatSigned(value, digits = 3) {
    if (!Number.isFinite(value)) return "Unavailable";
    return new Intl.NumberFormat("en-CA", {
        signDisplay: "exceptZero",
        minimumFractionDigits: Math.min(2, digits),
        maximumFractionDigits: digits,
    }).format(value);
}

export function formatInterval(bounds, digits = 3) {
    if (!Array.isArray(bounds) || bounds.length !== 2 || !bounds.every(Number.isFinite)) return "unresolved";
    if (bounds[0] === bounds[1]) return formatSigned(bounds[0], digits);
    return `[${formatSigned(bounds[0], digits)}, ${formatSigned(bounds[1], digits)}]`;
}

export function azimuthToCompass(deg) {
    if (!Number.isFinite(deg)) return null;
    const norm = ((deg % 360) + 360) % 360;
    return COMPASS_POINTS[Math.round(norm / 22.5) % 16];
}

export function parseInstantMs(value) {
    if (typeof value === "number" && Number.isFinite(value)) {
        return value > 1e12 ? value : value * 1000;
    }
    if (typeof value !== "string" || !value.trim()) return NaN;
    try {
        const micros = parseRfc3339Instant(value.trim(), "timestamp");
        return Number(micros / 1000n);
    } catch {
        return Date.parse(value.trim());
    }
}

export function formatReasonLabel(code) {
    if (typeof code !== "string" || !code) return "Unknown reason";
    if (REASON_LABELS[code]) return REASON_LABELS[code];
    if (code.startsWith("next_useful_check_utc:")) {
        const ts = code.slice("next_useful_check_utc:".length);
        return `Next useful weather check: ${formatUtcToStJohns(ts)} (${ts})`;
    }
    if (code.startsWith("unresolved_alternatives:")) {
        const ids = code.slice("unresolved_alternatives:".length).split(",").filter(Boolean);
        return `Unresolved alternative(s): ${ids.map(id => formatSiteLabel(id)).join(", ")}`;
    }
    if (code.startsWith("missing_path_models:")) {
        return `Missing physical hypothesis model(s): ${code.slice("missing_path_models:".length)}`;
    }
    if (code.startsWith("fails_switch_hurdle:")) {
        const parts = code.split(":");
        return `${parts[1] ?? "Option"} fails switch hurdle (${parts.slice(2).join(", ")})`;
    }
    if (code.startsWith("error_allowance_removes_lead:")) {
        const parts = code.split(":");
        return `Error allowance removes lead for ${parts[1] ?? "option"} (${parts.slice(2).join(", ")})`;
    }
    if (code.startsWith("missing_mass_prevents_winner:")) {
        return `Unresolved/missing world mass prevents crowning a winner (${code.split(":")[1] ?? "?"})`;
    }
    if (code.startsWith("margin_crosses_zero:")) {
        return `Margin range crosses zero (${code.split(":")[1] ?? ""})`;
    }
    if (code.startsWith("home_leads_all_rivals:")) {
        return `Stay home leads all feasible rivals (${code.split(":")[1] ?? ""})`;
    }
    if (code.startsWith("drive_cleared_constraints_and_hurdle:") || code.startsWith("wait_cleared_constraints_and_hurdle:")) {
        const action = code.startsWith("drive_") ? "Drive" : "Wait";
        return `${action} cleared constraints, rivals, error allowance, and switch hurdle`;
    }
    if (code.startsWith("excluded:")) {
        const [, id, ...rest] = code.split(":");
        return `${formatSiteLabel(id)} excluded (${rest.join(":").split(",").map(r => REASON_LABELS[r] ?? r).join("; ")})`;
    }
    if (code.includes(":") && code.includes("access_unknown")) {
        const [id] = code.split(":");
        return `${formatSiteLabel(id)}: site access is unknown (verification required)`;
    }
    return code.replaceAll("_", " ").replaceAll(":", " · ");
}

export function assertNoForbiddenPayloadContent(value, path = "") {
    if (value === null || value === undefined) return;
    if (typeof value === "string") {
        if (RAW_COORD_PAIR_RE.test(value)) {
            throw new Error(`Private coordinate pair forbidden at '${path || "root"}'.`);
        }
        return;
    }
    if (Array.isArray(value)) {
        for (let i = 0; i < value.length; i++) {
            assertNoForbiddenPayloadContent(value[i], `${path}[${i}]`);
        }
        return;
    }
    if (typeof value === "object") {
        for (const [k, v] of Object.entries(value)) {
            const lower = k.toLowerCase();
            if (FORBIDDEN_COORD_KEYS.has(lower)) {
                throw new Error(`Private coordinate field '${path}${k}' is forbidden.`);
            }
            if (FORBIDDEN_PROB_KEYS.has(lower)) {
                throw new Error(`Uncalibrated probability field '${path}${k}' is forbidden (ADR 0002).`);
            }
            assertNoForbiddenPayloadContent(v, `${path}${k}.`);
        }
    }
}

export function assertNoUncalibratedProbabilityText(text) {
    if (typeof text !== "string") return;
    if (UNCALIBRATED_PROB_TEXT_RE.test(text)) {
        throw new Error(`Uncalibrated probability claim detected: "${text}"`);
    }
}

export function findRecommendedOption(decision, optionDetails = null) {
    if (!decision) return null;
    const pid = decision.recommended_policy_id;
    const sid = decision.recommended_site_id;
    if (Array.isArray(decision.ranked_alternatives) && pid) {
        const found = decision.ranked_alternatives.find(row => row.policy_id === pid);
        if (found) {
            const detail = optionDetails?.[pid] ?? optionDetails?.[found.site_id] ?? null;
            return detail ? {...detail, ...found} : found;
        }
    }
    if (sid && optionDetails?.[sid]) return optionDetails[sid];
    if (pid && optionDetails?.[pid]) return optionDetails[pid];
    return null;
}

/**
 * STRICT gate for showing ANY leave-by time, arrival ETA, drive itinerary, or
 * departure CTA. If access is unknown/closed, action is abstain/stay/wait,
 * status is not decided, or advice is stale/expired, departure advice MUST be hidden.
 */
export function canShowDepartureAdvice(decision, {isStale = false, isExpired = false, optionDetails = null} = {}) {
    if (!decision || isStale || isExpired) return false;
    if (decision.status !== "decided") return false;
    if (decision.action !== "drive") return false;
    const rec = findRecommendedOption(decision, optionDetails);
    if (!rec) return false;
    if (rec.access_status !== "verified_open") return false;
    if (rec.status && rec.status !== "feasible") return false;
    return true;
}

export function collectExpiryInstants(decision, comparison = null) {
    const instants = [];
    const push = (label, raw) => {
        const ms = parseInstantMs(raw);
        if (Number.isFinite(ms)) instants.push({label, ms, utc: new Date(ms).toISOString()});
    };
    if (decision) {
        push("decision", decision.expires_utc);
        push("weather_schedule", decision.weather_schedule?.expires_utc);
        push("routing", decision.routing_summary?.expires_utc);
        if (decision.metadata) push("metadata", decision.metadata.expires_utc);
    }
    if (comparison) {
        push("comparison", comparison.expiresUtc ?? comparison.expires_utc);
    }
    return instants.sort((a, b) => a.ms - b.ms);
}

export function resolveNextCheck(decision, fallback = null) {
    const utc =
        decision?.weather_schedule?.next_useful_check_utc ??
        fallback?.nextCheckUtc ??
        null;
    if (utc && Number.isFinite(parseInstantMs(utc))) {
        return {
            utc,
            local: formatUtcToStJohns(utc),
            provider: decision?.weather_schedule?.next_useful_check_provider ?? fallback?.provider ?? null,
        };
    }
    // Check if encoded inside decision.reasons ("next_useful_check_utc:<iso>").
    for (const r of decision?.reasons ?? []) {
        if (typeof r === "string" && r.startsWith("next_useful_check_utc:")) {
            const parsed = r.slice("next_useful_check_utc:".length);
            if (Number.isFinite(parseInstantMs(parsed))) {
                return {
                    utc: parsed,
                    local: formatUtcToStJohns(parsed),
                    provider: decision?.weather_schedule?.next_useful_check_provider ?? null,
                };
            }
        }
    }
    return {utc: null, local: null, provider: null};
}

/**
 * Validate a server response from POST /avalon/v4/live-decision.
 * Refuses malformed responses or uncalibrated probability fields.
 */
export function validateLiveDecisionResponse(payload) {
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
        throw new Error("Live V4 decision response must be a JSON object.");
    }
    assertNoForbiddenPayloadContent(payload, "response.");
    if (payload.schema_version !== EXPECTED_DECISION_SCHEMA) {
        throw new Error(`Unexpected live decision schema_version: ${payload.schema_version}`);
    }
    if (!VALID_ACTIONS.includes(payload.action)) {
        throw new Error(`Unexpected decision action: ${payload.action}`);
    }
    if (payload.demo_fallback_used === true || payload.silent_fallback_permitted === true) {
        throw new Error("Response violated ADR 0002 anti-fallback invariant.");
    }
    if (payload.probability_claim_status !== PROBABILITY_CLAIM_STATUS) {
        throw new Error(`Unexpected probability_claim_status: ${payload.probability_claim_status}`);
    }
    return payload;
}

/**
 * Build traceable evidence links for every reason, excluded/unresolved option,
 * and assumption block inside the Trip Decision panel.
 */
export function buildEvidenceIndex(decision, context = {}) {
    if (!decision) return [];
    const items = [];
    const cutoffUtc = decision.decision_cutoff_utc ?? null;
    const cutoffLocal = cutoffUtc ? formatUtcToStJohns(cutoffUtc) : "Unavailable";

    items.push({
        id: "tdv-ev-decision",
        kind: decision.evidence_kind ?? "unknown",
        title: `Decision envelope (${decision.decision_id ?? "unassigned"})`,
        source: `POST ${DECISION_ENDPOINT} · ${decision.schema_version}`,
        timestampUtc: cutoffUtc,
        timestampLocal: cutoffLocal,
        detail: `Status: ${decision.status} · Action: ${decision.action} · Plan mode: ${decision.plan_mode} · Fallback: none`,
    });

    items.push({
        id: "tdv-ev-weather",
        kind: decision.evidence_separation?.weather_evidence_kind ?? "unknown",
        title: "Weather schedule & horizon gate",
        source: decision.weather_schedule?.next_useful_check_provider
            ? `Weather schedule · ${decision.weather_schedule.next_useful_check_provider}`
            : "Weather schedule (#838)",
        timestampUtc: decision.weather_schedule?.next_useful_check_utc ?? cutoffUtc,
        timestampLocal: decision.weather_schedule?.next_useful_check_utc
            ? formatUtcToStJohns(decision.weather_schedule.next_useful_check_utc)
            : cutoffLocal,
        detail: decision.weather_schedule
            ? `State: ${decision.weather_schedule.state} · Downloads: ${decision.weather_schedule.network_fetches ?? 0} · Expired: ${(decision.weather_schedule.expired_providers ?? []).join(", ") || "none"} · Stale: ${(decision.weather_schedule.stale_providers ?? []).join(", ") || "none"}`
            : "No weather schedule metadata attached to this evaluation.",
    });

    items.push({
        id: "tdv-ev-routing",
        kind: decision.evidence_separation?.routing_evidence_kind ?? "unknown",
        title: "Local road routing & access",
        source: decision.routing_summary?.attribution
            ? `${decision.routing_summary.attribution} · ${decision.routing_summary.source_edition ?? "local graph"}`
            : "Local road routing (#839)",
        timestampUtc: cutoffUtc,
        timestampLocal: cutoffLocal,
        detail: decision.routing_summary
            ? `Graph: ${decision.routing_summary.graph_status} · Routed sites: ${decision.routing_summary.routed_sites ?? 0} · Straight-line fallback: ${decision.routing_summary.straight_line_fallback_permitted ? "YES (error)" : "disabled"}`
            : "No external road-graph summary attached; option durations used as supplied.",
    });

    items.push({
        id: "tdv-ev-hypotheses",
        kind: decision.evidence_separation?.event_evidence_kind ?? decision.evidence_kind ?? "unknown",
        title: "Physical hypotheses & error allowances",
        source: "Exact V4 paired margin engine (v4_live_decision.py)",
        timestampUtc: decision.common_window?.start_utc ?? cutoffUtc,
        timestampLocal: decision.common_window?.start_utc
            ? formatUtcToStJohns(decision.common_window.start_utc)
            : cutoffLocal,
        detail: `Evaluated: ${(decision.path_models_evaluated ?? []).join(", ") || "none"} · Missing: ${(decision.path_models_missing ?? []).join(", ") || "none"} · Switch hurdle: ${formatNumber(decision.switch_hurdle, 4)} · Error allowance: ${formatNumber(decision.total_error_allowance, 4)}`,
    });

    items.push({
        id: "tdv-ev-constraints",
        kind: decision.evidence_kind ?? "unknown",
        title: "Hard constraints & access verification",
        source: "Option constraint gate (before ranking)",
        timestampUtc: cutoffUtc,
        timestampLocal: cutoffLocal,
        detail: `Excluded: ${(decision.excluded_alternatives ?? []).length} · Unresolved: ${(decision.unresolved_alternatives ?? []).length} · Probability claim: ${decision.probability_claim_status}`,
    });

    if (context?.comparison?.validUtc) {
        items.push({
            id: "tdv-ev-comparison",
            kind: context.comparison.evidenceKind ?? "unknown",
            title: "Same-time site comparison vs home",
            source: context.comparison.source ?? "Synchronized weather/event bridge",
            timestampUtc: context.comparison.validUtc,
            timestampLocal: formatUtcToStJohns(context.comparison.validUtc),
            detail: context.comparison.summaryText ?? "Same-time comparison attached.",
        });
    }

    return items;
}

export function resolveReasonEvidenceLink(reasonCode) {
    const lower = String(reasonCode ?? "").toLowerCase();
    if (lower.includes("weather") || lower.includes("horizon") || lower.includes("next_useful_check") || lower.includes("download")) {
        return {href: "#tdv-ev-weather", label: "Weather schedule evidence"};
    }
    if (lower.includes("access") || lower.includes("cap") || lower.includes("deadline") || lower.includes("excluded") || lower.includes("unresolved") || lower.includes("viewing_direction")) {
        return {href: "#tdv-ev-constraints", label: "Constraint & access evidence"};
    }
    if (lower.includes("route") || lower.includes("road") || lower.includes("graph")) {
        return {href: "#tdv-ev-routing", label: "Routing evidence"};
    }
    if (lower.includes("hurdle") || lower.includes("allowance") || lower.includes("mass") || lower.includes("hypothesis") || lower.includes("margin") || lower.includes("world") || lower.includes("home_leads") || lower.includes("cleared_constraints")) {
        return {href: "#tdv-ev-hypotheses", label: "V4 margin & hypothesis evidence"};
    }
    return {href: "#tdv-ev-decision", label: "Decision record"};
}

/**
 * Build a grounded same-time comparison vs home (Design A).
 * Supports:
 * 1. Explicit comparison (`cloud_pp` or `eclipse_phase`) at one absolute UTC instant.
 * 2. Output from `window.AvalonEventBridge.getState().pinComparison` when aligned at the same instant.
 * Never fabricates differences across different hours or missing cells!
 */
export function buildGroundedComparison({
    explicitComparison = null,
    pinComparison = null,
    homeSiteId = "st-johns",
    inspectedSiteId = null,
    recommendedSiteId = null,
    cloudModelLabel = null,
} = {}) {
    const targetSiteId = inspectedSiteId ?? recommendedSiteId ?? null;

    if (explicitComparison) {
        const metric = explicitComparison.metric ?? "custom";
        const validUtc = explicitComparison.validUtc ?? explicitComparison.valid_utc ?? null;
        const homeLabel = explicitComparison.homeLabel ?? formatSiteLabel(homeSiteId);
        const siteLabel = explicitComparison.siteLabel ?? formatSiteLabel(targetSiteId ?? homeSiteId);
        const evidenceKind = explicitComparison.evidenceKind ?? explicitComparison.evidence_kind ?? "unknown";
        const expiresUtc = explicitComparison.expiresUtc ?? explicitComparison.expires_utc ?? null;

        if (metric === "cloud_pp") {
            const sv = explicitComparison.siteValue;
            const hv = explicitComparison.homeValue;
            if (!Number.isFinite(sv) || !Number.isFinite(hv) || !validUtc) {
                return {
                    available: false,
                    metric: "cloud_pp",
                    siteId: targetSiteId,
                    siteLabel,
                    homeLabel,
                    validUtc,
                    validLocal: validUtc ? formatUtcToStJohns(validUtc) : null,
                    sameInstantGuaranteed: Boolean(validUtc),
                    evidenceKind,
                    expiresUtc,
                    source: explicitComparison.source ?? cloudModelLabel ?? "Cloud cover sample",
                    summaryText: "Same-time cloud comparison unavailable (missing cell or valid time).",
                    deltaText: null,
                    nonProbabilityNotice: NON_PROBABILITY_NOTICE,
                };
            }
            const delta = sv - hv;
            const sign = delta > 0 ? "+" : delta < 0 ? "−" : "";
            const absDelta = Math.abs(delta).toFixed(1);
            const deltaText = `${sign}${absDelta} pp`;
            const modelPrefix = explicitComparison.source ?? cloudModelLabel;
            const summaryText = `${siteLabel} ${sv.toFixed(1)}% vs ${homeLabel} ${hv.toFixed(1)}% (${deltaText} total cloud)${modelPrefix ? ` · ${modelPrefix}` : ""}`;
            return {
                available: true,
                metric: "cloud_pp",
                siteId: targetSiteId,
                siteLabel,
                homeLabel,
                siteValue: sv,
                homeValue: hv,
                deltaPp: delta,
                validUtc,
                validLocal: formatUtcToStJohns(validUtc),
                sameInstantGuaranteed: true,
                evidenceKind,
                expiresUtc,
                source: modelPrefix ?? "Cloud cover sample",
                summaryText,
                deltaText,
                nonProbabilityNotice: NON_PROBABILITY_NOTICE,
            };
        }

        if (metric === "eclipse_phase") {
            const sp = explicitComparison.sitePhase;
            const hp = explicitComparison.homePhase;
            if (!sp || !hp || !validUtc) {
                return {
                    available: false,
                    metric: "eclipse_phase",
                    siteId: targetSiteId,
                    siteLabel,
                    homeLabel,
                    validUtc,
                    validLocal: validUtc ? formatUtcToStJohns(validUtc) : null,
                    sameInstantGuaranteed: Boolean(validUtc),
                    evidenceKind,
                    expiresUtc,
                    source: explicitComparison.source ?? "Eclipse geometry",
                    summaryText: "Same-time eclipse phase comparison unavailable.",
                    deltaText: null,
                    nonProbabilityNotice: NON_PROBABILITY_NOTICE,
                };
            }
            const deltaText = sp === hp ? `${sp} at both` : `${sp} vs ${hp}`;
            const summaryText = `${sp} at ${siteLabel} vs ${hp} at ${homeLabel} eclipse`;
            return {
                available: true,
                metric: "eclipse_phase",
                siteId: targetSiteId,
                siteLabel,
                homeLabel,
                sitePhase: sp,
                homePhase: hp,
                validUtc,
                validLocal: formatUtcToStJohns(validUtc),
                sameInstantGuaranteed: true,
                evidenceKind,
                expiresUtc,
                source: explicitComparison.source ?? "Eclipse geometry",
                summaryText,
                deltaText,
                nonProbabilityNotice: NON_PROBABILITY_NOTICE,
            };
        }
    }

    // Derive from EventTimelineBridge pinComparison when aligned at one UTC instant.
    if (pinComparison && Array.isArray(pinComparison.rows) && pinComparison.weatherValidUtc) {
        const rows = pinComparison.rows;
        const norm = id => String(id ?? "").toLowerCase().replaceAll("-", "").replaceAll("_", "");
        const homeRow = rows.find(r => norm(r.siteId) === norm(homeSiteId) || norm(r.siteId) === "stjohns");
        const candidateId = targetSiteId && norm(targetSiteId) !== norm(homeSiteId)
            ? targetSiteId
            : rows.find(r => norm(r.siteId) !== norm(homeSiteId))?.siteId ?? null;
        const siteRow = candidateId ? rows.find(r => norm(r.siteId) === norm(candidateId)) : null;

        if (homeRow && siteRow && Number.isFinite(homeRow.cloudPercent) && Number.isFinite(siteRow.cloudPercent)) {
            const delta = siteRow.cloudPercent - homeRow.cloudPercent;
            const sign = delta > 0 ? "+" : delta < 0 ? "−" : "";
            const deltaText = `${sign}${Math.abs(delta).toFixed(1)} pp`;
            const model = siteRow.model ?? homeRow.model ?? cloudModelLabel ?? null;
            const validUtc = pinComparison.weatherValidUtc;
            return {
                available: true,
                metric: "cloud_pp",
                siteId: siteRow.siteId,
                siteLabel: siteRow.label ?? formatSiteLabel(siteRow.siteId),
                homeLabel: homeRow.label ?? formatSiteLabel(homeSiteId),
                siteValue: siteRow.cloudPercent,
                homeValue: homeRow.cloudPercent,
                deltaPp: delta,
                validUtc,
                validLocal: formatUtcToStJohns(validUtc),
                sameInstantGuaranteed: Boolean(pinComparison.sameInstantGuaranteed !== false),
                evidenceKind: "retained",
                expiresUtc: null,
                source: model ? `${model} total cloud` : "Total cloud cover",
                summaryText: `${siteRow.label} ${siteRow.cloudPercent.toFixed(1)}% vs ${homeRow.label} ${homeRow.cloudPercent.toFixed(1)}% (${deltaText} total cloud)${model ? ` · ${model}` : ""}`,
                deltaText,
                nonProbabilityNotice: NON_PROBABILITY_NOTICE,
            };
        }
        return {
            available: false,
            metric: "cloud_pp",
            siteId: candidateId,
            siteLabel: formatSiteLabel(candidateId),
            homeLabel: formatSiteLabel(homeSiteId),
            validUtc: pinComparison.weatherValidUtc,
            validLocal: formatUtcToStJohns(pinComparison.weatherValidUtc),
            sameInstantGuaranteed: Boolean(pinComparison.sameInstantGuaranteed !== false),
            evidenceKind: "unknown",
            expiresUtc: null,
            source: cloudModelLabel ?? "Total cloud cover",
            summaryText: "Same-time cloud comparison unavailable (missing or masked cell at this hour).",
            deltaText: null,
            nonProbabilityNotice: NON_PROBABILITY_NOTICE,
        };
    }

    return {
        available: false,
        metric: "none",
        siteId: targetSiteId,
        siteLabel: targetSiteId ? formatSiteLabel(targetSiteId) : null,
        homeLabel: formatSiteLabel(homeSiteId),
        validUtc: null,
        validLocal: null,
        sameInstantGuaranteed: false,
        evidenceKind: "unknown",
        expiresUtc: null,
        source: null,
        summaryText: "Same-time comparison unavailable (outside retained weather coverage).",
        deltaText: null,
        nonProbabilityNotice: NON_PROBABILITY_NOTICE,
    };
}

/**
 * Extract look direction details without inventing missing bearings or altitudes.
 */
export function resolveLookDirection({siteId, optionDetail = null, altItem = null, lookDirectionOverride = null}) {
    if (lookDirectionOverride && typeof lookDirectionOverride === "object") {
        const az = Number.isFinite(lookDirectionOverride.azimuth_deg) ? lookDirectionOverride.azimuth_deg : null;
        const alt = Number.isFinite(lookDirectionOverride.altitude_deg) ? lookDirectionOverride.altitude_deg : null;
        const status = lookDirectionOverride.status ?? optionDetail?.viewing_direction_status ?? "unknown";
        return {
            status,
            azimuthDeg: az,
            altitudeDeg: alt,
            compass: lookDirectionOverride.compass ?? azimuthToCompass(az),
            summary: az !== null || alt !== null
                ? `${az !== null ? `${az.toFixed(1)}° (${lookDirectionOverride.compass ?? azimuthToCompass(az)})` : "azimuth unavailable"} · ${alt !== null ? `${alt.toFixed(1)}° alt` : "altitude unavailable"} · ${status}`
                : `Azimuth/altitude unavailable · status: ${status}`,
            gaps: Array.isArray(lookDirectionOverride.gaps) ? lookDirectionOverride.gaps : [],
        };
    }
    const status = optionDetail?.viewing_direction_status ?? altItem?.viewingCone?.status ?? "unknown";
    const cone = altItem?.viewingCone ?? null;
    if (cone && Array.isArray(cone.sectors) && cone.sectors.length) {
        const clearSectors = cone.sectors.filter(s => s.status === "clear");
        const ranges = clearSectors.map(s => `${Math.round(s.azimuthMin)}°–${Math.round(s.azimuthMax)}°`);
        return {
            status,
            azimuthDeg: null,
            altitudeDeg: null,
            compass: null,
            summary: ranges.length
                ? `Clear sectors: ${ranges.join(", ")} · overall: ${cone.status}`
                : `No clear sectors verified · overall: ${cone.status}`,
            gaps: Array.isArray(cone.missingReasons) ? cone.missingReasons : [],
        };
    }
    return {
        status,
        azimuthDeg: null,
        altitudeDeg: null,
        compass: null,
        summary: `Azimuth/altitude unavailable · status: ${status}`,
        gaps: ["azimuth_altitude_not_supplied"],
    };
}

// ---------------------------------------------------------------------------
// Headless Controller (unit-testable in Node without DOM)
// ---------------------------------------------------------------------------

export function createTripDecisionController({
    fetchFn = typeof fetch === "function" ? fetch.bind(globalThis) : null,
    endpoint = DECISION_ENDPOINT,
    requestBuilder = null,
    clock = () => Date.now(),
    onScheduleExpiry = null,
} = {}) {
    const listeners = new Set();
    let seq = 0;
    let activeAbort = null;
    let builder = typeof requestBuilder === "function" ? requestBuilder : null;

    let state = Object.freeze({
        status: "idle", // idle | loading | ready | stale | expired | error | unavailable
        decision: null,
        optionDetails: null,
        lookDirections: null,
        error: null,
        staleReason: null,
        lastTrigger: null,
        lastOriginSiteId: null,
        lastPlanRevision: null,
        requestSeq: 0,
        isStale: false,
        isExpired: false,
        canShowDeparture: false,
        nextCheck: {utc: null, local: null, provider: null},
        inspectedSiteId: null,
        inspectedSiteLabel: null,
        recommendedSiteId: null,
        recommendedSiteLabel: null,
        explicitComparison: null,
        pinComparison: null,
        comparison: buildGroundedComparison({}),
        evidenceIndex: [],
        probabilityClaimStatus: PROBABILITY_CLAIM_STATUS,
        nonProbabilityNotice: NON_PROBABILITY_NOTICE,
        silentFallbackPermitted: SILENT_FALLBACK_PERMITTED,
        updatedAtUtc: null,
    });

    function computeAndFreeze(patch) {
        const merged = {...state, ...patch};
        const decision = merged.decision;
        const canDepart = canShowDepartureAdvice(decision, {
            isStale: merged.isStale,
            isExpired: merged.isExpired,
            optionDetails: merged.optionDetails,
        });
        const recSiteId = (!merged.isStale && !merged.isExpired && decision?.status === "decided")
            ? decision.recommended_site_id ?? null
            : null;
        const recSiteLabel = recSiteId
            ? formatSiteLabel(recSiteId, merged.optionDetails?.[recSiteId]?.label ?? null)
            : null;
        const comparison = buildGroundedComparison({
            explicitComparison: merged.explicitComparison,
            pinComparison: merged.pinComparison,
            homeSiteId: merged.homeSiteId ?? "st-johns",
            inspectedSiteId: merged.inspectedSiteId,
            recommendedSiteId: recSiteId,
            cloudModelLabel: merged.cloudModelLabel ?? null,
        });
        const nextCheck = resolveNextCheck(decision, merged.fallbackNextCheck ?? null);
        const evidenceIndex = buildEvidenceIndex(decision, {comparison});
        state = Object.freeze({
            ...merged,
            canShowDeparture: canDepart,
            recommendedSiteId: recSiteId,
            recommendedSiteLabel: recSiteLabel,
            comparison,
            nextCheck,
            evidenceIndex,
            probabilityClaimStatus: PROBABILITY_CLAIM_STATUS,
            nonProbabilityNotice: NON_PROBABILITY_NOTICE,
            silentFallbackPermitted: SILENT_FALLBACK_PERMITTED,
        });
        for (const fn of [...listeners]) fn(state);
        return state;
    }

    function cancelInFlight() {
        if (activeAbort) {
            try {
                activeAbort.abort();
            } catch {
                // ignore abort errors
            }
            activeAbort = null;
        }
    }

    function scheduleExpiryCheck(decision, comparison) {
        if (typeof onScheduleExpiry !== "function") return;
        const expiries = collectExpiryInstants(decision, comparison);
        if (!expiries.length) {
            onScheduleExpiry(null);
            return;
        }
        const delta = expiries[0].ms - clock();
        onScheduleExpiry(Math.max(0, delta));
    }

    function checkExpiry({nowMs = clock()} = {}) {
        const decision = state.decision;
        if (!decision && !state.explicitComparison) return false;
        const expiries = collectExpiryInstants(decision, state.explicitComparison);
        const expired = expiries.find(item => item.ms <= nowMs);
        if (expired && !state.isExpired) {
            computeAndFreeze({
                status: "expired",
                isExpired: true,
                isStale: true,
                staleReason: `Evidence expired (${expired.label} at ${formatUtcToStJohns(expired.utc)}). Advice cleared.`,
                updatedAtUtc: new Date(nowMs).toISOString(),
            });
            return true;
        }
        if (decision?.status === "expired" && !state.isExpired) {
            computeAndFreeze({
                status: "expired",
                isExpired: true,
                isStale: true,
                staleReason: "Server reported expired evidence. Advice cleared.",
                updatedAtUtc: new Date(nowMs).toISOString(),
            });
            return true;
        }
        return false;
    }

    function invalidate(reason = "Plan changed — prior advice cleared.", {nextCheckUtc = null, provider = null, status = "stale"} = {}) {
        cancelInFlight();
        seq += 1;
        const isExpired = status === "expired";
        return computeAndFreeze({
            status,
            decision: null,
            optionDetails: null,
            lookDirections: null,
            error: null,
            staleReason: reason,
            isStale: true,
            isExpired,
            fallbackNextCheck: nextCheckUtc ? {nextCheckUtc, provider} : state.nextCheck?.utc ? {nextCheckUtc: state.nextCheck.utc, provider: state.nextCheck.provider} : null,
            requestSeq: seq,
            updatedAtUtc: new Date(clock()).toISOString(),
        });
    }

    function extractOptionDetails(requestPayload) {
        if (!requestPayload || !Array.isArray(requestPayload.options)) return null;
        const map = {};
        for (const opt of requestPayload.options) {
            if (!opt || typeof opt !== "object") continue;
            const entry = {
                policy_id: opt.policy_id,
                site_id: opt.site_id,
                label: opt.label ?? formatSiteLabel(opt.site_id),
                kind: opt.kind,
                access_status: opt.access_status ?? null,
                viewing_direction_status: opt.viewing_direction_status ?? null,
                depart_utc: opt.depart_utc ?? null,
                return_deadline_utc: opt.return_deadline_utc ?? null,
                session_start_utc: opt.session_start_utc ?? null,
                session_end_utc: opt.session_end_utc ?? null,
                setup_seconds: opt.setup_seconds ?? null,
                packup_seconds: opt.packup_seconds ?? null,
                outbound_seconds: opt.outbound_seconds ?? null,
                return_seconds: opt.return_seconds ?? null,
                wait_seconds: opt.wait_seconds ?? null,
                look_direction: opt.look_direction ?? null,
            };
            if (opt.policy_id) map[opt.policy_id] = entry;
            if (opt.site_id && !map[opt.site_id]) map[opt.site_id] = entry;
        }
        return map;
    }

    function applyDecision(rawDecision, context = {}) {
        const decision = validateLiveDecisionResponse(rawDecision);
        const optionDetails = context.optionDetails ?? state.optionDetails;
        const lookDirections = context.lookDirections ?? state.lookDirections;
        const explicitComparison = context.comparison !== undefined ? context.comparison : state.explicitComparison;
        const nowMs = clock();
        const expiries = collectExpiryInstants(decision, explicitComparison);
        const expiredHit = expiries.find(item => item.ms <= nowMs) ?? null;
        const serverExpired = decision.status === "expired";
        const serverUnavailable = decision.status === "unavailable";

        const nextStatus = (expiredHit || serverExpired)
            ? "expired"
            : serverUnavailable
                ? "unavailable"
                : "ready";
        const staleReason = expiredHit
            ? `Evidence expired (${expiredHit.label} at ${formatUtcToStJohns(expiredHit.utc)}). Advice cleared.`
            : serverExpired
                ? "Weather or event evidence has expired. Advice cleared."
                : serverUnavailable
                    ? "Required evidence is unavailable; no fixture fallback used."
                    : null;

        const next = computeAndFreeze({
            status: nextStatus,
            decision,
            optionDetails,
            lookDirections,
            explicitComparison,
            error: null,
            staleReason,
            isStale: Boolean(expiredHit || serverExpired),
            isExpired: Boolean(expiredHit || serverExpired),
            lastTrigger: context.trigger ?? state.lastTrigger,
            lastOriginSiteId: context.originSiteId ?? state.lastOriginSiteId,
            lastPlanRevision: context.planRevision ?? state.lastPlanRevision,
            updatedAtUtc: new Date(nowMs).toISOString(),
        });
        scheduleExpiryCheck(decision, explicitComparison);
        return next;
    }

    async function evaluate(requestPayload, context = {}) {
        if (!fetchFn) {
            return invalidate("Fetch unavailable — cannot evaluate live V4 decision.", {status: "unavailable"});
        }
        try {
            assertNoForbiddenPayloadContent(requestPayload, "request.");
        } catch (err) {
            cancelInFlight();
            seq += 1;
            return computeAndFreeze({
                status: "error",
                decision: null,
                error: err.message,
                staleReason: err.message,
                isStale: true,
                isExpired: false,
                requestSeq: seq,
                updatedAtUtc: new Date(clock()).toISOString(),
            });
        }

        cancelInFlight();
        const mySeq = ++seq;
        const abort = typeof AbortController === "function" ? new AbortController() : null;
        activeAbort = abort;
        const optionDetails = context.optionDetails ?? extractOptionDetails(requestPayload);

        // Immediately clear stale advice before issuing the new request!
        computeAndFreeze({
            status: "loading",
            decision: null,
            optionDetails,
            lookDirections: context.lookDirections ?? null,
            explicitComparison: context.comparison !== undefined ? context.comparison : state.explicitComparison,
            error: null,
            staleReason: context.trigger === "origin-change"
                ? "Origin changed — rerunning V4 decision…"
                : "Evaluating live V4 decision…",
            isStale: true,
            isExpired: false,
            lastTrigger: context.trigger ?? "evaluate",
            lastOriginSiteId: context.originSiteId ?? state.lastOriginSiteId,
            lastPlanRevision: context.planRevision ?? state.lastPlanRevision,
            requestSeq: mySeq,
            updatedAtUtc: new Date(clock()).toISOString(),
        });

        try {
            const response = await fetchFn(endpoint, {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                credentials: "same-origin",
                cache: "no-store",
                ...(abort ? {signal: abort.signal} : {}),
                body: JSON.stringify(requestPayload),
            });
            if (mySeq !== seq) return state;
            if (!response.ok) {
                let message = `Live V4 decision unavailable (HTTP ${response.status}). No fixture fallback used.`;
                try {
                    const body = await response.json();
                    if (body?.message) message = `${body.message} (no fixture fallback)`;
                } catch {
                    // keep generic message
                }
                return computeAndFreeze({
                    status: "error",
                    decision: null,
                    error: message,
                    staleReason: message,
                    isStale: true,
                    isExpired: false,
                    updatedAtUtc: new Date(clock()).toISOString(),
                });
            }
            const data = await response.json();
            if (mySeq !== seq) return state;
            return applyDecision(data, {
                optionDetails,
                lookDirections: context.lookDirections ?? null,
                comparison: context.comparison,
                trigger: context.trigger ?? "evaluate",
                originSiteId: context.originSiteId ?? state.lastOriginSiteId,
                planRevision: context.planRevision ?? state.lastPlanRevision,
            });
        } catch (err) {
            if (mySeq !== seq || err?.name === "AbortError") return state;
            const msg = `Live V4 decision request failed (${err?.message ?? "network error"}). No fixture fallback used.`;
            return computeAndFreeze({
                status: "error",
                decision: null,
                error: msg,
                staleReason: msg,
                isStale: true,
                isExpired: false,
                updatedAtUtc: new Date(clock()).toISOString(),
            });
        } finally {
            if (activeAbort === abort) activeAbort = null;
        }
    }

    function handlePlanChange(detail = {}) {
        const plan = detail.plan ?? null;
        const changedFields = Array.isArray(detail.changedFields) ? detail.changedFields : [];
        const originSiteId = plan?.origin?.site_id ?? plan?.origin?.id ?? null;
        const originChanged = Boolean(
            changedFields.some(f => f.includes("origin")) ||
            (originSiteId && state.lastOriginSiteId && originSiteId !== state.lastOriginSiteId),
        );
        const trigger = originChanged ? "origin-change" : "plan-change";

        // Immediately clear stale advice when plan or origin changes!
        const reason = originChanged
            ? `Origin changed to ${formatSiteLabel(originSiteId)} — prior decision cleared.`
            : `Plan updated (${changedFields.join(", ") || "revision changed"}) — prior advice cleared.`;
        invalidate(reason, {status: "stale"});

        if (!builder || !plan) return Promise.resolve(state);
        const mySeq = seq;
        const dispatchBuilt = built => {
            if (mySeq !== seq || !built) return state;
            const payload = built.request ?? built;
            const ctx = built.request
                ? {
                    optionDetails: built.optionDetails,
                    lookDirections: built.lookDirections,
                    comparison: built.comparison,
                    trigger,
                    originSiteId,
                    planRevision: plan.revision ?? null,
                }
                : {trigger, originSiteId, planRevision: plan.revision ?? null};
            return evaluate(payload, ctx);
        };
        const maybeBuilt = builder({
            plan,
            trigger,
            originSiteId,
            destinationSiteId: plan?.destination?.site_id ?? null,
            changedFields,
        });
        if (maybeBuilt && typeof maybeBuilt.then === "function") {
            return maybeBuilt.then(dispatchBuilt);
        }
        return dispatchBuilt(maybeBuilt);
    }

    return Object.freeze({
        getState: () => state,
        subscribe(fn) {
            listeners.add(fn);
            return () => listeners.delete(fn);
        },
        setRequestBuilder(fn) {
            builder = typeof fn === "function" ? fn : null;
        },
        setInspectedSite(siteId, label = null) {
            const nextLabel = siteId ? formatSiteLabel(siteId, label) : null;
            if (state.inspectedSiteId === siteId && state.inspectedSiteLabel === nextLabel) return state;
            return computeAndFreeze({
                inspectedSiteId: siteId ?? null,
                inspectedSiteLabel: nextLabel,
            });
        },
        setComparison(explicitComparison) {
            const next = computeAndFreeze({explicitComparison: explicitComparison ?? null});
            scheduleExpiryCheck(state.decision, state.explicitComparison);
            return next;
        },
        setPinComparison(pinComparison, {cloudModelLabel = null} = {}) {
            return computeAndFreeze({
                pinComparison: pinComparison ?? null,
                ...(cloudModelLabel !== null ? {cloudModelLabel} : {}),
            });
        },
        invalidate,
        checkExpiry,
        applyDecision,
        evaluate,
        handlePlanChange,
        destroy() {
            cancelInFlight();
            listeners.clear();
            onScheduleExpiry?.(null);
        },
    });
}

// ---------------------------------------------------------------------------
// DOM Rendering (Trip Drawer + Design A Compact Map Explanation)
// ---------------------------------------------------------------------------

function el(doc, tag, text, attrs = {}) {
    const node = doc.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    }
    return node;
}

function formatItineraryTime(utcIso) {
    if (!utcIso) return "Unavailable";
    return `${formatUtcToStJohns(utcIso)}`;
}

function renderActionCard(doc, state) {
    const decision = state.decision;
    const isCleared = !decision || state.isStale || state.isExpired || state.status === "loading" || state.status === "error" || state.status === "unavailable";
    const actionKey = isCleared ? "abstain" : decision.action;
    const badgeLabel = isCleared
        ? (state.status === "loading"
            ? "Updating decision…"
            : state.status === "expired"
                ? "Expired · Advice cleared"
                : state.status === "stale"
                    ? "Plan changed · Advice cleared"
                    : state.status === "error"
                        ? "Unavailable · Error"
                        : state.status === "idle"
                            ? "Awaiting live V4 plan"
                            : "Unavailable · Insufficient evidence")
        : ACTION_LABELS[actionKey] ?? "Abstain · Insufficient evidence";

    const card = el(doc, "div", null, {
        class: "tdv-action-card",
        "data-action": isCleared ? "cleared" : actionKey,
        "data-status": state.status,
        role: "status",
        "aria-live": "polite",
    });
    const head = el(doc, "div", null, {class: "tdv-action-head"});
    head.append(el(doc, "span", isCleared ? "⊘" : ACTION_ICONS[actionKey] ?? "⊘", {
        class: "tdv-action-icon",
        "aria-hidden": "true",
    }));
    head.append(el(doc, "strong", badgeLabel, {class: "tdv-action-title"}));
    if (decision?.evidence_kind) {
        head.append(el(doc, "span", decision.has_simulation ? "Simulated" : decision.evidence_kind, {
            class: `tdv-badge tdv-badge-${decision.has_simulation ? "simulation" : decision.evidence_kind}`,
        }));
    }
    card.append(head);

    if (isCleared) {
        card.append(el(doc, "p", state.staleReason ?? state.error ?? "No live V4 decision has been evaluated for the current plan yet. No fixture fallback is used.", {class: "tdv-action-detail"}));
        if (state.nextCheck?.local) {
            card.append(el(doc, "p", `Next useful weather check: ${state.nextCheck.local} (${state.nextCheck.utc})`, {class: "tdv-next-check"}));
        } else {
            card.append(el(doc, "p", "Next useful weather check: unavailable until a weather schedule is evaluated.", {class: "tdv-next-check"}));
        }
        return card;
    }

    const detail = decision.pivotal_uncertainty?.detail || formatReasonLabel(decision.reasons?.[0] ?? "");
    card.append(el(doc, "p", detail, {class: "tdv-action-detail"}));

    if (decision.action === "abstain" && state.nextCheck?.local) {
        card.append(el(doc, "p", `Next useful weather check: ${state.nextCheck.local} (${state.nextCheck.utc})`, {class: "tdv-next-check"}));
    }

    return card;
}

function renderTripPanel(doc, host, state, {altState = null, onFocusMap = null} = {}) {
    host.replaceChildren();
    const section = el(doc, "section", null, {
        class: "tdv-panel",
        id: "trip-decision-panel",
        "aria-labelledby": "tdv-title",
    });
    const header = el(doc, "div", null, {class: "tdv-head"});
    header.append(el(doc, "h3", "Live V4 trip decision", {id: "tdv-title"}));
    header.append(el(doc, "span", "Separate from #739 pinned replay above", {class: "tdv-separate-tag"}));
    section.append(header);

    section.append(el(doc, "p", NON_PROBABILITY_NOTICE, {class: "tdv-prob-disclaimer"}));
    section.append(renderActionCard(doc, state));

    const decision = state.decision;
    if (!decision || state.isStale || state.isExpired) {
        host.append(section);
        return;
    }

    // Check recommended option & strict departure-advice gate.
    const recOpt = findRecommendedOption(decision, state.optionDetails);
    const altItems = altState?.items ?? [];
    const recAlt = recOpt ? altItems.find(i => i.site_id === recOpt.site_id) ?? null : null;
    const showDeparture = state.canShowDeparture;

    // Itinerary block: ONLY render leave-by / departure / arrival / CTA when strictly verified!
    if (showDeparture && recOpt) {
        const itin = el(doc, "section", null, {
            class: "tdv-itinerary",
            id: "tdv-itinerary",
            "aria-label": "Actionable departure itinerary",
        });
        itin.append(el(doc, "h4", `Itinerary · ${formatSiteLabel(recOpt.site_id, recOpt.label)}`));
        const dl = el(doc, "dl", null, {class: "tdv-dl"});
        const addRow = (term, val, title = null) => {
            dl.append(el(doc, "dt", term));
            const dd = el(doc, "dd", val);
            if (title) dd.setAttribute("title", title);
            dl.append(dd);
        };
        const look = resolveLookDirection({
            siteId: recOpt.site_id,
            optionDetail: recOpt,
            altItem: recAlt,
            lookDirectionOverride: state.lookDirections?.[recOpt.site_id] ?? recOpt.look_direction ?? null,
        });
        const departUtc = recOpt.depart_utc ?? decision.common_window?.start_utc ?? null;
        const arriveUtc = recOpt.arrive_utc ?? (
            departUtc && Number.isFinite(recOpt.outbound_seconds)
                ? new Date(Date.parse(departUtc) + recOpt.outbound_seconds * 1000).toISOString()
                : null
        );
        const setupEndUtc = arriveUtc && Number.isFinite(recOpt.setup_seconds)
            ? new Date(Date.parse(arriveUtc) + recOpt.setup_seconds * 1000).toISOString()
            : null;
        const viewStart = recOpt.session_start_utc ?? decision.common_window?.start_utc ?? null;
        const viewEnd = recOpt.session_end_utc ?? decision.common_window?.end_utc ?? null;
        const returnUtc = recOpt.home_again_utc ?? (
            viewEnd && Number.isFinite(recOpt.return_seconds)
                ? new Date(Date.parse(viewEnd) + ((recOpt.packup_seconds ?? 0) + recOpt.return_seconds) * 1000).toISOString()
                : null
        );

        addRow("Action", `${ACTION_LABELS[decision.action]} → ${formatSiteLabel(recOpt.site_id)}`);
        addRow("Leave by", formatItineraryTime(departUtc), departUtc);
        addRow("Arrival", formatItineraryTime(arriveUtc), arriveUtc);
        addRow(
            "Setup",
            Number.isFinite(recOpt.setup_seconds)
                ? `${formatDuration(recOpt.setup_seconds)}${setupEndUtc ? ` (ready ${formatItineraryTime(setupEndUtc)})` : ""}`
                : "Unavailable",
            setupEndUtc,
        );
        addRow(
            "Viewing interval",
            viewStart && viewEnd ? `${formatItineraryTime(viewStart)} to ${formatItineraryTime(viewEnd)}` : "Unavailable",
            viewStart && viewEnd ? `${viewStart} – ${viewEnd}` : null,
        );
        addRow("Look direction", look.summary);
        addRow(
            "Return",
            returnUtc
                ? `${formatItineraryTime(returnUtc)}${recOpt.return_deadline_utc ? ` (deadline ${formatItineraryTime(recOpt.return_deadline_utc)})` : ""}`
                : "Unavailable",
            returnUtc,
        );
        itin.append(dl);

        if (typeof onFocusMap === "function") {
            const cta = el(doc, "button", `Show ${formatSiteLabel(recOpt.site_id)} departure on map`, {
                type: "button",
                class: "tdv-departure-cta",
                id: "tdv-departure-cta",
            });
            cta.addEventListener("click", () => onFocusMap(recOpt.site_id));
            itin.append(cta);
        }
        section.append(itin);
    } else if (decision.action === "stay" && decision.status === "decided") {
        const stayBox = el(doc, "section", null, {class: "tdv-itinerary", "aria-label": "Stay home observing window"});
        stayBox.append(el(doc, "h4", `Stay home · ${formatSiteLabel(decision.recommended_site_id ?? "st-johns")}`));
        const dl = el(doc, "dl", null, {class: "tdv-dl"});
        const viewStart = recOpt?.session_start_utc ?? decision.common_window?.start_utc ?? null;
        const viewEnd = recOpt?.session_end_utc ?? decision.common_window?.end_utc ?? null;
        const look = resolveLookDirection({
            siteId: decision.recommended_site_id ?? "st-johns",
            optionDetail: recOpt,
            altItem: recAlt,
            lookDirectionOverride: state.lookDirections?.[decision.recommended_site_id ?? "st-johns"] ?? recOpt?.look_direction ?? null,
        });
        dl.append(el(doc, "dt", "Action"), el(doc, "dd", "Stay home (0 min drive)"));
        dl.append(el(doc, "dt", "Viewing interval"), el(doc, "dd", viewStart && viewEnd ? `${formatItineraryTime(viewStart)} to ${formatItineraryTime(viewEnd)}` : "Unavailable"));
        dl.append(el(doc, "dt", "Look direction"), el(doc, "dd", look.summary));
        stayBox.append(dl);
        section.append(stayBox);
    } else {
        // Explicit notice when departure advice is withheld (e.g., unknown access or abstain).
        const withheld = el(doc, "div", null, {
            class: "tdv-departure-withheld",
            id: "tdv-departure-withheld",
        });
        const hasUnknownAccess = (decision.unresolved_alternatives ?? []).some(u =>
            u.access_status === "unknown" || (u.reasons ?? []).includes("access_unknown"),
        );
        withheld.append(el(
            doc,
            "p",
            hasUnknownAccess
                ? "Departure advice hidden: site access is unknown. Confirm access before leaving."
                : "No departure itinerary recommended for the current evidence and constraints.",
        ));
        section.append(withheld);
    }

    // Reasons with traceable evidence links.
    if (Array.isArray(decision.reasons) && decision.reasons.length) {
        const reasonsBox = el(doc, "section", null, {class: "tdv-block", "aria-label": "Decision reasons"});
        reasonsBox.append(el(doc, "h4", "Reasons & linked evidence"));
        const ul = el(doc, "ul", null, {class: "tdv-reason-list"});
        for (const code of decision.reasons) {
            const li = el(doc, "li");
            li.append(el(doc, "span", formatReasonLabel(code)));
            const link = resolveReasonEvidenceLink(code);
            li.append(" ");
            li.append(el(doc, "a", `[${link.label}]`, {
                href: link.href,
                class: "tdv-evidence-link",
            }));
            ul.append(li);
        }
        reasonsBox.append(ul);
        section.append(reasonsBox);
    }

    // Comparison vs staying home (same-time grounded difference).
    if (state.comparison) {
        const compBox = el(doc, "section", null, {class: "tdv-block", "aria-label": "Same-time comparison with home"});
        compBox.append(el(doc, "h4", "Comparison with staying home"));
        compBox.append(el(doc, "p", state.comparison.summaryText, {class: "tdv-comparison-text"}));
        if (state.comparison.validLocal) {
            compBox.append(el(doc, "small", `Compared at same instant: ${state.comparison.validLocal} (${state.comparison.validUtc})`, {class: "tdv-muted"}));
        }
        section.append(compBox);
    }

    // Ranked alternatives table.
    const ranked = decision.ranked_alternatives ?? [];
    if (ranked.length) {
        const rankBox = el(doc, "section", null, {class: "tdv-block", "aria-label": "Ranked alternatives"});
        rankBox.append(el(doc, "h4", "Ranked alternatives (paired margins vs home)"));
        const list = el(doc, "ul", null, {class: "tdv-rank-list"});
        ranked.forEach((row, idx) => {
            const li = el(doc, "li", null, {
                class: `tdv-rank-row tdv-rank-${row.kind}`,
                "data-policy-id": row.policy_id,
            });
            const isWinner = decision.recommended_policy_id === row.policy_id && decision.status === "decided";
            li.append(el(
                doc,
                "strong",
                `#${idx + 1} · ${formatSiteLabel(row.site_id)} (${row.kind})${isWinner ? " · V4 choice" : ""}`,
            ));
            const marginText = row.kind === "stay"
                ? "Home baseline"
                : `vs home ${formatInterval(row.vs_home_utility)} (adj lower ${formatSigned(row.vs_home_adjusted_lower, 3)}) · ${row.clears_switch_hurdle ? "clears hurdle" : "below hurdle"}`;
            const burdenText = `${formatNumber(row.drive_hours, 2)} h round-trip · ${formatNumber(row.wait_hours, 2)} h wait · access: ${row.access_status}`;
            li.append(el(doc, "span", `${marginText} · ${burdenText}`, {class: "tdv-rank-meta"}));
            li.append(" ");
            li.append(el(doc, "a", "[Margins]", {href: "#tdv-ev-hypotheses", class: "tdv-evidence-link"}));
            list.append(li);
        });
        rankBox.append(list);
        section.append(rankBox);
    }

    // Unresolved & excluded alternatives clearly separated with evidence links.
    for (const [title, items, cls] of [
        ["Unresolved alternatives (missing evidence)", decision.unresolved_alternatives ?? [], "tdv-unresolved-list"],
        ["Excluded alternatives (hard constraints)", decision.excluded_alternatives ?? [], "tdv-excluded-list"],
    ]) {
        if (!items.length) continue;
        const box = el(doc, "section", null, {class: "tdv-block"});
        box.append(el(doc, "h4", title));
        const ul = el(doc, "ul", null, {class: cls});
        for (const item of items) {
            const li = el(doc, "li", null, {"data-policy-id": item.policy_id});
            const reasons = (item.reasons ?? []).map(formatReasonLabel).join("; ") || item.status;
            li.append(el(doc, "strong", `${formatSiteLabel(item.site_id)} (${item.kind}): `));
            li.append(el(doc, "span", `${reasons} · access: ${item.access_status}`));
            li.append(" ");
            li.append(el(doc, "a", "[Constraint evidence]", {href: "#tdv-ev-constraints", class: "tdv-evidence-link"}));
            ul.append(li);
        }
        box.append(ul);
        section.append(box);
    }

    // Assumptions & model parameters.
    const assumptions = el(doc, "details", null, {class: "tdv-assumptions"});
    assumptions.append(el(doc, "summary", "Assumptions, prices & path hypotheses"));
    const prices = decision.prices ?? {};
    assumptions.append(el(doc, "p", `Formula: ${decision.utility_formula}`));
    assumptions.append(el(doc, "p", `Prices: drive ${formatNumber(prices.drive, 4)}/h · excess ${formatNumber(prices.excess, 4)}/h over ${formatNumber(prices.preferred_drive_hours, 2)} h · wait ${formatNumber(prices.wait, 4)}/h · regret ${formatNumber(prices.regret, 4)}`));
    assumptions.append(el(doc, "p", `Switch hurdle: ${formatNumber(decision.switch_hurdle, 4)} · Sampling allowance: ${formatNumber(decision.sampling_allowance, 4)} · Numerical allowance: ${formatNumber(decision.numerical_allowance, 4)}`));
    assumptions.append(el(doc, "p", `Path hypotheses evaluated: ${(decision.path_models_evaluated ?? []).join(", ") || "none"} · Missing: ${(decision.path_models_missing ?? []).join(", ") || "none"}`));
    assumptions.append(el(doc, "p", `Decision cutoff: ${formatUtcToStJohns(decision.decision_cutoff_utc)} (${decision.decision_cutoff_utc})`));
    section.append(assumptions);

    // Traceable evidence ledger (targets for every reason's evidence link).
    const evDetails = el(doc, "details", null, {class: "tdv-evidence-ledger", id: "tdv-evidence-index", open: ""});
    evDetails.append(el(doc, "summary", "Traceable evidence ledger"));
    for (const item of state.evidenceIndex ?? []) {
        const row = el(doc, "div", null, {class: "tdv-ev-row", id: item.id});
        row.append(el(doc, "strong", `${item.title} [${item.kind}]`));
        row.append(el(doc, "small", `${item.source}${item.timestampUtc ? ` · ${item.timestampLocal} (${item.timestampUtc})` : ""}`));
        row.append(el(doc, "p", item.detail));
        evDetails.append(row);
    }
    section.append(evDetails);

    host.append(section);
}

/**
 * Design A compact map explanation card (visible on Map view even when Trip is collapsed).
 */
function renderMapExplainer(doc, card, state, {onOpenTrip = null} = {}) {
    card.replaceChildren();
    const decision = state.decision;
    const isCleared = !decision || state.isStale || state.isExpired || state.status === "loading" || state.status === "error" || state.status === "unavailable";
    const actionKey = isCleared ? "abstain" : decision.action;
    card.setAttribute("data-action", isCleared ? "cleared" : actionKey);
    card.setAttribute("data-status", state.status);

    const top = el(doc, "div", null, {class: "tme-top"});
    const badge = el(doc, "span", null, {
        class: `tme-action-badge tme-action-${isCleared ? "cleared" : actionKey}`,
        "data-testid": "tme-action-badge",
    });
    const badgeText = isCleared
        ? (state.status === "loading"
            ? "Updating…"
            : state.status === "expired"
                ? "Expired"
                : state.status === "stale"
                    ? "Plan changed"
                    : state.status === "error"
                        ? "Unavailable"
                        : state.status === "idle"
                            ? "No live decision"
                            : "Insufficient evidence")
        : ACTION_SHORT_LABELS[actionKey] ?? "Insufficient evidence";
    badge.append(el(doc, "span", isCleared ? "⊘" : ACTION_ICONS[actionKey] ?? "⊘", {"aria-hidden": "true"}));
    badge.append(" ");
    badge.append(el(doc, "strong", badgeText));
    top.append(badge);

    if (decision && !isCleared) {
        top.append(el(doc, "span", decision.has_simulation ? "Simulated" : decision.evidence_kind, {
            class: `tdv-badge tdv-badge-${decision.has_simulation ? "simulation" : decision.evidence_kind}`,
        }));
    }

    if (typeof onOpenTrip === "function") {
        const tripBtn = el(doc, "button", "Details", {
            type: "button",
            class: "tme-trip-btn",
            "aria-label": "Open full decision details",
        });
        tripBtn.addEventListener("click", onOpenTrip);
        top.append(tripBtn);
    }
    card.append(top);

    // Distinct V4 choice vs Inspected site (Design A invariant).
    const sitesRow = el(doc, "div", null, {class: "tme-sites"});
    const v4ChoiceLabel = isCleared
        ? "Cleared"
        : decision.recommended_site_id
            ? `${formatSiteLabel(decision.recommended_site_id)}${decision.action === "stay" ? " (stay)" : ""}`
            : (decision.action === "wait" ? "Wait" : "None (abstain)");
    sitesRow.append(el(doc, "span", `V4 choice: ${v4ChoiceLabel}`, {
        class: "tme-v4-choice",
        "data-role": "v4-choice",
    }));
    const inspectedLabel = state.inspectedSiteLabel ?? (state.inspectedSiteId ? formatSiteLabel(state.inspectedSiteId) : "None");
    sitesRow.append(el(doc, "span", `Inspecting: ${inspectedLabel}`, {
        class: "tme-inspected",
        "data-role": "inspected-site",
    }));
    card.append(sitesRow);

    // Cleared / stale / expired state shows reason + next useful weather check immediately.
    if (isCleared) {
        card.append(el(doc, "p", state.staleReason ?? state.error ?? "Waiting for a live V4 plan evaluation.", {
            class: "tme-stale-msg",
        }));
        const nextCheckText = state.nextCheck?.local
            ? `Next check: ${state.nextCheck.local}`
            : "Next check: unavailable";
        card.append(el(doc, "p", nextCheckText, {
            class: "tme-next-check",
            ...(state.nextCheck?.utc ? {title: state.nextCheck.utc} : {}),
        }));
    } else {
        // Equal-prominence summary line across drive / stay / wait / abstain.
        if (state.canShowDeparture) {
            const recOpt = findRecommendedOption(decision, state.optionDetails);
            const departUtc = recOpt?.depart_utc ?? null;
            card.append(el(
                doc,
                "p",
                departUtc ? `Leave by ${formatUtcToStJohns(departUtc)}` : "Verified open drive option",
                {class: "tme-summary-line", "data-role": "departure-summary"},
            ));
        } else if (decision.action === "stay") {
            card.append(el(doc, "p", "Stay home leads all feasible options.", {class: "tme-summary-line"}));
        } else if (decision.action === "wait") {
            card.append(el(doc, "p", "Wait before deciding to leave.", {class: "tme-summary-line"}));
        } else {
            card.append(el(doc, "p", decision.pivotal_uncertainty?.detail || "Insufficient evidence to recommend leaving.", {
                class: "tme-summary-line",
            }));
            if (state.nextCheck?.local) {
                card.append(el(doc, "p", `Next check: ${state.nextCheck.local}`, {
                    class: "tme-next-check",
                    title: state.nextCheck.utc,
                }));
            }
        }
    }

    // Grounded same-time comparison vs home (hidden only if plan cleared; otherwise always explicit).
    if (!state.isStale && !state.isExpired && state.comparison) {
        card.append(el(doc, "p", state.comparison.summaryText, {
            class: `tme-comparison${state.comparison.available ? "" : " tme-comparison-unavailable"}`,
            "data-role": "same-time-comparison",
        }));
    } else if (state.comparison?.available) {
        card.append(el(doc, "p", state.comparison.summaryText, {
            class: "tme-comparison",
            "data-role": "same-time-comparison",
        }));
    }

    // Mandatory ADR 0002 disclaimer on every state.
    card.append(el(doc, "small", NON_PROBABILITY_NOTICE, {class: "tme-prob-note"}));
}

// ---------------------------------------------------------------------------
// Browser mount integrating Trip drawer + Design A Map Explainer
// ---------------------------------------------------------------------------

export function mountTripDecisionView({
    doc = document,
    win = window,
    planStore = win.AvalonPlanStore ?? null,
    siteAlternatives = win.AvalonSiteAlternatives ?? null,
    eventBridge = win.AvalonEventBridge ?? null,
    onOpenTrip = null,
    requestBuilder = null,
    fetchFn = win.fetch?.bind(win),
} = {}) {
    let expiryTimer = null;
    const scheduleExpiry = delayMs => {
        if (expiryTimer !== null) {
            win.clearTimeout(expiryTimer);
            expiryTimer = null;
        }
        if (delayMs !== null && Number.isFinite(delayMs)) {
            expiryTimer = win.setTimeout(() => {
                expiryTimer = null;
                controller.checkExpiry();
            }, Math.min(Math.max(0, delayMs), 2_147_000_000));
        }
    };

    const controller = createTripDecisionController({
        fetchFn,
        requestBuilder,
        clock: () => Date.now(),
        onScheduleExpiry: scheduleExpiry,
    });

    // Design A compact map explanation card (always mounted in body, visible on Map view).
    let mapCard = doc.getElementById("trip-map-explainer");
    if (!mapCard) {
        mapCard = el(doc, "aside", null, {
            id: "trip-map-explainer",
            class: "tme-card",
            "aria-label": "Trip decision explanation",
        });
        doc.body.append(mapCard);
    }

    function syncFromSiblings() {
        const altState = siteAlternatives?.getState?.() ?? null;
        if (altState?.inspected_site_id) {
            const label = altState.inspected?.label ?? formatSiteLabel(altState.inspected_site_id);
            controller.setInspectedSite(altState.inspected_site_id, label);
        }
        const bridgeState = eventBridge?.getState?.() ?? null;
        if (bridgeState?.pinComparison) {
            controller.setPinComparison(bridgeState.pinComparison);
        }
    }

    function renderAll() {
        const state = controller.getState();
        const altState = siteAlternatives?.getState?.() ?? null;
        renderMapExplainer(doc, mapCard, state, {
            onOpenTrip: () => {
                if (typeof onOpenTrip === "function") onOpenTrip();
                else if (typeof win.go === "function") win.go("C");
            },
        });
        const slot = doc.getElementById("trip-decision-slot");
        if (slot) {
            renderTripPanel(doc, slot, state, {
                altState,
                onFocusMap: siteId => {
                    siteAlternatives?.selectAlternative?.(siteId);
                    if (typeof win.go === "function") win.go("A");
                },
            });
        }
    }

    const unsubscribe = controller.subscribe(renderAll);

    // Subscribe to plan changes (including origin changes -> immediate clear & rerun).
    const onPlanChange = ({detail}) => {
        if (!detail) return;
        void controller.handlePlanChange(detail);
    };
    const onPlanInvalidated = ({detail}) => {
        controller.invalidate(detail?.reason ?? "Plan invalidated — prior advice cleared.");
    };
    const onArticleChange = () => renderAll();
    const onAlternativesChange = ({detail}) => {
        if (detail?.inspected_site_id) {
            const label = detail.inspected?.label ?? formatSiteLabel(detail.inspected_site_id);
            controller.setInspectedSite(detail.inspected_site_id, label);
        } else {
            renderAll();
        }
    };
    const onSelectionChange = ({detail}) => {
        if (!siteAlternatives?.getState?.()?.inspected_site_id && detail?.presetId) {
            controller.setInspectedSite(detail.presetId, detail.label ?? null);
        }
    };
    const onVisibility = () => {
        if (!doc.hidden) controller.checkExpiry();
    };
    const onPageShow = () => controller.checkExpiry();

    doc.addEventListener("avalon:planchange", onPlanChange);
    doc.addEventListener("avalon:planinvalidated", onPlanInvalidated);
    doc.addEventListener("avalon:articlechange", onArticleChange);
    doc.addEventListener("avalon:alternativeschange", onAlternativesChange);
    doc.addEventListener("avalon:selectionchange", onSelectionChange);
    doc.addEventListener("visibilitychange", onVisibility);
    win.addEventListener?.("pageshow", onPageShow);

    let unsubBridge = null;
    if (eventBridge?.controller?.subscribe) {
        unsubBridge = eventBridge.controller.subscribe(bridgeState => {
            if (bridgeState?.pinComparison) {
                controller.setPinComparison(bridgeState.pinComparison);
            }
        });
    }

    // Check if planStore already exists without subscribing twice (avalon:planchange handles it).
    if (planStore?.current?.()) {
        // Record initial origin only — do NOT fire a silent fixture fetch on page load.
        const initialOrigin = planStore.current()?.origin?.site_id ?? null;
        if (initialOrigin && !controller.getState().inspectedSiteId) {
            controller.setInspectedSite(initialOrigin, formatSiteLabel(initialOrigin));
        }
    }

    syncFromSiblings();
    renderAll();

    return Object.freeze({
        version: VIEW_SCHEMA_VERSION,
        controller,
        getState: () => controller.getState(),
        evaluate: (req, ctx) => controller.evaluate(req, ctx),
        applyDecision: (dec, ctx) => controller.applyDecision(dec, ctx),
        setRequestBuilder: fn => controller.setRequestBuilder(fn),
        setComparison: comp => controller.setComparison(comp),
        invalidate: (reason, opts) => controller.invalidate(reason, opts),
        expireNow: () => controller.checkExpiry(),
        refreshComparison: () => syncFromSiblings(),
        refresh: () => {
            controller.checkExpiry();
            syncFromSiblings();
            renderAll();
        },
        destroy() {
            unsubscribe();
            unsubBridge?.();
            scheduleExpiry(null);
            doc.removeEventListener("avalon:planchange", onPlanChange);
            doc.removeEventListener("avalon:planinvalidated", onPlanInvalidated);
            doc.removeEventListener("avalon:articlechange", onArticleChange);
            doc.removeEventListener("avalon:alternativeschange", onAlternativesChange);
            doc.removeEventListener("avalon:selectionchange", onSelectionChange);
            doc.removeEventListener("visibilitychange", onVisibility);
            win.removeEventListener?.("pageshow", onPageShow);
            controller.destroy();
            mapCard.remove();
        },
    });
}
