"""Site-specific solar and lunar eclipse EventAdapter for Avalon (M6.2.3 / #830).

Implements an `EventAdapter` plugin conforming to `event_index.py`
(`category="eclipse"`) that ingests:
- Published per-site solar local circumstances (or NASA/USNO-style Besselian
  elements evaluated per observer site with WGS84 geocentric coordinates).
- Published lunar eclipse contact tables paired with site-matched Moon
  altitude/azimuth tracks and/or explicit local moonset/moonrise instants.
- Merged M5 `eclipse_geometry.py` (`SolarTrack`, `LunarPhases`, `MoonTrack`)
  records via direct bridge helpers.

Scientific and safety guarantees (ADR 0001, ADR 0002, issue #830):
- UTC joins everywhere; `America/St_Johns` display on every contact/interval;
  explicit `release_utc`, `received_utc`, `valid_start_utc`, `valid_end_utc`,
  and `expires_utc` with strict decision-cutoff exclusion.
- Verbatim source contact precision preserved (`utc`, `precision_seconds`,
  trailing fractional digits never stripped or rounded away).
- **No totality inheritance:** a partial solar site NEVER receives `C2`, `C3`,
  `has_totality=True`, or a naked-eye totality window even when the global
  event or another site in the catalogue experiences totality.
- **Lunar moonset/moonrise clipping:** contacts after local moonset or before
  local moonrise are retained verbatim and marked `visible=False` with
  `after_moonset` / `before_moonrise` / `below_horizon` / `terrain_obstructed`;
  visible intervals are clipped cleanly at local moonset/moonrise (and optional
  site `HorizonProfile`).
- **Mandatory NASA solar viewing safety notice:** attached to every solar
  eclipse edition and every solar site circumstance, never omitted.
- **Zero silent fixture fallback:** an adapter enforces a single declared
  `evidence_kind` and never borrows another site's geometry or falls back to
  synthetic fixtures on missing, stale, or expired inputs.
- **No uncalibrated probability claims:** `probability_claim_status = "none"`.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
import re
from typing import Any, Mapping, Sequence

from .eclipse_geometry import (
    LunarPhases,
    MoonTrack,
    SolarTrack,
    _obscuration,
    eclipse_sky,
)
from .event_geometry import FRAME, EventSpec, ObserverSite, PUBLIC_SITES, Provenance
from .event_index import (
    CoverageSpan,
    EventEdition,
    EventIndex,
    EventIndexError,
    HorizonProfile,
    SkyPoint,
    _compass_label,
    _interpolate_azimuth,
    _parse_rfc3339,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PLAN_KINDS,
    _ID_RE,
    _SHA256_RE,
    _SITE_ID_RE,
    _format_utc,
    to_st_johns_display,
)


ADAPTER_VERSION = "avalon-eclipse-adapter/v1"
ECLIPSE_CATEGORY = "eclipse"

SOLAR_CONTACT_CODES: tuple[str, ...] = ("C1", "C2", "MAX", "C3", "C4")
LUNAR_CONTACT_CODES: tuple[str, ...] = ("P1", "U1", "U2", "MAX", "U3", "U4", "P4")
SOLAR_PHASES: tuple[str, ...] = ("total", "annular", "hybrid", "partial", "none", "unknown")
LUNAR_PHASES: tuple[str, ...] = ("total", "partial", "penumbral", "none", "unknown")

# WGS84 ellipsoid constants for Besselian topocentric evaluation
_WGS84_A_M = 6_378_137.0
_WGS84_F = 1.0 / 298.257223563
_WGS84_E2 = _WGS84_F * (2.0 - _WGS84_F)
_SIDEREAL_RATIO = 1.00273790935

_VERBATIM_RFC3339_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?(Z|z|([+-])(\d{2}):(\d{2}))$"
)
_EPOCH_UTC = datetime(1970, 1, 1, tzinfo=timezone.utc)

# Mandatory NASA solar viewing & optical safety warning (never omitted on solar eclipses).
_NASA_SOLAR_SAFETY_BASE: dict[str, Any] = {
    "required": True,
    "severity": "critical",
    "source": "NASA Solar Eclipse Viewing Safety",
    "reference_url": "https://science.nasa.gov/eclipses/safety/",
    "iso_filter_standard": "ISO 12312-2",
    "optical_warning": (
        "Never view the Sun through a camera lens, telescope, binoculars, or any "
        "other optical device without a dedicated solar filter securely mounted "
        "over the front of the optics. Viewing through unfiltered optics while "
        "wearing eclipse glasses causes immediate severe eye injury."
    ),
    "partial_phase_warning": (
        "Never look directly at the uneclipsed or partially eclipsed Sun without "
        "safe solar viewing glasses (ISO 12312-2) or an indirect viewing method."
    ),
}


def solar_safety_notice(phase: str = "unknown", *, is_global: bool = False) -> dict[str, Any]:
    """Return a fresh mandatory NASA solar viewing safety notice dict."""
    notice = deepcopy(_NASA_SOLAR_SAFETY_BASE)
    if is_global:
        notice["scope"] = "global_event"
        notice["naked_eye_safe_during_event"] = False
        notice["message"] = (
            "WARNING (NASA Solar Eclipse Safety): Never look directly at the Sun "
            "without ISO 12312-2 certified solar eclipse glasses or a proper solar "
            "viewer. Do not use unfiltered cameras, telescopes, or binoculars. "
            "Brief naked-eye viewing is safe ONLY inside the path of totality "
            "during complete totality (between C2 and C3), NEVER at a partial site "
            "or during any partial phase."
        )
    elif phase == "total":
        notice["scope"] = "site_total"
        notice["naked_eye_safe_during_event"] = "totality_only_c2_to_c3"
        notice["partial_phases_safe"] = False
        notice["message"] = (
            "WARNING (NASA Solar Eclipse Safety): Use ISO 12312-2 certified solar "
            "eclipse glasses or dedicated front-mounted optical solar filters for "
            "all partial phases (C1 to C2 and C3 to C4). Brief naked-eye viewing "
            "is safe ONLY during complete totality between local C2 and C3."
        )
    elif phase == "annular":
        notice["scope"] = "site_annular"
        notice["naked_eye_safe_during_event"] = False
        notice["partial_phases_safe"] = False
        notice["message"] = (
            "WARNING (NASA Solar Eclipse Safety): Annular eclipses have NO safe "
            "naked-eye phase. Use ISO 12312-2 certified solar eclipse glasses or "
            "dedicated front-mounted optical solar filters throughout C1 to C4."
        )
    elif phase == "partial":
        notice["scope"] = "site_partial"
        notice["naked_eye_safe_during_event"] = False
        notice["partial_phases_safe"] = False
        notice["message"] = (
            "WARNING (NASA Solar Eclipse Safety): This site experiences ONLY a "
            "partial solar eclipse — there is NO totality and NO safe naked-eye "
            "phase. Use ISO 12312-2 certified solar eclipse glasses or dedicated "
            "front-mounted optical solar filters for the entire eclipse (C1 to C4)."
        )
    else:
        notice["scope"] = f"site_{phase}"
        notice["naked_eye_safe_during_event"] = False
        notice["partial_phases_safe"] = False
        notice["message"] = (
            "WARNING (NASA Solar Eclipse Safety): Never look directly at the Sun "
            "without ISO 12312-2 certified solar eclipse glasses or dedicated "
            "front-mounted optical solar filters."
        )
    return notice


def _check_id(value: Any, label: str, pattern: re.Pattern[str] = _ID_RE) -> str:
    if type(value) is not str or not value or not pattern.fullmatch(value):
        raise EventIndexError("invalid_id", f"'{label}' must be a valid bounded identifier.")
    return value


def _check_enum(value: Any, allowed: tuple[str, ...], label: str) -> str:
    if type(value) is not str or value not in allowed:
        raise EventIndexError("invalid_enum", f"'{label}' must be one of: {', '.join(allowed)}.")
    return value


def _preserve_utc_string(value: str, label: str = "timestamp") -> tuple[str, datetime, int]:
    """Validate RFC 3339 offset timestamp and return `(verbatim_utc_z, dt, frac_digits)`.

    Preserves exact fractional-second digits (including trailing zeros) when the
    input is already in UTC (`Z`/`z`) or after shifting an explicit offset.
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


def _format_utc_with_precision(dt: datetime, precision_seconds: float) -> str:
    """Format a UTC datetime preserving the requested precision without losing precision."""
    utc_dt = dt.astimezone(timezone.utc)
    if precision_seconds >= 1.0:
        # Never discard subsecond precision if dt actually carries nonzero microseconds.
        if utc_dt.microsecond == 0:
            return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        return _format_utc(utc_dt)
    digits = min(6, max(1, int(math.ceil(-math.log10(precision_seconds) - 1e-12))))
    total_us = int(round(utc_dt.microsecond / (10 ** (6 - digits)))) * (10 ** (6 - digits))
    if total_us >= 1_000_000:
        utc_dt = utc_dt + timedelta(seconds=1)
        total_us -= 1_000_000
    base = utc_dt.strftime("%Y-%m-%dT%H:%M:%S")
    frac = f"{total_us:06d}"[:digits]
    return f"{base}.{frac}Z"


def _infer_precision_seconds(frac_digits: int) -> float:
    if frac_digits <= 0:
        return 1.0
    return 10.0 ** (-frac_digits)


def _display_with_precision(verbatim_utc: str, dt: datetime, frac_digits: int) -> dict[str, Any]:
    """Build America/St_Johns display preserving exact fractional-second digits."""
    display = to_st_johns_display(_format_utc(dt))
    if frac_digits > 0:
        local_dt = dt.astimezone(display_zone())
        base = local_dt.strftime("%Y-%m-%dT%H:%M:%S")
        frac = f"{local_dt.microsecond:06d}"[:frac_digits]
        display = {
            **display,
            "local_iso_verbatim": f"{base}.{frac}{display['offset']}",
            "utc_verbatim": verbatim_utc,
        }
    return display


def display_zone():
    from .observing_plan import DISPLAY_ZONE
    return DISPLAY_ZONE


def _norm_nullable_utc(value: str | None, label: str) -> str | None:
    if value is None:
        return None
    verbatim, _dt, _digits = _preserve_utc_string(value, label)
    return verbatim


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


@dataclass(frozen=True)
class ContactPoint:
    """Single dated eclipse contact preserving source precision verbatim."""

    code: str
    utc: str
    precision_seconds: float | None = None
    uncertainty_seconds: float | None = None
    altitude_deg: float | None = None
    azimuth_deg: float | None = None
    position_angle_deg: float | None = None
    zenith_angle_deg: float | None = None
    visible: bool | None = None
    visibility_reason: str | None = None
    source_time_scale: str = "UTC"
    raw_source_time: str | None = None

    def __post_init__(self) -> None:
        valid_codes = set(SOLAR_CONTACT_CODES) | set(LUNAR_CONTACT_CODES)
        if self.code not in valid_codes:
            raise EventIndexError("invalid_contact_code", f"Unknown eclipse contact code '{self.code}'.")
        verbatim, _dt, frac_digits = _preserve_utc_string(self.utc, f"contact({self.code}).utc")
        object.__setattr__(self, "utc", verbatim)
        prec = self.precision_seconds
        if prec is None:
            prec = _infer_precision_seconds(frac_digits)
        else:
            prec = _check_positive_finite(prec, f"contact({self.code}).precision_seconds")
        object.__setattr__(self, "precision_seconds", prec)
        object.__setattr__(
            self,
            "uncertainty_seconds",
            _check_positive_finite(self.uncertainty_seconds, f"contact({self.code}).uncertainty_seconds", allow_zero=True),
        )
        object.__setattr__(
            self,
            "altitude_deg",
            _check_finite_range(self.altitude_deg, -90.0, 90.0, f"contact({self.code}).altitude_deg"),
        )
        if self.azimuth_deg is not None:
            az = _check_finite_range(self.azimuth_deg, 0.0, 360.0, f"contact({self.code}).azimuth_deg")
            assert az is not None
            object.__setattr__(self, "azimuth_deg", az % 360.0)
        if self.position_angle_deg is not None:
            pa = _check_finite_range(self.position_angle_deg, 0.0, 360.0, f"contact({self.code}).position_angle_deg")
            assert pa is not None
            object.__setattr__(self, "position_angle_deg", pa % 360.0)
        object.__setattr__(
            self,
            "zenith_angle_deg",
            _check_finite_range(self.zenith_angle_deg, -180.0, 180.0, f"contact({self.code}).zenith_angle_deg"),
        )
        if self.visible is not None and type(self.visible) is not bool:
            raise EventIndexError("invalid_boolean", f"contact({self.code}).visible must be bool or None.")

    def to_dict(self) -> dict[str, Any]:
        verbatim, dt, frac_digits = _preserve_utc_string(self.utc, f"contact({self.code}).utc")
        return {
            "code": self.code,
            "utc": verbatim,
            "local": _display_with_precision(verbatim, dt, frac_digits),
            "precision_seconds": self.precision_seconds,
            "uncertainty_seconds": self.uncertainty_seconds,
            "altitude_deg": round(self.altitude_deg, 3) if self.altitude_deg is not None else None,
            "azimuth_deg": round(self.azimuth_deg, 3) if self.azimuth_deg is not None else None,
            "compass": _compass_label(self.azimuth_deg) if self.azimuth_deg is not None else None,
            "position_angle_deg": round(self.position_angle_deg, 3) if self.position_angle_deg is not None else None,
            "zenith_angle_deg": round(self.zenith_angle_deg, 3) if self.zenith_angle_deg is not None else None,
            "visible": self.visible,
            "visibility_reason": self.visibility_reason,
            "source_time_scale": self.source_time_scale,
            "raw_source_time": self.raw_source_time,
        }


@dataclass(frozen=True)
class EclipseProvenance:
    """Explicit ADR 0001 / ADR 0002 provenance attached to an eclipse record edition."""

    provider_id: str
    provider_edition: str
    revision: str
    evidence_kind: str
    release_utc: str | None = None
    received_utc: str | None = None
    expires_utc: str | None = None
    revision_seq: int = 0
    source_url: str | None = None
    source_date: str | None = None
    delta_t_seconds: float | None = None
    native_time_scale: str = "UTC"
    limb_model: str | None = None
    frame: str = FRAME
    content_sha256: str | None = None
    attribution: str | None = None
    attribution_note: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.provider_id, "provenance.provider_id")
        if type(self.provider_edition) is not str or not self.provider_edition.strip():
            raise EventIndexError("invalid_edition", "EclipseProvenance provider_edition must be non-empty.")
        if type(self.revision) is not str or not self.revision.strip():
            raise EventIndexError("invalid_revision", "EclipseProvenance revision must be non-empty.")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "provenance.evidence_kind")
        if type(self.revision_seq) is not int or self.revision_seq < 0:
            raise EventIndexError("invalid_revision_seq", "revision_seq must be a non-negative integer.")
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "provenance.release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "provenance.received_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "provenance.expires_utc"))
        if self.content_sha256 is not None:
            if type(self.content_sha256) is not str or not _SHA256_RE.fullmatch(self.content_sha256):
                raise EventIndexError("invalid_sha256", "content_sha256 must be a 64-character lowercase hex digest.")
        if self.delta_t_seconds is not None:
            if type(self.delta_t_seconds) not in (int, float) or not math.isfinite(self.delta_t_seconds):
                raise EventIndexError("invalid_number", "delta_t_seconds must be finite.")
        if self.source_date is None:
            anchor = self.release_utc or self.received_utc
            if anchor is not None:
                object.__setattr__(self, "source_date", anchor[:10])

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

    def source_dates(self, valid_start_utc: str, valid_end_utc: str) -> dict[str, Any]:
        return {
            "source_date": self.source_date or valid_start_utc[:10],
            "release_utc": self.release_utc,
            "received_utc": self.received_utc,
            "valid_start_utc": valid_start_utc,
            "valid_end_utc": valid_end_utc,
            "expires_utc": self.expires_utc,
            "native_time_scale": self.native_time_scale,
            "delta_t_seconds": self.delta_t_seconds,
            "limb_model": self.limb_model,
            "source_url": self.source_url,
        }


@dataclass(frozen=True)
class SolarSiteCircumstances:
    """Published or computed solar eclipse local circumstances for a single site.

    Invariant: A partial site MUST NEVER contain C2/C3 contacts or assert totality.
    """

    event_id: str
    site_id: str
    phase: str
    contacts: Mapping[str, ContactPoint] = field(default_factory=dict)
    magnitude: float | None = None
    obscuration_fraction: float | None = None
    central_duration_seconds: float | None = None
    partial_duration_seconds: float | None = None
    height_m: float | None = None
    height_datum: str | None = None
    grazing: bool = False
    limb_model: str | None = None
    source_precision_seconds: float | None = None
    missing_reasons: tuple[str, ...] = ()
    note: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.event_id, "solar_site.event_id")
        _check_id(self.site_id, "solar_site.site_id", _SITE_ID_RE)
        _check_enum(self.phase, SOLAR_PHASES, "solar_site.phase")
        for code, cp in self.contacts.items():
            if code not in SOLAR_CONTACT_CODES:
                raise EventIndexError("invalid_contact_code", f"Invalid solar contact code '{code}'.")
            if not isinstance(cp, ContactPoint) or cp.code != code:
                raise EventIndexError("invalid_contact", f"Contact '{code}' must be a ContactPoint with matching code.")
        # CRITICAL INVARIANT: partial/none sites MUST NEVER inherit totality or annularity!
        if self.phase == "partial":
            if "C2" in self.contacts or "C3" in self.contacts:
                raise EventIndexError(
                    "partial_site_cannot_have_central_contacts",
                    f"Partial solar eclipse site '{self.site_id}' cannot include C2/C3 central contacts.",
                )
            if self.central_duration_seconds is not None and self.central_duration_seconds > 0:
                raise EventIndexError(
                    "partial_site_cannot_have_central_duration",
                    f"Partial solar eclipse site '{self.site_id}' cannot have positive central duration.",
                )
            object.__setattr__(self, "central_duration_seconds", None)
        if self.phase == "none":
            if any(c in self.contacts for c in ("C1", "C2", "MAX", "C3", "C4")):
                raise EventIndexError(
                    "none_site_cannot_have_contacts",
                    f"Non-eclipse site '{self.site_id}' cannot include solar eclipse contacts.",
                )
            object.__setattr__(self, "central_duration_seconds", None)
            object.__setattr__(self, "partial_duration_seconds", None)
        if self.magnitude is not None:
            _check_positive_finite(self.magnitude, "solar_site.magnitude", allow_zero=True)
        if self.obscuration_fraction is not None:
            _check_finite_range(self.obscuration_fraction, 0.0, 1.0, "solar_site.obscuration_fraction")
        _check_positive_finite(self.central_duration_seconds, "solar_site.central_duration_seconds", allow_zero=True)
        _check_positive_finite(self.partial_duration_seconds, "solar_site.partial_duration_seconds", allow_zero=True)
        _check_positive_finite(self.source_precision_seconds, "solar_site.source_precision_seconds")
        object.__setattr__(self, "contacts", dict(self.contacts))

    @property
    def has_totality(self) -> bool:
        return self.phase == "total" and "C2" in self.contacts and "C3" in self.contacts

    @property
    def has_annularity(self) -> bool:
        return self.phase == "annular" and "C2" in self.contacts and "C3" in self.contacts


@dataclass(frozen=True)
class SolarBesselianElements:
    """Polynomial Besselian elements for computing site-specific solar contacts.

    Follows the NASA GSFC / Meeus sign convention where:
    - `t` is in decimal hours from `t0_utc` (UTC, converted using `delta_t_seconds`).
    - `l2 < 0` on the fundamental plane denotes a total eclipse cone; `l2 > 0`
      denotes an annular cone.
    - `mu_deg` is the Greenwich ephemeris hour angle in degrees.
    """

    event_id: str
    t0_utc: str
    valid_start_utc: str
    valid_end_utc: str
    x: tuple[float, ...]
    y: tuple[float, ...]
    d_deg: tuple[float, ...]
    l1: tuple[float, ...]
    l2: tuple[float, ...]
    mu_deg: tuple[float, ...]
    tan_f1: float
    tan_f2: float
    delta_t_seconds: float = 0.0
    global_type: str = "total"
    precision_seconds: float = 0.1
    contact_uncertainty_seconds: float | None = None
    limb_model: str | None = None
    sample_step_seconds: float = 30.0

    def __post_init__(self) -> None:
        _check_id(self.event_id, "besselian.event_id")
        object.__setattr__(self, "t0_utc", _preserve_utc_string(self.t0_utc, "besselian.t0_utc")[0])
        s_utc, s_dt, _ = _preserve_utc_string(self.valid_start_utc, "besselian.valid_start_utc")
        e_utc, e_dt, _ = _preserve_utc_string(self.valid_end_utc, "besselian.valid_end_utc")
        if s_dt >= e_dt:
            raise EventIndexError("invalid_interval", "Besselian valid_start_utc must be < valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", s_utc)
        object.__setattr__(self, "valid_end_utc", e_utc)
        for name in ("x", "y", "d_deg", "l1", "l2", "mu_deg"):
            coeffs = getattr(self, name)
            if not coeffs or not all(type(c) in (int, float) and math.isfinite(c) for c in coeffs):
                raise EventIndexError("invalid_besselian", f"Besselian polynomial '{name}' must be non-empty finite floats.")
        for name in ("tan_f1", "tan_f2"):
            val = getattr(self, name)
            if type(val) not in (int, float) or not math.isfinite(val) or val <= 0:
                raise EventIndexError("invalid_besselian", f"Besselian '{name}' must be positive and finite.")
        if type(self.delta_t_seconds) not in (int, float) or not math.isfinite(self.delta_t_seconds):
            raise EventIndexError("invalid_besselian", "delta_t_seconds must be finite.")
        _check_enum(self.global_type, ("total", "annular", "hybrid", "partial"), "besselian.global_type")
        _check_positive_finite(self.precision_seconds, "besselian.precision_seconds")
        _check_positive_finite(self.contact_uncertainty_seconds, "besselian.contact_uncertainty_seconds", allow_zero=True)
        _check_positive_finite(self.sample_step_seconds, "besselian.sample_step_seconds")


def _poly(coeffs: tuple[float, ...], t: float) -> float:
    total = 0.0
    power = 1.0
    for c in coeffs:
        total += c * power
        power *= t
    return total


def _geocentric_observer(site: ObserverSite) -> tuple[float, float]:
    """Return WGS84 `(rho_sin_phi_prime, rho_cos_phi_prime)` in Earth radii."""
    lat_rad = math.radians(site.latitude_deg)
    sin_lat = math.sin(lat_rad)
    cos_lat = math.cos(lat_rad)
    u = math.atan((1.0 - _WGS84_F) * math.tan(lat_rad))
    height_ratio = site.height_m / _WGS84_A_M
    rho_sin = (1.0 - _WGS84_F) * math.sin(u) + height_ratio * sin_lat
    rho_cos = math.cos(u) + height_ratio * cos_lat
    return rho_sin, rho_cos


def _eval_besselian_at(
    elements: SolarBesselianElements,
    t_hours: float,
    site: ObserverSite,
    rho_sin: float,
    rho_cos: float,
) -> dict[str, float]:
    """Evaluate local shadow geometry and topocentric Sun alt/az at `t_hours` from `t0_utc`."""
    x = _poly(elements.x, t_hours)
    y = _poly(elements.y, t_hours)
    d_rad = math.radians(_poly(elements.d_deg, t_hours))
    l1 = _poly(elements.l1, t_hours)
    l2 = _poly(elements.l2, t_hours)
    mu_deg = _poly(elements.mu_deg, t_hours)

    # Local hour angle (west-positive) in degrees from UT instant
    h_deg = mu_deg + site.longitude_deg - _SIDEREAL_RATIO * (elements.delta_t_seconds / 240.0)
    h_rad = math.radians(h_deg)
    sin_h = math.sin(h_rad)
    cos_h = math.cos(h_rad)
    sin_d = math.sin(d_rad)
    cos_d = math.cos(d_rad)

    xi = rho_cos * sin_h
    eta = rho_sin * cos_d - rho_cos * cos_h * sin_d
    zeta = rho_sin * sin_d + rho_cos * cos_h * cos_d

    local_l1 = l1 - zeta * elements.tan_f1
    local_l2 = l2 - zeta * elements.tan_f2
    u = x - xi
    v = y - eta
    delta = math.hypot(u, v)

    lat_rad = math.radians(site.latitude_deg)
    sin_phi = math.sin(lat_rad)
    cos_phi = math.cos(lat_rad)
    sin_alt = max(-1.0, min(1.0, sin_phi * sin_d + cos_phi * cos_d * cos_h))
    alt_deg = math.degrees(math.asin(sin_alt))
    az_east = -cos_d * sin_h
    az_north = sin_d * cos_phi - cos_d * sin_phi * cos_h
    az_deg = math.degrees(math.atan2(az_east, az_north)) % 360.0
    pa_deg = math.degrees(math.atan2(u, v)) % 360.0

    return {
        "u": u,
        "v": v,
        "delta": delta,
        "l1": local_l1,
        "l2": local_l2,
        "zeta": zeta,
        "alt_deg": alt_deg,
        "az_deg": az_deg,
        "pa_deg": pa_deg,
    }


def _bisect_root(func, a: float, b: float, *, tol_hours: float = 1e-7) -> float:
    fa = func(a)
    fb = func(b)
    if fa == 0.0:
        return a
    if fb == 0.0:
        return b
    lo, hi = a, b
    flo = fa
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if hi - lo <= tol_hours:
            return mid
        fmid = func(mid)
        if fmid == 0.0:
            return mid
        if (flo < 0.0) == (fmid < 0.0):
            lo, flo = mid, fmid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _golden_min(func, a: float, b: float, *, tol_hours: float = 1e-7) -> tuple[float, float]:
    phi = (math.sqrt(5.0) - 1.0) / 2.0
    lo, hi = a, b
    c = hi - phi * (hi - lo)
    d = lo + phi * (hi - lo)
    fc, fd = func(c), func(d)
    for _ in range(90):
        if hi - lo <= tol_hours:
            break
        if fc < fd:
            hi, d, fd = d, c, fc
            c = hi - phi * (hi - lo)
            fc = func(c)
        else:
            lo, c, fc = c, d, fd
            d = lo + phi * (hi - lo)
            fd = func(d)
    t_best = 0.5 * (lo + hi)
    return t_best, func(t_best)


def _classify_alt_against_horizon(
    alt_deg: float,
    az_deg: float,
    horizon: HorizonProfile | None,
    site_id: str,
    *,
    is_lunar: bool = False,
    altitude_uncertainty_deg: float = 0.0,
) -> tuple[bool | None, str]:
    """Classify a single body altitude against 0° mathematical and optional site horizon."""
    # Check local terrain horizon first when present and matched to this site.
    if horizon is not None and horizon.site_id == site_id and horizon.sectors:
        min_h, max_h, _src, gaps = horizon.bounds_at(az_deg)
        if min_h is None:
            if alt_deg < -altitude_uncertainty_deg:
                return False, "below_horizon"
            return None, "horizon_unknown"
        if alt_deg < -altitude_uncertainty_deg:
            return False, "below_horizon"
        if alt_deg < min_h - altitude_uncertainty_deg:
            return False, "terrain_obstructed"
        if max_h is not None and alt_deg <= max_h + altitude_uncertainty_deg:
            return None, "below_horizon_uncertainty"
        if gaps:
            return None, "horizon_unknown"
        return True, "above_horizon"

    # Mathematical horizon (0°) only — used when no site-specific terrain profile is provided.
    if altitude_uncertainty_deg > 0.0:
        if alt_deg < -altitude_uncertainty_deg:
            return False, "below_horizon"
        if alt_deg <= altitude_uncertainty_deg:
            return None, "below_horizon_uncertainty"
        return True, "above_horizon"
    if alt_deg < 0.0:
        return False, "below_horizon"
    return True, "above_horizon"


def solve_solar_besselian(
    elements: SolarBesselianElements,
    site: ObserverSite,
    *,
    horizon: HorizonProfile | None = None,
) -> SolarSiteCircumstances:
    """Compute site-specific solar eclipse local circumstances from Besselian elements.

    Guarantees that a site outside the umbral/antumbral cone receives
    `phase="partial"` with NO `C2` or `C3` contacts — never inheriting totality.
    """
    t0_dt = _parse_rfc3339(elements.t0_utc, "besselian.t0_utc")
    s_dt = _parse_rfc3339(elements.valid_start_utc, "besselian.valid_start_utc")
    e_dt = _parse_rfc3339(elements.valid_end_utc, "besselian.valid_end_utc")
    t_start = (s_dt - t0_dt).total_seconds() / 3600.0
    t_end = (e_dt - t0_dt).total_seconds() / 3600.0
    step_h = elements.sample_step_seconds / 3600.0

    rho_sin, rho_cos = _geocentric_observer(site)

    def eval_at(t_h: float) -> dict[str, float]:
        return _eval_besselian_at(elements, t_h, site, rho_sin, rho_cos)

    # Coarse grid scan over valid window
    samples: list[tuple[float, dict[str, float]]] = []
    t_cur = t_start
    while t_cur < t_end:
        samples.append((t_cur, eval_at(t_cur)))
        t_cur += step_h
    samples.append((t_end, eval_at(t_end)))

    # Find partial contact crossings (delta - L1 == 0)
    def f_ext(t_h: float) -> float:
        st = eval_at(t_h)
        return st["delta"] - st["l1"]

    def f_int(t_h: float) -> float:
        st = eval_at(t_h)
        return st["delta"] - abs(st["l2"])

    ext_roots: list[float] = []
    for (ta, sa), (tb, sb) in zip(samples, samples[1:]):
        fa = sa["delta"] - sa["l1"]
        fb = sb["delta"] - sb["l1"]
        if fa == 0.0:
            ext_roots.append(ta)
        elif (fa < 0.0) != (fb < 0.0):
            ext_roots.append(_bisect_root(f_ext, ta, tb))

    # Minimum separation over full window
    best_idx = min(range(len(samples)), key=lambda i: samples[i][1]["delta"])
    lo_min = samples[max(0, best_idx - 1)][0]
    hi_min = samples[min(len(samples) - 1, best_idx + 1)][0]
    t_max, delta_max = _golden_min(lambda t_h: eval_at(t_h)["delta"], lo_min, hi_min)
    st_max = eval_at(t_max)

    if delta_max >= st_max["l1"]:
        return SolarSiteCircumstances(
            event_id=elements.event_id,
            site_id=site.id,
            phase="none",
            contacts={},
            magnitude=0.0,
            obscuration_fraction=0.0,
            height_m=site.height_m,
            height_datum=site.height_datum,
            limb_model=elements.limb_model,
            source_precision_seconds=elements.precision_seconds,
            note="No solar eclipse overlap computed at this site.",
        )

    c1_h = ext_roots[0] if len(ext_roots) >= 1 else None
    c4_h = ext_roots[-1] if len(ext_roots) >= 2 else None

    # Central contact check STRICTLY at THIS site's local separation & L2!
    int_roots: list[float] = []
    for (ta, sa), (tb, sb) in zip(samples, samples[1:]):
        fa = sa["delta"] - abs(sa["l2"])
        fb = sb["delta"] - abs(sb["l2"])
        if fa == 0.0:
            int_roots.append(ta)
        elif (fa < 0.0) != (fb < 0.0):
            int_roots.append(_bisect_root(f_int, ta, tb))
    # Catch very brief central eclipses narrower than sample_step_seconds around t_max.
    if not int_roots and delta_max < abs(st_max["l2"]):
        if f_int(lo_min) > 0.0 and f_int(hi_min) > 0.0:
            int_roots = [
                _bisect_root(f_int, lo_min, t_max),
                _bisect_root(f_int, t_max, hi_min),
            ]

    c2_h: float | None = None
    c3_h: float | None = None
    if delta_max < abs(st_max["l2"]) and len(int_roots) >= 2:
        c2_h = int_roots[0]
        c3_h = int_roots[-1]
        phase = "total" if st_max["l2"] < 0.0 else "annular"
    else:
        phase = "partial"

    def _make_contact(code: str, t_h: float) -> ContactPoint:
        dt = t0_dt + timedelta(seconds=t_h * 3600.0)
        st = eval_at(t_h)
        vis, reason = _classify_alt_against_horizon(st["alt_deg"], st["az_deg"], horizon, site.id)
        return ContactPoint(
            code=code,
            utc=_format_utc_with_precision(dt, elements.precision_seconds),
            precision_seconds=elements.precision_seconds,
            uncertainty_seconds=elements.contact_uncertainty_seconds,
            altitude_deg=st["alt_deg"],
            azimuth_deg=st["az_deg"],
            position_angle_deg=st["pa_deg"],
            visible=vis,
            visibility_reason=reason,
            source_time_scale="UTC_from_Besselian",
        )

    contacts: dict[str, ContactPoint] = {}
    if c1_h is not None:
        contacts["C1"] = _make_contact("C1", c1_h)
    if phase in ("total", "annular") and c2_h is not None and c3_h is not None:
        contacts["C2"] = _make_contact("C2", c2_h)
    contacts["MAX"] = _make_contact("MAX", t_max)
    if phase in ("total", "annular") and c2_h is not None and c3_h is not None:
        contacts["C3"] = _make_contact("C3", c3_h)
    if c4_h is not None:
        contacts["C4"] = _make_contact("C4", c4_h)

    denom = st_max["l1"] + st_max["l2"]
    if denom > 0.0:
        magnitude = max(0.0, (st_max["l1"] - st_max["delta"]) / denom)
        r_sun = denom / 2.0
        r_moon = (st_max["l1"] - st_max["l2"]) / 2.0
        obsc = _obscuration(r_sun, max(0.0, r_moon), st_max["delta"]) if r_moon > 0 else 0.0
    else:
        magnitude = None
        obsc = None

    partial_dur = (c4_h - c1_h) * 3600.0 if (c1_h is not None and c4_h is not None and c4_h > c1_h) else None
    central_dur = (
        (c3_h - c2_h) * 3600.0
        if (phase in ("total", "annular") and c2_h is not None and c3_h is not None and c3_h > c2_h)
        else None
    )

    return SolarSiteCircumstances(
        event_id=elements.event_id,
        site_id=site.id,
        phase=phase,
        contacts=contacts,
        magnitude=round(magnitude, 6) if magnitude is not None else None,
        obscuration_fraction=round(obsc, 6) if obsc is not None else None,
        central_duration_seconds=round(central_dur, 4) if central_dur is not None else None,
        partial_duration_seconds=round(partial_dur, 4) if partial_dur is not None else None,
        height_m=site.height_m,
        height_datum=site.height_datum,
        limb_model=elements.limb_model,
        source_precision_seconds=elements.precision_seconds,
        missing_reasons=() if (c1_h is not None and c4_h is not None) else ("incomplete_c1_c4_window",),
    )


@dataclass(frozen=True)
class SolarEclipseRecord:
    """Complete dated edition of a solar eclipse (global metadata + per-site data)."""

    event_id: str
    title: str
    global_phase: str
    valid_start_utc: str
    valid_end_utc: str
    provenance: EclipseProvenance
    summary: str = ""
    site_circumstances: Mapping[str, SolarSiteCircumstances] = field(default_factory=dict)
    besselian_elements: SolarBesselianElements | None = None
    distant_event: bool = True
    weather_required: bool = False
    saros: int | None = None
    gamma: float | None = None
    tags: tuple[str, ...] = ("eclipse", "solar")
    plan_kinds: tuple[str, ...] = PLAN_KINDS

    def __post_init__(self) -> None:
        _check_id(self.event_id, "solar_record.event_id")
        if type(self.title) is not str or not self.title.strip():
            raise EventIndexError("invalid_title", "SolarEclipseRecord title must be non-empty.")
        _check_enum(self.global_phase, SOLAR_PHASES, "solar_record.global_phase")
        s_utc, s_dt, _ = _preserve_utc_string(self.valid_start_utc, "solar_record.valid_start_utc")
        e_utc, e_dt, _ = _preserve_utc_string(self.valid_end_utc, "solar_record.valid_end_utc")
        if s_dt > e_dt:
            raise EventIndexError("invalid_interval", "SolarEclipseRecord valid_start_utc must be <= valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", s_utc)
        object.__setattr__(self, "valid_end_utc", e_utc)
        for site_id, sc in self.site_circumstances.items():
            _check_id(site_id, "solar_record.site_circumstances.key", _SITE_ID_RE)
            if sc.site_id != site_id or sc.event_id != self.event_id:
                raise EventIndexError(
                    "site_mismatch",
                    f"SolarSiteCircumstances for '{site_id}' does not match event/site keys.",
                )
        for pk in self.plan_kinds:
            _check_enum(pk, PLAN_KINDS, "solar_record.plan_kinds[]")
        object.__setattr__(self, "site_circumstances", dict(self.site_circumstances))


@dataclass(frozen=True)
class LunarEclipseRecord:
    """Complete dated edition of a lunar eclipse with per-site Moon horizon tracks."""

    event_id: str
    title: str
    global_phase: str
    valid_start_utc: str
    valid_end_utc: str
    contacts: Mapping[str, ContactPoint]
    provenance: EclipseProvenance
    summary: str = ""
    umbral_magnitude: float | None = None
    penumbral_magnitude: float | None = None
    moon_tracks: Mapping[str, tuple[SkyPoint, ...]] = field(default_factory=dict)
    site_moon_events: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    altitude_uncertainty_deg: float = 0.0
    distant_event: bool = True
    weather_required: bool = False
    saros: int | None = None
    gamma: float | None = None
    tags: tuple[str, ...] = ("eclipse", "lunar")
    plan_kinds: tuple[str, ...] = PLAN_KINDS

    def __post_init__(self) -> None:
        _check_id(self.event_id, "lunar_record.event_id")
        if type(self.title) is not str or not self.title.strip():
            raise EventIndexError("invalid_title", "LunarEclipseRecord title must be non-empty.")
        _check_enum(self.global_phase, LUNAR_PHASES, "lunar_record.global_phase")
        s_utc, s_dt, _ = _preserve_utc_string(self.valid_start_utc, "lunar_record.valid_start_utc")
        e_utc, e_dt, _ = _preserve_utc_string(self.valid_end_utc, "lunar_record.valid_end_utc")
        if s_dt > e_dt:
            raise EventIndexError("invalid_interval", "LunarEclipseRecord valid_start_utc must be <= valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", s_utc)
        object.__setattr__(self, "valid_end_utc", e_utc)
        if not self.contacts:
            raise EventIndexError("missing_contacts", "LunarEclipseRecord requires at least one contact.")
        for code, cp in self.contacts.items():
            if code not in LUNAR_CONTACT_CODES:
                raise EventIndexError("invalid_contact_code", f"Invalid lunar contact code '{code}'.")
            if not isinstance(cp, ContactPoint) or cp.code != code:
                raise EventIndexError("invalid_contact", f"Contact '{code}' must be a ContactPoint with matching code.")
        _check_positive_finite(self.altitude_uncertainty_deg, "lunar_record.altitude_uncertainty_deg", allow_zero=True)
        for site_id, track in self.moon_tracks.items():
            _check_id(site_id, "lunar_record.moon_tracks.key", _SITE_ID_RE)
            if not isinstance(track, (tuple, list)):
                raise EventIndexError("invalid_track", f"moon_tracks[{site_id}] must be a sequence of SkyPoint.")
        for site_id, ev in self.site_moon_events.items():
            _check_id(site_id, "lunar_record.site_moon_events.key", _SITE_ID_RE)
            allowed_keys = {"moonrise_utc", "moonset_utc"}
            extra = set(ev.keys()) - allowed_keys
            if extra:
                raise EventIndexError("unexpected_field", f"site_moon_events[{site_id}] unexpected key(s): {sorted(extra)}.")
            for k, v in ev.items():
                _preserve_utc_string(v, f"site_moon_events[{site_id}].{k}")
        for pk in self.plan_kinds:
            _check_enum(pk, PLAN_KINDS, "lunar_record.plan_kinds[]")
        object.__setattr__(self, "contacts", dict(self.contacts))
        object.__setattr__(self, "moon_tracks", {k: tuple(v) for k, v in self.moon_tracks.items()})
        object.__setattr__(self, "site_moon_events", {k: dict(v) for k, v in self.site_moon_events.items()})


# ---------------------------------------------------------------------------
# Horizon / Moonset / Moonrise interpolation & clipping helpers
# ---------------------------------------------------------------------------

def _interp_track(
    ordered: Sequence[tuple[datetime, SkyPoint]],
    target_dt: datetime,
) -> tuple[float, float] | None:
    """Linearly interpolate `(alt_deg, az_deg)` at `target_dt` if inside track support."""
    if not ordered:
        return None
    if len(ordered) == 1:
        dt0, pt0 = ordered[0]
        if target_dt == dt0:
            return pt0.altitude_deg, pt0.azimuth_deg
        return None
    if target_dt < ordered[0][0] or target_dt > ordered[-1][0]:
        return None
    for (dt0, pt0), (dt1, pt1) in zip(ordered, ordered[1:]):
        if dt0 <= target_dt <= dt1:
            span = (dt1 - dt0).total_seconds()
            if span == 0.0:
                return pt0.altitude_deg, pt0.azimuth_deg
            frac = (target_dt - dt0).total_seconds() / span
            alt = pt0.altitude_deg + frac * (pt1.altitude_deg - pt0.altitude_deg)
            az = _interpolate_azimuth(pt0.azimuth_deg, pt1.azimuth_deg, frac)
            return alt, az
    return None


def _find_horizon_crossings(
    ordered: Sequence[tuple[datetime, SkyPoint]],
    *,
    horizon: HorizonProfile | None,
    site_id: str,
) -> tuple[list[tuple[datetime, float, str]], list[tuple[datetime, datetime, str]]]:
    """Return `(crossings, visible_spans)` for a Moon altitude track.

    - `crossings`: list of `(instant_dt, azimuth_deg, kind)` where `kind` is
      `'moonrise'` (ascending) or `'moonset'` (descending).
    - `visible_spans`: contiguous `(start_dt, end_dt, reason)` where Moon is
      strictly above the local horizon (0° or terrain `min_altitude_deg`).
    """
    if len(ordered) < 2:
        if len(ordered) == 1:
            dt0, pt0 = ordered[0]
            vis, reason = _classify_alt_against_horizon(pt0.altitude_deg, pt0.azimuth_deg, horizon, site_id)
            if vis is True:
                return [], [(dt0, dt0, reason)]
        return [], []

    def eff_limit(pt: SkyPoint) -> float | None:
        if horizon is not None and horizon.site_id == site_id and horizon.sectors:
            min_h, _max_h, _src, gaps = horizon.bounds_at(pt.azimuth_deg)
            if min_h is None or gaps:
                return None
            return max(0.0, min_h)
        return 0.0

    crossings: list[tuple[datetime, float, str]] = []
    spans: list[tuple[datetime, datetime, str]] = []
    open_start: datetime | None = None

    for (dt0, pt0), (dt1, pt1) in zip(ordered, ordered[1:]):
        lim0 = eff_limit(pt0)
        lim1 = eff_limit(pt1)
        if lim0 is None or lim1 is None:
            # Never interpolate across unknown horizon gaps.
            if open_start is not None:
                spans.append((open_start, dt0, "above_horizon"))
                open_start = None
            continue
        m0 = pt0.altitude_deg - lim0
        m1 = pt1.altitude_deg - lim1
        span_s = (dt1 - dt0).total_seconds()
        if span_s <= 0.0:
            continue

        if m0 >= 0.0 and m1 >= 0.0:
            if open_start is None:
                open_start = dt0
        elif m0 >= 0.0 and m1 < 0.0:
            frac = m0 / (m0 - m1)
            cross_dt = dt0 + timedelta(seconds=span_s * frac)
            cross_az = _interpolate_azimuth(pt0.azimuth_deg, pt1.azimuth_deg, frac)
            crossings.append((cross_dt, cross_az, "moonset"))
            start = open_start if open_start is not None else dt0
            if start < cross_dt:
                spans.append((start, cross_dt, "above_horizon"))
            open_start = None
        elif m0 < 0.0 and m1 >= 0.0:
            frac = (-m0) / (m1 - m0)
            cross_dt = dt0 + timedelta(seconds=span_s * frac)
            cross_az = _interpolate_azimuth(pt0.azimuth_deg, pt1.azimuth_deg, frac)
            crossings.append((cross_dt, cross_az, "moonrise"))
            open_start = cross_dt
        else:
            if open_start is not None:
                spans.append((open_start, dt0, "above_horizon"))
                open_start = None

    if open_start is not None:
        end_dt = ordered[-1][0]
        if open_start < end_dt:
            spans.append((open_start, end_dt, "above_horizon"))
    return crossings, spans


def _build_interval_dict(
    start_dt: datetime,
    end_dt: datetime,
    *,
    clipped_at_moonset: bool = False,
    clipped_at_moonrise: bool = False,
    precision_seconds: float | None = None,
) -> dict[str, Any]:
    s_utc = _format_utc(start_dt) if precision_seconds is None else _format_utc_with_precision(start_dt, precision_seconds)
    e_utc = _format_utc(end_dt) if precision_seconds is None else _format_utc_with_precision(end_dt, precision_seconds)
    s_local = to_st_johns_display(_format_utc(start_dt))
    e_local = to_st_johns_display(_format_utc(end_dt))
    return {
        "start_utc": s_utc,
        "end_utc": e_utc,
        "duration_seconds": round((end_dt - start_dt).total_seconds(), 6),
        "start_local": s_local,
        "end_local": e_local,
        "crosses_local_midnight": s_local["local_date"] != e_local["local_date"],
        "clipped_at_moonset": clipped_at_moonset,
        "clipped_at_moonrise": clipped_at_moonrise,
    }


def _evaluate_solar_site(
    record: SolarEclipseRecord,
    site_id: str,
    registered_sites: Mapping[str, ObserverSite],
    horizon: HorizonProfile | None,
    evidence_kind: str,
) -> dict[str, Any]:
    """Build serialized per-site solar circumstances with mandatory safety notice."""
    source_dates = record.provenance.source_dates(record.valid_start_utc, record.valid_end_utc)
    if site_id not in registered_sites:
        return {
            "event_id": record.event_id,
            "site_id": site_id,
            "eclipse_kind": "solar",
            "status": "unknown",
            "phase": "unknown",
            "has_totality": False,
            "has_annularity": False,
            "contacts": {},
            "magnitude": None,
            "obscuration_fraction": None,
            "central_duration_seconds": None,
            "partial_duration_seconds": None,
            "visible_intervals": [],
            "missing_reasons": ["unknown_site"],
            "safety_notice": solar_safety_notice("unknown"),
            "evidence_kind": evidence_kind,
            "source_dates": source_dates,
            "display_timezone": DISPLAY_TIMEZONE,
        }

    site = registered_sites[site_id]
    sc: SolarSiteCircumstances | None = record.site_circumstances.get(site_id)
    if sc is None and record.besselian_elements is not None:
        sc = solve_solar_besselian(record.besselian_elements, site, horizon=horizon)

    if sc is None:
        # Strict site isolation: missing site NEVER borrows another site's contacts!
        return {
            "event_id": record.event_id,
            "site_id": site_id,
            "eclipse_kind": "solar",
            "status": "unknown",
            "phase": "unknown",
            "has_totality": False,
            "has_annularity": False,
            "contacts": {},
            "magnitude": None,
            "obscuration_fraction": None,
            "central_duration_seconds": None,
            "partial_duration_seconds": None,
            "visible_intervals": [],
            "missing_reasons": ["missing_site_circumstances"],
            "safety_notice": solar_safety_notice("unknown"),
            "evidence_kind": evidence_kind,
            "source_dates": source_dates,
            "display_timezone": DISPLAY_TIMEZONE,
        }

    # Verify observer elevation/datum when declared by the source record.
    if (
        sc.height_m is not None
        and abs(sc.height_m - site.height_m) > 1e-6
    ) or (
        sc.height_datum is not None
        and sc.height_datum != site.height_datum
    ):
        return {
            "event_id": record.event_id,
            "site_id": site_id,
            "eclipse_kind": "solar",
            "status": "unavailable",
            "phase": "unknown",
            "has_totality": False,
            "has_annularity": False,
            "contacts": {},
            "magnitude": None,
            "obscuration_fraction": None,
            "central_duration_seconds": None,
            "partial_duration_seconds": None,
            "visible_intervals": [],
            "missing_reasons": ["observer_elevation_or_datum_mismatch"],
            "safety_notice": solar_safety_notice("unknown"),
            "evidence_kind": evidence_kind,
            "source_dates": source_dates,
            "display_timezone": DISPLAY_TIMEZONE,
        }

    # Enforce strict partial-site isolation at serialization time as well.
    contacts_out: dict[str, dict[str, Any] | None] = {}
    for code in SOLAR_CONTACT_CODES:
        if sc.phase == "partial" and code in ("C2", "C3"):
            contacts_out[code] = None
            continue
        cp = sc.contacts.get(code)
        if cp is None:
            contacts_out[code] = None
            continue
        # If altitude is present and caller didn't pre-classify visibility, check horizon.
        if cp.visible is None and cp.altitude_deg is not None and cp.azimuth_deg is not None:
            vis, reason = _classify_alt_against_horizon(cp.altitude_deg, cp.azimuth_deg, horizon, site_id)
            cp = ContactPoint(
                code=cp.code,
                utc=cp.utc,
                precision_seconds=cp.precision_seconds,
                uncertainty_seconds=cp.uncertainty_seconds,
                altitude_deg=cp.altitude_deg,
                azimuth_deg=cp.azimuth_deg,
                position_angle_deg=cp.position_angle_deg,
                zenith_angle_deg=cp.zenith_angle_deg,
                visible=vis,
                visibility_reason=reason,
                source_time_scale=cp.source_time_scale,
                raw_source_time=cp.raw_source_time,
            )
        contacts_out[code] = cp.to_dict()

    has_totality = sc.phase == "total" and contacts_out.get("C2") is not None and contacts_out.get("C3") is not None
    has_annularity = sc.phase == "annular" and contacts_out.get("C2") is not None and contacts_out.get("C3") is not None
    central_dur = sc.central_duration_seconds if (has_totality or has_annularity) else None

    below_horizon_contacts = [
        code for code in SOLAR_CONTACT_CODES
        if contacts_out.get(code) is not None and contacts_out[code]["visible"] is False
    ]

    vis_intervals: list[dict[str, Any]] = []
    if sc.phase != "none" and contacts_out.get("C1") and contacts_out.get("C4"):
        c1_raw = contacts_out["C1"]
        c4_raw = contacts_out["C4"]
        assert c1_raw is not None and c4_raw is not None
        if c1_raw["visible"] is not False or c4_raw["visible"] is not False:
            c1_dt = _parse_rfc3339(c1_raw["utc"], "C1.utc")
            c4_dt = _parse_rfc3339(c4_raw["utc"], "C4.utc")
            if c1_dt < c4_dt:
                vis_intervals.append(_build_interval_dict(c1_dt, c4_dt))

    if sc.phase == "none":
        status = "not_visible"
    elif sc.phase == "unknown":
        status = "unknown"
    elif sc.missing_reasons and "grazing-limb-contacts-unsupported" in sc.missing_reasons:
        status = "unresolved"
    else:
        status = "ok"

    return {
        "event_id": record.event_id,
        "site_id": site_id,
        "eclipse_kind": "solar",
        "status": status,
        "phase": sc.phase,
        "has_totality": has_totality,
        "has_annularity": has_annularity,
        "contacts": contacts_out,
        "below_horizon_contacts": below_horizon_contacts,
        "magnitude": sc.magnitude,
        "obscuration_fraction": sc.obscuration_fraction,
        "central_duration_seconds": central_dur,
        "partial_duration_seconds": sc.partial_duration_seconds,
        "grazing": sc.grazing,
        "limb_model": sc.limb_model or record.provenance.limb_model,
        "source_precision_seconds": sc.source_precision_seconds,
        "visible_intervals": vis_intervals,
        "missing_reasons": list(sc.missing_reasons),
        "note": sc.note,
        "safety_notice": solar_safety_notice(sc.phase),
        "evidence_kind": evidence_kind,
        "source_dates": source_dates,
        "display_timezone": DISPLAY_TIMEZONE,
    }


def _evaluate_lunar_site(
    record: LunarEclipseRecord,
    site_id: str,
    registered_sites: Mapping[str, ObserverSite],
    horizon: HorizonProfile | None,
    evidence_kind: str,
) -> dict[str, Any]:
    """Build serialized per-site lunar circumstances with exact moonset/moonrise clipping."""
    source_dates = record.provenance.source_dates(record.valid_start_utc, record.valid_end_utc)
    if site_id not in registered_sites:
        return {
            "event_id": record.event_id,
            "site_id": site_id,
            "eclipse_kind": "lunar",
            "status": "unknown",
            "phase": "unknown",
            "contacts": {},
            "visible_intervals": [],
            "phase_visibility": {},
            "moonset_utc": None,
            "moonrise_utc": None,
            "clipped_at_moonset": False,
            "clipped_at_moonrise": False,
            "missing_reasons": ["unknown_site"],
            "evidence_kind": evidence_kind,
            "source_dates": source_dates,
            "display_timezone": DISPLAY_TIMEZONE,
        }

    # Resolve ordered event bounds from contacts (never dropping any published contact!)
    contact_dts: dict[str, datetime] = {
        code: _parse_rfc3339(cp.utc, f"contact({code}).utc")
        for code, cp in record.contacts.items()
    }
    outer_start_dt = min(contact_dts.values())
    outer_end_dt = max(contact_dts.values())

    raw_track = record.moon_tracks.get(site_id)
    ordered_track: list[tuple[datetime, SkyPoint]] = (
        sorted(
            ((_parse_rfc3339(pt.valid_utc, "sky_point.valid_utc"), pt) for pt in raw_track),
            key=lambda row: row[0],
        )
        if raw_track
        else []
    )
    moon_events = record.site_moon_events.get(site_id, {})
    explicit_moonset_raw = moon_events.get("moonset_utc")
    explicit_moonrise_raw = moon_events.get("moonrise_utc")
    explicit_moonset_dt = _parse_rfc3339(explicit_moonset_raw, "moonset_utc") if explicit_moonset_raw else None
    explicit_moonrise_dt = _parse_rfc3339(explicit_moonrise_raw, "moonrise_utc") if explicit_moonrise_raw else None

    has_track = bool(ordered_track)
    has_explicit_events = explicit_moonset_dt is not None or explicit_moonrise_dt is not None
    missing_reasons: list[str] = []

    moonset_utc_out: str | None = explicit_moonset_raw
    moonrise_utc_out: str | None = explicit_moonrise_raw
    derived_spans: list[tuple[datetime, datetime]] = []

    if has_track:
        crossings, vis_spans = _find_horizon_crossings(ordered_track, horizon=horizon, site_id=site_id)
        for cross_dt, _az, kind in crossings:
            if kind == "moonset" and explicit_moonset_dt is None and moonset_utc_out is None:
                moonset_utc_out = _format_utc(cross_dt)
                explicit_moonset_dt = cross_dt
            if kind == "moonrise" and explicit_moonrise_dt is None and moonrise_utc_out is None:
                moonrise_utc_out = _format_utc(cross_dt)
                explicit_moonrise_dt = cross_dt
        derived_spans = [(s, e) for s, e, _r in vis_spans]
    elif has_explicit_events:
        # Construct horizon interval from explicit published moonrise/moonset.
        s_bound = explicit_moonrise_dt if explicit_moonrise_dt is not None else outer_start_dt
        e_bound = explicit_moonset_dt if explicit_moonset_dt is not None else outer_end_dt
        if s_bound < e_bound:
            derived_spans = [(s_bound, e_bound)]
        else:
            # Handle moonset occurring before moonrise (two disjoint spans: up until moonset, then rises after moonrise)
            if outer_start_dt < e_bound:
                derived_spans.append((outer_start_dt, e_bound))
            if s_bound < outer_end_dt:
                derived_spans.append((s_bound, outer_end_dt))
    else:
        missing_reasons.append("missing_site_moon_track_and_moonset")

    # Determine per-contact visibility & retain verbatim precision!
    contacts_out: dict[str, dict[str, Any]] = {}
    for code in LUNAR_CONTACT_CODES:
        cp = record.contacts.get(code)
        if cp is None:
            continue
        c_dt = contact_dts[code]
        alt_deg = cp.altitude_deg
        az_deg = cp.azimuth_deg
        vis: bool | None = cp.visible
        reason: str | None = cp.visibility_reason

        if has_track:
            interp = _interp_track(ordered_track, c_dt)
            if interp is not None:
                alt_deg, az_deg = interp
                vis, base_reason = _classify_alt_against_horizon(
                    alt_deg,
                    az_deg,
                    horizon,
                    site_id,
                    is_lunar=True,
                    altitude_uncertainty_deg=record.altitude_uncertainty_deg,
                )
                if vis is False:
                    if explicit_moonset_dt is not None and c_dt > explicit_moonset_dt and base_reason == "below_horizon":
                        reason = "after_moonset"
                    elif explicit_moonrise_dt is not None and c_dt < explicit_moonrise_dt and base_reason == "below_horizon":
                        reason = "before_moonrise"
                    else:
                        reason = base_reason
                else:
                    reason = base_reason
            else:
                vis = None
                reason = "outside_moon_track_support"
        elif has_explicit_events:
            # Classify strictly against explicit published moonset/moonrise.
            after_set = explicit_moonset_dt is not None and c_dt > explicit_moonset_dt
            before_rise = explicit_moonrise_dt is not None and c_dt < explicit_moonrise_dt
            if explicit_moonrise_dt is not None and explicit_moonset_dt is not None:
                if explicit_moonrise_dt <= explicit_moonset_dt:
                    if before_rise:
                        vis, reason = False, "before_moonrise"
                    elif after_set:
                        vis, reason = False, "after_moonset"
                    else:
                        vis, reason = True, "above_horizon"
                else:
                    # Moon sets first, then rises later in the window.
                    if explicit_moonset_dt < c_dt < explicit_moonrise_dt:
                        vis, reason = False, "after_moonset"
                    else:
                        vis, reason = True, "above_horizon"
            elif after_set:
                vis, reason = False, "after_moonset"
            elif before_rise:
                vis, reason = False, "before_moonrise"
            else:
                vis, reason = True, "above_horizon"
        else:
            vis = None
            reason = "horizon_unknown"

        enriched = ContactPoint(
            code=cp.code,
            utc=cp.utc,  # verbatim source precision preserved!
            precision_seconds=cp.precision_seconds,
            uncertainty_seconds=cp.uncertainty_seconds,
            altitude_deg=alt_deg,
            azimuth_deg=az_deg,
            position_angle_deg=cp.position_angle_deg,
            zenith_angle_deg=cp.zenith_angle_deg,
            visible=vis,
            visibility_reason=reason,
            source_time_scale=cp.source_time_scale,
            raw_source_time=cp.raw_source_time,
        )
        contacts_out[code] = enriched.to_dict()

    # Clip [outer_start_dt, outer_end_dt] to local horizon visibility spans!
    clipped_at_moonset = False
    clipped_at_moonrise = False
    visible_intervals: list[dict[str, Any]] = []
    if derived_spans:
        for s_span, e_span in derived_spans:
            clip_s = max(outer_start_dt, s_span)
            clip_e = min(outer_end_dt, e_span)
            if clip_s < clip_e:
                at_set = explicit_moonset_dt is not None and clip_e == explicit_moonset_dt and outer_end_dt > explicit_moonset_dt
                at_rise = explicit_moonrise_dt is not None and clip_s == explicit_moonrise_dt and outer_start_dt < explicit_moonrise_dt
                if at_set:
                    clipped_at_moonset = True
                if at_rise:
                    clipped_at_moonrise = True
                visible_intervals.append(
                    _build_interval_dict(clip_s, clip_e, clipped_at_moonset=at_set, clipped_at_moonrise=at_rise)
                )

    # Per-phase clipped visibility (penumbral P1-P4, partial U1-U4, total U2-U3)
    phase_pairs = (("penumbral", "P1", "P4"), ("partial", "U1", "U4"), ("total", "U2", "U3"))
    phase_visibility: dict[str, dict[str, Any]] = {}
    for pname, start_code, end_code in phase_pairs:
        if start_code not in contact_dts or end_code not in contact_dts:
            continue
        p_s, p_e = contact_dts[start_code], contact_dts[end_code]
        p_vis_intervals: list[dict[str, Any]] = []
        p_clipped_set = False
        p_clipped_rise = False
        if derived_spans:
            for s_span, e_span in derived_spans:
                cs = max(p_s, s_span)
                ce = min(p_e, e_span)
                if cs < ce:
                    at_set = explicit_moonset_dt is not None and ce == explicit_moonset_dt and p_e > explicit_moonset_dt
                    at_rise = explicit_moonrise_dt is not None and cs == explicit_moonrise_dt and p_s < explicit_moonrise_dt
                    p_clipped_set = p_clipped_set or at_set
                    p_clipped_rise = p_clipped_rise or at_rise
                    p_vis_intervals.append(
                        _build_interval_dict(cs, ce, clipped_at_moonset=at_set, clipped_at_moonrise=at_rise)
                    )
        vis_dur = round(sum(row["duration_seconds"] for row in p_vis_intervals), 6)
        tot_dur = round((p_e - p_s).total_seconds(), 6)
        phase_visibility[pname] = {
            "start_contact": start_code,
            "end_contact": end_code,
            "start_utc": record.contacts[start_code].utc,
            "end_utc": record.contacts[end_code].utc,
            "total_duration_seconds": tot_dur,
            "visible_duration_seconds": vis_dur if (has_track or has_explicit_events) else None,
            "clipped_at_moonset": p_clipped_set,
            "clipped_at_moonrise": p_clipped_rise,
            "visible_intervals": p_vis_intervals,
        }

    # Determine site-level visibility status
    if not (has_track or has_explicit_events):
        status = "unknown"
        horizon_status = "unknown"
    elif visible_intervals:
        status = "visible_clipped" if (clipped_at_moonset or clipped_at_moonrise) else "visible"
        horizon_status = "crosses_horizon" if (clipped_at_moonset or clipped_at_moonrise) else "above_horizon"
    elif any(row["visible"] is None for row in contacts_out.values()):
        status = "unknown"
        horizon_status = "partial_unknown"
        if "outside_moon_track_support" not in missing_reasons:
            missing_reasons.append("outside_moon_track_support")
    else:
        status = "not_visible"
        horizon_status = "below_horizon"

    return {
        "event_id": record.event_id,
        "site_id": site_id,
        "eclipse_kind": "lunar",
        "status": status,
        "horizon_status": horizon_status,
        "phase": record.global_phase,
        "umbral_magnitude": record.umbral_magnitude,
        "penumbral_magnitude": record.penumbral_magnitude,
        "contacts": contacts_out,
        "visible_intervals": visible_intervals,
        "phase_visibility": phase_visibility,
        "moonset_utc": moonset_utc_out,
        "moonrise_utc": moonrise_utc_out,
        "clipped_at_moonset": clipped_at_moonset,
        "clipped_at_moonrise": clipped_at_moonrise,
        "missing_reasons": sorted(set(missing_reasons)),
        "evidence_kind": evidence_kind,
        "source_dates": source_dates,
        "display_timezone": DISPLAY_TIMEZONE,
    }


# ---------------------------------------------------------------------------
# Bridge helpers for merged M5 `eclipse_geometry.py` (#709)
# ---------------------------------------------------------------------------

def solar_record_from_eclipse_geometry(
    event_id: str,
    title: str,
    tracks_by_site: Mapping[str, SolarTrack],
    provenance: EclipseProvenance,
    *,
    now: datetime,
    cutoff_utc: str,
    summary: str = "",
) -> SolarEclipseRecord:
    """Convert M5 `eclipse_geometry.SolarTrack` inputs into a `SolarEclipseRecord`."""
    site_map: dict[str, SolarSiteCircumstances] = {}
    all_starts: list[datetime] = []
    all_ends: list[datetime] = []
    global_phase = "none"

    for site_id, track in tracks_by_site.items():
        all_starts.append(_parse_rfc3339(track.provenance.valid_start_utc, "valid_start_utc"))
        all_ends.append(_parse_rfc3339(track.provenance.valid_end_utc, "valid_end_utc"))
        spec = EventSpec("sun", track.site, cutoff_utc, track.provenance.valid_start_utc, track.provenance.valid_end_utc)
        res = eclipse_sky(spec, now, solar=track)
        if res["status"] == "central":
            phase = res["central_type"]  # 'total' or 'annular'
            global_phase = phase
        elif res["status"] == "partial-only":
            phase = "partial"
            if global_phase == "none":
                global_phase = "partial"
        elif res["reason"] in ("no-overlap-in-source-window",):
            phase = "none"
        else:
            phase = "unknown"

        contacts: dict[str, ContactPoint] = {}
        raw_contacts = res.get("contacts") or {}
        unc = res.get("contact_uncertainty_seconds")
        for code in ("C1", "C2", "C3", "C4"):
            if code in raw_contacts:
                if phase == "partial" and code in ("C2", "C3"):
                    continue
                contacts[code] = ContactPoint(code=code, utc=raw_contacts[code], uncertainty_seconds=unc)
        if res.get("maximum_obscuration_utc") and phase in ("total", "annular", "partial"):
            contacts["MAX"] = ContactPoint(code="MAX", utc=res["maximum_obscuration_utc"], uncertainty_seconds=unc)

        missing = (res["reason"],) if res.get("reason") else ()
        site_map[site_id] = SolarSiteCircumstances(
            event_id=event_id,
            site_id=site_id,
            phase=phase,
            contacts=contacts,
            obscuration_fraction=res.get("maximum_obscuration_fraction"),
            central_duration_seconds=(
                res["support"]["central"]["duration_seconds"]
                if res.get("support") and res["support"].get("central")
                else None
            ),
            partial_duration_seconds=(
                res["support"]["eclipse"]["duration_seconds"]
                if res.get("support") and res["support"].get("eclipse")
                else None
            ),
            height_m=track.site.height_m,
            height_datum=track.site.height_datum,
            grazing=track.grazing,
            limb_model=track.limb_model,
            missing_reasons=missing,
        )

    v_start = _format_utc(min(all_starts))
    v_end = _format_utc(max(all_ends))
    return SolarEclipseRecord(
        event_id=event_id,
        title=title,
        global_phase=global_phase,
        valid_start_utc=v_start,
        valid_end_utc=v_end,
        provenance=provenance,
        summary=summary,
        site_circumstances=site_map,
    )


def lunar_record_from_eclipse_geometry(
    event_id: str,
    title: str,
    phases: LunarPhases,
    moons_by_site: Mapping[str, MoonTrack],
    provenance: EclipseProvenance,
    *,
    summary: str = "",
) -> LunarEclipseRecord:
    """Convert M5 `eclipse_geometry.LunarPhases` + `MoonTrack` into a `LunarEclipseRecord`."""
    contacts: dict[str, ContactPoint] = {}
    unc = phases.contact_uncertainty_seconds
    mapping = (("penumbral", "P1", "P4"), ("partial", "U1", "U4"), ("total", "U2", "U3"))
    global_phase = "none"
    for pname, start_code, end_code in mapping:
        if pname in phases.intervals:
            s_utc, e_utc = phases.intervals[pname]
            contacts[start_code] = ContactPoint(code=start_code, utc=s_utc, uncertainty_seconds=unc)
            contacts[end_code] = ContactPoint(code=end_code, utc=e_utc, uncertainty_seconds=unc)
            global_phase = pname

    tracks: dict[str, tuple[SkyPoint, ...]] = {}
    alt_unc = 0.0
    for site_id, moon in moons_by_site.items():
        alt_unc = max(alt_unc, moon.altitude_uncertainty_deg)
        # Preserve altitude with placeholder azimuth=0.0 when M5 MoonTrack has altitude only.
        tracks[site_id] = tuple(
            SkyPoint(sample.valid_utc, 0.0, sample.degrees) for sample in moon.altitude
        )

    return LunarEclipseRecord(
        event_id=event_id,
        title=title,
        global_phase=global_phase,
        valid_start_utc=phases.provenance.valid_start_utc,
        valid_end_utc=phases.provenance.valid_end_utc,
        contacts=contacts,
        provenance=provenance,
        summary=summary,
        moon_tracks=tracks,
        altitude_uncertainty_deg=alt_unc,
    )


# ---------------------------------------------------------------------------
# EventAdapter implementation for `event_index.py`
# ---------------------------------------------------------------------------

class EclipseAdapter:
    """`EventAdapter` plugin serving dated solar & lunar eclipse editions.

    Enforces a single declared `evidence_kind` per adapter instance so
    simulation records can never silently leak into a `provider` or `retained`
    query.
    """

    categories: tuple[str, ...] = (ECLIPSE_CATEGORY,)

    def __init__(
        self,
        *,
        provider_id: str = "avalon-eclipse-adapter",
        evidence_kind: str = "provider",
        registered_sites: Mapping[str, ObserverSite] | None = None,
        horizons: Mapping[str, HorizonProfile] | None = None,
    ) -> None:
        self.provider_id = _check_id(provider_id, "eclipse_adapter.provider_id")
        self.evidence_kind = _check_enum(evidence_kind, EVIDENCE_KINDS, "eclipse_adapter.evidence_kind")
        self._registered_sites: dict[str, ObserverSite] = dict(registered_sites or PUBLIC_SITES)
        self._horizons: dict[str, HorizonProfile] = dict(horizons or {})
        self._records: list[SolarEclipseRecord | LunarEclipseRecord] = []
        self._coverage: list[CoverageSpan] = []

    def add_record(self, record: SolarEclipseRecord | LunarEclipseRecord) -> None:
        if not isinstance(record, (SolarEclipseRecord, LunarEclipseRecord)):
            raise EventIndexError("invalid_record", "Record must be SolarEclipseRecord or LunarEclipseRecord.")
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

    def register_horizon(self, profile: HorizonProfile) -> None:
        if profile.site_id not in self._registered_sites:
            raise EventIndexError("unknown_site", f"Unknown site '{profile.site_id}'.")
        self._horizons[profile.site_id] = profile

    def horizon_profile(self, site_id: str, *, as_of_utc: str) -> HorizonProfile | None:
        return self._horizons.get(site_id)

    def coverage(self) -> Sequence[CoverageSpan]:
        return list(self._coverage)

    def _evaluate_record_for_sites(
        self,
        record: SolarEclipseRecord | LunarEclipseRecord,
        site_ids: tuple[str, ...],
    ) -> tuple[dict[str, Any], dict[str, tuple[SkyPoint, ...]]]:
        sites_out: dict[str, Any] = {}
        tracks: dict[str, tuple[SkyPoint, ...]] = {}
        for site_id in site_ids:
            h_prof = self._horizons.get(site_id)
            if isinstance(record, SolarEclipseRecord):
                site_res = _evaluate_solar_site(record, site_id, self._registered_sites, h_prof, self.evidence_kind)
                # Populate compact SkyPoint track from contacts carrying alt/az
                pts: list[SkyPoint] = []
                for code in SOLAR_CONTACT_CODES:
                    cp = site_res["contacts"].get(code)
                    if cp and cp["altitude_deg"] is not None and cp["azimuth_deg"] is not None:
                        pts.append(SkyPoint(cp["utc"], float(cp["azimuth_deg"]), float(cp["altitude_deg"])))
                if pts:
                    tracks[site_id] = tuple(pts)
            else:
                site_res = _evaluate_lunar_site(record, site_id, self._registered_sites, h_prof, self.evidence_kind)
                if site_id in record.moon_tracks and record.moon_tracks[site_id]:
                    tracks[site_id] = record.moon_tracks[site_id]
            sites_out[site_id] = site_res
        return sites_out, tracks

    def _to_event_edition(
        self,
        record: SolarEclipseRecord | LunarEclipseRecord,
        site_ids: tuple[str, ...],
    ) -> EventEdition:
        prov = record.provenance
        eclipse_kind = "solar" if isinstance(record, SolarEclipseRecord) else "lunar"
        sites_out, tracks = self._evaluate_record_for_sites(record, site_ids)
        declared_sites = (
            tuple(sorted(record.site_circumstances.keys()))
            if isinstance(record, SolarEclipseRecord) and not record.besselian_elements
            else tuple(sorted(self._registered_sites.keys()))
        )
        metadata: dict[str, Any] = {
            "eclipse": {
                "adapter_version": ADAPTER_VERSION,
                "eclipse_kind": eclipse_kind,
                "global_phase": record.global_phase,
                "distant_event": record.distant_event,
                "weather_required": record.weather_required,
                "saros": record.saros,
                "gamma": record.gamma,
                "native_time_scale": prov.native_time_scale,
                "delta_t_seconds": prov.delta_t_seconds,
                "limb_model": prov.limb_model,
                "safety_notice": solar_safety_notice(record.global_phase, is_global=True) if eclipse_kind == "solar" else None,
                "sites": sites_out,
                "probability_claim_status": "none",
                "silent_fallback_permitted": False,
            }
        }
        return EventEdition(
            event_id=record.event_id,
            title=record.title,
            summary=record.summary,
            category=ECLIPSE_CATEGORY,
            provider_id=prov.provider_id,
            provider_edition=prov.provider_edition,
            revision=prov.revision,
            revision_seq=prov.revision_seq,
            release_utc=prov.release_utc,
            received_utc=prov.received_utc,
            valid_start_utc=record.valid_start_utc,
            valid_end_utc=record.valid_end_utc,
            expires_utc=prov.expires_utc,
            evidence_kind=prov.evidence_kind,
            target_id="sun" if eclipse_kind == "solar" else "moon",
            tags=tuple(dict.fromkeys((*record.tags, ECLIPSE_CATEGORY, eclipse_kind))),
            site_ids=declared_sites,
            source_date=prov.source_date,
            content_sha256=prov.content_sha256,
            attribution=prov.attribution,
            attribution_note=prov.attribution_note,
            sky_tracks=tracks,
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
        # Emit all editions overlapping the requested window (EventIndex applies
        # strict ADR 0001 pre-cutoff filtering and logs late editions in its audit).
        req_start = _parse_rfc3339(start_utc, "start_utc")
        req_end = _parse_rfc3339(end_utc, "end_utc")
        out: list[EventEdition] = []
        for record in self._records:
            if plan_kind not in record.plan_kinds:
                continue
            r_start = _parse_rfc3339(record.valid_start_utc, "valid_start_utc")
            r_end = _parse_rfc3339(record.valid_end_utc, "valid_end_utc")
            if not (req_start <= r_end and r_start <= req_end):
                continue
            out.append(self._to_event_edition(record, site_ids))
        return out

    def site_circumstances(
        self,
        event_id: str,
        site_id: str,
        *,
        decision_cutoff_utc: str,
        as_of_utc: str | None = None,
    ) -> dict[str, Any]:
        """Direct ADR 0001/0002 lookup of one site's eclipse circumstances."""
        cutoff_dt = _parse_rfc3339(decision_cutoff_utc, "decision_cutoff_utc")
        as_of_dt = _parse_rfc3339(as_of_utc, "as_of_utc") if as_of_utc is not None else cutoff_dt
        matching = [r for r in self._records if r.event_id == event_id]
        if not matching:
            return {
                "event_id": event_id,
                "site_id": site_id,
                "status": "unavailable",
                "reason": "event_not_found",
                "evidence_kind": "unknown",
                "silent_fallback_permitted": False,
                "probability_claim_status": "none",
            }

        eligible: list[SolarEclipseRecord | LunarEclipseRecord] = []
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
                "evidence_kind": "unknown",
                "silent_fallback_permitted": False,
                "probability_claim_status": "none",
            }

        winner = max(eligible, key=lambda r: r.provenance.tie_break_key())
        prov = winner.provenance
        if prov.expires_utc is None:
            return {
                "event_id": event_id,
                "site_id": site_id,
                "status": "stale",
                "reason": "missing_expires",
                "revision": prov.revision,
                "excluded_editions": excluded,
                "evidence_kind": prov.evidence_kind,
                "silent_fallback_permitted": False,
                "probability_claim_status": "none",
            }
        if _parse_rfc3339(prov.expires_utc, "expires_utc") <= as_of_dt:
            return {
                "event_id": event_id,
                "site_id": site_id,
                "status": "expired",
                "reason": "snapshot_expired",
                "revision": prov.revision,
                "excluded_editions": excluded,
                "evidence_kind": prov.evidence_kind,
                "silent_fallback_permitted": False,
                "probability_claim_status": "none",
            }

        sites_out, _tracks = self._evaluate_record_for_sites(winner, (site_id,))
        return {
            **sites_out[site_id],
            "revision": prov.revision,
            "provider_id": prov.provider_id,
            "provider_edition": prov.provider_edition,
            "excluded_editions": excluded,
            "silent_fallback_permitted": False,
            "probability_claim_status": "none",
        }


def register_eclipse_adapter(
    index: EventIndex,
    adapter: EclipseAdapter,
) -> EventIndex:
    """Register an `EclipseAdapter` on an existing `EventIndex` without modifying `event_index.py`."""
    index.register_adapter(adapter)
    return index


def build_synthetic_eclipse_adapter(
    *,
    registered_sites: Mapping[str, ObserverSite] | None = None,
) -> EclipseAdapter:
    """Build an opt-in synthetic demo/regression adapter (`evidence_kind='simulation'`).

    All timestamps and geometries are invented fixtures modeled after realistic
    Newfoundland observing scenarios — NOT official NASA/USNO published values.
    """
    sites = dict(registered_sites or PUBLIC_SITES)
    sites.setdefault(
        "synthetic-totality-site",
        ObserverSite("synthetic-totality-site", 64.15, -21.95, 20, "WGS84 ellipsoid"),
    )
    adapter = EclipseAdapter(
        provider_id="synthetic-eclipse-fixture",
        evidence_kind="simulation",
        registered_sites=sites,
    )

    prov = EclipseProvenance(
        provider_id="synthetic-eclipse-fixture",
        provider_edition="m6-2-3-synthetic-v1",
        revision="r1",
        revision_seq=1,
        evidence_kind="simulation",
        release_utc="2026-07-01T00:00:00Z",
        received_utc="2026-07-01T00:05:00Z",
        expires_utc="2027-07-01T00:00:00Z",
        native_time_scale="UTC",
        delta_t_seconds=69.2,
        limb_model="round-disc-synthetic",
        attribution="Synthetic Avalon M6.2.3 fixture",
        attribution_note="Simulated example — NOT published NASA GSFC or USNO eclipse data.",
    )

    # 1. Distant global total solar eclipse (partial in St. John's & Whitbourne)
    solar_id = "synthetic-solar-2026-08-12"
    solar_rec = SolarEclipseRecord(
        event_id=solar_id,
        title="Synthetic total solar eclipse (partial in Avalon)",
        summary="Invented test scenario illustrating totality isolation across sites.",
        global_phase="total",
        valid_start_utc="2026-08-12T16:30:00Z",
        valid_end_utc="2026-08-12T19:00:00Z",
        provenance=prov,
        distant_event=True,
        weather_required=False,
        site_circumstances={
            "synthetic-totality-site": SolarSiteCircumstances(
                event_id=solar_id,
                site_id="synthetic-totality-site",
                phase="total",
                contacts={
                    "C1": ContactPoint("C1", "2026-08-12T16:45:12.40Z", precision_seconds=0.01, altitude_deg=29.2, azimuth_deg=254.1),
                    "C2": ContactPoint("C2", "2026-08-12T17:48:03.25Z", precision_seconds=0.01, altitude_deg=24.6, azimuth_deg=269.4),
                    "MAX": ContactPoint("MAX", "2026-08-12T17:49:10.10Z", precision_seconds=0.01, altitude_deg=24.5, azimuth_deg=269.7),
                    "C3": ContactPoint("C3", "2026-08-12T17:50:16.95Z", precision_seconds=0.01, altitude_deg=24.4, azimuth_deg=270.0),
                    "C4": ContactPoint("C4", "2026-08-12T18:52:41.80Z", precision_seconds=0.01, altitude_deg=18.8, azimuth_deg=284.2),
                },
                magnitude=1.018,
                obscuration_fraction=1.0,
                central_duration_seconds=133.7,
                partial_duration_seconds=7649.4,
                source_precision_seconds=0.01,
            ),
            "st-johns": SolarSiteCircumstances(
                event_id=solar_id,
                site_id="st-johns",
                phase="partial",
                contacts={
                    "C1": ContactPoint("C1", "2026-08-12T16:50:05.30Z", precision_seconds=0.01, altitude_deg=41.5, azimuth_deg=248.0),
                    "MAX": ContactPoint("MAX", "2026-08-12T17:44:22.15Z", precision_seconds=0.01, altitude_deg=34.2, azimuth_deg=262.4),
                    "C4": ContactPoint("C4", "2026-08-12T18:36:11.60Z", precision_seconds=0.01, altitude_deg=26.1, azimuth_deg=274.8),
                },
                magnitude=0.58,
                obscuration_fraction=0.49,
                partial_duration_seconds=6366.3,
                source_precision_seconds=0.01,
                note="Synthetic partial-only site; NO totality.",
            ),
            "whitbourne": SolarSiteCircumstances(
                event_id=solar_id,
                site_id="whitbourne",
                phase="partial",
                contacts={
                    "C1": ContactPoint("C1", "2026-08-12T16:49:50.20Z", precision_seconds=0.01, altitude_deg=42.0, azimuth_deg=247.3),
                    "MAX": ContactPoint("MAX", "2026-08-12T17:43:58.45Z", precision_seconds=0.01, altitude_deg=34.8, azimuth_deg=261.7),
                    "C4": ContactPoint("C4", "2026-08-12T18:35:40.90Z", precision_seconds=0.01, altitude_deg=26.8, azimuth_deg=274.1),
                },
                magnitude=0.56,
                obscuration_fraction=0.47,
                partial_duration_seconds=6350.7,
                source_precision_seconds=0.01,
                note="Synthetic partial-only site; NO totality.",
            ),
        },
    )
    adapter.add_record(solar_rec)

    # 2. Distant total lunar eclipse continuing past local moonset at St. John's / Whitbourne
    lunar_id = "synthetic-lunar-2027-02-20"
    lunar_rec = LunarEclipseRecord(
        event_id=lunar_id,
        title="Synthetic total lunar eclipse (sets during totality)",
        summary="Invented test scenario illustrating exact moonset clipping and precision retention.",
        global_phase="total",
        valid_start_utc="2027-02-20T08:00:00Z",
        valid_end_utc="2027-02-20T14:00:00Z",
        provenance=prov,
        umbral_magnitude=1.18,
        penumbral_magnitude=2.21,
        distant_event=True,
        weather_required=False,
        contacts={
            "P1": ContactPoint("P1", "2027-02-20T08:15:10.40Z", precision_seconds=0.01),
            "U1": ContactPoint("U1", "2027-02-20T09:18:22.80Z", precision_seconds=0.01),
            "U2": ContactPoint("U2", "2027-02-20T10:25:05.50Z", precision_seconds=0.01),
            "MAX": ContactPoint("MAX", "2027-02-20T11:00:00.00Z", precision_seconds=0.01),
            "U3": ContactPoint("U3", "2027-02-20T11:34:54.50Z", precision_seconds=0.01),
            "U4": ContactPoint("U4", "2027-02-20T12:41:37.20Z", precision_seconds=0.01),
            "P4": ContactPoint("P4", "2027-02-20T13:44:49.60Z", precision_seconds=0.01),
        },
        moon_tracks={
            "st-johns": (
                SkyPoint("2027-02-20T08:00:00Z", 265.0, 24.0),
                SkyPoint("2027-02-20T09:00:00Z", 272.0, 16.0),
                SkyPoint("2027-02-20T10:00:00Z", 279.0, 8.0),
                SkyPoint("2027-02-20T11:00:00Z", 286.0, 0.0),  # Sets exactly at MAX!
                SkyPoint("2027-02-20T12:00:00Z", 293.0, -8.0),
                SkyPoint("2027-02-20T13:00:00Z", 300.0, -16.0),
                SkyPoint("2027-02-20T14:00:00Z", 307.0, -24.0),
            ),
            "whitbourne": (
                SkyPoint("2027-02-20T08:00:00Z", 264.0, 24.5),
                SkyPoint("2027-02-20T09:00:00Z", 271.0, 16.5),
                SkyPoint("2027-02-20T10:00:00Z", 278.0, 8.5),
                SkyPoint("2027-02-20T11:00:00Z", 285.0, 0.5),
                SkyPoint("2027-02-20T11:03:45Z", 285.4, 0.0),
                SkyPoint("2027-02-20T12:00:00Z", 292.0, -7.5),
                SkyPoint("2027-02-20T13:00:00Z", 299.0, -15.5),
                SkyPoint("2027-02-20T14:00:00Z", 306.0, -23.5),
            ),
        },
    )
    adapter.add_record(lunar_rec)
    adapter.add_coverage(
        CoverageSpan(
            provider_id=adapter.provider_id,
            categories=(ECLIPSE_CATEGORY,),
            start_utc="2026-08-12T00:00:00Z",
            end_utc="2027-02-21T00:00:00Z",
            site_ids=tuple(sorted(sites.keys())),
            evidence_kind="simulation",
            release_utc=prov.release_utc,
            received_utc=prov.received_utc,
            expires_utc=prov.expires_utc,
            note="Synthetic M6.2.3 eclipse demo coverage (not provider output).",
        )
    )
    return adapter
