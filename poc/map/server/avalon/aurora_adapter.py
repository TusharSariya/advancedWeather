"""NOAA SWPC OVATION forecast-validity EventAdapter for Avalon (M6.2.6 / #833).

Implements an `EventAdapter` plugin conforming to `event_index.py`
(`category="aurora"`) building on `aurora_geometry.py` and NOAA SWPC OVATION
forecast-validity semantics.

Design and safety invariants (ADR 0001, ADR 0002, issue #833):
- **ADR 0001:** All joins and comparisons use UTC. Local display uses
  `America/St_Johns` with explicit `crosses_local_midnight` flags. Source
  `observation_utc`, `release_utc`, `received_utc`, `forecast_target_utc`, and
  `expires_utc` are stored separately; editions received or released after
  `decision_cutoff_utc` are strictly excluded before edition selection.
- **Setup-time vs. forecast-support gate:** Compares `arrival_plus_setup_utc`
  against OVATION `forecast_target_utc` (plus optional explicit non-negative
  tolerance, default `0.0` min). A `22:00 UTC` target CANNOT support a
  `23:10 UTC` setup without applicable newer evidence received by cutoff.
  Always exposes `next_update_utc` and `next_update_local` (`America/St_Johns`)
  estimated from the edition's production cadence (explicitly NOT an SLA).
- **Native zero strictly distinct from missing:** A valid OVATION grid reading
  of `0` carries `ovation_probability_pct=0`, `value_status="native_zero"`, and
  `available=True`. Missing, stale, expired, corrupt, or invalid cells carry
  `ovation_probability_pct=None`, matching `value_status`, and
  `available=False`. Missing is NEVER coerced to `0`, and native `0` is NEVER
  collapsed into missing.
- **Height-dependent viewing sectors:** Projects geographic cell centres at
  assumed emission heights (default `110 km` green / `250 km` red) onto each
  observer site's topocentric sphere using `aurora_geometry.altitude_deg()`.
  Rejects magnetic coordinate frames. Never borrows site readings or horizon
  profiles across sites.
- **Provider attribution & no trip-success claims (ADR 0002):** Attributes
  OVATION percentages strictly as `noaa_swpc_ovation_probability_pct`
  (NOAA SWPC model aurora-oval probability), NEVER as calibrated trip-success
  probability (`probability_claim_status="uncalibrated-withheld"`).
- **No silent fallback:** Enforces a single `evidence_kind` per adapter
  instance, never falls back to synthetic fixtures or older editions when the
  selected edition is expired/stale/missing, and rejects private coordinate
  keys and unregistered site IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import sqlite3
from typing import Any, Mapping, Sequence

from m4.cache import CAMPAIGN_CACHE, CacheError

from .aurora_geometry import (
    COMPASS,
    EARTH_RADIUS_KM,
    ImmutableReader,
    altitude_deg,
    retained_town_forecast,
)
from .event_geometry import FRAME, PUBLIC_SITES, ObserverSite
from .event_index import (
    CoverageSpan,
    EventEdition,
    EventIndexError,
    HorizonProfile,
    SkyPoint,
    _check_enum,
    _check_id,
    _check_no_private_coords_in_dict,
    _format_utc,
    _interval_overlaps,
    _norm_nullable_utc,
    _norm_utc,
    _parse_rfc3339,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PLAN_KINDS,
    _SHA256_RE,
    _SITE_ID_RE,
    to_st_johns_display,
)


ADAPTER_VERSION = "avalon-aurora-adapter/v1"
DEFAULT_PROVIDER_ID = "noaa-swpc-ovation"
DEFAULT_EVENT_ID = "noaa-swpc-ovation-aurora"
AURORA_CATEGORY = "aurora"

NOAA_ATTRIBUTION = "NOAA/NWS Space Weather Prediction Center"
PROVIDER_METRIC = "noaa_swpc_ovation_probability_pct"
PROVIDER_METRIC_MEANING = (
    "NOAA SWPC OVATION model aurora-oval probability (0-100) at nearest native "
    "grid cell; NOT a calibrated local visual, camera, or telescope "
    "trip-success probability."
)
PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"

EMISSION_HEIGHTS_KM: tuple[float, ...] = (110, 250)
DEFAULT_CADENCE_MINUTES = 5
DRIVER_MODES: tuple[str, ...] = ("solar_wind", "kp_fallback", "unknown")
QUALITY_VALUES: tuple[str, ...] = ("good", "provisional", "poor")
COORDINATE_SYSTEMS: tuple[str, ...] = ("geographic",)

VALUE_STATUSES: tuple[str, ...] = (
    "native_zero",
    "positive",
    "missing",
    "stale",
    "expired",
    "corrupt",
    "invalid",
)
UNAVAILABLE_VALUE_STATUSES: tuple[str, ...] = (
    "missing",
    "stale",
    "expired",
    "corrupt",
    "invalid",
)
FORECAST_SUPPORT_STATUSES: tuple[str, ...] = (
    "supported_at_setup",
    "supported_future_target",
    "zero_lead_fallback",
    "unsupported_beyond_forecast_target",
    "unverified_forecast_mode",
    "unavailable",
    "invalid_time_support",
    "ambiguous_edition",
)

_EMISSION_LAYER_LABELS: dict[float, str] = {
    110.0: "green emission lower boundary (OI 557.7 nm, 110 km assumed)",
    200.0: "upper green/transition emission scenario (200 km assumed)",
    230.0: "red emission scenario (230 km assumed)",
    250.0: "red emission scenario (OI 630.0 nm, 250 km assumed)",
}

_EPOCH_UTC = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _check_finite_number(value: Any, label: str) -> float:
    if type(value) is bool or type(value) not in (int, float) or not math.isfinite(value):
        raise EventIndexError("invalid_number", f"'{label}' must be a finite real number.")
    return float(value)


def _check_coordinate_system(value: Any) -> str:
    if type(value) is not str:
        raise EventIndexError("invalid_coordinate_system", "coordinate_system must be a string.")
    lowered = value.strip().lower()
    if "magnetic" in lowered or lowered in ("mlat", "mlon", "mlt", "aacgm", "apex"):
        raise EventIndexError(
            "magnetic_coordinates_unsupported",
            "Magnetic coordinates cannot be relabelled as geographic; supply a verified geographic cell.",
        )
    if lowered not in COORDINATE_SYSTEMS:
        raise EventIndexError(
            "invalid_coordinate_system",
            f"coordinate_system must be one of: {', '.join(COORDINATE_SYSTEMS)}.",
        )
    return lowered


def _layer_label(height_km: float) -> str:
    return _EMISSION_LAYER_LABELS.get(float(height_km), f"{height_km:g} km emission scenario")


def _compass_info(azimuth_deg: float | None) -> tuple[str | None, list[float] | None]:
    if azimuth_deg is None:
        return None, None
    idx = int(((azimuth_deg % 360.0) + 22.5) // 45.0) % 8
    return COMPASS[idx], [(idx * 45.0 - 22.5) % 360.0, (idx * 45.0 + 22.5) % 360.0]


def _next_cadence_update(
    observation_dt: datetime,
    anchor_dt: datetime,
    cadence_minutes: float,
) -> tuple[datetime, str]:
    """Return the next expected OVATION production tick strictly after anchor_dt."""
    step_seconds = cadence_minutes * 60.0
    elapsed = (anchor_dt - observation_dt).total_seconds()
    if elapsed < 0:
        steps = 1
    else:
        steps = int(math.floor(elapsed / step_seconds)) + 1
    next_dt = observation_dt + timedelta(seconds=steps * step_seconds)
    return next_dt, _format_utc(next_dt)


@dataclass(frozen=True)
class SiteOvationReading:
    """Single site's OVATION grid-cell reading with strict zero-vs-missing invariants.

    Native zero (`ovation_probability_pct == 0`, `value_status == "native_zero"`,
    `available == True`) is strictly distinct from missing/stale/expired/corrupt
    (`ovation_probability_pct is None`, `available == False`).
    """

    site_id: str
    ovation_probability_pct: float | int | None
    value_status: str
    available: bool
    cell_latitude_deg: float | None = None
    cell_native_longitude_deg: float | None = None
    coordinate_system: str = "geographic"
    native_grid_spacing_deg: float = 1.0
    reason: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.site_id, "site_reading.site_id", _SITE_ID_RE)
        _check_enum(self.value_status, VALUE_STATUSES, "site_reading.value_status")
        if type(self.available) is not bool:
            raise EventIndexError("invalid_available", "site_reading.available must be a boolean.")
        coord_sys = _check_coordinate_system(self.coordinate_system)
        object.__setattr__(self, "coordinate_system", coord_sys)

        spacing = _check_finite_number(self.native_grid_spacing_deg, "native_grid_spacing_deg")
        if spacing <= 0 or spacing > 360.0:
            raise EventIndexError("invalid_grid_spacing", "native_grid_spacing_deg must be in (0, 360].")

        if self.value_status == "native_zero":
            if (
                type(self.ovation_probability_pct) is bool
                or type(self.ovation_probability_pct) not in (int, float)
                or not math.isfinite(self.ovation_probability_pct)
                or self.ovation_probability_pct != 0
            ):
                raise EventIndexError(
                    "zero_missing_invariant",
                    "value_status='native_zero' requires numeric ovation_probability_pct == 0.",
                )
            if not self.available:
                raise EventIndexError(
                    "zero_missing_invariant",
                    "value_status='native_zero' is a valid observation and requires available=True.",
                )
        elif self.value_status == "positive":
            if (
                type(self.ovation_probability_pct) is bool
                or type(self.ovation_probability_pct) not in (int, float)
                or not math.isfinite(self.ovation_probability_pct)
                or not (0.0 < self.ovation_probability_pct <= 100.0)
            ):
                raise EventIndexError(
                    "invalid_probability",
                    "value_status='positive' requires finite ovation_probability_pct in (0, 100].",
                )
            if not self.available:
                raise EventIndexError(
                    "invalid_available",
                    "value_status='positive' requires available=True.",
                )
        else:
            if self.ovation_probability_pct is not None:
                raise EventIndexError(
                    "zero_missing_invariant",
                    f"value_status='{self.value_status}' must keep ovation_probability_pct=None (never coerce to 0).",
                )
            if self.available:
                raise EventIndexError(
                    "zero_missing_invariant",
                    f"value_status='{self.value_status}' requires available=False.",
                )

        if self.cell_latitude_deg is not None or self.cell_native_longitude_deg is not None:
            if self.cell_latitude_deg is None or self.cell_native_longitude_deg is None:
                raise EventIndexError(
                    "incomplete_cell_coords",
                    "Both cell_latitude_deg and cell_native_longitude_deg must be provided together.",
                )
            lat = _check_finite_number(self.cell_latitude_deg, "cell_latitude_deg")
            lon = _check_finite_number(self.cell_native_longitude_deg, "cell_native_longitude_deg")
            if not (-90.0 <= lat <= 90.0) or not (0.0 <= lon < 360.0):
                raise EventIndexError(
                    "invalid_cell_coords",
                    "OVATION cell requires latitude in [-90, 90] and native longitude in [0, 360).",
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "site_id": self.site_id,
            "ovation_probability_pct": self.ovation_probability_pct,
            "value_status": self.value_status,
            "available": self.available,
            "provider_metric": PROVIDER_METRIC,
            "provider_metric_meaning": PROVIDER_METRIC_MEANING,
            "cell_latitude_deg": self.cell_latitude_deg,
            "cell_native_longitude_deg": self.cell_native_longitude_deg,
            "coordinate_system": self.coordinate_system,
            "native_grid_spacing_deg": self.native_grid_spacing_deg,
            "reason": self.reason,
        }


def ovation_reading_from_raw(
    site_id: str,
    raw_value: Any,
    *,
    cell_latitude_deg: float | None = None,
    cell_native_longitude_deg: float | None = None,
    coordinate_system: str = "geographic",
    native_grid_spacing_deg: float = 1.0,
    stale: bool = False,
    expired: bool = False,
    reason: str | None = None,
) -> SiteOvationReading:
    """Decode a raw OVATION grid value without ever conflating zero with missing."""
    _check_coordinate_system(coordinate_system)
    if expired:
        return SiteOvationReading(
            site_id=site_id,
            ovation_probability_pct=None,
            value_status="expired",
            available=False,
            cell_latitude_deg=cell_latitude_deg,
            cell_native_longitude_deg=cell_native_longitude_deg,
            coordinate_system=coordinate_system,
            native_grid_spacing_deg=native_grid_spacing_deg,
            reason=reason or "snapshot_expired",
        )
    if stale:
        return SiteOvationReading(
            site_id=site_id,
            ovation_probability_pct=None,
            value_status="stale",
            available=False,
            cell_latitude_deg=cell_latitude_deg,
            cell_native_longitude_deg=cell_native_longitude_deg,
            coordinate_system=coordinate_system,
            native_grid_spacing_deg=native_grid_spacing_deg,
            reason=reason or "snapshot_stale",
        )
    if raw_value is None:
        return SiteOvationReading(
            site_id=site_id,
            ovation_probability_pct=None,
            value_status="missing",
            available=False,
            cell_latitude_deg=cell_latitude_deg,
            cell_native_longitude_deg=cell_native_longitude_deg,
            coordinate_system=coordinate_system,
            native_grid_spacing_deg=native_grid_spacing_deg,
            reason=reason or "missing_cell_value",
        )
    if type(raw_value) is bool or type(raw_value) not in (int, float) or not math.isfinite(raw_value):
        return SiteOvationReading(
            site_id=site_id,
            ovation_probability_pct=None,
            value_status="corrupt",
            available=False,
            cell_latitude_deg=cell_latitude_deg,
            cell_native_longitude_deg=cell_native_longitude_deg,
            coordinate_system=coordinate_system,
            native_grid_spacing_deg=native_grid_spacing_deg,
            reason=reason or "corrupt_non_numeric_or_nonfinite_cell",
        )
    if not (0.0 <= raw_value <= 100.0):
        return SiteOvationReading(
            site_id=site_id,
            ovation_probability_pct=None,
            value_status="invalid",
            available=False,
            cell_latitude_deg=cell_latitude_deg,
            cell_native_longitude_deg=cell_native_longitude_deg,
            coordinate_system=coordinate_system,
            native_grid_spacing_deg=native_grid_spacing_deg,
            reason=reason or "out_of_range_cell_value",
        )
    if raw_value == 0:
        return SiteOvationReading(
            site_id=site_id,
            ovation_probability_pct=0,
            value_status="native_zero",
            available=True,
            cell_latitude_deg=cell_latitude_deg,
            cell_native_longitude_deg=cell_native_longitude_deg,
            coordinate_system=coordinate_system,
            native_grid_spacing_deg=native_grid_spacing_deg,
            reason=reason,
        )
    return SiteOvationReading(
        site_id=site_id,
        ovation_probability_pct=raw_value,
        value_status="positive",
        available=True,
        cell_latitude_deg=cell_latitude_deg,
        cell_native_longitude_deg=cell_native_longitude_deg,
        coordinate_system=coordinate_system,
        native_grid_spacing_deg=native_grid_spacing_deg,
        reason=reason,
    )


@dataclass(frozen=True)
class OvationEdition:
    """Single NOAA SWPC OVATION forecast edition with explicit UTC provenance."""

    edition_id: str
    observation_utc: str
    forecast_target_utc: str
    event_id: str = DEFAULT_EVENT_ID
    provider_id: str = DEFAULT_PROVIDER_ID
    revision: str = "v1"
    revision_seq: int = 0
    release_utc: str | None = None
    received_utc: str | None = None
    source_receipt_utc: str | None = None
    expires_utc: str | None = None
    valid_end_utc: str | None = None
    cadence_minutes: float = DEFAULT_CADENCE_MINUTES
    driver_mode: str = "unknown"
    quality: str | None = None
    zero_lead_fallback: bool = False
    evidence_kind: str = "provider"
    attribution: str = NOAA_ATTRIBUTION
    content_sha256: str | None = None
    site_readings: Mapping[str, SiteOvationReading] = field(default_factory=dict)
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check_id(self.edition_id, "ovation_edition.edition_id")
        _check_id(self.event_id, "ovation_edition.event_id")
        _check_id(self.provider_id, "ovation_edition.provider_id")
        if type(self.revision) is not str or not self.revision.strip():
            raise EventIndexError("invalid_revision", "OvationEdition revision must be non-empty.")
        if type(self.revision_seq) is not int or self.revision_seq < 0:
            raise EventIndexError("invalid_revision_seq", "revision_seq must be a non-negative integer.")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "ovation_edition.evidence_kind")
        _check_enum(self.driver_mode, DRIVER_MODES, "ovation_edition.driver_mode")
        if self.quality is not None:
            _check_enum(self.quality, QUALITY_VALUES, "ovation_edition.quality")
        if type(self.zero_lead_fallback) is not bool:
            raise EventIndexError("invalid_zero_lead_fallback", "zero_lead_fallback must be a boolean.")
        cadence = _check_finite_number(self.cadence_minutes, "cadence_minutes")
        if cadence <= 0:
            raise EventIndexError("invalid_cadence", "cadence_minutes must be > 0.")
        object.__setattr__(self, "cadence_minutes", cadence)
        object.__setattr__(self, "observation_utc", _norm_utc(self.observation_utc, "observation_utc"))
        object.__setattr__(self, "forecast_target_utc", _norm_utc(self.forecast_target_utc, "forecast_target_utc"))
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "received_utc"))
        object.__setattr__(self, "source_receipt_utc", _norm_nullable_utc(self.source_receipt_utc, "source_receipt_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "expires_utc"))
        object.__setattr__(self, "valid_end_utc", _norm_nullable_utc(self.valid_end_utc, "valid_end_utc"))
        if self.content_sha256 is not None:
            if type(self.content_sha256) is not str or not _SHA256_RE.fullmatch(self.content_sha256):
                raise EventIndexError("invalid_sha256", "content_sha256 must be a 64-character lowercase hex digest.")
        for pk in self.plan_kinds:
            _check_enum(pk, PLAN_KINDS, "ovation_edition.plan_kinds[]")
        _check_no_private_coords_in_dict(self.metadata, "metadata.")
        if type(self.attribution) is not str or not self.attribution.strip():
            raise EventIndexError("invalid_attribution", "attribution must be a non-empty string.")
        normalized_readings: dict[str, SiteOvationReading] = {}
        for key, reading in self.site_readings.items():
            _check_id(key, "site_readings.key", _SITE_ID_RE)
            if not isinstance(reading, SiteOvationReading):
                raise EventIndexError("invalid_site_reading", f"site_readings[{key}] must be SiteOvationReading.")
            if reading.site_id != key:
                raise EventIndexError(
                    "site_reading_mismatch",
                    f"site_readings key '{key}' does not match reading.site_id '{reading.site_id}'.",
                )
            normalized_readings[key] = reading
        object.__setattr__(self, "site_readings", normalized_readings)

    def tie_break_key(self) -> tuple[Any, ...]:
        received_dt = _parse_rfc3339(self.received_utc, "received_utc") if self.received_utc else _EPOCH_UTC
        release_dt = _parse_rfc3339(self.release_utc, "release_utc") if self.release_utc else _EPOCH_UTC
        return (
            received_dt,
            release_dt,
            self.revision_seq,
            self.edition_id,
            self.revision,
            self.content_sha256 or "",
        )


def compute_viewing_sectors(
    site: ObserverSite,
    cell_latitude_deg: float,
    cell_native_longitude_deg: float,
    *,
    heights_km: Sequence[float] = EMISSION_HEIGHTS_KM,
    coordinate_system: str = "geographic",
    horizon: HorizonProfile | None = None,
) -> list[dict[str, Any]]:
    """Project a geographic OVATION cell centre at assumed emission heights."""
    _check_coordinate_system(coordinate_system)
    lat_cell = _check_finite_number(cell_latitude_deg, "cell_latitude_deg")
    lon_cell = _check_finite_number(cell_native_longitude_deg, "cell_native_longitude_deg")
    if not (-90.0 <= lat_cell <= 90.0) or not (0.0 <= lon_cell < 360.0):
        raise EventIndexError(
            "invalid_cell_coords",
            "OVATION cell requires latitude in [-90, 90] and native longitude in [0, 360).",
        )
    if not heights_km:
        raise EventIndexError("invalid_heights", "At least one emission height is required.")

    lat0 = math.radians(site.latitude_deg)
    lat = math.radians(lat_cell)
    delta_lon = math.radians((lon_cell - site.longitude_deg + 180.0) % 360.0 - 180.0)
    east = math.cos(lat) * math.sin(delta_lon)
    north = math.cos(lat0) * math.sin(lat) - math.sin(lat0) * math.cos(lat) * math.cos(delta_lon)
    horizontal = math.hypot(east, north)
    dot = math.sin(lat0) * math.sin(lat) + math.cos(lat0) * math.cos(lat) * math.cos(delta_lon)
    surface_distance_km = EARTH_RADIUS_KM * math.atan2(horizontal, dot)
    azimuth = math.degrees(math.atan2(east, north)) % 360.0 if horizontal > 1e-12 else None
    compass, bounds = _compass_info(azimuth)

    valid_horizon = horizon if (horizon is not None and horizon.site_id == site.id and horizon.sectors) else None
    out: list[dict[str, Any]] = []
    for raw_h in heights_km:
        h = _check_finite_number(raw_h, "height_km")
        if h <= 0:
            raise EventIndexError("invalid_height", "Emission height_km must be > 0.")
        elev = altitude_deg(surface_distance_km, h)
        terrain_status = "unknown"
        horizon_min_deg = None
        horizon_max_deg = None
        horizon_source = None
        horizon_gaps: list[str] = []
        if valid_horizon is None:
            horizon_gaps.append(
                "horizon_site_mismatch"
                if (horizon is not None and horizon.site_id != site.id)
                else "missing_horizon_profile"
            )
        elif azimuth is None:
            # Zenith (90 deg) has undefined azimuth; only unknown if horizon is incomplete.
            terrain_status = "eligible" if (elev > 0 and valid_horizon.complete) else "unknown"
            horizon_source = valid_horizon.source
        else:
            h_min, h_max, h_src, gaps = valid_horizon.bounds_at(azimuth)
            horizon_min_deg = round(h_min, 3) if h_min is not None else None
            horizon_max_deg = round(h_max, 3) if h_max is not None else None
            horizon_source = h_src
            horizon_gaps = list(gaps)
            if h_min is None:
                terrain_status = "unknown"
            elif elev < h_min:
                terrain_status = "blocked"
            elif h_max is not None and elev <= h_max:
                terrain_status = "uncertain"
            elif gaps:
                terrain_status = "unknown"
            else:
                terrain_status = "eligible"
        out.append({
            "height_km": h,
            "label": _layer_label(h),
            "frame": FRAME,
            "surface_distance_km": round(surface_distance_km, 3),
            "azimuth_deg": round(azimuth, 3) if azimuth is not None else None,
            "altitude_deg": round(elev, 3),
            "compass_sector": compass,
            "compass_bounds_deg": bounds,
            "uncertainty_deg": None,
            "terrain_status": terrain_status,
            "horizon_min_deg": horizon_min_deg,
            "horizon_max_deg": horizon_max_deg,
            "horizon_source": horizon_source,
            "horizon_gaps": horizon_gaps,
        })
    return out


def _evaluate_edition_eligibility(
    edition: OvationEdition,
    cutoff_dt: datetime,
    as_of_dt: datetime,
) -> tuple[str, list[str]]:
    """Classify edition availability under ADR 0001 and ADR 0002."""
    if edition.received_utc is None:
        return "excluded", ["missing_receipt"]
    received_dt = _parse_rfc3339(edition.received_utc, "received_utc")
    if received_dt > cutoff_dt:
        return "excluded", ["receipt_after_cutoff"]
    obs_dt = _parse_rfc3339(edition.observation_utc, "observation_utc")
    if obs_dt > received_dt:
        return "excluded", ["observation_after_receipt"]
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


def evaluate_setup_support(
    edition: OvationEdition,
    arrival_plus_setup_utc: str,
    decision_cutoff_utc: str,
    *,
    as_of_utc: str | None = None,
    tolerance_minutes: float = 0.0,
) -> dict[str, Any]:
    """Compare arrival + setup time against an OVATION edition's forecast support.

    Strict invariant: a `22:00 UTC` forecast target cannot support a `23:10 UTC`
    setup (`supports_setup=False`,
    `forecast_support_status="unsupported_beyond_forecast_target"`) unless
    newer eligible evidence targets at or after setup.
    """
    tol = _check_finite_number(tolerance_minutes, "tolerance_minutes")
    if tol < 0:
        raise EventIndexError("invalid_tolerance", "tolerance_minutes must be >= 0.")

    setup_utc_norm = _norm_utc(arrival_plus_setup_utc, "arrival_plus_setup_utc")
    cutoff_utc_norm = _norm_utc(decision_cutoff_utc, "decision_cutoff_utc")
    as_of_norm = _norm_utc(as_of_utc, "as_of_utc") if as_of_utc is not None else cutoff_utc_norm

    setup_dt = _parse_rfc3339(setup_utc_norm, "arrival_plus_setup_utc")
    cutoff_dt = _parse_rfc3339(cutoff_utc_norm, "decision_cutoff_utc")
    as_of_dt = _parse_rfc3339(as_of_norm, "as_of_utc")
    obs_dt = _parse_rfc3339(edition.observation_utc, "observation_utc")
    target_dt = _parse_rfc3339(edition.forecast_target_utc, "forecast_target_utc")
    valid_end_dt = _parse_rfc3339(edition.valid_end_utc, "valid_end_utc") if edition.valid_end_utc else None
    release_dt = _parse_rfc3339(edition.release_utc, "release_utc") if edition.release_utc else None

    next_dt, next_utc = _next_cadence_update(obs_dt, max(cutoff_dt, as_of_dt), edition.cadence_minutes)
    setup_local = to_st_johns_display(setup_utc_norm)
    target_local = to_st_johns_display(edition.forecast_target_utc)
    obs_local = to_st_johns_display(edition.observation_utc)
    next_local = to_st_johns_display(next_utc)

    lead_from_obs_min = round((target_dt - obs_dt).total_seconds() / 60.0, 3)
    minutes_from_setup_to_target = round((target_dt - setup_dt).total_seconds() / 60.0, 3)

    base: dict[str, Any] = {
        "arrival_plus_setup_utc": setup_utc_norm,
        "arrival_plus_setup_local": setup_local,
        "observation_utc": edition.observation_utc,
        "observation_local": obs_local,
        "forecast_target_utc": edition.forecast_target_utc,
        "forecast_target_local": target_local,
        "valid_end_utc": edition.valid_end_utc,
        "valid_end_local": to_st_johns_display(edition.valid_end_utc) if edition.valid_end_utc else None,
        "crosses_local_midnight": obs_local["local_date"] != setup_local["local_date"]
        or target_local["local_date"] != setup_local["local_date"],
        "lead_minutes_from_observation": lead_from_obs_min,
        "minutes_from_setup_to_target": minutes_from_setup_to_target,
        "tolerance_minutes": tol,
        "cadence_minutes": edition.cadence_minutes,
        "driver_mode": edition.driver_mode,
        "quality": edition.quality,
        "zero_lead_fallback": edition.zero_lead_fallback or edition.driver_mode == "kp_fallback",
        "next_update_utc": next_utc,
        "next_update_local": next_local,
        "next_update_basis": "edition_cadence_estimate_not_sla",
        "supports_setup": False,
        "contemporaneous_at_setup": False,
        "forecast_support_status": "unavailable",
        "support_reason": None,
        "reassessment_note": None,
    }

    is_kp = edition.zero_lead_fallback or edition.driver_mode == "kp_fallback"

    # Check internal timestamp validity first.
    if (
        target_dt < obs_dt
        or (valid_end_dt is not None and valid_end_dt <= target_dt)
        or (release_dt is not None and obs_dt > release_dt)
        or (is_kp and (target_dt != obs_dt or valid_end_dt is not None))
    ):
        base.update(
            forecast_support_status="invalid_time_support",
            support_reason="Edition timestamps or zero-lead fallback metadata are internally inconsistent.",
            reassessment_note=(
                f"Wait for a valid OVATION edition; next cadence update expected around "
                f"{next_utc} ({next_local['iso']})."
            ),
        )
        return base

    # Current-Kp fallback carries zero forward forecast lead.
    if is_kp:
        contemporaneous = setup_dt == target_dt
        base.update(
            forecast_support_status="zero_lead_fallback",
            supports_setup=False,
            contemporaneous_at_setup=contemporaneous,
            support_reason=(
                "Current-Kp zero-lead fallback has no forward solar-wind lead and "
                "cannot serve as a predictive forecast for arrival + setup."
            ),
            reassessment_note=(
                f"Check next expected cadence update around {next_utc} "
                f"({next_local['iso']}) for resumed solar-wind driving."
            ),
        )
        return base

    # Check whether forecast target (plus explicit tolerance) extends to arrival + setup.
    tol_delta = timedelta(minutes=tol)
    beyond_support = (
        setup_dt >= (valid_end_dt + tol_delta)
        if valid_end_dt is not None
        else setup_dt > (target_dt + tol_delta)
    )
    if beyond_support:
        deficit = abs(minutes_from_setup_to_target)
        base.update(
            forecast_support_status="unsupported_beyond_forecast_target",
            supports_setup=False,
            support_reason=(
                f"Arrival + setup ({setup_utc_norm}) is {deficit:g} min past the OVATION "
                f"forecast target ({edition.forecast_target_utc}); newer eligible evidence "
                f"targeting at or after setup is required."
            ),
            reassessment_note=(
                f"Next OVATION cadence update expected around {next_utc} "
                f"({next_local['iso']}); note that OVATION's typical 30-90 min lead "
                f"may still not reach {setup_utc_norm}."
            ),
        )
        return base

    # Setup is at or before forecast target (or inside documented interval).
    verified_forecast = (
        edition.driver_mode == "solar_wind"
        and edition.quality in ("good", "provisional")
        and edition.release_utc is not None
    )
    if not verified_forecast:
        missing_parts: list[str] = []
        if edition.driver_mode != "solar_wind":
            missing_parts.append("driver_mode")
        if edition.quality not in ("good", "provisional"):
            missing_parts.append("quality")
        if edition.release_utc is None:
            missing_parts.append("release_utc")
        base.update(
            forecast_support_status="unverified_forecast_mode",
            supports_setup=False,
            support_reason=(
                f"Timing covers setup, but forecast verification metadata is incomplete "
                f"({', '.join(missing_parts)})."
            ),
            reassessment_note=(
                f"Do not treat unverified mode as confirmed forecast lead; next cadence "
                f"update expected around {next_utc} ({next_local['iso']})."
            ),
        )
        return base

    if setup_dt < target_dt:
        base.update(
            forecast_support_status="supported_future_target",
            supports_setup=True,
            support_reason=(
                f"Verified solar-wind OVATION edition targets {edition.forecast_target_utc}, "
                f"{minutes_from_setup_to_target:g} min after arrival + setup ({setup_utc_norm})."
            ),
            reassessment_note=(
                f"Next cadence update expected around {next_utc} "
                f"({next_local['iso']}); instantaneous target does not guarantee "
                f"continuous auroral activity."
            ),
        )
    else:
        base.update(
            forecast_support_status="supported_at_setup",
            supports_setup=True,
            support_reason=(
                f"Verified solar-wind OVATION edition supports arrival + setup at {setup_utc_norm}."
            ),
            reassessment_note=(
                f"Next cadence update expected around {next_utc} ({next_local['iso']})."
            ),
        )
    return base


def _evaluate_site_output(
    edition: OvationEdition,
    site: ObserverSite,
    *,
    availability_status: str,
    heights_km: Sequence[float],
    horizon: HorizonProfile | None,
) -> dict[str, Any]:
    raw_reading = edition.site_readings.get(site.id)
    base_meta = {
        "site_id": site.id,
        "provider_attribution": edition.attribution,
        "provider_metric": PROVIDER_METRIC,
        "provider_metric_meaning": PROVIDER_METRIC_MEANING,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "local_visibility": "unknown",
        "observing_outcomes": {"visual": "unknown", "camera": "unknown", "telescope": "unknown"},
        "sector_basis": (
            "Geographic native cell centre on spherical Earth (6371 km), airless "
            "no refraction; assumed emission heights only; angular uncertainty unknown."
        ),
    }

    if availability_status in ("expired", "stale", "unavailable"):
        status = "expired" if availability_status == "expired" else "stale" if availability_status == "stale" else "missing"
        reason = (
            "snapshot_expired"
            if status == "expired"
            else "snapshot_stale"
            if status == "stale"
            else "edition_unavailable"
        )
        return {
            **base_meta,
            "ovation_probability_pct": None,
            "value_status": status,
            "available": False,
            "cell_latitude_deg": None,
            "cell_native_longitude_deg": None,
            "coordinate_system": "geographic",
            "reason": reason,
            "viewing_sectors": [],
            "sector_status": "unknown",
        }

    if raw_reading is None:
        return {
            **base_meta,
            "ovation_probability_pct": None,
            "value_status": "missing",
            "available": False,
            "cell_latitude_deg": None,
            "cell_native_longitude_deg": None,
            "coordinate_system": "geographic",
            "reason": "site_reading_missing",
            "viewing_sectors": [],
            "sector_status": "unknown",
        }

    sectors: list[dict[str, Any]] = []
    sector_status = "unknown"
    if (
        raw_reading.available
        and raw_reading.cell_latitude_deg is not None
        and raw_reading.cell_native_longitude_deg is not None
    ):
        sectors = compute_viewing_sectors(
            site,
            raw_reading.cell_latitude_deg,
            raw_reading.cell_native_longitude_deg,
            heights_km=heights_km,
            coordinate_system=raw_reading.coordinate_system,
            horizon=horizon,
        )
        sector_status = "computed_assumed_heights"

    return {
        **base_meta,
        "ovation_probability_pct": raw_reading.ovation_probability_pct,
        "value_status": raw_reading.value_status,
        "available": raw_reading.available,
        "cell_latitude_deg": raw_reading.cell_latitude_deg,
        "cell_native_longitude_deg": raw_reading.cell_native_longitude_deg,
        "coordinate_system": raw_reading.coordinate_system,
        "native_grid_spacing_deg": raw_reading.native_grid_spacing_deg,
        "reason": raw_reading.reason,
        "viewing_sectors": sectors,
        "sector_status": sector_status,
    }


def _select_edition(
    editions: Sequence[OvationEdition],
    decision_cutoff_utc: str,
    as_of_utc: str,
    *,
    event_id: str | None = None,
) -> dict[str, Any]:
    cutoff_dt = _parse_rfc3339(decision_cutoff_utc, "decision_cutoff_utc")
    as_of_dt = _parse_rfc3339(as_of_utc, "as_of_utc")

    eligible: list[tuple[OvationEdition, str, list[str]]] = []
    excluded: list[dict[str, Any]] = []
    late_excluded_count = 0

    for ed in editions:
        if event_id is not None and ed.event_id != event_id:
            continue
        status, reasons = _evaluate_edition_eligibility(ed, cutoff_dt, as_of_dt)
        if status == "excluded":
            if reasons[0] in ("receipt_after_cutoff", "release_after_cutoff"):
                late_excluded_count += 1
            excluded.append({
                "edition_id": ed.edition_id,
                "event_id": ed.event_id,
                "revision": ed.revision,
                "observation_utc": ed.observation_utc,
                "forecast_target_utc": ed.forecast_target_utc,
                "release_utc": ed.release_utc,
                "received_utc": ed.received_utc,
                "expires_utc": ed.expires_utc,
                "reason": reasons[0],
            })
            continue
        eligible.append((ed, status, reasons))

    if not eligible:
        return {
            "selected": None,
            "availability_status": "unavailable",
            "availability_reasons": ["no_eligible_edition"],
            "ambiguous": False,
            "excluded": excluded,
            "superseded": [],
            "late_excluded_count": late_excluded_count,
        }

    ordered = sorted(eligible, key=lambda item: item[0].tie_break_key(), reverse=True)
    top_received = _parse_rfc3339(ordered[0][0].received_utc, "received_utc")
    tied = [item for item in ordered if _parse_rfc3339(item[0].received_utc, "received_utc") == top_received]
    if len(tied) > 1 and any(item[0] != tied[0][0] for item in tied[1:]):
        return {
            "selected": None,
            "availability_status": "ambiguous",
            "availability_reasons": ["ambiguous_edition_same_receipt"],
            "ambiguous": True,
            "excluded": excluded,
            "superseded": [
                {"edition_id": item[0].edition_id, "revision": item[0].revision, "reason": "ambiguous_tie"}
                for item in tied
            ],
            "late_excluded_count": late_excluded_count,
        }

    winner, status, reasons = ordered[0]
    superseded = [
        {
            "edition_id": item[0].edition_id,
            "revision": item[0].revision,
            "received_utc": item[0].received_utc,
            "forecast_target_utc": item[0].forecast_target_utc,
            "reason": "superseded",
        }
        for item in ordered[1:]
    ]
    return {
        "selected": winner,
        "availability_status": status,
        "availability_reasons": reasons,
        "ambiguous": False,
        "excluded": excluded,
        "superseded": superseded,
        "late_excluded_count": late_excluded_count,
    }


def _edition_summary(edition: OvationEdition) -> dict[str, Any]:
    return {
        "edition_id": edition.edition_id,
        "event_id": edition.event_id,
        "provider_id": edition.provider_id,
        "revision": edition.revision,
        "revision_seq": edition.revision_seq,
        "evidence_kind": edition.evidence_kind,
        "attribution": edition.attribution,
        "observation_utc": edition.observation_utc,
        "observation_local": to_st_johns_display(edition.observation_utc),
        "forecast_target_utc": edition.forecast_target_utc,
        "forecast_target_local": to_st_johns_display(edition.forecast_target_utc),
        "release_utc": edition.release_utc,
        "received_utc": edition.received_utc,
        "source_receipt_utc": edition.source_receipt_utc,
        "expires_utc": edition.expires_utc,
        "valid_end_utc": edition.valid_end_utc,
        "cadence_minutes": edition.cadence_minutes,
        "driver_mode": edition.driver_mode,
        "quality": edition.quality,
        "zero_lead_fallback": edition.zero_lead_fallback,
        "content_sha256": edition.content_sha256,
    }


class AuroraForecastAdapter:
    """`EventAdapter` plugin planning aurora observing around OVATION validity."""

    def __init__(
        self,
        editions: Sequence[OvationEdition] = (),
        *,
        coverage_spans: Sequence[CoverageSpan] = (),
        provider_id: str = DEFAULT_PROVIDER_ID,
        evidence_kind: str = "provider",
        registered_sites: Mapping[str, ObserverSite] = PUBLIC_SITES,
        heights_km: Sequence[float] = EMISSION_HEIGHTS_KM,
        horizons: Mapping[str, HorizonProfile] | None = None,
        arrival_plus_setup_utc: str | None = None,
        validity_tolerance_minutes: float = 0.0,
    ) -> None:
        self.provider_id = _check_id(provider_id, "aurora_adapter.provider_id")
        self.categories: tuple[str, ...] = (AURORA_CATEGORY,)
        self.evidence_kind = _check_enum(evidence_kind, EVIDENCE_KINDS, "aurora_adapter.evidence_kind")
        self.registered_sites: dict[str, ObserverSite] = dict(registered_sites)
        if not heights_km:
            raise EventIndexError("invalid_heights", "At least one emission height is required.")
        self.heights_km: tuple[float, ...] = tuple(_check_finite_number(h, "height_km") for h in heights_km)
        if any(h <= 0 for h in self.heights_km):
            raise EventIndexError("invalid_height", "All emission heights must be > 0.")
        tol = _check_finite_number(validity_tolerance_minutes, "validity_tolerance_minutes")
        if tol < 0:
            raise EventIndexError("invalid_tolerance", "validity_tolerance_minutes must be >= 0.")
        self.validity_tolerance_minutes = tol
        self.arrival_plus_setup_utc = (
            _norm_utc(arrival_plus_setup_utc, "arrival_plus_setup_utc")
            if arrival_plus_setup_utc is not None
            else None
        )
        self._horizons: dict[str, HorizonProfile] = {}
        for site_id, profile in (horizons or {}).items():
            if profile.site_id != site_id:
                raise EventIndexError(
                    "horizon_site_mismatch",
                    f"Horizon key '{site_id}' does not match profile.site_id '{profile.site_id}'.",
                )
            if site_id not in self.registered_sites:
                raise EventIndexError("unknown_site", f"Horizon site '{site_id}' is not a registered public site.")
            self._horizons[site_id] = profile

        self._editions: list[OvationEdition] = []
        for ed in editions:
            self.add_edition(ed)
        self._coverage: list[CoverageSpan] = []
        for span in coverage_spans:
            self.add_coverage(span)

    def add_edition(self, edition: OvationEdition) -> None:
        if edition.evidence_kind != self.evidence_kind:
            raise EventIndexError(
                "mixed_evidence_kind",
                f"Adapter '{self.provider_id}' enforces evidence_kind='{self.evidence_kind}'; "
                f"rejected edition '{edition.edition_id}' with '{edition.evidence_kind}'.",
            )
        if edition.provider_id != self.provider_id:
            raise EventIndexError(
                "provider_mismatch",
                f"Adapter '{self.provider_id}' rejected edition from provider '{edition.provider_id}'.",
            )
        for site_id in edition.site_readings:
            if site_id not in self.registered_sites:
                raise EventIndexError(
                    "unknown_site",
                    f"Site '{site_id}' in edition '{edition.edition_id}' is not a registered public site.",
                )
        self._editions.append(edition)

    def add_coverage(self, span: CoverageSpan) -> None:
        if span.evidence_kind != self.evidence_kind:
            raise EventIndexError(
                "mixed_evidence_kind",
                f"CoverageSpan evidence_kind '{span.evidence_kind}' does not match adapter '{self.evidence_kind}'.",
            )
        if AURORA_CATEGORY not in span.categories:
            raise EventIndexError(
                "invalid_coverage_category",
                f"AuroraForecastAdapter coverage must include category '{AURORA_CATEGORY}'.",
            )
        self._coverage.append(span)

    def horizon_profile(self, site_id: str, *, as_of_utc: str) -> HorizonProfile | None:
        profile = self._horizons.get(site_id)
        if profile is None or profile.site_id != site_id:
            return None
        return profile

    def coverage(self) -> Sequence[CoverageSpan]:
        return tuple(self._coverage)

    def plan_aurora(
        self,
        *,
        site_ids: Sequence[str],
        arrival_plus_setup_utc: str,
        decision_cutoff_utc: str,
        as_of_utc: str | None = None,
        event_id: str | None = None,
        tolerance_minutes: float | None = None,
    ) -> dict[str, Any]:
        """Evaluate OVATION forecast validity and per-site aurora outputs at setup."""
        if not site_ids:
            raise EventIndexError("invalid_site_ids", "At least one registered public site ID is required.")
        for site_id in site_ids:
            if site_id not in self.registered_sites:
                raise EventIndexError("unknown_site", f"Unknown site ID '{site_id}'.")

        setup_norm = _norm_utc(arrival_plus_setup_utc, "arrival_plus_setup_utc")
        cutoff_norm = _norm_utc(decision_cutoff_utc, "decision_cutoff_utc")
        as_of_norm = _norm_utc(as_of_utc, "as_of_utc") if as_of_utc is not None else cutoff_norm
        tol = self.validity_tolerance_minutes if tolerance_minutes is None else tolerance_minutes

        selection = _select_edition(self._editions, cutoff_norm, as_of_norm, event_id=event_id)
        winner: OvationEdition | None = selection["selected"]
        avail_status: str = selection["availability_status"]

        setup_local = to_st_johns_display(setup_norm)
        cutoff_local = to_st_johns_display(cutoff_norm)

        if winner is None:
            fallback_status = "ambiguous_edition" if selection["ambiguous"] else "unavailable"
            fallback_reason = (
                "Multiple conflicting editions share the latest receipt timestamp; abstaining."
                if selection["ambiguous"]
                else "No eligible OVATION edition received at or before decision_cutoff_utc."
            )
            return {
                "version": ADAPTER_VERSION,
                "category": AURORA_CATEGORY,
                "provider_id": self.provider_id,
                "evidence_kind": self.evidence_kind,
                "display_timezone": DISPLAY_TIMEZONE,
                "decision_cutoff_utc": cutoff_norm,
                "decision_cutoff_local": cutoff_local,
                "as_of_utc": as_of_norm,
                "arrival_plus_setup_utc": setup_norm,
                "arrival_plus_setup_local": setup_local,
                "availability_status": avail_status,
                "availability_reasons": selection["availability_reasons"],
                "selected_edition": None,
                "supports_setup": False,
                "forecast_support_status": fallback_status,
                "forecast_support": {
                    "supports_setup": False,
                    "forecast_support_status": fallback_status,
                    "support_reason": fallback_reason,
                    "arrival_plus_setup_utc": setup_norm,
                    "arrival_plus_setup_local": setup_local,
                    "forecast_target_utc": None,
                    "next_update_utc": None,
                    "next_update_local": None,
                    "next_update_basis": "unavailable_no_edition",
                },
                "sites": {
                    site_id: {
                        "site_id": site_id,
                        "ovation_probability_pct": None,
                        "value_status": "missing",
                        "available": False,
                        "provider_attribution": NOAA_ATTRIBUTION,
                        "provider_metric": PROVIDER_METRIC,
                        "provider_metric_meaning": PROVIDER_METRIC_MEANING,
                        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                        "local_visibility": "unknown",
                        "observing_outcomes": {"visual": "unknown", "camera": "unknown", "telescope": "unknown"},
                        "viewing_sectors": [],
                        "sector_status": "unknown",
                        "reason": fallback_status,
                    }
                    for site_id in site_ids
                },
                "selection_audit": {
                    "excluded_editions": selection["excluded"],
                    "superseded_editions": selection["superseded"],
                    "late_excluded_count": selection["late_excluded_count"],
                },
                "silent_fallback_permitted": False,
                "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            }

        support = evaluate_setup_support(
            winner,
            setup_norm,
            cutoff_norm,
            as_of_utc=as_of_norm,
            tolerance_minutes=tol,
        )
        # If the selected edition is expired/stale/unavailable, it cannot support setup.
        if avail_status != "current":
            support = {
                **support,
                "supports_setup": False,
                "contemporaneous_at_setup": False,
                "forecast_support_status": "unavailable",
                "support_reason": (
                    f"Latest eligible edition is '{avail_status}' "
                    f"({', '.join(selection['availability_reasons'])}); silent fallback prohibited."
                ),
            }

        site_outputs = {
            site_id: _evaluate_site_output(
                winner,
                self.registered_sites[site_id],
                availability_status=avail_status,
                heights_km=self.heights_km,
                horizon=self._horizons.get(site_id),
            )
            for site_id in site_ids
        }

        return {
            "version": ADAPTER_VERSION,
            "category": AURORA_CATEGORY,
            "provider_id": self.provider_id,
            "evidence_kind": winner.evidence_kind,
            "display_timezone": DISPLAY_TIMEZONE,
            "decision_cutoff_utc": cutoff_norm,
            "decision_cutoff_local": cutoff_local,
            "as_of_utc": as_of_norm,
            "arrival_plus_setup_utc": setup_norm,
            "arrival_plus_setup_local": setup_local,
            "availability_status": avail_status,
            "availability_reasons": selection["availability_reasons"],
            "selected_edition": _edition_summary(winner),
            "supports_setup": support["supports_setup"],
            "forecast_support_status": support["forecast_support_status"],
            "forecast_support": support,
            "sites": site_outputs,
            "selection_audit": {
                "excluded_editions": selection["excluded"],
                "superseded_editions": selection["superseded"],
                "late_excluded_count": selection["late_excluded_count"],
            },
            "silent_fallback_permitted": False,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }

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
        """Yield `EventEdition` records conforming to `event_index.py`."""
        req_start = _parse_rfc3339(start_utc, "start_utc")
        req_end = _parse_rfc3339(end_utc, "end_utc")
        cutoff_dt = _parse_rfc3339(decision_cutoff_utc, "decision_cutoff_utc")
        as_of_dt = _parse_rfc3339(as_of_utc, "as_of_utc")

        out: list[EventEdition] = []
        for ed in self._editions:
            if plan_kind not in ed.plan_kinds:
                continue
            v_start_str = ed.forecast_target_utc
            v_end_str = ed.valid_end_utc or ed.forecast_target_utc
            v_start_dt = _parse_rfc3339(v_start_str, "forecast_target_utc")
            v_end_dt = _parse_rfc3339(v_end_str, "valid_end_utc")
            if not _interval_overlaps(req_start, req_end, v_start_dt, v_end_dt):
                continue

            avail_status, _reasons = _evaluate_edition_eligibility(ed, cutoff_dt, as_of_dt)
            setup_ref = self.arrival_plus_setup_utc
            forecast_support = (
                evaluate_setup_support(
                    ed,
                    setup_ref,
                    decision_cutoff_utc,
                    as_of_utc=as_of_utc,
                    tolerance_minutes=self.validity_tolerance_minutes,
                )
                if setup_ref is not None
                else None
            )
            if forecast_support is not None and avail_status != "current":
                forecast_support = {
                    **forecast_support,
                    "supports_setup": False,
                    "contemporaneous_at_setup": False,
                    "forecast_support_status": "unavailable",
                }

            site_plans: dict[str, Any] = {}
            sky_tracks: dict[str, tuple[SkyPoint, ...]] = {}
            for site_id in site_ids:
                site = self.registered_sites.get(site_id)
                if site is None:
                    continue
                site_eval = _evaluate_site_output(
                    ed,
                    site,
                    availability_status=avail_status,
                    heights_km=self.heights_km,
                    horizon=self._horizons.get(site_id),
                )
                site_plans[site_id] = site_eval
                # Populate primary emission-height SkyPoint only when a valid cell exists.
                sectors = site_eval["viewing_sectors"]
                if sectors and sectors[0]["azimuth_deg"] is not None:
                    az = float(sectors[0]["azimuth_deg"]) % 360.0
                    alt = float(sectors[0]["altitude_deg"])
                    if -90.0 <= alt <= 90.0:
                        sky_tracks[site_id] = (SkyPoint(ed.forecast_target_utc, az, alt),)

            obs_local = to_st_johns_display(ed.observation_utc)
            tgt_local = to_st_johns_display(ed.forecast_target_utc)
            next_dt, next_utc = _next_cadence_update(
                _parse_rfc3339(ed.observation_utc, "observation_utc"),
                max(cutoff_dt, as_of_dt),
                ed.cadence_minutes,
            )
            next_local = to_st_johns_display(next_utc)

            metadata: dict[str, Any] = {
                **dict(ed.metadata),
                "adapter_version": ADAPTER_VERSION,
                "observation_utc": ed.observation_utc,
                "observation_local": obs_local,
                "forecast_target_utc": ed.forecast_target_utc,
                "forecast_target_local": tgt_local,
                "cadence_minutes": ed.cadence_minutes,
                "driver_mode": ed.driver_mode,
                "quality": ed.quality,
                "zero_lead_fallback": ed.zero_lead_fallback or ed.driver_mode == "kp_fallback",
                "next_update_utc": next_utc,
                "next_update_local": next_local,
                "next_update_basis": "edition_cadence_estimate_not_sla",
                "provider_metric": PROVIDER_METRIC,
                "provider_metric_meaning": PROVIDER_METRIC_MEANING,
                "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                "silent_fallback_permitted": False,
                "heights_km": list(self.heights_km),
                "site_plans": site_plans,
            }
            if forecast_support is not None:
                metadata["forecast_support"] = forecast_support
                metadata["supports_setup"] = forecast_support["supports_setup"]
                metadata["forecast_support_status"] = forecast_support["forecast_support_status"]

            out.append(
                EventEdition(
                    event_id=ed.event_id,
                    title=f"NOAA SWPC OVATION aurora forecast ({ed.revision})",
                    summary=(
                        f"OVATION model grid observed {ed.observation_utc} targeting "
                        f"{ed.forecast_target_utc} ({tgt_local['iso']}); "
                        f"mode={ed.driver_mode}."
                    ),
                    category=AURORA_CATEGORY,
                    provider_id=ed.provider_id,
                    provider_edition=ed.edition_id,
                    revision=ed.revision,
                    revision_seq=ed.revision_seq,
                    release_utc=ed.release_utc,
                    received_utc=ed.received_utc,
                    valid_start_utc=v_start_str,
                    valid_end_utc=v_end_str,
                    expires_utc=ed.expires_utc,
                    evidence_kind=ed.evidence_kind,
                    target_id="aurora-oval",
                    tags=("aurora", "ovation", "swpc", ed.driver_mode, ed.evidence_kind),
                    site_ids=tuple(sorted(self.registered_sites.keys())),
                    content_sha256=ed.content_sha256,
                    attribution=ed.attribution,
                    attribution_note=PROVIDER_METRIC_MEANING,
                    sky_tracks=sky_tracks,
                    plan_kinds=ed.plan_kinds,
                    metadata=metadata,
                )
            )
        return out


def load_retained_ovation_edition(
    *,
    cache_path: Path = CAMPAIGN_CACHE,
    target_utc: str = "2026-12-22T16:25:00Z",
    cutoff_utc: str = "2026-12-22T15:10:00Z",
    site_ids: Sequence[str] = ("st-johns", "whitbourne"),
    now: datetime | None = None,
) -> OvationEdition | None:
    """Read a retained local SWPC OVATION snapshot without network access.

    Preserves native zero intensity (`native_zero`, `available=True`), missing
    `release_utc=None`, unknown `driver_mode="unknown"`, and `quality=None`.
    Returns `None` if cache is missing, unreadable, or expired — never falls
    back to synthetic fixtures.
    """
    read_now = datetime.now(timezone.utc) if now is None else now
    try:
        cache = ImmutableReader(cache_path)
    except (OSError, TypeError, ValueError):
        return None

    readings: dict[str, SiteOvationReading] = {}
    ref_forecast = None
    for site_id in site_ids:
        if site_id not in PUBLIC_SITES:
            continue
        try:
            fc = retained_town_forecast(cache, site_id, target_utc, cutoff_utc, now=read_now)
        except (OSError, sqlite3.Error, CacheError, ValueError, KeyError, StopIteration):
            fc = None
        if fc is None:
            continue
        if ref_forecast is None:
            ref_forecast = fc
        if fc.cell is not None:
            readings[site_id] = ovation_reading_from_raw(
                site_id,
                fc.cell.native_intensity,
                cell_latitude_deg=fc.cell.latitude_deg,
                cell_native_longitude_deg=fc.cell.native_longitude_deg,
            )
        else:
            readings[site_id] = ovation_reading_from_raw(site_id, None, reason="missing_cell")

    if ref_forecast is None:
        return None

    ed = ref_forecast.edition
    return OvationEdition(
        edition_id=f"retained-{ed.revision[:12]}",
        event_id=DEFAULT_EVENT_ID,
        provider_id=DEFAULT_PROVIDER_ID,
        revision=ed.revision[:12],
        revision_seq=1,
        observation_utc=ref_forecast.observed_utc,
        forecast_target_utc=ref_forecast.valid_start_utc,
        release_utc=ed.release_utc,  # Remains None when provider omits release time.
        received_utc=ed.complete_receipt_utc,
        source_receipt_utc=ed.source_receipt_utc,
        expires_utc=ed.expires_utc,
        cadence_minutes=DEFAULT_CADENCE_MINUTES,
        driver_mode=ref_forecast.mode,
        quality=ref_forecast.quality,
        zero_lead_fallback=False,
        evidence_kind="retained",
        attribution=ed.attribution or NOAA_ATTRIBUTION,
        content_sha256=ed.revision if _SHA256_RE.fullmatch(ed.revision) else None,
        site_readings=readings,
        metadata={"source_cache_product": ed.source, "retained_evidence_label": ed.evidence},
    )


def build_replay_aurora_fixture(
    *,
    arrival_plus_setup_utc: str = "2026-12-23T23:10:00Z",
    heights_km: Sequence[float] = EMISSION_HEIGHTS_KM,
    horizons: Mapping[str, HorizonProfile] | None = None,
) -> AuroraForecastAdapter:
    """Build a clearly labeled `simulation` adapter for offline #833 replay tests.

    NOT real NOAA provider data. Exercises:
    - Edition 1 (received `20:58Z`, before `21:00Z` cutoff): targets `22:00Z`,
      St. John's has native zero (`0`, available=True), Whitbourne is missing
      (`None`, available=False). Cannot support `23:10Z` setup.
    - Edition 2 (received `21:05Z`, after `21:00Z` cutoff, before `21:10Z`):
      targets `23:15Z`, St. John's has `35` (positive), Whitbourne has native
      zero (`0`, available=True). Supports `23:10Z` setup only after `21:05Z`.
    """
    ed1 = OvationEdition(
        edition_id="sim-ov-20261223-2200",
        event_id=DEFAULT_EVENT_ID,
        provider_id=DEFAULT_PROVIDER_ID,
        revision="sim-r1",
        revision_seq=1,
        observation_utc="2026-12-23T20:50:00Z",
        forecast_target_utc="2026-12-23T22:00:00Z",
        release_utc="2026-12-23T20:55:00Z",
        received_utc="2026-12-23T20:58:00Z",
        expires_utc="2026-12-24T20:58:00Z",
        cadence_minutes=5,
        driver_mode="solar_wind",
        quality="good",
        zero_lead_fallback=False,
        evidence_kind="simulation",
        site_readings={
            "st-johns": ovation_reading_from_raw(
                "st-johns",
                0,
                cell_latitude_deg=53.0,
                cell_native_longitude_deg=307.0,
            ),
            "whitbourne": ovation_reading_from_raw(
                "whitbourne",
                None,
                reason="simulated_missing_cell",
            ),
        },
        metadata={"synthetic_fixture": True, "issue": "833"},
    )
    ed2 = OvationEdition(
        edition_id="sim-ov-20261223-2315",
        event_id=DEFAULT_EVENT_ID,
        provider_id=DEFAULT_PROVIDER_ID,
        revision="sim-r2",
        revision_seq=2,
        observation_utc="2026-12-23T21:00:00Z",
        forecast_target_utc="2026-12-23T23:15:00Z",
        release_utc="2026-12-23T21:02:00Z",
        received_utc="2026-12-23T21:05:00Z",
        expires_utc="2026-12-24T21:05:00Z",
        cadence_minutes=5,
        driver_mode="solar_wind",
        quality="good",
        zero_lead_fallback=False,
        evidence_kind="simulation",
        site_readings={
            "st-johns": ovation_reading_from_raw(
                "st-johns",
                35,
                cell_latitude_deg=53.0,
                cell_native_longitude_deg=307.0,
            ),
            "whitbourne": ovation_reading_from_raw(
                "whitbourne",
                0,
                cell_latitude_deg=53.0,
                cell_native_longitude_deg=306.0,
            ),
        },
        metadata={"synthetic_fixture": True, "issue": "833"},
    )
    span = CoverageSpan(
        provider_id=DEFAULT_PROVIDER_ID,
        categories=(AURORA_CATEGORY,),
        start_utc="2026-12-23T21:00:00Z",
        end_utc="2026-12-24T04:00:00Z",
        site_ids=("st-johns", "whitbourne"),
        evidence_kind="simulation",
        release_utc="2026-12-23T20:55:00Z",
        received_utc="2026-12-23T20:58:00Z",
        expires_utc="2026-12-24T20:58:00Z",
        note="Synthetic M6.2.6 (#833) replay coverage; NOT provider observations.",
    )
    return AuroraForecastAdapter(
        editions=(ed1, ed2),
        coverage_spans=(span,),
        provider_id=DEFAULT_PROVIDER_ID,
        evidence_kind="simulation",
        heights_km=heights_km,
        horizons=horizons,
        arrival_plus_setup_utc=arrival_plus_setup_utc,
    )
