"""Versioned live observing-plan adapter for the Avalon V4 decision engine (M6.5.1 / #837).

Translates a validated `avalon-observing-plan/v1` plan (#822) together with
`EventIndex` (#827) records and `ProviderCachePolicy` (#828) weather revisions
into a deterministic, traceable `avalon-v4-live-request/v1` envelope ready for
M6.5.2 (#842).

Key guarantees (ADR 0001 & ADR 0002):
- UTC joins everywhere; `America/St_Johns` display mirrors are derived from UTC
  via `observing_plan.to_st_johns_display`.
- Explicit separation of `live_plan` mode from `pinned_replay` mode. The #739
  St. John's / Whitbourne two-town replay (`/avalon/trip-v4`) is ONLY selectable
  when `plan_kind == "pinned-replay"` with `replay_ref.explicit_selection == True`
  and `replay_ref.issue == 739`.
- Missing, stale, expired, revoked, or late-received event/weather inputs emit
  explicit unavailable/stale/expired gap reasons and `v4_inputs_ready=False`.
  They NEVER silently fall back to the #739 two-town demonstration or synthetic
  fixtures.
- Two distinct plans ALWAYS produce distinct `trace_id` and `request_id` values
  and distinct resolved V4 inputs.
- Member identity is preserved across time and sites; simulation and provider/
  retained evidence are kept strictly distinguished.
- Private coordinate keys, bare coordinate pairs, unknown schema versions, and
  uncalibrated trip-success probability claims are rejected.
- Serialized request envelopes contain metadata and hashes only — never raw
  weather payload bytes or coordinates.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import hashlib
import re
from typing import Any, Mapping, Sequence

from .event_geometry import ObserverSite, PUBLIC_SITES
from .event_index import EventIndex, EventIndexError, EventQuery
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PLAN_SCHEMA_VERSION,
    PROBABILITY_CLAIM_STATUSES,
    PlanValidationError,
    _FORBIDDEN_COORDINATE_KEYS,
    _format_utc,
    build_observing_plan,
    canonical_json,
    parse_rfc3339_instant,
    to_st_johns_display,
    to_v4_settings,
    validate_observing_plan,
)
from .provider_cache_policy import (
    CacheKey,
    FORBIDDEN_COORDINATE_KEYS as POLICY_FORBIDDEN_COORDINATE_KEYS,
    PolicyError,
    ProviderCachePolicy,
)


LIVE_REQUEST_SCHEMA_VERSION = "avalon-v4-live-request/v1"
ADAPTER_MODES: tuple[str, ...] = ("live_plan", "pinned_replay")
REQUEST_STATUSES: tuple[str, ...] = ("ready", "unavailable", "stale", "expired", "blocked")
PINNED_REPLAY_ISSUE = 739
PINNED_REPLAY_ENDPOINT = "/avalon/trip-v4"
REPLAY_NEGATIVE_CUTOFF_UTC = "2026-12-23T21:00:00Z"
REPLAY_DEMO_SITES: tuple[str, ...] = ("st-johns", "whitbourne")
SILENT_FALLBACK_PERMITTED = False
DEFAULT_PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"

EVENT_CLASS_TO_CATEGORY: dict[str, str] = {
    "planet": "planets",
    "eclipse": "eclipse",
    "aurora": "aurora",
    "field": "deep_sky",
    "radiant": "meteor_shower",
    "comet": "comet",
    "occultation": "occultation",
    "illuminated-pass": "satellite_pass",
    "custom": "custom",
}

_FORBIDDEN_KEYS = _FORBIDDEN_COORDINATE_KEYS | POLICY_FORBIDDEN_COORDINATE_KEYS
_FORBIDDEN_PROBABILITY_KEYS = frozenset(
    {
        "probability_claim",
        "success_probability",
        "trip_success_probability",
        "calibrated_probability",
        "win_probability",
        "clear_probability",
    }
)
_RAW_COORD_PAIR_RE = re.compile(
    r"(?:^|\s)[+-]?\d{1,3}\.\d{3,}\s*,\s*[+-]?\d{1,3}\.\d{3,}(?:$|\s)"
)
_SELECTOR_ALLOWED_KEYS = frozenset(
    {
        "provider_id",
        "product_id",
        "spatial_footprint",
        "field",
        "member_id",
        "revision",
        "valid_start_utc",
        "valid_end_utc",
        "release_utc",
        "expected_evidence_kind",
    }
)
_ENVELOPE_ALLOWED_KEYS = frozenset({"plan", "weather_selectors", "now_utc", "receipts"})
_MAX_WEATHER_SELECTORS = 256


class LiveAdapterError(ValueError):
    """Structured validation or anti-fallback error raised by the V4 live adapter."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _check_safe_payload(obj: Any, path: str = "") -> None:
    """Recursively reject private coordinate keys, bare coordinate pairs, and uncalibrated claims."""
    if type(obj) is dict:
        for key, value in obj.items():
            if type(key) is not str:
                raise LiveAdapterError("invalid_type", f"Non-string key at '{path}'.")
            lowered = key.lower()
            if lowered in _FORBIDDEN_KEYS:
                raise LiveAdapterError(
                    "private_coordinates_forbidden",
                    f"Private coordinate field '{path}{key}' is not permitted in V4 live requests.",
                )
            if lowered in _FORBIDDEN_PROBABILITY_KEYS:
                raise LiveAdapterError(
                    "uncalibrated_probability_forbidden",
                    f"Uncalibrated probability claim field '{path}{key}' is forbidden (ADR 0002).",
                )
            _check_safe_payload(value, f"{path}{key}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _check_safe_payload(item, f"{path}[{idx}].")
    elif type(obj) is str and _RAW_COORD_PAIR_RE.search(obj):
        raise LiveAdapterError(
            "private_coordinates_forbidden",
            f"Raw coordinate pair is not permitted at '{path}'.",
        )


def _parse_utc(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise LiveAdapterError(exc.code, f"{label}: {exc.message}") from exc


def _normalize_plan(
    raw_plan: Mapping[str, Any],
    *,
    receipts: list[dict[str, Any]] | None,
    now_utc: str | None,
) -> dict[str, Any]:
    if type(raw_plan) is not dict:
        raise LiveAdapterError("invalid_type", "Observing plan must be a JSON object.")
    _check_safe_payload(raw_plan, "plan.")
    if raw_plan.get("schema_version") != PLAN_SCHEMA_VERSION:
        raise LiveAdapterError(
            "unsupported_schema_version",
            f"Unsupported observing plan schema_version '{raw_plan.get('schema_version')}'; "
            f"expected '{PLAN_SCHEMA_VERSION}'.",
        )
    try:
        if "revision" in raw_plan and "evidence_state" in raw_plan and raw_plan["evidence_state"] is not None:
            plan = validate_observing_plan(raw_plan)
            if receipts is not None or now_utc is not None:
                # Re-evaluate freshness/receipts at the requested evaluation clock while
                # preserving the verified canonical revision.
                plan = build_observing_plan(
                    {
                        k: plan[k]
                        for k in (
                            "schema_version",
                            "plan_id",
                            "plan_kind",
                            "revision",
                            "replay_ref",
                            "event",
                            "observer",
                            "observing_mode",
                            "interval",
                            "decision_cutoff",
                            "constraints",
                        )
                    }
                    | {
                        "evidence_state": {
                            "silent_fallback_permitted": False,
                            "probability_claim_status": plan["evidence_state"]["probability_claim_status"],
                        }
                    },
                    receipts=receipts,
                    now_utc=now_utc,
                )
        else:
            plan = build_observing_plan(dict(raw_plan), receipts=receipts, now_utc=now_utc)
    except PlanValidationError as exc:
        raise LiveAdapterError(exc.code, exc.message) from exc
    return plan


def _normalize_selector(raw: CacheKey | Mapping[str, Any], idx: int) -> tuple[CacheKey, str | None]:
    if isinstance(raw, CacheKey):
        try:
            raw.normalized()
        except PolicyError as exc:
            raise LiveAdapterError(exc.code, exc.message) from exc
        return raw, None
    if type(raw) is not dict:
        raise LiveAdapterError("invalid_type", f"weather_selectors[{idx}] must be an object or CacheKey.")
    _check_safe_payload(raw, f"weather_selectors[{idx}].")
    extra = sorted(set(raw.keys()) - _SELECTOR_ALLOWED_KEYS)
    if extra:
        raise LiveAdapterError(
            "unexpected_field",
            f"Unexpected field(s) at 'weather_selectors[{idx}]': {', '.join(extra)}.",
        )
    expected_kind = raw.get("expected_evidence_kind")
    if expected_kind is not None and (type(expected_kind) is not str or expected_kind not in EVIDENCE_KINDS):
        raise LiveAdapterError(
            "invalid_enum",
            f"weather_selectors[{idx}].expected_evidence_kind must be one of: {', '.join(EVIDENCE_KINDS)}.",
        )
    try:
        key = CacheKey(
            provider_id=raw["provider_id"],
            product_id=raw["product_id"],
            spatial_footprint=raw["spatial_footprint"],
            field=raw["field"],
            member_id=raw["member_id"],
            revision=raw["revision"],
            valid_start_utc=raw["valid_start_utc"],
            valid_end_utc=raw["valid_end_utc"],
            release_utc=raw.get("release_utc"),
        )
        key.normalized()
    except KeyError as exc:
        raise LiveAdapterError(
            "missing_field",
            f"Missing required field {exc} at 'weather_selectors[{idx}]'.",
        ) from exc
    except PolicyError as exc:
        raise LiveAdapterError(exc.code, exc.message) from exc
    return key, expected_kind


def _gap(stage: str, code: str, message: str) -> dict[str, str]:
    return {"stage": stage, "code": code, "message": message}


def _intervals_overlap(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start <= b_end and b_start <= a_end


def _record_covers_site(record: dict[str, Any], site_id: str) -> bool:
    footprint = record["spatial_footprint"]
    if footprint == site_id:
        return True
    meta_sites = record.get("metadata", {}).get("site_ids")
    if isinstance(meta_sites, (list, tuple)) and site_id in meta_sites:
        return True
    return False


def _sanitize_weather_record(
    record: dict[str, Any],
    *,
    availability_status: str,
    freshness_status: str,
    reason: str | None,
) -> dict[str, Any]:
    """Emit metadata-only weather revision provenance (never raw bytes or coordinates)."""
    return {
        "key_id": record["key_id"],
        "provider_id": record["provider_id"],
        "product_id": record["product_id"],
        "spatial_footprint": record["spatial_footprint"],
        "field": record["field"],
        "member_id": record["member_id"],
        "revision": record["revision"],
        "release_utc": record["release_utc"],
        "received_utc": record["received_utc"],
        "valid_start_utc": record["valid_start_utc"],
        "valid_end_utc": record["valid_end_utc"],
        "valid_start_local": record["valid_start_local"],
        "valid_end_local": record["valid_end_local"],
        "expires_utc": record["expires_utc"],
        "units": record["units"],
        "evidence_kind": record["evidence_kind"],
        "payload_sha256": record["payload_sha256"],
        "rights": {
            "licence": record["rights"]["licence"],
            "attribution": record["rights"]["attribution"],
            "store_allowed": record["rights"]["store_allowed"],
            "share_allowed": record["rights"]["share_allowed"],
        },
        "availability_status": availability_status,
        "freshness_status": freshness_status,
        "reason": reason,
    }


def _resolve_event(
    plan: dict[str, Any],
    event_index: EventIndex | None,
    *,
    cutoff_utc: str,
    as_of_utc: str,
) -> tuple[dict[str, Any], list[dict[str, str]], dict[str, Any] | None]:
    gaps: list[dict[str, str]] = []
    event_cfg = plan["event"]
    event_id = event_cfg["event_id"]
    evidence_kind = event_cfg["evidence_kind"]
    candidate_sites = tuple(plan["observer"]["candidate_site_ids"])
    category = EVENT_CLASS_TO_CATEGORY[event_cfg["event_class"]]

    base_block: dict[str, Any] = {
        "status": "unavailable",
        "event_id": event_id,
        "event_class": event_cfg["event_class"],
        "category": category,
        "target_id": event_cfg["target_id"],
        "requested_evidence_kind": evidence_kind,
        "plan_provider": deepcopy(event_cfg["provider"]),
        "resolved_edition": None,
        "site_visibility": {},
        "excluded_editions": [],
        "superseded_editions": [],
        "late_excluded_count": 0,
        "coverage_status": None,
        "reason": None,
    }

    if evidence_kind == "unknown":
        msg = "Plan declares event evidence_kind='unknown'; refusing to substitute simulated or retained events."
        gaps.append(_gap("event", "event_evidence_unknown", msg))
        base_block["reason"] = "event_evidence_unknown"
        return base_block, gaps, None

    if event_index is None:
        msg = "No EventIndex supplied; live plan cannot resolve event coverage without silent fallback."
        gaps.append(_gap("event", "event_index_unavailable", msg))
        base_block["reason"] = "event_index_unavailable"
        return base_block, gaps, None

    query = EventQuery(
        start_utc=plan["interval"]["start_utc"],
        end_utc=plan["interval"]["end_utc"],
        decision_cutoff_utc=cutoff_utc,
        as_of_utc=as_of_utc,
        categories=(category,),
        site_ids=candidate_sites,
        plan_kind=plan["plan_kind"],
        evidence_kinds=(evidence_kind,),
        min_horizon_clearance_deg=float(plan["constraints"]["min_horizon_clearance_deg"]),
    )
    try:
        index_result = event_index.query(query)
    except EventIndexError as exc:
        gaps.append(_gap("event", exc.code, exc.message))
        base_block["reason"] = exc.code
        return base_block, gaps, None

    dedup = index_result["deduplication"]
    base_block["coverage_status"] = index_result["coverage"]["status"]
    base_block["late_excluded_count"] = dedup["late_excluded_count"]
    base_block["superseded_editions"] = [
        row for row in dedup["superseded_editions"] if row["event_id"] == event_id
    ]
    base_block["excluded_editions"] = [
        row for row in dedup["excluded_editions"] if row["event_id"] == event_id
    ]

    matched = next((ev for ev in index_result["events"] if ev["event_id"] == event_id), None)
    if matched is not None:
        if matched["expires_utc"] is not None:
            exp_dt = _parse_utc(matched["expires_utc"], "event.expires_utc")
            end_dt = _parse_utc(plan["interval"]["end_utc"], "interval.end_utc")
            if exp_dt <= end_dt:
                gaps.append(
                    _gap(
                        "event",
                        "event_expires_before_interval_end",
                        f"Event edition '{matched['revision']}' expires before interval end.",
                    )
                )
        resolved = {
            "event_id": matched["event_id"],
            "title": matched["title"],
            "category": matched["category"],
            "target_id": matched["target_id"],
            "provider_id": matched["provider_id"],
            "provider_edition": matched["provider_edition"],
            "revision": matched["revision"],
            "revision_seq": matched["revision_seq"],
            "release_utc": matched["release_utc"],
            "received_utc": matched["received_utc"],
            "valid_start_utc": matched["valid_start_utc"],
            "valid_end_utc": matched["valid_end_utc"],
            "valid_start_local": matched["valid_start_local"],
            "valid_end_local": matched["valid_end_local"],
            "crosses_local_midnight": matched["crosses_local_midnight"],
            "expires_utc": matched["expires_utc"],
            "source_date": matched["source_date"],
            "evidence_kind": matched["evidence_kind"],
            "content_sha256": matched["content_sha256"],
            "attribution": matched["attribution"],
            "attribution_note": matched["attribution_note"],
        }
        trace_identity = {
            "event_id": matched["event_id"],
            "provider_id": matched["provider_id"],
            "provider_edition": matched["provider_edition"],
            "revision": matched["revision"],
            "release_utc": matched["release_utc"],
            "received_utc": matched["received_utc"],
            "content_sha256": matched["content_sha256"],
            "evidence_kind": matched["evidence_kind"],
        }
        base_block.update(
            status="ready",
            resolved_edition=resolved,
            site_visibility=deepcopy(matched["site_visibility"]),
            reason=None,
        )
        return base_block, gaps, trace_identity

    # No eligible edition matched — surface the most specific ADR 0001/0002 reason.
    unavail = next((ev for ev in index_result["unavailable_events"] if ev["event_id"] == event_id), None)
    if unavail is not None:
        elig_status = unavail["eligibility"]["status"]
        reasons = list(unavail["eligibility"]["reasons"])
        code = reasons[0] if reasons else f"event_{elig_status}"
        base_block["status"] = "expired" if elig_status == "expired" else ("stale" if elig_status == "stale" else "unavailable")
        base_block["reason"] = code
        base_block["site_visibility"] = deepcopy(unavail["site_visibility"])
        gaps.append(
            _gap(
                "event",
                code,
                f"Event '{event_id}' matched an ineligible edition (status={elig_status}, reasons={','.join(reasons)}).",
            )
        )
        return base_block, gaps, None

    excluded_for_event = base_block["excluded_editions"]
    if excluded_for_event:
        first_reason = excluded_for_event[0].get("reason", "event_excluded_at_cutoff")
        base_block["status"] = "unavailable"
        base_block["reason"] = first_reason
        gaps.append(
            _gap(
                "event",
                first_reason,
                f"All edition(s) for event '{event_id}' were excluded at decision cutoff ({first_reason}).",
            )
        )
        return base_block, gaps, None

    idx_status = index_result["status"]
    if idx_status == "expired":
        base_block["status"] = "expired"
        code = "event_coverage_expired"
    elif idx_status == "stale":
        base_block["status"] = "stale"
        code = "event_coverage_stale"
    elif idx_status == "coverage_missing":
        base_block["status"] = "unavailable"
        code = "event_coverage_missing"
    elif idx_status == "coverage_partial":
        base_block["status"] = "unavailable"
        code = "event_coverage_partial"
    else:
        base_block["status"] = "unavailable"
        code = "event_not_found"
    base_block["reason"] = code
    gaps.append(
        _gap(
            "event",
            code,
            f"Event '{event_id}' is not available in EventIndex at cutoff {cutoff_utc} ({idx_status}).",
        )
    )
    return base_block, gaps, None


def _resolve_weather(
    plan: dict[str, Any],
    weather_cache: ProviderCachePolicy | None,
    weather_selectors: Sequence[CacheKey | Mapping[str, Any]] | None,
    *,
    cutoff_utc: str,
    as_of_utc: str,
) -> tuple[dict[str, Any], list[dict[str, str]], list[dict[str, Any]]]:
    gaps: list[dict[str, str]] = []
    candidate_sites = list(plan["observer"]["candidate_site_ids"])
    plan_evidence_kind = plan["event"]["evidence_kind"]
    plan_provider_id = plan["event"]["provider"]["source_id"]
    start_dt = _parse_utc(plan["interval"]["start_utc"], "interval.start_utc")
    end_dt = _parse_utc(plan["interval"]["end_utc"], "interval.end_utc")

    base_block: dict[str, Any] = {
        "status": "unavailable",
        "reason": None,
        "member_identity_preserved": True,
        "eligible_revisions": [],
        "excluded_revisions": [],
        "member_ids": [],
        "paired_member_ids": [],
        "site_coverage": {site_id: [] for site_id in candidate_sites},
        "evidence_kinds": [],
        "window_gaps": [],
    }

    if weather_cache is None:
        code = "weather_cache_unavailable"
        gaps.append(
            _gap(
                "weather",
                code,
                "No ProviderCachePolicy supplied; live weather revisions cannot be resolved without silent fallback.",
            )
        )
        base_block["reason"] = code
        return base_block, gaps, []

    if not isinstance(weather_cache, ProviderCachePolicy):
        raise LiveAdapterError("invalid_type", "weather_cache must be a ProviderCachePolicy instance or None.")

    normalized_selectors: list[tuple[CacheKey, str | None]] = []
    if weather_selectors is not None:
        if not isinstance(weather_selectors, (list, tuple)):
            raise LiveAdapterError("invalid_type", "weather_selectors must be a list of selector objects.")
        if len(weather_selectors) > _MAX_WEATHER_SELECTORS:
            raise LiveAdapterError(
                "too_many_selectors",
                f"weather_selectors exceeds limit ({_MAX_WEATHER_SELECTORS}).",
            )
        normalized_selectors = [
            _normalize_selector(sel, idx) for idx, sel in enumerate(weather_selectors)
        ]

    eligible: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    selector_reasons: list[str] = []

    if normalized_selectors:
        # Index all records (including unavailable) once so we can report precise reasons.
        all_rows = weather_cache.query_coverage(
            now_utc=as_of_utc,
            decision_cutoff_utc=cutoff_utc,
            include_unavailable=True,
        )
        by_key_id = {row["key_id"]: row for row in all_rows}
        seen_keys: set[str] = set()
        for key, expected_kind in normalized_selectors:
            key_id = key.key_id()
            if key_id in seen_keys:
                continue
            seen_keys.add(key_id)
            lookup = weather_cache.get(key, now_utc=as_of_utc, decision_cutoff_utc=cutoff_utc)
            if lookup.status != "hit" or lookup.record is None:
                reason = lookup.reason or "missing"
                selector_reasons.append(reason)
                meta_row = by_key_id.get(key_id)
                if meta_row is not None:
                    excluded.append(
                        _sanitize_weather_record(
                            meta_row,
                            availability_status="unavailable",
                            freshness_status=lookup.freshness_status,
                            reason=reason,
                        )
                    )
                else:
                    excluded.append(
                        {
                            "key_id": key_id,
                            "provider_id": key.provider_id,
                            "product_id": key.product_id,
                            "spatial_footprint": key.spatial_footprint,
                            "field": key.field,
                            "member_id": key.member_id,
                            "revision": key.revision,
                            "release_utc": key.release_utc,
                            "received_utc": None,
                            "valid_start_utc": key.valid_start_utc,
                            "valid_end_utc": key.valid_end_utc,
                            "expires_utc": None,
                            "availability_status": "unavailable",
                            "freshness_status": lookup.freshness_status,
                            "reason": reason,
                        }
                    )
                continue

            rec = lookup.record
            rec_kind = rec["evidence_kind"]
            # Enforce strict ADR 0002 separation between provider/retained and simulation records.
            if expected_kind is not None and rec_kind != expected_kind:
                excluded.append(
                    _sanitize_weather_record(
                        rec,
                        availability_status="unavailable",
                        freshness_status="unavailable",
                        reason="evidence_kind_mismatch",
                    )
                )
                selector_reasons.append("evidence_kind_mismatch")
                continue
            if plan_evidence_kind in ("provider", "retained") and rec_kind == "simulation":
                excluded.append(
                    _sanitize_weather_record(
                        rec,
                        availability_status="unavailable",
                        freshness_status="unavailable",
                        reason="simulation_disallowed_for_non_simulation_plan",
                    )
                )
                selector_reasons.append("simulation_disallowed_for_non_simulation_plan")
                continue
            if rec_kind == "unknown":
                excluded.append(
                    _sanitize_weather_record(
                        rec,
                        availability_status="unavailable",
                        freshness_status="unavailable",
                        reason="evidence_unknown",
                    )
                )
                selector_reasons.append("evidence_unknown")
                continue

            rec_start = _parse_utc(rec["valid_start_utc"], "weather.valid_start_utc")
            rec_end = _parse_utc(rec["valid_end_utc"], "weather.valid_end_utc")
            if not _intervals_overlap(start_dt, end_dt, rec_start, rec_end):
                excluded.append(
                    _sanitize_weather_record(
                        rec,
                        availability_status="unavailable",
                        freshness_status="unavailable",
                        reason="window_mismatch",
                    )
                )
                selector_reasons.append("window_mismatch")
                continue

            exp_dt = _parse_utc(rec["expires_utc"], "weather.expires_utc")
            if exp_dt <= end_dt:
                gaps.append(
                    _gap(
                        "weather",
                        "weather_expires_before_interval_end",
                        f"Weather revision '{rec['revision']}' ({rec['member_id']}) expires before interval end.",
                    )
                )
            eligible.append(
                _sanitize_weather_record(
                    rec,
                    availability_status="available",
                    freshness_status="current",
                    reason=None,
                )
            )
    else:
        rows = weather_cache.query_coverage(
            provider_id=plan_provider_id if plan_provider_id != "unknown" else None,
            now_utc=as_of_utc,
            decision_cutoff_utc=cutoff_utc,
            include_unavailable=True,
        )
        for rec in rows:
            rec_start = _parse_utc(rec["valid_start_utc"], "weather.valid_start_utc")
            rec_end = _parse_utc(rec["valid_end_utc"], "weather.valid_end_utc")
            if not _intervals_overlap(start_dt, end_dt, rec_start, rec_end):
                continue
            if not any(_record_covers_site(rec, site_id) for site_id in candidate_sites):
                continue
            if rec["availability_status"] != "available":
                reason = rec["reason"] or "unavailable"
                selector_reasons.append(reason)
                excluded.append(
                    _sanitize_weather_record(
                        rec,
                        availability_status="unavailable",
                        freshness_status=rec["freshness_status"],
                        reason=reason,
                    )
                )
                continue
            if plan_evidence_kind in ("provider", "retained") and rec["evidence_kind"] == "simulation":
                selector_reasons.append("simulation_disallowed_for_non_simulation_plan")
                excluded.append(
                    _sanitize_weather_record(
                        rec,
                        availability_status="unavailable",
                        freshness_status="unavailable",
                        reason="simulation_disallowed_for_non_simulation_plan",
                    )
                )
                continue
            if rec["evidence_kind"] == "unknown":
                selector_reasons.append("evidence_unknown")
                excluded.append(
                    _sanitize_weather_record(
                        rec,
                        availability_status="unavailable",
                        freshness_status="unavailable",
                        reason="evidence_unknown",
                    )
                )
                continue
            exp_dt = _parse_utc(rec["expires_utc"], "weather.expires_utc")
            if exp_dt <= end_dt:
                gaps.append(
                    _gap(
                        "weather",
                        "weather_expires_before_interval_end",
                        f"Weather revision '{rec['revision']}' ({rec['member_id']}) expires before interval end.",
                    )
                )
            eligible.append(
                _sanitize_weather_record(
                    rec,
                    availability_status="available",
                    freshness_status="current",
                    reason=None,
                )
            )

    eligible.sort(
        key=lambda r: (
            r["provider_id"],
            r["product_id"],
            r["spatial_footprint"],
            r["field"],
            r["member_id"],
            r["revision"],
            r["key_id"],
        )
    )
    excluded.sort(
        key=lambda r: (
            r["provider_id"],
            r["product_id"],
            r["spatial_footprint"],
            r["field"],
            r["member_id"],
            r["revision"],
            r["key_id"],
        )
    )

    site_coverage: dict[str, list[str]] = {site_id: [] for site_id in candidate_sites}
    member_sites: dict[str, set[str]] = {}
    for rec in eligible:
        member_id = rec["member_id"]
        matched_sites = [site_id for site_id in candidate_sites if _record_covers_site(rec, site_id)]
        for site_id in matched_sites:
            if rec["key_id"] not in site_coverage[site_id]:
                site_coverage[site_id].append(rec["key_id"])
            member_sites.setdefault(member_id, set()).add(site_id)

    member_ids = sorted({rec["member_id"] for rec in eligible})
    paired_member_ids = sorted(
        member_id for member_id, sites in member_sites.items() if set(candidate_sites).issubset(sites)
    )
    missing_sites = [site_id for site_id in candidate_sites if not site_coverage[site_id]]
    evidence_kinds = sorted({rec["evidence_kind"] for rec in eligible})

    base_block.update(
        eligible_revisions=eligible,
        excluded_revisions=excluded,
        member_ids=member_ids,
        paired_member_ids=paired_member_ids,
        site_coverage=site_coverage,
        evidence_kinds=evidence_kinds,
    )

    trace_revisions = [
        {
            "key_id": r["key_id"],
            "provider_id": r["provider_id"],
            "product_id": r["product_id"],
            "spatial_footprint": r["spatial_footprint"],
            "field": r["field"],
            "member_id": r["member_id"],
            "revision": r["revision"],
            "release_utc": r["release_utc"],
            "received_utc": r["received_utc"],
            "valid_start_utc": r["valid_start_utc"],
            "valid_end_utc": r["valid_end_utc"],
            "payload_sha256": r["payload_sha256"],
            "evidence_kind": r["evidence_kind"],
        }
        for r in eligible
    ]

    if not eligible:
        if "snapshot_expired" in selector_reasons:
            status = "expired"
            code = "snapshot_expired"
        elif "clock_conflict" in selector_reasons:
            status = "stale"
            code = "clock_conflict"
        elif "receipt_after_cutoff" in selector_reasons:
            status = "unavailable"
            code = "receipt_after_cutoff"
        elif "release_after_cutoff" in selector_reasons:
            status = "unavailable"
            code = "release_after_cutoff"
        elif "rights_revoked" in selector_reasons:
            status = "unavailable"
            code = "rights_revoked"
        elif selector_reasons:
            status = "unavailable"
            code = selector_reasons[0]
        else:
            status = "unavailable"
            code = "weather_revision_missing"
        base_block["status"] = status
        base_block["reason"] = code
        gaps.append(
            _gap(
                "weather",
                code,
                f"No eligible weather revision available at cutoff {cutoff_utc} ({code}).",
            )
        )
        return base_block, gaps, []

    if missing_sites:
        msg = f"Missing weather coverage for candidate site(s): {', '.join(missing_sites)}."
        base_block["status"] = "unavailable"
        base_block["reason"] = "weather_site_coverage_missing"
        base_block["window_gaps"] = [f"missing_site:{s}" for s in missing_sites]
        gaps.append(_gap("weather", "weather_site_coverage_missing", msg))
        return base_block, gaps, trace_revisions

    if not paired_member_ids:
        msg = "No ensemble member covers all candidate sites with preserved member identity."
        base_block["status"] = "unavailable"
        base_block["reason"] = "no_paired_member_coverage"
        gaps.append(_gap("weather", "no_paired_member_coverage", msg))
        return base_block, gaps, trace_revisions

    base_block["status"] = "ready"
    base_block["reason"] = None
    return base_block, gaps, trace_revisions


def _build_sites_block(
    plan: dict[str, Any],
    event_block: dict[str, Any],
    registered_sites: Mapping[str, ObserverSite],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    gaps: list[dict[str, str]] = []
    sites_out: list[dict[str, Any]] = []
    for site_id in plan["observer"]["candidate_site_ids"]:
        site_obj = registered_sites.get(site_id)
        vis = event_block.get("site_visibility", {}).get(site_id)
        if site_obj is None:
            gaps.append(
                _gap("site", "unknown_site", f"Candidate site '{site_id}' is not registered.")
            )
        sites_out.append(
            {
                "site_id": site_id,
                "kind": "public-site" if site_obj is not None else "unknown",
                "registered": site_obj is not None,
                "height_datum": site_obj.height_datum if site_obj is not None else None,
                "private_coordinates_redacted": True,
                "horizon_status": vis["horizon_status"] if vis is not None else "unknown",
                "visibility_status": vis["visibility_status"] if vis is not None else "unknown",
                "visibility_intervals": deepcopy(vis["visibility_intervals"]) if vis is not None else [],
                "missing_reasons": list(vis["missing_reasons"]) if vis is not None else (
                    [] if site_obj is not None else ["unknown_site"]
                ),
            }
        )
    return sites_out, gaps


def _overall_status(gaps: Sequence[dict[str, str]]) -> str:
    if not gaps:
        return "ready"
    codes = {g["code"] for g in gaps}
    if "replay_pin_expired" in codes or "snapshot_expired" in codes or "event_coverage_expired" in codes:
        return "expired"
    if codes <= {"missing_expires", "clock_conflict", "event_coverage_stale"}:
        return "stale"
    return "unavailable"


def _compute_ids(trace_payload: dict[str, Any]) -> tuple[str, str]:
    trace_digest = _sha256_hex(canonical_json(trace_payload))
    req_digest = _sha256_hex(
        canonical_json(
            {
                "schema_version": trace_payload["schema_version"],
                "mode": trace_payload["mode"],
                "plan_revision": trace_payload["plan_revision"],
                "decision_cutoff_utc": trace_payload["decision_cutoff_utc"],
                "event_edition": trace_payload["event_edition"],
                "weather_revisions": trace_payload["weather_revisions"],
                "replay_ref": trace_payload["replay_ref"],
            }
        )
    )
    return f"v4req-{req_digest[:24]}", f"trace-{trace_digest}"


def build_live_v4_request(
    raw_plan: Mapping[str, Any],
    *,
    event_index: EventIndex | None = None,
    weather_cache: ProviderCachePolicy | None = None,
    weather_selectors: Sequence[CacheKey | Mapping[str, Any]] | None = None,
    receipts: list[dict[str, Any]] | None = None,
    now_utc: str | None = None,
    registered_sites: Mapping[str, ObserverSite] | None = None,
) -> dict[str, Any]:
    """Build a versioned `avalon-v4-live-request/v1` envelope for V4 execution.

    In `live_plan` mode, resolves event coverage via `EventIndex` and weather
    revisions via `ProviderCachePolicy` strictly at `decision_cutoff_utc`.
    Missing, stale, expired, or late inputs produce an explicit gap envelope
    with `v4_inputs_ready=False` and NEVER fall back to the #739 two-town demo.

    In `pinned_replay` mode (`plan_kind == "pinned-replay"` with explicit
    `replay_ref` referencing issue #739), returns an explicitly labelled replay
    selection envelope pointing at `/avalon/trip-v4`.
    """
    sites_registry = registered_sites if registered_sites is not None else PUBLIC_SITES
    plan = _normalize_plan(raw_plan, receipts=receipts, now_utc=now_utc)
    cutoff_utc = plan["decision_cutoff"]["cutoff_utc"]
    as_of_utc = (
        _format_utc(_parse_utc(now_utc, "now_utc"))
        if now_utc is not None
        else (plan["decision_cutoff"]["as_of_utc"] or cutoff_utc)
    )
    v4_settings = to_v4_settings(plan)
    v4_settings_sha256 = _sha256_hex(canonical_json(v4_settings))

    probability_status = plan["evidence_state"]["probability_claim_status"]
    if probability_status not in PROBABILITY_CLAIM_STATUSES:
        raise LiveAdapterError(
            "uncalibrated_probability_forbidden",
            f"Unsupported probability_claim_status '{probability_status}'.",
        )

    plan_kind = plan["plan_kind"]
    replay_ref = plan["replay_ref"]
    gaps: list[dict[str, str]] = []

    if plan_kind == "pinned-replay":
        if replay_ref is None or replay_ref.get("explicit_selection") is not True:
            raise LiveAdapterError(
                "implicit_replay_forbidden",
                "Pinned replay requires plan_kind='pinned-replay' and replay_ref.explicit_selection=true.",
            )
        if replay_ref["issue"] != PINNED_REPLAY_ISSUE:
            raise LiveAdapterError(
                "unsupported_replay_issue",
                f"Unsupported replay_ref.issue '{replay_ref['issue']}'; only explicit issue #{PINNED_REPLAY_ISSUE} is supported.",
            )
        mode = "pinned_replay"
        replay_selected = True
        as_of_dt = _parse_utc(as_of_utc, "as_of_utc")
        expires_utc = replay_ref["expires_utc"]
        replay_expired = expires_utc is not None and _parse_utc(expires_utc, "replay_ref.expires_utc") <= as_of_dt
        if replay_expired:
            gaps.append(
                _gap(
                    "replay",
                    "replay_pin_expired",
                    f"Explicit replay pin '{replay_ref['pin_id']}' expired at {expires_utc}.",
                )
            )
        replay_target: dict[str, Any] | None = {
            "issue": PINNED_REPLAY_ISSUE,
            "endpoint": PINNED_REPLAY_ENDPOINT,
            "pin_id": replay_ref["pin_id"],
            "source_receipt_utc": replay_ref["source_receipt_utc"],
            "source_receipt_local": to_st_johns_display(replay_ref["source_receipt_utc"]),
            "expires_utc": expires_utc,
            "expires_local": to_st_johns_display(expires_utc) if expires_utc else None,
            "explicit_selection": True,
            "eligible": not replay_expired,
        }
        event_block: dict[str, Any] = {
            "status": "pinned_replay",
            "event_id": plan["event"]["event_id"],
            "event_class": plan["event"]["event_class"],
            "category": EVENT_CLASS_TO_CATEGORY[plan["event"]["event_class"]],
            "target_id": plan["event"]["target_id"],
            "requested_evidence_kind": plan["event"]["evidence_kind"],
            "plan_provider": deepcopy(plan["event"]["provider"]),
            "resolved_edition": None,
            "site_visibility": {},
            "excluded_editions": [],
            "superseded_editions": [],
            "late_excluded_count": 0,
            "coverage_status": "pinned_replay",
            "reason": None,
        }
        weather_block: dict[str, Any] = {
            "status": "pinned_replay",
            "reason": None,
            "member_identity_preserved": True,
            "eligible_revisions": [],
            "excluded_revisions": [],
            "member_ids": [],
            "paired_member_ids": [],
            "site_coverage": {s: [] for s in plan["observer"]["candidate_site_ids"]},
            "evidence_kinds": [plan["event"]["evidence_kind"]],
            "window_gaps": [],
        }
        sites_block, _site_gaps = _build_sites_block(plan, event_block, sites_registry)
        event_trace_identity: dict[str, Any] | None = None
        weather_trace_identities: list[dict[str, Any]] = []
        evidence_scope = "explicit-pinned-replay-739"
        status = "expired" if replay_expired else "ready"
        v4_inputs_ready = not replay_expired
    else:
        mode = "live_plan"
        replay_selected = False
        replay_target = None
        evidence_scope = "live-plan-resolved-inputs"

        # Propagate plan-level provider freshness issues (ADR 0001).
        for code in plan["evidence_state"]["unavailable_reasons"]:
            gaps.append(_gap("plan", code, f"Plan evidence marked unavailable ({code})."))
        for code in plan["decision_cutoff"]["stale_reasons"]:
            if code not in plan["evidence_state"]["unavailable_reasons"]:
                gaps.append(_gap("plan", code, f"Plan decision cutoff flagged '{code}'."))

        event_block, event_gaps, event_trace_identity = _resolve_event(
            plan, event_index, cutoff_utc=cutoff_utc, as_of_utc=as_of_utc
        )
        gaps.extend(event_gaps)

        weather_block, weather_gaps, weather_trace_identities = _resolve_weather(
            plan, weather_cache, weather_selectors, cutoff_utc=cutoff_utc, as_of_utc=as_of_utc
        )
        gaps.extend(weather_gaps)

        sites_block, site_gaps = _build_sites_block(plan, event_block, sites_registry)
        gaps.extend(site_gaps)

        status = _overall_status(gaps)
        v4_inputs_ready = status == "ready"

    trace_payload = {
        "schema_version": LIVE_REQUEST_SCHEMA_VERSION,
        "mode": mode,
        "plan_id": plan["plan_id"],
        "plan_revision": plan["revision"],
        "plan_kind": plan_kind,
        "decision_cutoff_utc": cutoff_utc,
        "as_of_utc": as_of_utc,
        "interval_start_utc": plan["interval"]["start_utc"],
        "interval_end_utc": plan["interval"]["end_utc"],
        "candidate_site_ids": list(plan["observer"]["candidate_site_ids"]),
        "event_edition": event_trace_identity,
        "weather_revisions": weather_trace_identities,
        "replay_ref": replay_ref,
        "v4_settings_sha256": v4_settings_sha256,
    }
    request_id, trace_id = _compute_ids(trace_payload)

    weather_kinds = weather_block["evidence_kinds"]
    event_kind = plan["event"]["evidence_kind"]
    all_kinds = set(weather_kinds) | {event_kind}
    evidence_separation = {
        "event_evidence_kind": event_kind,
        "weather_evidence_kinds": weather_kinds,
        "contains_provider": "provider" in all_kinds,
        "contains_retained": "retained" in all_kinds,
        "contains_simulation": "simulation" in all_kinds,
        "contains_unknown": "unknown" in all_kinds,
    }

    return {
        "schema_version": LIVE_REQUEST_SCHEMA_VERSION,
        "request_id": request_id,
        "trace_id": trace_id,
        "mode": mode,
        "status": status,
        "v4_inputs_ready": v4_inputs_ready,
        "evidence_scope": evidence_scope,
        "display_timezone": DISPLAY_TIMEZONE,
        "plan": {
            "schema_version": plan["schema_version"],
            "plan_id": plan["plan_id"],
            "plan_kind": plan_kind,
            "revision": plan["revision"],
            "origin_ref": deepcopy(plan["observer"]["origin_ref"]),
            "candidate_site_ids": list(plan["observer"]["candidate_site_ids"]),
            "observing_mode": deepcopy(plan["observing_mode"]),
            "interval": deepcopy(plan["interval"]),
            "decision_cutoff": {
                "cutoff_utc": cutoff_utc,
                "cutoff_local": to_st_johns_display(cutoff_utc),
                "as_of_utc": as_of_utc,
                "as_of_local": to_st_johns_display(as_of_utc),
                "freshness_status": plan["decision_cutoff"]["freshness_status"],
                "stale_reasons": list(plan["decision_cutoff"]["stale_reasons"]),
            },
            "constraints": deepcopy(plan["constraints"]),
        },
        "replay_selected": replay_selected,
        "replay_target": replay_target,
        "event": event_block,
        "weather": weather_block,
        "sites": sites_block,
        "v4_settings": v4_settings,
        "v4_settings_sha256": v4_settings_sha256,
        "gaps": gaps,
        "evidence_separation": evidence_separation,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "demo_fallback_used": False,
        "probability_claim_status": probability_status,
        "handoff_target": "M6.5.2/#842",
    }


def resolve_live_request_payload(
    payload: Mapping[str, Any],
    *,
    event_index: EventIndex | None = None,
    weather_cache: ProviderCachePolicy | None = None,
    registered_sites: Mapping[str, ObserverSite] | None = None,
) -> dict[str, Any]:
    """Validate and resolve a JSON envelope from `POST /avalon/v4/live-request`."""
    if type(payload) is not dict:
        raise LiveAdapterError("invalid_type", "Request body must be a JSON object.")
    _check_safe_payload(payload, "")
    if "plan" in payload:
        extra = sorted(set(payload.keys()) - _ENVELOPE_ALLOWED_KEYS)
        if extra:
            raise LiveAdapterError(
                "unexpected_field",
                f"Unexpected envelope field(s): {', '.join(extra)}.",
            )
        raw_plan = payload["plan"]
        weather_selectors = payload.get("weather_selectors")
        now_utc = payload.get("now_utc")
        receipts = payload.get("receipts")
    else:
        raw_plan = payload
        weather_selectors = None
        now_utc = None
        receipts = None

    if receipts is not None and type(receipts) is not list:
        raise LiveAdapterError("invalid_type", "'receipts' must be a list or null.")
    if now_utc is not None and type(now_utc) is not str:
        raise LiveAdapterError("invalid_type", "'now_utc' must be an RFC 3339 string or null.")

    return build_live_v4_request(
        raw_plan,
        event_index=event_index,
        weather_cache=weather_cache,
        weather_selectors=weather_selectors,
        receipts=receipts,
        now_utc=now_utc,
        registered_sites=registered_sites,
    )
