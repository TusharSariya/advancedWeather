"""Event-window vs. provider-coverage scheduler and bounded refresh gate (M6.3.4 / #838).

Intersects an observing plan's event window ``[valid_start_utc, valid_end_utc]``
with declared provider forecast coverage horizons:
- ``wn3`` (``weathernext-3`` / ``res_0p1``): 360 h (15 days), 6-hourly synoptic runs
- ``hrdps`` (``eccc-hrdps`` / ``hrdps-continental-2.5km``): 48 h, 6-hourly cycles
- ``ovation`` (``swpc-ovation`` / ``ovation-aurora-short-term``): 30 m (aurora only)

Classifies each applicable provider and the overall plan into explicit states:
- ``distant``: Event starts beyond every applicable provider's horizon. Triggers
  ZERO weather downloads (``download_permitted=False``, ``network_fetches=0``),
  invents ZERO weather conditions, and returns exact UTC and ``America/St_Johns``
  next-check instants for when each provider enters range.
- ``overlapping``: Part of the event window is within coverage (either one
  provider covers while another is still distant, or the window extends past a
  provider's final horizon lead). Bounded refresh runs ONLY for covered in-range
  hours; the uncovered tail is explicitly marked out-of-coverage with its next
  check time.
- ``in_range``: Every applicable provider covers the full window. Runs bounded
  on-demand refresh through ``ProviderCachePolicy`` (``wn3_refresh`` /
  ``hrdps_refresh`` / ``policy.get_or_fetch``) when cache misses or is stale,
  reusing cached records at 0 fetches on repeat reads.
- ``stale``: Cached evidence exists at cutoff but is stale or expired and was
  not refreshed to current. Never silently falls back to fixtures; surfaces
  explicit freshness reasons and next check.
- ``offline``: Network access disabled. Never attempts fetches
  (``network_attempts=0``), replays eligible cached snapshots with explicit age
  (``age_seconds``, ``age_human``, ``received_utc``, ``received_local``,
  ``expires_utc``, ``expired``), and keeps missing cache entries explicitly
  ``unavailable``.
- ``past_window``: Event window has already ended at ``horizon_anchor_utc``.

Enforces:
- ADR 0001: UTC joins, ``America/St_Johns`` display, separate release/receipt/
  valid/expiry times, decision-cutoff horizon freeze (no late receipts or future
  horizon leakage into earlier decisions).
- ADR 0002: Traceable provenance, explicit unavailable/stale/expired reporting,
  no silent fixture fallback, no uncalibrated trip-success probability claims.
- Privacy & spend: Rejects private coordinate keys and raw coordinate pairs;
  enforces ``$0`` default / ``$20`` max M6 USD cap via ``ProviderCachePolicy``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re
from typing import Any, Callable, Mapping, Sequence

from .hrdps_refresh import (
    DEFAULT_HRDPS_PRICING,
    DEFAULT_HRDPS_RIGHTS,
    HRDPS_CADENCE_HOURS,
    HRDPS_ESTIMATED_RELEASE_DELAY_HOURS,
    HRDPS_MAX_PUBLISHED_LEAD_HOURS,
    HRDPS_PRODUCT_ID,
    HRDPS_PROVIDER_ID,
    HRDPSCycleManifest,
    HRDPSLayerSpec,
    hrdps_next_useful_check,
    refresh_hrdps_for_window,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PlanValidationError,
    _format_utc,
    parse_local_wall_time,
    parse_rfc3339_instant,
    to_st_johns_display,
    validate_observing_plan,
)
from .provider_cache_policy import (
    BudgetCeilings,
    CacheKey,
    FORBIDDEN_COORDINATE_KEYS,
    FetchResult,
    PROBABILITY_CLAIM_STATUS,
    PolicyError,
    PricingDeclaration,
    ProviderCachePolicy,
    SILENT_FALLBACK_PERMITTED,
    TransferRejectedError,
    TransferRequest,
    TransferRights,
    _check_no_private_coords,
    _parse_utc,
    _to_microusd,
    next_useful_check,
)
from .wn3_refresh import (
    CANONICAL_FIELD_UNITS as WN3_CANONICAL_FIELD_UNITS,
    CandidateSite,
    DEFAULT_MAX_COST_USD as WN3_DEFAULT_MAX_COST_USD,
    FIELDS as WN3_FIELDS,
    M6_MAX_COST_USD,
    MAX_LEAD_HOURS as WN3_MAX_LEAD_HOURS,
    MIN_LEAD_HOURS as WN3_MIN_LEAD_HOURS,
    PRODUCT_ID as WN3_PRODUCT_ID,
    PROVIDER_ID as WN3_PROVIDER_ID,
    PUBLIC_TOWN_CELLS as WN3_PUBLIC_TOWN_CELLS,
    WN3EventWindow,
    bounded_wn3_ceilings,
    refresh_wn3_candidates,
)


SCHEDULE_SCHEMA_VERSION = "avalon-weather-check-schedule/v1"
SCHEDULE_STATES: tuple[str, ...] = (
    "distant",
    "overlapping",
    "in_range",
    "stale",
    "offline",
    "past_window",
)
COVERAGE_STATES: tuple[str, ...] = (
    "distant",
    "overlapping",
    "in_range",
    "past_window",
)

OVATION_PROVIDER_ID = "swpc-ovation"
OVATION_PRODUCT_ID = "ovation-aurora-short-term"
OVATION_HORIZON_MINUTES = 30
OVATION_CADENCE_MINUTES = 5
OVATION_LICENCE = "NOAA SWPC Public Domain (U.S. Government Work)"
OVATION_ATTRIBUTION = "NOAA Space Weather Prediction Center (SWPC) OVATION"
OVATION_PRICING = PricingDeclaration(
    pricing_model="free_public",
    currency="USD",
    unit_rate_usd=0,
    unit="request",
    estimated_cost_usd=0,
    pricing_evidence="NOAA SWPC public JSON product (free public, $0 USD); https://www.swpc.noaa.gov/products/aurora-30-minute-forecast",
)
OVATION_RIGHTS = TransferRights(
    licence=OVATION_LICENCE,
    store_allowed=True,
    share_allowed=False,
    attribution=OVATION_ATTRIBUTION,
    revoked=False,
)

DEFAULT_WN3_FIELDS: tuple[str, ...] = ("total_cloud_cover",)
DEFAULT_HRDPS_LAYERS: tuple[str, ...] = ("cloud",)
DEFAULT_SITE_IDS: tuple[str, ...] = ("st-johns", "whitbourne")
DEFAULT_EVENT_CLASS = "eclipse"
DEFAULT_MAX_COST_USD = WN3_DEFAULT_MAX_COST_USD
DEFAULT_PINNED_REPLAY_ISSUE = 739

_HOUR = timedelta(hours=1)
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_RAW_COORD_PAIR_RE = re.compile(
    r"(?:^|[^0-9A-Za-z])[+-]?\d{1,3}\.\d{3,}\s*,\s*[+-]?\d{1,3}\.\d{3,}(?:[^0-9A-Za-z]|$)"
)
_COORD_LABEL_TOKENS = ("lat=", "lon=", "lng=", "latitude=", "longitude=", "gps=")

_ALLOWED_PAYLOAD_KEYS = frozenset(
    {
        "plan",
        "event_id",
        "event_class",
        "valid_start_utc",
        "valid_end_utc",
        "local_start_wall",
        "local_end_wall",
        "now_utc",
        "decision_cutoff_utc",
        "site_ids",
        "providers",
        "offline",
        "wn3_fields",
        "wn3_run_utc",
        "wn3_revision",
        "hrdps_layers",
        "max_cost_usd",
        "stale_after_seconds",
        "evidence_kind",
    }
)


class ScheduleValidationError(PolicyError):
    """Structured validation error for weather check schedule requests."""


@dataclass(frozen=True)
class ProviderCoverageSpec:
    """Declared forecast horizon and freshness cadence for a weather provider."""

    alias: str
    provider_id: str
    product_id: str
    horizon_seconds: int
    cadence_seconds: int
    default_stale_after_seconds: int
    event_classes: tuple[str, ...] | None  # None means all event classes
    role: str
    estimated_release_delay_hours: int | None = None
    pricing_model: str = "free_public"
    max_cost_usd: Decimal = Decimal("0")

    @property
    def horizon_delta(self) -> timedelta:
        return timedelta(seconds=self.horizon_seconds)

    @property
    def horizon_label(self) -> str:
        if self.horizon_seconds % 86400 == 0:
            days = self.horizon_seconds // 86400
            return f"{self.horizon_seconds // 3600}h ({days}d)"
        if self.horizon_seconds % 3600 == 0:
            return f"{self.horizon_seconds // 3600}h"
        return f"{self.horizon_seconds // 60}m"

    def applies_to(self, event_class: str) -> bool:
        if self.event_classes is None:
            return True
        return event_class in self.event_classes

    def summary(self) -> dict[str, Any]:
        return {
            "alias": self.alias,
            "provider_id": self.provider_id,
            "product_id": self.product_id,
            "horizon_seconds": self.horizon_seconds,
            "horizon_label": self.horizon_label,
            "cadence_seconds": self.cadence_seconds,
            "default_stale_after_seconds": self.default_stale_after_seconds,
            "event_classes": list(self.event_classes) if self.event_classes is not None else "all",
            "role": self.role,
            "pricing_model": self.pricing_model,
            "max_cost_usd": str(self.max_cost_usd),
        }


PROVIDER_SPECS: dict[str, ProviderCoverageSpec] = {
    "wn3": ProviderCoverageSpec(
        alias="wn3",
        provider_id=WN3_PROVIDER_ID,
        product_id=WN3_PRODUCT_ID,
        horizon_seconds=WN3_MAX_LEAD_HOURS * 3600,
        cadence_seconds=6 * 3600,
        default_stale_after_seconds=12 * 3600,
        event_classes=None,
        role="ensemble_planning_forecast",
        estimated_release_delay_hours=None,
        pricing_model="priced_or_free_bounded",
        max_cost_usd=M6_MAX_COST_USD,
    ),
    "hrdps": ProviderCoverageSpec(
        alias="hrdps",
        provider_id=HRDPS_PROVIDER_ID,
        product_id=HRDPS_PRODUCT_ID,
        horizon_seconds=HRDPS_MAX_PUBLISHED_LEAD_HOURS * 3600,
        cadence_seconds=HRDPS_CADENCE_HOURS * 3600,
        default_stale_after_seconds=9 * 3600,
        event_classes=None,
        role="deterministic_regional_refinement",
        estimated_release_delay_hours=HRDPS_ESTIMATED_RELEASE_DELAY_HOURS,
        pricing_model="free_public",
        max_cost_usd=Decimal("0"),
    ),
    "ovation": ProviderCoverageSpec(
        alias="ovation",
        provider_id=OVATION_PROVIDER_ID,
        product_id=OVATION_PRODUCT_ID,
        horizon_seconds=OVATION_HORIZON_MINUTES * 60,
        cadence_seconds=OVATION_CADENCE_MINUTES * 60,
        default_stale_after_seconds=20 * 60,
        event_classes=("aurora",),
        role="short_term_aurora_oval_forecast",
        estimated_release_delay_hours=None,
        pricing_model="free_public",
        max_cost_usd=Decimal("0"),
    ),
}

PROVIDER_ALIAS_BY_ID: dict[str, str] = {
    spec.provider_id: alias for alias, spec in PROVIDER_SPECS.items()
}


def _check_privacy(obj: Any, path: str = "") -> None:
    """Reject private coordinate keys, bare coordinate pairs, and label tokens."""
    if type(obj) is dict:
        for key, value in obj.items():
            if type(key) is not str:
                raise ScheduleValidationError("invalid_input", f"Non-string key at '{path}'.")
            if key.lower() in FORBIDDEN_COORDINATE_KEYS:
                raise ScheduleValidationError(
                    "private_coordinates_forbidden",
                    f"Private coordinate key '{path}{key}' is forbidden in weather check schedules.",
                )
            _check_privacy(value, f"{path}{key}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _check_privacy(item, f"{path}[{idx}].")
    elif type(obj) is str:
        if _RAW_COORD_PAIR_RE.search(obj):
            raise ScheduleValidationError(
                "private_coordinates_forbidden",
                f"Raw coordinate pair is forbidden at '{path}'.",
            )
        lowered = obj.lower()
        if any(tok in lowered for tok in _COORD_LABEL_TOKENS):
            raise ScheduleValidationError(
                "private_coordinates_forbidden",
                f"Raw coordinate label is forbidden at '{path}'.",
            )


def _strict_parse_utc(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise ScheduleValidationError("invalid_timestamp", f"{label}: {exc.message}") from exc


def _strict_parse_local(value: Any, label: str) -> datetime:
    try:
        return parse_local_wall_time(value, DISPLAY_TIMEZONE, label=label)
    except PlanValidationError as exc:
        raise ScheduleValidationError("invalid_timestamp", f"{label}: {exc.message}") from exc


def _floor_hour(dt: datetime) -> datetime:
    return dt.replace(minute=0, second=0, microsecond=0)


def _ceil_hour(dt: datetime) -> datetime:
    if dt.minute == 0 and dt.second == 0 and dt.microsecond == 0:
        return dt
    return _floor_hour(dt) + _HOUR


def _latest_synoptic_run_dt(anchor_dt: datetime) -> datetime:
    hour_block = (anchor_dt.hour // 6) * 6
    return anchor_dt.replace(hour=hour_block, minute=0, second=0, microsecond=0)


def _local_display(utc_str: str | None) -> dict[str, Any] | None:
    return to_st_johns_display(utc_str) if utc_str is not None else None


def format_duration_human(seconds: float | int) -> str:
    """Format a non-negative duration in seconds into a concise deterministic string."""
    total = int(max(0.0, float(seconds)))
    if total == 0:
        return "0s"
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs and not days and not hours:
        parts.append(f"{secs}s")
    return " ".join(parts) if parts else "0s"


def compute_snapshot_age(
    received_utc: str,
    expires_utc: str,
    now_utc: str,
    *,
    release_utc: str | None = None,
    stale_after_seconds: int | None = None,
    evidence_kind: str = "unknown",
    revision: str | None = None,
    key_id: str | None = None,
    field: str | None = None,
    spatial_footprint: str | None = None,
) -> dict[str, Any]:
    """Compute exact snapshot age, expiry, and staleness relative to ``now_utc``.

    Preserves separate UTC and ``America/St_Johns`` representations per ADR 0001
    and flags clock conflicts (``received_utc > now_utc`` or ``release_utc > received_utc``)
    explicitly rather than clamping them silently to fresh.
    """
    rec_dt = _strict_parse_utc(received_utc, "received_utc")
    exp_dt = _strict_parse_utc(expires_utc, "expires_utc")
    now_dt = _strict_parse_utc(now_utc, "now_utc")
    rel_dt = _strict_parse_utc(release_utc, "release_utc") if release_utc is not None else None

    rec_str = _format_utc(rec_dt)
    exp_str = _format_utc(exp_dt)
    rel_str = _format_utc(rel_dt) if rel_dt is not None else None

    delta_seconds = (now_dt - rec_dt).total_seconds()
    clock_conflict = delta_seconds < 0 or (rel_dt is not None and rel_dt > rec_dt)
    age_seconds = round(max(0.0, delta_seconds), 3)
    expired = exp_dt <= now_dt

    stale_by_age = False
    if stale_after_seconds is not None:
        if type(stale_after_seconds) is not int or stale_after_seconds <= 0:
            raise ScheduleValidationError("invalid_input", "'stale_after_seconds' must be a positive integer.")
        stale_by_age = delta_seconds >= stale_after_seconds

    stale = expired or stale_by_age
    if clock_conflict:
        freshness_status = "unverified"
        reason: str | None = "clock_conflict"
    elif expired:
        freshness_status = "expired"
        reason = "snapshot_expired"
    elif stale_by_age:
        freshness_status = "stale"
        reason = "snapshot_stale"
    else:
        freshness_status = "current"
        reason = None

    return {
        "key_id": key_id,
        "field": field,
        "spatial_footprint": spatial_footprint,
        "revision": revision,
        "evidence_kind": evidence_kind,
        "release_utc": rel_str,
        "release_local": _local_display(rel_str),
        "received_utc": rec_str,
        "received_local": _local_display(rec_str),
        "expires_utc": exp_str,
        "expires_local": _local_display(exp_str),
        "age_seconds": age_seconds,
        "age_human": format_duration_human(age_seconds),
        "stale_after_seconds": stale_after_seconds,
        "expired": expired,
        "stale": stale,
        "clock_conflict": clock_conflict,
        "freshness_status": freshness_status,
        "reason": reason,
    }


def _normalize_provider_alias(raw: str) -> str:
    if type(raw) is not str or not raw:
        raise ScheduleValidationError("invalid_provider", "Provider identifier must be a non-empty string.")
    lowered = raw.strip().lower()
    if lowered in PROVIDER_SPECS:
        return lowered
    if lowered in PROVIDER_ALIAS_BY_ID:
        return PROVIDER_ALIAS_BY_ID[lowered]
    raise ScheduleValidationError(
        "invalid_provider",
        f"Unsupported provider '{raw}'; expected one of: {', '.join(sorted(PROVIDER_SPECS))}.",
    )


def select_applicable_providers(
    event_class: str,
    requested_providers: Sequence[str] | None = None,
) -> tuple[ProviderCoverageSpec, ...]:
    """Select declared provider specs applicable to ``event_class``."""
    if type(event_class) is not str or not _SAFE_ID_RE.fullmatch(event_class):
        raise ScheduleValidationError("invalid_event_class", "'event_class' must be a safe non-empty identifier.")
    if requested_providers is not None:
        if not isinstance(requested_providers, (list, tuple)) or not requested_providers:
            raise ScheduleValidationError("invalid_provider", "'providers' must be a non-empty list of provider IDs.")
        seen: set[str] = set()
        selected: list[ProviderCoverageSpec] = []
        for item in requested_providers:
            alias = _normalize_provider_alias(item)
            if alias not in seen:
                seen.add(alias)
                selected.append(PROVIDER_SPECS[alias])
        return tuple(selected)
    return tuple(spec for spec in PROVIDER_SPECS.values() if spec.applies_to(event_class))


def _resolve_wn3_sites(site_ids: Sequence[str]) -> tuple[CandidateSite, ...]:
    sites: list[CandidateSite] = []
    for sid in site_ids:
        if sid not in WN3_PUBLIC_TOWN_CELLS:
            raise ScheduleValidationError(
                "invalid_site",
                f"Unknown public candidate site '{sid}' for WeatherNext 3; registered: {', '.join(sorted(WN3_PUBLIC_TOWN_CELLS))}.",
            )
        sites.append(CandidateSite(site_id=sid, cell_id=WN3_PUBLIC_TOWN_CELLS[sid]))
    return tuple(sites)


def _validate_site_ids(site_ids: Sequence[str] | None) -> tuple[str, ...]:
    if site_ids is None:
        return DEFAULT_SITE_IDS
    if not isinstance(site_ids, (list, tuple)) or not site_ids:
        raise ScheduleValidationError("invalid_site", "'site_ids' must be a non-empty list.")
    result: list[str] = []
    seen: set[str] = set()
    for raw in site_ids:
        _check_privacy(raw, "site_ids[]")
        if type(raw) is not str or not _SAFE_ID_RE.fullmatch(raw):
            raise ScheduleValidationError("invalid_site", f"Invalid site identifier '{raw}'.")
        sid = raw.lower()
        if sid not in seen:
            seen.add(sid)
            result.append(sid)
    return tuple(result)


def _validate_max_cost_usd(raw: Decimal | float | int | str | None) -> Decimal:
    effective = DEFAULT_MAX_COST_USD if raw is None else raw
    micro = _to_microusd(effective, "max_cost_usd")
    cap_micro = _to_microusd(M6_MAX_COST_USD, "M6_MAX_COST_USD")
    if micro > cap_micro:
        raise ScheduleValidationError(
            "cost_ceiling_exceeds_m6_cap",
            f"Requested max_cost_usd exceeds M6 cap of ${M6_MAX_COST_USD} USD.",
        )
    return Decimal(str(effective))


def _compute_provider_next_check(
    spec: ProviderCoverageSpec,
    target_utc: str,
    now_str: str,
) -> dict[str, Any]:
    if spec.alias == "hrdps":
        return hrdps_next_useful_check(
            target_utc,
            now_str,
            max_lead_hours=spec.horizon_seconds // 3600,
            cadence_hours=spec.cadence_seconds // 3600,
            estimated_release_delay_hours=spec.estimated_release_delay_hours or HRDPS_ESTIMATED_RELEASE_DELAY_HOURS,
        )
    target_dt = _strict_parse_utc(target_utc, "target_utc")
    now_dt = _strict_parse_utc(now_str, "now_utc")
    horizon_entry_dt = target_dt - spec.horizon_delta
    if now_dt < horizon_entry_dt:
        check_utc = _format_utc(horizon_entry_dt)
        return {
            "status": "beyond_horizon",
            "reason": "event_beyond_provider_horizon",
            "next_check_utc": check_utc,
            "next_check_local": _local_display(check_utc),
            "display_timezone": DISPLAY_TIMEZONE,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
    if now_dt >= target_dt:
        return {
            "status": "window_started",
            "reason": "event_window_started_or_passed",
            "next_check_utc": None,
            "next_check_local": None,
            "display_timezone": DISPLAY_TIMEZONE,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
    if spec.cadence_seconds >= 3600 and spec.cadence_seconds % 3600 == 0:
        return next_useful_check(
            target_utc,
            now_str,
            horizon_hours=spec.horizon_seconds // 3600,
            cadence_hours=spec.cadence_seconds // 3600,
        )
    epoch_seconds = int(now_dt.timestamp())
    step_seconds = spec.cadence_seconds
    next_seconds = ((epoch_seconds // step_seconds) + 1) * step_seconds
    next_dt = min(datetime.fromtimestamp(next_seconds, tz=timezone.utc), target_dt)
    check_utc = _format_utc(next_dt)
    return {
        "status": "within_horizon",
        "reason": "awaiting_next_cycle",
        "next_check_utc": check_utc,
        "next_check_local": _local_display(check_utc),
        "display_timezone": DISPLAY_TIMEZONE,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }


def intersect_provider_horizon(
    spec: ProviderCoverageSpec,
    window_start_dt: datetime,
    window_end_dt: datetime,
    horizon_anchor_dt: datetime,
    now_dt: datetime,
) -> dict[str, Any]:
    """Intersect ``[window_start_dt, window_end_dt]`` with ``spec``'s forecast horizon.

    Anchors horizon reach at ``horizon_anchor_dt`` (= ``min(now_dt, cutoff_dt)``
    when a cutoff is active) so historical cutoffs never leak future forecast reach.
    """
    horizon_end_dt = horizon_anchor_dt + spec.horizon_delta
    window_start_utc = _format_utc(window_start_dt)
    window_end_utc = _format_utc(window_end_dt)
    horizon_anchor_utc = _format_utc(horizon_anchor_dt)
    horizon_end_utc = _format_utc(horizon_end_dt)
    now_utc = _format_utc(now_dt)

    entry_dt = window_start_dt - spec.horizon_delta
    entry_utc = _format_utc(entry_dt)
    seconds_until_entry = max(0.0, (entry_dt - horizon_anchor_dt).total_seconds())

    base: dict[str, Any] = {
        "alias": spec.alias,
        "provider_id": spec.provider_id,
        "product_id": spec.product_id,
        "role": spec.role,
        "horizon_seconds": spec.horizon_seconds,
        "horizon_label": spec.horizon_label,
        "horizon_anchor_utc": horizon_anchor_utc,
        "horizon_anchor_local": _local_display(horizon_anchor_utc),
        "horizon_end_utc": horizon_end_utc,
        "horizon_end_local": _local_display(horizon_end_utc),
        "enters_range_utc": entry_utc,
        "enters_range_local": _local_display(entry_utc),
        "seconds_until_entry": round(seconds_until_entry, 3),
        "time_until_entry_human": format_duration_human(seconds_until_entry),
        "window_start_utc": window_start_utc,
        "window_end_utc": window_end_utc,
    }

    if window_end_dt < horizon_anchor_dt:
        return {
            **base,
            "coverage_state": "past_window",
            "coverage_reason": "event_window_ended",
            "covered_start_utc": None,
            "covered_end_utc": None,
            "covered_start_local": None,
            "covered_end_local": None,
            "uncovered_tail_start_utc": None,
            "uncovered_tail_end_utc": None,
            "uncovered_tail_start_local": None,
            "uncovered_tail_end_local": None,
            "next_useful_check_utc": None,
            "next_useful_check_local": None,
            "next_check_detail": None,
        }

    if window_start_dt > horizon_end_dt:
        next_detail = _compute_provider_next_check(spec, window_start_utc, horizon_anchor_utc)
        next_utc = next_detail["next_check_utc"]
        return {
            **base,
            "coverage_state": "distant",
            "coverage_reason": "beyond_horizon",
            "covered_start_utc": None,
            "covered_end_utc": None,
            "covered_start_local": None,
            "covered_end_local": None,
            "uncovered_tail_start_utc": window_start_utc,
            "uncovered_tail_end_utc": window_end_utc,
            "uncovered_tail_start_local": _local_display(window_start_utc),
            "uncovered_tail_end_local": _local_display(window_end_utc),
            "next_useful_check_utc": next_utc,
            "next_useful_check_local": _local_display(next_utc),
            "next_check_detail": next_detail,
        }

    covered_start_dt = max(window_start_dt, horizon_anchor_dt)
    covered_end_dt = min(window_end_dt, horizon_end_dt)
    covered_start_utc = _format_utc(covered_start_dt)
    covered_end_utc = _format_utc(covered_end_dt)

    if window_end_dt > horizon_end_dt:
        tail_start_utc = horizon_end_utc
        next_detail = _compute_provider_next_check(spec, window_end_utc, now_utc)
        next_utc = next_detail["next_check_utc"]
        return {
            **base,
            "coverage_state": "overlapping",
            "coverage_reason": "partial_horizon_overlap",
            "covered_start_utc": covered_start_utc,
            "covered_end_utc": covered_end_utc,
            "covered_start_local": _local_display(covered_start_utc),
            "covered_end_local": _local_display(covered_end_utc),
            "uncovered_tail_start_utc": tail_start_utc,
            "uncovered_tail_end_utc": window_end_utc,
            "uncovered_tail_start_local": _local_display(tail_start_utc),
            "uncovered_tail_end_local": _local_display(window_end_utc),
            "next_useful_check_utc": next_utc,
            "next_useful_check_local": _local_display(next_utc),
            "next_check_detail": next_detail,
        }

    # Window end lies within horizon; check if start was already before horizon_anchor_dt.
    if window_start_dt < horizon_anchor_dt:
        next_detail = _compute_provider_next_check(spec, window_end_utc, now_utc)
        return {
            **base,
            "coverage_state": "overlapping",
            "coverage_reason": "window_already_started_partial_remaining",
            "covered_start_utc": covered_start_utc,
            "covered_end_utc": covered_end_utc,
            "covered_start_local": _local_display(covered_start_utc),
            "covered_end_local": _local_display(covered_end_utc),
            "uncovered_tail_start_utc": None,
            "uncovered_tail_end_utc": None,
            "uncovered_tail_start_local": None,
            "uncovered_tail_end_local": None,
            "next_useful_check_utc": next_detail["next_check_utc"],
            "next_useful_check_local": next_detail["next_check_local"],
            "next_check_detail": next_detail,
        }

    return {
        **base,
        "coverage_state": "in_range",
        "coverage_reason": "within_horizon",
        "covered_start_utc": covered_start_utc,
        "covered_end_utc": covered_end_utc,
        "covered_start_local": _local_display(covered_start_utc),
        "covered_end_local": _local_display(covered_end_utc),
        "uncovered_tail_start_utc": None,
        "uncovered_tail_end_utc": None,
        "uncovered_tail_start_local": None,
        "uncovered_tail_end_local": None,
        "next_useful_check_utc": None,
        "next_useful_check_local": None,
        "next_check_detail": None,
    }


def _inspect_cached_snapshots(
    policy: ProviderCachePolicy | None,
    spec: ProviderCoverageSpec,
    *,
    window_start_dt: datetime,
    window_end_dt: datetime,
    now_str: str,
    cutoff_str: str | None,
    stale_after_seconds: int,
    allowed_footprints: set[str] | None = None,
) -> dict[str, Any]:
    """Read-only cache inspection with explicit snapshot age and ADR 0001 exclusion counts."""
    if policy is None:
        return {
            "snapshots": [],
            "eligible_count": 0,
            "stale_count": 0,
            "expired_count": 0,
            "late_excluded_count": 0,
            "revoked_count": 0,
            "unverified_count": 0,
            "oldest_snapshot": None,
            "newest_snapshot": None,
            "freshness_status": "unavailable",
            "reason": "no_cache_store",
        }

    rows = policy.query_coverage(
        provider_id=spec.provider_id,
        product_id=spec.product_id,
        now_utc=now_str,
        decision_cutoff_utc=cutoff_str,
        include_unavailable=True,
    )

    matching: list[dict[str, Any]] = []
    late_excluded = 0
    revoked_count = 0
    for row in rows:
        row_start = _strict_parse_utc(row["valid_start_utc"], "record.valid_start_utc")
        row_end = _strict_parse_utc(row["valid_end_utc"], "record.valid_end_utc")
        if row_end < window_start_dt or row_start > window_end_dt:
            continue
        if allowed_footprints is not None and row["spatial_footprint"] not in allowed_footprints:
            continue
        reason = row.get("reason")
        if reason in ("receipt_after_cutoff", "release_after_cutoff"):
            late_excluded += 1
            continue
        if reason == "rights_revoked":
            revoked_count += 1
            continue
        age_info = compute_snapshot_age(
            row["received_utc"],
            row["expires_utc"],
            now_str,
            release_utc=row.get("release_utc"),
            stale_after_seconds=stale_after_seconds,
            evidence_kind=row.get("evidence_kind", "unknown"),
            revision=row.get("revision"),
            key_id=row.get("key_id"),
            field=row.get("field"),
            spatial_footprint=row.get("spatial_footprint"),
        )
        age_info["valid_start_utc"] = row["valid_start_utc"]
        age_info["valid_end_utc"] = row["valid_end_utc"]
        age_info["availability_status"] = row.get("availability_status", "unavailable")
        matching.append(age_info)

    if not matching:
        if revoked_count > 0:
            reason = "rights_revoked"
        elif late_excluded > 0:
            reason = "receipt_after_cutoff"
        else:
            reason = "missing"
        return {
            "snapshots": [],
            "eligible_count": 0,
            "stale_count": 0,
            "expired_count": 0,
            "late_excluded_count": late_excluded,
            "revoked_count": revoked_count,
            "unverified_count": 0,
            "superseded_count": 0,
            "oldest_snapshot": None,
            "newest_snapshot": None,
            "freshness_status": "unavailable",
            "reason": reason,
        }

    # Select latest eligible record per (spatial_footprint, field, valid_start_utc, valid_end_utc)
    # matching event_index.deduplicate_editions:
    # - A newer current revision supersedes an older expired revision.
    # - A newer expired revision NEVER silently falls back to an older current revision.
    by_slot: dict[tuple[str | None, str | None, str, str], list[dict[str, Any]]] = {}
    for snap in matching:
        slot_key = (
            snap.get("spatial_footprint"),
            snap.get("field"),
            snap["valid_start_utc"],
            snap["valid_end_utc"],
        )
        by_slot.setdefault(slot_key, []).append(snap)

    winners: list[dict[str, Any]] = []
    superseded_count = 0
    for slot_key in sorted(by_slot.keys()):
        candidates = sorted(
            by_slot[slot_key],
            key=lambda s: (
                _strict_parse_utc(s["received_utc"], "received_utc"),
                _strict_parse_utc(s["release_utc"], "release_utc") if s.get("release_utc") else datetime(1970, 1, 1, tzinfo=timezone.utc),
                s.get("revision") or "",
                s.get("key_id") or "",
            ),
            reverse=True,
        )
        winners.append(candidates[0])
        superseded_count += len(candidates) - 1

    expired_count = sum(1 for s in winners if s["expired"])
    unverified_count = sum(1 for s in winners if s["clock_conflict"])
    stale_count = sum(1 for s in winners if s["stale"] and not s["expired"] and not s["clock_conflict"])
    eligible_count = sum(1 for s in winners if s["freshness_status"] == "current")

    by_age = sorted(winners, key=lambda s: s["age_seconds"])
    newest_snapshot = by_age[0]
    oldest_snapshot = by_age[-1]

    if unverified_count > 0 and eligible_count == 0:
        freshness = "unverified"
        reason = "clock_conflict"
    elif expired_count > 0 and eligible_count == 0:
        freshness = "expired"
        reason = "snapshot_expired"
    elif stale_count > 0 and eligible_count == 0:
        freshness = "stale"
        reason = "snapshot_stale"
    elif eligible_count == len(winners):
        freshness = "current"
        reason = None
    elif expired_count > 0:
        freshness = "expired"
        reason = "partial_snapshot_expired"
    else:
        freshness = "stale"
        reason = "partial_snapshot_stale"

    return {
        "snapshots": winners,
        "eligible_count": eligible_count,
        "stale_count": stale_count,
        "expired_count": expired_count,
        "late_excluded_count": late_excluded,
        "revoked_count": revoked_count,
        "unverified_count": unverified_count,
        "superseded_count": superseded_count,
        "oldest_snapshot": oldest_snapshot,
        "newest_snapshot": newest_snapshot,
        "freshness_status": freshness,
        "reason": reason,
    }


def _bounded_wn3_refresh_window(
    covered_start_dt: datetime,
    covered_end_dt: datetime,
    run_dt: datetime,
    cutoff_dt: datetime,
    *,
    partial_tail: bool = False,
) -> WN3EventWindow | None:
    """Compute a whole-hour ``WN3EventWindow`` strictly inside [run+1h, run+360h]."""
    first_dt = max(_floor_hour(covered_start_dt), run_dt + WN3_MIN_LEAD_HOURS * _HOUR)
    end_bound = _floor_hour(covered_end_dt) if partial_tail else _ceil_hour(covered_end_dt)
    last_dt = min(end_bound, run_dt + WN3_MAX_LEAD_HOURS * _HOUR)
    if last_dt < first_dt:
        return None
    return WN3EventWindow(
        run_utc=_format_utc(run_dt),
        valid_start_utc=_format_utc(first_dt),
        valid_end_utc=_format_utc(last_dt),
        decision_cutoff_utc=_format_utc(cutoff_dt),
    )


def _derive_overall_state(
    provider_entries: Sequence[dict[str, Any]],
    *,
    offline: bool,
) -> str:
    if offline:
        return "offline"
    cov_states = [entry["coverage_state"] for entry in provider_entries]
    if all(cs == "past_window" for cs in cov_states):
        return "past_window"
    active = [entry for entry in provider_entries if entry["coverage_state"] != "past_window"]
    active_cov = [entry["coverage_state"] for entry in active]
    if all(cs == "distant" for cs in active_cov):
        return "distant"
    # Any active in-range/overlapping provider whose cached state ended up stale or expired.
    if any(
        entry["coverage_state"] in ("in_range", "overlapping")
        and entry["freshness_status"] in ("stale", "expired")
        for entry in active
    ):
        return "stale"
    if all(cs == "in_range" for cs in active_cov):
        return "in_range"
    return "overlapping"


def _allowed_footprints_for_provider(spec: ProviderCoverageSpec, site_ids: tuple[str, ...]) -> set[str] | None:
    if spec.alias == "wn3":
        fps: set[str] = set()
        for sid in site_ids:
            if sid in WN3_PUBLIC_TOWN_CELLS:
                fps.add(f"wn3-cell-{WN3_PUBLIC_TOWN_CELLS[sid]}-{sid}")
        return fps or None
    return set(site_ids)


def evaluate_weather_check_schedule(
    *,
    valid_start_utc: str,
    valid_end_utc: str,
    now_utc: str,
    decision_cutoff_utc: str | None = None,
    event_id: str | None = None,
    event_class: str = DEFAULT_EVENT_CLASS,
    site_ids: Sequence[str] | None = None,
    providers: Sequence[str] | None = None,
    offline: bool = False,
    policy: ProviderCachePolicy | None = None,
    wn3_fields: Sequence[str] | None = None,
    wn3_run_utc: str | None = None,
    wn3_revision: str | None = None,
    wn3_fetch: Callable[[CandidateSite, str, WN3EventWindow], FetchResult | bytes] | None = None,
    wn3_expires_utc: str | None = None,
    wn3_pricing: PricingDeclaration | None = None,
    wn3_rights: TransferRights | None = None,
    hrdps_manifests: Sequence[HRDPSCycleManifest] | None = None,
    hrdps_fetch: Callable[[HRDPSLayerSpec, HRDPSCycleManifest, int], FetchResult | bytes] | None = None,
    hrdps_layers: Sequence[str] | None = None,
    hrdps_pricing: PricingDeclaration = DEFAULT_HRDPS_PRICING,
    hrdps_rights: TransferRights = DEFAULT_HRDPS_RIGHTS,
    ovation_fetch: Callable[[], FetchResult | bytes] | None = None,
    ovation_revision: str = "latest",
    ovation_expires_utc: str | None = None,
    ovation_estimated_bytes: int = 256 * 1024,
    evidence_kind: str = "provider",
    max_cost_usd: Decimal | float | int | str = DEFAULT_MAX_COST_USD,
    stale_after_seconds: Mapping[str, int] | None = None,
    plan_revision: str | None = None,
    plan_id: str | None = None,
) -> dict[str, Any]:
    """Intersect an event window with provider coverage and optionally run bounded refreshes.

    Distant events trigger ZERO downloads and return exact UTC and ``America/St_Johns``
    next-check times without inventing weather conditions. Offline calls never invoke
    any transport callback and explicitly report snapshot age for cached entries.
    """
    if type(offline) is not bool:
        raise ScheduleValidationError("invalid_input", "'offline' must be a boolean.")
    if type(evidence_kind) is not str or evidence_kind not in EVIDENCE_KINDS:
        raise ScheduleValidationError(
            "invalid_input",
            f"'evidence_kind' must be one of: {', '.join(EVIDENCE_KINDS)}.",
        )
    if event_id is not None:
        _check_privacy(event_id, "event_id")
        if type(event_id) is not str or not _SAFE_ID_RE.fullmatch(event_id):
            raise ScheduleValidationError("invalid_input", "'event_id' must be a safe non-empty identifier.")

    start_dt = _strict_parse_utc(valid_start_utc, "valid_start_utc")
    end_dt = _strict_parse_utc(valid_end_utc, "valid_end_utc")
    if end_dt < start_dt:
        raise ScheduleValidationError("invalid_window", "'valid_end_utc' must be >= 'valid_start_utc'.")
    now_dt = _strict_parse_utc(now_utc, "now_utc")
    cutoff_dt = (
        _strict_parse_utc(decision_cutoff_utc, "decision_cutoff_utc")
        if decision_cutoff_utc is not None
        else now_dt
    )
    # ADR 0001 freeze: never let forecast reach leak beyond an earlier decision cutoff.
    horizon_anchor_dt = min(now_dt, cutoff_dt)

    start_str = _format_utc(start_dt)
    end_str = _format_utc(end_dt)
    now_str = _format_utc(now_dt)
    cutoff_str = _format_utc(cutoff_dt)
    horizon_anchor_str = _format_utc(horizon_anchor_dt)

    norm_sites = _validate_site_ids(site_ids)
    specs = select_applicable_providers(event_class, providers)
    effective_max_cost = _validate_max_cost_usd(max_cost_usd)
    effective_wn3_fields = tuple(wn3_fields) if wn3_fields is not None else DEFAULT_WN3_FIELDS
    effective_hrdps_layers = tuple(hrdps_layers) if hrdps_layers is not None else DEFAULT_HRDPS_LAYERS

    # Pre-check budget consistency if a policy object is provided.
    if policy is not None and not isinstance(policy, ProviderCachePolicy):
        raise ScheduleValidationError("invalid_policy", "Expected ProviderCachePolicy instance.")
    policy_cost_micro = policy.ceilings.max_cost_microusd if policy is not None else _to_microusd(effective_max_cost, "max_cost_usd")
    max_cost_micro = _to_microusd(effective_max_cost, "max_cost_usd")
    effective_budget_micro = min(policy_cost_micro, max_cost_micro)

    provider_entries: list[dict[str, Any]] = []
    provider_map: dict[str, dict[str, Any]] = {}
    total_fetches = 0
    total_cache_hits = 0
    total_network_attempts = 0
    any_download_permitted = False
    stale_providers: list[str] = []
    expired_providers: list[str] = []
    unavailable_providers: list[str] = []

    for spec in specs:
        stale_threshold = (
            stale_after_seconds[spec.alias]
            if stale_after_seconds and spec.alias in stale_after_seconds
            else spec.default_stale_after_seconds
        )
        if type(stale_threshold) is not int or stale_threshold <= 0:
            raise ScheduleValidationError("invalid_input", f"stale_after_seconds for '{spec.alias}' must be a positive integer.")

        intersection = intersect_provider_horizon(
            spec, start_dt, end_dt, horizon_anchor_dt, now_dt
        )
        cov_state = intersection["coverage_state"]
        download_permitted = (not offline) and (cov_state in ("in_range", "overlapping"))
        if download_permitted:
            any_download_permitted = True

        allowed_fps = _allowed_footprints_for_provider(spec, norm_sites)
        fetches_executed = 0
        cache_hits = 0
        network_attempts = 0
        refresh_result_summary: dict[str, Any] | None = None
        refresh_skipped_reason: str | None = None

        if cov_state == "distant":
            # Critical invariant: distant events trigger ZERO downloads and NEVER inspect/invent weather.
            cache_audit = {
                "snapshots": [],
                "eligible_count": 0,
                "stale_count": 0,
                "expired_count": 0,
                "late_excluded_count": 0,
                "revoked_count": 0,
                "unverified_count": 0,
                "oldest_snapshot": None,
                "newest_snapshot": None,
                "freshness_status": "unavailable",
                "reason": "beyond_horizon",
            }
            refresh_skipped_reason = "beyond_horizon"
            entry_status = "distant"
            entry_reason: str | None = "beyond_horizon"
        elif cov_state == "past_window":
            cache_audit = _inspect_cached_snapshots(
                policy, spec,
                window_start_dt=start_dt, window_end_dt=end_dt,
                now_str=now_str, cutoff_str=cutoff_str,
                stale_after_seconds=stale_threshold,
                allowed_footprints=allowed_fps,
            )
            refresh_skipped_reason = "event_window_ended"
            entry_status = "past_window"
            entry_reason = "event_window_ended"
        elif offline:
            # Offline invariant: zero network attempts, replay eligible cache with exact age.
            cache_audit = _inspect_cached_snapshots(
                policy, spec,
                window_start_dt=start_dt, window_end_dt=end_dt,
                now_str=now_str, cutoff_str=cutoff_str,
                stale_after_seconds=stale_threshold,
                allowed_footprints=allowed_fps,
            )
            refresh_skipped_reason = "offline_mode"
            if cache_audit["eligible_count"] > 0:
                cache_hits = cache_audit["eligible_count"]
                entry_status = "offline_cached"
                entry_reason = None
            elif cache_audit["freshness_status"] in ("stale", "expired", "unverified"):
                entry_status = cache_audit["freshness_status"]
                entry_reason = cache_audit["reason"]
            else:
                entry_status = "unavailable"
                entry_reason = cache_audit["reason"]
        else:
            # Online and in_range / overlapping: inspect cache first, then bounded refresh if needed.
            cache_audit = _inspect_cached_snapshots(
                policy, spec,
                window_start_dt=start_dt, window_end_dt=end_dt,
                now_str=now_str, cutoff_str=cutoff_str,
                stale_after_seconds=stale_threshold,
                allowed_footprints=allowed_fps,
            )
            cov_start_dt = _strict_parse_utc(intersection["covered_start_utc"], "covered_start_utc")
            cov_end_dt = _strict_parse_utc(intersection["covered_end_utc"], "covered_end_utc")

            if spec.alias == "wn3" and policy is not None and wn3_fetch is not None:
                run_dt = (
                    _strict_parse_utc(wn3_run_utc, "wn3_run_utc")
                    if wn3_run_utc is not None
                    else _latest_synoptic_run_dt(horizon_anchor_dt)
                )
                wn3_window = _bounded_wn3_refresh_window(
                    cov_start_dt,
                    cov_end_dt,
                    run_dt,
                    cutoff_dt,
                    partial_tail=(intersection["uncovered_tail_start_utc"] is not None),
                )
                if wn3_window is None:
                    refresh_skipped_reason = "no_whole_hour_lead_in_horizon"
                else:
                    if wn3_pricing is not None:
                        try:
                            _, _, _, est_cost_micro, _, _ = wn3_pricing.validate()
                        except TransferRejectedError as exc:
                            refresh_skipped_reason = exc.code
                            est_cost_micro = 0
                        else:
                            if est_cost_micro > effective_budget_micro:
                                refresh_skipped_reason = "cost_limit_exceeded"
                    if refresh_skipped_reason is None:
                        rev = wn3_revision or run_dt.strftime("%Y%m%dT%HZ")
                        wn3_sites = _resolve_wn3_sites(norm_sites)
                        eff_expires = wn3_expires_utc or _format_utc(now_dt + timedelta(hours=24))
                        eff_pricing = wn3_pricing or PricingDeclaration(
                            pricing_model="free_public",
                            currency="USD",
                            unit_rate_usd=0,
                            unit="slice",
                            estimated_cost_usd=0,
                            pricing_evidence="Caller-injected offline test transport ($0 USD)",
                        )
                        eff_rights = wn3_rights or TransferRights(
                            licence="owner-personal-experiment-private-no-redistribution",
                            store_allowed=True,
                            share_allowed=False,
                            attribution="Google WeatherNext 3",
                        )
                        res = refresh_wn3_candidates(
                            policy,
                            window=wn3_window,
                            sites=wn3_sites,
                            fields=effective_wn3_fields,
                            revision=rev,
                            fetch_slice=wn3_fetch,
                            expires_utc=eff_expires,
                            pricing=eff_pricing,
                            rights=eff_rights,
                            evidence_kind=evidence_kind,
                            now_utc=now_str,
                        )
                        fetches_executed = res["cache"]["network_fetches"]
                        cache_hits = res["cache"]["cache_hits"]
                        network_attempts = fetches_executed
                        refresh_result_summary = {
                            "status": res["status"],
                            "reason": res["reason"],
                            "window_valid_start_utc": wn3_window.valid_start_utc,
                            "window_valid_end_utc": wn3_window.valid_end_utc,
                            "in_horizon_leads": list(wn3_window.in_horizon_leads),
                            "out_of_horizon_leads": list(wn3_window.out_of_horizon_leads),
                            "paired_complete_members": res["member_identity"]["paired_complete_members"],
                            "missing_mass": res["member_identity"]["missing_mass"]["exact"],
                            "cache_hits": cache_hits,
                            "network_fetches": fetches_executed,
                            "rejected_count": res["cache"]["rejected_count"],
                            "evidence_kind": res["evidence_kind"],
                            "probability_claim_status": res["probability_claim_status"],
                        }
                        # Re-inspect cache after refresh to compute accurate snapshot ages.
                        cache_audit = _inspect_cached_snapshots(
                            policy, spec,
                            window_start_dt=start_dt, window_end_dt=end_dt,
                            now_str=now_str, cutoff_str=cutoff_str,
                            stale_after_seconds=stale_threshold,
                            allowed_footprints=allowed_fps,
                        )
                        if res["status"] == "unavailable" and res["reason"]:
                            refresh_skipped_reason = res["reason"]
            elif spec.alias == "hrdps" and policy is not None and hrdps_fetch is not None and hrdps_manifests is not None:
                res = refresh_hrdps_for_window(
                    policy,
                    hrdps_manifests,
                    spatial_footprint=norm_sites[0],
                    window_start_utc=_format_utc(cov_start_dt),
                    window_end_utc=_format_utc(cov_end_dt),
                    fetch_layer=hrdps_fetch,
                    layers=effective_hrdps_layers,
                    now_utc=now_str,
                    decision_cutoff_utc=cutoff_str,
                    evidence_kind=evidence_kind,
                    pricing=hrdps_pricing,
                    rights=hrdps_rights,
                )
                fetches_executed = res["summary"]["network_fetches"]
                cache_hits = res["summary"]["cache_hits"]
                network_attempts = fetches_executed
                refresh_result_summary = {
                    "status": "available" if res["summary"]["available_slots"] > 0 else "unavailable",
                    "window_valid_start_utc": res["window_start_utc"],
                    "window_valid_end_utc": res["window_end_utc"],
                    "intersecting_valid_utc": res["intersecting_valid_utc"],
                    "available_slots": res["summary"]["available_slots"],
                    "unavailable_slots": res["summary"]["unavailable_slots"],
                    "cache_hits": cache_hits,
                    "network_fetches": fetches_executed,
                    "rollover_slots": res["summary"]["rollover_slots"],
                    "out_of_coverage_count": res["summary"]["out_of_coverage_count"],
                    "evidence_kind": res["evidence_kind"],
                    "probability_claim_status": res["probability_claim_status"],
                }
                cache_audit = _inspect_cached_snapshots(
                    policy, spec,
                    window_start_dt=start_dt, window_end_dt=end_dt,
                    now_str=now_str, cutoff_str=cutoff_str,
                    stale_after_seconds=stale_threshold,
                    allowed_footprints=allowed_fps,
                )
            elif spec.alias == "ovation" and policy is not None and ovation_fetch is not None:
                ov_key = CacheKey(
                    provider_id=OVATION_PROVIDER_ID,
                    product_id=OVATION_PRODUCT_ID,
                    spatial_footprint=norm_sites[0],
                    field="aurora_intensity",
                    member_id="deterministic",
                    revision=ovation_revision,
                    release_utc=None,
                    valid_start_utc=_format_utc(cov_start_dt),
                    valid_end_utc=_format_utc(cov_end_dt),
                )
                eff_exp = ovation_expires_utc or _format_utc(now_dt + timedelta(minutes=OVATION_HORIZON_MINUTES))
                req = TransferRequest(
                    key=ov_key,
                    expires_utc=eff_exp,
                    estimated_bytes=ovation_estimated_bytes,
                    pricing=OVATION_PRICING,
                    rights=OVATION_RIGHTS,
                    units="index_0_100",
                    evidence_kind=evidence_kind,
                    decision_cutoff_utc=cutoff_str,
                )
                try:
                    lookup = policy.get_or_fetch(req, ovation_fetch, now_utc=now_str)
                    fetches_executed = lookup.network_fetches
                    network_attempts = fetches_executed
                    cache_hits = 1 if lookup.from_cache else 0
                    refresh_result_summary = {
                        "status": lookup.status,
                        "freshness_status": lookup.freshness_status,
                        "reason": lookup.reason,
                        "from_cache": lookup.from_cache,
                        "network_fetches": fetches_executed,
                        "evidence_kind": evidence_kind if lookup.status in ("hit", "fetched") else "unknown",
                        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                    }
                    cache_audit = _inspect_cached_snapshots(
                        policy, spec,
                        window_start_dt=start_dt, window_end_dt=end_dt,
                        now_str=now_str, cutoff_str=cutoff_str,
                        stale_after_seconds=stale_threshold,
                        allowed_footprints=allowed_fps,
                    )
                except TransferRejectedError as exc:
                    refresh_skipped_reason = exc.code
                    refresh_result_summary = {
                        "status": "unavailable",
                        "freshness_status": "expired" if exc.code == "expired_request" else "unavailable",
                        "reason": exc.code,
                        "from_cache": False,
                        "network_fetches": 0,
                        "evidence_kind": "unknown",
                        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                    }
            else:
                refresh_skipped_reason = (
                    "no_cache_store" if policy is None else "transport_not_configured"
                )
                if cache_audit["eligible_count"] > 0:
                    cache_hits = cache_audit["eligible_count"]

            # Determine entry status & reason cleanly.
            if refresh_result_summary and refresh_result_summary.get("status") in ("available", "partial", "hit", "fetched"):
                if cache_audit["freshness_status"] in ("stale", "expired"):
                    entry_status = cache_audit["freshness_status"]
                    entry_reason = cache_audit["reason"]
                else:
                    entry_status = cov_state
                    entry_reason = None if cov_state == "in_range" else intersection["coverage_reason"]
            elif cache_audit["freshness_status"] in ("stale", "expired"):
                entry_status = cache_audit["freshness_status"]
                entry_reason = cache_audit["reason"]
            elif cache_audit["eligible_count"] > 0:
                entry_status = cov_state
                entry_reason = None if cov_state == "in_range" else intersection["coverage_reason"]
            else:
                entry_status = "unavailable"
                entry_reason = refresh_skipped_reason or cache_audit["reason"]

        total_fetches += fetches_executed
        total_cache_hits += cache_hits
        total_network_attempts += network_attempts

        if cache_audit["freshness_status"] == "stale":
            stale_providers.append(spec.alias)
        elif cache_audit["freshness_status"] == "expired":
            expired_providers.append(spec.alias)
        if entry_status == "unavailable":
            unavailable_providers.append(spec.alias)

        # If in_range/overlapping and stale/expired/unavailable, schedule an immediate check.
        next_check_utc = intersection["next_useful_check_utc"]
        next_check_local = intersection["next_useful_check_local"]
        if cov_state in ("in_range", "overlapping") and cache_audit["freshness_status"] in ("stale", "expired"):
            next_check_utc = now_str
            next_check_local = _local_display(now_str)

        entry = {
            **intersection,
            "state": entry_status,
            "reason": entry_reason,
            "download_permitted": download_permitted,
            "network_attempts": network_attempts,
            "network_fetches": fetches_executed,
            "cache_hits": cache_hits,
            "refresh_skipped_reason": refresh_skipped_reason,
            "freshness_status": cache_audit["freshness_status"],
            "snapshot_age": cache_audit["newest_snapshot"],
            "oldest_snapshot": cache_audit["oldest_snapshot"],
            "cached_snapshot_count": len(cache_audit["snapshots"]),
            "eligible_snapshot_count": cache_audit["eligible_count"],
            "stale_snapshot_count": cache_audit["stale_count"],
            "expired_snapshot_count": cache_audit["expired_count"],
            "late_excluded_count": cache_audit["late_excluded_count"],
            "revoked_count": cache_audit["revoked_count"],
            "unverified_count": cache_audit["unverified_count"],
            "snapshots": cache_audit["snapshots"],
            "refresh": refresh_result_summary,
            "next_useful_check_utc": next_check_utc,
            "next_useful_check_local": next_check_local,
            "invented_weather": False,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }
        provider_entries.append(entry)
        provider_map[spec.alias] = entry

    overall_state = _derive_overall_state(provider_entries, offline=offline)

    # Next useful check across applicable providers (earliest actionable instant).
    candidate_checks = [
        (entry["next_useful_check_utc"], entry["alias"])
        for entry in provider_entries
        if entry["next_useful_check_utc"] is not None
    ]
    if candidate_checks:
        candidate_checks.sort(key=lambda pair: (_strict_parse_utc(pair[0], "next_check"), pair[1]))
        next_useful_check_utc, next_useful_check_provider = candidate_checks[0]
        next_useful_check_local = _local_display(next_useful_check_utc)
    else:
        next_useful_check_utc = None
        next_useful_check_provider = None
        next_useful_check_local = None

    # Chronological entry schedule (e.g., WN3 at -15d, HRDPS at -48h, OVATION at -30m).
    entry_schedule = sorted(
        (
            {
                "alias": entry["alias"],
                "provider_id": entry["provider_id"],
                "horizon_label": entry["horizon_label"],
                "coverage_state": entry["coverage_state"],
                "enters_range_utc": entry["enters_range_utc"],
                "enters_range_local": entry["enters_range_local"],
                "seconds_until_entry": entry["seconds_until_entry"],
                "time_until_entry_human": entry["time_until_entry_human"],
            }
            for entry in provider_entries
        ),
        key=lambda row: (_strict_parse_utc(row["enters_range_utc"], "enters_range_utc"), row["alias"]),
    )

    result: dict[str, Any] = {
        "schema_version": SCHEDULE_SCHEMA_VERSION,
        "state": overall_state,
        "offline": offline,
        "download_permitted": any_download_permitted,
        "event_id": event_id,
        "event_class": event_class,
        "plan_id": plan_id,
        "plan_revision": plan_revision,
        "site_ids": list(norm_sites),
        "display_timezone": DISPLAY_TIMEZONE,
        "valid_start_utc": start_str,
        "valid_end_utc": end_str,
        "valid_start_local": _local_display(start_str),
        "valid_end_local": _local_display(end_str),
        "now_utc": now_str,
        "now_local": _local_display(now_str),
        "decision_cutoff_utc": cutoff_str,
        "decision_cutoff_local": _local_display(cutoff_str),
        "horizon_anchor_utc": horizon_anchor_str,
        "horizon_anchor_local": _local_display(horizon_anchor_str),
        "next_useful_check_utc": next_useful_check_utc,
        "next_useful_check_local": next_useful_check_local,
        "next_useful_check_provider": next_useful_check_provider,
        "provider_entry_schedule": entry_schedule,
        "providers": provider_map,
        "stale_providers": stale_providers,
        "expired_providers": expired_providers,
        "unavailable_providers": unavailable_providers,
        "totals": {
            "applicable_providers": len(provider_entries),
            "network_attempts": total_network_attempts,
            "network_fetches": total_fetches,
            "cache_hits": total_cache_hits,
            "late_excluded_count": sum(e["late_excluded_count"] for e in provider_entries),
        },
        "budget": {
            "max_cost_usd": str(effective_max_cost),
            "m6_cap_usd": str(M6_MAX_COST_USD),
            "ledger": policy.ledger_summary() if policy is not None else None,
        },
        "invented_weather": False,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "evidence_kind": evidence_kind if total_fetches > 0 else ("retained" if total_cache_hits > 0 else "unknown"),
    }
    return result


def schedule_from_payload(
    payload: Mapping[str, Any],
    *,
    policy: ProviderCachePolicy | None = None,
    wn3_fetch: Callable[[CandidateSite, str, WN3EventWindow], FetchResult | bytes] | None = None,
    hrdps_manifests: Sequence[HRDPSCycleManifest] | None = None,
    hrdps_fetch: Callable[[HRDPSLayerSpec, HRDPSCycleManifest, int], FetchResult | bytes] | None = None,
    ovation_fetch: Callable[[], FetchResult | bytes] | None = None,
) -> dict[str, Any]:
    """Validate a JSON payload (either raw window fields or an observing plan) and schedule."""
    if type(payload) is not dict:
        raise ScheduleValidationError("invalid_type", "Request body must be a JSON object.")
    _check_privacy(payload, "")
    extra = sorted(set(payload.keys()) - _ALLOWED_PAYLOAD_KEYS)
    if extra:
        raise ScheduleValidationError(
            "unexpected_field",
            f"Unexpected field(s) in weather check schedule request: {', '.join(extra)}.",
        )

    plan_id: str | None = None
    plan_revision: str | None = None
    event_id = payload.get("event_id")
    event_class = payload.get("event_class", DEFAULT_EVENT_CLASS)
    site_ids = payload.get("site_ids")
    valid_start_utc = payload.get("valid_start_utc")
    valid_end_utc = payload.get("valid_end_utc")
    decision_cutoff_utc = payload.get("decision_cutoff_utc")

    if "plan" in payload:
        raw_plan = payload["plan"]
        if type(raw_plan) is not dict:
            raise ScheduleValidationError("invalid_type", "'plan' must be an observing plan object.")
        try:
            validated_plan = validate_observing_plan(raw_plan)
        except PlanValidationError as exc:
            raise ScheduleValidationError(exc.code, exc.message) from exc
        plan_id = validated_plan.get("plan_id")
        plan_revision = validated_plan.get("revision")
        if event_id is None:
            event_id = validated_plan["event"]["event_id"]
        if "event_class" not in payload:
            event_class = validated_plan["event"]["event_class"]
        if valid_start_utc is None:
            valid_start_utc = validated_plan["interval"]["start_utc"]
        if valid_end_utc is None:
            valid_end_utc = validated_plan["interval"]["end_utc"]
        if decision_cutoff_utc is None:
            decision_cutoff_utc = validated_plan["decision_cutoff"]["cutoff_utc"]
        if site_ids is None:
            site_ids = list(validated_plan["observer"]["candidate_site_ids"])

    if "local_start_wall" in payload:
        if valid_start_utc is not None:
            raise ScheduleValidationError("invalid_input", "Provide either 'valid_start_utc' or 'local_start_wall', not both.")
        valid_start_utc = _format_utc(_strict_parse_local(payload["local_start_wall"], "local_start_wall"))
    if "local_end_wall" in payload:
        if valid_end_utc is not None:
            raise ScheduleValidationError("invalid_input", "Provide either 'valid_end_utc' or 'local_end_wall', not both.")
        valid_end_utc = _format_utc(_strict_parse_local(payload["local_end_wall"], "local_end_wall"))

    if valid_start_utc is None or valid_end_utc is None:
        raise ScheduleValidationError(
            "missing_field",
            "Both 'valid_start_utc' and 'valid_end_utc' (or a valid 'plan') are required.",
        )

    now_utc = payload.get("now_utc")
    if now_utc is None:
        now_utc = _format_utc(datetime.now(timezone.utc))

    offline = payload.get("offline", False)
    if type(offline) is not bool:
        raise ScheduleValidationError("invalid_input", "'offline' must be a boolean.")

    stale_after = payload.get("stale_after_seconds")
    if stale_after is not None:
        if type(stale_after) is not dict:
            raise ScheduleValidationError("invalid_input", "'stale_after_seconds' must be a mapping of provider -> seconds.")
        stale_after = {_normalize_provider_alias(k): v for k, v in stale_after.items()}

    return evaluate_weather_check_schedule(
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_end_utc,
        now_utc=now_utc,
        decision_cutoff_utc=decision_cutoff_utc,
        event_id=event_id,
        event_class=event_class,
        site_ids=site_ids,
        providers=payload.get("providers"),
        offline=offline,
        policy=policy,
        wn3_fields=payload.get("wn3_fields"),
        wn3_run_utc=payload.get("wn3_run_utc"),
        wn3_revision=payload.get("wn3_revision"),
        wn3_fetch=wn3_fetch,
        hrdps_manifests=hrdps_manifests,
        hrdps_fetch=hrdps_fetch,
        hrdps_layers=payload.get("hrdps_layers"),
        ovation_fetch=ovation_fetch,
        evidence_kind=payload.get("evidence_kind", "provider"),
        max_cost_usd=payload.get("max_cost_usd", DEFAULT_MAX_COST_USD),
        stale_after_seconds=stale_after,
        plan_id=plan_id,
        plan_revision=plan_revision,
    )


def compare_schedule_with_pinned_replay(
    schedule: Mapping[str, Any],
    *,
    pinned_cutoff_utc: str = "2026-12-23T21:00:00Z",
    pinned_sites: Sequence[str] = DEFAULT_SITE_IDS,
    pinned_issue: int = DEFAULT_PINNED_REPLAY_ISSUE,
) -> dict[str, Any]:
    """Compare a schedule envelope against the pinned M5 two-town replay contract."""
    return {
        "schema_version": SCHEDULE_SCHEMA_VERSION,
        "schedule_state": schedule.get("state"),
        "schedule_cutoff_utc": schedule.get("decision_cutoff_utc"),
        "schedule_sites": list(schedule.get("site_ids", [])),
        "schedule_event_id": schedule.get("event_id"),
        "schedule_download_permitted": schedule.get("download_permitted"),
        "schedule_network_fetches": schedule.get("totals", {}).get("network_fetches", 0),
        "schedule_next_useful_check_utc": schedule.get("next_useful_check_utc"),
        "pinned_replay_issue": pinned_issue,
        "pinned_replay_cutoff_utc": pinned_cutoff_utc,
        "pinned_replay_sites": list(pinned_sites),
        "pinned_replay_supports_distant_zero_fetch": False,
        "pinned_replay_supports_next_useful_check": False,
        "pinned_replay_supports_offline_snapshot_age": False,
        "differs_from_pinned_replay": (
            schedule.get("decision_cutoff_utc") != pinned_cutoff_utc
            or list(schedule.get("site_ids", [])) != list(pinned_sites)
            or schedule.get("state") in ("distant", "overlapping", "offline", "stale")
        ),
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


def schedule_contract_summary() -> dict[str, Any]:
    """Return a privacy-clean static summary of the weather check scheduler contract."""
    return {
        "schema_version": SCHEDULE_SCHEMA_VERSION,
        "display_timezone": DISPLAY_TIMEZONE,
        "states": list(SCHEDULE_STATES),
        "coverage_states": list(COVERAGE_STATES),
        "providers": {alias: spec.summary() for alias, spec in PROVIDER_SPECS.items()},
        "default_max_cost_usd": str(DEFAULT_MAX_COST_USD),
        "m6_max_cost_usd": str(M6_MAX_COST_USD),
        "decision_cutoff_enforced": True,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "forbidden_coordinate_keys": sorted(FORBIDDEN_COORDINATE_KEYS),
    }
