"""1-year Island of Newfoundland GOES-19 ABI & ECCC/GHCNh station ingestor (M7.2.1 / #903).

Provides a resumable CLI (``python -B -m avalon.nl_truth_ingest``), a
``sync_once(archive, ...)`` hook for Wave 3's ``SyncManager``, and point/station
read helpers (``load_goes_point_truth``, ``load_station_truth``) for Wave 3's
365-night backtest (``#910``).

Audited public ``$0`` endpoints (see ``docs/experiments/m7/audit/README.md``):
- NOAA GOES-19 ABI: ``https://noaa-goes19.s3.amazonaws.com/`` (``s3://noaa-goes19/``,
  operational GOES-East since ``2025-04-07T00:00:00Z``; ``ABI-L2-ACMF`` and
  ``ABI-L2-CODF``).
- ECCC Hourly Climate API: ``https://api.weather.gc.ca/collections/climate-hourly/items``
  and station discovery ``/collections/climate-stations/items``.
- NOAA GHCNh: ``https://noaa-ghcn-pds.s3.amazonaws.com/`` (``s3://noaa-ghcn-pds/``).

Enforces ADR 0001, ADR 0002, and ADR 0003:
- Separate UTC ``run_utc``, ``release_utc``, ``received_utc``, and ``valid_utc``
  timestamps; ``America/St_Johns`` display formatting via ``observing_plan``.
- Strict quality/missingness masking: ``DQF != 0`` pixels are stored as
  ``NaN``/nodata (never coerced to ``0%`` cloud); ``ABI-L2-CODF`` is explicitly
  flagged as daytime-only (``SZA <= 82 deg``) and nighttime pixels are masked
  (never coerced to ``0``); missing station cloud/visibility fields remain
  ``None`` (never coerced to clear).
- Append-only ``NLArchive`` storage (``snapshot_role="latest_valid"``,
  ``evidence_kind="provider"``, ``tier="historical_archive"``, zero destructive
  purge) with resumable checkpoints.
- Pluggable fetcher/decoder callbacks so unit tests run 100% offline with zero
  network access and without requiring HDF5/NetCDF-4 C libraries.
- Privacy-safe summaries and outputs: zero forbidden coordinate keys and zero
  local filesystem paths emitted in summaries, checkpoints, or point reads.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import io
import json
import math
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

import numpy as np

from .nl_archive import (
    NLArchive,
    NL_ISLAND_BBOX,
    _check_no_private_coords,
    _parse_utc,
    resolve_archive_dir,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    _format_utc,
    canonical_json,
    to_st_johns_display,
)
from .provider_cache_policy import (
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
)

# ---------------------------------------------------------------------------
# Audited constants & provenance metadata
# ---------------------------------------------------------------------------

INGEST_SCHEMA_VERSION = "avalon-nl-truth-ingest/v1"

GOES19_SOURCE_ID = "goes19-abi"
ECCC_SOURCE_ID = "eccc-climate-hourly"
GHCNH_SOURCE_ID = "noaa-ghcnh"
ALL_TRUTH_SOURCES = (GOES19_SOURCE_ID, ECCC_SOURCE_ID, GHCNH_SOURCE_ID)

GOES19_S3_BUCKET = "noaa-goes19"
GOES19_S3_HTTPS_BASE = "https://noaa-goes19.s3.amazonaws.com"
GOES19_SATELLITE_NAME = "GOES-19"
GOES19_PLATFORM_ID = "G19"
GOES19_OPERATIONAL_START_UTC = "2025-04-07T00:00:00Z"
GOES19_PRODUCTS = ("ABI-L2-ACMF", "ABI-L2-CODF")
GOES19_GRID_ID = "goes19-abi-nl-island-v1"
GOES19_ATTRIBUTION = "NOAA GOES-19 ABI (NODD)"
GOES19_LICENCE = "U.S. Government public domain (17 U.S.C. 105); credit NOAA, no implied endorsement"

CODF_MAX_SZA_DEG = 82.0

# Verified against docs/experiments/24-native-scenes/native-evidence.json
GOES19_DEFAULT_PROJECTION: dict[str, Any] = {
    "semi_major_axis": 6378137.0,
    "semi_minor_axis": 6356752.31414,
    "perspective_point_height": 35786023.0,
    "longitude_of_projection_origin": -75.0,
    "sweep_angle_axis": "x",
}

GOES_PRODUCT_SPEC: dict[str, dict[str, Any]] = {
    "ABI-L2-ACMF": {
        "variable": "ACM",
        "archive_field": "acm",
        "dqf_field": "acm_dqf",
        "dqf_dtype": "uint8",
        "dqf_nodata": 255,
        "units": "category_code",
        "fill_value": 255,
        "daytime_only": False,
        "sza_max_deg": None,
        "flag_meanings": {
            0: "clear",
            1: "probably_clear",
            2: "probably_cloudy",
            3: "cloudy",
        },
        "nighttime_note": (
            "Nighttime ACMF relies on IR brightness temperature differences only; "
            "low cloud and fog near the surface carry known ambiguity."
        ),
    },
    "ABI-L2-CODF": {
        "variable": "COD",
        "archive_field": "cod",
        "dqf_field": "cod_dqf",
        "dqf_dtype": "uint16",
        "dqf_nodata": 65535,
        "units": "dimensionless",
        "fill_value": -1.0,
        "daytime_only": True,
        "sza_max_deg": CODF_MAX_SZA_DEG,
        "flag_meanings": None,
        "nighttime_note": (
            "ABI-L2-CODF is daytime-only (SZA <= 82 deg). Nighttime pixels are masked "
            "as unavailable/NaN and must never be coerced to 0."
        ),
    },
}

ECCC_API_BASE = "https://api.weather.gc.ca"
ECCC_STATIONS_URL = f"{ECCC_API_BASE}/collections/climate-stations/items"
ECCC_HOURLY_URL = f"{ECCC_API_BASE}/collections/climate-hourly/items"
ECCC_ATTRIBUTION = "Environment and Climate Change Canada (MSC GeoMet)"
ECCC_LICENCE = "Open Government Licence - Canada"

GHCNH_S3_BUCKET = "noaa-ghcn-pds"
GHCNH_S3_HTTPS_BASE = f"https://{GHCNH_S3_BUCKET}.s3.amazonaws.com"
GHCNH_ATTRIBUTION = "NOAA NCEI Global Historical Climatology Network hourly (GHCNh)"
GHCNH_LICENCE = "U.S. Government public domain (17 U.S.C. 105); credit NOAA/NCEI, no implied endorsement"

STATION_RECORD_TYPE = "station_hourly_obs"
STATION_CATALOG_RECORD_TYPE = "station_metadata"

# Priority Island of Newfoundland stations (M7.2.1 / M7.1.2 audit).
NL_STATION_IDS = ("CYYT", "CYQX", "CYDF", "CYJT", "CYAY")

# Only climate IDs verified in docs/research/station-audit.csv are pre-populated;
# CYDF, CYJT, CYAY remain None until discovered live via ECCC bbox query.
KNOWN_NL_STATION_DIRECTORY: dict[str, dict[str, Any]] = {
    "CYYT": {
        "station_id": "CYYT",
        "tc_id": "YYT",
        "name": "ST. JOHN'S INT'L",
        "climate_identifier": "8403505",
        "audited_source": "docs/research/station-audit.csv",
        "visibility_audited": True,
    },
    "CYQX": {
        "station_id": "CYQX",
        "tc_id": "YQX",
        "name": "GANDER INT'L",
        "climate_identifier": "8401703",
        "alternate_climate_identifiers": ["8401705"],
        "audited_source": "docs/research/station-audit.csv",
        "visibility_audited": True,
    },
    "CYDF": {
        "station_id": "CYDF",
        "tc_id": "YDF",
        "name": "DEER LAKE REGIONAL",
        "climate_identifier": None,
        "audited_source": None,
        "visibility_audited": False,
    },
    "CYJT": {
        "station_id": "CYJT",
        "tc_id": "YJT",
        "name": "STEPHENVILLE",
        "climate_identifier": None,
        "audited_source": None,
        "visibility_audited": False,
    },
    "CYAY": {
        "station_id": "CYAY",
        "tc_id": "YAY",
        "name": "ST. ANTHONY",
        "climate_identifier": None,
        "audited_source": None,
        "visibility_audited": False,
    },
}

_TC_TO_ICAO = {entry["tc_id"]: icao for icao, entry in KNOWN_NL_STATION_DIRECTORY.items()}

_GOES19_FILENAME_RE = re.compile(
    r"^OR_(?P<product>ABI-L2-[A-Z0-9]+)(?:-M(?P<mode>[0-9]+))?_G(?P<platform>[0-9]{2})"
    r"_s(?P<start>[0-9]{14,15})_e(?P<end>[0-9]{14,15})_c(?P<created>[0-9]{14,15})\.nc$"
)
_STATION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_ECCC_MISSING_FLAGS = frozenset({"M", "NA", "N/A", "NULL", ""})
_ECCC_ESTIMATED_OR_CENSORED_FLAGS = frozenset({"E", "T", "S", "C", "A", "B", "D", "F", "L", "<", ">"})
_GHCNH_BAD_QC = frozenset({"2", "3", "6", "7", "9", "E", "M", "R", "S", "W", "X", "Z"})

# Approximate sky cover category mapping without fabricating exact % for ranges.
_SKY_COVER_MAP: dict[str, tuple[str, int | None]] = {
    "CLR": ("clear", 0),
    "SKC": ("clear", 0),
    "CAVOK": ("clear", 0),
    "NCD": ("no_cloud_detected", None),
    "NSC": ("no_significant_cloud", None),
    "FEW": ("few", None),
    "SCT": ("scattered", None),
    "BKN": ("broken", None),
    "OVC": ("overcast", 8),
    "VV": ("vertical_visibility_obscured", None),
    "OBSC": ("obscured", None),
}

DEFAULT_HTTP_TIMEOUT_S = 30.0
DEFAULT_MAX_PAGES = 25
DEFAULT_MAX_WORKERS = 8
MAX_WORKERS_LIMIT = 32
NL_CENTER_LAT_DEG = 48.9
NL_CENTER_LON_DEG = -56.0
NIGHT_MAX_SOLAR_ALT_DEG = -6.0


class TruthIngestError(RuntimeError):
    """Structured error raised during GOES-19 / station ingestion."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


Fetcher = Callable[[str], bytes]


@dataclass(frozen=True)
class GoesKeyInfo:
    """Parsed metadata from a NOAA GOES-19 ABI S3 object key."""

    key: str
    product: str
    mode: str | None
    platform_id: str
    scan_start_utc: str
    scan_end_utc: str
    created_utc: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "product": self.product,
            "mode": self.mode,
            "platform_id": self.platform_id,
            "scan_start_utc": self.scan_start_utc,
            "scan_end_utc": self.scan_end_utc,
            "created_utc": self.created_utc,
        }


@dataclass(frozen=True)
class GoesScene:
    """Decoded GOES-19 ABI scene in native geostationary fixed-grid coordinates."""

    product: str
    data: np.ndarray
    dqf: np.ndarray
    x: np.ndarray
    y: np.ndarray
    projection: Mapping[str, Any]
    scan_start_utc: str
    scan_end_utc: str
    created_utc: str
    platform_id: str = GOES19_PLATFORM_ID
    scene_id: str = "Full Disk"
    fill_value: float | None = None
    dqf_fill_value: int | None = None
    sza_deg: np.ndarray | None = None
    units: str | None = None
    source_key: str | None = None
    extra_attrs: dict[str, Any] = field(default_factory=dict)


GoesDecoder = Callable[[bytes, str, GoesKeyInfo], GoesScene]


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------


def _validate_max_workers(max_workers: int) -> int:
    if type(max_workers) is not int or not (1 <= max_workers <= MAX_WORKERS_LIMIT):
        raise TruthIngestError(
            "invalid_max_workers",
            f"'max_workers' must be an integer in [1, {MAX_WORKERS_LIMIT}]; got {max_workers!r}.",
        )
    return max_workers


def _existing_goes_hours(
    archive: NLArchive,
    *,
    products: Sequence[str],
    start_utc: str,
    end_utc: str,
) -> set[tuple[str, str]]:
    """Return archived ``(archive_field, floored_hour_utc)`` pairs using read-only lookup."""
    fields = tuple(GOES_PRODUCT_SPEC[p]["archive_field"] for p in products if p in GOES_PRODUCT_SPEC)
    if not fields:
        return set()
    start_floor = _floor_to_hour(_parse_utc(start_utc, "start_utc"))
    end_ceil = _floor_to_hour(_parse_utc(end_utc, "end_utc")) + timedelta(hours=1)
    start_s = _format_utc(start_floor)
    end_s = _format_utc(end_ceil)

    existing_fn = getattr(archive, "existing_grid_slices", None)
    if not callable(existing_fn):
        return set()
    raw = existing_fn(
        GOES19_SOURCE_ID,
        fields=fields,
        start_valid_utc=start_s,
        end_valid_utc=end_s,
    )
    if not isinstance(raw, (set, list, tuple)):
        return set()
    out: set[tuple[str, str]] = set()
    for item in raw:
        if isinstance(item, tuple) and len(item) >= 2:
            f_name = str(item[0])
            v_dt = _parse_utc(str(item[-1]), "valid_utc")
            if start_floor <= v_dt < end_ceil:
                out.add((f_name, _format_utc(_floor_to_hour(v_dt))))
    return out


def compute_solar_altitude_deg(
    lat_deg: float,
    lon_deg: float,
    utc_dt: datetime,
) -> float:
    """Compute solar altitude angle (degrees) using NOAA's fractional-year approximation."""
    return 90.0 - float(compute_solar_zenith_angle_deg(lat_deg, lon_deg, utc_dt))


def is_nl_nighttime_hour(
    hour_utc: datetime | str,
    *,
    lat_deg: float = NL_CENTER_LAT_DEG,
    lon_deg: float = NL_CENTER_LON_DEG,
    max_sun_alt_deg: float = NIGHT_MAX_SOLAR_ALT_DEG,
) -> bool:
    """Return True when solar altitude at Island of Newfoundland center is ``<= max_sun_alt_deg``."""
    dt = _parse_utc(hour_utc, "hour_utc") if isinstance(hour_utc, str) else hour_utc.astimezone(timezone.utc)
    return compute_solar_altitude_deg(lat_deg, lon_deg, dt) <= float(max_sun_alt_deg)


def _floor_to_hour(dt: datetime) -> datetime:
    utc = dt.astimezone(timezone.utc)
    return utc.replace(minute=0, second=0, microsecond=0)


def _iter_hours(start_utc: str, end_utc: str, *, max_hours: int | None = None) -> list[datetime]:
    start_dt = _floor_to_hour(_parse_utc(start_utc, "start_utc"))
    end_dt = _floor_to_hour(_parse_utc(end_utc, "end_utc"))
    if end_dt < start_dt:
        raise TruthIngestError("invalid_window", "'end_utc' must be >= 'start_utc'.")
    hours: list[datetime] = []
    cur = start_dt
    while cur <= end_dt:
        hours.append(cur)
        if max_hours is not None and len(hours) >= max_hours:
            break
        cur += timedelta(hours=1)
    return hours


def _parse_goes_compact_utc(token: str) -> str:
    """Parse GOES filename timestamp ``YYYYDDDHHMMSS[d]`` to RFC 3339 UTC."""
    if not token.isdigit() or len(token) not in (14, 15):
        raise TruthIngestError("invalid_goes_timestamp", f"Unexpected GOES timestamp token: {token!r}")
    year = int(token[0:4])
    doy = int(token[4:7])
    hour = int(token[7:9])
    minute = int(token[9:11])
    second = int(token[11:13])
    tenth = int(token[13]) if len(token) >= 14 else 0
    if not (1 <= doy <= 366 and 0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        raise TruthIngestError("invalid_goes_timestamp", f"Out-of-range GOES timestamp token: {token!r}")
    base = datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(
        days=doy - 1, hours=hour, minutes=minute, seconds=second, microseconds=tenth * 100_000
    )
    if base.year != year:
        raise TruthIngestError("invalid_goes_timestamp", f"DOY overflow in GOES timestamp token: {token!r}")
    return _format_utc(base)


def _compact_sha256(payload: Any) -> str:
    import hashlib

    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _parse_optional_float(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if math.isfinite(val) else None
    if isinstance(raw, str):
        cleaned = raw.strip()
        if not cleaned or cleaned.upper() in _ECCC_MISSING_FLAGS or cleaned in ("--", "-", "M", "9999", "99999"):
            return None
        if cleaned[0] in ("<", ">"):
            # Callers handle censoring prefix separately before/alongside calling this.
            cleaned = cleaned[1:].strip()
        try:
            val = float(cleaned)
        except ValueError:
            return None
        return val if math.isfinite(val) else None
    return None


def _parse_optional_timestamp_utc(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    # ECCC GeoMet uses "YYYY-MM-DD HH:MM:SS" or RFC 3339.
    if "T" not in text and " " in text and len(text) >= 19:
        text = text[:10] + "T" + text[11:19] + "Z"
    elif text.endswith("+00:00"):
        text = text[:-6] + "Z"
    elif "T" in text and not text.endswith("Z") and "+" not in text[10:] and "-" not in text[10:]:
        text = text + "Z"
    try:
        return _format_utc(_parse_utc(text, "timestamp"))
    except Exception:
        return None


def _default_http_fetcher(url: str) -> bytes:
    """Lazy HTTP GET fetcher using httpx (never invoked during import or offline tests)."""
    import httpx

    with httpx.Client(timeout=DEFAULT_HTTP_TIMEOUT_S, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return bytes(resp.content)


def _redact_error(exc: Exception) -> str:
    msg = f"{type(exc).__name__}: {str(exc)}"
    # Avoid leaking local paths or query strings with tokens.
    msg = re.sub(r"/(?:Users|home|tmp|var|private|opt)/[^\s'\"]+", "<local-path>", msg)
    msg = re.sub(r"\?[^\s'\"]+", "?<redacted>", msg)
    return msg[:240]


def _normalize_bbox(bbox: Mapping[str, float] | None) -> dict[str, float]:
    src = NL_ISLAND_BBOX if bbox is None else bbox
    lat_min = float(src["lat_min"])
    lat_max = float(src["lat_max"])
    lon_min = float(src["lon_min"])
    lon_max = float(src["lon_max"])
    if not (math.isfinite(lat_min) and math.isfinite(lat_max) and lat_min < lat_max):
        raise TruthIngestError("invalid_bbox", "Invalid latitude bounds in bbox.")
    if not (math.isfinite(lon_min) and math.isfinite(lon_max) and lon_min < lon_max):
        raise TruthIngestError("invalid_bbox", "Invalid longitude bounds in bbox.")
    return {"lat_min": lat_min, "lat_max": lat_max, "lon_min": lon_min, "lon_max": lon_max}


# ---------------------------------------------------------------------------
# GOES-19 fixed-grid projection, solar zenith angle & cropping
# ---------------------------------------------------------------------------


def _projection_params(projection: Mapping[str, Any] | None) -> dict[str, Any]:
    raw = GOES19_DEFAULT_PROJECTION if projection is None else projection
    a = float(raw.get("semi_major_axis", GOES19_DEFAULT_PROJECTION["semi_major_axis"]))
    b = float(raw.get("semi_minor_axis", GOES19_DEFAULT_PROJECTION["semi_minor_axis"]))
    h_sat = float(raw.get("perspective_point_height", GOES19_DEFAULT_PROJECTION["perspective_point_height"]))
    origin = float(
        raw.get("longitude_of_projection_origin", GOES19_DEFAULT_PROJECTION["longitude_of_projection_origin"])
    )
    sweep = str(raw.get("sweep_angle_axis", GOES19_DEFAULT_PROJECTION["sweep_angle_axis"]))
    if sweep not in ("x", "y"):
        raise TruthIngestError("unsupported_projection", f"Unsupported sweep_angle_axis: {sweep!r}")
    if a <= 0 or b <= 0 or h_sat <= 0 or b > a:
        raise TruthIngestError("unsupported_projection", "Invalid ellipsoid/height projection constants.")
    return {
        "semi_major_axis": a,
        "semi_minor_axis": b,
        "perspective_point_height": h_sat,
        "H": a + h_sat,
        "longitude_of_projection_origin": origin,
        "sweep_angle_axis": sweep,
    }


def goes_latlon_to_xy(
    lat_deg: np.ndarray | float,
    lon_deg: np.ndarray | float,
    projection: Mapping[str, Any] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Project geodetic ``(lat_deg, lon_deg)`` to GOES ABI scan angles ``(x, y)`` in radians.

    Points beyond the Earth limb return ``np.nan``.
    """
    p = _projection_params(projection)
    a = p["semi_major_axis"]
    b = p["semi_minor_axis"]
    big_h = p["H"]
    origin = p["longitude_of_projection_origin"]
    sweep = p["sweep_angle_axis"]

    lat = np.deg2rad(np.asarray(lat_deg, dtype=np.float64))
    dlon = np.deg2rad(np.asarray(lon_deg, dtype=np.float64) - origin)
    lat, dlon = np.broadcast_arrays(lat, dlon)

    e2 = 1.0 - (b * b) / (a * a)
    c_lat = np.arctan((b * b) / (a * a) * np.tan(lat))
    r_c = b / np.sqrt(1.0 - e2 * np.cos(c_lat) ** 2)

    sx = big_h - r_c * np.cos(c_lat) * np.cos(dlon)
    sy = -r_c * np.cos(c_lat) * np.sin(dlon)
    sz = r_c * np.sin(c_lat)

    # Visibility test: point must lie on the satellite-facing hemisphere.
    visible = (big_h * (big_h - sx)) >= (sy * sy + ((a * a) / (b * b)) * sz * sz)

    if sweep == "x":
        x = np.where(visible, np.arcsin(np.clip(-sy / np.sqrt(sx * sx + sy * sy + sz * sz), -1.0, 1.0)), np.nan)
        y = np.where(visible, np.arctan2(sz, sx), np.nan)
    else:
        y = np.where(visible, np.arcsin(np.clip(sz / np.sqrt(sx * sx + sy * sy + sz * sz), -1.0, 1.0)), np.nan)
        x = np.where(visible, np.arctan2(-sy, sx), np.nan)
    return x, y


def goes_xy_to_latlon(
    x_rad: np.ndarray | float,
    y_rad: np.ndarray | float,
    projection: Mapping[str, Any] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Inverse-project GOES ABI fixed-grid scan angles ``(x, y)`` (radians) to ``(lat_deg, lon_deg)``."""
    p = _projection_params(projection)
    a = p["semi_major_axis"]
    b = p["semi_minor_axis"]
    big_h = p["H"]
    origin = p["longitude_of_projection_origin"]
    sweep = p["sweep_angle_axis"]

    x = np.asarray(x_rad, dtype=np.float64)
    y = np.asarray(y_rad, dtype=np.float64)
    x, y = np.broadcast_arrays(x, y)

    sin_x = np.sin(x)
    cos_x = np.cos(x)
    sin_y = np.sin(y)
    cos_y = np.cos(y)
    ratio = (a * a) / (b * b)

    if sweep == "x":
        ca = sin_x * sin_x + cos_x * cos_x * (cos_y * cos_y + ratio * sin_y * sin_y)
        cb = -2.0 * big_h * cos_x * cos_y
        cc = big_h * big_h - a * a
        disc = cb * cb - 4.0 * ca * cc
        valid = (disc >= 0.0) & (np.abs(x) < math.pi / 2.0) & (np.abs(y) < math.pi / 2.0)
        safe_disc = np.where(valid, disc, 0.0)
        rs = (-cb - np.sqrt(safe_disc)) / (2.0 * ca)
        sx = rs * cos_x * cos_y
        sy = -rs * sin_x
        sz = rs * cos_x * sin_y
    else:
        ca = cos_y * cos_y + ratio * sin_y * sin_y
        cb = -2.0 * big_h * cos_x * cos_y
        cc = big_h * big_h - a * a
        disc = cb * cb - 4.0 * ca * cc
        valid = (disc >= 0.0) & (np.abs(x) < math.pi / 2.0) & (np.abs(y) < math.pi / 2.0)
        safe_disc = np.where(valid, disc, 0.0)
        rs = (-cb - np.sqrt(safe_disc)) / (2.0 * ca)
        sx = rs * cos_x * cos_y
        sy = -rs * sin_x * cos_y
        sz = rs * sin_y

    # Match GOES-R PUG Vol 4 geodetic latitude and longitude.
    dx = big_h - sx
    lat_rad = np.arctan(ratio * sz / np.sqrt(dx * dx + sy * sy))
    lon_rad = np.deg2rad(origin) - np.arctan2(sy, dx)

    lat_deg = np.where(valid, np.rad2deg(lat_rad), np.nan)
    lon_deg = np.where(valid, np.rad2deg(lon_rad), np.nan)
    return lat_deg, lon_deg


def compute_view_zenith_angle_deg(
    lat_deg: np.ndarray,
    lon_deg: np.ndarray,
    projection: Mapping[str, Any] | None = None,
) -> np.ndarray:
    """Compute approximate satellite viewing zenith angle (degrees) for parallax awareness."""
    p = _projection_params(projection)
    a = p["semi_major_axis"]
    big_h = p["H"]
    origin = p["longitude_of_projection_origin"]

    lat = np.deg2rad(np.asarray(lat_deg, dtype=np.float64))
    dlon = np.deg2rad(np.asarray(lon_deg, dtype=np.float64) - origin)
    cos_beta = np.clip(np.cos(lat) * np.cos(dlon), -1.0, 1.0)
    beta = np.arccos(cos_beta)
    r_sat = big_h / a
    num = r_sat * np.sin(beta)
    den = np.sqrt(1.0 + r_sat * r_sat - 2.0 * r_sat * np.cos(beta))
    return np.rad2deg(np.arcsin(np.clip(num / np.maximum(den, 1e-12), -1.0, 1.0)))


def compute_solar_zenith_angle_deg(
    lat_deg: np.ndarray | float,
    lon_deg: np.ndarray | float,
    utc_dt: datetime,
) -> np.ndarray:
    """Compute solar zenith angle (degrees) using NOAA's fractional-year approximation."""
    dt = utc_dt.astimezone(timezone.utc)
    doy = dt.timetuple().tm_yday
    hour_frac = dt.hour + dt.minute / 60.0 + dt.second / 3600.0 + dt.microsecond / 3.6e9
    gamma = 2.0 * math.pi / 365.0 * (doy - 1 + (hour_frac - 12.0) / 24.0)

    eqtime = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2.0 * gamma)
        - 0.040849 * math.sin(2.0 * gamma)
    )
    decl = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2.0 * gamma)
        + 0.000907 * math.sin(2.0 * gamma)
        - 0.002697 * math.cos(3.0 * gamma)
        + 0.001480 * math.sin(3.0 * gamma)
    )

    lat = np.deg2rad(np.asarray(lat_deg, dtype=np.float64))
    lon = np.asarray(lon_deg, dtype=np.float64)
    lat, lon = np.broadcast_arrays(lat, lon)

    time_offset = eqtime + 4.0 * lon
    tst = (hour_frac * 60.0 + time_offset) % 1440.0
    hour_angle = np.deg2rad(tst / 4.0 - 180.0)

    cos_sza = np.clip(
        np.sin(lat) * math.sin(decl) + np.cos(lat) * math.cos(decl) * np.cos(hour_angle),
        -1.0,
        1.0,
    )
    return np.rad2deg(np.arccos(cos_sza))


def classify_codf_dqf_flag(raw: int) -> dict[str, Any]:
    """Classify a GOES-R ABI-L2-CODF DQF bitfield per NOAA PUG Vol. 5 Table 5.7.6.1."""
    if type(raw) is not int or raw < 0 or raw > 1023:
        return {"status": "unavailable", "reason": "unknown_flag", "raw": raw}
    algorithm_bits = raw & 3
    if algorithm_bits not in (1, 2):
        return {"status": "unavailable", "reason": "ambiguous_algorithm", "raw": raw}
    degraded = (raw & 4) != 0
    if not degraded and (raw & 1016) != 0:
        return {"status": "unavailable", "reason": "inconsistent_quality", "raw": raw}
    return {
        "status": "classified",
        "raw": raw,
        "algorithm": "night" if algorithm_bits == 1 else "day",
        "quality": "degraded" if degraded else "good",
        "twilight": (raw & 16) != 0,
    }


def parse_goes19_filename(key: str) -> GoesKeyInfo:
    """Parse and validate a NOAA GOES-19 ABI object key."""
    if not isinstance(key, str) or not key or ".." in key:
        raise TruthIngestError("invalid_goes_key", f"Invalid GOES object key: {key!r}")
    basename = key.rsplit("/", 1)[-1]
    match = _GOES19_FILENAME_RE.fullmatch(basename)
    if match is None:
        raise TruthIngestError("invalid_goes_key", f"Key does not match ABI L2 filename pattern: {basename!r}")
    platform = f"G{match.group('platform')}"
    if platform != GOES19_PLATFORM_ID:
        raise TruthIngestError(
            "unsupported_satellite",
            f"Expected platform {GOES19_PLATFORM_ID} (GOES-19); got {platform}.",
        )
    product = match.group("product")
    return GoesKeyInfo(
        key=key,
        product=product,
        mode=match.group("mode"),
        platform_id=platform,
        scan_start_utc=_parse_goes_compact_utc(match.group("start")),
        scan_end_utc=_parse_goes_compact_utc(match.group("end")),
        created_utc=_parse_goes_compact_utc(match.group("created")),
    )


def build_goes19_hour_prefix(product: str, hour_utc: datetime | str) -> str:
    """Build the S3 prefix ``<PRODUCT>/<YYYY>/<DOY:03d>/<HH:02d>/`` for a UTC hour."""
    if product not in GOES19_PRODUCTS:
        raise TruthIngestError("unsupported_product", f"Unsupported GOES-19 product: {product!r}")
    dt = _parse_utc(hour_utc, "hour_utc") if isinstance(hour_utc, str) else hour_utc.astimezone(timezone.utc)
    if dt < _parse_utc(GOES19_OPERATIONAL_START_UTC, "operational_start"):
        raise TruthIngestError(
            "unsupported_satellite_epoch",
            f"Requested hour {_format_utc(dt)} predates GOES-19 operational GOES-East start "
            f"({GOES19_OPERATIONAL_START_UTC}); refusing silent GOES-16 substitution.",
        )
    doy = dt.timetuple().tm_yday
    return f"{product}/{dt.year:04d}/{doy:03d}/{dt.hour:02d}/"


def build_goes19_list_url(product: str, hour_utc: datetime | str, *, continuation_token: str | None = None) -> str:
    """Construct an anonymous HTTPS S3 ListObjectsV2 URL for ``noaa-goes19``."""
    prefix = build_goes19_hour_prefix(product, hour_utc)
    params: dict[str, str] = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
    if continuation_token:
        params["continuation-token"] = continuation_token
    return f"{GOES19_S3_HTTPS_BASE}/?{urlencode(params)}"


def build_goes19_object_url(key: str) -> str:
    """Construct an anonymous HTTPS object URL for ``noaa-goes19``."""
    if not isinstance(key, str) or not key or key.startswith("/") or ".." in key:
        raise TruthIngestError("invalid_goes_key", f"Invalid GOES object key: {key!r}")
    return f"{GOES19_S3_HTTPS_BASE}/{key}"


def parse_s3_list_bucket_xml(xml_bytes: bytes) -> tuple[list[str], str | None]:
    """Parse an S3 ListObjectsV2 XML response into ``(keys, next_continuation_token)``."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise TruthIngestError("invalid_s3_listing", f"Malformed S3 XML listing: {exc}") from exc

    def _local_tag(tag: str) -> str:
        return tag.split("}", 1)[-1] if "}" in tag else tag

    keys: list[str] = []
    is_truncated = False
    next_token: str | None = None
    for child in root:
        tag = _local_tag(child.tag)
        if tag == "Contents":
            for sub in child:
                if _local_tag(sub.tag) == "Key" and sub.text:
                    keys.append(sub.text.strip())
        elif tag == "IsTruncated" and child.text:
            is_truncated = child.text.strip().lower() == "true"
        elif tag == "NextContinuationToken" and child.text:
            next_token = child.text.strip()
    return sorted(keys), (next_token if is_truncated else None)


def select_hourly_goes19_key(keys: Sequence[str], product: str, target_hour_utc: datetime | str) -> GoesKeyInfo:
    """Pick the GOES-19 Mode 6 (or earliest available) scan closest to ``target_hour_utc``."""
    target_dt = (
        _floor_to_hour(_parse_utc(target_hour_utc, "target_hour_utc"))
        if isinstance(target_hour_utc, str)
        else _floor_to_hour(target_hour_utc)
    )
    candidates: list[GoesKeyInfo] = []
    for key in keys:
        try:
            info = parse_goes19_filename(key)
        except TruthIngestError:
            continue
        if info.product != product:
            continue
        candidates.append(info)
    if not candidates:
        raise TruthIngestError(
            "no_goes19_scan",
            f"No valid {GOES19_PLATFORM_ID} {product} scans found for {_format_utc(target_dt)}.",
        )
    # Prefer Mode 6 Full Disk scan closest to the top of the target hour.
    def _rank(info: GoesKeyInfo) -> tuple[int, float, str]:
        scan_dt = _parse_utc(info.scan_start_utc, "scan_start_utc")
        mode_pref = 0 if info.mode == "6" else 1
        return (mode_pref, abs((scan_dt - target_dt).total_seconds()), info.key)

    return min(candidates, key=_rank)


def decode_goes19_netcdf_bytes(raw_bytes: bytes, product: str, key_info: GoesKeyInfo) -> GoesScene:
    """Decode a GOES-19 ABI NetCDF file using installed NetCDF/HDF5 libraries.

    Checks ``netCDF4``, ``h5netcdf``, ``h5py``, and ``scipy.io.netcdf_file``
    (classic NetCDF-3 fallback). Raises ``TruthIngestError("decoder_unavailable", ...)``
    if no compatible NetCDF-4/HDF5 library is installed.
    """
    spec = GOES_PRODUCT_SPEC.get(product)
    if spec is None:
        raise TruthIngestError("unsupported_product", f"Unsupported GOES-19 product: {product!r}")
    var_name = spec["variable"]

    with tempfile.NamedTemporaryFile(suffix=".nc") as tmp:
        tmp.write(raw_bytes)
        tmp.flush()

        # 1. netCDF4 (preferred for full CF/NetCDF-4 support)
        try:
            import netCDF4  # type: ignore[import-not-found]

            with netCDF4.Dataset(tmp.name, mode="r") as ds:
                ds.set_auto_mask(False)
                proj_var = ds.variables["goes_imager_projection"]
                proj = {k: getattr(proj_var, k) for k in proj_var.ncattrs()}
                data_var = ds.variables[var_name]
                dqf_var = ds.variables["DQF"]
                data_arr = np.asarray(data_var[:], dtype=np.float64)
                if "scale_factor" in data_var.ncattrs() or "add_offset" in data_var.ncattrs():
                    sf = float(getattr(data_var, "scale_factor", 1.0))
                    ao = float(getattr(data_var, "add_offset", 0.0))
                    fill_raw = getattr(data_var, "_FillValue", None)
                    valid = np.ones(data_arr.shape, dtype=bool)
                    if fill_raw is not None:
                        valid = data_arr != float(fill_raw)
                    data_arr = np.where(valid, data_arr * sf + ao, np.nan)
                dqf_arr = np.asarray(dqf_var[:])
                x_var = ds.variables["x"]
                y_var = ds.variables["y"]
                x_rad = np.asarray(x_var[:], dtype=np.float64) * float(getattr(x_var, "scale_factor", 1.0)) + float(
                    getattr(x_var, "add_offset", 0.0)
                )
                y_rad = np.asarray(y_var[:], dtype=np.float64) * float(getattr(y_var, "scale_factor", 1.0)) + float(
                    getattr(y_var, "add_offset", 0.0)
                )
                return GoesScene(
                    product=product,
                    data=data_arr,
                    dqf=dqf_arr,
                    x=x_rad,
                    y=y_rad,
                    projection=proj,
                    scan_start_utc=str(getattr(ds, "time_coverage_start", key_info.scan_start_utc)),
                    scan_end_utc=str(getattr(ds, "time_coverage_end", key_info.scan_end_utc)),
                    created_utc=str(getattr(ds, "date_created", key_info.created_utc)),
                    platform_id=str(getattr(ds, "platform_ID", key_info.platform_id)),
                    scene_id=str(getattr(ds, "scene_id", "Full Disk")),
                    fill_value=None,
                    dqf_fill_value=int(getattr(dqf_var, "_FillValue", spec["dqf_nodata"])),
                    units=spec["units"],
                    source_key=key_info.key,
                )
        except ImportError:
            pass

        # 2. h5netcdf
        try:
            import h5netcdf  # type: ignore[import-not-found]

            with h5netcdf.File(tmp.name, mode="r") as ds:
                proj_var = ds.variables["goes_imager_projection"]
                proj = dict(proj_var.attrs)
                data_var = ds.variables[var_name]
                dqf_var = ds.variables["DQF"]
                data_arr = np.asarray(data_var[:], dtype=np.float64)
                fill_raw = data_var.attrs.get("_FillValue")
                sf = float(data_var.attrs.get("scale_factor", 1.0))
                ao = float(data_var.attrs.get("add_offset", 0.0))
                if fill_raw is not None:
                    data_arr = np.where(data_arr != float(fill_raw), data_arr * sf + ao, np.nan)
                else:
                    data_arr = data_arr * sf + ao
                x_var = ds.variables["x"]
                y_var = ds.variables["y"]
                x_rad = np.asarray(x_var[:], dtype=np.float64) * float(x_var.attrs.get("scale_factor", 1.0)) + float(
                    x_var.attrs.get("add_offset", 0.0)
                )
                y_rad = np.asarray(y_var[:], dtype=np.float64) * float(y_var.attrs.get("scale_factor", 1.0)) + float(
                    y_var.attrs.get("add_offset", 0.0)
                )
                return GoesScene(
                    product=product,
                    data=data_arr,
                    dqf=np.asarray(dqf_var[:]),
                    x=x_rad,
                    y=y_rad,
                    projection=proj,
                    scan_start_utc=str(ds.attrs.get("time_coverage_start", key_info.scan_start_utc)),
                    scan_end_utc=str(ds.attrs.get("time_coverage_end", key_info.scan_end_utc)),
                    created_utc=str(ds.attrs.get("date_created", key_info.created_utc)),
                    platform_id=str(ds.attrs.get("platform_ID", key_info.platform_id)),
                    scene_id=str(ds.attrs.get("scene_id", "Full Disk")),
                    fill_value=None,
                    dqf_fill_value=int(dqf_var.attrs.get("_FillValue", spec["dqf_nodata"])),
                    units=spec["units"],
                    source_key=key_info.key,
                )
        except ImportError:
            pass

        # 3. h5py (GOES-19 NetCDF-4 files are HDF5 underneath)
        try:
            import h5py  # type: ignore[import-not-found]

            with h5py.File(tmp.name, mode="r") as h5:
                def _h5_scalar(val: Any) -> Any:
                    if isinstance(val, np.ndarray) and val.size == 1:
                        val = val.reshape(()).item()
                    return val.decode() if isinstance(val, (bytes, np.bytes_)) else val

                proj_ds = h5["goes_imager_projection"]
                proj = {k: _h5_scalar(v) for k, v in proj_ds.attrs.items()}
                data_ds = h5[var_name]
                dqf_ds = h5["DQF"]
                data_arr = np.asarray(data_ds[:], dtype=np.float64)
                fill_raw = data_ds.attrs.get("_FillValue")
                sf = float(_h5_scalar(data_ds.attrs.get("scale_factor", 1.0)))
                ao = float(_h5_scalar(data_ds.attrs.get("add_offset", 0.0)))
                if fill_raw is not None:
                    fill_scalar = float(_h5_scalar(fill_raw))
                    data_arr = np.where(data_arr != fill_scalar, data_arr * sf + ao, np.nan)
                else:
                    data_arr = data_arr * sf + ao
                x_ds = h5["x"]
                y_ds = h5["y"]
                x_rad = np.asarray(x_ds[:], dtype=np.float64) * float(
                    _h5_scalar(x_ds.attrs.get("scale_factor", 1.0))
                ) + float(_h5_scalar(x_ds.attrs.get("add_offset", 0.0)))
                y_rad = np.asarray(y_ds[:], dtype=np.float64) * float(
                    _h5_scalar(y_ds.attrs.get("scale_factor", 1.0))
                ) + float(_h5_scalar(y_ds.attrs.get("add_offset", 0.0)))

                def _attr_str(name: str, fallback: str) -> str:
                    return str(_h5_scalar(h5.attrs.get(name, fallback)))

                return GoesScene(
                    product=product,
                    data=data_arr,
                    dqf=np.asarray(dqf_ds[:]),
                    x=x_rad,
                    y=y_rad,
                    projection=proj,
                    scan_start_utc=_attr_str("time_coverage_start", key_info.scan_start_utc),
                    scan_end_utc=_attr_str("time_coverage_end", key_info.scan_end_utc),
                    created_utc=_attr_str("date_created", key_info.created_utc),
                    platform_id=_attr_str("platform_ID", key_info.platform_id),
                    scene_id=_attr_str("scene_id", "Full Disk"),
                    fill_value=None,
                    dqf_fill_value=int(_h5_scalar(dqf_ds.attrs.get("_FillValue", spec["dqf_nodata"]))),
                    units=spec["units"],
                    source_key=key_info.key,
                )
        except ImportError:
            pass

        # 4. scipy.io.netcdf_file (classic NetCDF-3 only)
        if raw_bytes.startswith(b"CDF"):
            from scipy.io import netcdf_file  # type: ignore[import-untyped]

            with netcdf_file(tmp.name, mode="r", mmap=False) as ds:
                proj_var = ds.variables["goes_imager_projection"]
                proj = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in proj_var._attributes.items()}
                data_var = ds.variables[var_name]
                dqf_var = ds.variables["DQF"]
                data_arr = np.asarray(data_var.data, dtype=np.float64)
                fill_raw = data_var._attributes.get("_FillValue")
                sf = float(data_var._attributes.get("scale_factor", 1.0))
                ao = float(data_var._attributes.get("add_offset", 0.0))
                if fill_raw is not None:
                    data_arr = np.where(data_arr != float(fill_raw), data_arr * sf + ao, np.nan)
                else:
                    data_arr = data_arr * sf + ao
                x_var = ds.variables["x"]
                y_var = ds.variables["y"]
                x_rad = np.asarray(x_var.data, dtype=np.float64) * float(
                    x_var._attributes.get("scale_factor", 1.0)
                ) + float(x_var._attributes.get("add_offset", 0.0))
                y_rad = np.asarray(y_var.data, dtype=np.float64) * float(
                    y_var._attributes.get("scale_factor", 1.0)
                ) + float(y_var._attributes.get("add_offset", 0.0))
                return GoesScene(
                    product=product,
                    data=data_arr,
                    dqf=np.asarray(dqf_var.data),
                    x=x_rad,
                    y=y_rad,
                    projection=proj,
                    scan_start_utc=key_info.scan_start_utc,
                    scan_end_utc=key_info.scan_end_utc,
                    created_utc=key_info.created_utc,
                    platform_id=key_info.platform_id,
                    fill_value=None,
                    dqf_fill_value=int(dqf_var._attributes.get("_FillValue", spec["dqf_nodata"])),
                    units=spec["units"],
                    source_key=key_info.key,
                )

    raise TruthIngestError(
        "decoder_unavailable",
        "No NetCDF-4/HDF5 decoder installed (install 'netCDF4', 'h5netcdf', or 'h5py') "
        "to decode live GOES-19 ABI .nc files.",
    )


def crop_goes_scene(
    scene: GoesScene,
    bbox: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Crop a GOES-19 fixed-grid scene to ``bbox`` and apply strict DQF/daytime masking.

    Guarantees:
    - Pixels with ``DQF != 0``, non-finite values, or ``_FillValue`` are stored as
      ``np.nan`` in the float32 data array (NEVER coerced to ``0``).
    - For ``ABI-L2-CODF``, pixels with ``SZA > 82 deg`` are masked to ``np.nan``
      and flagged as nighttime-only unavailable (never coerced to ``0``).
    - ``lat_grid`` and ``lon_grid`` inside ``grid_meta`` are strictly finite.
    """
    spec = GOES_PRODUCT_SPEC.get(scene.product)
    if spec is None:
        raise TruthIngestError("unsupported_product", f"Unsupported GOES-19 product: {scene.product!r}")
    if scene.platform_id != GOES19_PLATFORM_ID:
        raise TruthIngestError(
            "unsupported_satellite",
            f"Expected GOES-19 platform '{GOES19_PLATFORM_ID}'; got {scene.platform_id!r}.",
        )

    bb = _normalize_bbox(bbox)
    proj = _projection_params(scene.projection)

    x_axis = np.asarray(scene.x, dtype=np.float64)
    y_axis = np.asarray(scene.y, dtype=np.float64)
    data = np.asarray(scene.data, dtype=np.float64)
    dqf = np.asarray(scene.dqf)
    if x_axis.ndim != 1 or y_axis.ndim != 1:
        raise TruthIngestError("invalid_scene", "'x' and 'y' scan-angle axes must be 1D arrays.")
    if data.ndim != 2 or data.shape != (y_axis.size, x_axis.size):
        raise TruthIngestError(
            "invalid_scene",
            f"Scene data shape {data.shape} does not match (len(y), len(x)) = {(y_axis.size, x_axis.size)}.",
        )
    if dqf.shape != data.shape:
        raise TruthIngestError("invalid_scene", f"DQF shape {dqf.shape} does not match data shape {data.shape}.")

    # Sample the full bbox perimeter so curved geostationary edges are captured cleanly.
    edge_lats = np.concatenate([
        np.linspace(bb["lat_min"], bb["lat_max"], 17),
        np.full(17, bb["lat_max"]),
        np.linspace(bb["lat_max"], bb["lat_min"], 17),
        np.full(17, bb["lat_min"]),
    ])
    edge_lons = np.concatenate([
        np.full(17, bb["lon_min"]),
        np.linspace(bb["lon_min"], bb["lon_max"], 17),
        np.full(17, bb["lon_max"]),
        np.linspace(bb["lon_max"], bb["lon_min"], 17),
    ])
    bx, by = goes_latlon_to_xy(edge_lats, edge_lons, proj)
    finite_bounds = np.isfinite(bx) & np.isfinite(by)
    if not np.any(finite_bounds):
        raise TruthIngestError("bbox_off_disk", "Target bounding box lies completely beyond the GOES-19 limb.")

    x_lo, x_hi = float(np.nanmin(bx)), float(np.nanmax(bx))
    y_lo, y_hi = float(np.nanmin(by)), float(np.nanmax(by))

    x_mask = (x_axis >= x_lo) & (x_axis <= x_hi)
    y_mask = (y_axis >= y_lo) & (y_axis <= y_hi)
    if not np.any(x_mask) or not np.any(y_mask):
        raise TruthIngestError("bbox_no_overlap", "GOES-19 scene axes do not overlap the target bounding box.")

    x_idx = np.flatnonzero(x_mask)
    y_idx = np.flatnonzero(y_mask)
    r0, r1 = int(y_idx[0]), int(y_idx[-1]) + 1
    c0, c1 = int(x_idx[0]), int(x_idx[-1]) + 1

    x_sub = x_axis[c0:c1]
    y_sub = y_axis[r0:r1]
    data_sub = data[r0:r1, c0:c1].copy()
    dqf_sub = dqf[r0:r1, c0:c1].copy()

    xx, yy = np.meshgrid(x_sub, y_sub)
    lat_grid, lon_grid = goes_xy_to_latlon(xx, yy, proj)
    if not (np.all(np.isfinite(lat_grid)) and np.all(np.isfinite(lon_grid))):
        raise TruthIngestError("off_disk_crop", "Cropped GOES-19 slice contains off-disk pixels with non-finite lat/lon.")

    # Strict DQF & fill-value masking -> NaN (never 0!).
    fill_val = spec["fill_value"] if scene.fill_value is None else scene.fill_value
    invalid_val = ~np.isfinite(data_sub)
    if fill_val is not None and math.isfinite(float(fill_val)):
        invalid_val = invalid_val | (data_sub == float(fill_val))
    bad_dqf = dqf_sub != 0
    if scene.dqf_fill_value is not None:
        bad_dqf = bad_dqf | (dqf_sub == scene.dqf_fill_value)

    masked_data = data_sub.astype(np.float32, copy=True)
    masked_data[invalid_val | bad_dqf] = np.nan

    # Solar zenith & daytime-only handling for CODF.
    scan_start_dt = _parse_utc(scene.scan_start_utc, "scan_start_utc")
    scan_end_dt = _parse_utc(scene.scan_end_utc, "scan_end_utc")
    mid_dt = scan_start_dt + (scan_end_dt - scan_start_dt) / 2
    if scene.sza_deg is not None:
        sza_full = np.asarray(scene.sza_deg, dtype=np.float64)
        if sza_full.shape != data.shape:
            raise TruthIngestError("invalid_scene", f"sza_deg shape {sza_full.shape} does not match data shape {data.shape}.")
        sza_sub = sza_full[r0:r1, c0:c1]
    else:
        sza_sub = compute_solar_zenith_angle_deg(lat_grid, lon_grid, mid_dt)

    daytime_mask = np.isfinite(sza_sub) & (sza_sub <= CODF_MAX_SZA_DEG)
    daytime_pixel_count = int(np.sum(daytime_mask))
    nighttime_pixel_count = int(sza_sub.size - daytime_pixel_count)
    nighttime_masked_count = 0
    if spec["daytime_only"]:
        nighttime_masked_count = int(np.sum(~daytime_mask))
        masked_data[~daytime_mask] = np.nan

    vza_grid = compute_view_zenith_angle_deg(lat_grid, lon_grid, proj)
    dqf_dtype_name = spec["dqf_dtype"]
    dqf_np_dtype = np.uint16 if dqf_dtype_name == "uint16" else np.uint8
    dqf_info = np.iinfo(dqf_np_dtype)
    dqf_out = np.clip(dqf_sub, dqf_info.min, dqf_info.max).astype(dqf_np_dtype)

    total_pixels = int(masked_data.size)
    dqf_good_pixels = int(np.sum(~bad_dqf))
    valid_pixels = int(np.sum(np.isfinite(masked_data)))
    masked_pixels = total_pixels - valid_pixels

    # Build privacy-safe extra_meta (zero forbidden coordinate keys!).
    extra_meta: dict[str, Any] = {
        "satellite": GOES19_SATELLITE_NAME,
        "platform_id": GOES19_PLATFORM_ID,
        "product": scene.product,
        "scene_id": scene.scene_id,
        "scan_start_utc": _format_utc(scan_start_dt),
        "scan_end_utc": _format_utc(scan_end_dt),
        "created_utc": _format_utc(_parse_utc(scene.created_utc, "created_utc")),
        "source_key": scene.source_key,
        "crop_row_bounds": [r0, r1],
        "crop_col_bounds": [c0, c1],
        "total_pixels": total_pixels,
        "dqf_good_pixels": dqf_good_pixels,
        "dqf_masked_pixels": int(np.sum(bad_dqf)),
        "valid_pixels": valid_pixels,
        "masked_pixels": masked_pixels,
        "mask_policy": "strict_dqf_zero_and_sza_le_82" if spec["daytime_only"] else "strict_dqf_zero",
        "daytime_only_product": bool(spec["daytime_only"]),
        "sza_max_deg": spec["sza_max_deg"],
        "sza_min_deg": round(float(np.nanmin(sza_sub)), 3),
        "sza_max_obs_deg": round(float(np.nanmax(sza_sub)), 3),
        "daytime_pixel_count": daytime_pixel_count,
        "nighttime_pixel_count": nighttime_pixel_count,
        "nighttime_masked_count": nighttime_masked_count,
        "is_daytime_scene": daytime_pixel_count > 0,
        "is_nighttime_only_scene": daytime_pixel_count == 0,
        "view_zenith_min_deg": round(float(np.nanmin(vza_grid)), 2),
        "view_zenith_max_deg": round(float(np.nanmax(vza_grid)), 2),
        "parallax_warning": True,
        "parallax_note": (
            "Oblique GOES-19 viewing angle over Newfoundland (46.5-51.7N) introduces "
            "cloud-top parallax displacement toward the north-northeast (~1-2 km per km cloud height)."
        ),
        "nighttime_retrieval_note": spec["nighttime_note"],
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }

    if scene.product == "ABI-L2-ACMF":
        valid_acm = masked_data[np.isfinite(masked_data)]
        extra_meta["acm_category_counts"] = {
            "clear": int(np.sum(valid_acm == 0)),
            "probably_clear": int(np.sum(valid_acm == 1)),
            "probably_cloudy": int(np.sum(valid_acm == 2)),
            "cloudy": int(np.sum(valid_acm == 3)),
        }
        extra_meta["acm_flag_meanings"] = {str(k): v for k, v in spec["flag_meanings"].items()}

    _check_no_private_coords(extra_meta, "goes_extra_meta.")

    grid_meta: dict[str, Any] = {
        "crs": "EPSG:4326",
        "projection": "geos",
        "bbox": dict(bb),
        "lat_grid": np.round(lat_grid, 5).tolist(),
        "lon_grid": np.round(lon_grid, 5).tolist(),
        "x_axis_rad": x_sub.tolist(),
        "y_axis_rad": y_sub.tolist(),
        "perspective_point_height_m": proj["perspective_point_height"],
        "longitude_of_projection_origin_deg": proj["longitude_of_projection_origin"],
        "sweep_angle_axis": proj["sweep_angle_axis"],
    }

    return {
        "product": scene.product,
        "archive_field": spec["archive_field"],
        "dqf_field": spec["dqf_field"],
        "dqf_dtype": dqf_dtype_name,
        "dqf_nodata": spec["dqf_nodata"],
        "units": scene.units or spec["units"],
        "data": masked_data,
        "dqf": dqf_out,
        "grid_meta": grid_meta,
        "extra_meta": extra_meta,
        "scan_start_utc": extra_meta["scan_start_utc"],
        "scan_end_utc": extra_meta["scan_end_utc"],
        "created_utc": extra_meta["created_utc"],
    }


def _write_goes19_cropped(
    archive: NLArchive,
    cropped: Mapping[str, Any],
    *,
    received_utc: str,
) -> dict[str, Any]:
    """Append an already-cropped GOES-19 ABI scene (data + DQF) into ``NLArchive``."""
    recv_dt = _parse_utc(received_utc, "received_utc")
    run_dt = _parse_utc(cropped["scan_start_utc"], "scan_start_utc")
    created_dt = _parse_utc(cropped["created_utc"], "created_utc")
    if created_dt < run_dt:
        release_dt = _parse_utc(cropped["scan_end_utc"], "scan_end_utc")
    else:
        release_dt = created_dt
    if release_dt > recv_dt:
        raise TruthIngestError(
            "clock_conflict",
            f"GOES-19 release_utc ({_format_utc(release_dt)}) cannot be later than "
            f"received_utc ({_format_utc(recv_dt)}).",
        )

    revision = f"c{created_dt.strftime('%Y%m%dT%H%M%SZ')}"
    data_res = archive.put_grid_slice(
        source=GOES19_SOURCE_ID,
        field=cropped["archive_field"],
        array=cropped["data"],
        run_utc=_format_utc(run_dt),
        release_utc=_format_utc(release_dt),
        received_utc=_format_utc(recv_dt),
        valid_utc=_format_utc(run_dt),
        expires_utc=None,
        revision=revision,
        snapshot_role="latest_valid",
        evidence_kind="provider",
        tier="historical_archive",
        grid_id=GOES19_GRID_ID,
        units=cropped["units"],
        provider_attribution=GOES19_ATTRIBUTION,
        licence=GOES19_LICENCE,
        grid_meta=cropped["grid_meta"],
        extra_meta=cropped["extra_meta"],
        dtype="float32",
    )

    dqf_meta = {
        "satellite": GOES19_SATELLITE_NAME,
        "platform_id": GOES19_PLATFORM_ID,
        "product": cropped["product"],
        "companion_field": cropped["archive_field"],
        "scan_start_utc": cropped["scan_start_utc"],
        "scan_end_utc": cropped["scan_end_utc"],
        "created_utc": cropped["created_utc"],
        "dqf_nodata": cropped["dqf_nodata"],
        "daytime_only_product": cropped["extra_meta"]["daytime_only_product"],
    }
    dqf_res = archive.put_grid_slice(
        source=GOES19_SOURCE_ID,
        field=cropped["dqf_field"],
        array=cropped["dqf"],
        run_utc=_format_utc(run_dt),
        release_utc=_format_utc(release_dt),
        received_utc=_format_utc(recv_dt),
        valid_utc=_format_utc(run_dt),
        expires_utc=None,
        revision=revision,
        snapshot_role="latest_valid",
        evidence_kind="provider",
        tier="historical_archive",
        grid_id=GOES19_GRID_ID,
        units="dqf_flag",
        provider_attribution=GOES19_ATTRIBUTION,
        licence=GOES19_LICENCE,
        grid_meta=cropped["grid_meta"],
        extra_meta=dqf_meta,
        dtype=cropped["dqf_dtype"],
        nodata=cropped["dqf_nodata"],
    )

    return {
        "product": cropped["product"],
        "field": cropped["archive_field"],
        "dqf_field": cropped["dqf_field"],
        "valid_utc": _format_utc(run_dt),
        "revision": revision,
        "data_slice_id": data_res["slice_id"],
        "dqf_slice_id": dqf_res["slice_id"],
        "deduplicated": bool(data_res["deduplicated"] and dqf_res["deduplicated"]),
        "blob_bytes": int(data_res["blob_bytes"]) + int(dqf_res["blob_bytes"]),
        "valid_pixels": cropped["extra_meta"]["valid_pixels"],
        "masked_pixels": cropped["extra_meta"]["masked_pixels"],
        "is_nighttime_only_scene": cropped["extra_meta"]["is_nighttime_only_scene"],
        "nighttime_masked_count": cropped["extra_meta"]["nighttime_masked_count"],
    }


def ingest_goes19_scene(
    archive: NLArchive,
    scene: GoesScene,
    *,
    received_utc: str,
    bbox: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Crop, mask, and append a decoded GOES-19 ABI scene (data + DQF) into ``NLArchive``."""
    cropped = crop_goes_scene(scene, bbox=bbox)
    return _write_goes19_cropped(archive, cropped, received_utc=received_utc)


def _fetch_and_crop_goes19_hour(
    *,
    product: str,
    hour_dt: datetime,
    bbox: Mapping[str, float] | None,
    fetcher: Fetcher,
    decoder: GoesDecoder,
) -> dict[str, Any]:
    """Pure-memory GOES-19 fetch + decode + NL crop (safe for worker threads)."""
    keys: list[str] = []
    token: str | None = None
    for _ in range(DEFAULT_MAX_PAGES):
        list_url = build_goes19_list_url(product, hour_dt, continuation_token=token)
        xml_bytes = fetcher(list_url)
        page_keys, token = parse_s3_list_bucket_xml(xml_bytes)
        keys.extend(page_keys)
        if not token:
            break
    key_info = select_hourly_goes19_key(keys, product, hour_dt)
    obj_url = build_goes19_object_url(key_info.key)
    raw_nc = fetcher(obj_url)
    scene = decoder(raw_nc, product, key_info)
    if scene.source_key is None:
        scene = GoesScene(
            product=scene.product,
            data=scene.data,
            dqf=scene.dqf,
            x=scene.x,
            y=scene.y,
            projection=scene.projection,
            scan_start_utc=scene.scan_start_utc,
            scan_end_utc=scene.scan_end_utc,
            created_utc=scene.created_utc,
            platform_id=scene.platform_id,
            scene_id=scene.scene_id,
            fill_value=scene.fill_value,
            dqf_fill_value=scene.dqf_fill_value,
            sza_deg=scene.sza_deg,
            units=scene.units,
            source_key=key_info.key,
            extra_attrs=scene.extra_attrs,
        )
    return crop_goes_scene(scene, bbox=bbox)


def _fetch_and_ingest_goes19_hour(
    archive: NLArchive,
    *,
    product: str,
    hour_dt: datetime,
    received_utc: str,
    bbox: Mapping[str, float] | None,
    fetcher: Fetcher,
    decoder: GoesDecoder,
) -> dict[str, Any]:
    cropped = _fetch_and_crop_goes19_hour(
        product=product,
        hour_dt=hour_dt,
        bbox=bbox,
        fetcher=fetcher,
        decoder=decoder,
    )
    return _write_goes19_cropped(archive, cropped, received_utc=received_utc)


# ---------------------------------------------------------------------------
# ECCC Hourly Climate API & NOAA GHCNh station normalization + ingestion
# ---------------------------------------------------------------------------


def build_eccc_stations_url(bbox: Mapping[str, float] | None = None, *, limit: int = 500) -> str:
    """Build the ECCC GeoMet OGC API-Features station discovery URL."""
    bb = _normalize_bbox(bbox)
    params = {
        "bbox": f"{bb['lon_min']},{bb['lat_min']},{bb['lon_max']},{bb['lat_max']}",
        "limit": str(int(limit)),
        "f": "json",
    }
    return f"{ECCC_STATIONS_URL}?{urlencode(params)}"


def build_eccc_hourly_url(
    climate_identifier: str,
    start_utc: str,
    end_utc: str,
    *,
    limit: int = 1000,
    offset: int = 0,
) -> str:
    """Build the ECCC GeoMet climate-hourly URL for a station and UTC interval."""
    cid = str(climate_identifier).strip()
    if not cid or not _STATION_ID_RE.fullmatch(cid):
        raise TruthIngestError("invalid_station_id", f"Invalid ECCC CLIMATE_IDENTIFIER: {climate_identifier!r}")
    s_utc = _format_utc(_parse_utc(start_utc, "start_utc"))
    e_utc = _format_utc(_parse_utc(end_utc, "end_utc"))
    params = {
        "CLIMATE_IDENTIFIER": cid,
        "datetime": f"{s_utc}/{e_utc}",
        "limit": str(int(limit)),
        "offset": str(int(offset)),
        "f": "json",
    }
    return f"{ECCC_HOURLY_URL}?{urlencode(params)}"


def build_ghcnh_psv_url(year: int, ghcnh_station_id: str) -> str:
    """Build the anonymous NOAA GHCNh by-year PSV URL on ``s3://noaa-ghcn-pds/``."""
    sid = str(ghcnh_station_id).strip()
    if not sid or not _STATION_ID_RE.fullmatch(sid):
        raise TruthIngestError("invalid_station_id", f"Invalid GHCNh station ID: {ghcnh_station_id!r}")
    return f"{GHCNH_S3_HTTPS_BASE}/by-year/{int(year):04d}/psv/GHCNh_{sid}_{int(year):04d}.psv"


def _find_next_geojson_link(doc: Mapping[str, Any]) -> str | None:
    links = doc.get("links")
    if not isinstance(links, list):
        return None
    for link in links:
        if isinstance(link, Mapping) and str(link.get("rel", "")).lower() == "next":
            href = link.get("href")
            if isinstance(href, str) and href.startswith("https://"):
                return href
    return None


def discover_eccc_stations(
    bbox: Mapping[str, float] | None = None,
    *,
    fetcher: Fetcher | None = None,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> list[dict[str, Any]]:
    """Discover ECCC climate stations across ``NL_ISLAND_BBOX`` (privacy-safe records)."""
    fetch = fetcher or _default_http_fetcher
    url: str | None = build_eccc_stations_url(bbox=bbox)
    stations: list[dict[str, Any]] = []
    seen_cids: set[str] = set()

    for _ in range(max_pages):
        if url is None:
            break
        raw = fetch(url)
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TruthIngestError("invalid_eccc_response", f"Invalid ECCC station JSON: {exc}") from exc
        if not isinstance(doc, Mapping) or doc.get("type") != "FeatureCollection":
            raise TruthIngestError("invalid_eccc_response", "ECCC stations response must be a GeoJSON FeatureCollection.")
        features = doc.get("features") or []
        for feat in features:
            if not isinstance(feat, Mapping):
                continue
            props = feat.get("properties")
            if not isinstance(props, Mapping):
                continue
            cid = str(props.get("CLIMATE_IDENTIFIER") or "").strip()
            if not cid or cid in seen_cids:
                continue
            seen_cids.add(cid)
            tc_raw = str(props.get("TC_ID") or "").strip().upper()
            icao = _TC_TO_ICAO.get(tc_raw)
            if icao is None and tc_raw in NL_STATION_IDS:
                icao = tc_raw
            elev_m = _parse_optional_float(props.get("ELEVATION"))
            entry: dict[str, Any] = {
                "climate_identifier": cid,
                "station_id": icao or cid,
                "tc_id": tc_raw or None,
                "name": str(props.get("STATION_NAME") or "").strip() or None,
                "province": str(props.get("PROV_STATE_TERR_CODE") or "").strip() or None,
                "elevation_m": elev_m,
                "first_date": str(props.get("FIRST_DATE") or "").strip() or None,
                "last_date": str(props.get("LAST_DATE") or "").strip() or None,
                "is_priority_nl": icao in NL_STATION_IDS,
                "source": ECCC_SOURCE_ID,
                "provider_attribution": ECCC_ATTRIBUTION,
                "licence": ECCC_LICENCE,
            }
            _check_no_private_coords(entry, "eccc_station.")
            stations.append(entry)
        url = _find_next_geojson_link(doc)

    stations.sort(key=lambda s: (0 if s["is_priority_nl"] else 1, s["station_id"], s["climate_identifier"]))
    return stations


def _eccc_flagged_number(
    props: Mapping[str, Any],
    value_key: str,
    flag_key: str,
    *,
    field_name: str,
    quality_flags: dict[str, str],
    missing_fields: list[str],
    censoring_flags: dict[str, str],
) -> float | None:
    raw_val = props.get(value_key)
    raw_flag = props.get(flag_key)
    flag_str = str(raw_flag).strip().upper() if raw_flag is not None else ""
    if flag_str:
        quality_flags[field_name] = flag_str
    if isinstance(raw_val, str) and raw_val.strip().startswith(("<", ">")):
        censoring_flags[field_name] = f"censored_{raw_val.strip()[0]}"
    elif flag_str in _ECCC_ESTIMATED_OR_CENSORED_FLAGS:
        censoring_flags[field_name] = f"flag_{flag_str}"
    if flag_str == "M":
        missing_fields.append(field_name)
        return None
    val = _parse_optional_float(raw_val)
    if val is None:
        missing_fields.append(field_name)
    return val


def normalize_eccc_hourly_feature(
    feature: Mapping[str, Any],
    *,
    received_utc: str,
    station_id_override: str | None = None,
) -> dict[str, Any]:
    """Normalize a single ECCC GeoMet ``climate-hourly`` GeoJSON feature.

    Never coerces missing visibility, cloud/sky, temperature, or wind values to ``0``
    or clear. Preserves raw flags, missingness, and censoring explicitly.
    """
    props = feature.get("properties")
    if not isinstance(props, Mapping):
        raise TruthIngestError("invalid_eccc_feature", "Feature is missing 'properties' mapping.")
    cid = str(props.get("CLIMATE_IDENTIFIER") or "").strip()
    if not cid or not _STATION_ID_RE.fullmatch(cid):
        raise TruthIngestError("invalid_eccc_feature", "Feature is missing valid 'CLIMATE_IDENTIFIER'.")

    raw_date = props.get("UTC_DATE") or props.get("LOCAL_DATE")
    valid_utc = _parse_optional_timestamp_utc(raw_date)
    if valid_utc is None:
        raise TruthIngestError("invalid_eccc_feature", f"Feature has invalid UTC_DATE: {raw_date!r}")

    recv_utc = _format_utc(_parse_utc(received_utc, "received_utc"))
    station_id = station_id_override or cid
    for icao, info in KNOWN_NL_STATION_DIRECTORY.items():
        if station_id_override is None and (
            info.get("climate_identifier") == cid
            or cid in (info.get("alternate_climate_identifiers") or [])
        ):
            station_id = icao
            break

    quality_flags: dict[str, str] = {}
    missing_fields: list[str] = []
    censoring_flags: dict[str, str] = {}

    temp_c = _eccc_flagged_number(
        props, "TEMP", "TEMP_FLAG", field_name="temperature_c",
        quality_flags=quality_flags, missing_fields=missing_fields, censoring_flags=censoring_flags,
    )
    dew_c = _eccc_flagged_number(
        props, "DEW_POINT_TEMP", "DEW_POINT_TEMP_FLAG", field_name="dew_point_c",
        quality_flags=quality_flags, missing_fields=missing_fields, censoring_flags=censoring_flags,
    )
    rh_pct = _eccc_flagged_number(
        props, "RELATIVE_HUMIDITY", "RELATIVE_HUMIDITY_FLAG", field_name="relative_humidity_pct",
        quality_flags=quality_flags, missing_fields=missing_fields, censoring_flags=censoring_flags,
    )
    wind_kmh = _eccc_flagged_number(
        props, "WIND_SPEED", "WIND_SPEED_FLAG", field_name="wind_speed_kmh",
        quality_flags=quality_flags, missing_fields=missing_fields, censoring_flags=censoring_flags,
    )
    wind_dir_deg = _eccc_flagged_number(
        props, "WIND_DIRECTION", "WIND_DIRECTION_FLAG", field_name="wind_direction_deg",
        quality_flags=quality_flags, missing_fields=missing_fields, censoring_flags=censoring_flags,
    )
    # ECCC reports wind direction in tens of degrees in some feeds; only preserve as reported with units note.
    visibility_km = _eccc_flagged_number(
        props, "VISIBILITY", "VISIBILITY_FLAG", field_name="visibility_km",
        quality_flags=quality_flags, missing_fields=missing_fields, censoring_flags=censoring_flags,
    )
    ceiling_m = _eccc_flagged_number(
        props, "CEILING", "CEILING_FLAG", field_name="ceiling_m",
        quality_flags=quality_flags, missing_fields=missing_fields, censoring_flags=censoring_flags,
    )
    pressure_kpa = _eccc_flagged_number(
        props, "STATION_PRESSURE", "STATION_PRESSURE_FLAG", field_name="station_pressure_kpa",
        quality_flags=quality_flags, missing_fields=missing_fields, censoring_flags=censoring_flags,
    )

    weather_raw = props.get("WEATHER")
    weather_text = str(weather_raw).strip() if weather_raw is not None else ""
    if not weather_text or weather_text.upper() in _ECCC_MISSING_FLAGS:
        weather_norm: str | None = None
        missing_fields.append("weather_text")
    else:
        weather_norm = weather_text

    # ECCC climate-hourly does not provide numeric oktas; never invent clear/0 from WEATHER text!
    cloud_category: str | None = None
    cloud_oktas: int | None = None
    if weather_norm is not None:
        upper_wx = weather_norm.upper()
        if "MOSTLY CLOUDY" in upper_wx:
            cloud_category = "mostly_cloudy"
        elif "MAINLY CLEAR" in upper_wx:
            cloud_category = "mainly_clear"
        elif "PARTLY CLOUDY" in upper_wx:
            cloud_category = "partly_cloudy"
        elif "CLOUDY" in upper_wx:
            cloud_category = "cloudy"
        elif "CLEAR" in upper_wx:
            cloud_category = "clear"
        elif "FOG" in upper_wx:
            cloud_category = "fog_obscured"
    if cloud_category is None:
        missing_fields.append("cloud_category")
    missing_fields.append("cloud_oktas")

    record: dict[str, Any] = {
        "schema_version": INGEST_SCHEMA_VERSION,
        "source": ECCC_SOURCE_ID,
        "station_id": station_id,
        "climate_identifier": cid,
        "valid_utc": valid_utc,
        "valid_local": to_st_johns_display(valid_utc),
        "received_utc": recv_utc,
        "release_utc_source": "observation_hour_proxy",
        "temperature_c": temp_c,
        "dew_point_c": dew_c,
        "relative_humidity_pct": rh_pct,
        "wind_speed_kmh": wind_kmh,
        "wind_direction_deg": wind_dir_deg,
        "station_pressure_kpa": pressure_kpa,
        "visibility_km": visibility_km,
        "ceiling_m": ceiling_m,
        "cloud_category": cloud_category,
        "cloud_oktas": cloud_oktas,
        "weather_text": weather_norm,
        "quality_flags": quality_flags,
        "censoring_flags": censoring_flags,
        "missing_fields": sorted(set(missing_fields)),
        "is_missing_cloud_or_sky": cloud_category is None,
        "is_visibility_missing": visibility_km is None,
        "is_visibility_censored": "visibility_km" in censoring_flags,
        "evidence_kind": "provider",
        "provider_attribution": ECCC_ATTRIBUTION,
        "licence": ECCC_LICENCE,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }
    _check_no_private_coords(record, "eccc_obs.")
    return record


def _normalize_ghcnh_sky_cover(raw_sky: Any) -> tuple[str | None, str | None, int | None]:
    """Parse GHCNh ``sky_cover_1`` (e.g. ``CLR:00``, ``FEW:02``, ``OVC:08``) faithfully."""
    if raw_sky is None:
        return None, None, None
    text = str(raw_sky).strip().upper()
    if not text or text in _ECCC_MISSING_FLAGS or text in ("--", "99"):
        return None, None, None
    code_part = text.split(":", 1)[0].strip()
    oktas_part: int | None = None
    if ":" in text:
        tail = text.split(":", 1)[1].strip()
        if tail.isdigit():
            val = int(tail)
            if 0 <= val <= 8:
                oktas_part = val
    mapped = _SKY_COVER_MAP.get(code_part)
    if mapped is None:
        return text, None, oktas_part
    cat, default_oktas = mapped
    return text, cat, (oktas_part if oktas_part is not None else default_oktas)


def _ghcnh_number_with_qc(
    row: Mapping[str, str],
    val_keys: Sequence[str],
    qc_keys: Sequence[str],
    *,
    field_name: str,
    quality_flags: dict[str, str],
    missing_fields: list[str],
    censoring_flags: dict[str, str],
) -> float | None:
    raw_val: str | None = None
    for k in val_keys:
        if k in row:
            raw_val = row[k]
            break
    raw_qc: str | None = None
    for k in qc_keys:
        if k in row:
            raw_qc = row[k]
            break
    qc_str = str(raw_qc).strip().upper() if raw_qc is not None else ""
    if qc_str:
        quality_flags[field_name] = qc_str
    if isinstance(raw_val, str) and raw_val.strip().startswith(("<", ">")):
        censoring_flags[field_name] = f"censored_{raw_val.strip()[0]}"
    if qc_str in _GHCNH_BAD_QC:
        missing_fields.append(field_name)
        return None
    val = _parse_optional_float(raw_val)
    if val is None:
        missing_fields.append(field_name)
    return val


def parse_ghcnh_delimited(
    text: str,
    *,
    station_id: str,
    received_utc: str,
    delimiter: str = "|",
    start_utc: str | None = None,
    end_utc: str | None = None,
) -> list[dict[str, Any]]:
    """Parse NOAA GHCNh PSV (``delimiter="|"``) or CSV (``delimiter=","``) hourly records."""
    if not text.strip():
        return []
    recv_utc = _format_utc(_parse_utc(received_utc, "received_utc"))
    start_dt = _parse_utc(start_utc, "start_utc") if start_utc is not None else None
    end_dt = _parse_utc(end_utc, "end_utc") if end_utc is not None else None

    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    records: list[dict[str, Any]] = []
    for raw_row in reader:
        row = {str(k).strip(): ("" if v is None else str(v).strip()) for k, v in raw_row.items() if k is not None}
        raw_date = row.get("DATE") or row.get("valid_utc") or row.get("DATE_TIME")
        valid_utc = _parse_optional_timestamp_utc(raw_date)
        if valid_utc is None:
            continue
        v_dt = _parse_utc(valid_utc, "valid_utc")
        if start_dt is not None and v_dt < start_dt:
            continue
        if end_dt is not None and v_dt > end_dt:
            continue

        quality_flags: dict[str, str] = {}
        missing_fields: list[str] = []
        censoring_flags: dict[str, str] = {}

        temp_c = _ghcnh_number_with_qc(
            row, ("temperature", "TEMP"), ("temperature_Quality_Code", "TEMP_QC"),
            field_name="temperature_c", quality_flags=quality_flags,
            missing_fields=missing_fields, censoring_flags=censoring_flags,
        )
        dew_c = _ghcnh_number_with_qc(
            row, ("dew_point_temperature", "DEW_POINT"), ("dew_point_temperature_Quality_Code", "DEW_POINT_QC"),
            field_name="dew_point_c", quality_flags=quality_flags,
            missing_fields=missing_fields, censoring_flags=censoring_flags,
        )
        rh_pct = _ghcnh_number_with_qc(
            row, ("relative_humidity", "RH"), ("relative_humidity_Quality_Code", "RH_QC"),
            field_name="relative_humidity_pct", quality_flags=quality_flags,
            missing_fields=missing_fields, censoring_flags=censoring_flags,
        )
        wind_ms = _ghcnh_number_with_qc(
            row, ("wind_speed", "WSPD"), ("wind_speed_Quality_Code", "WSPD_QC"),
            field_name="wind_speed_ms", quality_flags=quality_flags,
            missing_fields=missing_fields, censoring_flags=censoring_flags,
        )
        wind_kmh = round(wind_ms * 3.6, 3) if wind_ms is not None else None
        wind_dir_deg = _ghcnh_number_with_qc(
            row, ("wind_direction", "WDIR"), ("wind_direction_Quality_Code", "WDIR_QC"),
            field_name="wind_direction_deg", quality_flags=quality_flags,
            missing_fields=missing_fields, censoring_flags=censoring_flags,
        )
        vis_km = _ghcnh_number_with_qc(
            row, ("visibility", "VISIBILITY"), ("visibility_Quality_Code", "VISIBILITY_QC"),
            field_name="visibility_km", quality_flags=quality_flags,
            missing_fields=missing_fields, censoring_flags=censoring_flags,
        )
        ceiling_m = _ghcnh_number_with_qc(
            row, ("sky_cover_baseht_1", "CEILING"), ("sky_cover_baseht_1_Quality_Code", "CEILING_QC"),
            field_name="ceiling_m", quality_flags=quality_flags,
            missing_fields=missing_fields, censoring_flags=censoring_flags,
        )

        sky_qc = (row.get("sky_cover_1_Quality_Code") or row.get("SKY_COVER_QC") or "").strip().upper()
        if sky_qc:
            quality_flags["sky_cover"] = sky_qc
        raw_sky_field = row.get("sky_cover_1") or row.get("SKY_COVER")
        if sky_qc in _GHCNH_BAD_QC:
            raw_sky_code, cloud_cat, cloud_oktas = (raw_sky_field or None), None, None
            missing_fields.extend(["cloud_category", "cloud_oktas"])
        else:
            raw_sky_code, cloud_cat, cloud_oktas = _normalize_ghcnh_sky_cover(raw_sky_field)
            if cloud_cat is None:
                missing_fields.append("cloud_category")
            if cloud_oktas is None:
                missing_fields.append("cloud_oktas")

        wx_raw = (row.get("pres_wx_MW1") or row.get("present_wx_observation") or row.get("WEATHER") or "").strip()
        wx_norm = wx_raw if wx_raw and wx_raw.upper() not in _ECCC_MISSING_FLAGS else None
        if wx_norm is None:
            missing_fields.append("weather_text")

        record: dict[str, Any] = {
            "schema_version": INGEST_SCHEMA_VERSION,
            "source": GHCNH_SOURCE_ID,
            "station_id": station_id,
            "ghcnh_station_id": row.get("STATION") or station_id,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "received_utc": recv_utc,
            "release_utc_source": "observation_hour_proxy",
            "temperature_c": temp_c,
            "dew_point_c": dew_c,
            "relative_humidity_pct": rh_pct,
            "wind_speed_kmh": wind_kmh,
            "wind_direction_deg": wind_dir_deg,
            "visibility_km": vis_km,
            "ceiling_m": ceiling_m,
            "raw_sky_cover": raw_sky_code,
            "cloud_category": cloud_cat,
            "cloud_oktas": cloud_oktas,
            "weather_text": wx_norm,
            "quality_flags": quality_flags,
            "censoring_flags": censoring_flags,
            "missing_fields": sorted(set(missing_fields)),
            "is_missing_cloud_or_sky": cloud_cat is None,
            "is_visibility_missing": vis_km is None,
            "is_visibility_censored": "visibility_km" in censoring_flags,
            "evidence_kind": "provider",
            "provider_attribution": GHCNH_ATTRIBUTION,
            "licence": GHCNH_LICENCE,
            "display_timezone": DISPLAY_TIMEZONE,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }
        _check_no_private_coords(record, "ghcnh_obs.")
        records.append(record)
    return records


def parse_ghcnh_psv(
    text: str,
    *,
    station_id: str,
    received_utc: str,
    start_utc: str | None = None,
    end_utc: str | None = None,
) -> list[dict[str, Any]]:
    """Parse NOAA GHCNh pipe-separated values (PSV)."""
    return parse_ghcnh_delimited(
        text, station_id=station_id, received_utc=received_utc,
        delimiter="|", start_utc=start_utc, end_utc=end_utc,
    )


def parse_ghcnh_csv(
    text: str,
    *,
    station_id: str,
    received_utc: str,
    start_utc: str | None = None,
    end_utc: str | None = None,
) -> list[dict[str, Any]]:
    """Parse NOAA GHCNh comma-separated values (CSV)."""
    return parse_ghcnh_delimited(
        text, station_id=station_id, received_utc=received_utc,
        delimiter=",", start_utc=start_utc, end_utc=end_utc,
    )


# Archived versions per ``(source, station_id)``, then ``valid_utc``, as
# ``(received_utc, revision, raw_sha256)``.
StationVersions = dict[tuple[str, str], dict[str, list[tuple[str, str, str]]]]


def _station_versions_by_hour(
    archive: NLArchive, versions: StationVersions, source: str, station_id: str
) -> dict[str, list[tuple[str, str, str]]]:
    """Return archived versions by hour, reading each station once per ``versions`` cache."""
    key = (source, station_id)
    if key not in versions:
        by_hour: dict[str, list[tuple[str, str, str]]] = {}
        for rec in archive.list_json_records(source, record_type=STATION_RECORD_TYPE, entity_id=station_id):
            by_hour.setdefault(rec.valid_utc, []).append((rec.received_utc, rec.revision, rec.raw_sha256))
        versions[key] = by_hour
    return versions[key]


def _store_station_record(
    archive: NLArchive, record: Mapping[str, Any], versions: StationVersions
) -> dict[str, Any]:
    """Append an observation unless it repeats what was already known at its receipt time.

    An identical re-fetch keeps the first archived ``received_utc`` (ADR 0001). A changed
    value, including a return to an older value, appends a new revision.
    """
    source = str(record["source"])
    station_id = str(record["station_id"])
    valid_utc = str(record["valid_utc"])
    received_utc = str(record["received_utc"])
    received_dt = _parse_utc(received_utc, "received_utc")
    hour = _station_versions_by_hour(archive, versions, source, station_id).setdefault(valid_utc, [])

    def _is_identical(version: tuple[str, str, str]) -> bool:
        # The payload includes received_utc, so rebuild it with the archived receipt time.
        return _compact_sha256({**record, "received_utc": version[0]}) == version[2]

    # Compare with the versions known at this receipt, and with the next later receipt in
    # case fetches arrive out of order. One receipt can hold several versions of an hour.
    receipts = {v[0]: _parse_utc(v[0], "received_utc") for v in hour}
    before = max((dt for dt in receipts.values() if dt <= received_dt), default=None)
    after = min((dt for dt in receipts.values() if dt > received_dt), default=None)
    if any(receipts[v[0]] in (before, after) and _is_identical(v) for v in hour):
        return {"deduplicated": True, "blob_bytes": 0}

    core_payload = {k: v for k, v in record.items() if k != "received_utc"}
    digest = _compact_sha256(core_payload)[:12]
    revision = f"p{digest}"
    clash = next((v[1] for v in hour if v[1].endswith(digest) and not _is_identical(v)), None)
    if clash is not None:
        # Same version key with different content: let the archive raise its immutable conflict.
        revision = clash
    elif hour:
        # The archive serves the highest revision string for an hour. Bare "p<digest>" values
        # have no time order, so later receipts sort after them ("r") and earlier ones before ("e").
        first_kind = [receipts[v[0]] for v in hour if v[1].startswith("p")]
        prefix = "e" if first_kind and received_dt < max(first_kind) else "r"
        revision = f"{prefix}{received_dt.strftime('%Y%m%dT%H%M%S%fZ')}-{digest}"

    result = archive.put_json_record(
        source=source,
        record_type=STATION_RECORD_TYPE,
        entity_id=station_id,
        payload=dict(record),
        run_utc=valid_utc,
        release_utc=valid_utc,
        received_utc=received_utc,
        valid_utc=valid_utc,
        expires_utc=None,
        revision=revision,
        snapshot_role="latest_valid",
        evidence_kind="provider",
        tier="historical_archive",
        provider_attribution=str(record["provider_attribution"]),
        licence=str(record["licence"]),
        units="mixed_si_obs",
    )
    hour.append((received_utc, revision, str(result["raw_sha256"])))
    return result


def ingest_eccc_geojson_bytes(
    archive: NLArchive,
    geojson_bytes: bytes,
    *,
    received_utc: str,
    station_id_override: str | None = None,
    start_utc: str | None = None,
    end_utc: str | None = None,
) -> dict[str, Any]:
    """Normalize and append all features in an ECCC GeoMet hourly FeatureCollection."""
    try:
        doc = json.loads(geojson_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TruthIngestError("invalid_eccc_response", f"Invalid ECCC GeoJSON payload: {exc}") from exc
    if not isinstance(doc, Mapping) or doc.get("type") != "FeatureCollection":
        raise TruthIngestError("invalid_eccc_response", "ECCC hourly payload must be a GeoJSON FeatureCollection.")

    start_dt = _parse_utc(start_utc, "start_utc") if start_utc is not None else None
    end_dt = _parse_utc(end_utc, "end_utc") if end_utc is not None else None

    written = 0
    deduped = 0
    total_bytes = 0
    last_valid: str | None = None
    versions: StationVersions = {}
    for feat in doc.get("features") or []:
        if not isinstance(feat, Mapping):
            continue
        rec = normalize_eccc_hourly_feature(
            feat, received_utc=received_utc, station_id_override=station_id_override
        )
        v_dt = _parse_utc(rec["valid_utc"], "valid_utc")
        if start_dt is not None and v_dt < start_dt:
            continue
        if end_dt is not None and v_dt > end_dt:
            continue
        res = _store_station_record(archive, rec, versions)
        if res["deduplicated"]:
            deduped += 1
        else:
            written += 1
            total_bytes += int(res["blob_bytes"])
        if last_valid is None or v_dt > _parse_utc(last_valid, "last_valid"):
            last_valid = rec["valid_utc"]

    return {
        "written": written,
        "deduplicated": deduped,
        "bytes_ingested": total_bytes,
        "last_valid_utc": last_valid,
        "next_url": _find_next_geojson_link(doc),
    }


def ingest_ghcnh_text(
    archive: NLArchive,
    text: str,
    *,
    station_id: str,
    received_utc: str,
    fmt: str = "psv",
    start_utc: str | None = None,
    end_utc: str | None = None,
) -> dict[str, Any]:
    """Parse and append NOAA GHCNh PSV or CSV hourly observations into ``NLArchive``."""
    if fmt == "psv":
        records = parse_ghcnh_psv(text, station_id=station_id, received_utc=received_utc, start_utc=start_utc, end_utc=end_utc)
    elif fmt == "csv":
        records = parse_ghcnh_csv(text, station_id=station_id, received_utc=received_utc, start_utc=start_utc, end_utc=end_utc)
    else:
        raise TruthIngestError("unsupported_format", f"Unsupported GHCNh format: {fmt!r} (expected 'psv' or 'csv').")

    written = 0
    deduped = 0
    total_bytes = 0
    last_valid: str | None = None
    versions: StationVersions = {}
    for rec in records:
        res = _store_station_record(archive, rec, versions)
        if res["deduplicated"]:
            deduped += 1
        else:
            written += 1
            total_bytes += int(res["blob_bytes"])
        if last_valid is None or _parse_utc(rec["valid_utc"], "v") > _parse_utc(last_valid, "last_valid"):
            last_valid = rec["valid_utc"]
    return {
        "written": written,
        "deduplicated": deduped,
        "bytes_ingested": total_bytes,
        "last_valid_utc": last_valid,
    }


# ---------------------------------------------------------------------------
# Resumable sync_once() hook for Wave 3 SyncManager
# ---------------------------------------------------------------------------


def _sync_goes19(
    archive: NLArchive,
    *,
    start_utc: str,
    end_utc: str,
    products: Sequence[str],
    bbox: Mapping[str, float] | None,
    received_utc: str,
    fetcher: Fetcher,
    decoder: GoesDecoder,
    max_hours: int | None,
    resume: bool,
    max_workers: int = DEFAULT_MAX_WORKERS,
    night_only: bool = False,
) -> dict[str, Any]:
    workers = _validate_max_workers(max_workers)
    hours = _iter_hours(start_utc, end_utc, max_hours=max_hours)
    cp = archive.get_sync_checkpoint(GOES19_SOURCE_ID) if resume else None
    completed_set: set[str] = set((cp.cursor.get("completed_keys") if cp else None) or [])
    existing_hours = (
        _existing_goes_hours(archive, products=products, start_utc=start_utc, end_utc=end_utc)
        if resume
        else set()
    )

    written = 0
    skipped = 0
    skipped_daytime_hours = 0
    deduped = 0
    bytes_ingested = 0
    errors: list[dict[str, str]] = []
    last_valid: str | None = cp.last_valid_utc if cp else None

    def _checkpoint(cp_status: str, written_delta: int, bytes_delta: int) -> None:
        archive.update_sync_checkpoint(
            GOES19_SOURCE_ID,
            last_valid_utc=last_valid,
            last_success_utc=received_utc if cp_status in ("ok", "partial") else None,
            cursor={"completed_keys": sorted(completed_set)},
            status=cp_status,
            error_code=errors[0]["code"] if errors else None,
            error_message=errors[0]["message"] if errors else None,
            records_ingested_delta=written_delta,
            bytes_ingested_delta=bytes_delta,
            updated_utc=received_utc,
        )

    pending_tasks: list[tuple[str, datetime, str]] = []
    for product in products:
        if product not in GOES19_PRODUCTS:
            errors.append({"product": product, "code": "unsupported_product", "message": f"Unsupported product: {product}"})
            continue
        archive_field = GOES_PRODUCT_SPEC[product]["archive_field"]
        for hour_dt in hours:
            hour_s = _format_utc(hour_dt)
            cursor_key = f"{product}|{hour_s}"
            if resume and (cursor_key in completed_set or (archive_field, hour_s) in existing_hours):
                skipped += 1
                continue
            if night_only and not is_nl_nighttime_hour(hour_dt):
                skipped_daytime_hours += 1
                continue
            pending_tasks.append((product, hour_dt, hour_s))

    batch_size = workers * 2
    for batch_start in range(0, len(pending_tasks), batch_size):
        batch = pending_tasks[batch_start:batch_start + batch_size]
        # Workers ONLY perform HTTP fetch + decode + NL crop in memory.
        batch_outcomes: list[tuple[str, str, dict[str, Any] | None, Exception | None]] = []
        if workers == 1 or len(batch) <= 1:
            for product, hour_dt, hour_s in batch:
                try:
                    cropped = _fetch_and_crop_goes19_hour(
                        product=product,
                        hour_dt=hour_dt,
                        bbox=bbox,
                        fetcher=fetcher,
                        decoder=decoder,
                    )
                    batch_outcomes.append((product, hour_s, cropped, None))
                except Exception as exc:
                    batch_outcomes.append((product, hour_s, None, exc))
        else:
            with ThreadPoolExecutor(max_workers=min(workers, len(batch))) as pool:
                futures = [
                    (
                        product,
                        hour_s,
                        pool.submit(
                            _fetch_and_crop_goes19_hour,
                            product=product,
                            hour_dt=hour_dt,
                            bbox=bbox,
                            fetcher=fetcher,
                            decoder=decoder,
                        ),
                    )
                    for product, hour_dt, hour_s in batch
                ]
                for product, hour_s, fut in futures:
                    try:
                        batch_outcomes.append((product, hour_s, fut.result(), None))
                    except Exception as exc:
                        batch_outcomes.append((product, hour_s, None, exc))

        # ALL NLArchive writes happen strictly on the main thread in deterministic order.
        batch_written = 0
        batch_bytes = 0
        for product, hour_s, cropped, exc in batch_outcomes:
            if exc is not None or cropped is None:
                err_obj = exc if exc is not None else TruthIngestError("empty_scene", "No cropped scene returned.")
                code = err_obj.code if isinstance(err_obj, TruthIngestError) else type(err_obj).__name__
                errors.append({"product": product, "hour_utc": hour_s, "code": code, "message": _redact_error(err_obj)})
                continue
            try:
                res = _write_goes19_cropped(archive, cropped, received_utc=received_utc)
            except Exception as write_exc:
                code = write_exc.code if isinstance(write_exc, TruthIngestError) else type(write_exc).__name__
                errors.append({"product": product, "hour_utc": hour_s, "code": code, "message": _redact_error(write_exc)})
                continue
            completed_set.add(f"{product}|{hour_s}")
            existing_hours.add((GOES_PRODUCT_SPEC[product]["archive_field"], hour_s))
            if res["deduplicated"]:
                deduped += 1
            else:
                written += 1
                batch_written += 1
                b_delta = int(res["blob_bytes"])
                bytes_ingested += b_delta
                batch_bytes += b_delta
            if last_valid is None or _parse_utc(res["valid_utc"], "v") > _parse_utc(last_valid, "lv"):
                last_valid = res["valid_utc"]

        cp_status = "partial" if errors else "ok"
        _checkpoint(cp_status, batch_written, batch_bytes)

    if errors and (written > 0 or deduped > 0 or skipped > 0):
        status = "partial"
    elif errors:
        status = "error"
    else:
        status = "ok"

    _checkpoint(status, 0, 0)
    return {
        "source": GOES19_SOURCE_ID,
        "status": status,
        "written": written,
        "deduplicated": deduped,
        "skipped_resumed": skipped,
        "skipped_daytime_hours": skipped_daytime_hours,
        "bytes_ingested": bytes_ingested,
        "last_valid_utc": last_valid,
        "error_count": len(errors),
        "errors": errors[:20],
    }


def _sync_eccc(
    archive: NLArchive,
    *,
    start_utc: str,
    end_utc: str,
    station_ids: Sequence[str],
    station_climate_ids: Mapping[str, str] | None,
    bbox: Mapping[str, float] | None,
    received_utc: str,
    fetcher: Fetcher,
    resume: bool,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> dict[str, Any]:
    cp = archive.get_sync_checkpoint(ECCC_SOURCE_ID) if resume else None
    completed_windows: set[str] = set((cp.cursor.get("completed_windows") if cp else None) or [])

    resolved_cids: dict[str, str] = {}
    for sid in station_ids:
        if station_climate_ids and sid in station_climate_ids:
            resolved_cids[sid] = station_climate_ids[sid]
        elif sid in KNOWN_NL_STATION_DIRECTORY and KNOWN_NL_STATION_DIRECTORY[sid].get("climate_identifier"):
            resolved_cids[sid] = str(KNOWN_NL_STATION_DIRECTORY[sid]["climate_identifier"])

    missing_cids = [sid for sid in station_ids if sid not in resolved_cids]
    discovery_error: dict[str, str] | None = None
    if missing_cids:
        try:
            discovered = discover_eccc_stations(bbox=bbox, fetcher=fetcher, max_pages=max_pages)
            for st in discovered:
                if st["station_id"] in missing_cids and st["station_id"] not in resolved_cids:
                    resolved_cids[st["station_id"]] = st["climate_identifier"]
        except Exception as exc:
            code = exc.code if isinstance(exc, TruthIngestError) else type(exc).__name__
            discovery_error = {"station_id": "discovery", "code": code, "message": _redact_error(exc)}

    written = 0
    deduped = 0
    skipped = 0
    bytes_ingested = 0
    errors: list[dict[str, str]] = []
    if discovery_error is not None:
        errors.append(discovery_error)
    last_valid: str | None = cp.last_valid_utc if cp else None
    s_norm = _format_utc(_parse_utc(start_utc, "start_utc"))
    e_norm = _format_utc(_parse_utc(end_utc, "end_utc"))

    for sid in station_ids:
        cid = resolved_cids.get(sid)
        if not cid:
            errors.append({
                "station_id": sid,
                "code": "missing_climate_identifier",
                "message": f"No verified ECCC CLIMATE_IDENTIFIER available for {sid}.",
            })
            continue
        win_key = f"{sid}|{cid}|{s_norm}|{e_norm}"
        if resume and win_key in completed_windows:
            skipped += 1
            continue
        try:
            url: str | None = build_eccc_hourly_url(cid, s_norm, e_norm)
            for _ in range(max_pages):
                if url is None:
                    break
                page_bytes = fetcher(url)
                res = ingest_eccc_geojson_bytes(
                    archive,
                    page_bytes,
                    received_utc=received_utc,
                    station_id_override=sid,
                    start_utc=s_norm,
                    end_utc=e_norm,
                )
                written += int(res["written"])
                deduped += int(res["deduplicated"])
                bytes_ingested += int(res["bytes_ingested"])
                if res["last_valid_utc"] is not None:
                    if last_valid is None or _parse_utc(res["last_valid_utc"], "v") > _parse_utc(last_valid, "lv"):
                        last_valid = res["last_valid_utc"]
                url = res["next_url"]
            completed_windows.add(win_key)
        except Exception as exc:
            code = exc.code if isinstance(exc, TruthIngestError) else type(exc).__name__
            errors.append({"station_id": sid, "code": code, "message": _redact_error(exc)})

    if errors and (written > 0 or deduped > 0 or skipped > 0):
        status = "partial"
    elif errors:
        status = "error"
    else:
        status = "ok"

    archive.update_sync_checkpoint(
        ECCC_SOURCE_ID,
        last_valid_utc=last_valid,
        last_success_utc=received_utc if status in ("ok", "partial") else None,
        cursor={"completed_windows": sorted(completed_windows)},
        status=status,
        error_code=errors[0]["code"] if errors else None,
        error_message=errors[0]["message"] if errors else None,
        records_ingested_delta=written,
        bytes_ingested_delta=bytes_ingested,
        updated_utc=received_utc,
    )
    return {
        "source": ECCC_SOURCE_ID,
        "status": status,
        "written": written,
        "deduplicated": deduped,
        "skipped_resumed": skipped,
        "bytes_ingested": bytes_ingested,
        "last_valid_utc": last_valid,
        "error_count": len(errors),
        "errors": errors[:20],
    }


def _sync_ghcnh(
    archive: NLArchive,
    *,
    start_utc: str,
    end_utc: str,
    station_ids: Sequence[str],
    ghcnh_station_map: Mapping[str, str] | None,
    received_utc: str,
    fetcher: Fetcher,
    resume: bool,
) -> dict[str, Any]:
    cp = archive.get_sync_checkpoint(GHCNH_SOURCE_ID) if resume else None
    completed_windows: set[str] = set((cp.cursor.get("completed_windows") if cp else None) or [])

    s_dt = _parse_utc(start_utc, "start_utc")
    e_dt = _parse_utc(end_utc, "end_utc")
    years = list(range(s_dt.year, e_dt.year + 1))

    written = 0
    deduped = 0
    skipped = 0
    bytes_ingested = 0
    errors: list[dict[str, str]] = []
    last_valid: str | None = cp.last_valid_utc if cp else None
    s_norm, e_norm = _format_utc(s_dt), _format_utc(e_dt)

    for sid in station_ids:
        ghcn_id = ghcnh_station_map.get(sid) if ghcnh_station_map else None
        if not ghcn_id:
            errors.append({
                "station_id": sid,
                "code": "missing_ghcnh_station_id",
                "message": f"No GHCNh station ID mapping supplied for {sid}.",
            })
            continue
        for year in years:
            win_key = f"{sid}|{ghcn_id}|{year}|{s_norm}|{e_norm}"
            if resume and win_key in completed_windows:
                skipped += 1
                continue
            try:
                url = build_ghcnh_psv_url(year, ghcn_id)
                raw = fetcher(url)
                res = ingest_ghcnh_text(
                    archive,
                    raw.decode("utf-8"),
                    station_id=sid,
                    received_utc=received_utc,
                    fmt="psv",
                    start_utc=s_norm,
                    end_utc=e_norm,
                )
                completed_windows.add(win_key)
                written += int(res["written"])
                deduped += int(res["deduplicated"])
                bytes_ingested += int(res["bytes_ingested"])
                if res["last_valid_utc"] is not None:
                    if last_valid is None or _parse_utc(res["last_valid_utc"], "v") > _parse_utc(last_valid, "lv"):
                        last_valid = res["last_valid_utc"]
            except Exception as exc:
                code = exc.code if isinstance(exc, TruthIngestError) else type(exc).__name__
                errors.append({"station_id": sid, "year": str(year), "code": code, "message": _redact_error(exc)})

    if errors and (written > 0 or deduped > 0 or skipped > 0):
        status = "partial"
    elif errors:
        status = "error"
    else:
        status = "ok"

    archive.update_sync_checkpoint(
        GHCNH_SOURCE_ID,
        last_valid_utc=last_valid,
        last_success_utc=received_utc if status in ("ok", "partial") else None,
        cursor={"completed_windows": sorted(completed_windows)},
        status=status,
        error_code=errors[0]["code"] if errors else None,
        error_message=errors[0]["message"] if errors else None,
        records_ingested_delta=written,
        bytes_ingested_delta=bytes_ingested,
        updated_utc=received_utc,
    )
    return {
        "source": GHCNH_SOURCE_ID,
        "status": status,
        "written": written,
        "deduplicated": deduped,
        "skipped_resumed": skipped,
        "bytes_ingested": bytes_ingested,
        "last_valid_utc": last_valid,
        "error_count": len(errors),
        "errors": errors[:20],
    }


def sync_once(
    archive: NLArchive,
    *,
    start_utc: str,
    end_utc: str,
    sources: Sequence[str] = ALL_TRUTH_SOURCES,
    goes_products: Sequence[str] = GOES19_PRODUCTS,
    station_ids: Sequence[str] = NL_STATION_IDS,
    station_climate_ids: Mapping[str, str] | None = None,
    ghcnh_station_map: Mapping[str, str] | None = None,
    bbox: Mapping[str, float] | None = None,
    goes_fetcher: Fetcher | None = None,
    goes_decoder: GoesDecoder | None = None,
    eccc_fetcher: Fetcher | None = None,
    ghcnh_fetcher: Fetcher | None = None,
    now_utc: str | None = None,
    max_hours: int | None = None,
    resume: bool = True,
    max_workers: int = DEFAULT_MAX_WORKERS,
    night_only: bool = False,
) -> dict[str, Any]:
    """Run one resumable, idempotent truth-ingestion pass into ``NLArchive``.

    Zero destructive purges; failed hours/stations record ``status="partial"`` or
    ``"error"`` in the checkpoint without deleting previously committed data.
    """
    workers = _validate_max_workers(max_workers)
    recv_utc = _format_utc(
        _parse_utc(now_utc, "now_utc") if now_utc is not None else datetime.now(timezone.utc)
    )
    source_results: dict[str, dict[str, Any]] = {}

    for src in sources:
        if src == GOES19_SOURCE_ID:
            source_results[src] = _sync_goes19(
                archive,
                start_utc=start_utc,
                end_utc=end_utc,
                products=goes_products,
                bbox=bbox,
                received_utc=recv_utc,
                fetcher=goes_fetcher or _default_http_fetcher,
                decoder=goes_decoder or decode_goes19_netcdf_bytes,
                max_hours=max_hours,
                resume=resume,
                max_workers=workers,
                night_only=night_only,
            )
        elif src == ECCC_SOURCE_ID:
            source_results[src] = _sync_eccc(
                archive,
                start_utc=start_utc,
                end_utc=end_utc,
                station_ids=station_ids,
                station_climate_ids=station_climate_ids,
                bbox=bbox,
                received_utc=recv_utc,
                fetcher=eccc_fetcher or _default_http_fetcher,
                resume=resume,
            )
        elif src == GHCNH_SOURCE_ID:
            source_results[src] = _sync_ghcnh(
                archive,
                start_utc=start_utc,
                end_utc=end_utc,
                station_ids=station_ids,
                ghcnh_station_map=ghcnh_station_map,
                received_utc=recv_utc,
                fetcher=ghcnh_fetcher or _default_http_fetcher,
                resume=resume,
            )
        else:
            raise TruthIngestError("unsupported_source", f"Unsupported truth source: {src!r}")

    statuses = [r["status"] for r in source_results.values()]
    if all(s == "ok" for s in statuses):
        overall = "ok"
    elif all(s == "error" for s in statuses):
        overall = "error"
    else:
        overall = "partial"

    summary = {
        "schema_version": INGEST_SCHEMA_VERSION,
        "status": overall,
        "start_utc": _format_utc(_parse_utc(start_utc, "start_utc")),
        "end_utc": _format_utc(_parse_utc(end_utc, "end_utc")),
        "received_utc": recv_utc,
        "display_timezone": DISPLAY_TIMEZONE,
        "resume": bool(resume),
        "max_workers": workers,
        "night_only": bool(night_only),
        "skipped_daytime_hours": sum(int(r.get("skipped_daytime_hours", 0)) for r in source_results.values()),
        "sources": source_results,
        "total_written": sum(int(r["written"]) for r in source_results.values()),
        "total_deduplicated": sum(int(r["deduplicated"]) for r in source_results.values()),
        "total_skipped_resumed": sum(int(r["skipped_resumed"]) for r in source_results.values()),
        "total_bytes_ingested": sum(int(r["bytes_ingested"]) for r in source_results.values()),
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _check_no_private_coords(summary, "sync_summary.")
    return summary


# ---------------------------------------------------------------------------
# Wave 3 backtest (#910) read helpers
# ---------------------------------------------------------------------------


def load_goes_point_truth(
    archive: NLArchive,
    lat: float,
    lon: float,
    start_utc: str,
    end_utc: str,
    *,
    product: str = "ABI-L2-ACMF",
    decision_cutoff_utc: str | None = None,
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Load GOES-19 ABI point truth series with strict DQF and nighttime masking.

    Never echoes caller's raw ``lat``/``lon`` coordinates and never coerces masked
    or nighttime ``CODF`` pixels to ``0``.
    """
    spec = GOES_PRODUCT_SPEC.get(product)
    if spec is None:
        raise TruthIngestError("unsupported_product", f"Unsupported GOES-19 product: {product!r}")

    cutoff = decision_cutoff_utc or _format_utc(datetime(9999, 12, 31, tzinfo=timezone.utc))
    data_series = archive.extract_point_series(
        GOES19_SOURCE_ID,
        spec["archive_field"],
        lat,
        lon,
        start_utc,
        end_utc,
        decision_cutoff_utc=cutoff,
        snapshot_role="latest_valid",
        mode="historical_replay",
        now_utc=now_utc,
    )
    dqf_series = archive.extract_point_series(
        GOES19_SOURCE_ID,
        spec["dqf_field"],
        lat,
        lon,
        start_utc,
        end_utc,
        decision_cutoff_utc=cutoff,
        snapshot_role="latest_valid",
        mode="historical_replay",
        now_utc=now_utc,
    )
    dqf_by_valid = {pt["valid_utc"]: pt["values"] for pt in dqf_series["series"]}

    # Load companion extra_meta (without decompressing blobs again).
    grid_recs = archive.query_grid_as_of(
        GOES19_SOURCE_ID,
        spec["archive_field"],
        start_utc,
        end_utc,
        decision_cutoff_utc=cutoff,
        snapshot_role="latest_valid",
        mode="historical_replay",
        now_utc=now_utc,
        include_array=False,
    )
    meta_by_valid = {rec.valid_utc: rec.extra_meta for rec in grid_recs}

    points: list[dict[str, Any]] = []
    for pt in data_series["series"]:
        v_utc = pt["valid_utc"]
        val = pt["values"]
        dqf_raw = dqf_by_valid.get(v_utc)
        dqf_int = int(dqf_raw) if isinstance(dqf_raw, (int, float)) and math.isfinite(float(dqf_raw)) else None
        emeta = meta_by_valid.get(v_utc, {})
        is_nighttime_only = bool(emeta.get("is_nighttime_only_scene", False))

        if dqf_int is None or dqf_int != 0:
            status = "masked_dqf"
            out_val = None
            category = None
        elif val is None:
            status = "unavailable_nighttime" if spec["daytime_only"] else "masked_nodata"
            out_val = None
            category = None
        else:
            status = "value"
            out_val = float(val)
            category = (
                spec["flag_meanings"].get(int(round(out_val)))
                if spec["flag_meanings"] is not None
                else None
            )

        points.append({
            "valid_utc": v_utc,
            "valid_local": pt["valid_local"],
            "status": status,
            "value": out_val,
            "category": category,
            "dqf": dqf_int,
            "units": pt["units"],
            "satellite": emeta.get("satellite", GOES19_SATELLITE_NAME),
            "product": product,
            "daytime_only_product": bool(spec["daytime_only"]),
            "is_nighttime_only_scene": is_nighttime_only,
            "parallax_warning": bool(emeta.get("parallax_warning", True)),
            "scan_start_utc": emeta.get("scan_start_utc"),
            "scan_end_utc": emeta.get("scan_end_utc"),
            "received_utc": pt["received_utc"],
            "provider_attribution": pt["provider_attribution"],
            "licence": pt["licence"],
            "evidence_kind": pt["evidence_kind"],
        })

    result = {
        "schema_version": INGEST_SCHEMA_VERSION,
        "source": GOES19_SOURCE_ID,
        "product": product,
        "field": spec["archive_field"],
        "cell_index": data_series["cell_index"],
        "display_timezone": DISPLAY_TIMEZONE,
        "daytime_only_product": bool(spec["daytime_only"]),
        "count": len(points),
        "series": points,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _check_no_private_coords(result, "goes_point_truth.")
    return result


def load_station_truth(
    archive: NLArchive,
    station_id: str,
    start_utc: str,
    end_utc: str,
    *,
    sources: Sequence[str] = (ECCC_SOURCE_ID, GHCNH_SOURCE_ID),
    decision_cutoff_utc: str | None = None,
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Load normalized hourly station observations from ``NLArchive`` for backtesting."""
    cutoff = decision_cutoff_utc or _format_utc(datetime(9999, 12, 31, tzinfo=timezone.utc))
    observations: list[dict[str, Any]] = []
    for src in sources:
        recs = archive.query_json_as_of(
            src,
            STATION_RECORD_TYPE,
            station_id,
            start_utc,
            end_utc,
            decision_cutoff_utc=cutoff,
            snapshot_role="latest_valid",
            mode="historical_replay",
            now_utc=now_utc,
            include_data=True,
        )
        for rec in recs:
            if isinstance(rec.data, dict):
                entry = dict(rec.data)
                entry.setdefault("source", src)
                entry["record_id"] = rec.record_id
                entry["revision"] = rec.revision
                observations.append(entry)

    observations.sort(key=lambda r: (_parse_utc(r["valid_utc"], "valid_utc"), str(r.get("source", ""))))
    result = {
        "schema_version": INGEST_SCHEMA_VERSION,
        "station_id": station_id,
        "sources": list(sources),
        "display_timezone": DISPLAY_TIMEZONE,
        "count": len(observations),
        "observations": observations,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _check_no_private_coords(result, "station_truth.")
    return result


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -B -m avalon.nl_truth_ingest",
        description="Resumable GOES-19 ABI & ECCC/GHCNh truth ingestor for NLArchive.",
    )
    parser.add_argument("--archive-dir", type=Path, default=None, help="Private local NLArchive directory.")
    parser.add_argument("--start-utc", required=True, help="Start UTC instant (RFC 3339).")
    parser.add_argument("--end-utc", required=True, help="End UTC instant (RFC 3339).")
    parser.add_argument(
        "--sources",
        default=",".join(ALL_TRUTH_SOURCES),
        help=f"Comma-separated sources ({','.join(ALL_TRUTH_SOURCES)}).",
    )
    parser.add_argument(
        "--goes-products",
        default=",".join(GOES19_PRODUCTS),
        help=f"Comma-separated GOES-19 products ({','.join(GOES19_PRODUCTS)}).",
    )
    parser.add_argument(
        "--stations",
        default=",".join(NL_STATION_IDS),
        help=f"Comma-separated NL station IDs ({','.join(NL_STATION_IDS)}).",
    )
    parser.add_argument("--max-hours", type=int, default=None, help="Maximum GOES-19 hours per run.")
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_MAX_WORKERS,
        help=f"Bounded worker threads for GOES-19 fetch/decode (1..{MAX_WORKERS_LIMIT}, default: {DEFAULT_MAX_WORKERS}).",
    )
    parser.add_argument(
        "--night-only",
        action="store_true",
        help="Skip GOES-19 daytime hours where solar altitude at NL center (48.9N, -56.0W) > -6.0 deg.",
    )
    parser.add_argument("--no-resume", action="store_true", help="Ignore existing checkpoints.")
    parser.add_argument("--dry-run", action="store_true", help="Print plan without making network requests.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_cli_parser()
    args = parser.parse_args(argv)
    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    goes_products = [p.strip() for p in args.goes_products.split(",") if p.strip()]
    station_ids = [s.strip() for s in args.stations.split(",") if s.strip()]
    workers = _validate_max_workers(args.workers)

    if args.dry_run:
        hours = _iter_hours(args.start_utc, args.end_utc, max_hours=args.max_hours)
        night_hours = [h for h in hours if not args.night_only or is_nl_nighttime_hour(h)]
        plan = {
            "schema_version": INGEST_SCHEMA_VERSION,
            "dry_run": True,
            "sources": sources,
            "goes_products": goes_products,
            "goes_hour_count": len(night_hours),
            "skipped_daytime_hours": len(hours) - len(night_hours),
            "night_only": bool(args.night_only),
            "max_workers": workers,
            "stations": station_ids,
            "resume": not args.no_resume,
            "display_timezone": DISPLAY_TIMEZONE,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }
        _check_no_private_coords(plan, "dry_run.")
        print(json.dumps(plan, indent=2, sort_keys=True))
        return 0

    archive_dir = resolve_archive_dir(args.archive_dir)
    with NLArchive(archive_dir) as archive:
        summary = sync_once(
            archive,
            start_utc=args.start_utc,
            end_utc=args.end_utc,
            sources=sources,
            goes_products=goes_products,
            station_ids=station_ids,
            max_hours=args.max_hours,
            resume=not args.no_resume,
            max_workers=workers,
            night_only=bool(args.night_only),
        )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["status"] != "error" else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
