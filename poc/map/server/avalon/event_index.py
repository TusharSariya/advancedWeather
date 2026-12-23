"""Multi-edition, date-and-location event index for Avalon (M6.2.1 / #827).

Extends the dated event catalogue contract (`event_catalogue.py`) with:
- Canonical event IDs, categories, provider IDs, editions, revisions, and
  separate release / receipt / valid / expiry UTC timestamps.
- Strict ADR 0001 decision-cutoff filtering and deterministic deduplication
  (late editions received after cutoff are excluded before winner selection;
  multiple pre-cutoff editions of an event collapse to one eligible record).
- Explicit distinction between `empty_search`, `coverage_partial`,
  `coverage_missing`, `stale`, and `expired` responses (ADR 0002).
- Per-site horizon intersection returning UTC and `America/St_Johns` visibility
  intervals, azimuth/altitude bearings, compass labels, and source dates;
  missing tracks or horizon profiles stay `unknown` and are never borrowed
  across sites.
- A provider adapter registry so M6.2.2-M6.2.6 (#829-#833) can plug in
  class-specific event generators without modifying core indexing or
  deduplication logic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
import re
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from .event_catalogue import (
    AURORA_FIRST,
    AURORA_UPDATE,
    ECLIPSE_END,
    ECLIPSE_START,
    EVENT_CATEGORY_MAP,
    OBJECT_END,
    OBJECT_START,
    OCCULT_END,
    OCCULT_START,
    PASS_END,
    PASS_START,
    SIMULATION_READ_UTC,
    event_record,
)
from .event_geometry import (
    DECEMBER,
    FRAME,
    JANUARY,
    PUBLIC_SITES,
    EventSpec,
    ObserverSite,
    WINDOWS,
    retained_position,
    stamp,
    utc,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PLAN_KINDS,
    PlanValidationError,
    _FORBIDDEN_COORDINATE_KEYS,
    _ID_RE,
    _SHA256_RE,
    _SITE_ID_RE,
    _format_utc,
    parse_rfc3339_instant,
    to_st_johns_display,
)


INDEX_VERSION = "avalon-event-index/v1"

CATEGORIES: tuple[str, ...] = (
    "planets",
    "moon_dark_sky",
    "eclipse",
    "meteor_shower",
    "deep_sky",
    "custom",
    "comet",
    "occultation",
    "satellite_pass",
    "aurora",
)

QUERY_STATUSES: tuple[str, ...] = (
    "ok",
    "empty_search",
    "coverage_partial",
    "coverage_missing",
    "stale",
    "expired",
)

_COMPASS_POINTS: tuple[str, ...] = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
_RAW_COORD_PAIR_RE = re.compile(r"(?:^|\s)[+-]?\d{1,3}\.\d{3,}\s*,\s*[+-]?\d{1,3}\.\d{3,}(?:$|\s)")
_EPOCH_UTC = datetime(1970, 1, 1, tzinfo=timezone.utc)
_MAX_QUERY_TEXT_LEN = 128
_MAX_SITES_PER_QUERY = 16


class EventIndexError(ValueError):
    """Structured validation or registry error (never includes private coordinates)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _check_no_private_coords_in_dict(mapping: Mapping[str, Any], path: str = "") -> None:
    for key in mapping:
        if type(key) is str and key.lower() in _FORBIDDEN_COORDINATE_KEYS:
            raise EventIndexError(
                "private_coordinates_forbidden",
                f"Private coordinate field '{path}{key}' is not permitted in event index requests.",
            )


def _parse_utc(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise EventIndexError(exc.code, exc.message) from exc


def _parse_rfc3339(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise EventIndexError(exc.code, exc.message) from exc


def _norm_utc(value: Any, label: str) -> str:
    return _format_utc(_parse_utc(value, label))


def _norm_nullable_utc(value: Any, label: str) -> str | None:
    if value is None:
        return None
    return _format_utc(_parse_rfc3339(value, label))


def _compass_label(azimuth_deg: float) -> str:
    idx = int(((azimuth_deg % 360.0) + 22.5) // 45.0) % 8
    return _COMPASS_POINTS[idx]


def _check_id(value: Any, label: str, pattern: re.Pattern[str] = _ID_RE) -> str:
    if type(value) is not str or not value or not pattern.fullmatch(value):
        raise EventIndexError("invalid_id", f"'{label}' must be a valid bounded identifier.")
    return value


def _check_enum(value: Any, allowed: tuple[str, ...], label: str) -> str:
    if type(value) is not str or value not in allowed:
        raise EventIndexError(
            "invalid_enum",
            f"'{label}' must be one of: {', '.join(allowed)}.",
        )
    return value


def _interval_overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """Inclusive-overlap check supporting zero-duration instant events."""
    return a_start <= b_end and b_start <= a_end


def _merge_intervals(intervals: Sequence[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda pair: (pair[0], pair[1]))
    merged: list[tuple[datetime, datetime]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _subtract_intervals(
    base_start: datetime,
    base_end: datetime,
    covered: Sequence[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    """Return uncovered gaps inside [base_start, base_end]."""
    if base_start == base_end:
        for c_start, c_end in covered:
            if c_start <= base_start <= c_end:
                return []
        return [(base_start, base_end)]
    gaps: list[tuple[datetime, datetime]] = []
    cursor = base_start
    for c_start, c_end in _merge_intervals(covered):
        if c_end <= cursor:
            continue
        if c_start >= base_end:
            break
        if c_start > cursor:
            gaps.append((cursor, min(c_start, base_end)))
        cursor = max(cursor, c_end)
        if cursor >= base_end:
            break
    if cursor < base_end:
        gaps.append((cursor, base_end))
    return gaps


def _interpolate_azimuth(az0: float, az1: float, frac: float) -> float:
    """Shortest-arc linear azimuth interpolation in [0, 360)."""
    delta = (az1 - az0 + 540.0) % 360.0 - 180.0
    return (az0 + frac * delta) % 360.0


@dataclass(frozen=True)
class SkyPoint:
    """Single dated airless topocentric sky position sample for a site."""

    valid_utc: str
    azimuth_deg: float
    altitude_deg: float

    def __post_init__(self) -> None:
        norm = _format_utc(_parse_rfc3339(self.valid_utc, "sky_point.valid_utc"))
        object.__setattr__(self, "valid_utc", norm)
        if (
            type(self.azimuth_deg) not in (int, float)
            or not math.isfinite(self.azimuth_deg)
            or not 0.0 <= self.azimuth_deg < 360.0
        ):
            raise EventIndexError("invalid_azimuth", "SkyPoint azimuth_deg must be finite in [0, 360).")
        if (
            type(self.altitude_deg) not in (int, float)
            or not math.isfinite(self.altitude_deg)
            or not -90.0 <= self.altitude_deg <= 90.0
        ):
            raise EventIndexError("invalid_altitude", "SkyPoint altitude_deg must be finite in [-90, 90].")


@dataclass(frozen=True)
class HorizonSector:
    """Local terrain/horizon altitude obstruction bounds across an azimuth sector."""

    azimuth_min_deg: float
    azimuth_max_deg: float
    min_altitude_deg: float
    max_altitude_deg: float | None = None
    source: str = "unknown"
    gaps: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for val, label in (
            (self.azimuth_min_deg, "azimuth_min_deg"),
            (self.azimuth_max_deg, "azimuth_max_deg"),
        ):
            if type(val) not in (int, float) or not math.isfinite(val) or not 0.0 <= val <= 360.0:
                raise EventIndexError("invalid_horizon_azimuth", f"HorizonSector {label} must be in [0, 360].")
        if (
            type(self.min_altitude_deg) not in (int, float)
            or not math.isfinite(self.min_altitude_deg)
            or not -90.0 <= self.min_altitude_deg <= 90.0
        ):
            raise EventIndexError("invalid_horizon_altitude", "HorizonSector min_altitude_deg must be in [-90, 90].")
        if self.max_altitude_deg is not None:
            if (
                type(self.max_altitude_deg) not in (int, float)
                or not math.isfinite(self.max_altitude_deg)
                or not self.min_altitude_deg <= self.max_altitude_deg <= 90.0
            ):
                raise EventIndexError(
                    "invalid_horizon_altitude",
                    "HorizonSector max_altitude_deg must be finite and >= min_altitude_deg.",
                )

    def covers(self, azimuth_deg: float) -> bool:
        az = azimuth_deg % 360.0
        lo = self.azimuth_min_deg
        hi = self.azimuth_max_deg
        if lo == 0.0 and hi == 360.0:
            return True
        if lo <= hi:
            return lo <= az <= hi
        # Wrap-around sector (e.g., 315..45 crossing north).
        return az >= lo or az <= hi


@dataclass(frozen=True)
class HorizonProfile:
    """Site-specific local horizon obstruction profile (never shared across sites)."""

    site_id: str
    sectors: tuple[HorizonSector, ...]
    source: str
    edition: str | None = None
    valid_start_utc: str | None = None
    valid_end_utc: str | None = None
    convention: str = FRAME
    complete: bool = True

    def __post_init__(self) -> None:
        _check_id(self.site_id, "horizon_profile.site_id", _SITE_ID_RE)
        if type(self.source) is not str or not self.source.strip():
            raise EventIndexError("invalid_horizon_source", "HorizonProfile requires a non-empty source label.")
        if self.valid_start_utc is not None:
            object.__setattr__(self, "valid_start_utc", _norm_nullable_utc(self.valid_start_utc, "horizon.valid_start_utc"))
        if self.valid_end_utc is not None:
            object.__setattr__(self, "valid_end_utc", _norm_nullable_utc(self.valid_end_utc, "horizon.valid_end_utc"))
        if self.valid_start_utc and self.valid_end_utc:
            if _parse_rfc3339(self.valid_start_utc, "horizon.valid_start_utc") > _parse_rfc3339(
                self.valid_end_utc, "horizon.valid_end_utc"
            ):
                raise EventIndexError("invalid_interval", "HorizonProfile valid_start_utc must be <= valid_end_utc.")

    def bounds_at(self, azimuth_deg: float) -> tuple[float | None, float | None, str | None, tuple[str, ...]]:
        """Return (min_alt, max_alt, source, gaps) for an azimuth, or unknown."""
        matches = [sector for sector in self.sectors if sector.covers(azimuth_deg)]
        if not matches:
            return None, None, None, ("missing_horizon_sector",)
        min_alt = min(s.min_altitude_deg for s in matches)
        max_candidates = [
            s.max_altitude_deg if s.max_altitude_deg is not None else s.min_altitude_deg
            for s in matches
        ]
        max_alt = max(max_candidates)
        sources = sorted({s.source for s in matches})
        gaps = tuple(sorted({gap for s in matches for gap in s.gaps}))
        if not self.complete and "incomplete_horizon_profile" not in gaps:
            gaps = (*gaps, "incomplete_horizon_profile")
        return min_alt, max_alt, ", ".join(sources), gaps


@dataclass(frozen=True)
class EventEdition:
    """Single dated provider edition of a canonical event."""

    event_id: str
    title: str
    category: str
    provider_id: str
    provider_edition: str
    revision: str
    valid_start_utc: str
    valid_end_utc: str
    evidence_kind: str
    release_utc: str | None = None
    received_utc: str | None = None
    expires_utc: str | None = None
    revision_seq: int = 0
    summary: str = ""
    target_id: str | None = None
    tags: tuple[str, ...] = ()
    site_ids: tuple[str, ...] = ()
    source_date: str | None = None
    content_sha256: str | None = None
    attribution: str | None = None
    attribution_note: str | None = None
    sky_tracks: Mapping[str, tuple[SkyPoint, ...]] = field(default_factory=dict)
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check_id(self.event_id, "event_edition.event_id")
        if type(self.title) is not str or not self.title.strip():
            raise EventIndexError("invalid_title", "EventEdition title must be non-empty.")
        _check_enum(self.category, CATEGORIES, "event_edition.category")
        _check_id(self.provider_id, "event_edition.provider_id")
        if type(self.provider_edition) is not str or not self.provider_edition.strip():
            raise EventIndexError("invalid_edition", "EventEdition provider_edition must be non-empty.")
        if type(self.revision) is not str or not self.revision.strip():
            raise EventIndexError("invalid_revision", "EventEdition revision must be non-empty.")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "event_edition.evidence_kind")
        if type(self.revision_seq) is not int or self.revision_seq < 0:
            raise EventIndexError("invalid_revision_seq", "revision_seq must be a non-negative integer.")
        v_start = _norm_utc(self.valid_start_utc, "event_edition.valid_start_utc")
        v_end = _norm_utc(self.valid_end_utc, "event_edition.valid_end_utc")
        if _parse_rfc3339(v_start, "valid_start_utc") > _parse_rfc3339(v_end, "valid_end_utc"):
            raise EventIndexError("invalid_interval", "valid_start_utc must be <= valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", v_start)
        object.__setattr__(self, "valid_end_utc", v_end)
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "event_edition.release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "event_edition.received_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "event_edition.expires_utc"))
        if self.content_sha256 is not None:
            if type(self.content_sha256) is not str or not _SHA256_RE.fullmatch(self.content_sha256):
                raise EventIndexError("invalid_sha256", "content_sha256 must be a 64-character lowercase hex digest.")
        for site_id in self.site_ids:
            _check_id(site_id, "event_edition.site_ids[]", _SITE_ID_RE)
        for pk in self.plan_kinds:
            _check_enum(pk, PLAN_KINDS, "event_edition.plan_kinds[]")
        _check_no_private_coords_in_dict(self.metadata, "metadata.")
        if self.source_date is None:
            anchor = self.release_utc or self.received_utc or v_start
            object.__setattr__(self, "source_date", anchor[:10])
        for site_id, track in self.sky_tracks.items():
            _check_id(site_id, "event_edition.sky_tracks.key", _SITE_ID_RE)
            if not isinstance(track, (tuple, list)):
                raise EventIndexError("invalid_track", f"sky_tracks[{site_id}] must be a sequence of SkyPoint.")

    @property
    def dedup_key(self) -> str:
        return self.event_id

    def tie_break_key(self) -> tuple[Any, ...]:
        """Deterministic edition ordering: highest tuple wins among eligible editions."""
        received_dt = _parse_rfc3339(self.received_utc, "received_utc") if self.received_utc else _EPOCH_UTC
        release_dt = _parse_rfc3339(self.release_utc, "release_utc") if self.release_utc else _EPOCH_UTC
        return (
            received_dt,
            release_dt,
            self.revision_seq,
            self.provider_edition,
            self.revision,
            self.provider_id,
            self.content_sha256 or "",
        )

    def covers_site(self, site_id: str) -> bool:
        return not self.site_ids or site_id in self.site_ids


@dataclass(frozen=True)
class CoverageSpan:
    """Explicit provider/adapter coverage declaration for distinguishing empty vs missing."""

    provider_id: str
    categories: tuple[str, ...]
    start_utc: str
    end_utc: str
    site_ids: tuple[str, ...] = ()
    evidence_kind: str = "provider"
    source_date: str | None = None
    release_utc: str | None = None
    received_utc: str | None = None
    expires_utc: str | None = None
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    note: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.provider_id, "coverage_span.provider_id")
        if not self.categories:
            raise EventIndexError("invalid_coverage", "CoverageSpan requires at least one category.")
        for cat in self.categories:
            _check_enum(cat, CATEGORIES, "coverage_span.categories[]")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "coverage_span.evidence_kind")
        s_utc = _norm_utc(self.start_utc, "coverage_span.start_utc")
        e_utc = _norm_utc(self.end_utc, "coverage_span.end_utc")
        if _parse_rfc3339(s_utc, "start_utc") > _parse_rfc3339(e_utc, "end_utc"):
            raise EventIndexError("invalid_interval", "CoverageSpan start_utc must be <= end_utc.")
        object.__setattr__(self, "start_utc", s_utc)
        object.__setattr__(self, "end_utc", e_utc)
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "coverage_span.release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "coverage_span.received_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "coverage_span.expires_utc"))
        for site_id in self.site_ids:
            _check_id(site_id, "coverage_span.site_ids[]", _SITE_ID_RE)
        for pk in self.plan_kinds:
            _check_enum(pk, PLAN_KINDS, "coverage_span.plan_kinds[]")
        if self.source_date is None:
            anchor = self.release_utc or self.received_utc or s_utc
            object.__setattr__(self, "source_date", anchor[:10])

    def covers_site(self, site_id: str) -> bool:
        return not self.site_ids or site_id in self.site_ids

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "categories": list(self.categories),
            "start_utc": self.start_utc,
            "end_utc": self.end_utc,
            "site_ids": list(self.site_ids),
            "evidence_kind": self.evidence_kind,
            "source_date": self.source_date,
            "release_utc": self.release_utc,
            "received_utc": self.received_utc,
            "expires_utc": self.expires_utc,
            "plan_kinds": list(self.plan_kinds),
            "note": self.note,
        }


@dataclass(frozen=True)
class EventQuery:
    """Validated query parameters for `EventIndex.query` and `/avalon/events/query`."""

    start_utc: str
    end_utc: str
    decision_cutoff_utc: str
    q: str | None = None
    categories: tuple[str, ...] = ()
    site_ids: tuple[str, ...] = ("st-johns", "whitbourne")
    plan_kind: str = "upcoming"
    evidence_kinds: tuple[str, ...] = ()
    as_of_utc: str | None = None
    min_horizon_clearance_deg: float = 0.0

    def __post_init__(self) -> None:
        s_utc = _norm_utc(self.start_utc, "start_utc")
        e_utc = _norm_utc(self.end_utc, "end_utc")
        c_utc = _norm_utc(self.decision_cutoff_utc, "decision_cutoff_utc")
        s_dt = _parse_rfc3339(s_utc, "start_utc")
        e_dt = _parse_rfc3339(e_utc, "end_utc")
        c_dt = _parse_rfc3339(c_utc, "decision_cutoff_utc")
        if s_dt > e_dt:
            raise EventIndexError("invalid_interval", "'end_utc' must be at or after 'start_utc'.")
        if c_dt > e_dt:
            raise EventIndexError("cutoff_after_interval_end", "'decision_cutoff_utc' cannot be after 'end_utc'.")
        object.__setattr__(self, "start_utc", s_utc)
        object.__setattr__(self, "end_utc", e_utc)
        object.__setattr__(self, "decision_cutoff_utc", c_utc)
        if self.as_of_utc is not None:
            object.__setattr__(self, "as_of_utc", _norm_utc(self.as_of_utc, "as_of_utc"))
        if self.q is not None:
            if type(self.q) is not str:
                raise EventIndexError("invalid_query_text", "'q' must be a string.")
            cleaned = self.q.strip()
            if len(cleaned) > _MAX_QUERY_TEXT_LEN:
                raise EventIndexError("invalid_query_text", f"'q' must be at most {_MAX_QUERY_TEXT_LEN} characters.")
            if _RAW_COORD_PAIR_RE.search(cleaned):
                raise EventIndexError(
                    "private_coordinates_forbidden",
                    "Raw coordinate pairs are not permitted in search text 'q'.",
                )
            object.__setattr__(self, "q", cleaned or None)
        for cat in self.categories:
            _check_enum(cat, CATEGORIES, "category")
        object.__setattr__(self, "categories", tuple(dict.fromkeys(self.categories)))
        if not self.site_ids or len(self.site_ids) > _MAX_SITES_PER_QUERY:
            raise EventIndexError(
                "invalid_site_ids",
                f"'site_ids' must contain 1 to {_MAX_SITES_PER_QUERY} registered public site IDs.",
            )
        for site_id in self.site_ids:
            _check_id(site_id, "site_ids[]", _SITE_ID_RE)
        object.__setattr__(self, "site_ids", tuple(dict.fromkeys(self.site_ids)))
        _check_enum(self.plan_kind, PLAN_KINDS, "plan_kind")
        for ek in self.evidence_kinds:
            _check_enum(ek, EVIDENCE_KINDS, "evidence_kind")
        object.__setattr__(self, "evidence_kinds", tuple(dict.fromkeys(self.evidence_kinds)))
        if (
            type(self.min_horizon_clearance_deg) not in (int, float)
            or not math.isfinite(self.min_horizon_clearance_deg)
            or not 0.0 <= self.min_horizon_clearance_deg <= 90.0
        ):
            raise EventIndexError(
                "invalid_clearance",
                "'min_horizon_clearance_deg' must be a finite number between 0 and 90.",
            )


def _edition_summary(edition: EventEdition, *, reason: str | None = None) -> dict[str, Any]:
    out = {
        "event_id": edition.event_id,
        "provider_id": edition.provider_id,
        "provider_edition": edition.provider_edition,
        "revision": edition.revision,
        "revision_seq": edition.revision_seq,
        "release_utc": edition.release_utc,
        "received_utc": edition.received_utc,
        "expires_utc": edition.expires_utc,
        "evidence_kind": edition.evidence_kind,
    }
    if reason is not None:
        out["reason"] = reason
    return out


def _evaluate_edition_availability(
    edition: EventEdition,
    cutoff_dt: datetime,
    as_of_dt: datetime,
) -> tuple[str, list[str]]:
    """Classify a single edition under ADR 0001 and ADR 0002.

    Returns (status, reasons) where status is one of:
    - 'current': eligible active edition
    - 'expired': received by cutoff, but expires_utc <= as_of_utc
    - 'stale': received by cutoff, missing expires_utc (unverified freshness)
    - 'unavailable': evidence_kind == 'unknown'
    - 'excluded': missing_receipt / receipt_after_cutoff / release_after_cutoff / clock_conflict
    """
    if edition.received_utc is None:
        return "excluded", ["missing_receipt"]
    received_dt = _parse_rfc3339(edition.received_utc, "received_utc")
    if received_dt > cutoff_dt:
        return "excluded", ["receipt_after_cutoff"]
    if edition.release_utc is not None:
        release_dt = _parse_rfc3339(edition.release_utc, "release_utc")
        if release_dt > cutoff_dt:
            return "excluded", ["release_after_cutoff"]
        if release_dt > received_dt:
            return "excluded", ["clock_conflict"]
    reasons: list[str] = []
    if edition.evidence_kind == "unknown":
        reasons.append("evidence_unknown")
    if edition.expires_utc is not None:
        expires_dt = _parse_rfc3339(edition.expires_utc, "expires_utc")
        if expires_dt <= as_of_dt:
            reasons.append("snapshot_expired")
            return "expired", sorted(set(reasons))
    else:
        reasons.append("missing_expires")
    if "evidence_unknown" in reasons:
        return "unavailable", sorted(set(reasons))
    if "missing_expires" in reasons:
        return "stale", sorted(set(reasons))
    return "current", []


def deduplicate_editions(
    editions: Sequence[EventEdition],
    decision_cutoff_utc: str,
    as_of_utc: str | None = None,
) -> dict[str, Any]:
    """Filter late editions per ADR 0001 and pick one latest edition per event_id.

    Critical rule: editions received/released after `decision_cutoff_utc` are
    excluded BEFORE picking the winner so late information never leaks into or
    suppresses an earlier eligible edition. If the latest edition received by
    cutoff is expired or stale, it is surfaced in `unavailable` rather than
    silently falling back to an older edition.
    """
    cutoff_dt = _parse_rfc3339(decision_cutoff_utc, "decision_cutoff_utc")
    as_of_dt = _parse_rfc3339(as_of_utc, "as_of_utc") if as_of_utc is not None else cutoff_dt

    by_event: dict[str, list[EventEdition]] = {}
    excluded: list[dict[str, Any]] = []
    late_excluded_count = 0

    for edition in editions:
        status, reasons = _evaluate_edition_availability(edition, cutoff_dt, as_of_dt)
        if status == "excluded":
            reason = reasons[0]
            if reason in ("receipt_after_cutoff", "release_after_cutoff"):
                late_excluded_count += 1
            excluded.append(_edition_summary(edition, reason=reason))
            continue
        by_event.setdefault(edition.dedup_key, []).append(edition)

    eligible: list[EventEdition] = []
    unavailable: list[tuple[EventEdition, str, list[str]]] = []
    superseded: list[dict[str, Any]] = []

    for event_id in sorted(by_event.keys()):
        candidates = sorted(by_event[event_id], key=lambda item: item.tie_break_key(), reverse=True)
        winner = candidates[0]
        for older in candidates[1:]:
            superseded.append(_edition_summary(older, reason="superseded"))
        status, reasons = _evaluate_edition_availability(winner, cutoff_dt, as_of_dt)
        if status == "current":
            eligible.append(winner)
        else:
            unavailable.append((winner, status, reasons))

    return {
        "eligible": eligible,
        "unavailable": unavailable,
        "superseded": superseded,
        "excluded": excluded,
        "late_excluded_count": late_excluded_count,
        "input_count": len(editions),
    }


def _classify_sample(
    altitude_deg: float,
    min_alt: float | None,
    max_alt: float | None,
    gaps: tuple[str, ...],
    min_clearance_deg: float,
) -> str:
    if min_alt is None:
        return "unknown"
    if altitude_deg < min_alt:
        return "blocked"
    if max_alt is not None and altitude_deg <= max_alt:
        return "uncertain"
    if altitude_deg < min_alt + min_clearance_deg:
        return "below_clearance"
    if gaps:
        return "unknown"
    return "visible"


def _build_visibility_interval(
    start_dt: datetime,
    end_dt: datetime,
    start_az: float,
    end_az: float,
    max_alt: float,
    min_clearance: float,
    support: str,
) -> dict[str, Any]:
    start_utc = _format_utc(start_dt)
    end_utc = _format_utc(end_dt)
    start_local = to_st_johns_display(start_utc)
    end_local = to_st_johns_display(end_utc)
    return {
        "start_utc": start_utc,
        "end_utc": end_utc,
        "duration_seconds": round((end_dt - start_dt).total_seconds(), 3),
        "start_local": start_local,
        "end_local": end_local,
        "crosses_local_midnight": start_local["local_date"] != end_local["local_date"],
        "start_azimuth_deg": round(start_az % 360.0, 3),
        "end_azimuth_deg": round(end_az % 360.0, 3),
        "compass_start": _compass_label(start_az),
        "compass_end": _compass_label(end_az),
        "max_altitude_deg": round(max_alt, 3),
        "min_clearance_above_horizon_deg": round(min_clearance, 3),
        "support": support,
    }


def intersect_site_horizon(
    site_id: str,
    track: Sequence[SkyPoint] | None,
    horizon: HorizonProfile | None,
    *,
    registered_sites: Mapping[str, ObserverSite] = PUBLIC_SITES,
    min_clearance_deg: float = 0.0,
    source_dates: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Intersect a site's airless sky track with its own local horizon profile.

    Missing site geometry or missing/mismatched horizon data always stays
    `unknown` — visibility is never fabricated and never borrowed from another site.
    """
    base_dates = dict(source_dates or {})
    if site_id not in registered_sites:
        return {
            "site_id": site_id,
            "horizon_status": "unknown",
            "visibility_status": "unknown",
            "missing_reasons": ["unknown_site"],
            "visibility_intervals": [],
            "bearings": [],
            "interval_counts": {"visible": 0, "blocked": 0, "uncertain": 0, "unknown": 0},
            "source_dates": base_dates,
            "display_timezone": DISPLAY_TIMEZONE,
        }

    if not track:
        return {
            "site_id": site_id,
            "horizon_status": "available" if (horizon and horizon.site_id == site_id and horizon.sectors) else "unknown",
            "visibility_status": "unknown",
            "missing_reasons": ["missing_site_track"],
            "visibility_intervals": [],
            "bearings": [],
            "interval_counts": {"visible": 0, "blocked": 0, "uncertain": 0, "unknown": 0},
            "source_dates": {
                **base_dates,
                "horizon_source": horizon.source if (horizon and horizon.site_id == site_id) else None,
                "horizon_edition": horizon.edition if (horizon and horizon.site_id == site_id) else None,
                "horizon_valid_start_utc": horizon.valid_start_utc if (horizon and horizon.site_id == site_id) else None,
                "horizon_valid_end_utc": horizon.valid_end_utc if (horizon and horizon.site_id == site_id) else None,
            },
            "display_timezone": DISPLAY_TIMEZONE,
        }

    ordered = sorted(track, key=lambda pt: _parse_rfc3339(pt.valid_utc, "sky_point.valid_utc"))
    horizon_reasons: list[str] = []
    valid_horizon: HorizonProfile | None = None
    if horizon is None:
        horizon_reasons.append("missing_horizon_profile")
    elif horizon.site_id != site_id:
        horizon_reasons.append("horizon_site_mismatch")
    elif not horizon.sectors:
        horizon_reasons.append("empty_horizon_profile")
    else:
        valid_horizon = horizon

    dates_out = {
        **base_dates,
        "horizon_source": valid_horizon.source if valid_horizon else None,
        "horizon_edition": valid_horizon.edition if valid_horizon else None,
        "horizon_valid_start_utc": valid_horizon.valid_start_utc if valid_horizon else None,
        "horizon_valid_end_utc": valid_horizon.valid_end_utc if valid_horizon else None,
    }

    bearings: list[dict[str, Any]] = []
    classified: list[tuple[datetime, SkyPoint, float | None, float | None, float | None, str, tuple[str, ...]]] = []
    for pt in ordered:
        dt = _parse_rfc3339(pt.valid_utc, "sky_point.valid_utc")
        if valid_horizon is None:
            min_alt = max_alt = h_source = None
            gaps = tuple(horizon_reasons)
            cls = "unknown"
            clearance = None
        else:
            min_alt, max_alt, h_source, gaps = valid_horizon.bounds_at(pt.azimuth_deg)
            cls = _classify_sample(pt.altitude_deg, min_alt, max_alt, gaps, min_clearance_deg)
            clearance = (pt.altitude_deg - min_alt) if min_alt is not None else None
        local = to_st_johns_display(pt.valid_utc)
        bearings.append({
            "valid_utc": pt.valid_utc,
            "local": local,
            "azimuth_deg": round(pt.azimuth_deg, 3),
            "compass": _compass_label(pt.azimuth_deg),
            "altitude_deg": round(pt.altitude_deg, 3),
            "horizon_min_deg": round(min_alt, 3) if min_alt is not None else None,
            "horizon_max_deg": round(max_alt, 3) if max_alt is not None else None,
            "clearance_deg": round(clearance, 3) if clearance is not None else None,
            "classification": cls,
            "horizon_source": h_source,
            "gaps": list(gaps),
        })
        classified.append((dt, pt, min_alt, max_alt, clearance, cls, gaps))

    if valid_horizon is None:
        return {
            "site_id": site_id,
            "horizon_status": "unknown",
            "visibility_status": "unknown",
            "missing_reasons": sorted(set(horizon_reasons)),
            "visibility_intervals": [],
            "bearings": bearings,
            "interval_counts": {"visible": 0, "blocked": 0, "uncertain": 0, "unknown": len(classified)},
            "source_dates": dates_out,
            "display_timezone": DISPLAY_TIMEZONE,
        }

    # Build visibility intervals without ever interpolating across `unknown`.
    vis_intervals: list[dict[str, Any]] = []
    counts = {"visible": 0, "blocked": 0, "uncertain": 0, "unknown": 0}
    sample_classes = [row[5] for row in classified]
    for cls in sample_classes:
        if cls == "visible":
            counts["visible"] += 1
        elif cls in ("blocked", "below_clearance"):
            counts["blocked"] += 1
        elif cls == "uncertain":
            counts["uncertain"] += 1
        else:
            counts["unknown"] += 1

    if len(classified) == 1:
        dt, pt, min_alt, _max_alt, clearance, cls, _gaps = classified[0]
        if cls == "visible" and clearance is not None:
            vis_intervals.append(
                _build_visibility_interval(dt, dt, pt.azimuth_deg, pt.azimuth_deg, pt.altitude_deg, clearance, "point-sample")
            )
    else:
        open_start: tuple[datetime, float, float, float] | None = None
        for idx in range(len(classified) - 1):
            dt0, pt0, min0, max0, clr0, cls0, _gaps0 = classified[idx]
            dt1, pt1, min1, max1, clr1, cls1, _gaps1 = classified[idx + 1]
            span_s = (dt1 - dt0).total_seconds()
            if span_s <= 0:
                continue

            # Never interpolate across unknown gaps.
            if cls0 == "unknown" or cls1 == "unknown":
                if open_start is not None:
                    s_dt, s_az, peak_alt, min_clr = open_start
                    vis_intervals.append(
                        _build_visibility_interval(s_dt, dt0, s_az, pt0.azimuth_deg, peak_alt, min_clr, "interpolated-track")
                    )
                    open_start = None
                elif cls0 == "visible" and clr0 is not None:
                    vis_intervals.append(
                        _build_visibility_interval(dt0, dt0, pt0.azimuth_deg, pt0.azimuth_deg, pt0.altitude_deg, clr0, "point-sample")
                    )
                continue

            thresh0 = (max0 if max0 is not None else min0)
            thresh1 = (max1 if max1 is not None else min1)
            assert thresh0 is not None and thresh1 is not None and min0 is not None and min1 is not None
            eff0 = max(thresh0, min0 + min_clearance_deg)
            eff1 = max(thresh1, min1 + min_clearance_deg)
            m0 = pt0.altitude_deg - eff0
            m1 = pt1.altitude_deg - eff1

            if cls0 == "visible" and cls1 == "visible":
                assert clr0 is not None and clr1 is not None
                if open_start is None:
                    open_start = (dt0, pt0.azimuth_deg, max(pt0.altitude_deg, pt1.altitude_deg), min(clr0, clr1))
                else:
                    s_dt, s_az, peak_alt, min_clr = open_start
                    open_start = (s_dt, s_az, max(peak_alt, pt0.altitude_deg, pt1.altitude_deg), min(min_clr, clr0, clr1))
            elif cls0 == "visible" and cls1 != "visible":
                assert clr0 is not None
                frac = m0 / (m0 - m1) if m0 != m1 else 0.0
                frac = max(0.0, min(1.0, frac))
                cross_dt = dt0 + timedelta(seconds=span_s * frac)
                cross_az = _interpolate_azimuth(pt0.azimuth_deg, pt1.azimuth_deg, frac)
                cross_alt = pt0.altitude_deg + frac * (pt1.altitude_deg - pt0.altitude_deg)
                cross_clr = max(0.0, clr0 + frac * ((clr1 if clr1 is not None else 0.0) - clr0))
                if open_start is None:
                    s_dt, s_az, peak_alt, min_clr = dt0, pt0.azimuth_deg, max(pt0.altitude_deg, cross_alt), min(clr0, cross_clr)
                else:
                    s_dt, s_az, peak_alt, min_clr = open_start
                    peak_alt = max(peak_alt, pt0.altitude_deg, cross_alt)
                    min_clr = min(min_clr, clr0, cross_clr)
                vis_intervals.append(
                    _build_visibility_interval(s_dt, cross_dt, s_az, cross_az, peak_alt, min_clr, "interpolated-track")
                )
                open_start = None
            elif cls0 != "visible" and cls1 == "visible":
                assert clr1 is not None
                frac = m0 / (m0 - m1) if m0 != m1 else 1.0
                frac = max(0.0, min(1.0, frac))
                cross_dt = dt0 + timedelta(seconds=span_s * frac)
                cross_az = _interpolate_azimuth(pt0.azimuth_deg, pt1.azimuth_deg, frac)
                cross_alt = pt0.altitude_deg + frac * (pt1.altitude_deg - pt0.altitude_deg)
                cross_clr = max(0.0, (clr0 if clr0 is not None else 0.0) + frac * (clr1 - (clr0 if clr0 is not None else 0.0)))
                open_start = (cross_dt, cross_az, max(cross_alt, pt1.altitude_deg), min(cross_clr, clr1))
            else:
                if open_start is not None:
                    s_dt, s_az, peak_alt, min_clr = open_start
                    vis_intervals.append(
                        _build_visibility_interval(s_dt, dt0, s_az, pt0.azimuth_deg, peak_alt, min_clr, "interpolated-track")
                    )
                    open_start = None

        last_dt, last_pt, _lm, _lx, last_clr, last_cls, _lg = classified[-1]
        if open_start is not None:
            s_dt, s_az, peak_alt, min_clr = open_start
            vis_intervals.append(
                _build_visibility_interval(s_dt, last_dt, s_az, last_pt.azimuth_deg, peak_alt, min_clr, "interpolated-track")
            )
        elif last_cls == "visible" and last_clr is not None:
            vis_intervals.append(
                _build_visibility_interval(last_dt, last_dt, last_pt.azimuth_deg, last_pt.azimuth_deg, last_pt.altitude_deg, last_clr, "point-sample")
            )

    all_gaps = sorted({gap for row in classified for gap in row[6]})
    if counts["unknown"] == len(classified):
        horizon_status = "unknown"
        visibility_status = "unknown"
    elif counts["unknown"] > 0:
        horizon_status = "partial"
        visibility_status = "partial" if vis_intervals else "unknown"
    else:
        horizon_status = "available"
        if vis_intervals:
            visibility_status = "visible"
        elif counts["uncertain"] > 0:
            visibility_status = "uncertain"
        else:
            visibility_status = "not_visible"

    return {
        "site_id": site_id,
        "horizon_status": horizon_status,
        "visibility_status": visibility_status,
        "missing_reasons": all_gaps,
        "visibility_intervals": vis_intervals,
        "bearings": bearings,
        "interval_counts": counts,
        "source_dates": dates_out,
        "display_timezone": DISPLAY_TIMEZONE,
    }


@runtime_checkable
class EventAdapter(Protocol):
    """Plugin interface for M6.2.2-M6.2.6 (#829-#833) class-specific adapters."""

    provider_id: str
    categories: tuple[str, ...]
    evidence_kind: str

    def coverage(self) -> Sequence[CoverageSpan]:
        """Return declared coverage spans for this adapter."""
        ...

    def editions(
        self,
        *,
        start_utc: str,
        end_utc: str,
        decision_cutoff_utc: str,
        site_ids: tuple[str, ...],
        plan_kind: str,
        as_of_utc: str,
    ) -> Sequence[EventEdition]:
        """Yield EventEdition records overlapping the requested UTC window."""
        ...


class EventAdapterRegistry:
    """Registry of provider/adapter plugins feeding `EventIndex`."""

    def __init__(self) -> None:
        self._adapters: dict[str, EventAdapter] = {}

    def register(self, adapter: EventAdapter) -> None:
        provider_id = _check_id(getattr(adapter, "provider_id", None), "adapter.provider_id")
        if provider_id in self._adapters:
            raise EventIndexError("duplicate_adapter", f"Adapter '{provider_id}' is already registered.")
        categories = tuple(getattr(adapter, "categories", ()))
        if not categories:
            raise EventIndexError("invalid_adapter", f"Adapter '{provider_id}' must declare at least one category.")
        for cat in categories:
            _check_enum(cat, CATEGORIES, f"adapter({provider_id}).categories[]")
        _check_enum(getattr(adapter, "evidence_kind", None), EVIDENCE_KINDS, f"adapter({provider_id}).evidence_kind")
        if not callable(getattr(adapter, "coverage", None)) or not callable(getattr(adapter, "editions", None)):
            raise EventIndexError("invalid_adapter", f"Adapter '{provider_id}' must implement coverage() and editions().")
        self._adapters[provider_id] = adapter

    def unregister(self, provider_id: str) -> None:
        self._adapters.pop(provider_id, None)

    def get(self, provider_id: str) -> EventAdapter | None:
        return self._adapters.get(provider_id)

    def list_adapters(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for provider_id in sorted(self._adapters):
            adapter = self._adapters[provider_id]
            result.append({
                "provider_id": provider_id,
                "categories": list(adapter.categories),
                "evidence_kind": adapter.evidence_kind,
            })
        return result

    def collect_coverage(self) -> tuple[list[CoverageSpan], list[dict[str, str]]]:
        spans: list[CoverageSpan] = []
        errors: list[dict[str, str]] = []
        for provider_id in sorted(self._adapters):
            adapter = self._adapters[provider_id]
            try:
                for span in adapter.coverage():
                    spans.append(span)
            except Exception as exc:
                errors.append({"provider_id": provider_id, "stage": "coverage", "error": type(exc).__name__})
        return spans, errors

    def collect_editions(self, query: EventQuery, *, as_of_utc: str) -> tuple[list[EventEdition], list[dict[str, str]]]:
        editions: list[EventEdition] = []
        errors: list[dict[str, str]] = []
        for provider_id in sorted(self._adapters):
            adapter = self._adapters[provider_id]
            if query.categories and not set(adapter.categories).intersection(query.categories):
                continue
            if query.evidence_kinds and adapter.evidence_kind not in query.evidence_kinds:
                continue
            try:
                for edition in adapter.editions(
                    start_utc=query.start_utc,
                    end_utc=query.end_utc,
                    decision_cutoff_utc=query.decision_cutoff_utc,
                    site_ids=query.site_ids,
                    plan_kind=query.plan_kind,
                    as_of_utc=as_of_utc,
                ):
                    editions.append(edition)
            except Exception as exc:
                errors.append({"provider_id": provider_id, "stage": "editions", "error": type(exc).__name__})
        return editions, errors

    def horizon_profile(self, site_id: str, *, as_of_utc: str) -> HorizonProfile | None:
        for provider_id in sorted(self._adapters):
            adapter = self._adapters[provider_id]
            hook = getattr(adapter, "horizon_profile", None)
            if callable(hook):
                try:
                    profile = hook(site_id, as_of_utc=as_of_utc)
                except Exception:
                    continue
                if profile is not None and profile.site_id == site_id:
                    return profile
        return None


def _matches_text(edition: EventEdition, q: str | None) -> bool:
    if not q:
        return True
    needle = q.casefold()
    haystack = " ".join((
        edition.event_id,
        edition.title,
        edition.summary,
        edition.category,
        edition.target_id or "",
        edition.provider_id,
        *edition.tags,
    )).casefold()
    return needle in haystack


def _evaluate_coverage(
    spans: Sequence[CoverageSpan],
    query: EventQuery,
    cutoff_dt: datetime,
    as_of_dt: datetime,
) -> dict[str, Any]:
    req_start = _parse_rfc3339(query.start_utc, "start_utc")
    req_end = _parse_rfc3339(query.end_utc, "end_utc")
    req_categories = query.categories if query.categories else CATEGORIES
    req_sites = query.site_ids

    active_spans: list[CoverageSpan] = []
    expired_spans: list[CoverageSpan] = []
    stale_spans: list[CoverageSpan] = []

    for span in spans:
        if query.plan_kind not in span.plan_kinds:
            continue
        if query.evidence_kinds and span.evidence_kind not in query.evidence_kinds:
            continue
        if span.received_utc is not None and _parse_rfc3339(span.received_utc, "received_utc") > cutoff_dt:
            continue
        if span.release_utc is not None and _parse_rfc3339(span.release_utc, "release_utc") > cutoff_dt:
            continue
        s_start = _parse_rfc3339(span.start_utc, "span.start_utc")
        s_end = _parse_rfc3339(span.end_utc, "span.end_utc")
        if not _interval_overlaps(req_start, req_end, s_start, s_end):
            continue
        if query.categories and not set(span.categories).intersection(req_categories):
            continue
        if not any(span.covers_site(site_id) for site_id in req_sites):
            continue
        if span.expires_utc is not None and _parse_rfc3339(span.expires_utc, "span.expires_utc") <= as_of_dt:
            expired_spans.append(span)
        elif span.expires_utc is None:
            stale_spans.append(span)
        else:
            active_spans.append(span)

    def _category_site_check(pool: Sequence[CoverageSpan]) -> tuple[list[str], list[str], list[tuple[datetime, datetime]]]:
        covered_cats: set[str] = set()
        covered_sites: set[str] = set()
        intervals: list[tuple[datetime, datetime]] = []
        for span in pool:
            matched_cats = set(span.categories).intersection(req_categories)
            matched_sites = {s for s in req_sites if span.covers_site(s)}
            if matched_cats and matched_sites:
                covered_cats.update(matched_cats)
                covered_sites.update(matched_sites)
                intervals.append((
                    _parse_rfc3339(span.start_utc, "span.start_utc"),
                    _parse_rfc3339(span.end_utc, "span.end_utc"),
                ))
        missing_cats = [c for c in req_categories if c not in covered_cats]
        missing_sites = [s for s in req_sites if s not in covered_sites]
        return missing_cats, missing_sites, intervals

    # For coverage checks with no explicit category filter, any active category overlapping the
    # window satisfies the window check (so querying "all categories" on a populated date isn't
    # falsely called coverage_partial solely because unrequested categories aren't indexed yet).
    if query.categories:
        missing_cats, missing_sites, active_intervals = _category_site_check(active_spans)
        missing_cats_all, missing_sites_all, all_intervals = _category_site_check([*active_spans, *stale_spans, *expired_spans])
    else:
        matched_active = [s for s in active_spans if any(s.covers_site(site_id) for site_id in req_sites)]
        matched_all = [s for s in [*active_spans, *stale_spans, *expired_spans] if any(s.covers_site(site_id) for site_id in req_sites)]
        missing_cats = [] if matched_active else list(req_categories)
        missing_sites = [site_id for site_id in req_sites if not any(s.covers_site(site_id) for s in matched_active)]
        active_intervals = [(_parse_rfc3339(s.start_utc, "start_utc"), _parse_rfc3339(s.end_utc, "end_utc")) for s in matched_active]
        missing_cats_all = [] if matched_all else list(req_categories)
        missing_sites_all = [site_id for site_id in req_sites if not any(s.covers_site(site_id) for s in matched_all)]
        all_intervals = [(_parse_rfc3339(s.start_utc, "start_utc"), _parse_rfc3339(s.end_utc, "end_utc")) for s in matched_all]

    gaps = _subtract_intervals(req_start, req_end, active_intervals)
    gap_dicts = [{"start_utc": _format_utc(g[0]), "end_utc": _format_utc(g[1])} for g in gaps]

    if active_spans and not gaps and not missing_sites and not (query.categories and missing_cats):
        cov_status = "covered"
    elif active_intervals:
        cov_status = "partial"
    elif expired_spans and not stale_spans:
        cov_status = "expired"
    elif stale_spans:
        cov_status = "stale"
    elif all_intervals and not (missing_cats_all and query.categories):
        cov_status = "partial"
    else:
        cov_status = "missing"

    return {
        "status": cov_status,
        "requested_window": {
            "start_utc": query.start_utc,
            "end_utc": query.end_utc,
            "start_local": to_st_johns_display(query.start_utc),
            "end_local": to_st_johns_display(query.end_utc),
        },
        "covered_spans": [s.to_dict() for s in active_spans],
        "stale_spans": [s.to_dict() for s in stale_spans],
        "expired_spans": [s.to_dict() for s in expired_spans],
        "uncovered_gaps": gap_dicts,
        "missing_categories": missing_cats if query.categories else [],
        "missing_sites": missing_sites,
    }


def _serialize_event(
    edition: EventEdition,
    *,
    query: EventQuery,
    eligibility_status: str,
    eligibility_reasons: list[str],
    horizons: Mapping[str, HorizonProfile | None],
    registered_sites: Mapping[str, ObserverSite],
) -> dict[str, Any]:
    start_local = to_st_johns_display(edition.valid_start_utc)
    end_local = to_st_johns_display(edition.valid_end_utc)
    source_dates = {
        "source_date": edition.source_date,
        "release_utc": edition.release_utc,
        "received_utc": edition.received_utc,
        "valid_start_utc": edition.valid_start_utc,
        "valid_end_utc": edition.valid_end_utc,
        "expires_utc": edition.expires_utc,
    }
    site_visibility: dict[str, Any] = {}
    for site_id in query.site_ids:
        track = edition.sky_tracks.get(site_id)
        site_visibility[site_id] = intersect_site_horizon(
            site_id,
            track,
            horizons.get(site_id),
            registered_sites=registered_sites,
            min_clearance_deg=query.min_horizon_clearance_deg,
            source_dates=source_dates,
        )
    return {
        "event_id": edition.event_id,
        "title": edition.title,
        "summary": edition.summary,
        "category": edition.category,
        "target_id": edition.target_id,
        "tags": list(edition.tags),
        "provider_id": edition.provider_id,
        "provider_edition": edition.provider_edition,
        "revision": edition.revision,
        "revision_seq": edition.revision_seq,
        "release_utc": edition.release_utc,
        "received_utc": edition.received_utc,
        "valid_start_utc": edition.valid_start_utc,
        "valid_end_utc": edition.valid_end_utc,
        "valid_start_local": start_local,
        "valid_end_local": end_local,
        "crosses_local_midnight": start_local["local_date"] != end_local["local_date"],
        "expires_utc": edition.expires_utc,
        "source_date": edition.source_date,
        "evidence_kind": edition.evidence_kind,
        "content_sha256": edition.content_sha256,
        "attribution": edition.attribution,
        "attribution_note": edition.attribution_note,
        "site_ids": list(edition.site_ids),
        "plan_kinds": list(edition.plan_kinds),
        "eligibility": {
            "eligible": eligibility_status == "current",
            "status": eligibility_status,
            "reasons": list(eligibility_reasons),
        },
        "site_visibility": site_visibility,
        "metadata": dict(edition.metadata),
    }


class EventIndex:
    """Multi-edition, date-and-location event index with pluggable adapters."""

    def __init__(
        self,
        *,
        registry: EventAdapterRegistry | None = None,
        registered_sites: Mapping[str, ObserverSite] | None = None,
    ) -> None:
        self.registry = registry if registry is not None else EventAdapterRegistry()
        self.registered_sites: dict[str, ObserverSite] = dict(registered_sites or PUBLIC_SITES)
        self._editions: list[EventEdition] = []
        self._coverage: list[CoverageSpan] = []
        self._horizons: dict[str, HorizonProfile] = {}

    def register_adapter(self, adapter: EventAdapter) -> None:
        self.registry.register(adapter)

    def add_edition(self, edition: EventEdition) -> None:
        self._editions.append(edition)

    def add_coverage(self, span: CoverageSpan) -> None:
        self._coverage.append(span)

    def register_horizon(self, profile: HorizonProfile) -> None:
        if profile.site_id not in self.registered_sites:
            raise EventIndexError("unknown_site", f"Cannot register horizon for unknown site '{profile.site_id}'.")
        self._horizons[profile.site_id] = profile

    def _resolve_horizons(self, site_ids: Sequence[str], *, as_of_utc: str) -> dict[str, HorizonProfile | None]:
        resolved: dict[str, HorizonProfile | None] = {}
        for site_id in site_ids:
            if site_id in self._horizons:
                resolved[site_id] = self._horizons[site_id]
            else:
                resolved[site_id] = self.registry.horizon_profile(site_id, as_of_utc=as_of_utc)
        return resolved

    def query(self, query: EventQuery) -> dict[str, Any]:
        for site_id in query.site_ids:
            if site_id not in self.registered_sites:
                raise EventIndexError("unknown_site", f"Unknown site ID '{site_id}'.")

        cutoff_dt = _parse_rfc3339(query.decision_cutoff_utc, "decision_cutoff_utc")
        as_of_utc = query.as_of_utc if query.as_of_utc is not None else query.decision_cutoff_utc
        as_of_dt = _parse_rfc3339(as_of_utc, "as_of_utc")
        req_start = _parse_rfc3339(query.start_utc, "start_utc")
        req_end = _parse_rfc3339(query.end_utc, "end_utc")

        adapter_spans, cov_errors = self.registry.collect_coverage()
        adapter_editions, ed_errors = self.registry.collect_editions(query, as_of_utc=as_of_utc)
        all_spans = [*self._coverage, *adapter_spans]
        all_editions = [*self._editions, *adapter_editions]
        adapter_errors = [*cov_errors, *ed_errors]

        coverage = _evaluate_coverage(all_spans, query, cutoff_dt, as_of_dt)
        coverage["adapter_errors"] = adapter_errors

        # Scope editions to the requested window, categories, plan_kind, sites, evidence_kinds, and text.
        scoped: list[EventEdition] = []
        for ed in all_editions:
            if query.plan_kind not in ed.plan_kinds:
                continue
            if query.categories and ed.category not in query.categories:
                continue
            if query.evidence_kinds and ed.evidence_kind not in query.evidence_kinds:
                continue
            if not any(ed.covers_site(site_id) for site_id in query.site_ids):
                continue
            e_start = _parse_rfc3339(ed.valid_start_utc, "valid_start_utc")
            e_end = _parse_rfc3339(ed.valid_end_utc, "valid_end_utc")
            if not _interval_overlaps(req_start, req_end, e_start, e_end):
                continue
            if not _matches_text(ed, query.q):
                continue
            scoped.append(ed)

        dedup = deduplicate_editions(scoped, query.decision_cutoff_utc, as_of_utc=as_of_utc)
        horizons = self._resolve_horizons(query.site_ids, as_of_utc=as_of_utc)

        eligible_out = [
            _serialize_event(
                ed,
                query=query,
                eligibility_status="current",
                eligibility_reasons=[],
                horizons=horizons,
                registered_sites=self.registered_sites,
            )
            for ed in dedup["eligible"]
        ]
        unavailable_out = [
            _serialize_event(
                ed,
                query=query,
                eligibility_status=status,
                eligibility_reasons=reasons,
                horizons=horizons,
                registered_sites=self.registered_sites,
            )
            for ed, status, reasons in dedup["unavailable"]
        ]

        # Determine unambiguous top-level status per ADR 0002.
        if eligible_out:
            if coverage["status"] == "partial":
                top_status = "coverage_partial"
                reason = "Matching eligible events returned, but indexed coverage is partial for the requested query."
            else:
                top_status = "ok"
                reason = f"Returned {len(eligible_out)} eligible deduplicated event(s)."
        elif unavailable_out:
            statuses = {row["eligibility"]["status"] for row in unavailable_out}
            if "expired" in statuses:
                top_status = "expired"
                reason = "Matching event edition(s) are expired and cannot be used as eligible evidence."
            else:
                top_status = "stale"
                reason = "Matching event edition(s) are stale or lack required freshness metadata."
        elif coverage["status"] == "missing":
            top_status = "coverage_missing"
            reason = "Requested dates, category, site, or evidence kind are outside indexed catalogue coverage."
        elif coverage["status"] == "expired":
            top_status = "expired"
            reason = "Indexed coverage for the requested query has expired."
        elif coverage["status"] == "stale":
            top_status = "stale"
            reason = "Indexed coverage for the requested query is stale or lacks expiry verification."
        elif coverage["status"] == "partial":
            top_status = "coverage_partial"
            reason = "No matching events in the covered subset, and parts of the requested query lack coverage."
        else:
            top_status = "empty_search"
            reason = "Catalogue covers the requested window, category, and sites, with zero matching events."

        return {
            "version": INDEX_VERSION,
            "status": top_status,
            "status_reason": reason,
            "display_timezone": DISPLAY_TIMEZONE,
            "query": {
                "q": query.q,
                "categories": list(query.categories),
                "start_utc": query.start_utc,
                "end_utc": query.end_utc,
                "start_local": to_st_johns_display(query.start_utc),
                "end_local": to_st_johns_display(query.end_utc),
                "decision_cutoff_utc": query.decision_cutoff_utc,
                "decision_cutoff_local": to_st_johns_display(query.decision_cutoff_utc),
                "as_of_utc": as_of_utc,
                "site_ids": list(query.site_ids),
                "plan_kind": query.plan_kind,
                "evidence_kinds": list(query.evidence_kinds),
                "min_horizon_clearance_deg": query.min_horizon_clearance_deg,
            },
            "coverage": coverage,
            "deduplication": {
                "input_editions": dedup["input_count"],
                "eligible_events": len(eligible_out),
                "superseded_editions": dedup["superseded"],
                "late_excluded_count": dedup["late_excluded_count"],
                "expired_or_stale_events": len(unavailable_out),
                "excluded_editions": dedup["excluded"],
            },
            "events": eligible_out,
            "unavailable_events": unavailable_out,
            "silent_fallback_permitted": False,
            "probability_claim_status": "none",
            "registered_adapters": self.registry.list_adapters(),
        }


# ---------------------------------------------------------------------------
# Built-in adapters bridging existing M5 bundled sources (no silent mixing)
# ---------------------------------------------------------------------------

def _load_horizons_edition(target: str, site_ids: tuple[str, ...]) -> tuple[EventEdition | None, CoverageSpan | None]:
    window = WINDOWS.get(target)
    if window is None:
        return None, None
    category = "planets" if target == "jupiter" else "moon_dark_sky"
    tracks: dict[str, tuple[SkyPoint, ...]] = {}
    provenance = None
    receipt_values: list[str] = []
    for site_id in site_ids:
        site = PUBLIC_SITES.get(site_id)
        if site is None:
            continue
        spec = EventSpec(target, site, window.start, window.start, window.end)
        points: list[SkyPoint] = []
        for instant in window.instants(utc(window.start), utc(window.end)):
            row = retained_position(spec, instant, window)
            if row is None:
                continue
            pt, prov, rec_utc = row
            points.append(SkyPoint(pt["valid_utc"], pt["azimuth_deg"], pt["altitude_deg"]))
            if provenance is None:
                provenance = prov
            if rec_utc:
                receipt_values.append(_norm_utc(rec_utc, "received_utc"))
        if points:
            tracks[site_id] = tuple(points)

    if provenance is None or not tracks:
        return None, None
    received = max(receipt_values) if receipt_values else provenance.complete_receipt_utc
    revision = f"{provenance.revisions[0]}/{provenance.revisions[1]}" if len(provenance.revisions) >= 2 else "v1"
    title_map = {
        "jupiter": "Jupiter (bundled Horizons reference)",
        "sun": "Sun depression / dark-sky window (bundled Horizons)",
        "moon": "Moon track (bundled Horizons)",
    }
    event_id = f"horizons-{target}-{window.start[:10]}"
    edition = EventEdition(
        event_id=event_id,
        title=title_map[target],
        summary=f"Bundled {provenance.source} computed airless positions ({provenance.frame}).",
        category=category,
        provider_id="bundled-horizons",
        provider_edition=provenance.revisions[1] if len(provenance.revisions) >= 2 else provenance.source,
        revision=revision,
        release_utc=provenance.release_utc,
        received_utc=received,
        valid_start_utc=window.start,
        valid_end_utc=window.end,
        expires_utc=provenance.expires_utc,
        evidence_kind="retained",
        target_id=target,
        tags=(target, "horizons", "computed", category),
        site_ids=tuple(sorted(tracks.keys())),
        content_sha256=provenance.content_sha256 if _SHA256_RE.fullmatch(provenance.content_sha256) else None,
        attribution=provenance.source,
        attribution_note="Computed ephemeris reference; not a live weather or trip-success forecast.",
        sky_tracks=tracks,
        metadata={"cadence_seconds": window.cadence, "earth_orientation": window.earth_orientation},
    )
    span = CoverageSpan(
        provider_id="bundled-horizons",
        categories=(category,),
        start_utc=window.start,
        end_utc=window.end,
        site_ids=tuple(sorted(tracks.keys())),
        evidence_kind="retained",
        release_utc=provenance.release_utc,
        received_utc=received,
        expires_utc=provenance.expires_utc,
        note=f"Bundled Horizons window for {target}",
    )
    return edition, span


class BundledHorizonsAdapter:
    """Adapter exposing the bundled M4/M5 Horizons retained samples (`sun`, `moon`, `jupiter`)."""

    provider_id = "bundled-horizons"
    categories = ("planets", "moon_dark_sky")
    evidence_kind = "retained"

    def __init__(self, site_ids: tuple[str, ...] = tuple(PUBLIC_SITES.keys())) -> None:
        self._site_ids = site_ids

    def coverage(self) -> Sequence[CoverageSpan]:
        spans: list[CoverageSpan] = []
        for target in ("sun", "moon", "jupiter"):
            _ed, span = _load_horizons_edition(target, self._site_ids)
            if span is not None:
                spans.append(span)
        return spans

    def editions(
        self,
        *,
        start_utc: str,
        end_utc: str,
        decision_cutoff_utc: str,
        site_ids: tuple[str, ...],
        plan_kind: str,
        as_of_utc: str,
    ) -> Sequence[EventEdition]:
        out: list[EventEdition] = []
        for target in ("sun", "moon", "jupiter"):
            ed, _span = _load_horizons_edition(target, site_ids)
            if ed is not None:
                out.append(ed)
        return out


class BundledCatalogueSimulationAdapter:
    """Adapter wrapping existing M5 synthetic event fixtures (`evidence_kind='simulation'`).

    Always labeled `simulation` so callers can distinguish simulated examples from
    provider or retained evidence (ADR 0002). Never silently substituted when
    `evidence_kinds` excludes `'simulation'`.
    """

    provider_id = "bundled-m5-simulations"
    categories = tuple(sorted(set(EVENT_CATEGORY_MAP.values()) - {"planets"}))
    evidence_kind = "simulation"

    _SIM_DEFS: tuple[tuple[str, str, str, str, str, str], ...] = (
        ("solar-eclipse", "Simulated solar eclipse (#709)", ECLIPSE_START, ECLIPSE_END, "2026-12-22T00:01:00Z", "2026-12-24T18:02:00Z"),
        ("lunar-eclipse", "Simulated lunar eclipse (#709)", ECLIPSE_START, ECLIPSE_END, "2026-12-22T00:01:00Z", "2026-12-24T18:02:00Z"),
        ("field", "Simulated deep-sky field (#711)", OBJECT_START, OBJECT_END, "2027-01-09T21:00:00Z", "2027-01-11T00:00:00Z"),
        ("radiant", "Simulated meteor shower radiant (#711)", OBJECT_START, OBJECT_END, "2027-01-09T21:00:00Z", "2027-01-11T00:00:00Z"),
        ("comet", "Simulated comet orbit (#711)", OBJECT_START, OBJECT_END, "2027-01-09T21:00:00Z", "2027-01-11T00:00:00Z"),
        ("occultation", "Simulated star occultation (#712)", OCCULT_START, OCCULT_END, "2027-01-10T00:00:00Z", "2027-01-10T01:21:00Z"),
        ("illuminated-pass", "Simulated illuminated satellite pass (#712)", PASS_START, PASS_END, "2027-01-10T00:00:00Z", "2027-01-10T01:21:00Z"),
        ("aurora", "Simulated aurora oval forecast (#710)", AURORA_FIRST, AURORA_UPDATE, "2027-01-10T20:58:00Z", AURORA_FIRST),
    )

    def coverage(self) -> Sequence[CoverageSpan]:
        return [
            CoverageSpan(
                provider_id=self.provider_id,
                categories=(EVENT_CATEGORY_MAP[event],),
                start_utc=start,
                end_utc=end,
                site_ids=("st-johns", "whitbourne"),
                evidence_kind="simulation",
                received_utc=receipt,
                expires_utc=SIMULATION_READ_UTC,
                note=f"Simulated M5 fixture for {event}",
            )
            for event, _title, start, end, receipt, _sel in self._SIM_DEFS
        ]

    def editions(
        self,
        *,
        start_utc: str,
        end_utc: str,
        decision_cutoff_utc: str,
        site_ids: tuple[str, ...],
        plan_kind: str,
        as_of_utc: str,
    ) -> Sequence[EventEdition]:
        cutoff_dt = _parse_rfc3339(decision_cutoff_utc, "decision_cutoff_utc")
        out: list[EventEdition] = []
        for event, title, start, end, receipt, selected in self._SIM_DEFS:
            category = EVENT_CATEGORY_MAP[event]
            tracks: dict[str, tuple[SkyPoint, ...]] = {}
            rec_dt = _parse_rfc3339(receipt, "receipt")
            if cutoff_dt >= rec_dt and cutoff_dt <= _parse_rfc3339(selected, "selected"):
                for site_id in site_ids:
                    if site_id not in PUBLIC_SITES:
                        continue
                    try:
                        rec = event_record(site_id, event, "simulation", selected, decision_cutoff_utc)
                    except (KeyError, ValueError):
                        continue
                    geom = rec.get("geometry") or {}
                    pts: list[SkyPoint] = []
                    for row in geom.get("points") or []:
                        if "valid_utc" in row and "azimuth_deg" in row and "altitude_deg" in row:
                            az, alt = row["azimuth_deg"], row["altitude_deg"]
                            if 0 <= az < 360 and -90 <= alt <= 90:
                                pts.append(SkyPoint(row["valid_utc"], float(az), float(alt)))
                    if pts:
                        tracks[site_id] = tuple(pts)
            out.append(
                EventEdition(
                    event_id=f"sim-{event}-{start[:10]}",
                    title=title,
                    summary="Invented synthetic M5 catalogue fixture for regression testing.",
                    category=category,
                    provider_id=self.provider_id,
                    provider_edition="fixture-v1",
                    revision="v1",
                    received_utc=receipt,
                    valid_start_utc=start,
                    valid_end_utc=end,
                    expires_utc=SIMULATION_READ_UTC,
                    evidence_kind="simulation",
                    target_id=event,
                    tags=(event, category, "simulation", "fixture"),
                    site_ids=("st-johns", "whitbourne"),
                    attribution="Synthetic Avalon M5 fixture",
                    attribution_note="Simulated example — not a measured provider observation or forecast.",
                    sky_tracks=tracks,
                )
            )
        return out


def default_event_index(
    *,
    extra_adapters: Sequence[EventAdapter] = (),
    include_local_state: bool = True,
    ephemeris_dir: str | Path | None = None,
) -> EventIndex:
    """Create the default Avalon EventIndex backed by bundled local adapters.

    When `include_local_state` is True and a local ephemeris directory exists
    (explicit `ephemeris_dir`, `ADVANCED_WEATHER_EPHEMERIS_DIR`, or
    `~/.local/state/advancedWeather/m6-horizons-2w` unless disabled via
    `ADVANCED_WEATHER_DISABLE_LOCAL_EPHEMERIS=1`), read-only retained adapters
    for 2-week Horizons ephemerides and NOAA SWPC OVATION are also registered.
    Zero outbound network calls are ever made.
    """
    index = EventIndex()
    index.register_adapter(BundledHorizonsAdapter())
    index.register_adapter(BundledCatalogueSimulationAdapter())
    if include_local_state:
        from .local_ephemeris import load_local_ephemeris_adapters

        for adapter in load_local_ephemeris_adapters(ephemeris_dir=ephemeris_dir):
            index.register_adapter(adapter)
    for adapter in extra_adapters:
        index.register_adapter(adapter)
    return index


def validate_query_payload(raw: Mapping[str, Any]) -> EventQuery:
    """Validate a dict of query parameters (from GET query string or POST JSON body)."""
    if not isinstance(raw, Mapping):
        raise EventIndexError("invalid_type", "Event query payload must be an object.")
    _check_no_private_coords_in_dict(raw)
    allowed = {
        "q",
        "category",
        "categories",
        "start_utc",
        "end_utc",
        "decision_cutoff_utc",
        "site_ids",
        "plan_kind",
        "evidence_kinds",
        "as_of_utc",
        "min_horizon_clearance_deg",
    }
    extra = sorted(set(raw.keys()) - allowed)
    if extra:
        raise EventIndexError("unexpected_field", f"Unexpected query field(s): {', '.join(extra)}.")
    for req in ("start_utc", "end_utc", "decision_cutoff_utc"):
        if req not in raw or raw[req] is None:
            raise EventIndexError("missing_field", f"Missing required query field '{req}'.")

    def _as_tuple(value: Any, label: str) -> tuple[str, ...]:
        if value is None or value == "":
            return ()
        if type(value) is str:
            return tuple(item.strip() for item in value.split(",") if item.strip())
        if isinstance(value, (list, tuple)) and all(type(item) is str for item in value):
            parts: list[str] = []
            for entry in value:
                parts.extend(item.strip() for item in entry.split(",") if item.strip())
            return tuple(parts)
        raise EventIndexError("invalid_type", f"'{label}' must be a string or list of strings.")

    cats_a = _as_tuple(raw.get("category"), "category")
    cats_b = _as_tuple(raw.get("categories"), "categories")
    sites_raw = raw.get("site_ids")
    site_ids = _as_tuple(sites_raw, "site_ids") if sites_raw is not None else ("st-johns", "whitbourne")
    evidence_kinds = _as_tuple(raw.get("evidence_kinds"), "evidence_kinds")

    clearance = raw.get("min_horizon_clearance_deg", 0.0)
    if type(clearance) is str:
        try:
            clearance = float(clearance)
        except ValueError as exc:
            raise EventIndexError("invalid_clearance", "'min_horizon_clearance_deg' must be numeric.") from exc

    q_val = raw.get("q")
    return EventQuery(
        start_utc=raw["start_utc"],
        end_utc=raw["end_utc"],
        decision_cutoff_utc=raw["decision_cutoff_utc"],
        q=q_val,
        categories=(*cats_a, *cats_b),
        site_ids=site_ids,
        plan_kind=raw.get("plan_kind", "upcoming"),
        evidence_kinds=evidence_kinds,
        as_of_utc=raw.get("as_of_utc"),
        min_horizon_clearance_deg=clearance,
    )
