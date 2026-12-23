"""Meteor showers, deep-sky fields, and custom celestial coordinates adapter (M6.2.4 / #831).

Implements an `EventAdapter` plugin for `event_index.py` covering categories:
- `meteor_shower`: dated shower activity intervals, daily moving radiants,
  solar longitude / peak UTC intervals, and idealized ZHR reference metadata.
- `deep_sky`: named deep-sky fields (Messier / NGC / SIMBAD catalogue) with
  J2000/ICRS RA/Dec, angular field extent, surface brightness, and provenance.
- `custom`: validated user-supplied celestial coordinates (RA/Dec, epoch,
  angular field extent, and Moon angular separation).

Design guarantees:
- **ADR 0001:** Joins on UTC; display metadata uses `America/St_Johns` with
  explicit `crosses_local_midnight` flags. Release, receipt, valid, and expiry
  timestamps are tracked separately. Late Moon ephemeris or event editions
  received or released after `decision_cutoff_utc` are excluded and never leak
  into earlier decisions.
- **ADR 0002:** Explicit `evidence_kind` (`provider`, `retained`, `simulation`,
  `unknown`). No silent mixing of evidence kinds inside one adapter instance,
  no silent fixture fallback, no uncalibrated trip-success probability claims
  (`probability_claim_status == "none"`).
- **Stable midnight event ID:** A meteor shower crossing local midnight in
  `America/St_Johns` (or 00:00 UTC) retains **one** canonical `event_id`
  anchored to its activity interval — never split at 00:00 NST/NDT.
- **ZHR honesty:** Nominal ZHR is explicitly marked as an idealized zenithal
  reference (`zhr_is_guaranteed_rate: False`,
  `observed_rate_status: "uncalibrated_reference_only"`), never a guaranteed
  observed meteor rate.
- **Strict coordinate & privacy validation:** Rejects invalid RA, declination
  (e.g., `91.0`, `95.0`, `-90.1`, `-90.5`, `NaN`, `Inf`, strings, bools),
  unknown epochs, non-positive/non-finite field extent, and private observer
  coordinate keys (`lat`, `lon`, `lng`, `latitude`, `longitude`, `coords`, ...).
- **Honest Moon separation:** Computes topocentric spherical angular separation
  only from eligible, contemporaneous, same-site Moon positions; marks
  `moon_separation_status: "unknown"` when Moon data is missing, stale,
  expired, mismatched, or post-cutoff.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
import re
from typing import Any, Mapping, Sequence

from .event_geometry import PUBLIC_SITES, ObserverSite, stamp, utc
from .event_index import (
    CoverageSpan,
    EventEdition,
    EventIndex,
    EventIndexError,
    SkyPoint,
    _check_enum,
    _check_id,
    _compass_label,
    _format_utc,
    _norm_nullable_utc,
    _norm_utc,
    _parse_rfc3339,
)
from .object_geometry import (
    EQUATORIAL,
    HORIZONTAL,
    J2000,
    Field as GeometryField,
    Identity as GeometryIdentity,
    Radiant as GeometryRadiant,
    _horizontal,
    _vector,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PLAN_KINDS,
    _FORBIDDEN_COORDINATE_KEYS,
    _SHA256_RE,
    _SITE_ID_RE,
    to_st_johns_display,
)


ADAPTER_VERSION = "avalon-shower-deepsky/v1"
DEFAULT_PROVIDER_ID = "avalon-shower-deepsky"
SHOWER_DEEPSKY_CATEGORIES: tuple[str, ...] = ("meteor_shower", "deep_sky", "custom")

# Maximum angular field diameter in arcminutes (180 degrees, matching object_geometry.py).
MAX_FIELD_EXTENT_ARCMIN = 180.0 * 60.0
# Maximum daily radiant drift accepted in degrees/day (sanity guard).
MAX_RADIANT_DRIFT_DEG_PER_DAY = 20.0
# Maximum open-ended query window for fixed deep-sky/custom targets (days).
MAX_OPEN_QUERY_DAYS = 14
# Maximum total samples per generated track (safety bound).
MAX_TRACK_SAMPLES = 2000

_JULIAN_EPOCH_RE = re.compile(r"^J(\d{4}(?:\.\d+)?)$")
_SUPPORTED_NAMED_EPOCHS = frozenset({"J2000", "J2000.0", "ICRS"})
_EPOCH_UTC = datetime(1970, 1, 1, tzinfo=timezone.utc)
_EPS = 1e-9

_ZHR_ATTENUATION_FACTORS: tuple[str, ...] = (
    "radiant_altitude",
    "limiting_magnitude",
    "moonlight",
    "cloud_and_sky_blockage",
    "observer_field_of_view",
)

_ZHR_NOTE = (
    "Nominal ZHR is an idealized zenithal reference rate under dark (lm 6.5), "
    "unobstructed, radiant-at-zenith skies. It is NOT a guaranteed observed count "
    "or calibrated prediction; radiant altitude, limiting magnitude, moonlight, "
    "cloud cover, and terrain blockage reduce actual observed rates."
)


# ---------------------------------------------------------------------------
# Strict validators (structured EventIndexError, never leaking private coords)
# ---------------------------------------------------------------------------

def _check_no_private_coords_recursive(value: Any, path: str = "") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if type(key) is str and key.lower() in _FORBIDDEN_COORDINATE_KEYS:
                raise EventIndexError(
                    "private_coordinates_forbidden",
                    f"Private coordinate field '{path}{key}' is not permitted in celestial target records.",
                )
            _check_no_private_coords_recursive(item, f"{path}{key}.")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _check_no_private_coords_recursive(item, f"{path}[{idx}].")


def _require_real_number(value: Any, code: str, label: str) -> float:
    if type(value) not in (int, float):
        raise EventIndexError(code, f"'{label}' must be a finite numeric value (not bool or string).")
    num = float(value)
    if not math.isfinite(num):
        raise EventIndexError(code, f"'{label}' must be finite (got {value!r}).")
    return num


def validate_ra_deg(value: Any, label: str = "ra_deg") -> float:
    """Validate right ascension strictly in [0.0, 360.0) degrees."""
    ra = _require_real_number(value, "invalid_ra", label)
    if not (0.0 <= ra < 360.0):
        raise EventIndexError(
            "invalid_ra",
            f"'{label}' must be in [0.0, 360.0) degrees (got {ra}).",
        )
    return ra


def validate_dec_deg(value: Any, label: str = "dec_deg") -> float:
    """Validate declination strictly in [-90.0, +90.0] degrees."""
    dec = _require_real_number(value, "invalid_declination", label)
    if not (-90.0 <= dec <= 90.0):
        raise EventIndexError(
            "invalid_declination",
            f"'{label}' must be in [-90.0, 90.0] degrees (got {dec}).",
        )
    return dec


def validate_epoch(value: Any, label: str = "epoch") -> str:
    """Validate an explicit celestial epoch (`J2000`, `J2000.0`, `ICRS`, or `JYYYY(.fff)`)."""
    if type(value) is not str or not value.strip():
        raise EventIndexError(
            "invalid_epoch",
            f"'{label}' must be a non-empty explicit epoch string ('J2000', 'ICRS', or 'JYYYY.f').",
        )
    cleaned = value.strip()
    upper = cleaned.upper()
    if upper in _SUPPORTED_NAMED_EPOCHS:
        return upper
    match = _JULIAN_EPOCH_RE.fullmatch(upper)
    if not match:
        raise EventIndexError(
            "invalid_epoch",
            f"Unsupported epoch '{cleaned}'. Expected 'J2000', 'J2000.0', 'ICRS', or Julian epoch 'JYYYY.f'.",
        )
    year = float(match.group(1))
    if not math.isfinite(year) or not (1800.0 <= year <= 2200.0):
        raise EventIndexError(
            "invalid_epoch",
            f"Julian epoch year {year} is outside supported bounds [1800, 2200].",
        )
    return upper


def epoch_to_utc(epoch: str) -> str:
    """Convert a validated epoch string to its UTC ISO-8601 instant."""
    norm = validate_epoch(epoch)
    if norm in _SUPPORTED_NAMED_EPOCHS:
        return _format_utc(J2000)
    year = float(norm[1:])
    dt = J2000 + timedelta(days=(year - 2000.0) * 365.25)
    return _format_utc(dt)


def validate_field_extent_arcmin(
    major_arcmin: Any,
    minor_arcmin: Any = None,
    *,
    label: str = "field_extent_arcmin",
) -> tuple[float, float]:
    """Validate positive finite angular field extent in arcminutes."""
    major = _require_real_number(major_arcmin, "invalid_field_extent", label)
    if not (0.0 < major <= MAX_FIELD_EXTENT_ARCMIN):
        raise EventIndexError(
            "invalid_field_extent",
            f"'{label}' must be in (0.0, {MAX_FIELD_EXTENT_ARCMIN}] arcmin (got {major}).",
        )
    if minor_arcmin is None:
        return major, major
    minor = _require_real_number(minor_arcmin, "invalid_field_extent", "minor_arcmin")
    if not (0.0 < minor <= major):
        raise EventIndexError(
            "invalid_field_extent",
            f"'minor_arcmin' must be in (0.0, {major}] arcmin (got {minor}).",
        )
    return major, minor


def validate_position_angle_deg(value: Any, label: str = "position_angle_deg") -> float:
    """Validate field position angle (east of north) in [0.0, 180.0) degrees."""
    pa = _require_real_number(value, "invalid_position_angle", label)
    if not (0.0 <= pa < 180.0):
        raise EventIndexError(
            "invalid_position_angle",
            f"'{label}' must be in [0.0, 180.0) degrees (got {pa}).",
        )
    return pa


def _validate_optional_finite(value: Any, code: str, label: str, *, min_val: float | None = None, max_val: float | None = None) -> float | None:
    if value is None:
        return None
    num = _require_real_number(value, code, label)
    if min_val is not None and num < min_val:
        raise EventIndexError(code, f"'{label}' must be >= {min_val} (got {num}).")
    if max_val is not None and num > max_val:
        raise EventIndexError(code, f"'{label}' must be <= {max_val} (got {num}).")
    return num


def _validate_cadence_seconds(value: Any) -> int:
    if type(value) is not int or value <= 0:
        raise EventIndexError("invalid_cadence", "cadence_seconds must be a positive integer.")
    return value


def _validate_sha256(value: str | None) -> str | None:
    if value is None:
        return None
    if type(value) is not str or not _SHA256_RE.fullmatch(value):
        raise EventIndexError("invalid_sha256", "content_sha256 must be a 64-character lowercase hex digest.")
    return value


def _validate_site_ids(site_ids: Sequence[str]) -> tuple[str, ...]:
    cleaned: list[str] = []
    for sid in site_ids:
        _check_id(sid, "site_ids[]", _SITE_ID_RE)
        cleaned.append(sid)
    return tuple(dict.fromkeys(cleaned))


def _validate_plan_kinds(plan_kinds: Sequence[str]) -> tuple[str, ...]:
    if not plan_kinds:
        raise EventIndexError("invalid_plan_kinds", "plan_kinds must be non-empty.")
    cleaned: list[str] = []
    for pk in plan_kinds:
        _check_enum(pk, PLAN_KINDS, "plan_kinds[]")
        cleaned.append(pk)
    return tuple(dict.fromkeys(cleaned))


# ---------------------------------------------------------------------------
# Spherical geometry & Moon angular separation
# ---------------------------------------------------------------------------

def _topocentric_unit_vector(azimuth_deg: float, altitude_deg: float) -> tuple[float, float, float]:
    az = math.radians(azimuth_deg)
    alt = math.radians(altitude_deg)
    cos_alt = math.cos(alt)
    return (cos_alt * math.sin(az), cos_alt * math.cos(az), math.sin(alt))


def angular_separation_topocentric_deg(
    az1_deg: float, alt1_deg: float, az2_deg: float, alt2_deg: float
) -> float:
    """Exact spherical angular separation in degrees between two topocentric bearings."""
    u = _topocentric_unit_vector(az1_deg, alt1_deg)
    v = _topocentric_unit_vector(az2_deg, alt2_deg)
    dot = max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1] + u[2] * v[2]))
    return math.degrees(math.acos(dot))


def angular_separation_equatorial_deg(
    ra1_deg: float, dec1_deg: float, ra2_deg: float, dec2_deg: float
) -> float:
    """Exact spherical angular separation in degrees between two equatorial positions."""
    validate_ra_deg(ra1_deg, "ra1_deg")
    validate_dec_deg(dec1_deg, "dec1_deg")
    validate_ra_deg(ra2_deg, "ra2_deg")
    validate_dec_deg(dec2_deg, "dec2_deg")
    u = _vector(ra1_deg, dec1_deg)
    v = _vector(ra2_deg, dec2_deg)
    dot = max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1] + u[2] * v[2]))
    return math.degrees(math.acos(dot))


def _sample_utc_grid(
    start_dt: datetime,
    end_dt: datetime,
    cadence_seconds: int,
    *,
    extra_instants: Sequence[datetime] = (),
) -> list[datetime]:
    """Generate sorted, deduplicated UTC sample instants inside [start_dt, end_dt]."""
    if start_dt > end_dt:
        raise EventIndexError("invalid_interval", "start_utc must be <= end_utc.")
    span_s = (end_dt - start_dt).total_seconds()
    estimated = int(span_s // cadence_seconds) + 2 + len(extra_instants)
    if estimated > MAX_TRACK_SAMPLES:
        raise EventIndexError(
            "too_many_samples",
            f"Requested track grid exceeds MAX_TRACK_SAMPLES ({MAX_TRACK_SAMPLES}); widen cadence_seconds.",
        )
    points: set[datetime] = {start_dt, end_dt}
    curr = start_dt
    step = timedelta(seconds=cadence_seconds)
    while curr <= end_dt:
        points.add(curr)
        curr += step
    for extra in extra_instants:
        if start_dt <= extra <= end_dt:
            points.add(extra)
    return sorted(points)


# ---------------------------------------------------------------------------
# Dated, site-scoped Moon ephemeris track (for Moon angular separation)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MoonEphemerisTrack:
    """Site-scoped dated Moon topocentric positions with explicit ADR 0001/0002 metadata."""

    site_id: str
    samples: tuple[SkyPoint, ...]
    evidence_kind: str
    provider_id: str = "moon-ephemeris"
    provider_edition: str = "v1"
    release_utc: str | None = None
    received_utc: str | None = None
    expires_utc: str | None = None
    attribution: str | None = None
    content_sha256: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.site_id, "moon_track.site_id", _SITE_ID_RE)
        _check_id(self.provider_id, "moon_track.provider_id")
        if type(self.provider_edition) is not str or not self.provider_edition.strip():
            raise EventIndexError("invalid_edition", "moon_track.provider_edition must be non-empty.")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "moon_track.evidence_kind")
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "moon_track.release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "moon_track.received_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "moon_track.expires_utc"))
        _validate_sha256(self.content_sha256)
        if not isinstance(self.samples, (tuple, list)):
            raise EventIndexError("invalid_samples", "moon_track.samples must be a sequence of SkyPoint.")
        ordered = sorted(self.samples, key=lambda pt: _parse_rfc3339(pt.valid_utc, "moon_sample.valid_utc"))
        seen: set[str] = set()
        for pt in ordered:
            if pt.valid_utc in seen:
                raise EventIndexError("duplicate_timestamp", f"Duplicate Moon sample timestamp '{pt.valid_utc}'.")
            seen.add(pt.valid_utc)
        object.__setattr__(self, "samples", tuple(ordered))

    def sample_map(self) -> dict[str, SkyPoint]:
        return {pt.valid_utc: pt for pt in self.samples}

    def tie_break_key(self) -> tuple[Any, ...]:
        rec_dt = _parse_rfc3339(self.received_utc, "received_utc") if self.received_utc else _EPOCH_UTC
        rel_dt = _parse_rfc3339(self.release_utc, "release_utc") if self.release_utc else _EPOCH_UTC
        return (rec_dt, rel_dt, self.provider_edition, self.provider_id, self.content_sha256 or "")

    def evaluate_availability(self, cutoff_dt: datetime, as_of_dt: datetime) -> tuple[str, list[str]]:
        """Apply ADR 0001 cutoff and ADR 0002 freshness checks."""
        if self.received_utc is None:
            return "excluded", ["missing_receipt"]
        rec_dt = _parse_rfc3339(self.received_utc, "received_utc")
        if rec_dt > cutoff_dt:
            return "excluded", ["receipt_after_cutoff"]
        if self.release_utc is not None:
            rel_dt = _parse_rfc3339(self.release_utc, "release_utc")
            if rel_dt > cutoff_dt:
                return "excluded", ["release_after_cutoff"]
            if rel_dt > rec_dt:
                return "excluded", ["clock_conflict"]
        reasons: list[str] = []
        if self.evidence_kind == "unknown":
            reasons.append("evidence_unknown")
        if self.expires_utc is not None:
            exp_dt = _parse_rfc3339(self.expires_utc, "expires_utc")
            if exp_dt <= as_of_dt:
                reasons.append("snapshot_expired")
                return "expired", sorted(set(reasons))
        else:
            reasons.append("missing_expires")
        if "evidence_unknown" in reasons:
            return "unavailable", sorted(set(reasons))
        if "missing_expires" in reasons:
            return "stale", sorted(set(reasons))
        if not self.samples:
            return "unavailable", ["empty_moon_track"]
        return "current", []


def moon_track_from_ephemeris_series(series: Any) -> MoonEphemerisTrack:
    """Convert a `planets_moon_adapter.EphemerisSeries` with target_id='moon' to `MoonEphemerisTrack`."""
    if getattr(series, "target_id", None) != "moon":
        raise EventIndexError(
            "unexpected_target",
            f"Expected Moon EphemerisSeries (target_id='moon'), got {getattr(series, 'target_id', None)!r}.",
        )
    return MoonEphemerisTrack(
        site_id=series.site_id,
        samples=tuple(series.samples),
        evidence_kind=series.evidence_kind,
        provider_id=series.provider_id,
        provider_edition=series.provider_edition,
        release_utc=series.release_utc,
        received_utc=series.received_utc,
        expires_utc=series.expires_utc,
        attribution=series.attribution,
        content_sha256=series.content_sha256,
    )


def select_eligible_moon_track(
    moon_tracks: Sequence[MoonEphemerisTrack],
    site_id: str,
    cutoff_dt: datetime,
    as_of_dt: datetime,
) -> tuple[MoonEphemerisTrack | None, str, list[str]]:
    """Select the latest pre-cutoff Moon track for `site_id` without falling back across stale/expired."""
    site_tracks = [t for t in moon_tracks if t.site_id == site_id]
    if not site_tracks:
        return None, "unknown", ["missing_moon_ephemeris"]

    pre_cutoff: list[MoonEphemerisTrack] = []
    excluded_reasons: list[str] = []
    for track in site_tracks:
        status, reasons = track.evaluate_availability(cutoff_dt, as_of_dt)
        if status == "excluded":
            excluded_reasons.extend(reasons)
        else:
            pre_cutoff.append(track)

    if not pre_cutoff:
        return None, "unknown", sorted(set(excluded_reasons)) or ["moon_ephemeris_excluded"]

    winner = sorted(pre_cutoff, key=lambda t: t.tie_break_key(), reverse=True)[0]
    status, reasons = winner.evaluate_availability(cutoff_dt, as_of_dt)
    if status != "current":
        return None, "unknown", reasons
    return winner, "available", []


def compute_moon_separation_for_track(
    target_track: Sequence[SkyPoint],
    moon_track: MoonEphemerisTrack | None,
    *,
    unavailable_reasons: Sequence[str] = (),
) -> dict[str, Any]:
    """Compute contemporaneous topocentric Moon angular separation for a target track."""
    if moon_track is None:
        reasons = list(unavailable_reasons) or ["missing_moon_ephemeris"]
        return {
            "status": "unknown",
            "reasons": reasons,
            "source_provider_id": None,
            "source_edition": None,
            "source_evidence_kind": None,
            "source_received_utc": None,
            "source_expires_utc": None,
            "source_attribution": None,
            "min_separation_deg": None,
            "max_separation_deg": None,
            "matched_sample_count": 0,
            "missing_sample_count": len(target_track),
            "samples": [
                {
                    "valid_utc": pt.valid_utc,
                    "local": to_st_johns_display(pt.valid_utc),
                    "moon_separation_deg": None,
                    "status": "unknown",
                    "reason": reasons[0],
                }
                for pt in target_track
            ],
        }

    moon_map = moon_track.sample_map()
    rows: list[dict[str, Any]] = []
    seps: list[float] = []
    missing_count = 0
    for pt in target_track:
        m_pt = moon_map.get(pt.valid_utc)
        if m_pt is None:
            missing_count += 1
            rows.append({
                "valid_utc": pt.valid_utc,
                "local": to_st_johns_display(pt.valid_utc),
                "moon_separation_deg": None,
                "status": "unknown",
                "reason": "missing_contemporaneous_moon_sample",
            })
        else:
            sep = angular_separation_topocentric_deg(
                pt.azimuth_deg, pt.altitude_deg, m_pt.azimuth_deg, m_pt.altitude_deg
            )
            seps.append(sep)
            rows.append({
                "valid_utc": pt.valid_utc,
                "local": to_st_johns_display(pt.valid_utc),
                "moon_separation_deg": round(sep, 3),
                "moon_altitude_deg": round(m_pt.altitude_deg, 3),
                "status": "available",
                "reason": None,
            })

    if not seps:
        status = "unknown"
        reasons = ["missing_contemporaneous_moon_sample"]
    elif missing_count > 0:
        status = "partial"
        reasons = ["missing_contemporaneous_moon_sample"]
    else:
        status = "available"
        reasons = []

    return {
        "status": status,
        "reasons": reasons,
        "source_provider_id": moon_track.provider_id,
        "source_edition": moon_track.provider_edition,
        "source_evidence_kind": moon_track.evidence_kind,
        "source_received_utc": moon_track.received_utc,
        "source_expires_utc": moon_track.expires_utc,
        "source_attribution": moon_track.attribution,
        "min_separation_deg": round(min(seps), 3) if seps else None,
        "max_separation_deg": round(max(seps), 3) if seps else None,
        "matched_sample_count": len(seps),
        "missing_sample_count": missing_count,
        "samples": rows,
    }


# ---------------------------------------------------------------------------
# Record models: MeteorShowerRecord, DeepSkyFieldRecord, CustomCoordinateTarget
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MeteorShowerRecord:
    """Dated meteor shower activity interval with moving radiant and ZHR reference."""

    shower_id: str
    name: str
    activity_start_utc: str
    activity_end_utc: str
    peak_start_utc: str
    peak_end_utc: str
    radiant_epoch: str
    radiant_ref_utc: str
    ra_deg: float
    dec_deg: float
    evidence_kind: str
    drift_ra_deg_per_day: float = 0.0
    drift_dec_deg_per_day: float = 0.0
    solar_longitude_deg: float | None = None
    nominal_zhr: float | None = None
    iau_code: str | None = None
    velocity_km_s: float | None = None
    population_index: float | None = None
    provider_id: str = DEFAULT_PROVIDER_ID
    provider_edition: str = "v1"
    revision: str = "r1"
    revision_seq: int = 0
    release_utc: str | None = None
    received_utc: str | None = None
    expires_utc: str | None = None
    source_page: str | None = None
    content_sha256: str | None = None
    attribution: str | None = None
    attribution_note: str | None = None
    aliases: tuple[str, ...] = ()
    cadence_seconds: int = 1800
    site_ids: tuple[str, ...] = ()
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check_id(self.shower_id, "meteor_shower.shower_id")
        if type(self.name) is not str or not self.name.strip():
            raise EventIndexError("invalid_title", "meteor_shower.name must be non-empty.")
        _check_id(self.provider_id, "meteor_shower.provider_id")
        if type(self.provider_edition) is not str or not self.provider_edition.strip():
            raise EventIndexError("invalid_edition", "meteor_shower.provider_edition must be non-empty.")
        if type(self.revision) is not str or not self.revision.strip():
            raise EventIndexError("invalid_revision", "meteor_shower.revision must be non-empty.")
        if type(self.revision_seq) is not int or self.revision_seq < 0:
            raise EventIndexError("invalid_revision_seq", "revision_seq must be a non-negative integer.")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "meteor_shower.evidence_kind")

        a_start = _norm_utc(self.activity_start_utc, "activity_start_utc")
        a_end = _norm_utc(self.activity_end_utc, "activity_end_utc")
        p_start = _norm_utc(self.peak_start_utc, "peak_start_utc")
        p_end = _norm_utc(self.peak_end_utc, "peak_end_utc")
        r_ref = _norm_utc(self.radiant_ref_utc, "radiant_ref_utc")
        a_s_dt = _parse_rfc3339(a_start, "activity_start_utc")
        a_e_dt = _parse_rfc3339(a_end, "activity_end_utc")
        p_s_dt = _parse_rfc3339(p_start, "peak_start_utc")
        p_e_dt = _parse_rfc3339(p_end, "peak_end_utc")
        if a_s_dt > a_e_dt:
            raise EventIndexError("invalid_interval", "activity_start_utc must be <= activity_end_utc.")
        if not (a_s_dt <= p_s_dt <= p_e_dt <= a_e_dt):
            raise EventIndexError(
                "invalid_peak_interval",
                "Peak interval [peak_start_utc, peak_end_utc] must lie within [activity_start_utc, activity_end_utc].",
            )
        object.__setattr__(self, "activity_start_utc", a_start)
        object.__setattr__(self, "activity_end_utc", a_end)
        object.__setattr__(self, "peak_start_utc", p_start)
        object.__setattr__(self, "peak_end_utc", p_end)
        object.__setattr__(self, "radiant_ref_utc", r_ref)
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "received_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "expires_utc"))

        object.__setattr__(self, "radiant_epoch", validate_epoch(self.radiant_epoch, "radiant_epoch"))
        object.__setattr__(self, "ra_deg", validate_ra_deg(self.ra_deg, "ra_deg"))
        object.__setattr__(self, "dec_deg", validate_dec_deg(self.dec_deg, "dec_deg"))
        d_ra = _require_real_number(self.drift_ra_deg_per_day, "invalid_drift", "drift_ra_deg_per_day")
        d_dec = _require_real_number(self.drift_dec_deg_per_day, "invalid_drift", "drift_dec_deg_per_day")
        if abs(d_ra) > MAX_RADIANT_DRIFT_DEG_PER_DAY or abs(d_dec) > MAX_RADIANT_DRIFT_DEG_PER_DAY:
            raise EventIndexError(
                "invalid_drift",
                f"Radiant drift must satisfy |drift| <= {MAX_RADIANT_DRIFT_DEG_PER_DAY} deg/day.",
            )
        object.__setattr__(self, "drift_ra_deg_per_day", d_ra)
        object.__setattr__(self, "drift_dec_deg_per_day", d_dec)
        object.__setattr__(
            self,
            "solar_longitude_deg",
            _validate_optional_finite(self.solar_longitude_deg, "invalid_solar_longitude", "solar_longitude_deg", min_val=0.0, max_val=360.0),
        )
        object.__setattr__(
            self,
            "nominal_zhr",
            _validate_optional_finite(self.nominal_zhr, "invalid_zhr", "nominal_zhr", min_val=0.0),
        )
        object.__setattr__(
            self,
            "velocity_km_s",
            _validate_optional_finite(self.velocity_km_s, "invalid_velocity", "velocity_km_s", min_val=0.0),
        )
        object.__setattr__(
            self,
            "population_index",
            _validate_optional_finite(self.population_index, "invalid_population_index", "population_index", min_val=0.0),
        )
        _validate_sha256(self.content_sha256)
        object.__setattr__(self, "cadence_seconds", _validate_cadence_seconds(self.cadence_seconds))
        object.__setattr__(self, "site_ids", _validate_site_ids(self.site_ids))
        object.__setattr__(self, "plan_kinds", _validate_plan_kinds(self.plan_kinds))
        _check_no_private_coords_recursive(self.metadata, "metadata.")

    @property
    def canonical_event_id(self) -> str:
        """One stable event ID for the full shower interval — never split at local midnight."""
        return f"{self.provider_id}:meteor_shower:{self.shower_id}:{self.activity_start_utc[:10]}"

    def radiant_equatorial_at(self, instant_utc: str) -> tuple[float, float]:
        """Linearly drifted radiant (ra_deg, dec_deg) at `instant_utc`."""
        dt = _parse_rfc3339(instant_utc, "instant_utc")
        ref_dt = _parse_rfc3339(self.radiant_ref_utc, "radiant_ref_utc")
        days = (dt - ref_dt).total_seconds() / 86400.0
        ra = (self.ra_deg + self.drift_ra_deg_per_day * days) % 360.0
        dec = self.dec_deg + self.drift_dec_deg_per_day * days
        if not math.isfinite(dec) or not (-90.0 <= dec <= 90.0):
            raise EventIndexError(
                "invalid_declination",
                f"Drifted radiant declination {dec} at {instant_utc} is outside [-90.0, 90.0].",
            )
        return ra, dec

    def to_object_geometry_radiant(self, provenance: Any) -> GeometryRadiant:
        """Bridge to `object_geometry.Radiant` for compatibility with M5 replay helpers."""
        return GeometryRadiant(
            identity=GeometryIdentity(self.shower_id, self.name, self.aliases),
            provenance=provenance,
            epoch_utc=self.radiant_ref_utc,
            ra_deg=self.ra_deg,
            dec_deg=self.dec_deg,
            ra_drift_deg_per_day=self.drift_ra_deg_per_day,
            dec_drift_deg_per_day=self.drift_dec_deg_per_day,
            peak_start_utc=self.peak_start_utc,
            peak_end_utc=self.peak_end_utc,
            ideal_zenithal_hourly_rate=self.nominal_zhr,
        )


@dataclass(frozen=True)
class DeepSkyFieldRecord:
    """Named deep-sky field (SIMBAD / Messier / NGC) with J2000/ICRS extent and provenance."""

    field_id: str
    name: str
    catalogue_id: str
    object_type: str
    ra_deg: float
    dec_deg: float
    epoch: str
    major_arcmin: float
    evidence_kind: str
    minor_arcmin: float | None = None
    position_angle_deg: float = 0.0
    integrated_magnitude: float | None = None
    magnitude_band: str | None = None
    surface_brightness_mag_arcsec2: float | None = None
    catalogue_source: str = "SIMBAD"
    aliases: tuple[str, ...] = ()
    provider_id: str = DEFAULT_PROVIDER_ID
    provider_edition: str = "v1"
    revision: str = "r1"
    revision_seq: int = 0
    release_utc: str | None = None
    received_utc: str | None = None
    expires_utc: str | None = None
    valid_start_utc: str | None = None
    valid_end_utc: str | None = None
    content_sha256: str | None = None
    attribution: str | None = None
    attribution_note: str | None = None
    cadence_seconds: int = 1800
    site_ids: tuple[str, ...] = ()
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check_id(self.field_id, "deep_sky.field_id")
        if type(self.name) is not str or not self.name.strip():
            raise EventIndexError("invalid_title", "deep_sky.name must be non-empty.")
        if type(self.catalogue_id) is not str or not self.catalogue_id.strip():
            raise EventIndexError("invalid_catalogue_id", "deep_sky.catalogue_id must be non-empty.")
        if type(self.object_type) is not str or not self.object_type.strip():
            raise EventIndexError("invalid_object_type", "deep_sky.object_type must be non-empty.")
        _check_id(self.provider_id, "deep_sky.provider_id")
        if type(self.provider_edition) is not str or not self.provider_edition.strip():
            raise EventIndexError("invalid_edition", "deep_sky.provider_edition must be non-empty.")
        if type(self.revision) is not str or not self.revision.strip():
            raise EventIndexError("invalid_revision", "deep_sky.revision must be non-empty.")
        if type(self.revision_seq) is not int or self.revision_seq < 0:
            raise EventIndexError("invalid_revision_seq", "revision_seq must be a non-negative integer.")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "deep_sky.evidence_kind")

        object.__setattr__(self, "ra_deg", validate_ra_deg(self.ra_deg, "ra_deg"))
        object.__setattr__(self, "dec_deg", validate_dec_deg(self.dec_deg, "dec_deg"))
        object.__setattr__(self, "epoch", validate_epoch(self.epoch, "epoch"))
        major, minor = validate_field_extent_arcmin(self.major_arcmin, self.minor_arcmin, label="major_arcmin")
        object.__setattr__(self, "major_arcmin", major)
        object.__setattr__(self, "minor_arcmin", minor)
        object.__setattr__(self, "position_angle_deg", validate_position_angle_deg(self.position_angle_deg))
        object.__setattr__(
            self,
            "integrated_magnitude",
            _validate_optional_finite(self.integrated_magnitude, "invalid_magnitude", "integrated_magnitude"),
        )
        object.__setattr__(
            self,
            "surface_brightness_mag_arcsec2",
            _validate_optional_finite(self.surface_brightness_mag_arcsec2, "invalid_surface_brightness", "surface_brightness_mag_arcsec2"),
        )

        v_start = _norm_nullable_utc(self.valid_start_utc, "valid_start_utc")
        v_end = _norm_nullable_utc(self.valid_end_utc, "valid_end_utc")
        if (v_start is None) != (v_end is None):
            raise EventIndexError("invalid_interval", "Specify both valid_start_utc and valid_end_utc, or neither.")
        if v_start is not None and v_end is not None:
            if _parse_rfc3339(v_start, "valid_start_utc") > _parse_rfc3339(v_end, "valid_end_utc"):
                raise EventIndexError("invalid_interval", "valid_start_utc must be <= valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", v_start)
        object.__setattr__(self, "valid_end_utc", v_end)
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "received_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "expires_utc"))
        _validate_sha256(self.content_sha256)
        object.__setattr__(self, "cadence_seconds", _validate_cadence_seconds(self.cadence_seconds))
        object.__setattr__(self, "site_ids", _validate_site_ids(self.site_ids))
        object.__setattr__(self, "plan_kinds", _validate_plan_kinds(self.plan_kinds))
        _check_no_private_coords_recursive(self.metadata, "metadata.")

    def canonical_event_id(self) -> str:
        if self.valid_start_utc is not None:
            return f"{self.provider_id}:deep_sky:{self.field_id}:{self.valid_start_utc[:10]}"
        return f"{self.provider_id}:deep_sky:{self.field_id}"

    def to_object_geometry_field(self, provenance: Any) -> GeometryField:
        """Bridge to `object_geometry.Field` for compatibility with M5 replay helpers."""
        return GeometryField(
            identity=GeometryIdentity(self.field_id, self.name, (self.catalogue_id, *self.aliases)),
            provenance=provenance,
            epoch_utc=epoch_to_utc(self.epoch),
            ra_deg=self.ra_deg,
            dec_deg=self.dec_deg,
            major_diameter_deg=self.major_arcmin / 60.0,
            minor_diameter_deg=(self.minor_arcmin or self.major_arcmin) / 60.0,
            position_angle_deg=self.position_angle_deg,
            magnitude_band=self.magnitude_band,
            integrated_magnitude=self.integrated_magnitude,
        )


@dataclass(frozen=True)
class CustomCoordinateTarget:
    """Validated user-supplied celestial coordinate target (RA/Dec, epoch, field extent)."""

    target_id: str
    name: str
    ra_deg: float
    dec_deg: float
    epoch: str
    field_extent_arcmin: float
    evidence_kind: str = "simulation"
    minor_arcmin: float | None = None
    position_angle_deg: float = 0.0
    provider_id: str = DEFAULT_PROVIDER_ID
    provider_edition: str = "user-supplied/v1"
    revision: str = "r1"
    revision_seq: int = 0
    release_utc: str | None = None
    received_utc: str | None = None
    expires_utc: str | None = None
    valid_start_utc: str | None = None
    valid_end_utc: str | None = None
    content_sha256: str | None = None
    attribution: str | None = "User-supplied celestial coordinates"
    attribution_note: str | None = (
        "User-supplied RA/Dec target; not verified against a live provider catalogue "
        "or weather forecast, and not a trip-success probability claim."
    )
    cadence_seconds: int = 1800
    site_ids: tuple[str, ...] = ()
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check_id(self.target_id, "custom.target_id")
        if type(self.name) is not str or not self.name.strip():
            raise EventIndexError("invalid_title", "custom.name must be non-empty.")
        _check_id(self.provider_id, "custom.provider_id")
        if type(self.provider_edition) is not str or not self.provider_edition.strip():
            raise EventIndexError("invalid_edition", "custom.provider_edition must be non-empty.")
        if type(self.revision) is not str or not self.revision.strip():
            raise EventIndexError("invalid_revision", "custom.revision must be non-empty.")
        if type(self.revision_seq) is not int or self.revision_seq < 0:
            raise EventIndexError("invalid_revision_seq", "revision_seq must be a non-negative integer.")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "custom.evidence_kind")

        object.__setattr__(self, "ra_deg", validate_ra_deg(self.ra_deg, "ra_deg"))
        object.__setattr__(self, "dec_deg", validate_dec_deg(self.dec_deg, "dec_deg"))
        object.__setattr__(self, "epoch", validate_epoch(self.epoch, "epoch"))
        major, minor = validate_field_extent_arcmin(
            self.field_extent_arcmin, self.minor_arcmin, label="field_extent_arcmin"
        )
        object.__setattr__(self, "field_extent_arcmin", major)
        object.__setattr__(self, "minor_arcmin", minor)
        object.__setattr__(self, "position_angle_deg", validate_position_angle_deg(self.position_angle_deg))

        v_start = _norm_nullable_utc(self.valid_start_utc, "valid_start_utc")
        v_end = _norm_nullable_utc(self.valid_end_utc, "valid_end_utc")
        if (v_start is None) != (v_end is None):
            raise EventIndexError("invalid_interval", "Specify both valid_start_utc and valid_end_utc, or neither.")
        if v_start is not None and v_end is not None:
            if _parse_rfc3339(v_start, "valid_start_utc") > _parse_rfc3339(v_end, "valid_end_utc"):
                raise EventIndexError("invalid_interval", "valid_start_utc must be <= valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", v_start)
        object.__setattr__(self, "valid_end_utc", v_end)
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "received_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "expires_utc"))
        _validate_sha256(self.content_sha256)
        object.__setattr__(self, "cadence_seconds", _validate_cadence_seconds(self.cadence_seconds))
        object.__setattr__(self, "site_ids", _validate_site_ids(self.site_ids))
        object.__setattr__(self, "plan_kinds", _validate_plan_kinds(self.plan_kinds))
        _check_no_private_coords_recursive(self.metadata, "metadata.")

    def canonical_event_id(self) -> str:
        if self.valid_start_utc is not None:
            return f"{self.provider_id}:custom:{self.target_id}:{self.valid_start_utc[:10]}"
        return f"{self.provider_id}:custom:{self.target_id}"


# ---------------------------------------------------------------------------
# Strict payload parsers (IMO calendar extract, SIMBAD entry, custom JSON)
# ---------------------------------------------------------------------------

def validate_custom_target(raw: Mapping[str, Any]) -> CustomCoordinateTarget:
    """Strictly validate a user-supplied custom coordinate JSON dict."""
    if not isinstance(raw, Mapping):
        raise EventIndexError("invalid_type", "Custom target payload must be a JSON object.")
    _check_no_private_coords_recursive(raw)
    allowed = {
        "target_id",
        "name",
        "ra_deg",
        "dec_deg",
        "epoch",
        "field_extent_arcmin",
        "minor_arcmin",
        "position_angle_deg",
        "evidence_kind",
        "provider_id",
        "provider_edition",
        "revision",
        "revision_seq",
        "release_utc",
        "received_utc",
        "expires_utc",
        "valid_start_utc",
        "valid_end_utc",
        "content_sha256",
        "attribution",
        "attribution_note",
        "cadence_seconds",
        "site_ids",
        "plan_kinds",
        "metadata",
    }
    extra = sorted(set(raw.keys()) - allowed)
    if extra:
        raise EventIndexError("unexpected_field", f"Unexpected custom target field(s): {', '.join(extra)}.")
    for req in ("target_id", "name", "ra_deg", "dec_deg", "epoch", "field_extent_arcmin"):
        if req not in raw or raw[req] is None:
            raise EventIndexError("missing_field", f"Missing required custom target field '{req}'.")

    return CustomCoordinateTarget(
        target_id=raw["target_id"],
        name=raw["name"],
        ra_deg=raw["ra_deg"],
        dec_deg=raw["dec_deg"],
        epoch=raw["epoch"],
        field_extent_arcmin=raw["field_extent_arcmin"],
        minor_arcmin=raw.get("minor_arcmin"),
        position_angle_deg=raw.get("position_angle_deg", 0.0),
        evidence_kind=raw.get("evidence_kind", "simulation"),
        provider_id=raw.get("provider_id", DEFAULT_PROVIDER_ID),
        provider_edition=raw.get("provider_edition", "user-supplied/v1"),
        revision=raw.get("revision", "r1"),
        revision_seq=raw.get("revision_seq", 0),
        release_utc=raw.get("release_utc"),
        received_utc=raw.get("received_utc"),
        expires_utc=raw.get("expires_utc"),
        valid_start_utc=raw.get("valid_start_utc"),
        valid_end_utc=raw.get("valid_end_utc"),
        content_sha256=raw.get("content_sha256"),
        attribution=raw.get("attribution", "User-supplied celestial coordinates"),
        attribution_note=raw.get("attribution_note", CustomCoordinateTarget.__dataclass_fields__["attribution_note"].default),
        cadence_seconds=raw.get("cadence_seconds", 1800),
        site_ids=tuple(raw.get("site_ids", ())),
        plan_kinds=tuple(raw.get("plan_kinds", PLAN_KINDS)),
        metadata=dict(raw.get("metadata", {})),
    )


def parse_imo_shower_record(
    raw: Mapping[str, Any],
    *,
    ra_deg: Any,
    dec_deg: Any,
    drift_ra_deg_per_day: float = 0.0,
    drift_dec_deg_per_day: float = 0.0,
    peak_start_utc: str | None = None,
    peak_end_utc: str | None = None,
    radiant_ref_utc: str | None = None,
    evidence_kind: str = "retained",
    provider_id: str = DEFAULT_PROVIDER_ID,
    expires_utc: str | None = None,
    shower_id: str | None = None,
    iau_code: str | None = None,
    source_page: str | None = None,
    cadence_seconds: int = 1800,
    attribution: str = "IMO annual meteor shower calendar (reviewed local extract)",
) -> MeteorShowerRecord:
    """Parse a reviewed local IMO calendar record (matching `source-imo/record.schema.json`)."""
    if not isinstance(raw, Mapping):
        raise EventIndexError("invalid_type", "IMO shower record must be a JSON object.")
    _check_no_private_coords_recursive(raw)
    required = ("edition", "shower", "start", "end", "time_scale", "solar_longitude_deg", "radiant_epoch", "zhr", "received")
    missing = [k for k in required if k not in raw]
    if missing:
        raise EventIndexError("missing_field", f"IMO record missing required field(s): {', '.join(missing)}.")
    if raw["time_scale"] != "UTC":
        raise EventIndexError(
            "unsupported_time_scale",
            f"IMO record time_scale must be normalized to 'UTC' (got {raw['time_scale']!r}).",
        )
    if raw["radiant_epoch"] is None:
        raise EventIndexError(
            "missing_epoch",
            "IMO record omits 'radiant_epoch'; abstain rather than assuming an epoch.",
        )
    slug = shower_id or re.sub(r"[^a-z0-9-]+", "-", str(raw["shower"]).strip().lower()).strip("-")
    start_utc = _norm_utc(raw["start"], "start")
    end_utc = _norm_utc(raw["end"], "end")
    p_start = peak_start_utc if peak_start_utc is not None else start_utc
    p_end = peak_end_utc if peak_end_utc is not None else end_utc
    r_ref = radiant_ref_utc if radiant_ref_utc is not None else p_start
    return MeteorShowerRecord(
        shower_id=slug,
        name=str(raw["shower"]).strip(),
        iau_code=iau_code,
        activity_start_utc=start_utc,
        activity_end_utc=end_utc,
        peak_start_utc=p_start,
        peak_end_utc=p_end,
        radiant_epoch=raw["radiant_epoch"],
        radiant_ref_utc=r_ref,
        ra_deg=ra_deg,
        dec_deg=dec_deg,
        drift_ra_deg_per_day=drift_ra_deg_per_day,
        drift_dec_deg_per_day=drift_dec_deg_per_day,
        solar_longitude_deg=raw["solar_longitude_deg"],
        nominal_zhr=raw["zhr"],
        provider_id=provider_id,
        provider_edition=str(raw["edition"]).strip(),
        revision=str(raw["edition"]).strip(),
        evidence_kind=evidence_kind,
        received_utc=raw["received"],
        expires_utc=expires_utc,
        source_page=source_page,
        attribution=attribution,
        attribution_note=_ZHR_NOTE,
        cadence_seconds=cadence_seconds,
    )


def parse_simbad_field_record(
    raw: Mapping[str, Any],
    *,
    field_id: str,
    name: str,
    catalogue_id: str,
    object_type: str = "deep_sky_object",
    major_arcmin: float,
    minor_arcmin: float | None = None,
    position_angle_deg: float = 0.0,
    integrated_magnitude: float | None = None,
    magnitude_band: str | None = None,
    surface_brightness_mag_arcsec2: float | None = None,
    evidence_kind: str = "retained",
    provider_id: str = DEFAULT_PROVIDER_ID,
    provider_edition: str = "simbad-local/v1",
    expires_utc: str | None = None,
    valid_start_utc: str | None = None,
    valid_end_utc: str | None = None,
    cadence_seconds: int = 1800,
) -> DeepSkyFieldRecord:
    """Parse a SIMBAD-shaped local catalogue dict (accepts `ra_deg` or `ra_hours`)."""
    if not isinstance(raw, Mapping):
        raise EventIndexError("invalid_type", "SIMBAD field record must be a JSON object.")
    _check_no_private_coords_recursive(raw)
    if "ra_deg" in raw and raw["ra_deg"] is not None:
        ra_deg = validate_ra_deg(raw["ra_deg"], "ra_deg")
    elif "ra_hours" in raw and raw["ra_hours"] is not None:
        ra_h = _require_real_number(raw["ra_hours"], "invalid_ra", "ra_hours")
        if not (0.0 <= ra_h < 24.0):
            raise EventIndexError("invalid_ra", f"'ra_hours' must be in [0.0, 24.0) (got {ra_h}).")
        ra_deg = ra_h * 15.0
    else:
        raise EventIndexError("missing_ra", "SIMBAD field record requires 'ra_deg' or 'ra_hours'.")
    if "dec" in raw and raw["dec"] is not None:
        dec_deg = validate_dec_deg(raw["dec"], "dec")
    elif "dec_deg" in raw and raw["dec_deg"] is not None:
        dec_deg = validate_dec_deg(raw["dec_deg"], "dec_deg")
    else:
        raise EventIndexError("missing_declination", "SIMBAD field record requires 'dec_deg' or 'dec'.")
    epoch = raw.get("epoch") or raw.get("frame")
    if epoch is None:
        raise EventIndexError("missing_epoch", "SIMBAD field record requires explicit 'epoch' or 'frame'.")
    return DeepSkyFieldRecord(
        field_id=field_id,
        name=name,
        catalogue_id=catalogue_id,
        object_type=object_type,
        ra_deg=ra_deg,
        dec_deg=dec_deg,
        epoch=epoch,
        major_arcmin=major_arcmin,
        minor_arcmin=minor_arcmin,
        position_angle_deg=position_angle_deg,
        integrated_magnitude=integrated_magnitude,
        magnitude_band=magnitude_band,
        surface_brightness_mag_arcsec2=surface_brightness_mag_arcsec2,
        catalogue_source="SIMBAD",
        aliases=tuple(raw.get("ids", ())) if isinstance(raw.get("ids"), (list, tuple)) else (),
        provider_id=provider_id,
        provider_edition=provider_edition,
        evidence_kind=evidence_kind,
        received_utc=raw.get("received"),
        expires_utc=expires_utc,
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_end_utc,
        attribution="CDS/SIMBAD (local extract)",
        attribution_note="Static J2000/ICRS catalogue coordinates; not a live TAP query or weather forecast.",
        cadence_seconds=cadence_seconds,
        metadata={
            "frame": raw.get("frame"),
            "pmra": raw.get("pmra"),
            "pmdec": raw.get("pmdec"),
            "proper_motion_status": "available" if (raw.get("pmra") is not None and raw.get("pmdec") is not None) else "unknown",
        },
    )


# ---------------------------------------------------------------------------
# Reference named deep-sky fields (literature J2000 values, explicit attribution)
# ---------------------------------------------------------------------------

REFERENCE_DEEP_SKY_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "field_id": "m31",
        "name": "Andromeda Galaxy (M31)",
        "catalogue_id": "M31",
        "aliases": ("NGC 224", "Andromeda Galaxy"),
        "object_type": "galaxy",
        "ra_deg": 10.6847,
        "dec_deg": 41.2687,
        "epoch": "J2000",
        "major_arcmin": 178.0,
        "minor_arcmin": 63.0,
        "position_angle_deg": 35.0,
        "integrated_magnitude": 3.4,
        "magnitude_band": "V",
        "surface_brightness_mag_arcsec2": 22.0,
    },
    {
        "field_id": "m42",
        "name": "Orion Nebula (M42)",
        "catalogue_id": "M42",
        "aliases": ("NGC 1976", "Orion Nebula"),
        "object_type": "emission_nebula",
        "ra_deg": 83.8221,
        "dec_deg": -5.3911,
        "epoch": "J2000",
        "major_arcmin": 85.0,
        "minor_arcmin": 60.0,
        "position_angle_deg": 0.0,
        "integrated_magnitude": 4.0,
        "magnitude_band": "V",
        "surface_brightness_mag_arcsec2": 21.0,
    },
    {
        "field_id": "m45",
        "name": "Pleiades (M45)",
        "catalogue_id": "M45",
        "aliases": ("Seven Sisters", "Melotte 22"),
        "object_type": "open_cluster",
        "ra_deg": 56.75,
        "dec_deg": 24.1167,
        "epoch": "J2000",
        "major_arcmin": 110.0,
        "minor_arcmin": 110.0,
        "position_angle_deg": 0.0,
        "integrated_magnitude": 1.6,
        "magnitude_band": "V",
        "surface_brightness_mag_arcsec2": None,
    },
    {
        "field_id": "ngc-7000",
        "name": "North America Nebula (NGC 7000)",
        "catalogue_id": "NGC 7000",
        "aliases": ("Caldwell 20", "North America Nebula"),
        "object_type": "emission_nebula",
        "ra_deg": 314.68,
        "dec_deg": 44.33,
        "epoch": "J2000",
        "major_arcmin": 120.0,
        "minor_arcmin": 100.0,
        "position_angle_deg": 0.0,
        "integrated_magnitude": 4.0,
        "magnitude_band": "V",
        "surface_brightness_mag_arcsec2": 23.0,
    },
)


def build_reference_deep_sky_fields(
    *,
    evidence_kind: str = "retained",
    provider_id: str = DEFAULT_PROVIDER_ID,
    received_utc: str | None = None,
    expires_utc: str | None = None,
    valid_start_utc: str | None = None,
    valid_end_utc: str | None = None,
    cadence_seconds: int = 1800,
) -> list[DeepSkyFieldRecord]:
    """Instantiate built-in literature J2000 deep-sky entries with explicit freshness metadata.

    Callers must supply `received_utc` and `expires_utc` explicitly when treating
    these entries as eligible catalogue context; leaving them `None` honestly
    surfaces as `excluded` / `stale` rather than fabricating freshness.
    """
    records: list[DeepSkyFieldRecord] = []
    for entry in REFERENCE_DEEP_SKY_FIELDS:
        records.append(
            DeepSkyFieldRecord(
                field_id=entry["field_id"],
                name=entry["name"],
                catalogue_id=entry["catalogue_id"],
                object_type=entry["object_type"],
                ra_deg=entry["ra_deg"],
                dec_deg=entry["dec_deg"],
                epoch=entry["epoch"],
                major_arcmin=entry["major_arcmin"],
                minor_arcmin=entry["minor_arcmin"],
                position_angle_deg=entry["position_angle_deg"],
                integrated_magnitude=entry["integrated_magnitude"],
                magnitude_band=entry["magnitude_band"],
                surface_brightness_mag_arcsec2=entry["surface_brightness_mag_arcsec2"],
                catalogue_source="Messier/NGC J2000 literature reference",
                aliases=entry["aliases"],
                provider_id=provider_id,
                provider_edition="messier-ngc-j2000-ref/v1",
                revision="r1",
                evidence_kind=evidence_kind,
                received_utc=received_utc,
                expires_utc=expires_utc,
                valid_start_utc=valid_start_utc,
                valid_end_utc=valid_end_utc,
                attribution="Published Messier/NGC J2000 literature coordinates",
                attribution_note=(
                    "Static J2000 reference coordinates (not a live SIMBAD TAP response, "
                    "not a weather forecast, and not a trip-success probability claim)."
                ),
                cadence_seconds=cadence_seconds,
            )
        )
    return records


# ---------------------------------------------------------------------------
# EventAdapter plugin for EventIndex
# ---------------------------------------------------------------------------

class ShowerDeepSkyAdapter:
    """`EventAdapter` plugin for meteor showers, deep-sky fields, and custom RA/Dec targets.

    Enforces a single `evidence_kind` per adapter instance so `provider`,
    `retained`, `simulation`, and `unknown` records are never silently mixed.
    """

    categories: tuple[str, ...] = SHOWER_DEEPSKY_CATEGORIES

    def __init__(
        self,
        *,
        showers: Sequence[MeteorShowerRecord] = (),
        deep_sky_fields: Sequence[DeepSkyFieldRecord] = (),
        custom_targets: Sequence[CustomCoordinateTarget] = (),
        moon_tracks: Sequence[MoonEphemerisTrack] = (),
        provider_id: str = DEFAULT_PROVIDER_ID,
        evidence_kind: str | None = None,
        registered_sites: Mapping[str, ObserverSite] = PUBLIC_SITES,
    ) -> None:
        self.provider_id = _check_id(provider_id, "provider_id")
        self._registered_sites: dict[str, ObserverSite] = dict(registered_sites)
        self._showers: tuple[MeteorShowerRecord, ...] = tuple(showers)
        self._deep_sky: tuple[DeepSkyFieldRecord, ...] = tuple(deep_sky_fields)
        self._custom: tuple[CustomCoordinateTarget, ...] = tuple(custom_targets)
        self._moon_tracks: tuple[MoonEphemerisTrack, ...] = tuple(moon_tracks)

        all_records: list[Any] = [*self._showers, *self._deep_sky, *self._custom]
        for rec in all_records:
            for sid in rec.site_ids:
                if sid not in self._registered_sites:
                    raise EventIndexError("unknown_site", f"Record references unknown site '{sid}'.")
        for mt in self._moon_tracks:
            if mt.site_id not in self._registered_sites:
                raise EventIndexError("unknown_site", f"Moon track references unknown site '{mt.site_id}'.")

        kinds = sorted({rec.evidence_kind for rec in all_records})
        if evidence_kind is not None:
            _check_enum(evidence_kind, EVIDENCE_KINDS, "evidence_kind")
            mismatched = [k for k in kinds if k != evidence_kind]
            if mismatched:
                raise EventIndexError(
                    "mixed_evidence_kinds",
                    f"Adapter '{self.provider_id}' requires evidence_kind='{evidence_kind}', found {mismatched}.",
                )
            self.evidence_kind = evidence_kind
        elif len(kinds) == 1:
            self.evidence_kind = kinds[0]
        elif not kinds:
            self.evidence_kind = "unknown"
        else:
            raise EventIndexError(
                "mixed_evidence_kinds",
                f"Adapter '{self.provider_id}' cannot mix evidence kinds {kinds}; register separate adapters.",
            )

    def coverage(self) -> Sequence[CoverageSpan]:
        spans: list[CoverageSpan] = []
        for s in self._showers:
            spans.append(
                CoverageSpan(
                    provider_id=self.provider_id,
                    categories=("meteor_shower",),
                    start_utc=s.activity_start_utc,
                    end_utc=s.activity_end_utc,
                    site_ids=s.site_ids,
                    evidence_kind=self.evidence_kind,
                    release_utc=s.release_utc,
                    received_utc=s.received_utc,
                    expires_utc=s.expires_utc,
                    plan_kinds=s.plan_kinds,
                    note=f"Meteor shower {s.name} ({s.provider_edition})",
                )
            )
        for f in self._deep_sky:
            if f.valid_start_utc is not None and f.valid_end_utc is not None:
                spans.append(
                    CoverageSpan(
                        provider_id=self.provider_id,
                        categories=("deep_sky",),
                        start_utc=f.valid_start_utc,
                        end_utc=f.valid_end_utc,
                        site_ids=f.site_ids,
                        evidence_kind=self.evidence_kind,
                        release_utc=f.release_utc,
                        received_utc=f.received_utc,
                        expires_utc=f.expires_utc,
                        plan_kinds=f.plan_kinds,
                        note=f"Deep-sky field {f.catalogue_id} ({f.provider_edition})",
                    )
                )
        for c in self._custom:
            if c.valid_start_utc is not None and c.valid_end_utc is not None:
                spans.append(
                    CoverageSpan(
                        provider_id=self.provider_id,
                        categories=("custom",),
                        start_utc=c.valid_start_utc,
                        end_utc=c.valid_end_utc,
                        site_ids=c.site_ids,
                        evidence_kind=self.evidence_kind,
                        release_utc=c.release_utc,
                        received_utc=c.received_utc,
                        expires_utc=c.expires_utc,
                        plan_kinds=c.plan_kinds,
                        note=f"Custom coordinate target {c.name}",
                    )
                )
        return spans

    def _build_fixed_site_tracks(
        self,
        ra_deg: float,
        dec_deg: float,
        instants: Sequence[datetime],
        site_ids: Sequence[str],
        cutoff_dt: datetime,
        as_of_dt: datetime,
    ) -> tuple[dict[str, tuple[SkyPoint, ...]], dict[str, Any]]:
        vec = _vector(ra_deg, dec_deg)
        tracks: dict[str, tuple[SkyPoint, ...]] = {}
        moon_sep_by_site: dict[str, Any] = {}
        for sid in site_ids:
            site = self._registered_sites.get(sid)
            if site is None:
                continue
            pts: list[SkyPoint] = []
            for dt in instants:
                hz = _horizontal(site, dt, vec, finite_distance=False)
                pts.append(SkyPoint(_format_utc(dt), hz["azimuth_deg"], hz["altitude_deg"]))
            tracks[sid] = tuple(pts)
            m_track, _m_status, m_reasons = select_eligible_moon_track(self._moon_tracks, sid, cutoff_dt, as_of_dt)
            moon_sep_by_site[sid] = compute_moon_separation_for_track(
                pts, m_track, unavailable_reasons=m_reasons
            )
        return tracks, moon_sep_by_site

    def _shower_edition(
        self,
        s: MeteorShowerRecord,
        site_ids: tuple[str, ...],
        cutoff_dt: datetime,
        as_of_dt: datetime,
    ) -> EventEdition:
        a_start_dt = _parse_rfc3339(s.activity_start_utc, "activity_start_utc")
        a_end_dt = _parse_rfc3339(s.activity_end_utc, "activity_end_utc")
        p_start_dt = _parse_rfc3339(s.peak_start_utc, "peak_start_utc")
        p_end_dt = _parse_rfc3339(s.peak_end_utc, "peak_end_utc")
        instants = _sample_utc_grid(
            a_start_dt, a_end_dt, s.cadence_seconds, extra_instants=(p_start_dt, p_end_dt)
        )

        # Compute moving radiant positions once per UTC instant (UTC join).
        radiant_samples: list[dict[str, Any]] = []
        vectors: list[tuple[datetime, str, tuple[float, float, float]]] = []
        for dt in instants:
            ts = _format_utc(dt)
            ra_t, dec_t = s.radiant_equatorial_at(ts)
            radiant_samples.append({
                "valid_utc": ts,
                "local": to_st_johns_display(ts),
                "ra_deg": round(ra_t, 4),
                "dec_deg": round(dec_t, 4),
            })
            vectors.append((dt, ts, _vector(ra_t, dec_t)))

        active_sites = [sid for sid in site_ids if (not s.site_ids or sid in s.site_ids)]
        tracks: dict[str, tuple[SkyPoint, ...]] = {}
        moon_sep_by_site: dict[str, Any] = {}
        peak_alt_by_site: dict[str, Any] = {}
        for sid in active_sites:
            site = self._registered_sites.get(sid)
            if site is None:
                continue
            pts: list[SkyPoint] = []
            for dt, ts, vec in vectors:
                hz = _horizontal(site, dt, vec, finite_distance=False)
                pts.append(SkyPoint(ts, hz["azimuth_deg"], hz["altitude_deg"]))
            tracks[sid] = tuple(pts)
            best = max(pts, key=lambda p: p.altitude_deg)
            peak_alt_by_site[sid] = {
                "valid_utc": best.valid_utc,
                "local": to_st_johns_display(best.valid_utc),
                "altitude_deg": round(best.altitude_deg, 3),
                "azimuth_deg": round(best.azimuth_deg, 3),
                "compass": _compass_label(best.azimuth_deg),
            }
            m_track, _m_status, m_reasons = select_eligible_moon_track(self._moon_tracks, sid, cutoff_dt, as_of_dt)
            moon_sep_by_site[sid] = compute_moon_separation_for_track(
                pts, m_track, unavailable_reasons=m_reasons
            )

        tags = tuple(dict.fromkeys((
            "meteor_shower",
            s.shower_id,
            *((s.iau_code.lower(),) if s.iau_code else ()),
            *(a.lower() for a in s.aliases),
            self.evidence_kind,
        )))
        return EventEdition(
            event_id=s.canonical_event_id,
            title=f"{s.name} meteor shower",
            summary=(
                f"Activity interval with moving radiant ({s.radiant_epoch}). "
                "Nominal ZHR is an idealized reference, not a guaranteed observed rate."
            ),
            category="meteor_shower",
            provider_id=self.provider_id,
            provider_edition=s.provider_edition,
            revision=s.revision,
            revision_seq=s.revision_seq,
            release_utc=s.release_utc,
            received_utc=s.received_utc,
            valid_start_utc=s.activity_start_utc,
            valid_end_utc=s.activity_end_utc,
            expires_utc=s.expires_utc,
            evidence_kind=self.evidence_kind,
            target_id=s.shower_id,
            tags=tags,
            site_ids=s.site_ids,
            content_sha256=s.content_sha256,
            attribution=s.attribution or f"{self.provider_id} meteor shower catalogue",
            attribution_note=s.attribution_note or _ZHR_NOTE,
            sky_tracks=tracks,
            plan_kinds=s.plan_kinds,
            metadata={
                **dict(s.metadata),
                "adapter_version": ADAPTER_VERSION,
                "display_timezone": DISPLAY_TIMEZONE,
                "equatorial_frame": EQUATORIAL,
                "horizontal_frame": HORIZONTAL,
                "shower_id": s.shower_id,
                "iau_code": s.iau_code,
                "source_page": s.source_page,
                "solar_longitude_deg": s.solar_longitude_deg,
                "velocity_km_s": s.velocity_km_s,
                "population_index": s.population_index,
                "peak_start_utc": s.peak_start_utc,
                "peak_end_utc": s.peak_end_utc,
                "peak_start_local": to_st_johns_display(s.peak_start_utc),
                "peak_end_local": to_st_johns_display(s.peak_end_utc),
                "radiant": {
                    "epoch": s.radiant_epoch,
                    "ref_utc": s.radiant_ref_utc,
                    "ra_deg": s.ra_deg,
                    "dec_deg": s.dec_deg,
                    "drift_ra_deg_per_day": s.drift_ra_deg_per_day,
                    "drift_dec_deg_per_day": s.drift_dec_deg_per_day,
                    "model": "linear RA and declination drift per UTC day",
                    "samples": radiant_samples,
                },
                "zhr": {
                    "nominal_zhr": s.nominal_zhr,
                    "unit": "meteors/hour (idealized zenithal hourly rate)",
                    "zhr_is_guaranteed_rate": False,
                    "observed_rate_status": "uncalibrated_reference_only",
                    "attenuation_factors": list(_ZHR_ATTENUATION_FACTORS),
                    "note": _ZHR_NOTE,
                },
                "peak_altitude_by_site": peak_alt_by_site,
                "moon_separation": moon_sep_by_site,
                "probability_claim_status": "none",
            },
        )

    def _deep_sky_edition(
        self,
        f: DeepSkyFieldRecord,
        req_start_dt: datetime,
        req_end_dt: datetime,
        site_ids: tuple[str, ...],
        cutoff_dt: datetime,
        as_of_dt: datetime,
    ) -> EventEdition | None:
        if f.valid_start_utc is not None and f.valid_end_utc is not None:
            w_start_dt = _parse_rfc3339(f.valid_start_utc, "valid_start_utc")
            w_end_dt = _parse_rfc3339(f.valid_end_utc, "valid_end_utc")
            v_start_utc, v_end_utc = f.valid_start_utc, f.valid_end_utc
        else:
            if (req_end_dt - req_start_dt).total_seconds() > MAX_OPEN_QUERY_DAYS * 86400:
                raise EventIndexError(
                    "query_window_too_wide",
                    f"Open-ended deep-sky track queries are bounded to {MAX_OPEN_QUERY_DAYS} days.",
                )
            w_start_dt, w_end_dt = req_start_dt, req_end_dt
            v_start_utc, v_end_utc = _format_utc(w_start_dt), _format_utc(w_end_dt)

        instants = _sample_utc_grid(w_start_dt, w_end_dt, f.cadence_seconds)
        active_sites = tuple(sid for sid in site_ids if (not f.site_ids or sid in f.site_ids))
        tracks, moon_sep_by_site = self._build_fixed_site_tracks(
            f.ra_deg, f.dec_deg, instants, active_sites, cutoff_dt, as_of_dt
        )
        tags = tuple(dict.fromkeys((
            "deep_sky",
            f.field_id,
            f.catalogue_id.lower(),
            f.object_type.lower(),
            *(a.lower() for a in f.aliases),
            self.evidence_kind,
        )))
        return EventEdition(
            event_id=f.canonical_event_id(),
            title=f.name,
            summary=(
                f"{f.catalogue_id} ({f.object_type}) at RA {f.ra_deg:.4f}°, Dec {f.dec_deg:.4f}° "
                f"({f.epoch}), extent {f.major_arcmin:.1f}×{f.minor_arcmin:.1f} arcmin."
            ),
            category="deep_sky",
            provider_id=self.provider_id,
            provider_edition=f.provider_edition,
            revision=f.revision,
            revision_seq=f.revision_seq,
            release_utc=f.release_utc,
            received_utc=f.received_utc,
            valid_start_utc=v_start_utc,
            valid_end_utc=v_end_utc,
            expires_utc=f.expires_utc,
            evidence_kind=self.evidence_kind,
            target_id=f.field_id,
            tags=tags,
            site_ids=f.site_ids,
            content_sha256=f.content_sha256,
            attribution=f.attribution or f"{f.catalogue_source} catalogue",
            attribution_note=f.attribution_note or (
                "Static equatorial coordinates propagated as airless topocentric bearings; "
                "not a weather forecast or trip-success probability claim."
            ),
            sky_tracks=tracks,
            plan_kinds=f.plan_kinds,
            metadata={
                **dict(f.metadata),
                "adapter_version": ADAPTER_VERSION,
                "display_timezone": DISPLAY_TIMEZONE,
                "equatorial_frame": EQUATORIAL,
                "horizontal_frame": HORIZONTAL,
                "catalogue_id": f.catalogue_id,
                "catalogue_source": f.catalogue_source,
                "object_type": f.object_type,
                "ra_deg": f.ra_deg,
                "dec_deg": f.dec_deg,
                "epoch": f.epoch,
                "field_extent_arcmin": f.major_arcmin,
                "major_arcmin": f.major_arcmin,
                "minor_arcmin": f.minor_arcmin,
                "major_diameter_deg": round(f.major_arcmin / 60.0, 5),
                "minor_diameter_deg": round((f.minor_arcmin or f.major_arcmin) / 60.0, 5),
                "position_angle_deg": f.position_angle_deg,
                "integrated_magnitude": f.integrated_magnitude,
                "magnitude_band": f.magnitude_band,
                "surface_brightness_mag_arcsec2": f.surface_brightness_mag_arcsec2,
                "moon_separation": moon_sep_by_site,
                "probability_claim_status": "none",
            },
        )

    def _custom_edition(
        self,
        c: CustomCoordinateTarget,
        req_start_dt: datetime,
        req_end_dt: datetime,
        site_ids: tuple[str, ...],
        cutoff_dt: datetime,
        as_of_dt: datetime,
    ) -> EventEdition:
        if c.valid_start_utc is not None and c.valid_end_utc is not None:
            w_start_dt = _parse_rfc3339(c.valid_start_utc, "valid_start_utc")
            w_end_dt = _parse_rfc3339(c.valid_end_utc, "valid_end_utc")
            v_start_utc, v_end_utc = c.valid_start_utc, c.valid_end_utc
        else:
            if (req_end_dt - req_start_dt).total_seconds() > MAX_OPEN_QUERY_DAYS * 86400:
                raise EventIndexError(
                    "query_window_too_wide",
                    f"Open-ended custom coordinate queries are bounded to {MAX_OPEN_QUERY_DAYS} days.",
                )
            w_start_dt, w_end_dt = req_start_dt, req_end_dt
            v_start_utc, v_end_utc = _format_utc(w_start_dt), _format_utc(w_end_dt)

        instants = _sample_utc_grid(w_start_dt, w_end_dt, c.cadence_seconds)
        active_sites = tuple(sid for sid in site_ids if (not c.site_ids or sid in c.site_ids))
        tracks, moon_sep_by_site = self._build_fixed_site_tracks(
            c.ra_deg, c.dec_deg, instants, active_sites, cutoff_dt, as_of_dt
        )
        return EventEdition(
            event_id=c.canonical_event_id(),
            title=c.name,
            summary=(
                f"Custom coordinates RA {c.ra_deg:.4f}°, Dec {c.dec_deg:.4f}° ({c.epoch}), "
                f"field extent {c.field_extent_arcmin:.1f}×{c.minor_arcmin:.1f} arcmin."
            ),
            category="custom",
            provider_id=self.provider_id,
            provider_edition=c.provider_edition,
            revision=c.revision,
            revision_seq=c.revision_seq,
            release_utc=c.release_utc,
            received_utc=c.received_utc,
            valid_start_utc=v_start_utc,
            valid_end_utc=v_end_utc,
            expires_utc=c.expires_utc,
            evidence_kind=self.evidence_kind,
            target_id=c.target_id,
            tags=("custom", c.target_id, self.evidence_kind),
            site_ids=c.site_ids,
            content_sha256=c.content_sha256,
            attribution=c.attribution,
            attribution_note=c.attribution_note,
            sky_tracks=tracks,
            plan_kinds=c.plan_kinds,
            metadata={
                **dict(c.metadata),
                "adapter_version": ADAPTER_VERSION,
                "display_timezone": DISPLAY_TIMEZONE,
                "equatorial_frame": EQUATORIAL,
                "horizontal_frame": HORIZONTAL,
                "ra_deg": c.ra_deg,
                "dec_deg": c.dec_deg,
                "epoch": c.epoch,
                "field_extent_arcmin": c.field_extent_arcmin,
                "major_arcmin": c.field_extent_arcmin,
                "minor_arcmin": c.minor_arcmin,
                "major_diameter_deg": round(c.field_extent_arcmin / 60.0, 5),
                "minor_diameter_deg": round((c.minor_arcmin or c.field_extent_arcmin) / 60.0, 5),
                "position_angle_deg": c.position_angle_deg,
                "moon_separation": moon_sep_by_site,
                "probability_claim_status": "none",
            },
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
        req_start_dt = _parse_rfc3339(start_utc, "start_utc")
        req_end_dt = _parse_rfc3339(end_utc, "end_utc")
        cutoff_dt = _parse_rfc3339(decision_cutoff_utc, "decision_cutoff_utc")
        as_of_dt = _parse_rfc3339(as_of_utc, "as_of_utc")

        out: list[EventEdition] = []
        for s in self._showers:
            out.append(self._shower_edition(s, site_ids, cutoff_dt, as_of_dt))
        for f in self._deep_sky:
            ed = self._deep_sky_edition(f, req_start_dt, req_end_dt, site_ids, cutoff_dt, as_of_dt)
            if ed is not None:
                out.append(ed)
        for c in self._custom:
            out.append(self._custom_edition(c, req_start_dt, req_end_dt, site_ids, cutoff_dt, as_of_dt))
        return out


def register_shower_deepsky_adapter(
    index: EventIndex,
    adapter: ShowerDeepSkyAdapter,
) -> None:
    """Register a `ShowerDeepSkyAdapter` instance on an `EventIndex`."""
    index.register_adapter(adapter)
