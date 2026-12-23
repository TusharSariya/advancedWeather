"""Comets, occultations, and illuminated satellite passes EventAdapter (M6.2.5 / #832).

Implements an `EventAdapter` plugin conforming to `event_index.py` for
categories `("comet", "occultation", "satellite_pass")`, normalizing dated
orbital and track records from MPC/Horizons, Occult/IOTA/Gaia, and
CelesTrak/TLE/OMM contracts while building directly on merged M5
`brief_events.py` (#712) and `object_geometry.py` (#711).

Scientific and safety guarantees (ADR 0001, ADR 0002, issue #832, V4 #682):
- UTC joins everywhere; `America/St_Johns` display on every contact and
  interval; explicit `release_utc`, `received_utc`, `valid_start_utc`,
  `valid_end_utc`, `expires_utc`, and `orbital_epoch_utc` with strict
  decision-cutoff exclusion before edition winner selection.
- Verbatim subsecond timing preservation (`utc`, `local_iso_verbatim`,
  `precision_seconds`, trailing fractional digits never stripped or rounded).
- **Strict site isolation:** every record explicitly declares its covered
  sites; a track missing `whitbourne` (or any requested site) returns
  `status: "unknown"`, `missing_reasons: ["missing_site_track"]`, and zero
  contacts or illumination intervals — NEVER inheriting another site's data.
- **Expired orbital inputs suppress predictions:** if `expires_utc <= as_of_utc`
  or `orbital_epoch_utc` exceeds the class `max_orbital_age_seconds` limit
  (either at `as_of_utc` or through `valid_end_utc`), or if `valid_start_utc`
  precedes `orbital_epoch_utc` for propagated satellite passes, ALL predicted
  contacts, illumination intervals, and sky tracks are suppressed (`events: []`
  in `EventIndex.query()`, surfaced in `unavailable_events` with explicit
  `expired` / `orbital_elements_expired` status).
- **Shared path error structure (V4 #682):** occultations and satellite passes
  carry explicit cross-track/timing uncertainty metadata with `shared_path_error`
  correlation across sites.
- **CelesTrak long-ID preservation:** full 6+ digit `NORAD_CAT_ID` preserved;
  legacy 5-digit TLE representation fails closed on IDs > 99999.
- **Zero silent fixture fallback:** enforces one declared `evidence_kind` per
  adapter instance; never falls back to synthetic fixtures or another site.
- **No uncalibrated probability claims:** `probability_claim_status = "none"`.
- **Privacy:** forbids private coordinate fields in metadata/payload dicts and
  raw coordinate pairs in display text fields.
"""

from __future__ import annotations

from copy import deepcopy
import csv
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import io
import math
import re
from typing import Any, Mapping, Sequence

from .brief_events import (
    PropagatedPass,
    ShadowDisplacement,
    ShadowPrediction,
    illuminated_pass,
    occultation as resolve_brief_occultation,
)
from .event_geometry import FRAME, EventSpec, ObserverSite, PUBLIC_SITES
from .event_index import (
    CoverageSpan,
    EventEdition,
    EventIndex,
    EventIndexError,
    SkyPoint,
    _RAW_COORD_PAIR_RE,
    _compass_label,
    _interpolate_azimuth,
    _parse_rfc3339,
)
from .object_geometry import Comet as M5Comet
from .observing_plan import (
    DISPLAY_TIMEZONE,
    DISPLAY_ZONE,
    EVIDENCE_KINDS,
    PLAN_KINDS,
    _FORBIDDEN_COORDINATE_KEYS,
    _ID_RE,
    _SHA256_RE,
    _SITE_ID_RE,
    _format_utc,
    to_st_johns_display,
)


ADAPTER_VERSION = "avalon-transient-events-adapter/v1"
TRANSIENT_CATEGORIES: tuple[str, ...] = ("comet", "occultation", "satellite_pass")

OCCULTATION_CONTACT_CODES: tuple[str, ...] = ("D", "R", "MID")
FOOTPRINT_KINDS: tuple[str, ...] = ("point_list", "shadow_corridor", "pass_swath", "unknown")
ELEMENT_REPRESENTATIONS: tuple[str, ...] = (
    "OMM_JSON",
    "OMM_CSV",
    "TLE",
    "MPC_ORB",
    "PROPAGATED_FIXTURE",
)

# Conservative per-class orbital validity caps (seconds from orbital_epoch_utc).
# Callers may supply tighter limits per record; these defaults never override a
# tighter provider or policy cap.
DEFAULT_MAX_ORBITAL_AGE_SECONDS: Mapping[str, float] = {
    "satellite_pass": 86_400.0,       # 24 h (matches source-celestrak & M5 brief_events)
    "occultation": 14.0 * 86_400.0,   # 14 d astrometry/ephemeris update window
    "comet": 30.0 * 86_400.0,         # 30 d osculating element update window
}

_VERBATIM_RFC3339_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?(Z|z|([+-])(\d{2}):(\d{2}))$"
)
_EPOCH_UTC = datetime(1970, 1, 1, tzinfo=timezone.utc)
_MAX_LEGACY_TLE_CAT_ID = 99_999
_EXTRA_FORBIDDEN_COORD_KEYS = frozenset(
    {
        "home_lat",
        "home_lon",
        "observer_lat",
        "observer_lon",
        "site_lat",
        "site_lon",
        "private_coordinates",
        "raw_coordinates",
    }
)


def _check_id(value: Any, label: str, pattern: re.Pattern[str] = _ID_RE) -> str:
    if type(value) is not str or not value or not pattern.fullmatch(value):
        raise EventIndexError("invalid_id", f"'{label}' must be a valid bounded identifier.")
    return value


def _check_enum(value: Any, allowed: tuple[str, ...], label: str) -> str:
    if type(value) is not str or value not in allowed:
        raise EventIndexError("invalid_enum", f"'{label}' must be one of: {', '.join(allowed)}.")
    return value


def _check_no_private_coords(value: Any, path: str = "") -> None:
    """Recursively reject forbidden private coordinate keys and raw coordinate pairs."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            if type(key) is str:
                lowered = key.lower()
                if lowered in _FORBIDDEN_COORDINATE_KEYS or lowered in _EXTRA_FORBIDDEN_COORD_KEYS:
                    raise EventIndexError(
                        "private_coordinates_forbidden",
                        f"Private coordinate field '{path}{key}' is not permitted.",
                    )
            _check_no_private_coords(item, f"{path}{key}.")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _check_no_private_coords(item, f"{path}[{idx}].")


def _check_no_raw_coord_text(value: str, label: str) -> None:
    if _RAW_COORD_PAIR_RE.search(value):
        raise EventIndexError(
            "private_coordinates_forbidden",
            f"Raw coordinate pairs are not permitted in '{label}'.",
        )


def _preserve_utc_string(value: str, label: str = "timestamp") -> tuple[str, datetime, int]:
    """Validate RFC 3339 offset timestamp and return `(verbatim_utc_z, dt, frac_digits)`.

    Preserves exact fractional-second digits (including trailing zeros) without
    truncating or rounding to whole seconds.
    """
    if type(value) is not str:
        raise EventIndexError("invalid_timestamp", f"'{label}' must be an RFC 3339 string with offset.")
    match = _VERBATIM_RFC3339_RE.fullmatch(value)
    if not match:
        raise EventIndexError(
            "missing_or_invalid_offset",
            f"'{label}' must be RFC 3339 with explicit UTC offset (Z or ±HH:MM).",
        )
    dt = _parse_rfc3339(value, label)
    frac_str = match.group(7) or ""
    frac_digits = len(frac_str)
    base = dt.strftime("%Y-%m-%dT%H:%M:%S")
    if frac_digits > 0:
        micro = f"{dt.microsecond:06d}"[:frac_digits]
        verbatim = f"{base}.{micro}Z"
    else:
        verbatim = f"{base}Z"
    return verbatim, dt, frac_digits


def _norm_nullable_utc(value: str | None, label: str) -> str | None:
    if value is None:
        return None
    verbatim, _dt, _digits = _preserve_utc_string(value, label)
    return verbatim


def _infer_precision_seconds(frac_digits: int) -> float:
    if frac_digits <= 0:
        return 1.0
    return 10.0 ** (-frac_digits)


def _precision_digits(precision_seconds: float) -> int:
    if precision_seconds >= 1.0:
        return 0
    return min(6, max(1, int(math.ceil(-math.log10(precision_seconds) - 1e-12))))


def _format_utc_precision(dt: datetime, precision_seconds: float) -> str:
    """Format a UTC datetime preserving the requested fractional-second precision."""
    utc_dt = dt.astimezone(timezone.utc)
    digits = _precision_digits(precision_seconds)
    if digits == 0:
        if utc_dt.microsecond == 0:
            return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        return _format_utc(utc_dt)
    quantum = 10 ** (6 - digits)
    total_us = int(round(utc_dt.microsecond / quantum)) * quantum
    if total_us >= 1_000_000:
        utc_dt = utc_dt + timedelta(seconds=1)
        total_us -= 1_000_000
    base = utc_dt.strftime("%Y-%m-%dT%H:%M:%S")
    frac = f"{total_us:06d}"[:digits]
    return f"{base}.{frac}Z"


def _display_with_precision(verbatim_utc: str, dt: datetime, frac_digits: int) -> dict[str, Any]:
    """Build `America/St_Johns` display preserving exact fractional-second digits."""
    display = to_st_johns_display(_format_utc(dt))
    local_dt = dt.astimezone(DISPLAY_ZONE)
    base = local_dt.strftime("%Y-%m-%dT%H:%M:%S")
    if frac_digits > 0:
        frac = f"{local_dt.microsecond:06d}"[:frac_digits]
        local_iso_verbatim = f"{base}.{frac}{display['offset']}"
    else:
        local_iso_verbatim = f"{base}{display['offset']}"
    return {
        **display,
        "local_iso_verbatim": local_iso_verbatim,
        "utc_verbatim": verbatim_utc,
    }


def _instant_payload(value: str, label: str = "instant") -> dict[str, Any]:
    verbatim, dt, frac_digits = _preserve_utc_string(value, label)
    return {
        "utc": verbatim,
        "local": _display_with_precision(verbatim, dt, frac_digits),
        "precision_seconds": _infer_precision_seconds(frac_digits),
    }


def _check_finite_range(value: float | None, lo: float, hi: float, label: str) -> float | None:
    if value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
        raise EventIndexError("invalid_number", f"'{label}' must be finite in [{lo}, {hi}].")
    return float(value)


def _check_positive_finite(value: float | None, label: str, *, allow_zero: bool = False) -> float | None:
    if value is None:
        return None
    ok = value >= 0.0 if allow_zero else value > 0.0
    if type(value) not in (int, float) or not math.isfinite(value) or not ok:
        cmp_word = "non-negative" if allow_zero else "positive"
        raise EventIndexError("invalid_number", f"'{label}' must be a {cmp_word} finite number.")
    return float(value)


def _check_finite_optional(value: float | None, label: str) -> float | None:
    if value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value):
        raise EventIndexError("invalid_number", f"'{label}' must be a finite number.")
    return float(value)


# ---------------------------------------------------------------------------
# Shared provenance, footprint, and uncertainty contracts
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FootprintCoverage:
    """Explicit per-site spatial footprint / path coverage (never implies global validity)."""

    kind: str
    covered_site_ids: tuple[str, ...]
    centerline_km: float | None = None
    corridor_half_width_km: float | None = None
    one_sigma_half_width_km: float | None = None
    three_sigma_half_width_km: float | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        _check_enum(self.kind, FOOTPRINT_KINDS, "footprint.kind")
        if not isinstance(self.covered_site_ids, (tuple, list)):
            raise EventIndexError("invalid_footprint", "footprint.covered_site_ids must be a sequence.")
        seen: list[str] = []
        for site_id in self.covered_site_ids:
            _check_id(site_id, "footprint.covered_site_ids[]", _SITE_ID_RE)
            if site_id not in seen:
                seen.append(site_id)
        object.__setattr__(self, "covered_site_ids", tuple(seen))
        object.__setattr__(self, "centerline_km", _check_finite_optional(self.centerline_km, "footprint.centerline_km"))
        object.__setattr__(
            self,
            "corridor_half_width_km",
            _check_positive_finite(self.corridor_half_width_km, "footprint.corridor_half_width_km", allow_zero=True),
        )
        object.__setattr__(
            self,
            "one_sigma_half_width_km",
            _check_positive_finite(self.one_sigma_half_width_km, "footprint.one_sigma_half_width_km", allow_zero=True),
        )
        object.__setattr__(
            self,
            "three_sigma_half_width_km",
            _check_positive_finite(self.three_sigma_half_width_km, "footprint.three_sigma_half_width_km", allow_zero=True),
        )
        if self.note is not None:
            _check_no_raw_coord_text(self.note, "footprint.note")

    def covers_site(self, site_id: str) -> bool:
        return site_id in self.covered_site_ids

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "covered_site_ids": list(self.covered_site_ids),
            "centerline_km": self.centerline_km,
            "corridor_half_width_km": self.corridor_half_width_km,
            "one_sigma_half_width_km": self.one_sigma_half_width_km,
            "three_sigma_half_width_km": self.three_sigma_half_width_km,
            "note": self.note,
        }


@dataclass(frozen=True)
class UncertaintySpec:
    """Timing, cross-track, and angular uncertainty metadata with correlation flag."""

    basis: str
    timing_sigma_seconds: float | None = None
    cross_track_sigma_km: float | None = None
    along_track_sigma_km: float | None = None
    angular_sigma_arcsec: float | None = None
    shared_path_error: bool = False
    error_structure_id: str | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        if type(self.basis) is not str or not self.basis.strip():
            raise EventIndexError("invalid_uncertainty", "uncertainty.basis must be a non-empty string.")
        object.__setattr__(
            self,
            "timing_sigma_seconds",
            _check_positive_finite(self.timing_sigma_seconds, "uncertainty.timing_sigma_seconds", allow_zero=True),
        )
        object.__setattr__(
            self,
            "cross_track_sigma_km",
            _check_positive_finite(self.cross_track_sigma_km, "uncertainty.cross_track_sigma_km", allow_zero=True),
        )
        object.__setattr__(
            self,
            "along_track_sigma_km",
            _check_positive_finite(self.along_track_sigma_km, "uncertainty.along_track_sigma_km", allow_zero=True),
        )
        object.__setattr__(
            self,
            "angular_sigma_arcsec",
            _check_positive_finite(self.angular_sigma_arcsec, "uncertainty.angular_sigma_arcsec", allow_zero=True),
        )
        if type(self.shared_path_error) is not bool:
            raise EventIndexError("invalid_boolean", "uncertainty.shared_path_error must be bool.")
        if self.error_structure_id is not None:
            _check_id(self.error_structure_id, "uncertainty.error_structure_id")
        if self.note is not None:
            _check_no_raw_coord_text(self.note, "uncertainty.note")

    def to_dict(self) -> dict[str, Any]:
        return {
            "basis": self.basis,
            "timing_sigma_seconds": self.timing_sigma_seconds,
            "cross_track_sigma_km": self.cross_track_sigma_km,
            "along_track_sigma_km": self.along_track_sigma_km,
            "angular_sigma_arcsec": self.angular_sigma_arcsec,
            "shared_path_error": self.shared_path_error,
            "error_structure_id": self.error_structure_id,
            "note": self.note,
        }


@dataclass(frozen=True)
class TransientProvenance:
    """ADR 0001 / ADR 0002 provenance with explicit orbital epoch and age limit."""

    provider_id: str
    provider_edition: str
    revision: str
    evidence_kind: str
    orbital_epoch_utc: str | None = None
    max_orbital_age_seconds: float | None = None
    release_utc: str | None = None
    received_utc: str | None = None
    expires_utc: str | None = None
    revision_seq: int = 0
    native_time_scale: str = "UTC"
    native_epoch_text: str | None = None
    frame: str = FRAME
    source_url: str | None = None
    source_date: str | None = None
    content_sha256: str | None = None
    attribution: str | None = None
    attribution_note: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.provider_id, "provenance.provider_id")
        if type(self.provider_edition) is not str or not self.provider_edition.strip():
            raise EventIndexError("invalid_edition", "TransientProvenance provider_edition must be non-empty.")
        if type(self.revision) is not str or not self.revision.strip():
            raise EventIndexError("invalid_revision", "TransientProvenance revision must be non-empty.")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "provenance.evidence_kind")
        if type(self.revision_seq) is not int or self.revision_seq < 0:
            raise EventIndexError("invalid_revision_seq", "revision_seq must be a non-negative integer.")
        object.__setattr__(
            self,
            "orbital_epoch_utc",
            _norm_nullable_utc(self.orbital_epoch_utc, "provenance.orbital_epoch_utc"),
        )
        object.__setattr__(
            self,
            "max_orbital_age_seconds",
            _check_positive_finite(self.max_orbital_age_seconds, "provenance.max_orbital_age_seconds"),
        )
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "provenance.release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "provenance.received_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "provenance.expires_utc"))
        if self.content_sha256 is not None:
            if type(self.content_sha256) is not str or not _SHA256_RE.fullmatch(self.content_sha256):
                raise EventIndexError("invalid_sha256", "content_sha256 must be a 64-character lowercase hex digest.")
        if self.source_date is None:
            anchor = self.release_utc or self.received_utc or self.orbital_epoch_utc
            if anchor is not None:
                object.__setattr__(self, "source_date", anchor[:10])

    def effective_max_age_seconds(self, category: str) -> float:
        if self.max_orbital_age_seconds is not None:
            return self.max_orbital_age_seconds
        return DEFAULT_MAX_ORBITAL_AGE_SECONDS[category]

    def orbital_expires_utc(self, category: str) -> str | None:
        if self.orbital_epoch_utc is None:
            return None
        epoch_dt = _parse_rfc3339(self.orbital_epoch_utc, "orbital_epoch_utc")
        max_age = self.effective_max_age_seconds(category)
        return _format_utc(epoch_dt + timedelta(seconds=max_age))

    def tie_break_key(self) -> tuple[Any, ...]:
        rec_dt = _parse_rfc3339(self.received_utc, "received_utc") if self.received_utc else _EPOCH_UTC
        rel_dt = _parse_rfc3339(self.release_utc, "release_utc") if self.release_utc else _EPOCH_UTC
        return (
            rec_dt,
            rel_dt,
            self.revision_seq,
            self.provider_edition,
            self.revision,
            self.provider_id,
            self.content_sha256 or "",
        )

    def source_dates(self, category: str, valid_start_utc: str, valid_end_utc: str) -> dict[str, Any]:
        return {
            "source_date": self.source_date or valid_start_utc[:10],
            "orbital_epoch_utc": self.orbital_epoch_utc,
            "orbital_expires_utc": self.orbital_expires_utc(category),
            "max_orbital_age_seconds": self.effective_max_age_seconds(category),
            "native_epoch_text": self.native_epoch_text,
            "native_time_scale": self.native_time_scale,
            "frame": self.frame,
            "release_utc": self.release_utc,
            "received_utc": self.received_utc,
            "valid_start_utc": valid_start_utc,
            "valid_end_utc": valid_end_utc,
            "source_expires_utc": self.expires_utc,
            "source_url": self.source_url,
        }


def _evaluate_orbital_status(
    prov: TransientProvenance,
    category: str,
    valid_start_utc: str,
    valid_end_utc: str,
    as_of_dt: datetime,
) -> tuple[str, list[str], str | None]:
    """Evaluate orbital freshness & snapshot expiry.

    Returns `(status, reasons, effective_expires_utc)` where `status` is one of:
    - `'current'`: fresh orbital elements and unexpired snapshot
    - `'expired'`: expired snapshot OR orbital epoch exceeds max age limit -> SUPPRESS
    - `'stale'`: missing `expires_utc` OR missing `orbital_epoch_utc` -> SUPPRESS
    - `'unavailable'`: `evidence_kind == 'unknown'` -> SUPPRESS
    """
    reasons: list[str] = []
    if prov.evidence_kind == "unknown":
        reasons.append("evidence_unknown")

    expired = False
    stale = False

    start_dt = _parse_rfc3339(valid_start_utc, "valid_start_utc")
    end_dt = _parse_rfc3339(valid_end_utc, "valid_end_utc")

    if prov.expires_utc is not None:
        exp_dt = _parse_rfc3339(prov.expires_utc, "expires_utc")
        if exp_dt <= as_of_dt:
            expired = True
            reasons.extend(["snapshot_expired", "orbital_elements_expired"])
    else:
        stale = True
        reasons.append("missing_expires")

    orbital_exp_utc: str | None = None
    if prov.orbital_epoch_utc is None:
        stale = True
        reasons.append("missing_orbital_epoch")
    else:
        epoch_dt = _parse_rfc3339(prov.orbital_epoch_utc, "orbital_epoch_utc")
        max_age = prov.effective_max_age_seconds(category)
        orbital_exp_dt = epoch_dt + timedelta(seconds=max_age)
        orbital_exp_utc = _format_utc(orbital_exp_dt)
        age_at_as_of = (as_of_dt - epoch_dt).total_seconds()
        age_at_end = (end_dt - epoch_dt).total_seconds()

        if age_at_as_of > max_age:
            expired = True
            reasons.extend(["orbital_epoch_too_old", "orbital_elements_expired"])
        if age_at_end > max_age:
            expired = True
            reasons.extend(["event_window_exceeds_element_age_limit", "orbital_elements_expired"])
        if category == "satellite_pass" and start_dt < epoch_dt:
            expired = True
            reasons.extend(["event_window_starts_before_element_epoch", "orbital_elements_expired"])
        elif end_dt < epoch_dt:
            expired = True
            reasons.extend(["event_window_before_element_epoch", "orbital_elements_expired"])

    dedup_reasons = sorted(set(reasons))

    if expired:
        # Clamp EventEdition.expires_utc <= as_of_utc so unmodified EventIndex.query()
        # strictly classifies this edition as `expired` and emits `events: []`.
        effective_expires = _format_utc(as_of_dt)
        if prov.expires_utc is not None:
            exp_dt = _parse_rfc3339(prov.expires_utc, "expires_utc")
            if exp_dt < as_of_dt:
                effective_expires = prov.expires_utc
        return "expired", dedup_reasons, effective_expires

    if "evidence_unknown" in dedup_reasons:
        return "unavailable", dedup_reasons, prov.expires_utc

    if stale:
        return "stale", dedup_reasons, None

    # Active: choose tighter of snapshot expires_utc and orbital epoch expiry.
    candidates = [prov.expires_utc, orbital_exp_utc]
    parsed = [(_parse_rfc3339(c, "expires"), c) for c in candidates if c is not None]
    effective_expires = min(parsed, key=lambda pair: pair[0])[1] if parsed else prov.expires_utc
    return "current", [], effective_expires


# ---------------------------------------------------------------------------
# Class 1: Comets (MPC / Horizons)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CometRecord:
    """Normalized dated comet orbital/ephemeris record (category='comet')."""

    event_id: str
    designation: str
    title: str
    valid_start_utc: str
    valid_end_utc: str
    provenance: TransientProvenance
    footprint: FootprintCoverage
    uncertainty: UncertaintySpec
    site_tracks: Mapping[str, tuple[SkyPoint, ...]] = field(default_factory=dict)
    summary: str = ""
    observation_arc_days: float | None = None
    orbital_elements: Mapping[str, Any] = field(default_factory=dict)
    motion_deg_per_hour: float | None = None
    motion_pa_deg: float | None = None
    solar_elongation_deg: float | None = None
    coma_diameter_arcmin: float | None = None
    tail_length_deg: float | None = None
    tail_pa_deg: float | None = None
    total_magnitude: float | None = None
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    tags: tuple[str, ...] = ()

    category: str = field(default="comet", init=False)

    def __post_init__(self) -> None:
        _check_id(self.event_id, "comet.event_id")
        if type(self.designation) is not str or not self.designation.strip():
            raise EventIndexError("invalid_designation", "comet.designation must be non-empty.")
        if type(self.title) is not str or not self.title.strip():
            raise EventIndexError("invalid_title", "comet.title must be non-empty.")
        _check_no_raw_coord_text(self.title, "comet.title")
        if self.summary:
            _check_no_raw_coord_text(self.summary, "comet.summary")
        s_utc, s_dt, _ = _preserve_utc_string(self.valid_start_utc, "comet.valid_start_utc")
        e_utc, e_dt, _ = _preserve_utc_string(self.valid_end_utc, "comet.valid_end_utc")
        if s_dt > e_dt:
            raise EventIndexError("invalid_interval", "comet valid_start_utc must be <= valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", s_utc)
        object.__setattr__(self, "valid_end_utc", e_utc)
        if not isinstance(self.provenance, TransientProvenance):
            raise EventIndexError("invalid_provenance", "comet.provenance must be TransientProvenance.")
        if not isinstance(self.footprint, FootprintCoverage):
            raise EventIndexError("invalid_footprint", "comet.footprint must be FootprintCoverage.")
        if not isinstance(self.uncertainty, UncertaintySpec):
            raise EventIndexError("invalid_uncertainty", "comet.uncertainty must be UncertaintySpec.")
        object.__setattr__(
            self,
            "observation_arc_days",
            _check_positive_finite(self.observation_arc_days, "comet.observation_arc_days", allow_zero=True),
        )
        object.__setattr__(
            self,
            "motion_deg_per_hour",
            _check_positive_finite(self.motion_deg_per_hour, "comet.motion_deg_per_hour", allow_zero=True),
        )
        if self.motion_pa_deg is not None:
            pa = _check_finite_range(self.motion_pa_deg, 0.0, 360.0, "comet.motion_pa_deg")
            assert pa is not None
            object.__setattr__(self, "motion_pa_deg", pa % 360.0)
        object.__setattr__(
            self,
            "solar_elongation_deg",
            _check_finite_range(self.solar_elongation_deg, 0.0, 180.0, "comet.solar_elongation_deg"),
        )
        object.__setattr__(
            self,
            "coma_diameter_arcmin",
            _check_positive_finite(self.coma_diameter_arcmin, "comet.coma_diameter_arcmin", allow_zero=True),
        )
        object.__setattr__(
            self,
            "tail_length_deg",
            _check_positive_finite(self.tail_length_deg, "comet.tail_length_deg", allow_zero=True),
        )
        if self.tail_pa_deg is not None:
            tpa = _check_finite_range(self.tail_pa_deg, 0.0, 360.0, "comet.tail_pa_deg")
            assert tpa is not None
            object.__setattr__(self, "tail_pa_deg", tpa % 360.0)
        object.__setattr__(self, "total_magnitude", _check_finite_optional(self.total_magnitude, "comet.total_magnitude"))
        _check_no_private_coords(self.orbital_elements, "comet.orbital_elements.")
        object.__setattr__(self, "orbital_elements", deepcopy(dict(self.orbital_elements)))
        for pk in self.plan_kinds:
            _check_enum(pk, PLAN_KINDS, "comet.plan_kinds[]")
        tracks_clean: dict[str, tuple[SkyPoint, ...]] = {}
        for site_id, track in self.site_tracks.items():
            _check_id(site_id, "comet.site_tracks.key", _SITE_ID_RE)
            if not self.footprint.covers_site(site_id):
                raise EventIndexError(
                    "footprint_site_mismatch",
                    f"Comet site track '{site_id}' is not declared in footprint.covered_site_ids.",
                )
            tracks_clean[site_id] = tuple(track)
        object.__setattr__(self, "site_tracks", tracks_clean)

    @property
    def site_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self.site_tracks.keys()))


# ---------------------------------------------------------------------------
# Class 2: Stellar and asteroid occultations (Occult / IOTA / Gaia)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OccultationContact:
    """Single dated occultation contact preserving exact subsecond precision."""

    code: str
    utc: str
    precision_seconds: float | None = None
    uncertainty_seconds: float | None = None
    altitude_deg: float | None = None
    azimuth_deg: float | None = None
    raw_source_time: str | None = None
    source_time_scale: str = "UTC"

    def __post_init__(self) -> None:
        _check_enum(self.code, OCCULTATION_CONTACT_CODES, "occultation_contact.code")
        verbatim, _dt, frac_digits = _preserve_utc_string(self.utc, f"occultation_contact({self.code}).utc")
        object.__setattr__(self, "utc", verbatim)
        prec = self.precision_seconds
        if prec is None:
            prec = _infer_precision_seconds(frac_digits)
        else:
            prec = _check_positive_finite(prec, f"occultation_contact({self.code}).precision_seconds")
        object.__setattr__(self, "precision_seconds", prec)
        object.__setattr__(
            self,
            "uncertainty_seconds",
            _check_positive_finite(self.uncertainty_seconds, "occultation_contact.uncertainty_seconds", allow_zero=True),
        )
        object.__setattr__(
            self,
            "altitude_deg",
            _check_finite_range(self.altitude_deg, -90.0, 90.0, "occultation_contact.altitude_deg"),
        )
        if self.azimuth_deg is not None:
            az = _check_finite_range(self.azimuth_deg, 0.0, 360.0, "occultation_contact.azimuth_deg")
            assert az is not None
            object.__setattr__(self, "azimuth_deg", az % 360.0)

    def to_dict(self) -> dict[str, Any]:
        verbatim, dt, frac_digits = _preserve_utc_string(self.utc, f"occultation_contact({self.code}).utc")
        return {
            "code": self.code,
            "utc": verbatim,
            "local": _display_with_precision(verbatim, dt, frac_digits),
            "precision_seconds": self.precision_seconds,
            "uncertainty_seconds": self.uncertainty_seconds,
            "altitude_deg": round(self.altitude_deg, 3) if self.altitude_deg is not None else None,
            "azimuth_deg": round(self.azimuth_deg, 3) if self.azimuth_deg is not None else None,
            "compass": _compass_label(self.azimuth_deg) if self.azimuth_deg is not None else None,
            "raw_source_time": self.raw_source_time,
            "source_time_scale": self.source_time_scale,
        }


@dataclass(frozen=True)
class OccultationSiteTrack:
    """Site-specific occultation contacts and chord geometry (never shared across sites)."""

    site_id: str
    in_path: bool | None
    contacts: Mapping[str, OccultationContact] = field(default_factory=dict)
    duration_seconds: float | None = None
    cross_track_offset_km: float | None = None
    along_track_offset_km: float | None = None
    path_sigma_distance: float | None = None
    sky_track: tuple[SkyPoint, ...] = ()
    grazing: bool = False
    missing_reasons: tuple[str, ...] = ()
    realization_id: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.site_id, "occultation_site.site_id", _SITE_ID_RE)
        if self.in_path is not None and type(self.in_path) is not bool:
            raise EventIndexError("invalid_boolean", "occultation_site.in_path must be bool or None.")
        clean_contacts: dict[str, OccultationContact] = {}
        for code, cp in self.contacts.items():
            if code not in OCCULTATION_CONTACT_CODES:
                raise EventIndexError("invalid_contact_code", f"Invalid occultation contact code '{code}'.")
            if not isinstance(cp, OccultationContact) or cp.code != code:
                raise EventIndexError("invalid_contact", f"Contact '{code}' must match its OccultationContact.code.")
            clean_contacts[code] = cp
        if self.in_path is False and ("D" in clean_contacts or "R" in clean_contacts):
            raise EventIndexError(
                "outside_path_cannot_have_contacts",
                f"Site '{self.site_id}' marked outside path cannot carry D/R occultation contacts.",
            )
        dur = self.duration_seconds
        if "D" in clean_contacts and "R" in clean_contacts:
            d_dt = _parse_rfc3339(clean_contacts["D"].utc, "D")
            r_dt = _parse_rfc3339(clean_contacts["R"].utc, "R")
            if r_dt < d_dt:
                raise EventIndexError("invalid_interval", f"Site '{self.site_id}' occultation R must be >= D.")
            computed_dur = round((r_dt - d_dt).total_seconds(), 6)
            if dur is None:
                dur = computed_dur
        if dur is not None:
            dur = _check_positive_finite(dur, "occultation_site.duration_seconds", allow_zero=True)
        object.__setattr__(self, "contacts", clean_contacts)
        object.__setattr__(self, "duration_seconds", dur)
        object.__setattr__(
            self,
            "cross_track_offset_km",
            _check_finite_optional(self.cross_track_offset_km, "occultation_site.cross_track_offset_km"),
        )
        object.__setattr__(
            self,
            "along_track_offset_km",
            _check_finite_optional(self.along_track_offset_km, "occultation_site.along_track_offset_km"),
        )
        object.__setattr__(
            self,
            "path_sigma_distance",
            _check_positive_finite(self.path_sigma_distance, "occultation_site.path_sigma_distance", allow_zero=True),
        )
        object.__setattr__(self, "sky_track", tuple(self.sky_track))


@dataclass(frozen=True)
class OccultationRecord:
    """Normalized stellar or asteroid occultation prediction (category='occultation')."""

    event_id: str
    target_body: str
    target_star: str
    title: str
    valid_start_utc: str
    valid_end_utc: str
    provenance: TransientProvenance
    footprint: FootprintCoverage
    uncertainty: UncertaintySpec
    site_tracks: Mapping[str, OccultationSiteTrack] = field(default_factory=dict)
    summary: str = ""
    magnitude_drop: float | None = None
    star_magnitude: float | None = None
    max_duration_seconds: float | None = None
    precision_seconds: float = 0.001
    observation_reports_excluded: bool = True
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    tags: tuple[str, ...] = ()

    category: str = field(default="occultation", init=False)

    def __post_init__(self) -> None:
        _check_id(self.event_id, "occultation.event_id")
        if type(self.target_body) is not str or not self.target_body.strip():
            raise EventIndexError("invalid_target", "occultation.target_body must be non-empty.")
        if type(self.target_star) is not str or not self.target_star.strip():
            raise EventIndexError("invalid_target", "occultation.target_star must be non-empty.")
        if type(self.title) is not str or not self.title.strip():
            raise EventIndexError("invalid_title", "occultation.title must be non-empty.")
        _check_no_raw_coord_text(self.title, "occultation.title")
        if self.summary:
            _check_no_raw_coord_text(self.summary, "occultation.summary")
        s_utc, s_dt, _ = _preserve_utc_string(self.valid_start_utc, "occultation.valid_start_utc")
        e_utc, e_dt, _ = _preserve_utc_string(self.valid_end_utc, "occultation.valid_end_utc")
        if s_dt > e_dt:
            raise EventIndexError("invalid_interval", "occultation valid_start_utc must be <= valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", s_utc)
        object.__setattr__(self, "valid_end_utc", e_utc)
        if not isinstance(self.provenance, TransientProvenance):
            raise EventIndexError("invalid_provenance", "occultation.provenance must be TransientProvenance.")
        if not isinstance(self.footprint, FootprintCoverage):
            raise EventIndexError("invalid_footprint", "occultation.footprint must be FootprintCoverage.")
        if not isinstance(self.uncertainty, UncertaintySpec):
            raise EventIndexError("invalid_uncertainty", "occultation.uncertainty must be UncertaintySpec.")
        object.__setattr__(
            self,
            "magnitude_drop",
            _check_positive_finite(self.magnitude_drop, "occultation.magnitude_drop", allow_zero=True),
        )
        object.__setattr__(self, "star_magnitude", _check_finite_optional(self.star_magnitude, "occultation.star_magnitude"))
        object.__setattr__(
            self,
            "max_duration_seconds",
            _check_positive_finite(self.max_duration_seconds, "occultation.max_duration_seconds", allow_zero=True),
        )
        _check_positive_finite(self.precision_seconds, "occultation.precision_seconds")
        if self.observation_reports_excluded is not True:
            raise EventIndexError(
                "observation_reports_forbidden",
                "Observation reports cannot be treated as occultation prediction inputs.",
            )
        for pk in self.plan_kinds:
            _check_enum(pk, PLAN_KINDS, "occultation.plan_kinds[]")
        clean_sites: dict[str, OccultationSiteTrack] = {}
        for site_id, track in self.site_tracks.items():
            _check_id(site_id, "occultation.site_tracks.key", _SITE_ID_RE)
            if not isinstance(track, OccultationSiteTrack) or track.site_id != site_id:
                raise EventIndexError("site_id_mismatch", f"Occultation site track key '{site_id}' does not match track.site_id.")
            if not self.footprint.covers_site(site_id):
                raise EventIndexError(
                    "footprint_site_mismatch",
                    f"Occultation site track '{site_id}' is not declared in footprint.covered_site_ids.",
                )
            clean_sites[site_id] = track
        object.__setattr__(self, "site_tracks", clean_sites)

    @property
    def site_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self.site_tracks.keys()))


# ---------------------------------------------------------------------------
# Class 3: Illuminated satellite passes (CelesTrak / TLE / OMM)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class IlluminationInterval:
    """Single illuminated interval clipped to above-horizon pass and Earth shadow."""

    start_utc: str
    end_utc: str
    precision_seconds: float = 0.01
    start_altitude_deg: float | None = None
    end_altitude_deg: float | None = None
    start_azimuth_deg: float | None = None
    end_azimuth_deg: float | None = None
    illuminated: bool = True
    clipped_start_by: str | None = None
    clipped_end_by: str | None = None

    def __post_init__(self) -> None:
        s_utc, s_dt, _ = _preserve_utc_string(self.start_utc, "illumination.start_utc")
        e_utc, e_dt, _ = _preserve_utc_string(self.end_utc, "illumination.end_utc")
        if s_dt > e_dt:
            raise EventIndexError("invalid_interval", "IlluminationInterval start_utc must be <= end_utc.")
        object.__setattr__(self, "start_utc", s_utc)
        object.__setattr__(self, "end_utc", e_utc)
        _check_positive_finite(self.precision_seconds, "illumination.precision_seconds")
        object.__setattr__(self, "start_altitude_deg", _check_finite_range(self.start_altitude_deg, -90.0, 90.0, "start_altitude_deg"))
        object.__setattr__(self, "end_altitude_deg", _check_finite_range(self.end_altitude_deg, -90.0, 90.0, "end_altitude_deg"))
        if self.start_azimuth_deg is not None:
            az = _check_finite_range(self.start_azimuth_deg, 0.0, 360.0, "start_azimuth_deg")
            assert az is not None
            object.__setattr__(self, "start_azimuth_deg", az % 360.0)
        if self.end_azimuth_deg is not None:
            az = _check_finite_range(self.end_azimuth_deg, 0.0, 360.0, "end_azimuth_deg")
            assert az is not None
            object.__setattr__(self, "end_azimuth_deg", az % 360.0)
        if type(self.illuminated) is not bool:
            raise EventIndexError("invalid_boolean", "illumination.illuminated must be bool.")

    def to_dict(self) -> dict[str, Any]:
        s_verb, s_dt, s_dig = _preserve_utc_string(self.start_utc, "illumination.start_utc")
        e_verb, e_dt, e_dig = _preserve_utc_string(self.end_utc, "illumination.end_utc")
        start_local = _display_with_precision(s_verb, s_dt, s_dig)
        end_local = _display_with_precision(e_verb, e_dt, e_dig)
        return {
            "start_utc": s_verb,
            "end_utc": e_verb,
            "start_local": start_local,
            "end_local": end_local,
            "crosses_local_midnight": start_local["local_date"] != end_local["local_date"],
            "duration_seconds": round((e_dt - s_dt).total_seconds(), 6),
            "precision_seconds": self.precision_seconds,
            "illuminated": self.illuminated,
            "start_altitude_deg": round(self.start_altitude_deg, 3) if self.start_altitude_deg is not None else None,
            "end_altitude_deg": round(self.end_altitude_deg, 3) if self.end_altitude_deg is not None else None,
            "start_azimuth_deg": round(self.start_azimuth_deg, 3) if self.start_azimuth_deg is not None else None,
            "end_azimuth_deg": round(self.end_azimuth_deg, 3) if self.end_azimuth_deg is not None else None,
            "compass_start": _compass_label(self.start_azimuth_deg) if self.start_azimuth_deg is not None else None,
            "compass_end": _compass_label(self.end_azimuth_deg) if self.end_azimuth_deg is not None else None,
            "clipped_start_by": self.clipped_start_by,
            "clipped_end_by": self.clipped_end_by,
        }


@dataclass(frozen=True)
class PassSampleRow:
    """Single dated satellite pass sample with sunlight clearance (>0 sunlit, <0 shadow)."""

    valid_utc: str
    altitude_deg: float
    sunlight_clearance_deg: float
    azimuth_deg: float | None = None
    range_km: float | None = None
    apparent_magnitude: float | None = None

    def __post_init__(self) -> None:
        verbatim, _dt, _dig = _preserve_utc_string(self.valid_utc, "pass_sample.valid_utc")
        object.__setattr__(self, "valid_utc", verbatim)
        _check_finite_range(self.altitude_deg, -90.0, 90.0, "pass_sample.altitude_deg")
        _check_finite_range(self.sunlight_clearance_deg, -180.0, 180.0, "pass_sample.sunlight_clearance_deg")
        if self.azimuth_deg is not None:
            az = _check_finite_range(self.azimuth_deg, 0.0, 360.0, "pass_sample.azimuth_deg")
            assert az is not None
            object.__setattr__(self, "azimuth_deg", az % 360.0)
        object.__setattr__(self, "range_km", _check_positive_finite(self.range_km, "pass_sample.range_km"))
        object.__setattr__(self, "apparent_magnitude", _check_finite_optional(self.apparent_magnitude, "pass_sample.apparent_magnitude"))


def _linear_crossing_intervals(
    points: Sequence[tuple[datetime, float, float, float | None]],
) -> list[tuple[datetime, datetime, float, float, float | None, float | None]]:
    """Return intervals where value > 0, linearly interpolating exact zero crossings.

    Each input row is `(dt, value, altitude_deg, azimuth_deg)`.
    """
    intervals: list[tuple[datetime, datetime, float, float, float | None, float | None]] = []
    if len(points) < 2:
        return intervals

    open_start: tuple[datetime, float, float | None] | None = None
    for idx in range(len(points) - 1):
        dt0, v0, alt0, az0 = points[idx]
        dt1, v1, alt1, az1 = points[idx + 1]
        span_s = (dt1 - dt0).total_seconds()
        if span_s <= 0:
            continue
        if v0 <= 0.0 and v1 <= 0.0:
            continue
        if v0 > 0.0 and v1 > 0.0:
            if open_start is None:
                open_start = (dt0, alt0, az0)
        elif v0 <= 0.0 and v1 > 0.0:
            frac = (-v0) / (v1 - v0)
            cross_dt = dt0 + timedelta(seconds=span_s * frac)
            cross_alt = alt0 + frac * (alt1 - alt0)
            cross_az = _interpolate_azimuth(az0, az1, frac) if (az0 is not None and az1 is not None) else None
            open_start = (cross_dt, cross_alt, cross_az)
        else:
            # v0 > 0 and v1 <= 0
            frac = v0 / (v0 - v1)
            cross_dt = dt0 + timedelta(seconds=span_s * frac)
            cross_alt = alt0 + frac * (alt1 - alt0)
            cross_az = _interpolate_azimuth(az0, az1, frac) if (az0 is not None and az1 is not None) else None
            if open_start is None:
                open_start = (dt0, alt0, az0)
            s_dt, s_alt, s_az = open_start
            if cross_dt > s_dt:
                intervals.append((s_dt, cross_dt, s_alt, cross_alt, s_az, cross_az))
            open_start = None

    if open_start is not None:
        s_dt, s_alt, s_az = open_start
        last_dt, _last_v, last_alt, last_az = points[-1]
        if last_dt > s_dt:
            intervals.append((s_dt, last_dt, s_alt, last_alt, s_az, last_az))
    return intervals


def _sample_state_at(
    samples: Sequence[tuple[datetime, PassSampleRow]],
    target_dt: datetime,
) -> tuple[float, float | None]:
    """Linearly interpolate `(altitude_deg, azimuth_deg)` at `target_dt`."""
    if target_dt <= samples[0][0]:
        return samples[0][1].altitude_deg, samples[0][1].azimuth_deg
    if target_dt >= samples[-1][0]:
        return samples[-1][1].altitude_deg, samples[-1][1].azimuth_deg
    for (dt0, r0), (dt1, r1) in zip(samples, samples[1:]):
        if dt0 <= target_dt <= dt1:
            span_s = (dt1 - dt0).total_seconds()
            frac = (target_dt - dt0).total_seconds() / span_s if span_s > 0 else 0.0
            alt = r0.altitude_deg + frac * (r1.altitude_deg - r0.altitude_deg)
            az = (
                _interpolate_azimuth(r0.azimuth_deg, r1.azimuth_deg, frac)
                if (r0.azimuth_deg is not None and r1.azimuth_deg is not None)
                else None
            )
            return alt, az
    return samples[-1][1].altitude_deg, samples[-1][1].azimuth_deg


def _derive_pass_geometry(
    samples: Sequence[PassSampleRow],
    precision_seconds: float,
) -> dict[str, Any]:
    """Compute subsecond rise/culmination/set, shadow entry/exit, and illumination intervals."""
    ordered = sorted(
        ((_parse_rfc3339(s.valid_utc, "pass_sample.valid_utc"), s) for s in samples),
        key=lambda pair: pair[0],
    )
    if len(ordered) < 2:
        return {
            "rise_utc": None,
            "culmination_utc": None,
            "culmination_altitude_deg": None,
            "set_utc": None,
            "shadow_entry_utc": None,
            "shadow_exit_utc": None,
            "illumination_intervals": (),
            "illumination_status": "unknown",
        }

    alt_pts = [(dt, r.altitude_deg, r.altitude_deg, r.azimuth_deg) for dt, r in ordered]
    sun_pts = [(dt, r.sunlight_clearance_deg, r.altitude_deg, r.azimuth_deg) for dt, r in ordered]

    above_intervals = _linear_crossing_intervals(alt_pts)
    if not above_intervals:
        return {
            "rise_utc": None,
            "culmination_utc": None,
            "culmination_altitude_deg": None,
            "set_utc": None,
            "shadow_entry_utc": None,
            "shadow_exit_utc": None,
            "illumination_intervals": (),
            "illumination_status": "below_horizon",
        }

    # Select highest-elevation above-horizon segment.
    best_seg = above_intervals[0]
    rise_dt, set_dt = best_seg[0], best_seg[1]
    peak_dt, peak_row = max(ordered, key=lambda pair: pair[1].altitude_deg)

    # Track shadow entry (sunlight > 0 -> <= 0) and exit (sunlight <= 0 -> > 0) within pass.
    sunlit_intervals = _linear_crossing_intervals(sun_pts)
    shadow_entry_dt: datetime | None = None
    shadow_exit_dt: datetime | None = None
    for (dt0, r0), (dt1, r1) in zip(ordered, ordered[1:]):
        span_s = (dt1 - dt0).total_seconds()
        if span_s <= 0:
            continue
        c0, c1 = r0.sunlight_clearance_deg, r1.sunlight_clearance_deg
        if c0 > 0.0 and c1 <= 0.0:
            frac = c0 / (c0 - c1)
            cross_dt = dt0 + timedelta(seconds=span_s * frac)
            if rise_dt <= cross_dt <= set_dt and shadow_entry_dt is None:
                shadow_entry_dt = cross_dt
        elif c0 <= 0.0 and c1 > 0.0:
            frac = (-c0) / (c1 - c0)
            cross_dt = dt0 + timedelta(seconds=span_s * frac)
            if rise_dt <= cross_dt <= set_dt and shadow_exit_dt is None:
                shadow_exit_dt = cross_dt

    clipped: list[IlluminationInterval] = []
    for s_dt, e_dt, _sa, _ea, _saz, _eaz in sunlit_intervals:
        cs = max(rise_dt, s_dt)
        ce = min(set_dt, e_dt)
        if ce <= cs:
            continue
        s_alt, s_az = _sample_state_at(ordered, cs)
        e_alt, e_az = _sample_state_at(ordered, ce)
        clipped_start_by = "rise" if cs == rise_dt and s_dt <= rise_dt else "shadow_exit"
        clipped_end_by = "set" if ce == set_dt and e_dt >= set_dt else "shadow_entry"
        clipped.append(
            IlluminationInterval(
                start_utc=_format_utc_precision(cs, precision_seconds),
                end_utc=_format_utc_precision(ce, precision_seconds),
                precision_seconds=precision_seconds,
                start_altitude_deg=s_alt,
                end_altitude_deg=e_alt,
                start_azimuth_deg=s_az,
                end_azimuth_deg=e_az,
                illuminated=True,
                clipped_start_by=clipped_start_by,
                clipped_end_by=clipped_end_by,
            )
        )

    illum_status = "illuminated" if clipped else "dark_pass"
    return {
        "rise_utc": _format_utc_precision(rise_dt, precision_seconds),
        "culmination_utc": _format_utc_precision(peak_dt, precision_seconds),
        "culmination_altitude_deg": round(peak_row.altitude_deg, 3),
        "set_utc": _format_utc_precision(set_dt, precision_seconds),
        "shadow_entry_utc": _format_utc_precision(shadow_entry_dt, precision_seconds) if shadow_entry_dt else None,
        "shadow_exit_utc": _format_utc_precision(shadow_exit_dt, precision_seconds) if shadow_exit_dt else None,
        "illumination_intervals": tuple(clipped),
        "illumination_status": illum_status,
    }


@dataclass(frozen=True)
class SatellitePassSiteTrack:
    """Site-specific satellite pass geometry, shadow crossings, and illumination intervals."""

    site_id: str
    samples: tuple[PassSampleRow, ...] = ()
    rise_utc: str | None = None
    culmination_utc: str | None = None
    culmination_altitude_deg: float | None = None
    set_utc: str | None = None
    shadow_entry_utc: str | None = None
    shadow_exit_utc: str | None = None
    illumination_intervals: tuple[IlluminationInterval, ...] = ()
    illumination_status: str | None = None
    precision_seconds: float = 0.01
    missing_reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_id(self.site_id, "satellite_pass_site.site_id", _SITE_ID_RE)
        _check_positive_finite(self.precision_seconds, "satellite_pass_site.precision_seconds")
        object.__setattr__(self, "samples", tuple(self.samples))
        object.__setattr__(self, "rise_utc", _norm_nullable_utc(self.rise_utc, "pass.rise_utc"))
        object.__setattr__(self, "culmination_utc", _norm_nullable_utc(self.culmination_utc, "pass.culmination_utc"))
        object.__setattr__(
            self,
            "culmination_altitude_deg",
            _check_finite_range(self.culmination_altitude_deg, -90.0, 90.0, "pass.culmination_altitude_deg"),
        )
        object.__setattr__(self, "set_utc", _norm_nullable_utc(self.set_utc, "pass.set_utc"))
        object.__setattr__(self, "shadow_entry_utc", _norm_nullable_utc(self.shadow_entry_utc, "pass.shadow_entry_utc"))
        object.__setattr__(self, "shadow_exit_utc", _norm_nullable_utc(self.shadow_exit_utc, "pass.shadow_exit_utc"))
        object.__setattr__(self, "illumination_intervals", tuple(self.illumination_intervals))

        if self.samples and not (
            self.rise_utc
            or self.set_utc
            or self.illumination_intervals
            or self.illumination_status is not None
        ):
            derived = _derive_pass_geometry(self.samples, self.precision_seconds)
            object.__setattr__(self, "rise_utc", derived["rise_utc"])
            object.__setattr__(self, "culmination_utc", derived["culmination_utc"])
            object.__setattr__(self, "culmination_altitude_deg", derived["culmination_altitude_deg"])
            object.__setattr__(self, "set_utc", derived["set_utc"])
            object.__setattr__(self, "shadow_entry_utc", derived["shadow_entry_utc"])
            object.__setattr__(self, "shadow_exit_utc", derived["shadow_exit_utc"])
            object.__setattr__(self, "illumination_intervals", derived["illumination_intervals"])
            object.__setattr__(self, "illumination_status", derived["illumination_status"])
        elif self.illumination_status is None:
            if self.illumination_intervals:
                object.__setattr__(self, "illumination_status", "illuminated")
            elif self.samples:
                object.__setattr__(self, "illumination_status", "dark_pass")
            else:
                object.__setattr__(self, "illumination_status", "unknown")

    def to_sky_points(self) -> tuple[SkyPoint, ...]:
        pts: list[SkyPoint] = []
        for row in self.samples:
            if row.azimuth_deg is not None:
                pts.append(SkyPoint(row.valid_utc, row.azimuth_deg, row.altitude_deg))
        return tuple(pts)


@dataclass(frozen=True)
class SatellitePassRecord:
    """Normalized illuminated satellite pass prediction (category='satellite_pass')."""

    event_id: str
    object_name: str
    norad_cat_id: int | str
    title: str
    valid_start_utc: str
    valid_end_utc: str
    provenance: TransientProvenance
    footprint: FootprintCoverage
    uncertainty: UncertaintySpec
    site_tracks: Mapping[str, SatellitePassSiteTrack] = field(default_factory=dict)
    object_id: str | None = None
    element_representation: str = "OMM_JSON"
    element_set_no: int | None = None
    pass_cadence_seconds: float | None = None
    precision_seconds: float = 0.01
    summary: str = ""
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    tags: tuple[str, ...] = ()

    category: str = field(default="satellite_pass", init=False)

    def __post_init__(self) -> None:
        _check_id(self.event_id, "satellite_pass.event_id")
        if type(self.object_name) is not str or not self.object_name.strip():
            raise EventIndexError("invalid_object_name", "satellite_pass.object_name must be non-empty.")
        _check_enum(self.element_representation, ELEMENT_REPRESENTATIONS, "satellite_pass.element_representation")
        # Preserve full NORAD_CAT_ID (6+ digits allowed); reject legacy TLE truncation!
        if isinstance(self.norad_cat_id, bool):
            raise EventIndexError("invalid_norad_id", "norad_cat_id must be a positive integer or digit string.")
        if isinstance(self.norad_cat_id, int):
            cat_int = self.norad_cat_id
        elif isinstance(self.norad_cat_id, str) and self.norad_cat_id.isdigit():
            cat_int = int(self.norad_cat_id)
        else:
            raise EventIndexError("invalid_norad_id", "norad_cat_id must be a positive integer or digit string.")
        if cat_int <= 0:
            raise EventIndexError("invalid_norad_id", "norad_cat_id must be > 0.")
        if self.element_representation == "TLE" and cat_int > _MAX_LEGACY_TLE_CAT_ID:
            raise EventIndexError(
                "legacy_tle_id_overflow",
                f"Legacy TLE format cannot safely represent NORAD_CAT_ID {cat_int} (> {_MAX_LEGACY_TLE_CAT_ID}).",
            )
        object.__setattr__(self, "norad_cat_id", str(cat_int))
        if self.element_set_no is not None:
            if type(self.element_set_no) is not int or self.element_set_no < 0:
                raise EventIndexError("invalid_element_set_no", "element_set_no must be a non-negative integer.")
        if type(self.title) is not str or not self.title.strip():
            raise EventIndexError("invalid_title", "satellite_pass.title must be non-empty.")
        _check_no_raw_coord_text(self.title, "satellite_pass.title")
        if self.summary:
            _check_no_raw_coord_text(self.summary, "satellite_pass.summary")
        s_utc, s_dt, _ = _preserve_utc_string(self.valid_start_utc, "satellite_pass.valid_start_utc")
        e_utc, e_dt, _ = _preserve_utc_string(self.valid_end_utc, "satellite_pass.valid_end_utc")
        if s_dt > e_dt:
            raise EventIndexError("invalid_interval", "satellite_pass valid_start_utc must be <= valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", s_utc)
        object.__setattr__(self, "valid_end_utc", e_utc)
        if not isinstance(self.provenance, TransientProvenance):
            raise EventIndexError("invalid_provenance", "satellite_pass.provenance must be TransientProvenance.")
        if not isinstance(self.footprint, FootprintCoverage):
            raise EventIndexError("invalid_footprint", "satellite_pass.footprint must be FootprintCoverage.")
        if not isinstance(self.uncertainty, UncertaintySpec):
            raise EventIndexError("invalid_uncertainty", "satellite_pass.uncertainty must be UncertaintySpec.")
        _check_positive_finite(self.pass_cadence_seconds, "satellite_pass.pass_cadence_seconds")
        _check_positive_finite(self.precision_seconds, "satellite_pass.precision_seconds")
        for pk in self.plan_kinds:
            _check_enum(pk, PLAN_KINDS, "satellite_pass.plan_kinds[]")
        clean_sites: dict[str, SatellitePassSiteTrack] = {}
        for site_id, track in self.site_tracks.items():
            _check_id(site_id, "satellite_pass.site_tracks.key", _SITE_ID_RE)
            if not isinstance(track, SatellitePassSiteTrack) or track.site_id != site_id:
                raise EventIndexError("site_id_mismatch", f"Pass site track key '{site_id}' does not match track.site_id.")
            if not self.footprint.covers_site(site_id):
                raise EventIndexError(
                    "footprint_site_mismatch",
                    f"Pass site track '{site_id}' is not declared in footprint.covered_site_ids.",
                )
            clean_sites[site_id] = track
        object.__setattr__(self, "site_tracks", clean_sites)

    @property
    def site_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self.site_tracks.keys()))


TransientRecord = CometRecord | OccultationRecord | SatellitePassRecord


# ---------------------------------------------------------------------------
# Site serialization helpers (strict site isolation + suppression on expiry)
# ---------------------------------------------------------------------------

def _missing_site_payload(site_id: str, category: str, evidence_kind: str, *, reasons: list[str] | None = None) -> dict[str, Any]:
    return {
        "site_id": site_id,
        "category": category,
        "status": "unknown",
        "in_footprint": None,
        "missing_reasons": list(reasons or ["missing_site_track"]),
        "contacts": {} if category == "occultation" else None,
        "duration_seconds": None,
        "rise_utc": None,
        "culmination_utc": None,
        "culmination_altitude_deg": None,
        "set_utc": None,
        "shadow_entry_utc": None,
        "shadow_exit_utc": None,
        "illumination_intervals": [],
        "illumination_status": "unknown" if category == "satellite_pass" else None,
        "track_point_count": 0,
        "predictions_suppressed": False,
        "evidence_kind": evidence_kind,
        "silent_fallback_permitted": False,
    }


def _suppressed_site_payload(
    site_id: str,
    category: str,
    status: str,
    reasons: list[str],
    evidence_kind: str,
) -> dict[str, Any]:
    return {
        "site_id": site_id,
        "category": category,
        "status": status,
        "in_footprint": None,
        "missing_reasons": list(reasons),
        "contacts": {} if category == "occultation" else None,
        "duration_seconds": None,
        "rise_utc": None,
        "culmination_utc": None,
        "culmination_altitude_deg": None,
        "set_utc": None,
        "shadow_entry_utc": None,
        "shadow_exit_utc": None,
        "illumination_intervals": [],
        "illumination_status": "suppressed" if category == "satellite_pass" else None,
        "track_point_count": 0,
        "predictions_suppressed": True,
        "evidence_kind": evidence_kind,
        "silent_fallback_permitted": False,
    }


def _serialize_comet_site(record: CometRecord, site_id: str) -> dict[str, Any]:
    track = record.site_tracks.get(site_id)
    if track is None:
        reasons = ["missing_site_track"]
        if not record.footprint.covers_site(site_id):
            reasons.append("outside_declared_footprint")
        return _missing_site_payload(site_id, "comet", record.provenance.evidence_kind, reasons=reasons)
    return {
        "site_id": site_id,
        "category": "comet",
        "status": "available" if track else "unknown",
        "in_footprint": record.footprint.covers_site(site_id),
        "missing_reasons": [] if track else ["empty_site_track"],
        "track_point_count": len(track),
        "motion_deg_per_hour": record.motion_deg_per_hour,
        "motion_pa_deg": record.motion_pa_deg,
        "solar_elongation_deg": record.solar_elongation_deg,
        "coma_diameter_arcmin": record.coma_diameter_arcmin,
        "tail_length_deg": record.tail_length_deg,
        "tail_pa_deg": record.tail_pa_deg,
        "total_magnitude": record.total_magnitude,
        "predictions_suppressed": False,
        "evidence_kind": record.provenance.evidence_kind,
        "silent_fallback_permitted": False,
    }


def _serialize_occultation_site(record: OccultationRecord, site_id: str) -> dict[str, Any]:
    track = record.site_tracks.get(site_id)
    if track is None:
        reasons = ["missing_site_track"]
        if not record.footprint.covers_site(site_id):
            reasons.append("outside_declared_footprint")
        return _missing_site_payload(site_id, "occultation", record.provenance.evidence_kind, reasons=reasons)
    if track.in_path is None:
        status = "unknown"
    elif track.in_path is False:
        status = "outside_modeled_shadow"
    elif track.grazing:
        status = "grazing_unresolved"
    elif "D" in track.contacts and "R" in track.contacts:
        status = "resolved"
    elif track.contacts:
        status = "partial"
    else:
        status = "unknown"
    return {
        "site_id": site_id,
        "category": "occultation",
        "status": status,
        "in_footprint": track.in_path,
        "grazing": track.grazing,
        "cross_track_offset_km": track.cross_track_offset_km,
        "along_track_offset_km": track.along_track_offset_km,
        "path_sigma_distance": track.path_sigma_distance,
        "realization_id": track.realization_id,
        "contacts": {code: cp.to_dict() for code, cp in track.contacts.items()},
        "duration_seconds": track.duration_seconds,
        "precision_seconds": record.precision_seconds,
        "track_point_count": len(track.sky_track),
        "missing_reasons": list(track.missing_reasons),
        "predictions_suppressed": False,
        "evidence_kind": record.provenance.evidence_kind,
        "silent_fallback_permitted": False,
    }


def _serialize_pass_site(record: SatellitePassRecord, site_id: str) -> dict[str, Any]:
    track = record.site_tracks.get(site_id)
    if track is None:
        reasons = ["missing_site_track"]
        if not record.footprint.covers_site(site_id):
            reasons.append("outside_declared_footprint")
        return _missing_site_payload(site_id, "satellite_pass", record.provenance.evidence_kind, reasons=reasons)
    return {
        "site_id": site_id,
        "category": "satellite_pass",
        "status": "resolved" if (track.rise_utc or track.illumination_intervals or track.illumination_status == "dark_pass") else "unknown",
        "in_footprint": record.footprint.covers_site(site_id),
        "rise": _instant_payload(track.rise_utc, "rise_utc") if track.rise_utc else None,
        "culmination": _instant_payload(track.culmination_utc, "culmination_utc") if track.culmination_utc else None,
        "set": _instant_payload(track.set_utc, "set_utc") if track.set_utc else None,
        "shadow_entry": _instant_payload(track.shadow_entry_utc, "shadow_entry_utc") if track.shadow_entry_utc else None,
        "shadow_exit": _instant_payload(track.shadow_exit_utc, "shadow_exit_utc") if track.shadow_exit_utc else None,
        "rise_utc": track.rise_utc,
        "culmination_utc": track.culmination_utc,
        "culmination_altitude_deg": track.culmination_altitude_deg,
        "set_utc": track.set_utc,
        "shadow_entry_utc": track.shadow_entry_utc,
        "shadow_exit_utc": track.shadow_exit_utc,
        "illumination_status": track.illumination_status,
        "illumination_intervals": [iv.to_dict() for iv in track.illumination_intervals],
        "precision_seconds": track.precision_seconds,
        "track_point_count": len(track.samples),
        "missing_reasons": list(track.missing_reasons),
        "predictions_suppressed": False,
        "evidence_kind": record.provenance.evidence_kind,
        "silent_fallback_permitted": False,
    }


# ---------------------------------------------------------------------------
# EventAdapter implementation
# ---------------------------------------------------------------------------

class TransientEventsAdapter:
    """`EventAdapter` plugin for comets, occultations, and illuminated satellite passes."""

    categories = TRANSIENT_CATEGORIES

    def __init__(
        self,
        *,
        provider_id: str,
        evidence_kind: str,
        registered_sites: Mapping[str, ObserverSite] | None = None,
    ) -> None:
        self.provider_id = _check_id(provider_id, "adapter.provider_id")
        self.evidence_kind = _check_enum(evidence_kind, EVIDENCE_KINDS, "adapter.evidence_kind")
        self.registered_sites: dict[str, ObserverSite] = dict(registered_sites or PUBLIC_SITES)
        self._records: list[TransientRecord] = []
        self._coverage: list[CoverageSpan] = []

    def add_record(self, record: TransientRecord) -> None:
        if not isinstance(record, (CometRecord, OccultationRecord, SatellitePassRecord)):
            raise EventIndexError(
                "invalid_record",
                "Record must be CometRecord, OccultationRecord, or SatellitePassRecord.",
            )
        if record.provenance.evidence_kind != self.evidence_kind:
            raise EventIndexError(
                "evidence_kind_mismatch",
                f"Record evidence_kind '{record.provenance.evidence_kind}' does not match "
                f"adapter evidence_kind '{self.evidence_kind}'.",
            )
        self._records.append(record)

    def add_coverage(self, span: CoverageSpan) -> None:
        if span.evidence_kind != self.evidence_kind:
            raise EventIndexError(
                "evidence_kind_mismatch",
                f"CoverageSpan evidence_kind '{span.evidence_kind}' does not match "
                f"adapter evidence_kind '{self.evidence_kind}'.",
            )
        self._coverage.append(span)

    def coverage(self) -> Sequence[CoverageSpan]:
        return list(self._coverage)

    def _build_edition(
        self,
        record: TransientRecord,
        site_ids: tuple[str, ...],
        as_of_dt: datetime,
    ) -> EventEdition:
        prov = record.provenance
        orbital_status, reasons, effective_expires = _evaluate_orbital_status(
            prov,
            record.category,
            record.valid_start_utc,
            record.valid_end_utc,
            as_of_dt,
        )
        suppressed = orbital_status != "current"

        sky_tracks: dict[str, tuple[SkyPoint, ...]] = {}
        sites_meta: dict[str, Any] = {}
        active_prediction_count = 0

        for site_id in site_ids:
            if suppressed:
                sites_meta[site_id] = _suppressed_site_payload(
                    site_id, record.category, orbital_status, reasons, prov.evidence_kind
                )
                continue
            if isinstance(record, CometRecord):
                site_payload = _serialize_comet_site(record, site_id)
                if site_id in record.site_tracks:
                    sky_tracks[site_id] = record.site_tracks[site_id]
                    active_prediction_count += len(record.site_tracks[site_id])
            elif isinstance(record, OccultationRecord):
                site_payload = _serialize_occultation_site(record, site_id)
                track = record.site_tracks.get(site_id)
                if track is not None:
                    if track.sky_track:
                        sky_tracks[site_id] = track.sky_track
                    active_prediction_count += len(track.contacts)
            else:
                site_payload = _serialize_pass_site(record, site_id)
                track = record.site_tracks.get(site_id)
                if track is not None:
                    pts = track.to_sky_points()
                    if pts:
                        sky_tracks[site_id] = pts
                    if track.rise_utc or track.illumination_intervals:
                        active_prediction_count += max(1, len(track.illumination_intervals))
            sites_meta[site_id] = site_payload

        suppressed_reason: str | None = None
        if orbital_status == "expired":
            suppressed_reason = "orbital_elements_expired"
        elif orbital_status == "stale":
            suppressed_reason = reasons[0] if reasons else "stale_orbital_elements"
        elif orbital_status == "unavailable":
            suppressed_reason = "evidence_unknown"

        metadata: dict[str, Any] = {
            "adapter_version": ADAPTER_VERSION,
            "category": record.category,
            "orbital_epoch_utc": prov.orbital_epoch_utc,
            "orbital_expires_utc": prov.orbital_expires_utc(record.category),
            "max_orbital_age_seconds": prov.effective_max_age_seconds(record.category),
            "orbital_status": orbital_status,
            "orbital_reasons": reasons,
            "predictions_suppressed": suppressed,
            "suppressed_reason": suppressed_reason,
            "predicted_count": 0 if suppressed else active_prediction_count,
            "source_expires_utc": prov.expires_utc,
            "native_time_scale": prov.native_time_scale,
            "native_epoch_text": prov.native_epoch_text,
            "frame": prov.frame,
            "footprint": record.footprint.to_dict(),
            "uncertainty": record.uncertainty.to_dict(),
            "sites": sites_meta,
            "display_timezone": DISPLAY_TIMEZONE,
            "silent_fallback_permitted": False,
            "probability_claim_status": "none",
        }

        if isinstance(record, CometRecord):
            target_id = record.designation
            metadata.update(
                {
                    "designation": record.designation,
                    "observation_arc_days": record.observation_arc_days,
                    "orbital_elements": deepcopy(dict(record.orbital_elements)),
                    "motion_deg_per_hour": record.motion_deg_per_hour,
                    "motion_pa_deg": record.motion_pa_deg,
                    "solar_elongation_deg": record.solar_elongation_deg,
                    "coma_diameter_arcmin": record.coma_diameter_arcmin,
                    "tail_length_deg": record.tail_length_deg,
                    "tail_pa_deg": record.tail_pa_deg,
                    "total_magnitude": record.total_magnitude,
                }
            )
        elif isinstance(record, OccultationRecord):
            target_id = f"{record.target_body} / {record.target_star}"
            metadata.update(
                {
                    "target_body": record.target_body,
                    "target_star": record.target_star,
                    "magnitude_drop": record.magnitude_drop,
                    "star_magnitude": record.star_magnitude,
                    "max_duration_seconds": record.max_duration_seconds,
                    "precision_seconds": record.precision_seconds,
                    "observation_reports_excluded": True,
                }
            )
        else:
            target_id = f"NORAD-{record.norad_cat_id}"
            metadata.update(
                {
                    "object_name": record.object_name,
                    "norad_cat_id": record.norad_cat_id,
                    "object_id": record.object_id,
                    "element_representation": record.element_representation,
                    "element_set_no": record.element_set_no,
                    "pass_cadence_seconds": record.pass_cadence_seconds,
                    "precision_seconds": record.precision_seconds,
                }
            )

        return EventEdition(
            event_id=record.event_id,
            title=record.title,
            summary=record.summary,
            category=record.category,
            provider_id=prov.provider_id,
            provider_edition=prov.provider_edition,
            revision=prov.revision,
            revision_seq=prov.revision_seq,
            release_utc=prov.release_utc,
            received_utc=prov.received_utc,
            valid_start_utc=record.valid_start_utc,
            valid_end_utc=record.valid_end_utc,
            expires_utc=effective_expires,
            evidence_kind=prov.evidence_kind,
            target_id=target_id,
            tags=tuple(dict.fromkeys((record.category, *record.tags))),
            # Explicit site list: NEVER empty (empty would imply global validity in EventIndex!)
            site_ids=record.footprint.covered_site_ids,
            source_date=prov.source_date,
            content_sha256=prov.content_sha256,
            attribution=prov.attribution,
            attribution_note=prov.attribution_note,
            sky_tracks=sky_tracks,
            plan_kinds=record.plan_kinds,
            metadata=metadata,
        )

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
        as_of_dt = _parse_rfc3339(as_of_utc, "as_of_utc")
        req_start = _parse_rfc3339(start_utc, "start_utc")
        req_end = _parse_rfc3339(end_utc, "end_utc")
        out: list[EventEdition] = []
        for record in self._records:
            if plan_kind not in record.plan_kinds:
                continue
            r_start = _parse_rfc3339(record.valid_start_utc, "record.valid_start_utc")
            r_end = _parse_rfc3339(record.valid_end_utc, "record.valid_end_utc")
            if r_start > req_end or r_end < req_start:
                continue
            out.append(self._build_edition(record, site_ids, as_of_dt))
        return out

    def resolve_site(
        self,
        event_id: str,
        site_id: str,
        *,
        decision_cutoff_utc: str,
        as_of_utc: str | None = None,
    ) -> dict[str, Any]:
        """Resolve a single site's normalized status directly with ADR 0001 cutoff enforcement."""
        cutoff_dt = _parse_rfc3339(decision_cutoff_utc, "decision_cutoff_utc")
        as_of_str = as_of_utc if as_of_utc is not None else decision_cutoff_utc
        as_of_dt = _parse_rfc3339(as_of_str, "as_of_utc")

        matching = [r for r in self._records if r.event_id == event_id]
        if not matching:
            return {
                "event_id": event_id,
                "site_id": site_id,
                "status": "unavailable",
                "reason": "event_not_found",
                "predictions_suppressed": False,
                "evidence_kind": "unknown",
                "silent_fallback_permitted": False,
                "probability_claim_status": "none",
            }

        eligible: list[TransientRecord] = []
        excluded: list[dict[str, Any]] = []
        for rec in matching:
            prov = rec.provenance
            if prov.received_utc is None:
                excluded.append({"revision": prov.revision, "reason": "missing_receipt"})
                continue
            rec_dt = _parse_rfc3339(prov.received_utc, "received_utc")
            if rec_dt > cutoff_dt:
                excluded.append({"revision": prov.revision, "reason": "receipt_after_cutoff"})
                continue
            if prov.release_utc is not None:
                rel_dt = _parse_rfc3339(prov.release_utc, "release_utc")
                if rel_dt > cutoff_dt:
                    excluded.append({"revision": prov.revision, "reason": "release_after_cutoff"})
                    continue
                if rel_dt > rec_dt:
                    excluded.append({"revision": prov.revision, "reason": "clock_conflict"})
                    continue
            eligible.append(rec)

        if not eligible:
            return {
                "event_id": event_id,
                "site_id": site_id,
                "status": "unavailable",
                "reason": "no_eligible_edition_by_cutoff",
                "excluded_editions": excluded,
                "predictions_suppressed": True,
                "evidence_kind": "unknown",
                "silent_fallback_permitted": False,
                "probability_claim_status": "none",
            }

        winner = max(eligible, key=lambda r: r.provenance.tie_break_key())
        edition = self._build_edition(winner, (site_id,), as_of_dt)
        site_data = edition.metadata["sites"][site_id]
        return {
            **site_data,
            "event_id": winner.event_id,
            "revision": winner.provenance.revision,
            "provider_id": winner.provenance.provider_id,
            "provider_edition": winner.provenance.provider_edition,
            "orbital_epoch_utc": winner.provenance.orbital_epoch_utc,
            "orbital_status": edition.metadata["orbital_status"],
            "orbital_reasons": edition.metadata["orbital_reasons"],
            "suppressed_reason": edition.metadata["suppressed_reason"],
            "uncertainty": edition.metadata["uncertainty"],
            "footprint": edition.metadata["footprint"],
            "excluded_editions": excluded,
            "probability_claim_status": "none",
        }


def register_transient_events_adapter(
    index: EventIndex,
    adapter: TransientEventsAdapter,
) -> EventIndex:
    """Register a `TransientEventsAdapter` without modifying `event_index.py`."""
    index.register_adapter(adapter)
    return index


# ---------------------------------------------------------------------------
# Bridges from merged M5 brief_events.py (#712) and object_geometry.py (#711)
# ---------------------------------------------------------------------------

def occultation_record_from_brief_events(
    *,
    event_id: str,
    target_body: str,
    target_star: str,
    title: str,
    specs: tuple[EventSpec, EventSpec],
    prediction: ShadowPrediction | None,
    displacement: ShadowDisplacement,
    now: datetime,
    max_timing_error_seconds: float,
    provenance: TransientProvenance,
    cross_track_sigma_km: float | None = None,
    along_track_sigma_km: float | None = None,
    precision_seconds: float = 0.001,
    magnitude_drop: float | None = None,
    star_magnitude: float | None = None,
    summary: str = "",
) -> OccultationRecord:
    """Normalize an M5 `brief_events.occultation()` resolution into an `OccultationRecord`.

    Preserves the shared displacement realization ID and cross-site error
    structure per V4 #682. Unresolved/outside-shadow sites carry no D/R contacts.
    """
    resolved = resolve_brief_occultation(
        specs, prediction, displacement, now, max_timing_error_seconds=max_timing_error_seconds
    )
    valid_start_utc = specs[0].start_utc
    valid_end_utc = specs[0].end_utc
    timing_sigma = (
        prediction.timing_uncertainty_seconds if prediction is not None else None
    )
    site_tracks: dict[str, OccultationSiteTrack] = {}
    covered_sites: list[str] = []

    if prediction is not None and resolved.get("sites"):
        offset_by_site = {row.site.id: row for row in prediction.sites}
        for spec in specs:
            sid = spec.site.id
            covered_sites.append(sid)
            sres = resolved["sites"].get(sid) or {}
            row = offset_by_site.get(sid)
            cross_off = (row.cross_track_km - displacement.cross_track_km) if row is not None else None
            along_off = (row.along_track_km - displacement.along_track_km) if row is not None else None
            sigma_dist = (
                abs(cross_off) / cross_track_sigma_km
                if (cross_off is not None and cross_track_sigma_km and cross_track_sigma_km > 0)
                else None
            )
            status = sres.get("status")
            if status == "resolved" and sres.get("contacts"):
                d_utc = _format_utc_precision(_parse_rfc3339(sres["contacts"]["ingress_utc"], "ingress_utc"), precision_seconds)
                r_utc = _format_utc_precision(_parse_rfc3339(sres["contacts"]["egress_utc"], "egress_utc"), precision_seconds)
                contacts = {
                    "D": OccultationContact("D", d_utc, precision_seconds=precision_seconds, uncertainty_seconds=timing_sigma, raw_source_time=sres["contacts"]["ingress_utc"]),
                    "R": OccultationContact("R", r_utc, precision_seconds=precision_seconds, uncertainty_seconds=timing_sigma, raw_source_time=sres["contacts"]["egress_utc"]),
                }
                site_tracks[sid] = OccultationSiteTrack(
                    site_id=sid,
                    in_path=True,
                    contacts=contacts,
                    duration_seconds=sres["interval"]["duration_seconds"],
                    cross_track_offset_km=cross_off,
                    along_track_offset_km=along_off,
                    path_sigma_distance=sigma_dist,
                    realization_id=displacement.realization_id,
                )
            elif status == "outside-modeled-shadow":
                site_tracks[sid] = OccultationSiteTrack(
                    site_id=sid,
                    in_path=False,
                    contacts={},
                    cross_track_offset_km=cross_off,
                    along_track_offset_km=along_off,
                    path_sigma_distance=sigma_dist,
                    missing_reasons=("outside_modeled_shadow",),
                    realization_id=displacement.realization_id,
                )
            else:
                reason = sres.get("reason") or "unresolved"
                site_tracks[sid] = OccultationSiteTrack(
                    site_id=sid,
                    in_path=None,
                    contacts={},
                    cross_track_offset_km=cross_off,
                    along_track_offset_km=along_off,
                    path_sigma_distance=sigma_dist,
                    grazing=(reason == "grazing-contact-unresolved"),
                    missing_reasons=(reason,),
                    realization_id=displacement.realization_id,
                )

    footprint = FootprintCoverage(
        kind="shadow_corridor",
        covered_site_ids=tuple(covered_sites),
        centerline_km=0.0,
        corridor_half_width_km=prediction.radius_km if prediction is not None else None,
        one_sigma_half_width_km=cross_track_sigma_km,
        three_sigma_half_width_km=(3.0 * cross_track_sigma_km) if cross_track_sigma_km is not None else None,
        note=f"Bridge from brief_events.occultation() realization={displacement.realization_id}",
    )
    uncertainty = UncertaintySpec(
        basis="brief-events-linear-circular-shadow",
        timing_sigma_seconds=timing_sigma,
        cross_track_sigma_km=cross_track_sigma_km,
        along_track_sigma_km=along_track_sigma_km,
        shared_path_error=True,
        error_structure_id=displacement.realization_id,
        note=resolved.get("reason"),
    )
    return OccultationRecord(
        event_id=event_id,
        target_body=target_body,
        target_star=target_star,
        title=title,
        summary=summary or f"Bridged M5 occultation ({resolved.get('status')}).",
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_end_utc,
        provenance=provenance,
        footprint=footprint,
        uncertainty=uncertainty,
        site_tracks=site_tracks,
        magnitude_drop=magnitude_drop,
        star_magnitude=star_magnitude,
        precision_seconds=precision_seconds,
        tags=("brief-events-bridge", displacement.realization_id),
    )


def satellite_pass_record_from_brief_events(
    *,
    event_id: str,
    object_name: str,
    norad_cat_id: int | str,
    title: str,
    spec: EventSpec,
    source: PropagatedPass | None,
    now: datetime,
    max_timing_error_seconds: float,
    provenance: TransientProvenance,
    element_representation: str = "PROPAGATED_FIXTURE",
    precision_seconds: float = 0.01,
    summary: str = "",
) -> SatellitePassRecord:
    """Normalize an M5 `brief_events.illuminated_pass()` resolution into a `SatellitePassRecord`."""
    resolved = illuminated_pass(spec, source, now, max_timing_error_seconds=max_timing_error_seconds)
    site_tracks: dict[str, SatellitePassSiteTrack] = {}
    covered_sites: list[str] = []

    if source is not None:
        covered_sites.append(spec.site.id)
        samples = tuple(
            PassSampleRow(
                valid_utc=row.valid_utc,
                altitude_deg=row.altitude_deg,
                sunlight_clearance_deg=row.sunlight_clearance_deg,
            )
            for row in source.samples
        )
        if resolved.get("status") == "resolved":
            intervals = tuple(
                IlluminationInterval(
                    start_utc=_format_utc_precision(_parse_rfc3339(iv["start_utc"], "start_utc"), precision_seconds),
                    end_utc=_format_utc_precision(_parse_rfc3339(iv["end_utc"], "end_utc"), precision_seconds),
                    precision_seconds=precision_seconds,
                )
                for iv in (resolved.get("illuminated_intervals") or [])
            )
            site_tracks[spec.site.id] = SatellitePassSiteTrack(
                site_id=spec.site.id,
                samples=samples,
                rise_utc=_format_utc_precision(_parse_rfc3339(resolved["rise_utc"], "rise_utc"), precision_seconds),
                culmination_utc=_format_utc_precision(_parse_rfc3339(resolved["culmination_utc"], "culm"), precision_seconds),
                set_utc=_format_utc_precision(_parse_rfc3339(resolved["set_utc"], "set_utc"), precision_seconds),
                illumination_intervals=intervals,
                illumination_status="illuminated" if intervals else "dark_pass",
                precision_seconds=precision_seconds,
            )
        else:
            reasons = list(resolved.get("stale_data_reasons") or [])
            if resolved.get("reason"):
                reasons.insert(0, resolved["reason"])
            site_tracks[spec.site.id] = SatellitePassSiteTrack(
                site_id=spec.site.id,
                samples=(),
                illumination_status="unknown",
                precision_seconds=precision_seconds,
                missing_reasons=tuple(dict.fromkeys(reasons)),
            )

    footprint = FootprintCoverage(
        kind="pass_swath",
        covered_site_ids=tuple(covered_sites),
        note="Bridge from brief_events.illuminated_pass()",
    )
    uncertainty = UncertaintySpec(
        basis="brief-events-piecewise-linear-pass",
        timing_sigma_seconds=source.timing_uncertainty_seconds if source is not None else None,
        shared_path_error=True,
        note=resolved.get("reason"),
    )
    return SatellitePassRecord(
        event_id=event_id,
        object_name=object_name,
        norad_cat_id=norad_cat_id,
        title=title,
        summary=summary or f"Bridged M5 satellite pass ({resolved.get('status')}).",
        valid_start_utc=spec.start_utc,
        valid_end_utc=spec.end_utc,
        provenance=provenance,
        footprint=footprint,
        uncertainty=uncertainty,
        site_tracks=site_tracks,
        element_representation=element_representation,
        pass_cadence_seconds=(float(source.provenance.cadence_seconds) if (source and source.provenance.cadence_seconds) else None),
        precision_seconds=precision_seconds,
        tags=("brief-events-bridge",),
    )


def comet_record_from_m5_object(
    *,
    event_id: str,
    comet: M5Comet,
    title: str,
    provenance: TransientProvenance,
    site_tracks: Mapping[str, tuple[SkyPoint, ...]],
    uncertainty: UncertaintySpec,
    valid_start_utc: str,
    valid_end_utc: str,
    motion_deg_per_hour: float | None = None,
    solar_elongation_deg: float | None = None,
    summary: str = "",
) -> CometRecord:
    """Normalize an M5 `object_geometry.Comet` record into a `CometRecord`."""
    footprint = FootprintCoverage(
        kind="point_list",
        covered_site_ids=tuple(sorted(site_tracks.keys())),
        note="Bridge from M5 object_geometry.Comet",
    )
    return CometRecord(
        event_id=event_id,
        designation=comet.identity.id,
        title=title,
        summary=summary or f"Bridged M5 comet {comet.identity.name}.",
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_end_utc,
        provenance=provenance,
        footprint=footprint,
        uncertainty=uncertainty,
        site_tracks=site_tracks,
        orbital_elements={
            "semimajor_axis_au": comet.semimajor_axis_au,
            "eccentricity": comet.eccentricity,
            "inclination_deg": comet.inclination_deg,
            "ascending_node_deg": comet.ascending_node_deg,
            "argument_of_perihelion_deg": comet.argument_of_perihelion_deg,
            "mean_anomaly_deg": comet.mean_anomaly_deg,
            "earth_longitude_at_epoch_deg": comet.earth_longitude_at_epoch_deg,
        },
        motion_deg_per_hour=motion_deg_per_hour,
        solar_elongation_deg=solar_elongation_deg,
        total_magnitude=comet.absolute_magnitude_parameter,
        tags=("object-geometry-bridge",),
    )


# ---------------------------------------------------------------------------
# Offline source-contract normalizers (MPC, OccultWatcher, CelesTrak OMM)
# ---------------------------------------------------------------------------

def _ensure_utc_z(raw_ts: str, label: str) -> str:
    """Normalize naive UTC timestamps from provider envelopes explicitly as UTC Z."""
    if type(raw_ts) is not str or not raw_ts.strip():
        raise EventIndexError("invalid_timestamp", f"'{label}' must be a non-empty timestamp string.")
    cleaned = raw_ts.strip()
    if not cleaned.endswith(("Z", "z")) and "+" not in cleaned[10:] and "-" not in cleaned[10:]:
        cleaned = f"{cleaned}Z"
    verbatim, _dt, _dig = _preserve_utc_string(cleaned, label)
    return verbatim


def normalize_occultwatcher_my_events(
    envelope: Mapping[str, Any],
    *,
    event_id: str,
    site_id_by_station: Mapping[int, str],
    evidence_kind: str,
    expires_utc: str | None,
    orbital_epoch_utc: str | None,
    max_orbital_age_seconds: float | None = None,
    cross_track_sigma_km: float | None = None,
    corridor_half_width_km: float | None = None,
    window_pad_seconds: float = 300.0,
) -> OccultationRecord:
    """Normalize a synthetic/retained OccultWatcher My Events envelope (offline).

    Strictly maps only stations present in `site_id_by_station` and never copies
    one station's timing to another site. Excludes `ObservationReports`.
    """
    _check_no_private_coords(envelope.get("meta", {}), "meta.")
    native = envelope.get("native")
    if not isinstance(native, Mapping):
        raise EventIndexError("invalid_envelope", "OccultWatcher envelope requires a 'native' object.")
    received_utc = envelope.get("received")
    if received_utc is not None:
        received_utc = _preserve_utc_string(received_utc, "envelope.received")[0]
    revision = str(envelope.get("revision") or "v1")
    pred_updated = native.get("PredictionUpdated")
    release_utc = _ensure_utc_z(pred_updated, "native.PredictionUpdated") if pred_updated else None
    event_time = _ensure_utc_z(str(native.get("EventTimeUtc", "")), "native.EventTimeUtc")
    event_dt = _parse_rfc3339(event_time, "native.EventTimeUtc")
    err_sec = native.get("ErrorInTimeSec")
    err_val = float(err_sec) if err_sec is not None else None
    if err_val is not None and (not math.isfinite(err_val) or err_val < 0):
        raise EventIndexError("invalid_number", "native.ErrorInTimeSec must be finite and non-negative.")

    site_tracks: dict[str, OccultationSiteTrack] = {}
    covered_sites: list[str] = []
    for st in native.get("Stations") or ():
        if not isinstance(st, Mapping):
            continue
        station_id = st.get("StationId")
        if type(station_id) is not int or station_id not in site_id_by_station:
            continue
        sid = _check_id(site_id_by_station[station_id], "site_id_by_station.value", _SITE_ID_RE)
        raw_st_time = st.get("EventTimeUtc")
        if not raw_st_time:
            continue
        st_time = _ensure_utc_z(str(raw_st_time), f"station({station_id}).EventTimeUtc")
        st_err = st.get("ErrorInTimeSec")
        st_err_val = float(st_err) if st_err is not None else err_val
        _, _, frac_digits = _preserve_utc_string(st_time, "station.EventTimeUtc")
        prec = _infer_precision_seconds(frac_digits)
        covered_sites.append(sid)
        site_tracks[sid] = OccultationSiteTrack(
            site_id=sid,
            in_path=True,
            contacts={
                "MID": OccultationContact(
                    "MID",
                    st_time,
                    precision_seconds=prec,
                    uncertainty_seconds=st_err_val,
                    raw_source_time=str(raw_st_time),
                )
            },
        )

    pad = timedelta(seconds=max(0.0, window_pad_seconds))
    prov = TransientProvenance(
        provider_id="occultwatcher-my-events",
        provider_edition=f"my-events-{revision}",
        revision=revision,
        evidence_kind=evidence_kind,
        orbital_epoch_utc=orbital_epoch_utc,
        max_orbital_age_seconds=max_orbital_age_seconds,
        release_utc=release_utc,
        received_utc=received_utc,
        expires_utc=expires_utc,
        native_time_scale="UTC",
        attribution="OccultWatcher My Events envelope",
        attribution_note="Observation reports excluded; site timing mapped strictly per StationId.",
    )
    return OccultationRecord(
        event_id=event_id,
        target_body=str(native.get("Object") or "unknown-body"),
        target_star=str(native.get("Star") or native.get("Id") or "unknown-star"),
        title=f"Occultation: {native.get('Object', 'unknown-body')}",
        valid_start_utc=_format_utc(event_dt - pad),
        valid_end_utc=_format_utc(event_dt + pad),
        provenance=prov,
        footprint=FootprintCoverage(
            kind="shadow_corridor",
            covered_site_ids=tuple(dict.fromkeys(covered_sites)),
            corridor_half_width_km=corridor_half_width_km,
            one_sigma_half_width_km=cross_track_sigma_km,
        ),
        uncertainty=UncertaintySpec(
            basis="occultwatcher-error-in-time-sec",
            timing_sigma_seconds=err_val,
            cross_track_sigma_km=cross_track_sigma_km,
            shared_path_error=True,
            error_structure_id=f"ow-{event_id}",
        ),
        site_tracks=site_tracks,
        precision_seconds=min((t.contacts["MID"].precision_seconds for t in site_tracks.values() if "MID" in t.contacts), default=0.001),
        observation_reports_excluded=True,
    )


def normalize_celestrak_omm_rows(
    payload: Sequence[Mapping[str, Any]] | str,
    *,
    received_utc: str | None,
    expires_utc: str | None,
    evidence_kind: str,
    max_orbital_age_seconds: float | None = None,
) -> list[dict[str, Any]]:
    """Parse CelesTrak GP JSON rows or CSV text preserving full 6+ digit NORAD_CAT_ID.

    Never ranks revisions by `ELEMENT_SET_NO`. Returns normalized OMM dicts ready
    to feed `TransientProvenance` and `SatellitePassRecord`.
    """
    if isinstance(payload, str):
        representation = "OMM_CSV"
        reader = csv.DictReader(io.StringIO(payload))
        raw_rows = list(reader)
    elif isinstance(payload, Sequence):
        representation = "OMM_JSON"
        raw_rows = [dict(row) for row in payload if isinstance(row, Mapping)]
    else:
        raise EventIndexError("invalid_envelope", "CelesTrak OMM payload must be CSV text or sequence of dicts.")

    if not raw_rows:
        raise EventIndexError("empty_omm_payload", "CelesTrak OMM payload contains no element rows.")

    norm_received = _preserve_utc_string(received_utc, "received_utc")[0] if received_utc is not None else None
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(raw_rows):
        cat_raw = row.get("NORAD_CAT_ID")
        if cat_raw is None or str(cat_raw).strip() == "" or not str(cat_raw).strip().isdigit():
            raise EventIndexError("invalid_norad_id", f"OMM row {idx} missing valid numeric NORAD_CAT_ID.")
        epoch_raw = row.get("EPOCH")
        if not epoch_raw:
            raise EventIndexError("missing_orbital_epoch", f"OMM row {idx} missing EPOCH.")
        epoch_utc = _ensure_utc_z(str(epoch_raw), f"omm[{idx}].EPOCH")
        out.append(
            {
                "object_name": str(row.get("OBJECT_NAME") or "UNKNOWN"),
                "object_id": str(row.get("OBJECT_ID")) if row.get("OBJECT_ID") else None,
                "norad_cat_id": str(int(str(cat_raw).strip())),
                "orbital_epoch_utc": epoch_utc,
                "native_epoch_text": str(epoch_raw),
                "element_set_no": int(str(row["ELEMENT_SET_NO"])) if row.get("ELEMENT_SET_NO") not in (None, "") else None,
                "element_representation": representation,
                "received_utc": norm_received,
                "expires_utc": expires_utc,
                "max_orbital_age_seconds": max_orbital_age_seconds or DEFAULT_MAX_ORBITAL_AGE_SECONDS["satellite_pass"],
                "evidence_kind": evidence_kind,
                "mean_motion": float(row["MEAN_MOTION"]) if row.get("MEAN_MOTION") not in (None, "") else None,
                "eccentricity": float(row["ECCENTRICITY"]) if row.get("ECCENTRICITY") not in (None, "") else None,
                "inclination_deg": float(row["INCLINATION"]) if row.get("INCLINATION") not in (None, "") else None,
            }
        )
    return out


def normalize_mpc_orbit_record(
    record: Mapping[str, Any],
    *,
    evidence_kind: str,
    expires_utc: str | None,
    max_orbital_age_seconds: float | None = None,
) -> dict[str, Any]:
    """Normalize an MPC orbit envelope preserving epoch, frame, arc, and revision separately from receipt."""
    if not isinstance(record, Mapping):
        raise EventIndexError("invalid_envelope", "MPC orbit record must be a mapping.")
    _check_no_private_coords(record, "mpc.")
    desig = record.get("designation")
    if type(desig) is not str or not desig.strip():
        raise EventIndexError("invalid_designation", "MPC orbit record requires non-empty 'designation'.")
    epoch_raw = record.get("epoch")
    if epoch_raw is None or str(epoch_raw).strip() == "":
        raise EventIndexError("missing_orbital_epoch", "MPC orbit record requires 'epoch'.")
    # Convert numeric Julian Date epoch to UTC if provided as numeric JD string/float;
    # otherwise parse as RFC 3339 timestamp.
    epoch_str = str(epoch_raw).strip()
    try:
        jd = float(epoch_str)
        unix_seconds = (jd - 2_440_587.5) * 86_400.0
        epoch_utc = _format_utc(datetime.fromtimestamp(unix_seconds, tz=timezone.utc))
        native_scale = "JD_UTC_APPROX"
    except ValueError:
        epoch_utc = _ensure_utc_z(epoch_str, "mpc.epoch")
        native_scale = "UTC"
    received_utc = _preserve_utc_string(record["received"], "mpc.received")[0] if record.get("received") else None
    release_utc = _preserve_utc_string(record["released"], "mpc.released")[0] if record.get("released") else None
    return {
        "designation": desig.strip(),
        "revision": str(record.get("revision") or "unknown"),
        "orbital_epoch_utc": epoch_utc,
        "native_epoch_text": epoch_str,
        "native_time_scale": native_scale,
        "frame": str(record.get("frame") or "unknown"),
        "arc": str(record.get("arc") or "unknown"),
        "release_utc": release_utc,
        "received_utc": received_utc,
        "expires_utc": expires_utc,
        "max_orbital_age_seconds": max_orbital_age_seconds or DEFAULT_MAX_ORBITAL_AGE_SECONDS["comet"],
        "evidence_kind": evidence_kind,
    }


# ---------------------------------------------------------------------------
# Opt-in synthetic fixture adapter (NEVER wired into default_event_index())
# ---------------------------------------------------------------------------

def build_synthetic_transient_adapter(
    *,
    registered_sites: Mapping[str, ObserverSite] | None = None,
) -> TransientEventsAdapter:
    """Build an opt-in synthetic demo/regression adapter (`evidence_kind='simulation'`).

    Demonstrates:
    1. A comet (`synthetic-comet-c2026-a1`) covering both `st-johns` and `whitbourne`
       with motion, elongation, coma/tail metadata, and per-site sky tracks.
    2. A millisecond-precision occultation (`synthetic-occult-star-2026-12-24`) covering
       `st-johns` ONLY (missing `whitbourne` — zero inheritance!).
    3. An illuminated satellite pass (`synthetic-pass-100123-2026-12-24`) with a
       6-digit NORAD ID (`100123`), subsecond Earth-shadow entry clipping, covering
       `st-johns` ONLY (missing `whitbourne` — zero inheritance!).

    All timestamps and orbital geometries are invented fixtures — NOT live MPC,
    OccultWatcher/IOTA, or CelesTrak provider outputs.
    """
    sites = dict(registered_sites or PUBLIC_SITES)
    adapter = TransientEventsAdapter(
        provider_id="synthetic-transient-fixture",
        evidence_kind="simulation",
        registered_sites=sites,
    )

    # 1. Synthetic comet (both sites)
    comet_prov = TransientProvenance(
        provider_id="synthetic-transient-fixture",
        provider_edition="m6-2-5-synthetic-v1",
        revision="r1",
        revision_seq=1,
        evidence_kind="simulation",
        orbital_epoch_utc="2026-12-20T00:00:00Z",
        max_orbital_age_seconds=30.0 * 86_400.0,
        release_utc="2026-12-23T18:00:00Z",
        received_utc="2026-12-23T18:05:00Z",
        expires_utc="2026-12-30T18:00:00Z",
        native_time_scale="UTC",
        native_epoch_text="2461394.5",
        frame=FRAME,
        attribution="Synthetic Avalon M6.2.5 comet fixture",
        attribution_note="Simulated example — NOT a live MPC or Horizons orbit.",
    )
    adapter.add_record(
        CometRecord(
            event_id="synthetic-comet-c2026-a1",
            designation="C/2026 A1 (Synthetic)",
            title="Synthetic comet C/2026 A1 (evening twilight)",
            summary="Invented comet fixture preserving orbital epoch, coma/tail motion, and per-site tracks.",
            valid_start_utc="2026-12-24T00:00:00Z",
            valid_end_utc="2026-12-24T03:00:00Z",
            provenance=comet_prov,
            footprint=FootprintCoverage(
                kind="point_list",
                covered_site_ids=("st-johns", "whitbourne"),
                note="Explicit per-site synthetic airless tracks.",
            ),
            uncertainty=UncertaintySpec(
                basis="synthetic-mpc-arc-uncertainty",
                angular_sigma_arcsec=12.5,
                timing_sigma_seconds=2.0,
                shared_path_error=True,
                error_structure_id="comet-c2026-a1-r1",
            ),
            observation_arc_days=42.0,
            orbital_elements={
                "e": 0.62,
                "q_au": 1.15,
                "i_deg": 24.3,
                "node_deg": 112.4,
                "arg_peri_deg": 87.2,
                "epoch_jd": "2461394.5",
            },
            motion_deg_per_hour=0.048,
            motion_pa_deg=64.0,
            solar_elongation_deg=58.5,
            coma_diameter_arcmin=4.2,
            tail_length_deg=1.1,
            tail_pa_deg=41.5,
            total_magnitude=7.8,
            site_tracks={
                "st-johns": (
                    SkyPoint("2026-12-24T00:00:00Z", 252.0, 21.5),
                    SkyPoint("2026-12-24T01:30:00Z", 268.0, 14.2),
                    SkyPoint("2026-12-24T03:00:00Z", 282.5, 6.8),
                ),
                "whitbourne": (
                    SkyPoint("2026-12-24T00:00:00Z", 251.2, 22.1),
                    SkyPoint("2026-12-24T01:30:00Z", 267.1, 14.9),
                    SkyPoint("2026-12-24T03:00:00Z", 281.7, 7.5),
                ),
            },
            tags=("synthetic", "comet-demo"),
        )
    )

    # 2. Synthetic occultation — ST. JOHN'S ONLY (missing Whitbourne!)
    occ_prov = TransientProvenance(
        provider_id="synthetic-transient-fixture",
        provider_edition="m6-2-5-synthetic-v1",
        revision="r1",
        revision_seq=1,
        evidence_kind="simulation",
        orbital_epoch_utc="2026-12-22T00:00:00Z",
        max_orbital_age_seconds=14.0 * 86_400.0,
        release_utc="2026-12-23T19:00:00Z",
        received_utc="2026-12-23T19:05:00Z",
        expires_utc="2026-12-25T19:00:00Z",
        native_time_scale="UTC",
        frame=FRAME,
        attribution="Synthetic Avalon M6.2.5 occultation fixture",
        attribution_note="Simulated example — NOT a live OccultWatcher/IOTA/Gaia prediction.",
    )
    adapter.add_record(
        OccultationRecord(
            event_id="synthetic-occult-star-2026-12-24",
            target_body="(999999) Synthetic",
            target_star="Gaia-DR3-synthetic-0001",
            title="Synthetic stellar occultation (st-johns only)",
            summary="Millisecond D/R contacts covering st-johns only; whitbourne omitted to test isolation.",
            valid_start_utc="2026-12-24T01:14:00Z",
            valid_end_utc="2026-12-24T01:15:00Z",
            provenance=occ_prov,
            footprint=FootprintCoverage(
                kind="shadow_corridor",
                covered_site_ids=("st-johns",),
                centerline_km=0.0,
                corridor_half_width_km=18.0,
                one_sigma_half_width_km=6.5,
                three_sigma_half_width_km=19.5,
                note="Track intentionally covers st-johns only (missing whitbourne).",
            ),
            uncertainty=UncertaintySpec(
                basis="synthetic-occult-timing-and-path",
                timing_sigma_seconds=0.35,
                cross_track_sigma_km=6.5,
                along_track_sigma_km=4.2,
                shared_path_error=True,
                error_structure_id="occult-2026-12-24-r1",
            ),
            magnitude_drop=2.8,
            star_magnitude=10.4,
            max_duration_seconds=8.6,
            precision_seconds=0.001,
            site_tracks={
                "st-johns": OccultationSiteTrack(
                    site_id="st-johns",
                    in_path=True,
                    contacts={
                        "D": OccultationContact(
                            "D",
                            "2026-12-24T01:14:22.370Z",
                            precision_seconds=0.001,
                            uncertainty_seconds=0.35,
                            altitude_deg=38.4,
                            azimuth_deg=214.6,
                        ),
                        "R": OccultationContact(
                            "R",
                            "2026-12-24T01:14:30.610Z",
                            precision_seconds=0.001,
                            uncertainty_seconds=0.35,
                            altitude_deg=38.3,
                            azimuth_deg=214.8,
                        ),
                    },
                    cross_track_offset_km=4.1,
                    along_track_offset_km=-2.0,
                    path_sigma_distance=round(4.1 / 6.5, 3),
                    sky_track=(
                        SkyPoint("2026-12-24T01:14:00Z", 214.5, 38.5),
                        SkyPoint("2026-12-24T01:15:00Z", 215.0, 38.2),
                    ),
                )
            },
            tags=("synthetic", "occultation-demo"),
        )
    )

    # 3. Synthetic illuminated satellite pass — ST. JOHN'S ONLY (missing Whitbourne!)
    pass_prov = TransientProvenance(
        provider_id="synthetic-transient-fixture",
        provider_edition="m6-2-5-synthetic-v1",
        revision="r1",
        revision_seq=1,
        evidence_kind="simulation",
        orbital_epoch_utc="2026-12-23T12:00:00Z",
        max_orbital_age_seconds=86_400.0,
        release_utc="2026-12-23T18:00:00Z",
        received_utc="2026-12-23T18:05:00Z",
        expires_utc="2026-12-24T12:00:00Z",
        native_time_scale="UTC",
        native_epoch_text="2026-12-23T12:00:00",
        frame=FRAME,
        attribution="Synthetic Avalon M6.2.5 satellite pass fixture",
        attribution_note="Simulated example — NOT a live CelesTrak GP/OMM propagation.",
    )
    adapter.add_record(
        SatellitePassRecord(
            event_id="synthetic-pass-100123-2026-12-24",
            object_name="SYNTHETIC-SAT",
            norad_cat_id=100123,
            object_id="2026-001A",
            element_representation="OMM_JSON",
            element_set_no=1,
            title="Synthetic illuminated pass NORAD 100123 (st-johns only)",
            summary="Six-digit NORAD ID pass clipped cleanly at Earth-shadow entry; whitbourne missing.",
            valid_start_utc="2026-12-24T03:28:00Z",
            valid_end_utc="2026-12-24T03:32:00Z",
            provenance=pass_prov,
            footprint=FootprintCoverage(
                kind="pass_swath",
                covered_site_ids=("st-johns",),
                corridor_half_width_km=35.0,
                note="Track intentionally covers st-johns only (missing whitbourne).",
            ),
            uncertainty=UncertaintySpec(
                basis="synthetic-tle-age-uncalibrated",
                timing_sigma_seconds=0.8,
                cross_track_sigma_km=2.5,
                shared_path_error=True,
                error_structure_id="pass-100123-2026-12-24-r1",
            ),
            pass_cadence_seconds=10.0,
            precision_seconds=0.001,
            site_tracks={
                "st-johns": SatellitePassSiteTrack(
                    site_id="st-johns",
                    precision_seconds=0.001,
                    samples=(
                        PassSampleRow("2026-12-24T03:28:00.000Z", -4.0, 5.0, azimuth_deg=240.0),
                        PassSampleRow("2026-12-24T03:28:40.000Z", 18.0, 4.0, azimuth_deg=256.0),
                        PassSampleRow("2026-12-24T03:29:20.000Z", 46.0, 2.0, azimuth_deg=285.0),
                        PassSampleRow("2026-12-24T03:29:40.000Z", 52.0, -2.0, azimuth_deg=305.0),
                        PassSampleRow("2026-12-24T03:30:20.000Z", 26.0, -6.0, azimuth_deg=338.0),
                        PassSampleRow("2026-12-24T03:31:00.000Z", -2.0, -9.0, azimuth_deg=12.0),
                    ),
                )
            },
            tags=("synthetic", "satellite-pass-demo"),
        )
    )

    adapter.add_coverage(
        CoverageSpan(
            provider_id=adapter.provider_id,
            categories=TRANSIENT_CATEGORIES,
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T06:00:00Z",
            site_ids=("st-johns", "whitbourne"),
            evidence_kind="simulation",
            release_utc="2026-12-23T18:00:00Z",
            received_utc="2026-12-23T18:05:00Z",
            expires_utc="2026-12-30T18:00:00Z",
            note="Synthetic M6.2.5 transient event demo coverage (not provider output).",
        )
    )
    return adapter
