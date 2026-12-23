"""Planets, Moon phases, twilight, and dark observing window adapter (M6.2.2 / #829).

Extends the retained Horizons and Sun/Moon adapters into an `EventAdapter`
plugin for `event_index.py` covering categories `planets` and `moon_dark_sky`
(including general moonless stargazing windows).

Design guarantees:
- **ADR 0001:** All joins use UTC; display metadata uses `America/St_Johns`
  with explicit `crosses_local_midnight` flags. Release, receipt, valid, and
  expiry timestamps are tracked separately. Cross-body products (Moon phase
  from Sun+Moon, dark-sky windows from Sun+Moon) never incorporate late
  editions received or released after `decision_cutoff_utc`.
- **ADR 0002:** Explicit `evidence_kind` (`provider`, `retained`, `simulation`,
  `unknown`). No silent mixing of evidence kinds inside one adapter instance,
  no silent fallback to fixtures or other sites, no uncalibrated trip-success
  probability claims (`probability_claim_status == "none"`).
- **Gap safety (critical invariant):** Whenever an ephemeris table has a
  missing interval (leading, interior, trailing, or empty) exceeding
  `max_gap_seconds`, interpolation is **suppressed** across the gap. Tracks
  split into contiguous segments, gap intervals stay explicitly `unavailable` /
  `unknown`, and potential crossings inside a gap are logged in
  `suppressed_events` / `suppressed_crossings` rather than interpolated.
- **Convention disclosure:** Horizons `AIRLESS` topocentric center altitude
  excludes weather-dependent atmospheric refraction and solar/lunar
  semi-diameter; twilight bounds (`-6°`, `-12°`, `-18°`) and rise/set (`0°`)
  are evaluated in that declared geometric center convention.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from m4.sky import sample as m4_sky_sample

from .event_geometry import FRAME, PUBLIC_SITES, ObserverSite, WINDOWS
from .event_index import (
    CoverageSpan,
    EventEdition,
    EventIndex,
    EventIndexError,
    HorizonProfile,
    SkyPoint,
    _check_enum,
    _check_id,
    _check_no_private_coords_in_dict,
    _compass_label,
    _format_utc,
    _interpolate_azimuth,
    _norm_nullable_utc,
    _norm_utc,
    _parse_rfc3339,
    intersect_site_horizon,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PLAN_KINDS,
    _SHA256_RE,
    _SITE_ID_RE,
    to_st_johns_display,
)


ADAPTER_VERSION = "avalon-planets-moon/v1"
DEFAULT_PROVIDER_ID = "avalon-planets-moon"
PLANETS_MOON_CATEGORIES: tuple[str, ...] = ("planets", "moon_dark_sky")
DEFAULT_JUPITER_DIR = Path(__file__).resolve().parents[4] / "docs/experiments/18-jupiter-track"

_JUPITER_FILES: dict[str, str] = {
    "st-johns": "stjohns.json",
    "whitbourne": "whitbourne.json",
}

HORIZON_THRESHOLD_DEG = 0.0
CIVIL_TWILIGHT_DEG = -6.0
NAUTICAL_TWILIGHT_DEG = -12.0
ASTRONOMICAL_TWILIGHT_DEG = -18.0

TWILIGHT_THRESHOLDS_DEG: tuple[tuple[str, float, str, str], ...] = (
    ("horizon", HORIZON_THRESHOLD_DEG, "sunrise", "sunset"),
    ("civil", CIVIL_TWILIGHT_DEG, "civil_dawn", "civil_dusk"),
    ("nautical", NAUTICAL_TWILIGHT_DEG, "nautical_dawn", "nautical_dusk"),
    ("astronomical", ASTRONOMICAL_TWILIGHT_DEG, "astronomical_dawn", "astronomical_dusk"),
)

DARK_SKY_BANDS: tuple[str, ...] = (
    "daylight",
    "civil_twilight",
    "nautical_twilight",
    "astronomical_twilight",
    "astronomical_darkness",
)

MOON_PHASE_BANDS: tuple[str, ...] = (
    "new_moon",
    "waxing_crescent",
    "first_quarter",
    "waxing_gibbous",
    "full_moon",
    "waning_gibbous",
    "last_quarter",
    "waning_crescent",
)

# Max azimuth step accepted for meridian-crossing linear interpolation (avoids
# the ambiguous 180-degree opposite-arc seam).
_MAX_MERIDIAN_ARC_DEG = 120.0
_EPS = 1e-9

_DEFAULT_CONVENTION_NOTE = (
    "Topocentric AIRLESS body-center altitude/azimuth (true north clockwise); "
    "excludes weather-dependent atmospheric refraction and solar/lunar semi-diameter."
)
_PHASE_APPROXIMATION_NOTE = (
    "Geometric approximation from contemporaneous airless topocentric Sun/Moon bearings; "
    "omits Earth-Moon/Sun distance ratio (~0.2%) and libration."
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _interval_record(start_dt: datetime, end_dt: datetime, **extra: Any) -> dict[str, Any]:
    s_utc = _format_utc(start_dt)
    e_utc = _format_utc(end_dt)
    s_loc = to_st_johns_display(s_utc)
    e_loc = to_st_johns_display(e_utc)
    return {
        "start_utc": s_utc,
        "end_utc": e_utc,
        "duration_seconds": round((end_dt - start_dt).total_seconds(), 3),
        "start_local": s_loc,
        "end_local": e_loc,
        "crosses_local_midnight": s_loc["local_date"] != e_loc["local_date"],
        **extra,
    }


def _gap_record(start_dt: datetime, end_dt: datetime, *, kind: str, reason: str = "missing_ephemeris_interval") -> dict[str, Any]:
    return _interval_record(
        start_dt,
        end_dt,
        kind=kind,
        status="unavailable",
        geometry="unknown",
        reason=reason,
    )


def _signed_angle_diff(target_deg: float, ref_deg: float) -> float:
    """Signed shortest-arc difference (target - ref) in (-180, 180]."""
    return ((target_deg - ref_deg + 180.0) % 360.0) - 180.0


def _sun_band(altitude_deg: float) -> str:
    if altitude_deg >= HORIZON_THRESHOLD_DEG:
        return "daylight"
    if altitude_deg >= CIVIL_TWILIGHT_DEG:
        return "civil_twilight"
    if altitude_deg >= NAUTICAL_TWILIGHT_DEG:
        return "nautical_twilight"
    if altitude_deg >= ASTRONOMICAL_TWILIGHT_DEG:
        return "astronomical_twilight"
    return "astronomical_darkness"


def _moon_state(altitude_deg: float) -> str:
    return "moonlit" if altitude_deg >= HORIZON_THRESHOLD_DEG else "moon_below_horizon"


def _topocentric_unit_vector(azimuth_deg: float, altitude_deg: float) -> tuple[float, float, float]:
    az = math.radians(azimuth_deg)
    alt = math.radians(altitude_deg)
    cos_alt = math.cos(alt)
    return (cos_alt * math.sin(az), cos_alt * math.cos(az), math.sin(alt))


def _angular_separation_deg(p1: SkyPoint, p2: SkyPoint) -> float:
    u = _topocentric_unit_vector(p1.azimuth_deg, p1.altitude_deg)
    v = _topocentric_unit_vector(p2.azimuth_deg, p2.altitude_deg)
    dot = max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1] + u[2] * v[2]))
    return math.degrees(math.acos(dot))


def _classify_moon_phase(illumination_fraction: float, trend: str) -> str:
    if illumination_fraction < 0.02:
        return "new_moon"
    if illumination_fraction > 0.98:
        # Distinguish near-full waxing/waning when trend is confidently known;
        # >= 0.995 is labeled full_moon outright.
        if illumination_fraction >= 0.995 or trend == "unknown":
            return "full_moon"
        return "waxing_gibbous" if trend == "waxing" else "waning_gibbous"
    if 0.48 <= illumination_fraction <= 0.52:
        if trend == "waxing":
            return "first_quarter"
        if trend == "waning":
            return "last_quarter"
        return "quarter"
    if illumination_fraction < 0.48:
        if trend == "waxing":
            return "waxing_crescent"
        if trend == "waning":
            return "waning_crescent"
        return "crescent"
    if trend == "waxing":
        return "waxing_gibbous"
    if trend == "waning":
        return "waning_gibbous"
    return "gibbous"


def _is_eligible_at_cutoff(
    release_utc: str | None,
    received_utc: str | None,
    cutoff_dt: datetime,
) -> bool:
    if received_utc is None:
        return False
    rec_dt = _parse_rfc3339(received_utc, "received_utc")
    if rec_dt > cutoff_dt:
        return False
    if release_utc is not None:
        rel_dt = _parse_rfc3339(release_utc, "release_utc")
        if rel_dt > cutoff_dt or rel_dt > rec_dt:
            return False
    return True


def _series_event_date(series: "EphemerisSeries") -> str:
    return (series.valid_start_utc or series.samples[0].valid_utc)[:10]


# ---------------------------------------------------------------------------
# Ephemeris series model
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EphemerisSeries:
    """Dated, site-scoped topocentric ephemeris table with declared step/gap limit."""

    series_id: str
    target_id: str
    title: str
    category: str
    site_id: str
    samples: tuple[SkyPoint, ...]
    cadence_seconds: int
    evidence_kind: str
    provider_id: str = DEFAULT_PROVIDER_ID
    provider_edition: str = "v1"
    revision: str = "r1"
    revision_seq: int = 0
    max_gap_seconds: int | None = None
    release_utc: str | None = None
    received_utc: str | None = None
    expires_utc: str | None = None
    valid_start_utc: str | None = None
    valid_end_utc: str | None = None
    content_sha256: str | None = None
    attribution: str | None = None
    attribution_note: str | None = None
    earth_orientation: str | None = None
    convention: str = FRAME
    assumed_elevation_m: float | None = 50.0
    plan_kinds: tuple[str, ...] = PLAN_KINDS
    missing_rows: tuple[dict[str, Any], ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check_id(self.series_id, "ephemeris_series.series_id")
        _check_id(self.target_id, "ephemeris_series.target_id")
        if type(self.title) is not str or not self.title.strip():
            raise EventIndexError("invalid_title", "EphemerisSeries title must be non-empty.")
        _check_enum(self.category, PLANETS_MOON_CATEGORIES, "ephemeris_series.category")
        _check_id(self.site_id, "ephemeris_series.site_id", _SITE_ID_RE)
        _check_id(self.provider_id, "ephemeris_series.provider_id")
        _check_enum(self.evidence_kind, EVIDENCE_KINDS, "ephemeris_series.evidence_kind")
        if type(self.cadence_seconds) is not int or self.cadence_seconds <= 0:
            raise EventIndexError("invalid_cadence", "cadence_seconds must be a positive integer.")
        eff_max_gap = self.cadence_seconds if self.max_gap_seconds is None else self.max_gap_seconds
        if type(eff_max_gap) is not int or eff_max_gap < self.cadence_seconds:
            raise EventIndexError("invalid_max_gap", "max_gap_seconds must be an integer >= cadence_seconds.")
        object.__setattr__(self, "max_gap_seconds", eff_max_gap)
        if type(self.revision_seq) is not int or self.revision_seq < 0:
            raise EventIndexError("invalid_revision_seq", "revision_seq must be a non-negative integer.")
        object.__setattr__(self, "release_utc", _norm_nullable_utc(self.release_utc, "series.release_utc"))
        object.__setattr__(self, "received_utc", _norm_nullable_utc(self.received_utc, "series.received_utc"))
        object.__setattr__(self, "expires_utc", _norm_nullable_utc(self.expires_utc, "series.expires_utc"))
        if self.content_sha256 is not None:
            if type(self.content_sha256) is not str or not _SHA256_RE.fullmatch(self.content_sha256):
                raise EventIndexError("invalid_sha256", "content_sha256 must be a 64-character lowercase hex digest.")
        for pk in self.plan_kinds:
            _check_enum(pk, PLAN_KINDS, "ephemeris_series.plan_kinds[]")
        _check_no_private_coords_in_dict(self.metadata, "metadata.")

        # Validate ordering & uniqueness of sample timestamps.
        if not isinstance(self.samples, (tuple, list)):
            raise EventIndexError("invalid_samples", "samples must be a sequence of SkyPoint.")
        ordered = sorted(self.samples, key=lambda pt: _parse_rfc3339(pt.valid_utc, "sample.valid_utc"))
        seen: set[str] = set()
        for pt in ordered:
            if pt.valid_utc in seen:
                raise EventIndexError("duplicate_timestamp", f"Duplicate sample timestamp '{pt.valid_utc}'.")
            seen.add(pt.valid_utc)
        object.__setattr__(self, "samples", tuple(ordered))

        v_start = _norm_nullable_utc(self.valid_start_utc, "series.valid_start_utc")
        v_end = _norm_nullable_utc(self.valid_end_utc, "series.valid_end_utc")
        if v_start is None and ordered:
            v_start = ordered[0].valid_utc
        if v_end is None and ordered:
            v_end = ordered[-1].valid_utc
        if v_start is None or v_end is None:
            raise EventIndexError(
                "empty_series_without_window",
                "An empty EphemerisSeries requires explicit valid_start_utc and valid_end_utc.",
            )
        if _parse_rfc3339(v_start, "valid_start_utc") > _parse_rfc3339(v_end, "valid_end_utc"):
            raise EventIndexError("invalid_interval", "valid_start_utc must be <= valid_end_utc.")
        object.__setattr__(self, "valid_start_utc", v_start)
        object.__setattr__(self, "valid_end_utc", v_end)

    def sample_map(self) -> dict[str, SkyPoint]:
        return {pt.valid_utc: pt for pt in self.samples}


# ---------------------------------------------------------------------------
# Strict NASA/JPL Horizons JSON parser (gap-preserving, no interpolation)
# ---------------------------------------------------------------------------

def _parse_step_seconds(text: str, declared: int | None) -> int:
    if declared is not None:
        return declared
    match = re.search(r"Step-size\s*:\s*(\d+)\s*(minute|minutes|min|m|hour|hours|hr|h|second|seconds|sec|s)\b", text, re.I)
    if not match:
        raise EventIndexError("missing_step_size", "Horizons response omits Step-size and cadence_seconds was not provided.")
    amount = int(match.group(1))
    unit = match.group(2).lower()
    if unit.startswith("h"):
        return amount * 3600
    if unit.startswith("m"):
        return amount * 60
    return amount


def parse_horizons_ephemeris(
    document: Mapping[str, Any],
    *,
    site_id: str,
    target_id: str,
    category: str,
    series_id: str | None = None,
    title: str | None = None,
    cadence_seconds: int | None = None,
    max_gap_seconds: int | None = None,
    expected_target_number: str | None = None,
    registered_sites: Mapping[str, ObserverSite] = PUBLIC_SITES,
    evidence_kind: str = "retained",
    provider_id: str = DEFAULT_PROVIDER_ID,
    received_utc: str | None = None,
    release_utc: str | None = None,
    expires_utc: str | None = None,
    content_sha256: str | None = None,
    valid_start_utc: str | None = None,
    valid_end_utc: str | None = None,
    attribution_note: str | None = None,
    raw_bytes: bytes | None = None,
) -> EphemerisSeries:
    """Parse a NASA/JPL Horizons API JSON envelope into an `EphemerisSeries`.

    Accepts either:
    - A retained wrapper dict (`{"request": ..., "response": {...}, "received_utc": ...}`),
      matching `docs/experiments/18-jupiter-track/*.json`, or
    - A raw API response dict (`{"signature": {...}, "result": "..."}`).

    Missing/``n.a.`` rows are never filled or interpolated; they are recorded
    in `missing_rows` so downstream segmentation explicitly marks the gap `unknown`.
    """
    if site_id not in registered_sites:
        raise EventIndexError("unknown_site", f"Unknown public site '{site_id}'.")
    site = registered_sites[site_id]
    if not isinstance(document, Mapping):
        raise EventIndexError("invalid_horizons_document", "Horizons document must be a JSON object.")

    response = document.get("response") if isinstance(document.get("response"), Mapping) else document
    if response.get("error"):
        raise EventIndexError("horizons_error", "Horizons API response contains an error.")
    sig = response.get("signature")
    if not isinstance(sig, Mapping) or sig.get("source") != "NASA/JPL Horizons API" or not sig.get("version"):
        raise EventIndexError("invalid_horizons_signature", "Missing or invalid NASA/JPL Horizons API signature.")
    text = response.get("result")
    if type(text) is not str or not text.strip():
        raise EventIndexError("missing_horizons_result", "Horizons response omits result text.")

    if expected_target_number is not None:
        pat = rf"Target body name:\s*[^\n]*\(\s*{re.escape(expected_target_number)}\s*\)"
        if not re.search(pat, text):
            raise EventIndexError("horizons_target_mismatch", f"Horizons target body does not match ID {expected_target_number}.")

    geo_match = re.search(r"Center geodetic\s*:\s*([-+0-9.]+),\s*([-+0-9.]+),\s*([-+0-9.]+)", text)
    if not geo_match:
        raise EventIndexError("horizons_missing_site", "Horizons response omits Center geodetic coordinates.")
    resp_lon, resp_lat, resp_h_km = map(float, geo_match.groups())
    expected_h_km = site.height_m / 1000.0
    if (
        abs(_signed_angle_diff(resp_lon, site.longitude_deg)) > 1e-4
        or abs(resp_lat - site.latitude_deg) > 1e-4
        or abs(resp_h_km - expected_h_km) > 1e-3
    ):
        raise EventIndexError(
            "horizons_site_mismatch",
            f"Horizons geodetic observer does not match registered site '{site_id}'.",
        )

    if (
        not re.search(r"Atmos refraction:\s*NO\s*\(AIRLESS\)", text)
        or "Date__(UT)__HR:MN" not in text
        or not re.search(r"(?:Azimuth|Azi)_\(a-app\)", text)
        or not re.search(r"(?:Elevation|Elev)_\(a-app\)", text)
    ):
        raise EventIndexError("horizons_convention_mismatch", "Horizons table does not match AIRLESS UT topocentric convention.")

    if text.count("$$SOE") != 1 or text.count("$$EOE") != 1:
        raise EventIndexError("horizons_missing_markers", "Horizons response must contain exactly one $$SOE and $$EOE marker.")

    step_s = _parse_step_seconds(text, cadence_seconds)
    model_match = re.search(r"Target body name:.*?\{source:\s*([^}]+)\}", text)
    model = model_match.group(1).strip() if model_match else "unknown"
    eop_match = re.search(r"EOP file\s*:\s*(\S+)", text)
    eop_cov_match = re.search(r"EOP coverage\s*:\s*([^\n]+)", text)
    eop_str = None
    if eop_match:
        eop_str = eop_match.group(1).strip()
        if eop_cov_match:
            eop_str = f"{eop_str}; {eop_cov_match.group(1).strip()}"

    body = text.split("$$SOE", 1)[1].split("$$EOE", 1)[0]
    samples: list[SkyPoint] = []
    missing_rows: list[dict[str, Any]] = []
    seen_times: set[str] = set()
    for fields in csv.reader(io.StringIO(body)):
        if not fields or not any(cell.strip() for cell in fields):
            continue
        if len(fields) < 5:
            raise EventIndexError("horizons_malformed_row", "Horizons CSV row has fewer than 5 columns.")
        raw_time = fields[0].strip()
        try:
            dt = datetime.strptime(raw_time, "%Y-%b-%d %H:%M").replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise EventIndexError("horizons_invalid_timestamp", f"Unparseable Horizons timestamp '{raw_time}'.") from exc
        ts = _format_utc(dt)
        if ts in seen_times:
            raise EventIndexError("duplicate_timestamp", f"Duplicate Horizons timestamp '{ts}'.")
        seen_times.add(ts)
        raw_az, raw_alt = fields[3].strip(), fields[4].strip()
        if raw_az.lower() in ("", "n.a.", "na", "null") or raw_alt.lower() in ("", "n.a.", "na", "null"):
            missing_rows.append({"valid_utc": ts, "reason": "horizons_value_unavailable"})
            continue
        try:
            az, alt = float(raw_az), float(raw_alt)
        except ValueError as exc:
            raise EventIndexError("horizons_invalid_angle", f"Non-numeric angle at '{ts}'.") from exc
        if not (math.isfinite(az) and math.isfinite(alt)) or not (0.0 <= az < 360.0) or not (-90.0 <= alt <= 90.0):
            raise EventIndexError("horizons_angle_out_of_range", f"Angle out of bounds at '{ts}'.")
        samples.append(SkyPoint(ts, az, alt))

    if not samples and not (valid_start_utc and valid_end_utc):
        raise EventIndexError("horizons_empty_table", "Horizons ephemeris table contains no valid rows.")

    eff_received = received_utc if received_utc is not None else document.get("received_utc")
    digest = content_sha256
    if digest is None and raw_bytes is not None:
        digest = hashlib.sha256(raw_bytes).hexdigest()

    v_start = valid_start_utc
    v_end = valid_end_utc
    if v_start is None:
        start_match = re.search(r"Start time\s*:\s*A\.D\.\s*(\d{4}-[A-Za-z]{3}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?)\s*UT", text)
        if start_match:
            raw_s = start_match.group(1).split(".")[0]
            fmt = "%Y-%b-%d %H:%M:%S" if raw_s.count(":") == 2 else "%Y-%b-%d %H:%M"
            v_start = _format_utc(datetime.strptime(raw_s, fmt).replace(tzinfo=timezone.utc))
    if v_end is None:
        stop_match = re.search(r"Stop\s+time\s*:\s*A\.D\.\s*(\d{4}-[A-Za-z]{3}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?)\s*UT", text)
        if stop_match:
            raw_e = stop_match.group(1).split(".")[0]
            fmt = "%Y-%b-%d %H:%M:%S" if raw_e.count(":") == 2 else "%Y-%b-%d %H:%M"
            v_end = _format_utc(datetime.strptime(raw_e, fmt).replace(tzinfo=timezone.utc))

    date_tag = (v_start or samples[0].valid_utc)[:10]
    eff_series_id = series_id or f"horizons-{target_id}-{site_id}-{date_tag}"
    eff_title = title or f"{target_id.replace('-', ' ').title()} ({site_id}, NASA/JPL Horizons)"
    source_ver = str(sig["version"])
    return EphemerisSeries(
        series_id=eff_series_id,
        target_id=target_id,
        title=eff_title,
        category=category,
        site_id=site_id,
        samples=tuple(samples),
        cadence_seconds=step_s,
        max_gap_seconds=max_gap_seconds,
        evidence_kind=evidence_kind,
        provider_id=provider_id,
        provider_edition=model,
        revision=f"{source_ver}/{model}",
        release_utc=release_utc,
        received_utc=eff_received,
        expires_utc=expires_utc,
        valid_start_utc=v_start,
        valid_end_utc=v_end,
        content_sha256=digest,
        attribution="NASA/JPL Horizons",
        attribution_note=attribution_note or (
            "Computed topocentric AIRLESS ephemeris; not a weather forecast or trip-success probability."
        ),
        earth_orientation=eop_str,
        assumed_elevation_m=site.height_m,
        missing_rows=tuple(missing_rows),
        metadata={
            "source_version": source_ver,
            "model": model,
            "native_time_scale": "UTC output from Horizons UT request (internal TDB)",
            "convention": FRAME,
            "convention_note": _DEFAULT_CONVENTION_NOTE,
            "missing_row_count": len(missing_rows),
        },
    )


# ---------------------------------------------------------------------------
# Gap-safe segmentation (core anti-interpolation invariant)
# ---------------------------------------------------------------------------

def segment_ephemeris_track(
    series: EphemerisSeries,
    *,
    window_start_utc: str | None = None,
    window_end_utc: str | None = None,
) -> dict[str, Any]:
    """Split an `EphemerisSeries` into contiguous, gap-free segments.

    Any time interval exceeding `series.max_gap_seconds` (leading, interior,
    trailing, or completely empty window) is emitted explicitly in `gaps` with
    `status="unavailable"` and `geometry="unknown"`. Downstream calculations
    NEVER interpolate across a gap boundary.
    """
    w_start_dt = _parse_rfc3339(window_start_utc or series.valid_start_utc, "window_start_utc")
    w_end_dt = _parse_rfc3339(window_end_utc or series.valid_end_utc, "window_end_utc")
    if w_start_dt > w_end_dt:
        raise EventIndexError("invalid_interval", "window_start_utc must be <= window_end_utc.")
    max_gap = float(series.max_gap_seconds if series.max_gap_seconds is not None else series.cadence_seconds)

    # Filter samples to the declared [w_start_dt, w_end_dt] window, while keeping
    # the exact observed timestamps (no artificial endpoint clamping/interpolation).
    in_window = [
        pt for pt in series.samples
        if w_start_dt <= _parse_rfc3339(pt.valid_utc, "sample.valid_utc") <= w_end_dt
    ]

    gaps: list[dict[str, Any]] = []
    if not in_window:
        gaps.append(_gap_record(w_start_dt, w_end_dt, kind="empty", reason="missing_ephemeris_samples"))
        return {
            "site_id": series.site_id,
            "target_id": series.target_id,
            "cadence_seconds": series.cadence_seconds,
            "max_gap_seconds": int(max_gap),
            "segments": [],
            "gaps": gaps,
            "has_gaps": True,
            "interpolatable_pairs": 0,
            "suppressed_pairs": 0,
            "missing_rows": list(series.missing_rows),
            "coverage_status": "unavailable",
        }

    first_dt = _parse_rfc3339(in_window[0].valid_utc, "sample.valid_utc")
    if (first_dt - w_start_dt).total_seconds() > max_gap + _EPS:
        gaps.append(_gap_record(w_start_dt, first_dt, kind="leading"))

    raw_segments: list[list[SkyPoint]] = [[in_window[0]]]
    interpolatable_pairs = 0
    suppressed_pairs = 0
    for prev_pt, curr_pt in zip(in_window, in_window[1:]):
        dt0 = _parse_rfc3339(prev_pt.valid_utc, "sample.valid_utc")
        dt1 = _parse_rfc3339(curr_pt.valid_utc, "sample.valid_utc")
        step_s = (dt1 - dt0).total_seconds()
        if step_s > max_gap + _EPS:
            suppressed_pairs += 1
            gaps.append(_gap_record(dt0, dt1, kind="interior"))
            raw_segments.append([curr_pt])
        else:
            interpolatable_pairs += 1
            raw_segments[-1].append(curr_pt)

    last_dt = _parse_rfc3339(in_window[-1].valid_utc, "sample.valid_utc")
    if (w_end_dt - last_dt).total_seconds() > max_gap + _EPS:
        gaps.append(_gap_record(last_dt, w_end_dt, kind="trailing"))

    segments_out: list[dict[str, Any]] = []
    for seg_pts in raw_segments:
        s0 = _parse_rfc3339(seg_pts[0].valid_utc, "seg.start")
        s1 = _parse_rfc3339(seg_pts[-1].valid_utc, "seg.end")
        segments_out.append({
            **_interval_record(s0, s1),
            "sample_count": len(seg_pts),
            "points": tuple(seg_pts),
        })

    gaps.sort(key=lambda g: (g["start_utc"], g["end_utc"]))
    has_gaps = bool(gaps)
    return {
        "site_id": series.site_id,
        "target_id": series.target_id,
        "cadence_seconds": series.cadence_seconds,
        "max_gap_seconds": int(max_gap),
        "segments": segments_out,
        "gaps": gaps,
        "has_gaps": has_gaps,
        "interpolatable_pairs": interpolatable_pairs,
        "suppressed_pairs": suppressed_pairs,
        "missing_rows": list(series.missing_rows),
        "coverage_status": "partial" if has_gaps else "complete",
    }


# ---------------------------------------------------------------------------
# Rise / Transit / Set (strictly segment-local, gap-safe)
# ---------------------------------------------------------------------------

def _crossing_entry(
    kind: str,
    dt: datetime,
    azimuth_deg: float,
    altitude_deg: float,
    threshold_deg: float,
    support: str,
    **extra: Any,
) -> dict[str, Any]:
    utc_str = _format_utc(dt)
    return {
        "kind": kind,
        "valid_utc": utc_str,
        "local": to_st_johns_display(utc_str),
        "azimuth_deg": round(azimuth_deg % 360.0, 3),
        "compass": _compass_label(azimuth_deg),
        "altitude_deg": round(altitude_deg, 3),
        "threshold_deg": threshold_deg,
        "support": support,
        **extra,
    }


def _detect_meridian_crossing(
    pt0: SkyPoint,
    pt1: SkyPoint,
    dt0: datetime,
    dt1: datetime,
) -> dict[str, Any] | None:
    """Detect south (180°) or north (0°) meridian crossing inside a single valid step."""
    arc = _signed_angle_diff(pt1.azimuth_deg, pt0.azimuth_deg)
    if abs(arc) <= _EPS or abs(arc) > _MAX_MERIDIAN_ARC_DEG:
        return None
    span_s = (dt1 - dt0).total_seconds()
    for meridian_deg, direction in ((180.0, "south"), (0.0, "north")):
        d0 = _signed_angle_diff(pt0.azimuth_deg, meridian_deg)
        d1 = _signed_angle_diff(pt1.azimuth_deg, meridian_deg)
        if abs(d0) <= _EPS:
            return _crossing_entry(
                "transit", dt0, meridian_deg, pt0.altitude_deg, pt0.altitude_deg,
                "exact-sample", direction=direction,
            )
        if (d0 < 0.0 < d1) or (d0 > 0.0 > d1):
            frac = d0 / (d0 - d1)
            if 0.0 < frac <= 1.0 + _EPS:
                frac = min(1.0, max(0.0, frac))
                cross_dt = dt0 + timedelta(seconds=span_s * frac)
                cross_alt = pt0.altitude_deg + frac * (pt1.altitude_deg - pt0.altitude_deg)
                support = "exact-sample" if abs(frac - 1.0) <= _EPS else "segment-linear-interpolation"
                return _crossing_entry(
                    "transit", cross_dt, meridian_deg, cross_alt, cross_alt,
                    support, direction=direction,
                )
    return None


def compute_rise_transit_set(
    series: EphemerisSeries,
    *,
    threshold_deg: float = HORIZON_THRESHOLD_DEG,
    window_start_utc: str | None = None,
    window_end_utc: str | None = None,
) -> dict[str, Any]:
    """Compute rise, meridian transit, set, and above-threshold intervals without bridging gaps."""
    seg_info = segment_ephemeris_track(
        series, window_start_utc=window_start_utc, window_end_utc=window_end_utc
    )
    rises: list[dict[str, Any]] = []
    sets: list[dict[str, Any]] = []
    transits: list[dict[str, Any]] = []
    above_intervals: list[dict[str, Any]] = []
    suppressed_events: list[dict[str, Any]] = []

    all_points: list[SkyPoint] = []
    for seg in seg_info["segments"]:
        pts: tuple[SkyPoint, ...] = seg["points"]
        all_points.extend(pts)
        if len(pts) == 1:
            pt = pts[0]
            dt = _parse_rfc3339(pt.valid_utc, "pt.valid_utc")
            if pt.altitude_deg >= threshold_deg:
                above_intervals.append({
                    **_interval_record(dt, dt),
                    "start_azimuth_deg": round(pt.azimuth_deg, 3),
                    "end_azimuth_deg": round(pt.azimuth_deg, 3),
                    "compass_start": _compass_label(pt.azimuth_deg),
                    "compass_end": _compass_label(pt.azimuth_deg),
                    "max_altitude_deg": round(pt.altitude_deg, 3),
                    "support": "point-sample",
                })
            continue

        open_state: tuple[datetime, float, float] | None = None
        if pts[0].altitude_deg >= threshold_deg:
            open_state = (_parse_rfc3339(pts[0].valid_utc, "pt.valid_utc"), pts[0].azimuth_deg, pts[0].altitude_deg)

        seen_transit_times: set[str] = set()
        for pt0, pt1 in zip(pts, pts[1:]):
            dt0 = _parse_rfc3339(pt0.valid_utc, "pt0.valid_utc")
            dt1 = _parse_rfc3339(pt1.valid_utc, "pt1.valid_utc")
            span_s = (dt1 - dt0).total_seconds()

            transit = _detect_meridian_crossing(pt0, pt1, dt0, dt1)
            if transit is not None and transit["valid_utc"] not in seen_transit_times:
                seen_transit_times.add(transit["valid_utc"])
                transits.append(transit)

            a0 = pt0.altitude_deg - threshold_deg
            a1 = pt1.altitude_deg - threshold_deg

            if a0 < 0.0 and a1 >= 0.0:
                frac = a0 / (a0 - a1) if a0 != a1 else 1.0
                frac = max(0.0, min(1.0, frac))
                c_dt = dt0 + timedelta(seconds=span_s * frac)
                c_az = _interpolate_azimuth(pt0.azimuth_deg, pt1.azimuth_deg, frac)
                support = "exact-sample" if abs(a1) <= _EPS else "segment-linear-interpolation"
                rises.append(_crossing_entry("rise", c_dt, c_az, threshold_deg, threshold_deg, support))
                open_state = (c_dt, c_az, max(threshold_deg, pt1.altitude_deg))
            elif a0 >= 0.0 and a1 < 0.0:
                frac = a0 / (a0 - a1) if a0 != a1 else 0.0
                frac = max(0.0, min(1.0, frac))
                c_dt = dt0 + timedelta(seconds=span_s * frac)
                c_az = _interpolate_azimuth(pt0.azimuth_deg, pt1.azimuth_deg, frac)
                support = "exact-sample" if abs(a0) <= _EPS else "segment-linear-interpolation"
                sets.append(_crossing_entry("set", c_dt, c_az, threshold_deg, threshold_deg, support))
                if open_state is not None:
                    s_dt, s_az, peak = open_state
                    above_intervals.append({
                        **_interval_record(s_dt, c_dt),
                        "start_azimuth_deg": round(s_az % 360.0, 3),
                        "end_azimuth_deg": round(c_az % 360.0, 3),
                        "compass_start": _compass_label(s_az),
                        "compass_end": _compass_label(c_az),
                        "max_altitude_deg": round(max(peak, pt0.altitude_deg, threshold_deg), 3),
                        "support": "segment-linear-interpolation",
                    })
                    open_state = None
            elif a0 >= 0.0 and a1 >= 0.0:
                if open_state is None:
                    open_state = (dt0, pt0.azimuth_deg, max(pt0.altitude_deg, pt1.altitude_deg))
                else:
                    s_dt, s_az, peak = open_state
                    open_state = (s_dt, s_az, max(peak, pt0.altitude_deg, pt1.altitude_deg))

        if open_state is not None:
            s_dt, s_az, peak = open_state
            last_pt = pts[-1]
            last_dt = _parse_rfc3339(last_pt.valid_utc, "last.valid_utc")
            above_intervals.append({
                **_interval_record(s_dt, last_dt),
                "start_azimuth_deg": round(s_az % 360.0, 3),
                "end_azimuth_deg": round(last_pt.azimuth_deg % 360.0, 3),
                "compass_start": _compass_label(s_az),
                "compass_end": _compass_label(last_pt.azimuth_deg),
                "max_altitude_deg": round(max(peak, last_pt.altitude_deg), 3),
                "support": "segment-linear-interpolation" if s_dt != last_dt else "point-sample",
            })

    # Explicitly log suppressed potential crossings across interior gaps.
    sample_by_utc = series.sample_map()
    for gap in seg_info["gaps"]:
        if gap["kind"] == "interior":
            p0 = sample_by_utc.get(gap["start_utc"])
            p1 = sample_by_utc.get(gap["end_utc"])
            if p0 is not None and p1 is not None:
                if p0.altitude_deg < threshold_deg <= p1.altitude_deg:
                    suppressed_events.append({
                        "kind": "rise",
                        "gap_start_utc": gap["start_utc"],
                        "gap_end_utc": gap["end_utc"],
                        "gap_start_local": gap["start_local"],
                        "gap_end_local": gap["end_local"],
                        "duration_seconds": gap["duration_seconds"],
                        "status": "unknown",
                        "reason": "missing_ephemeris_interval",
                    })
                elif p0.altitude_deg >= threshold_deg > p1.altitude_deg:
                    suppressed_events.append({
                        "kind": "set",
                        "gap_start_utc": gap["start_utc"],
                        "gap_end_utc": gap["end_utc"],
                        "gap_start_local": gap["start_local"],
                        "gap_end_local": gap["end_local"],
                        "duration_seconds": gap["duration_seconds"],
                        "status": "unknown",
                        "reason": "missing_ephemeris_interval",
                    })
                for meridian_deg, direction in ((180.0, "south"), (0.0, "north")):
                    d0 = _signed_angle_diff(p0.azimuth_deg, meridian_deg)
                    d1 = _signed_angle_diff(p1.azimuth_deg, meridian_deg)
                    if (d0 < 0.0 <= d1) or (d0 > 0.0 >= d1):
                        suppressed_events.append({
                            "kind": "transit",
                            "direction": direction,
                            "gap_start_utc": gap["start_utc"],
                            "gap_end_utc": gap["end_utc"],
                            "gap_start_local": gap["start_local"],
                            "gap_end_local": gap["end_local"],
                            "duration_seconds": gap["duration_seconds"],
                            "status": "unknown",
                            "reason": "missing_ephemeris_interval",
                        })
        suppressed_events.append({
            "kind": "interval_unknown",
            "gap_kind": gap["kind"],
            "gap_start_utc": gap["start_utc"],
            "gap_end_utc": gap["end_utc"],
            "gap_start_local": gap["start_local"],
            "gap_end_local": gap["end_local"],
            "duration_seconds": gap["duration_seconds"],
            "status": "unknown",
            "reason": gap["reason"],
        })

    peak_sample: dict[str, Any] | None = None
    if all_points:
        best_idx = max(range(len(all_points)), key=lambda i: all_points[i].altitude_deg)
        best = all_points[best_idx]
        is_bracketed = False
        if 0 < best_idx < len(all_points) - 1:
            prev_dt = _parse_rfc3339(all_points[best_idx - 1].valid_utc, "prev")
            best_dt = _parse_rfc3339(best.valid_utc, "best")
            next_dt = _parse_rfc3339(all_points[best_idx + 1].valid_utc, "next")
            mg = float(seg_info["max_gap_seconds"])
            is_bracketed = (
                (best_dt - prev_dt).total_seconds() <= mg + _EPS
                and (next_dt - best_dt).total_seconds() <= mg + _EPS
                and best.altitude_deg >= all_points[best_idx - 1].altitude_deg
                and best.altitude_deg >= all_points[best_idx + 1].altitude_deg
            )
        peak_sample = {
            "valid_utc": best.valid_utc,
            "local": to_st_johns_display(best.valid_utc),
            "azimuth_deg": round(best.azimuth_deg, 3),
            "compass": _compass_label(best.azimuth_deg),
            "altitude_deg": round(best.altitude_deg, 3),
            "support": "sampled-max",
            "is_bracketed_local_max": is_bracketed,
        }

    return {
        "site_id": series.site_id,
        "target_id": series.target_id,
        "threshold_deg": threshold_deg,
        "convention": series.convention,
        "convention_note": _DEFAULT_CONVENTION_NOTE,
        "coverage_status": seg_info["coverage_status"],
        "has_gaps": seg_info["has_gaps"],
        "segment_count": len(seg_info["segments"]),
        "rises": rises,
        "transits": transits,
        "sets": sets,
        "peak_sample": peak_sample,
        "above_threshold_intervals": above_intervals,
        "unknown_intervals": seg_info["gaps"],
        "suppressed_events": suppressed_events,
        "display_timezone": DISPLAY_TIMEZONE,
    }


# ---------------------------------------------------------------------------
# Twilight bands & crossings (strictly segment-local, gap-safe)
# ---------------------------------------------------------------------------

def _split_segment_by_thresholds(
    pts: Sequence[SkyPoint],
    thresholds: Sequence[float],
    classify_fn,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Subdivide a single contiguous segment at exact linear threshold crossings."""
    if len(pts) == 1:
        pt = pts[0]
        dt = _parse_rfc3339(pt.valid_utc, "pt")
        return ([{
            **_interval_record(dt, dt),
            "band": classify_fn(pt.altitude_deg),
            "status": "available",
            "reason": None,
            "support": "point-sample",
        }], [])

    slices: list[dict[str, Any]] = []
    crossings: list[dict[str, Any]] = []

    for pt0, pt1 in zip(pts, pts[1:]):
        dt0 = _parse_rfc3339(pt0.valid_utc, "pt0")
        dt1 = _parse_rfc3339(pt1.valid_utc, "pt1")
        span_s = (dt1 - dt0).total_seconds()
        alt0, alt1 = pt0.altitude_deg, pt1.altitude_deg

        # Collect interior crossings strictly inside (0, 1).
        knots: list[tuple[float, float]] = []
        if alt0 != alt1:
            for th in thresholds:
                if (alt0 < th < alt1) or (alt1 < th < alt0):
                    frac = (th - alt0) / (alt1 - alt0)
                    knots.append((frac, th))
                elif abs(alt1 - th) <= _EPS and (alt0 < th - _EPS or alt0 > th + _EPS):
                    crossings.append({
                        "threshold_deg": th,
                        "direction": "rising" if alt1 > alt0 else "setting",
                        "valid_utc": _format_utc(dt1),
                        "local": to_st_johns_display(_format_utc(dt1)),
                        "azimuth_deg": round(pt1.azimuth_deg, 3),
                        "compass": _compass_label(pt1.azimuth_deg),
                        "support": "exact-sample",
                    })
        knots.sort(key=lambda item: item[0])

        boundaries: list[tuple[float, datetime, float]] = [(0.0, dt0, alt0)]
        for frac, th in knots:
            c_dt = dt0 + timedelta(seconds=span_s * frac)
            c_az = _interpolate_azimuth(pt0.azimuth_deg, pt1.azimuth_deg, frac)
            boundaries.append((frac, c_dt, th))
            crossings.append({
                "threshold_deg": th,
                "direction": "rising" if alt1 > alt0 else "setting",
                "valid_utc": _format_utc(c_dt),
                "local": to_st_johns_display(_format_utc(c_dt)),
                "azimuth_deg": round(c_az % 360.0, 3),
                "compass": _compass_label(c_az),
                "support": "segment-linear-interpolation",
            })
        boundaries.append((1.0, dt1, alt1))

        for (f0, t0, a0), (f1, t1, a1) in zip(boundaries, boundaries[1:]):
            if t1 <= t0:
                continue
            mid_alt = 0.5 * (a0 + a1)
            band = classify_fn(mid_alt)
            if slices and slices[-1]["band"] == band and slices[-1]["end_utc"] == _format_utc(t0):
                # Merge adjacent same-band slices within the same contiguous segment.
                prev_start = _parse_rfc3339(slices[-1]["start_utc"], "prev.start")
                slices[-1] = {
                    **_interval_record(prev_start, t1),
                    "band": band,
                    "status": "available",
                    "reason": None,
                    "support": "segment-linear-interpolation",
                }
            else:
                slices.append({
                    **_interval_record(t0, t1),
                    "band": band,
                    "status": "available",
                    "reason": None,
                    "support": "segment-linear-interpolation",
                })

    return slices, crossings


def compute_twilight_windows(
    sun_series: EphemerisSeries,
    *,
    window_start_utc: str | None = None,
    window_end_utc: str | None = None,
) -> dict[str, Any]:
    """Compute Sun twilight intervals (0°, -6°, -12°, -18°) without bridging missing intervals."""
    if sun_series.target_id != "sun":
        raise EventIndexError("unexpected_target", f"Twilight calculation requires target_id='sun', got '{sun_series.target_id}'.")

    seg_info = segment_ephemeris_track(
        sun_series, window_start_utc=window_start_utc, window_end_utc=window_end_utc
    )
    thresholds = [th for _name, th, _rise, _set in TWILIGHT_THRESHOLDS_DEG]
    label_map = {th: (rise_name, set_name) for _name, th, rise_name, set_name in TWILIGHT_THRESHOLDS_DEG}

    intervals: list[dict[str, Any]] = []
    crossings: list[dict[str, Any]] = []
    suppressed_crossings: list[dict[str, Any]] = []

    for seg in seg_info["segments"]:
        seg_slices, seg_crossings = _split_segment_by_thresholds(seg["points"], thresholds, _sun_band)
        intervals.extend(seg_slices)
        for c in seg_crossings:
            rise_name, set_name = label_map[c["threshold_deg"]]
            crossings.append({**c, "label": rise_name if c["direction"] == "rising" else set_name})

    for gap in seg_info["gaps"]:
        intervals.append({
            "start_utc": gap["start_utc"],
            "end_utc": gap["end_utc"],
            "duration_seconds": gap["duration_seconds"],
            "start_local": gap["start_local"],
            "end_local": gap["end_local"],
            "crosses_local_midnight": gap["crosses_local_midnight"],
            "band": "unknown",
            "status": "unavailable",
            "reason": gap["reason"],
            "support": "gap",
        })
        if gap["kind"] == "interior":
            s_map = sun_series.sample_map()
            p0 = s_map.get(gap["start_utc"])
            p1 = s_map.get(gap["end_utc"])
            if p0 is not None and p1 is not None:
                for _name, th, rise_name, set_name in TWILIGHT_THRESHOLDS_DEG:
                    if (p0.altitude_deg < th <= p1.altitude_deg) or (p0.altitude_deg >= th > p1.altitude_deg):
                        direction = "rising" if p1.altitude_deg > p0.altitude_deg else "setting"
                        suppressed_crossings.append({
                            "threshold_deg": th,
                            "label": rise_name if direction == "rising" else set_name,
                            "direction": direction,
                            "gap_start_utc": gap["start_utc"],
                            "gap_end_utc": gap["end_utc"],
                            "status": "unknown",
                            "reason": "missing_ephemeris_interval",
                        })

    intervals.sort(key=lambda iv: (iv["start_utc"], iv["end_utc"]))
    crossings.sort(key=lambda c: (c["valid_utc"], c["threshold_deg"]))

    summary_seconds = {band: 0.0 for band in (*DARK_SKY_BANDS, "unknown")}
    for iv in intervals:
        summary_seconds[iv["band"]] = round(summary_seconds[iv["band"]] + iv["duration_seconds"], 3)

    return {
        "site_id": sun_series.site_id,
        "convention": sun_series.convention,
        "convention_note": _DEFAULT_CONVENTION_NOTE,
        "thresholds_deg": {
            "civil": CIVIL_TWILIGHT_DEG,
            "nautical": NAUTICAL_TWILIGHT_DEG,
            "astronomical": ASTRONOMICAL_TWILIGHT_DEG,
        },
        "coverage_status": seg_info["coverage_status"],
        "has_gaps": seg_info["has_gaps"],
        "intervals": intervals,
        "threshold_crossings": crossings,
        "suppressed_crossings": suppressed_crossings,
        "summary_seconds": summary_seconds,
        "display_timezone": DISPLAY_TIMEZONE,
    }


# ---------------------------------------------------------------------------
# Moon phase, illumination & moonlight windows (strictly gap-safe)
# ---------------------------------------------------------------------------

def compute_moon_phase_and_moonlight(
    moon_series: EphemerisSeries,
    sun_series: EphemerisSeries | None = None,
    *,
    window_start_utc: str | None = None,
    window_end_utc: str | None = None,
) -> dict[str, Any]:
    """Compute Moon rise/transit/set, moonlight intervals, and phase/illumination.

    Moon phase & illuminated fraction are derived strictly from **exact
    contemporaneous** same-site Sun and Moon samples — never interpolated across
    missing intervals and never borrowed from another site.
    """
    if moon_series.target_id != "moon":
        raise EventIndexError("unexpected_target", f"Moon analysis requires target_id='moon', got '{moon_series.target_id}'.")
    if sun_series is not None:
        if sun_series.target_id != "sun":
            raise EventIndexError("unexpected_target", f"Contemporaneous sun_series must have target_id='sun', got '{sun_series.target_id}'.")
        if sun_series.site_id != moon_series.site_id:
            raise EventIndexError(
                "site_mismatch",
                f"Cannot combine Moon at '{moon_series.site_id}' with Sun at '{sun_series.site_id}'.",
            )

    moon_rts = compute_rise_transit_set(
        moon_series,
        threshold_deg=HORIZON_THRESHOLD_DEG,
        window_start_utc=window_start_utc,
        window_end_utc=window_end_utc,
    )
    seg_info = segment_ephemeris_track(
        moon_series, window_start_utc=window_start_utc, window_end_utc=window_end_utc
    )

    moonlight_intervals: list[dict[str, Any]] = []
    for seg in seg_info["segments"]:
        seg_slices, _cross = _split_segment_by_thresholds(seg["points"], (HORIZON_THRESHOLD_DEG,), _moon_state)
        moonlight_intervals.extend(seg_slices)
    for gap in seg_info["gaps"]:
        moonlight_intervals.append({
            "start_utc": gap["start_utc"],
            "end_utc": gap["end_utc"],
            "duration_seconds": gap["duration_seconds"],
            "start_local": gap["start_local"],
            "end_local": gap["end_local"],
            "crosses_local_midnight": gap["crosses_local_midnight"],
            "band": "unknown",
            "status": "unavailable",
            "reason": gap["reason"],
            "support": "gap",
        })
    moonlight_intervals.sort(key=lambda iv: (iv["start_utc"], iv["end_utc"]))

    moonlight_summary = {"moonlit": 0.0, "moon_below_horizon": 0.0, "unknown": 0.0}
    for iv in moonlight_intervals:
        moonlight_summary[iv["band"]] = round(moonlight_summary[iv["band"]] + iv["duration_seconds"], 3)

    # Exact-timestamp Sun+Moon phase samples (no interpolation across missing pairs).
    sun_map = sun_series.sample_map() if sun_series is not None else {}
    raw_phase_rows: list[tuple[SkyPoint, float | None, float | None]] = []
    w_start_dt = _parse_rfc3339(window_start_utc or moon_series.valid_start_utc, "window_start_utc")
    w_end_dt = _parse_rfc3339(window_end_utc or moon_series.valid_end_utc, "window_end_utc")
    moon_in_window = [
        pt for pt in moon_series.samples
        if w_start_dt <= _parse_rfc3339(pt.valid_utc, "m.valid_utc") <= w_end_dt
    ]
    for m_pt in moon_in_window:
        s_pt = sun_map.get(m_pt.valid_utc)
        if s_pt is None:
            raw_phase_rows.append((m_pt, None, None))
        else:
            elong = _angular_separation_deg(s_pt, m_pt)
            illum = 0.5 * (1.0 - math.cos(math.radians(elong)))
            raw_phase_rows.append((m_pt, elong, max(0.0, min(1.0, illum))))

    # Determine waxing/waning strictly across contiguous non-gapped pairs where
    # BOTH Sun and Moon are within their max_gap_seconds.
    pair_gap_limit = None
    if sun_series is not None:
        m_gap = moon_series.max_gap_seconds or moon_series.cadence_seconds
        s_gap = sun_series.max_gap_seconds or sun_series.cadence_seconds
        pair_gap_limit = float(max(m_gap, s_gap))

    phase_samples: list[dict[str, Any]] = []
    avail_illums: list[float] = []
    trends: list[str] = []
    for idx, (m_pt, elong, illum) in enumerate(raw_phase_rows):
        if elong is None or illum is None:
            phase_samples.append({
                "valid_utc": m_pt.valid_utc,
                "local": to_st_johns_display(m_pt.valid_utc),
                "elongation_deg": None,
                "illumination_fraction": None,
                "illumination_pct": None,
                "trend": "unknown",
                "phase_name": "unknown",
                "status": "unavailable",
                "reason": "missing_sun_series" if sun_series is None else "missing_contemporaneous_sun_sample",
            })
            continue

        # Check contiguous neighbor elongation slope (never across gaps!).
        trend = "unknown"
        curr_dt = _parse_rfc3339(m_pt.valid_utc, "curr")
        slopes: list[float] = []
        if pair_gap_limit is not None:
            for n_idx in (idx - 1, idx + 1):
                if 0 <= n_idx < len(raw_phase_rows):
                    n_pt, n_elong, _n_illum = raw_phase_rows[n_idx]
                    if n_elong is None:
                        continue
                    n_dt = _parse_rfc3339(n_pt.valid_utc, "neighbor")
                    dt_s = (n_dt - curr_dt).total_seconds()
                    if 0.0 < abs(dt_s) <= pair_gap_limit + _EPS:
                        slopes.append((n_elong - elong) / dt_s)
        if slopes:
            avg_slope = sum(slopes) / len(slopes)
            if avg_slope > 1e-7:
                trend = "waxing"
            elif avg_slope < -1e-7:
                trend = "waning"
        phase_name = _classify_moon_phase(illum, trend)
        avail_illums.append(illum)
        if trend != "unknown":
            trends.append(trend)
        phase_samples.append({
            "valid_utc": m_pt.valid_utc,
            "local": to_st_johns_display(m_pt.valid_utc),
            "elongation_deg": round(elong, 3),
            "illumination_fraction": round(illum, 5),
            "illumination_pct": round(illum * 100.0, 2),
            "trend": trend,
            "phase_name": phase_name,
            "status": "available",
            "reason": None,
        })

    unknown_count = sum(1 for row in phase_samples if row["status"] != "available")
    avail_count = len(avail_illums)
    if avail_count == 0:
        phase_status = "unknown"
        phase_summary: dict[str, Any] = {
            "status": "unknown",
            "available_sample_count": 0,
            "unknown_sample_count": unknown_count,
            "min_illumination_fraction": None,
            "max_illumination_fraction": None,
            "dominant_phase_name": "unknown",
            "trend": "unknown",
            "method": "topocentric-sun-moon-elongation",
            "approximation_note": _PHASE_APPROXIMATION_NOTE,
        }
    else:
        phase_status = "partial" if unknown_count > 0 or seg_info["has_gaps"] else "available"
        trend_summary = trends[0] if trends and len(set(trends)) == 1 else ("mixed" if trends else "unknown")
        mid_illum = 0.5 * (min(avail_illums) + max(avail_illums))
        dom_phase = _classify_moon_phase(mid_illum, trend_summary if trend_summary in ("waxing", "waning") else "unknown")
        phase_summary = {
            "status": phase_status,
            "available_sample_count": avail_count,
            "unknown_sample_count": unknown_count,
            "min_illumination_fraction": round(min(avail_illums), 5),
            "max_illumination_fraction": round(max(avail_illums), 5),
            "min_illumination_pct": round(min(avail_illums) * 100.0, 2),
            "max_illumination_pct": round(max(avail_illums) * 100.0, 2),
            "dominant_phase_name": dom_phase,
            "trend": trend_summary,
            "method": "topocentric-sun-moon-elongation",
            "approximation_note": _PHASE_APPROXIMATION_NOTE,
        }

    return {
        "site_id": moon_series.site_id,
        "convention": moon_series.convention,
        "convention_note": _DEFAULT_CONVENTION_NOTE,
        "coverage_status": seg_info["coverage_status"],
        "has_gaps": seg_info["has_gaps"],
        "rise_transit_set": moon_rts,
        "moonlight_intervals": moonlight_intervals,
        "moonlight_summary_seconds": moonlight_summary,
        "phase_samples": phase_samples,
        "phase_summary": phase_summary,
        "display_timezone": DISPLAY_TIMEZONE,
    }


# ---------------------------------------------------------------------------
# General dark-sky / moonless stargazing windows
# ---------------------------------------------------------------------------

def _lookup_interval_at(intervals: Sequence[dict[str, Any]], mid_dt: datetime) -> dict[str, Any] | None:
    for iv in intervals:
        s = _parse_rfc3339(iv["start_utc"], "iv.start")
        e = _parse_rfc3339(iv["end_utc"], "iv.end")
        if s <= mid_dt <= e and e > s:
            return iv
    return None


def compute_dark_sky_windows(
    site_id: str,
    sun_series: EphemerisSeries | None,
    moon_series: EphemerisSeries | None,
    *,
    window_start_utc: str,
    window_end_utc: str,
) -> dict[str, Any]:
    """Intersect same-site Sun twilight and Moon presence to find dark-sky stargazing windows.

    Any missing or gapped interval in either Sun or Moon stays explicitly
    `unknown` / `unavailable` and is NEVER filled or interpolated.
    """
    if sun_series is not None and sun_series.site_id != site_id:
        raise EventIndexError("site_mismatch", f"Sun series site '{sun_series.site_id}' does not match '{site_id}'.")
    if moon_series is not None and moon_series.site_id != site_id:
        raise EventIndexError("site_mismatch", f"Moon series site '{moon_series.site_id}' does not match '{site_id}'.")

    w_start_dt = _parse_rfc3339(window_start_utc, "window_start_utc")
    w_end_dt = _parse_rfc3339(window_end_utc, "window_end_utc")
    if w_start_dt > w_end_dt:
        raise EventIndexError("invalid_interval", "window_start_utc must be <= window_end_utc.")

    twilight = (
        compute_twilight_windows(sun_series, window_start_utc=window_start_utc, window_end_utc=window_end_utc)
        if sun_series is not None
        else None
    )
    moon_info = (
        compute_moon_phase_and_moonlight(
            moon_series, sun_series, window_start_utc=window_start_utc, window_end_utc=window_end_utc
        )
        if moon_series is not None
        else None
    )

    sun_ivs = twilight["intervals"] if twilight is not None else []
    moon_ivs = moon_info["moonlight_intervals"] if moon_info is not None else []

    bounds: set[datetime] = {w_start_dt, w_end_dt}
    for iv in (*sun_ivs, *moon_ivs):
        s = _parse_rfc3339(iv["start_utc"], "iv.start")
        e = _parse_rfc3339(iv["end_utc"], "iv.end")
        if w_start_dt <= s <= w_end_dt:
            bounds.add(s)
        if w_start_dt <= e <= w_end_dt:
            bounds.add(e)
    ordered_bounds = sorted(bounds)

    summary_keys = (
        "dark_moonless",
        "dark_moonlit",
        "astronomical_twilight",
        "nautical_twilight",
        "civil_twilight",
        "daylight",
        "unknown",
    )
    summary_seconds = {k: 0.0 for k in summary_keys}
    slices: list[dict[str, Any]] = []

    for b0, b1 in zip(ordered_bounds, ordered_bounds[1:]):
        if b1 <= b0:
            continue
        mid = b0 + (b1 - b0) / 2
        s_iv = _lookup_interval_at(sun_ivs, mid) if sun_series is not None else None
        m_iv = _lookup_interval_at(moon_ivs, mid) if moon_series is not None else None

        s_band = s_iv["band"] if s_iv is not None else "unknown"
        m_state = m_iv["band"] if m_iv is not None else "unknown"

        missing_reasons: list[str] = []
        if sun_series is None:
            missing_reasons.append("missing_sun_series")
        elif s_band == "unknown":
            missing_reasons.append("missing_sun_interval")
        if moon_series is None:
            missing_reasons.append("missing_moon_series")
        elif m_state == "unknown":
            missing_reasons.append("missing_moon_interval")

        if s_band == "unknown":
            classification = "unknown"
            status = "unavailable"
            reason = ",".join(missing_reasons) if missing_reasons else "missing_sun_interval"
        elif s_band == "astronomical_darkness":
            if m_state == "moon_below_horizon":
                classification = "dark_moonless"
                status = "available"
                reason = None
            elif m_state == "moonlit":
                classification = "dark_moonlit"
                status = "available"
                reason = None
            else:
                classification = "unknown"
                status = "unavailable"
                reason = ",".join(missing_reasons) if missing_reasons else "missing_moon_interval"
        else:
            classification = s_band
            status = "available" if m_state != "unknown" else "partial"
            reason = ",".join(missing_reasons) if missing_reasons else None

        if (
            slices
            and slices[-1]["classification"] == classification
            and slices[-1]["status"] == status
            and slices[-1]["reason"] == reason
            and slices[-1]["moon_state"] == m_state
            and slices[-1]["end_utc"] == _format_utc(b0)
        ):
            prev_s = _parse_rfc3339(slices[-1]["start_utc"], "prev.start")
            slices[-1] = {
                **_interval_record(prev_s, b1),
                "classification": classification,
                "sun_band": s_band,
                "moon_state": m_state,
                "status": status,
                "reason": reason,
            }
        else:
            slices.append({
                **_interval_record(b0, b1),
                "classification": classification,
                "sun_band": s_band,
                "moon_state": m_state,
                "status": status,
                "reason": reason,
            })

    for sl in slices:
        summary_seconds[sl["classification"]] = round(
            summary_seconds[sl["classification"]] + sl["duration_seconds"], 3
        )

    stargazing_windows = [
        {**sl, "window_kind": "general_stargazing_moonless_dark"}
        for sl in slices
        if sl["classification"] == "dark_moonless"
    ]
    moonlit_dark_windows = [
        {**sl, "window_kind": "dark_sky_moonlit"}
        for sl in slices
        if sl["classification"] == "dark_moonlit"
    ]
    unknown_windows = [sl for sl in slices if sl["classification"] == "unknown"]

    has_gaps = bool(unknown_windows) or bool(twilight and twilight["has_gaps"]) or bool(moon_info and moon_info["has_gaps"])
    if sun_series is None and moon_series is None:
        cov_status = "unavailable"
    elif unknown_windows and not stargazing_windows and not moonlit_dark_windows and summary_seconds["unknown"] >= (w_end_dt - w_start_dt).total_seconds() - _EPS:
        cov_status = "unavailable"
    elif has_gaps:
        cov_status = "partial"
    else:
        cov_status = "complete"

    return {
        "site_id": site_id,
        "window_start_utc": _format_utc(w_start_dt),
        "window_end_utc": _format_utc(w_end_dt),
        "coverage_status": cov_status,
        "has_gaps": has_gaps,
        "intervals": slices,
        "stargazing_windows": stargazing_windows,
        "moonlit_dark_windows": moonlit_dark_windows,
        "unknown_windows": unknown_windows,
        "summary_seconds": summary_seconds,
        "twilight": twilight,
        "moon": moon_info,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": "none",
        "note": (
            "Geometric dark-sky and moonlight classification only; excludes cloud cover, "
            "transparency, artificial light domes, and terrain obstructions."
        ),
    }


# ---------------------------------------------------------------------------
# Gap-safe per-site horizon intersection wrapper
# ---------------------------------------------------------------------------

def gap_safe_site_visibility(
    series: EphemerisSeries,
    horizon: HorizonProfile | None,
    *,
    registered_sites: Mapping[str, ObserverSite] = PUBLIC_SITES,
    min_clearance_deg: float = 0.0,
    window_start_utc: str | None = None,
    window_end_utc: str | None = None,
) -> dict[str, Any]:
    """Intersect an `EphemerisSeries` with a site's horizon WITHOUT bridging gaps.

    Delegates each contiguous segment separately to `event_index.intersect_site_horizon`
    so missing ephemeris intervals can never produce fabricated visibility spans.
    """
    seg_info = segment_ephemeris_track(
        series, window_start_utc=window_start_utc, window_end_utc=window_end_utc
    )
    source_dates = {
        "source_date": (series.release_utc or series.received_utc or series.valid_start_utc)[:10],
        "release_utc": series.release_utc,
        "received_utc": series.received_utc,
        "valid_start_utc": series.valid_start_utc,
        "valid_end_utc": series.valid_end_utc,
        "expires_utc": series.expires_utc,
    }
    if not seg_info["segments"]:
        empty = intersect_site_horizon(
            series.site_id,
            None,
            horizon,
            registered_sites=registered_sites,
            min_clearance_deg=min_clearance_deg,
            source_dates=source_dates,
        )
        empty["unknown_intervals"] = seg_info["gaps"]
        empty["has_gaps"] = True
        empty["segment_count"] = 0
        return empty

    all_intervals: list[dict[str, Any]] = []
    all_bearings: list[dict[str, Any]] = []
    counts = {"visible": 0, "blocked": 0, "uncertain": 0, "unknown": 0}
    missing_reasons: set[str] = set()
    horizon_statuses: set[str] = set()
    dates_out = dict(source_dates)

    for seg in seg_info["segments"]:
        part = intersect_site_horizon(
            series.site_id,
            seg["points"],
            horizon,
            registered_sites=registered_sites,
            min_clearance_deg=min_clearance_deg,
            source_dates=source_dates,
        )
        all_intervals.extend(part["visibility_intervals"])
        all_bearings.extend(part["bearings"])
        for k in counts:
            counts[k] += part["interval_counts"][k]
        missing_reasons.update(part["missing_reasons"])
        horizon_statuses.add(part["horizon_status"])
        dates_out = part["source_dates"]

    if seg_info["has_gaps"]:
        missing_reasons.add("missing_ephemeris_interval")

    if horizon_statuses == {"unknown"}:
        h_status = "unknown"
        v_status = "unknown"
    elif "unknown" in horizon_statuses or "partial" in horizon_statuses:
        h_status = "partial"
        v_status = "partial" if all_intervals else "unknown"
    else:
        h_status = "available"
        if seg_info["has_gaps"]:
            v_status = "partial" if all_intervals else "unknown"
        elif all_intervals:
            v_status = "visible"
        elif counts["uncertain"] > 0:
            v_status = "uncertain"
        else:
            v_status = "not_visible"

    return {
        "site_id": series.site_id,
        "horizon_status": h_status,
        "visibility_status": v_status,
        "missing_reasons": sorted(missing_reasons),
        "visibility_intervals": all_intervals,
        "unknown_intervals": seg_info["gaps"],
        "has_gaps": seg_info["has_gaps"],
        "segment_count": len(seg_info["segments"]),
        "bearings": all_bearings,
        "interval_counts": counts,
        "source_dates": dates_out,
        "display_timezone": DISPLAY_TIMEZONE,
    }


# ---------------------------------------------------------------------------
# EventAdapter plugin for EventIndex
# ---------------------------------------------------------------------------

class PlanetsMoonAdapter:
    """`EventAdapter` plugin exposing planet, Moon phase, twilight & dark-sky events.

    Each adapter instance enforces a single `evidence_kind` so `provider`,
    `retained`, `simulation`, and `unknown` records are never silently mixed.
    Register multiple instances with distinct `provider_id`s if you need to
    expose both retained and simulated datasets in the same `EventIndex`.
    """

    categories: tuple[str, ...] = PLANETS_MOON_CATEGORIES

    def __init__(
        self,
        series: Sequence[EphemerisSeries],
        *,
        provider_id: str = DEFAULT_PROVIDER_ID,
        evidence_kind: str | None = None,
        registered_sites: Mapping[str, ObserverSite] = PUBLIC_SITES,
    ) -> None:
        self.provider_id = _check_id(provider_id, "provider_id")
        self._registered_sites: dict[str, ObserverSite] = dict(registered_sites)
        self._series: tuple[EphemerisSeries, ...] = tuple(series)

        for item in self._series:
            if item.site_id not in self._registered_sites:
                raise EventIndexError("unknown_site", f"Series '{item.series_id}' references unknown site '{item.site_id}'.")

        kinds = sorted({item.evidence_kind for item in self._series})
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

    def series(self) -> tuple[EphemerisSeries, ...]:
        return self._series

    def coverage(self) -> Sequence[CoverageSpan]:
        spans: list[CoverageSpan] = []
        for item in self._series:
            spans.append(
                CoverageSpan(
                    provider_id=self.provider_id,
                    categories=(item.category,),
                    start_utc=item.valid_start_utc,
                    end_utc=item.valid_end_utc,
                    site_ids=(item.site_id,),
                    evidence_kind=self.evidence_kind,
                    release_utc=item.release_utc,
                    received_utc=item.received_utc,
                    expires_utc=item.expires_utc,
                    plan_kinds=item.plan_kinds,
                    note=f"{item.target_id} ({item.provider_edition}) at {item.site_id}",
                )
            )
        return spans

    def _group_metadata(self, items: Sequence[EphemerisSeries]) -> dict[str, Any]:
        releases = [i.release_utc for i in items if i.release_utc is not None]
        receipts = [i.received_utc for i in items if i.received_utc is not None]
        expiries = [i.expires_utc for i in items if i.expires_utc is not None]
        # Conservative freshness: earliest expiry and latest receipt across grouped sites.
        release_utc = max(releases) if releases else None
        received_utc = max(receipts) if receipts else None
        # If ANY site in the group lacks expires_utc, keep expires_utc=None (honest stale).
        expires_utc = min(expiries) if len(expiries) == len(items) and expiries else None
        v_start = min(i.valid_start_utc for i in items)
        v_end = max(i.valid_end_utc for i in items)
        digests = [i.content_sha256 for i in items if i.content_sha256]
        content_sha = digests[0] if len(digests) == 1 and len(items) == 1 else None
        return {
            "release_utc": release_utc,
            "received_utc": received_utc,
            "expires_utc": expires_utc,
            "valid_start_utc": v_start,
            "valid_end_utc": v_end,
            "content_sha256": content_sha,
            "site_digests": {i.site_id: i.content_sha256 for i in items},
            "attribution": items[0].attribution,
            "attribution_note": items[0].attribution_note,
            "revision_seq": max(i.revision_seq for i in items),
            "earth_orientation": items[0].earth_orientation,
            "cadence_seconds": items[0].cadence_seconds,
            "max_gap_seconds": items[0].max_gap_seconds,
            "plan_kinds": tuple(sorted(set.intersection(*(set(i.plan_kinds) for i in items)))),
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
        cutoff_dt = _parse_rfc3339(decision_cutoff_utc, "decision_cutoff_utc")
        req_sites = set(site_ids)

        # Group by (target_id, provider_edition, revision, event_date) so multiple
        # editions stay separate for EventIndex.deduplicate_editions().
        groups: dict[tuple[str, str, str, str], list[EphemerisSeries]] = {}
        for item in self._series:
            if item.site_id not in req_sites:
                continue
            key = (item.target_id, item.provider_edition, item.revision, _series_event_date(item))
            groups.setdefault(key, []).append(item)

        out: list[EventEdition] = []
        # Index eligible same-site Sun/Moon series by (provider_edition, revision, event_date, site_id)
        # strictly gated by cutoff_dt so late receipts never leak into derived products.
        eligible_sun: dict[tuple[str, str, str, str], EphemerisSeries] = {}
        eligible_moon: dict[tuple[str, str, str, str], EphemerisSeries] = {}
        for (target_id, p_ed, rev, d_tag), items in groups.items():
            for item in items:
                if not _is_eligible_at_cutoff(item.release_utc, item.received_utc, cutoff_dt):
                    continue
                if target_id == "sun":
                    eligible_sun[(p_ed, rev, d_tag, item.site_id)] = item
                elif target_id == "moon":
                    eligible_moon[(p_ed, rev, d_tag, item.site_id)] = item

        # 1. Emit per-target editions (planets, sun, moon).
        for (target_id, p_ed, rev, d_tag), items in sorted(groups.items()):
            items_sorted = sorted(items, key=lambda s: s.site_id)
            gm = self._group_metadata(items_sorted)
            category = items_sorted[0].category
            tracks: dict[str, tuple[SkyPoint, ...]] = {s.site_id: s.samples for s in items_sorted}
            site_analysis: dict[str, Any] = {}
            has_any_gaps = False

            for s in items_sorted:
                seg_info = segment_ephemeris_track(s)
                has_any_gaps = has_any_gaps or seg_info["has_gaps"]
                rts = compute_rise_transit_set(s)
                entry: dict[str, Any] = {
                    "series_id": s.series_id,
                    "coverage_status": seg_info["coverage_status"],
                    "has_gaps": seg_info["has_gaps"],
                    "segment_count": len(seg_info["segments"]),
                    "gaps": seg_info["gaps"],
                    "missing_rows": list(s.missing_rows),
                    "rise_transit_set": rts,
                }
                if target_id == "sun":
                    entry["twilight_windows"] = compute_twilight_windows(s)
                elif target_id == "moon":
                    matched_sun = eligible_sun.get((p_ed, rev, d_tag, s.site_id))
                    entry["moon_phase_and_moonlight"] = compute_moon_phase_and_moonlight(s, matched_sun)
                site_analysis[s.site_id] = entry

            title_map = {
                "sun": f"Sun & twilight windows ({d_tag})",
                "moon": f"Moon phase & moonlight ({d_tag})",
            }
            title = title_map.get(target_id, f"{target_id.replace('-', ' ').title()} visibility ({d_tag})")
            event_id = f"{self.provider_id}:{target_id}:{d_tag}"
            out.append(
                EventEdition(
                    event_id=event_id,
                    title=title,
                    summary=f"{items_sorted[0].attribution or self.provider_id} topocentric {target_id} track ({FRAME}).",
                    category=category,
                    provider_id=self.provider_id,
                    provider_edition=p_ed,
                    revision=rev,
                    revision_seq=gm["revision_seq"],
                    release_utc=gm["release_utc"],
                    received_utc=gm["received_utc"],
                    valid_start_utc=gm["valid_start_utc"],
                    valid_end_utc=gm["valid_end_utc"],
                    expires_utc=gm["expires_utc"],
                    evidence_kind=self.evidence_kind,
                    target_id=target_id,
                    tags=(target_id, category, self.evidence_kind, "ephemeris"),
                    site_ids=tuple(s.site_id for s in items_sorted),
                    content_sha256=gm["content_sha256"],
                    attribution=gm["attribution"],
                    attribution_note=gm["attribution_note"],
                    sky_tracks=tracks,
                    plan_kinds=gm["plan_kinds"] or PLAN_KINDS,
                    metadata={
                        "adapter_version": ADAPTER_VERSION,
                        "display_timezone": DISPLAY_TIMEZONE,
                        "convention": FRAME,
                        "convention_note": _DEFAULT_CONVENTION_NOTE,
                        "earth_orientation": gm["earth_orientation"],
                        "cadence_seconds": gm["cadence_seconds"],
                        "max_gap_seconds": gm["max_gap_seconds"],
                        "has_gaps": has_any_gaps,
                        "site_digests": gm["site_digests"],
                        "site_analysis": site_analysis,
                        "interpolation_across_gaps": False,
                        "probability_claim_status": "none",
                    },
                )
            )

        # 2. Emit combined general dark-sky / stargazing editions for every
        #    (provider_edition, revision, event_date) where eligible Sun or Moon exists.
        dark_keys = sorted({
            (p_ed, rev, d_tag)
            for (p_ed, rev, d_tag, _site_id) in (*eligible_sun.keys(), *eligible_moon.keys())
        })
        for p_ed, rev, d_tag in dark_keys:
            sun_sites = {sid: s for (ep, r, d, sid), s in eligible_sun.items() if (ep, r, d) == (p_ed, rev, d_tag)}
            moon_sites = {sid: m for (ep, r, d, sid), m in eligible_moon.items() if (ep, r, d) == (p_ed, rev, d_tag)}
            combined_sites = sorted(set(sun_sites.keys()) | set(moon_sites.keys()))
            all_items = [*sun_sites.values(), *moon_sites.values()]
            if not all_items:
                continue
            gm = self._group_metadata(all_items)
            site_dark: dict[str, Any] = {}
            any_gap = False
            tracks = {}
            for sid in combined_sites:
                s_ser = sun_sites.get(sid)
                m_ser = moon_sites.get(sid)
                w_start = max(x.valid_start_utc for x in (s_ser, m_ser) if x is not None) if (s_ser and m_ser) else (s_ser or m_ser).valid_start_utc
                w_end = min(x.valid_end_utc for x in (s_ser, m_ser) if x is not None) if (s_ser and m_ser) else (s_ser or m_ser).valid_end_utc
                if _parse_rfc3339(w_start, "w_start") > _parse_rfc3339(w_end, "w_end"):
                    w_start = min(x.valid_start_utc for x in (s_ser, m_ser) if x is not None)
                    w_end = max(x.valid_end_utc for x in (s_ser, m_ser) if x is not None)
                dark = compute_dark_sky_windows(sid, s_ser, m_ser, window_start_utc=w_start, window_end_utc=w_end)
                any_gap = any_gap or dark["has_gaps"]
                site_dark[sid] = dark
                if s_ser is not None:
                    tracks[sid] = s_ser.samples

            out.append(
                EventEdition(
                    event_id=f"{self.provider_id}:dark-sky:{d_tag}",
                    title=f"Dark-sky & general stargazing windows ({d_tag})",
                    summary="Astronomical darkness (-18° Sun) intersected with Moon presence per site.",
                    category="moon_dark_sky",
                    provider_id=self.provider_id,
                    provider_edition=p_ed,
                    revision=rev,
                    revision_seq=gm["revision_seq"],
                    release_utc=gm["release_utc"],
                    received_utc=gm["received_utc"],
                    valid_start_utc=gm["valid_start_utc"],
                    valid_end_utc=gm["valid_end_utc"],
                    expires_utc=gm["expires_utc"],
                    evidence_kind=self.evidence_kind,
                    target_id="dark-sky",
                    tags=("dark-sky", "stargazing", "twilight", "moonlight", "moon_dark_sky", self.evidence_kind),
                    site_ids=tuple(combined_sites),
                    attribution=gm["attribution"],
                    attribution_note=gm["attribution_note"],
                    sky_tracks=tracks,
                    plan_kinds=gm["plan_kinds"] or PLAN_KINDS,
                    metadata={
                        "adapter_version": ADAPTER_VERSION,
                        "display_timezone": DISPLAY_TIMEZONE,
                        "convention": FRAME,
                        "convention_note": _DEFAULT_CONVENTION_NOTE,
                        "has_gaps": any_gap,
                        "dark_sky_windows": site_dark,
                        "interpolation_across_gaps": False,
                        "probability_claim_status": "none",
                    },
                )
            )

        return out


# ---------------------------------------------------------------------------
# Retained offline loaders (zero network, zero silent fixture fallback)
# ---------------------------------------------------------------------------

def load_retained_jupiter_series(
    root: Path = DEFAULT_JUPITER_DIR,
    *,
    site_ids: tuple[str, ...] = ("st-johns", "whitbourne"),
    expires_utc: str | None = None,
    provider_id: str = DEFAULT_PROVIDER_ID,
    attribution_note: str | None = None,
) -> list[EphemerisSeries]:
    """Load the retained #18 Jupiter Horizons JSON files strictly offline."""
    series_list: list[EphemerisSeries] = []
    for site_id in site_ids:
        filename = _JUPITER_FILES.get(site_id)
        if filename is None:
            continue
        path = Path(root) / filename
        if not path.is_file():
            continue
        raw = path.read_bytes()
        doc = json.loads(raw.decode("utf-8"))
        note = attribution_note or (
            "Retained #18 NASA/JPL Horizons reference (2027-01-10T00:00Z..05:00Z, eop.261218.p270316); "
            "computed ephemeris only, not a weather forecast or trip-success probability."
        )
        if expires_utc is not None:
            note = f"{note} Caller-supplied policy expiry: {expires_utc}."
        series_list.append(
            parse_horizons_ephemeris(
                doc,
                site_id=site_id,
                target_id="jupiter",
                category="planets",
                series_id=f"retained-jupiter-{site_id}-2027-01-10",
                title=f"Jupiter ({site_id}, retained #18 Horizons)",
                cadence_seconds=1800,
                expected_target_number="599",
                evidence_kind="retained",
                provider_id=provider_id,
                expires_utc=expires_utc,
                attribution_note=note,
                raw_bytes=raw,
            )
        )
    return series_list


def load_retained_sun_moon_series(
    *,
    site_ids: tuple[str, ...] = ("st-johns", "whitbourne"),
    provider_id: str = DEFAULT_PROVIDER_ID,
) -> tuple[list[EphemerisSeries], dict[str, str]]:
    """Load retained Sun/Moon Horizons records from the read-only local M4 cache.

    Never fabricates or falls back to a fixture if the local SQLite cache is
    absent, revoked, invalid, or expired; missing pairs are reported in the
    returned status dict.
    """
    loaded: list[EphemerisSeries] = []
    status: dict[str, str] = {}
    for target in ("sun", "moon"):
        window = WINDOWS[target]
        for site_id in site_ids:
            key = f"{target}:{site_id}"
            if site_id not in PUBLIC_SITES:
                status[key] = "unknown_site"
                continue
            points: list[SkyPoint] = []
            received_utc: str | None = None
            expires_utc: str | None = None
            digest: str | None = None
            model = "unknown"
            source_ver = "unknown"
            for instant in window.instants(_parse_rfc3339(window.start, "w.start"), _parse_rfc3339(window.end, "w.end")):
                res = m4_sky_sample(site_id, _format_utc(instant), target)
                if res.get("status") != "ready" or not res.get("record"):
                    continue
                rec = res["record"]
                points.append(SkyPoint(rec["validUTC"], float(rec["azimuthDeg"]), float(rec["altitudeDeg"])))
                received_utc = rec.get("receivedUTC") or received_utc
                if res.get("expires") is not None and math.isfinite(res["expires"]):
                    expires_utc = _format_utc(datetime.fromtimestamp(res["expires"], timezone.utc))
                if res.get("contentSHA256") and _SHA256_RE.fullmatch(res["contentSHA256"]):
                    digest = res["contentSHA256"]
                model = rec.get("model") or model
                source_ver = rec.get("sourceVersion") or source_ver
            if not points:
                status[key] = "unavailable"
                continue
            status[key] = "loaded"
            loaded.append(
                EphemerisSeries(
                    series_id=f"retained-{target}-{site_id}-{window.start[:10]}",
                    target_id=target,
                    title=f"{target.title()} ({site_id}, retained M4 Horizons)",
                    category="moon_dark_sky",
                    site_id=site_id,
                    samples=tuple(points),
                    cadence_seconds=window.cadence,
                    evidence_kind="retained",
                    provider_id=provider_id,
                    provider_edition=model,
                    revision=f"{source_ver}/{model}",
                    release_utc=None,
                    received_utc=received_utc,
                    expires_utc=expires_utc,
                    valid_start_utc=window.start,
                    valid_end_utc=window.end,
                    content_sha256=digest,
                    attribution="NASA/JPL Horizons",
                    attribution_note=(
                        "Retained M4 local cache Horizons DE441 ephemeris; "
                        "computed geometry only, not a weather forecast or trip-success probability."
                    ),
                    assumed_elevation_m=PUBLIC_SITES[site_id].height_m,
                    metadata={
                        "source_version": source_ver,
                        "model": model,
                        "convention": FRAME,
                        "convention_note": _DEFAULT_CONVENTION_NOTE,
                    },
                )
            )
    return loaded, status


def build_retained_planets_moon_adapter(
    *,
    include_jupiter: bool = True,
    include_sun_moon: bool = True,
    site_ids: tuple[str, ...] = ("st-johns", "whitbourne"),
    jupiter_expires_utc: str | None = None,
    extra_series: Sequence[EphemerisSeries] = (),
    provider_id: str = DEFAULT_PROVIDER_ID,
) -> tuple[PlanetsMoonAdapter, dict[str, str]]:
    """Build a `PlanetsMoonAdapter` from offline retained local records."""
    items: list[EphemerisSeries] = []
    status: dict[str, str] = {}
    if include_jupiter:
        jup = load_retained_jupiter_series(
            site_ids=site_ids,
            expires_utc=jupiter_expires_utc,
            provider_id=provider_id,
        )
        items.extend(jup)
        loaded_sites = {s.site_id for s in jup}
        for sid in site_ids:
            status[f"jupiter:{sid}"] = "loaded" if sid in loaded_sites else "unavailable"
    if include_sun_moon:
        sm, sm_status = load_retained_sun_moon_series(site_ids=site_ids, provider_id=provider_id)
        items.extend(sm)
        status.update(sm_status)
    items.extend(extra_series)
    return PlanetsMoonAdapter(items, provider_id=provider_id, evidence_kind="retained"), status


def register_planets_moon_adapter(
    index: EventIndex,
    *,
    include_jupiter: bool = True,
    include_sun_moon: bool = True,
    site_ids: tuple[str, ...] = ("st-johns", "whitbourne"),
    jupiter_expires_utc: str | None = None,
    extra_series: Sequence[EphemerisSeries] = (),
    provider_id: str = DEFAULT_PROVIDER_ID,
) -> dict[str, str]:
    """Register the retained `PlanetsMoonAdapter` on an `EventIndex`."""
    adapter, status = build_retained_planets_moon_adapter(
        include_jupiter=include_jupiter,
        include_sun_moon=include_sun_moon,
        site_ids=site_ids,
        jupiter_expires_utc=jupiter_expires_utc,
        extra_series=extra_series,
        provider_id=provider_id,
    )
    index.register_adapter(adapter)
    return status
