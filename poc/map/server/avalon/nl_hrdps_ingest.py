"""Island of Newfoundland ECCC HRDPS (2.5 km) ingestor for NLArchive (M7.3.1 / #905).

Supports three pluggable backends writing cropped Island of Newfoundland
(``46.5°–51.7°N, -59.5° to -52.5°W``) compressed Blosc2 slices into
:class:`avalon.nl_archive.NLArchive`:

1. **Live MSC Datamart / HPFX GRIB2 (``0–48 h``, ~30-day rolling):**
   Decodes ``TCDC``, ``TMP``, ``RH``, ``WIND`` (and optional ``VIS``) using
   ``eccodes`` from ``dd.weather.gc.ca`` / ``hpfx.collab.science.gc.ca``.
   Stores ``snapshot_role="both"`` for ``18Z`` runs (serving both
   ``departure_18z`` and ``latest_valid``) and ``"latest_valid"`` for
   ``00/06/12Z`` runs.

2. **Historical ``dynamical.org`` / Source Cooperative Zarr (``2026-07-09+``):**
   Reads ``total_cloud_cover_atmosphere`` (preserving ``lead_time=0`` ``NaN``
   honestly — never coercing to ``0%``!), ``temperature_2m`` (published in
   Celsius, stored in kelvin) and ``wind_speed_10m``, cropped to
   ``NL_ISLAND_BBOX`` and quantized to ``uint8`` / ``int16`` Blosc2 blobs. The
   dataset has no relative humidity or u/v wind, so those fields are reported
   as missing. Needs ``dynamical-catalog`` (Python 3.12+); see
   ``docs/experiments/m7/hrdps-dynamical-trial.md``.

3. **Optional local CaSPAr import (``2025-12 → 2026-07-08``):**
   Imports user-supplied local CaSPAr NetCDF or GRIB2 files when provided.
   Dates prior to ``2026-07-09T00:00:00Z`` without local coverage are recorded
   explicitly as ``coverage_gap`` with
   ``reason="hrdps_archive_starts_2026_07_09"`` — never synthesized or
   interpolated.

Enforces ADR 0001 (causal clock separation and cutoff isolation), ADR 0002
(provider fidelity, strict unit validation, explicit gaps, no uncalibrated
probability claims), and ADR 0003 (dual append-only retention, live/historical
tier separation, ``$0`` anonymous public defaults, atomic checkpointed sync).

Imports never touch the network. All provider I/O is lazy and injectable for
100% offline testing.
"""

from __future__ import annotations

import argparse
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import math
from pathlib import Path
import re
import sys
from typing import Any, Callable, Iterable, Iterator, Mapping, Protocol, Sequence

import numpy as np

from .nl_archive import (
    ArchiveValidationError,
    ArchiveIntegrityError,
    ARCHIVE_SCHEMA_VERSION,
    NLArchive,
    NL_ISLAND_BBOX,
    _check_no_private_coords,
    _find_nearest_cell,
    archive_exists,
    resolve_archive_dir,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    _format_utc,
    parse_rfc3339_instant,
    to_st_johns_display,
    canonical_json,
)
from .provider_cache_policy import (
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
)

_LOG = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants & M7.1.2 audit facts
# ---------------------------------------------------------------------------

HRDPS_SOURCE_ID = "eccc-hrdps"
HRDPS_GRID_ID = "nl-island-hrdps-2p5km"
HRDPS_GEOMETRY_RECORD_TYPE = "hrdps_grid_geometry"
HRDPS_INGEST_SCHEMA_VERSION = "avalon-nl-hrdps-ingest/v1"

HRDPS_CYCLES_UTC: tuple[int, ...] = (0, 6, 12, 18)
HRDPS_MAX_LEAD_HOURS = 48
HRDPS_DATAMART_RETENTION_DAYS = 30

# Verified M7.1.2 audit boundary: dynamical.org eccc-hrdps-forecast starts here.
HRDPS_DYNAMICAL_START_UTC = "2026-07-09T00:00:00Z"
HRDPS_DYNAMICAL_START_DT = parse_rfc3339_instant(HRDPS_DYNAMICAL_START_UTC, "HRDPS_DYNAMICAL_START_UTC")
HRDPS_TARGET_HISTORY_START_UTC = "2025-12-01T00:00:00Z"
HRDPS_GAP_REASON_PRE_DYNAMICAL = "hrdps_archive_starts_2026_07_09"
HRDPS_GAP_REASON_OUTSIDE_DATAMART = "msc_datamart_retention_expired"
HRDPS_GAP_REASON_NO_LOCAL_CASPAR = "caspar_local_files_missing"
HRDPS_GAP_REASON_DYNAMICAL_RUN_ABSENT = "dynamical_run_absent"

HRDPS_DATAMART_BASES: tuple[str, ...] = (
    "https://dd.weather.gc.ca",
    "https://hpfx.collab.science.gc.ca",
)
HRDPS_DYNAMICAL_CATALOG_ID = "eccc-hrdps-forecast"
HRDPS_DYNAMICAL_CATALOG_URL = "https://dynamical.org/catalog/eccc-hrdps-forecast/"

HRDPS_DATAMART_ATTRIBUTION = (
    "Data Source: Environment and Climate Change Canada (ECCC MSC Open Data / HRDPS 2.5 km)"
)
HRDPS_DATAMART_LICENCE = (
    "Open Government Licence - Canada; ECCC Data Servers End-use Licence v2.1"
)
HRDPS_DYNAMICAL_ATTRIBUTION = (
    "Data Source: dynamical.org (eccc-hrdps-forecast) / Environment and Climate Change Canada"
)
HRDPS_DYNAMICAL_LICENCE = (
    "CC BY 4.0; ECCC Data Servers End-use Licence v2.1"
)
HRDPS_CASPAR_ATTRIBUTION = (
    "Data Source: CaSPAr / Environment and Climate Change Canada (HRDPS 2.5 km, local import)"
)
HRDPS_CASPAR_LICENCE = (
    "ECCC Data Servers End-use Licence v2.1 (research archive local import)"
)

DEFAULT_CORE_FIELDS: tuple[str, ...] = (
    "total_cloud_cover",
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
)
DEFAULT_DATAMART_FIELDS: tuple[str, ...] = (
    "total_cloud_cover",
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "visibility",
)
# App-open refresh (#961). One lead of the four core fields is about 10 MB of
# whole-continent GRIB2, so a full run is about 250 MB.
HRDPS_REFRESH_LEAD_HOURS: tuple[int, ...] = tuple(range(0, 25))
# Missed runs: total cloud only. Leads 0-5 give an unbroken hourly record;
# 12 and 18 give the 12 UTC run its next-night 00 and 06 UTC values.
HRDPS_CATCH_UP_FIELDS: tuple[str, ...] = ("total_cloud_cover",)
HRDPS_CATCH_UP_LEAD_HOURS: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 12, 18)
HRDPS_CATCH_UP_DAYS = 3
# A file still absent this long after its run started is missing, not "not yet published".
HRDPS_OVERDUE_HOURS = 8
HRDPS_REFRESH_DEADLINE_SECONDS = 900.0

DEFAULT_DYNAMICAL_FIELDS: tuple[str, ...] = (
    "total_cloud_cover",
    "temperature_2m",
    "relative_humidity_2m",
    "wind_u_10m",
    "wind_v_10m",
    "wind_speed_10m",
)
ALL_QUERY_FIELDS: tuple[str, ...] = (
    "total_cloud_cover",
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "wind_u_10m",
    "wind_v_10m",
    "visibility",
)

# Inline 2D curvilinear coordinate arrays are kept in grid_meta up to this cell
# count so NLArchive.extract_point_series() works natively; larger 2.5 km grids
# persist one shared geometry record per grid_id to avoid bloating catalog.sqlite.
INLINE_CURVILINEAR_MAX_CELLS = 16384
LIVE_FORECAST_TTL_HOURS = 24
RETROSPECTIVE_DELAY_HOURS = 6
MAX_CURSOR_COMPLETED_RUNS = 2000
DEFAULT_MAX_WORKERS = 8
MAX_WORKERS_LIMIT = 32

_UNIT_ALIASES: dict[str, str] = {
    "%": "%",
    "percent": "%",
    "pct": "%",
    "K": "K",
    "kelvin": "K",
    "m s**-1": "m s**-1",
    "m s-1": "m s**-1",
    "m/s": "m s**-1",
    "m": "m",
    "meters": "m",
    "metres": "m",
}

_CASPAR_FILENAME_VAR_MAP: dict[str, str] = {
    "TCDC": "total_cloud_cover",
    "TCC": "total_cloud_cover",
    "TOTAL_CLOUD_COVER": "total_cloud_cover",
    "TOTAL_CLOUD_COVER_ATMOSPHERE": "total_cloud_cover",
    "TMP": "temperature_2m",
    "T2M": "temperature_2m",
    "TEMPERATURE_2M": "temperature_2m",
    "RH": "relative_humidity_2m",
    "R2": "relative_humidity_2m",
    "RELATIVE_HUMIDITY_2M": "relative_humidity_2m",
    "WIND": "wind_speed_10m",
    "WSPD": "wind_speed_10m",
    "WIND_SPEED_10M": "wind_speed_10m",
    "UGRD": "wind_u_10m",
    "WIND_U_10M": "wind_u_10m",
    "VGRD": "wind_v_10m",
    "WIND_V_10M": "wind_v_10m",
    "VIS": "visibility",
    "VISIBILITY": "visibility",
}


class HRDPSIngestError(ValueError):
    """Structured error raised for HRDPS decoding, unit, crop, or ingest failures."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class HRDPSFieldSpec:
    """Canonical schema, GRIB2 mapping, and Blosc2 quantization for one HRDPS field."""

    field: str
    units: str
    dtype: str
    scale: float
    offset: float
    nodata: int
    valid_min: float
    valid_max: float
    datamart_var: str
    datamart_level: str
    grib_discipline: int
    grib_category: int
    grib_number: int
    accepted_decoder_units: tuple[str, ...] = ()
    dynamical_var: str | None = None
    optional: bool = False
    description: str = ""


HRDPS_FIELD_SPECS: dict[str, HRDPSFieldSpec] = {
    "total_cloud_cover": HRDPSFieldSpec(
        field="total_cloud_cover",
        units="%",
        dtype="uint8",
        scale=0.5,
        offset=0.0,
        nodata=255,
        valid_min=0.0,
        valid_max=100.0,
        datamart_var="TCDC",
        datamart_level="Sfc",
        grib_discipline=0,
        grib_category=6,
        grib_number=1,
        # ECCC TCDC_Sfc carries (0,6,1) on surface where ecCodes reports 'unknown',
        # while entireAtmosphere reports '%'. See avalon/hrdps_refresh.py.
        accepted_decoder_units=("%", "unknown"),
        dynamical_var="total_cloud_cover_atmosphere",
        optional=False,
        description="Total cloud cover (0..100%; NaN at lead_time=0 preserved)",
    ),
    "temperature_2m": HRDPSFieldSpec(
        field="temperature_2m",
        units="K",
        dtype="int16",
        scale=0.01,
        offset=273.15,
        nodata=-32768,
        valid_min=180.0,
        valid_max=340.0,
        datamart_var="TMP",
        datamart_level="AGL-2m",
        grib_discipline=0,
        grib_category=0,
        grib_number=0,
        dynamical_var="temperature_2m",
        optional=False,
        description="2 m air temperature (K)",
    ),
    "relative_humidity_2m": HRDPSFieldSpec(
        field="relative_humidity_2m",
        units="%",
        dtype="uint8",
        scale=0.5,
        offset=0.0,
        nodata=255,
        valid_min=0.0,
        valid_max=125.0,
        datamart_var="RH",
        datamart_level="AGL-2m",
        grib_discipline=0,
        grib_category=1,
        grib_number=1,
        dynamical_var="relative_humidity_2m",
        optional=False,
        description="2 m relative humidity (%)",
    ),
    "wind_speed_10m": HRDPSFieldSpec(
        field="wind_speed_10m",
        units="m s**-1",
        dtype="int16",
        scale=0.01,
        offset=0.0,
        nodata=-32768,
        valid_min=0.0,
        valid_max=150.0,
        datamart_var="WIND",
        datamart_level="AGL-10m",
        grib_discipline=0,
        grib_category=2,
        grib_number=1,
        dynamical_var="wind_speed_10m",
        optional=False,
        description="10 m wind speed (m/s)",
    ),
    "wind_u_10m": HRDPSFieldSpec(
        field="wind_u_10m",
        units="m s**-1",
        dtype="int16",
        scale=0.01,
        offset=0.0,
        nodata=-32768,
        valid_min=-150.0,
        valid_max=150.0,
        datamart_var="UGRD",
        datamart_level="AGL-10m",
        grib_discipline=0,
        grib_category=2,
        grib_number=2,
        dynamical_var="wind_u_10m",
        optional=True,
        description="10 m zonal wind component (m/s)",
    ),
    "wind_v_10m": HRDPSFieldSpec(
        field="wind_v_10m",
        units="m s**-1",
        dtype="int16",
        scale=0.01,
        offset=0.0,
        nodata=-32768,
        valid_min=-150.0,
        valid_max=150.0,
        datamart_var="VGRD",
        datamart_level="AGL-10m",
        grib_discipline=0,
        grib_category=2,
        grib_number=3,
        dynamical_var="wind_v_10m",
        optional=True,
        description="10 m meridional wind component (m/s)",
    ),
    "visibility": HRDPSFieldSpec(
        field="visibility",
        units="m",
        dtype="int16",
        scale=10.0,
        offset=0.0,
        nodata=-32768,
        valid_min=0.0,
        valid_max=300000.0,
        datamart_var="VIS",
        datamart_level="Sfc",
        grib_discipline=0,
        grib_category=19,
        grib_number=0,
        dynamical_var=None,
        optional=True,
        description="Surface horizontal visibility (m, optional when published)",
    ),
}


@dataclass(frozen=True)
class CoverageGap:
    """Explicitly recorded unavailable interval (never synthesized or filled)."""

    start_utc: str
    end_utc: str
    reason: str
    backend: str | None = None
    note: str = ""
    is_unavailable: bool = True

    def to_dict(self) -> dict[str, Any]:
        out = {
            "start_utc": self.start_utc,
            "start_local": to_st_johns_display(self.start_utc),
            "end_utc": self.end_utc,
            "end_local": to_st_johns_display(self.end_utc),
            "reason": self.reason,
            "backend": self.backend,
            "note": self.note,
            "is_unavailable": self.is_unavailable,
        }
        _check_no_private_coords(out, "coverage_gap.")
        return out


@dataclass(frozen=True)
class DecodedHRDPSSlice:
    """Normalized, cropped 2D HRDPS slice ready to commit into NLArchive."""

    field: str
    data: np.ndarray
    run_utc: str
    release_utc: str
    received_utc: str
    valid_utc: str
    lead_hour: int
    units: str
    grid_id: str
    grid_meta: dict[str, Any]
    backend: str
    provider_attribution: str
    licence: str
    revision: str = "r001"
    tier: str = "historical_archive"
    expires_utc: str | None = None
    evidence_kind: str = "provider"
    extra_meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class BackendFetchResult:
    """Result from one backend attempting to supply slices for a single HRDPS run."""

    slices: list[DecodedHRDPSSlice] = field(default_factory=list)
    gaps: list[CoverageGap] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)


class HRDPSBackend(Protocol):
    """Protocol implemented by all pluggable HRDPS source backends."""

    backend_name: str

    def supports_run(self, run_utc: str, *, now_utc: str) -> tuple[bool, CoverageGap | None]:
        ...

    def fetch_run(
        self,
        run_utc: str,
        *,
        fields: Sequence[str],
        lead_hours: Sequence[int],
        now_utc: str,
    ) -> BackendFetchResult:
        ...


# ---------------------------------------------------------------------------
# Pure helpers: timestamps, units, roles, gaps, validation, cropping
# ---------------------------------------------------------------------------


def _validate_max_workers(max_workers: int) -> int:
    if type(max_workers) is not int or not (1 <= max_workers <= MAX_WORKERS_LIMIT):
        raise HRDPSIngestError(
            "invalid_max_workers",
            f"'max_workers' must be an integer in [1, {MAX_WORKERS_LIMIT}]; got {max_workers!r}.",
        )
    return max_workers


def _existing_grid_keys(
    archive: NLArchive,
    source: str,
    *,
    fields: Sequence[str] | None = None,
    run_utc: str | None = None,
) -> set[tuple[str, str, str]]:
    """Return archived ``(field, run_utc, valid_utc)`` tuples via public metadata-only lookup."""
    existing_fn = getattr(archive, "existing_grid_slices", None)
    if not callable(existing_fn):
        return set()
    raw = existing_fn(source, fields=tuple(fields) if fields else None, run_utc=run_utc)
    if not isinstance(raw, (set, list, tuple)):
        return set()
    return {
        (str(item[0]), str(item[1]), str(item[2]))
        for item in raw
        if isinstance(item, tuple) and len(item) >= 3
    }


def _normalize_utc(value: str, label: str) -> str:
    return _format_utc(parse_rfc3339_instant(value, label))


def _canonical_unit(unit: str, field_name: str) -> str:
    if not isinstance(unit, str):
        raise HRDPSIngestError("invalid_units", f"Units for '{field_name}' must be a string.")
    stripped = unit.strip()
    mapped = _UNIT_ALIASES.get(stripped)
    if mapped is None:
        raise HRDPSIngestError(
            "unsupported_units",
            f"Unsupported unit '{stripped}' for HRDPS field '{field_name}'.",
        )
    spec = HRDPS_FIELD_SPECS[field_name]
    if mapped != spec.units:
        raise HRDPSIngestError(
            "unit_mismatch",
            f"Unit '{stripped}' (normalized '{mapped}') does not match expected '{spec.units}' for '{field_name}'.",
        )
    return mapped


def _resolve_field_spec(field_name: str) -> HRDPSFieldSpec:
    spec = HRDPS_FIELD_SPECS.get(field_name)
    if spec is None:
        raise HRDPSIngestError(
            "unknown_field",
            f"Unknown HRDPS field '{field_name}'. Supported: {', '.join(sorted(HRDPS_FIELD_SPECS))}.",
        )
    return spec


def snapshot_role_for_run(run_utc: str) -> str:
    """Return ``'both'`` for daily ``18Z`` runs and ``'latest_valid'`` for ``00/06/12Z``."""
    dt = parse_rfc3339_instant(run_utc, "run_utc")
    if dt.hour == 18 and dt.minute == 0 and dt.second == 0:
        return "both"
    return "latest_valid"


def _compute_tier_and_expiry(valid_utc: str, run_utc: str, now_utc: str) -> tuple[str, str | None]:
    valid_dt = parse_rfc3339_instant(valid_utc, "valid_utc")
    run_dt = parse_rfc3339_instant(run_utc, "run_utc")
    now_dt = parse_rfc3339_instant(now_utc, "now_utc")
    if valid_dt >= now_dt:
        exp_dt = max(valid_dt + timedelta(hours=1), run_dt + timedelta(hours=LIVE_FORECAST_TTL_HOURS))
        return "live", _format_utc(exp_dt)
    return "historical_archive", None


def _resolve_release_utc(
    *,
    run_utc: str,
    received_utc: str,
    release_utc: str | None,
) -> tuple[str, str]:
    """Return ``(release_utc, release_source)`` conservatively obeying ADR 0001."""
    run_dt = parse_rfc3339_instant(run_utc, "run_utc")
    rec_dt = parse_rfc3339_instant(received_utc, "received_utc")
    if rec_dt < run_dt:
        raise HRDPSIngestError("clock_conflict", "'received_utc' cannot precede 'run_utc'.")
    if release_utc is None:
        return _format_utc(rec_dt), "unknown_conservative_received"
    rel_dt = parse_rfc3339_instant(release_utc, "release_utc")
    if rel_dt < run_dt or rel_dt > rec_dt:
        raise HRDPSIngestError(
            "clock_conflict",
            "'release_utc' must satisfy run_utc <= release_utc <= received_utc.",
        )
    return _format_utc(rel_dt), "provider"


def _normalize_lon_180(lon: np.ndarray) -> np.ndarray:
    arr = np.asarray(lon, dtype=np.float64)
    return ((arr + 180.0) % 360.0) - 180.0


def _validate_physical_range(data: np.ndarray, spec: HRDPSFieldSpec) -> tuple[int, int]:
    """Verify all finite values lie inside physical bounds; return ``(valid_count, nan_count)``."""
    arr = np.asarray(data, dtype=np.float64)
    finite_mask = np.isfinite(arr)
    nan_count = int(np.sum(~finite_mask))
    valid_count = int(np.sum(finite_mask))
    if valid_count > 0:
        vmin = float(np.min(arr[finite_mask]))
        vmax = float(np.max(arr[finite_mask]))
        if vmin < spec.valid_min or vmax > spec.valid_max:
            raise HRDPSIngestError(
                "out_of_range",
                f"Field '{spec.field}' has values [{vmin:.3f}, {vmax:.3f}] outside "
                f"allowed range [{spec.valid_min}, {spec.valid_max}] {spec.units}.",
            )
    return valid_count, nan_count


def _geometry_entity_id(grid_id: str, shape: tuple[int, int]) -> str:
    return f"{grid_id}:{shape[0]}x{shape[1]}"


def crop_to_nl_bbox(
    data: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    *,
    bbox: Mapping[str, float] = NL_ISLAND_BBOX,
) -> tuple[np.ndarray, dict[str, Any], dict[str, Any]]:
    """Crop a 2D field to ``bbox`` for either 1D rectilinear or 2D curvilinear grids.

    Returns ``(cropped_float32, grid_meta, optional_external_geometry)``.
    Normalizes longitudes to ``[-180, 180)`` before cropping and preserves all
    ``NaN`` values intact without coercion.
    """
    arr = np.asarray(data, dtype=np.float32)
    if arr.ndim != 2:
        raise HRDPSIngestError("invalid_shape", f"Expected 2D grid array, got shape {arr.shape}.")

    lat_arr = np.asarray(lat, dtype=np.float64)
    lon_arr = _normalize_lon_180(lon)

    lat_min = float(bbox["lat_min"])
    lat_max = float(bbox["lat_max"])
    lon_min = float(bbox["lon_min"])
    lon_max = float(bbox["lon_max"])

    if lat_arr.ndim == 1 and lon_arr.ndim == 1:
        if arr.shape != (lat_arr.size, lon_arr.size):
            raise HRDPSIngestError(
                "shape_mismatch",
                f"Data shape {arr.shape} does not match 1D axes ({lat_arr.size}, {lon_arr.size}).",
            )
        lat_mask = (lat_arr >= lat_min) & (lat_arr <= lat_max)
        lon_mask = (lon_arr >= lon_min) & (lon_arr <= lon_max)
        lat_idx = np.flatnonzero(lat_mask)
        lon_idx = np.flatnonzero(lon_mask)
        if lat_idx.size == 0 or lon_idx.size == 0:
            raise HRDPSIngestError("empty_crop", "No grid points fall inside NL_ISLAND_BBOX.")
        r0, r1 = int(lat_idx[0]), int(lat_idx[-1]) + 1
        c0, c1 = int(lon_idx[0]), int(lon_idx[-1]) + 1
        cropped = np.ascontiguousarray(arr[r0:r1, c0:c1], dtype=np.float32)
        grid_meta: dict[str, Any] = {
            "crs": "EPSG:4326",
            "grid_kind": "rectilinear",
            "bbox": {
                "lat_min": lat_min,
                "lat_max": lat_max,
                "lon_min": lon_min,
                "lon_max": lon_max,
            },
            "crop_shape": [int(cropped.shape[0]), int(cropped.shape[1])],
            "crop_bounds": {"r0": r0, "r1": r1, "c0": c0, "c1": c1},
            "lat_axis": np.round(lat_arr[r0:r1], 6).tolist(),
            "lon_axis": np.round(lon_arr[c0:c1], 6).tolist(),
        }
        return cropped, grid_meta, {}

    if lat_arr.ndim == 2 and lon_arr.ndim == 2:
        if lat_arr.shape != arr.shape or lon_arr.shape != arr.shape:
            raise HRDPSIngestError(
                "shape_mismatch",
                f"2D coordinate grids {lat_arr.shape}/{lon_arr.shape} do not match data shape {arr.shape}.",
            )
        mask = (
            np.isfinite(lat_arr)
            & np.isfinite(lon_arr)
            & (lat_arr >= lat_min)
            & (lat_arr <= lat_max)
            & (lon_arr >= lon_min)
            & (lon_arr <= lon_max)
        )
        rows, cols = np.nonzero(mask)
        if rows.size == 0:
            raise HRDPSIngestError("empty_crop", "No curvilinear grid points fall inside NL_ISLAND_BBOX.")
        r0, r1 = int(rows.min()), int(rows.max()) + 1
        c0, c1 = int(cols.min()), int(cols.max()) + 1
        cropped = np.ascontiguousarray(arr[r0:r1, c0:c1], dtype=np.float32)
        lat_crop = np.round(lat_arr[r0:r1, c0:c1], 5)
        lon_crop = np.round(lon_arr[r0:r1, c0:c1], 5)
        grid_meta = {
            "crs": "EPSG:4326",
            "grid_kind": "rotated_ll",
            "bbox": {
                "lat_min": lat_min,
                "lat_max": lat_max,
                "lon_min": lon_min,
                "lon_max": lon_max,
            },
            "crop_shape": [int(cropped.shape[0]), int(cropped.shape[1])],
            "crop_bounds": {"r0": r0, "r1": r1, "c0": c0, "c1": c1},
        }
        external_geom: dict[str, Any] = {}
        if cropped.size <= INLINE_CURVILINEAR_MAX_CELLS:
            grid_meta["lat_grid"] = lat_crop.tolist()
            grid_meta["lon_grid"] = lon_crop.tolist()
        else:
            external_geom = {
                "grid_kind": "rotated_ll",
                "crop_shape": [int(cropped.shape[0]), int(cropped.shape[1])],
                "lat_grid": lat_crop.tolist(),
                "lon_grid": lon_crop.tolist(),
            }
        return cropped, grid_meta, external_geom

    raise HRDPSIngestError(
        "invalid_coordinates",
        f"Coordinate arrays must both be 1D or both be 2D; got lat={lat_arr.shape}, lon={lon_arr.shape}.",
    )


def compute_coverage_gaps(
    start_utc: str,
    end_utc: str,
    *,
    covered_run_utcs: Iterable[str] | None = None,
) -> list[CoverageGap]:
    """Return explicit coverage gaps for pre-``2026-07-09`` dates lacking local records.

    Never synthesizes or interpolates across gaps.
    """
    start_dt = parse_rfc3339_instant(start_utc, "start_utc")
    end_dt = parse_rfc3339_instant(end_utc, "end_utc")
    if end_dt < start_dt:
        raise HRDPSIngestError("invalid_window", "'end_utc' must be >= 'start_utc'.")

    if start_dt >= HRDPS_DYNAMICAL_START_DT:
        return []

    gap_end_dt = min(end_dt, HRDPS_DYNAMICAL_START_DT - timedelta(seconds=1))
    covered_days: set[str] = set()
    if covered_run_utcs is not None:
        for ts in covered_run_utcs:
            dt = parse_rfc3339_instant(ts, "covered_run_utc")
            if dt < HRDPS_DYNAMICAL_START_DT:
                covered_days.add(dt.strftime("%Y-%m-%d"))

    # If caller gave no covered pre-boundary dates, emit one clean contiguous gap.
    if not covered_days:
        return [
            CoverageGap(
                start_utc=_format_utc(start_dt),
                end_utc=_format_utc(gap_end_dt),
                reason=HRDPS_GAP_REASON_PRE_DYNAMICAL,
                backend="dynamical_zarr",
                note=(
                    "dynamical.org eccc-hrdps-forecast starts 2026-07-09T00:00:00Z; "
                    "MSC Datamart retains ~30 days rolling. Supply local CaSPAr files "
                    "or keep gap explicitly unavailable."
                ),
            )
        ]

    # Otherwise collapse uncovered UTC calendar days into contiguous gap spans.
    cur_day = datetime(start_dt.year, start_dt.month, start_dt.day, tzinfo=timezone.utc)
    last_day = datetime(gap_end_dt.year, gap_end_dt.month, gap_end_dt.day, tzinfo=timezone.utc)
    gaps: list[CoverageGap] = []
    span_start: datetime | None = None
    span_end: datetime | None = None
    while cur_day <= last_day:
        key = cur_day.strftime("%Y-%m-%d")
        day_start = max(cur_day, start_dt)
        day_end = min(cur_day + timedelta(days=1) - timedelta(seconds=1), gap_end_dt)
        if key not in covered_days:
            if span_start is None:
                span_start = day_start
            span_end = day_end
        elif span_start is not None and span_end is not None:
            gaps.append(
                CoverageGap(
                    start_utc=_format_utc(span_start),
                    end_utc=_format_utc(span_end),
                    reason=HRDPS_GAP_REASON_PRE_DYNAMICAL,
                    backend="dynamical_zarr",
                    note="Uncovered prior to 2026-07-09T00:00:00Z without local CaSPAr file.",
                )
            )
            span_start = None
            span_end = None
        cur_day += timedelta(days=1)

    if span_start is not None and span_end is not None:
        gaps.append(
            CoverageGap(
                start_utc=_format_utc(span_start),
                end_utc=_format_utc(span_end),
                reason=HRDPS_GAP_REASON_PRE_DYNAMICAL,
                backend="dynamical_zarr",
                note="Uncovered prior to 2026-07-09T00:00:00Z without local CaSPAr file.",
            )
        )
    return gaps


def enumerate_synoptic_runs(
    start_utc: str,
    end_utc: str,
    *,
    cycles: Sequence[int] = HRDPS_CYCLES_UTC,
) -> list[str]:
    """Enumerate 6-hourly HRDPS cycle init timestamps in ``[start_utc, end_utc]``."""
    start_dt = parse_rfc3339_instant(start_utc, "start_utc")
    end_dt = parse_rfc3339_instant(end_utc, "end_utc")
    if end_dt < start_dt:
        raise HRDPSIngestError("invalid_window", "'end_utc' must be >= 'start_utc'.")
    valid_cycles = sorted({int(c) for c in cycles})
    for c in valid_cycles:
        if c not in (0, 6, 12, 18):
            raise HRDPSIngestError("invalid_cycle", f"Cycle hour must be in (0, 6, 12, 18); got {c}.")

    cur_day = datetime(start_dt.year, start_dt.month, start_dt.day, tzinfo=timezone.utc)
    end_day = datetime(end_dt.year, end_dt.month, end_dt.day, tzinfo=timezone.utc)
    runs: list[str] = []
    while cur_day <= end_day:
        for h in valid_cycles:
            dt = cur_day + timedelta(hours=h)
            if start_dt <= dt <= end_dt:
                runs.append(_format_utc(dt))
        cur_day += timedelta(days=1)
    return runs


def parse_lead_hours(spec: str) -> list[int]:
    """Parse CLI lead-hour specification such as ``'0-48'`` or ``'0,3,6,12,24'``."""
    out: set[int] = set()
    for part in spec.split(","):
        tok = part.strip()
        if not tok:
            continue
        if "-" in tok:
            pieces = tok.split("-", 1)
            lo, hi = int(pieces[0]), int(pieces[1])
            if lo < 0 or hi > HRDPS_MAX_LEAD_HOURS or hi < lo:
                raise HRDPSIngestError(
                    "invalid_lead_hours",
                    f"Lead range '{tok}' must lie within 0..{HRDPS_MAX_LEAD_HOURS}.",
                )
            out.update(range(lo, hi + 1))
        else:
            val = int(tok)
            if val < 0 or val > HRDPS_MAX_LEAD_HOURS:
                raise HRDPSIngestError(
                    "invalid_lead_hours",
                    f"Lead hour {val} must lie within 0..{HRDPS_MAX_LEAD_HOURS}.",
                )
            out.add(val)
    if not out:
        raise HRDPSIngestError("invalid_lead_hours", "At least one lead hour is required.")
    return sorted(out)


def build_datamart_url(
    run_utc: str,
    field_name: str,
    lead_hour: int,
    *,
    base_url: str = HRDPS_DATAMART_BASES[0],
) -> str:
    """Construct the ECCC MSC Datamart / HPFX GRIB2 URL for a single HRDPS slice."""
    spec = _resolve_field_spec(field_name)
    dt = parse_rfc3339_instant(run_utc, "run_utc")
    if dt.hour not in HRDPS_CYCLES_UTC or dt.minute != 0:
        raise HRDPSIngestError("invalid_cycle", f"HRDPS run_utc '{run_utc}' is not on 00/06/12/18Z.")
    if not (0 <= int(lead_hour) <= HRDPS_MAX_LEAD_HOURS):
        raise HRDPSIngestError(
            "invalid_lead_hours",
            f"Lead hour {lead_hour} must be in 0..{HRDPS_MAX_LEAD_HOURS}.",
        )
    ymd = dt.strftime("%Y%m%d")
    hh = f"{dt.hour:02d}"
    lead = f"{int(lead_hour):03d}"
    base = base_url.rstrip("/")
    return (
        f"{base}/{ymd}/WXO-DD/model_hrdps/continental/2.5km/{hh}/{lead}/"
        f"{ymd}T{hh}Z_MSC_HRDPS_{spec.datamart_var}_{spec.datamart_level}_"
        f"RLatLon0.0225_PT{lead}H.grib2"
    )


def _format_grib_date_time(date_int: int, time_int: int) -> str:
    y = date_int // 10000
    m = (date_int // 100) % 100
    d = date_int % 100
    hh = time_int // 100
    mm = time_int % 100
    return _format_utc(datetime(y, m, d, hh, mm, tzinfo=timezone.utc))


def decode_hrdps_grib2(
    payload: bytes,
    *,
    field: str,
    received_utc: str,
    run_utc: str | None = None,
    expected_lead_hour: int | None = None,
    release_utc: str | None = None,
    now_utc: str | None = None,
    bbox: Mapping[str, float] = NL_ISLAND_BBOX,
    backend: str = "msc_datamart",
    revision: str = "r001",
    provider_attribution: str | None = None,
    licence: str | None = None,
    grid_id: str = HRDPS_GRID_ID,
) -> DecodedHRDPSSlice:
    """Decode and NL-crop a single-message HRDPS GRIB2 payload via ``eccodes``.

    Strictly validates framing, discipline/category/number, units, geometry,
    run/valid timestamps, and physical ranges. Converts GRIB2 ``missingValue``
    and non-finite values to ``np.nan`` (never ``0``).
    """
    spec = _resolve_field_spec(field)
    if (
        not isinstance(payload, (bytes, bytearray, memoryview))
        or len(payload) < 20
        or bytes(payload[:4]) != b"GRIB"
        or payload[7] != 2
        or bytes(payload[-4:]) != b"7777"
        or int.from_bytes(bytes(payload[8:16]), "big") != len(payload)
    ):
        raise HRDPSIngestError("malformed_grib2", "Partial or malformed GRIB2 message framing.")

    try:
        import eccodes as ec  # type: ignore[import-untyped]
    except ImportError as exc:  # pragma: no cover - verified installed in project env
        raise HRDPSIngestError(
            "eccodes_unavailable",
            "eccodes is required to decode HRDPS GRIB2 messages.",
        ) from exc

    h = ec.codes_new_from_message(bytes(payload))
    if h is None:
        raise HRDPSIngestError("malformed_grib2", "eccodes returned null handle for GRIB2 message.")
    try:
        discipline = int(ec.codes_get(h, "discipline"))
        category = int(ec.codes_get(h, "parameterCategory"))
        number = int(ec.codes_get(h, "parameterNumber"))
        if (discipline, category, number) != (spec.grib_discipline, spec.grib_category, spec.grib_number):
            raise HRDPSIngestError(
                "field_mismatch",
                f"GRIB2 parameter ({discipline},{category},{number}) does not match "
                f"'{spec.field}' ({spec.grib_discipline},{spec.grib_category},{spec.grib_number}).",
            )
        raw_units = str(ec.codes_get(h, "units"))
        if spec.accepted_decoder_units and raw_units.strip() == "unknown" and "unknown" in spec.accepted_decoder_units:
            units = spec.units
        else:
            units = _canonical_unit(raw_units, spec.field)

        data_date = int(ec.codes_get(h, "dataDate"))
        data_time = int(ec.codes_get(h, "dataTime"))
        val_date = int(ec.codes_get(h, "validityDate"))
        val_time = int(ec.codes_get(h, "validityTime"))
        msg_run_utc = _format_grib_date_time(data_date, data_time)
        msg_valid_utc = _format_grib_date_time(val_date, val_time)
        raw_end_step = ec.codes_get(h, "endStep")
        if isinstance(raw_end_step, str):
            step_str = raw_end_step.strip()
            if step_str.endswith("m"):
                mins = int(step_str[:-1])
                if mins % 60 != 0:
                    raise HRDPSIngestError(
                        "lead_mismatch",
                        f"GRIB2 endStep='{step_str}' is not a whole hour.",
                    )
                lead_hour = mins // 60
            elif step_str.endswith("s"):
                secs = int(step_str[:-1])
                if secs % 3600 != 0:
                    raise HRDPSIngestError(
                        "lead_mismatch",
                        f"GRIB2 endStep='{step_str}' is not a whole hour.",
                    )
                lead_hour = secs // 3600
            elif step_str.endswith("h"):
                lead_hour = int(step_str[:-1])
            else:
                lead_hour = int(step_str)
        else:
            lead_hour = int(raw_end_step)

        if run_utc is not None:
            exp_run = _normalize_utc(run_utc, "run_utc")
            if msg_run_utc != exp_run:
                raise HRDPSIngestError(
                    "run_mismatch",
                    f"GRIB2 run_utc '{msg_run_utc}' does not match expected '{exp_run}'.",
                )
        if expected_lead_hour is not None and lead_hour != int(expected_lead_hour):
            raise HRDPSIngestError(
                "lead_mismatch",
                f"GRIB2 endStep={lead_hour} does not match expected lead_hour={expected_lead_hour}.",
            )

        ni = int(ec.codes_get(h, "Ni"))
        nj = int(ec.codes_get(h, "Nj"))
        grid_type = str(ec.codes_get(h, "gridType"))
        if ni <= 0 or nj <= 0:
            raise HRDPSIngestError("invalid_geometry", f"Invalid GRIB2 grid dimensions Ni={ni}, Nj={nj}.")

        bitmap_present = int(ec.codes_get(h, "bitmapPresent"))
        missing_val = float(ec.codes_get(h, "missingValue"))

        raw_vals = np.asarray(ec.codes_get_values(h), dtype=np.float64)
        lats = np.asarray(ec.codes_get_array(h, "latitudes"), dtype=np.float64)
        lons = np.asarray(ec.codes_get_array(h, "longitudes"), dtype=np.float64)
        if raw_vals.size != ni * nj or lats.size != ni * nj or lons.size != ni * nj:
            raise HRDPSIngestError(
                "invalid_geometry",
                f"GRIB2 array length mismatch for Ni={ni}, Nj={nj}.",
            )

        work = raw_vals.copy()
        if bitmap_present != 0 or not math.isfinite(missing_val):
            work[work == missing_val] = np.nan
        work[~np.isfinite(work)] = np.nan

        grid_2d = work.reshape((nj, ni))
        lat_2d = lats.reshape((nj, ni))
        lon_2d = lons.reshape((nj, ni))
    finally:
        ec.codes_release(h)

    cropped, grid_meta, external_geom = crop_to_nl_bbox(grid_2d, lat_2d, lon_2d, bbox=bbox)
    grid_meta["source_grid_type"] = grid_type
    valid_count, nan_count = _validate_physical_range(cropped, spec)

    rec_s = _normalize_utc(received_utc, "received_utc")
    rel_s, rel_source = _resolve_release_utc(run_utc=msg_run_utc, received_utc=rec_s, release_utc=release_utc)
    eff_now = _normalize_utc(now_utc, "now_utc") if now_utc is not None else rec_s
    tier, expires_utc = _compute_tier_and_expiry(msg_valid_utc, msg_run_utc, eff_now)

    extra_meta: dict[str, Any] = {
        "backend": backend,
        "lead_hour": lead_hour,
        "decoder_units_raw": raw_units.strip(),
        "release_utc_source": rel_source,
        "valid_cell_count": valid_count,
        "nan_cell_count": nan_count,
        "is_all_nan": valid_count == 0,
        "source_grid_type": grid_type,
        "quality_flag": (
            "lead_time_0_cloud_missing"
            if spec.field == "total_cloud_cover" and lead_hour == 0 and nan_count > 0
            else ("all_missing" if valid_count == 0 else ("partial_missing" if nan_count > 0 else "ok"))
        ),
    }
    if spec.field == "total_cloud_cover" and lead_hour == 0 and nan_count > 0:
        extra_meta["lead_zero_cloud_nan"] = True
    if external_geom:
        extra_meta["_external_grid_geometry"] = external_geom

    eff_attr = provider_attribution or (
        HRDPS_CASPAR_ATTRIBUTION if backend == "caspar_local" else HRDPS_DATAMART_ATTRIBUTION
    )
    eff_lic = licence or (
        HRDPS_CASPAR_LICENCE if backend == "caspar_local" else HRDPS_DATAMART_LICENCE
    )

    return DecodedHRDPSSlice(
        field=spec.field,
        data=cropped,
        run_utc=msg_run_utc,
        release_utc=rel_s,
        received_utc=rec_s,
        valid_utc=msg_valid_utc,
        lead_hour=lead_hour,
        units=units,
        grid_id=grid_id,
        grid_meta=grid_meta,
        backend=backend,
        provider_attribution=eff_attr,
        licence=eff_lic,
        revision=revision,
        tier=tier,
        expires_utc=expires_utc,
        evidence_kind="provider",
        extra_meta=extra_meta,
    )


# ---------------------------------------------------------------------------
# Backend 1: Live MSC Datamart / HPFX GRIB2 (0–48 h, ~30-day rolling)
# ---------------------------------------------------------------------------


def _default_http_get(url: str, *, timeout_seconds: float = 30.0) -> bytes:
    """Lazy HTTP GET using httpx; never called during imports or offline tests."""
    import httpx  # type: ignore[import-untyped]

    with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return bytes(resp.content)


def _is_not_found(exc: BaseException) -> bool:
    return getattr(getattr(exc, "response", None), "status_code", None) == 404


def _shared_http_get() -> tuple[Callable[[str], bytes], Callable[[], None]]:
    """A getter that reuses connections, with a short connect timeout."""
    import httpx  # type: ignore[import-untyped]

    client = httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=True)

    def get(url: str) -> bytes:
        resp = client.get(url)
        resp.raise_for_status()
        return bytes(resp.content)

    return get, client.close


class MSCDatamartBackend:
    """Live ECCC MSC Datamart / HPFX GRIB2 backend (``0–48 h``, ~30-day rolling)."""

    backend_name = "msc_datamart"

    def __init__(
        self,
        *,
        base_urls: Sequence[str] = HRDPS_DATAMART_BASES,
        fetch_fn: Callable[[str], bytes] | None = None,
        retention_days: int = HRDPS_DATAMART_RETENTION_DAYS,
        bbox: Mapping[str, float] = NL_ISLAND_BBOX,
        grid_id: str = HRDPS_GRID_ID,
        revision: str = "r001",
    ) -> None:
        self.base_urls = tuple(base_urls)
        self._fetch_fn = fetch_fn or _default_http_get
        self.retention_days = int(retention_days)
        self.bbox = dict(bbox)
        self.grid_id = grid_id
        self.revision = revision
        self._failing: set[str] = set()  # mirrors that last failed other than by 404

    def supports_run(self, run_utc: str, *, now_utc: str) -> tuple[bool, CoverageGap | None]:
        run_dt = parse_rfc3339_instant(run_utc, "run_utc")
        now_dt = parse_rfc3339_instant(now_utc, "now_utc")
        oldest_dt = now_dt - timedelta(days=self.retention_days)
        if run_dt < oldest_dt:
            reason = (
                HRDPS_GAP_REASON_PRE_DYNAMICAL
                if run_dt < HRDPS_DYNAMICAL_START_DT
                else HRDPS_GAP_REASON_OUTSIDE_DATAMART
            )
            return False, CoverageGap(
                start_utc=_format_utc(run_dt),
                end_utc=_format_utc(run_dt),
                reason=reason,
                backend=self.backend_name,
                note=f"Run is older than MSC Datamart {self.retention_days}-day rolling window.",
            )
        if run_dt > now_dt:
            return False, CoverageGap(
                start_utc=_format_utc(run_dt),
                end_utc=_format_utc(run_dt),
                reason="run_in_future",
                backend=self.backend_name,
                note="Requested run initialization time is in the future.",
            )
        return True, None

    def _fetch_grib_with_mirrors(self, run_utc: str, field_name: str, lead_hour: int) -> bytes:
        last_exc: Exception | None = None
        not_found = False
        healthy = [base for base in self.base_urls if base not in self._failing]
        failing = [base for base in self.base_urls if base in self._failing]
        for bases in (healthy, failing):
            if not_found:
                break  # a working mirror does not have the file; leave the failing one alone
            for base in bases:
                url = build_datamart_url(run_utc, field_name, lead_hour, base_url=base)
                try:
                    payload = self._fetch_fn(url)
                except Exception as exc:
                    last_exc = exc
                    if _is_not_found(exc):
                        not_found = True
                    else:
                        self._failing.add(base)
                    continue
                self._failing.discard(base)
                return payload
        raise HRDPSIngestError(
            "not_published" if not_found else "fetch_failed",
            f"All MSC Datamart mirrors failed for {field_name} lead={lead_hour}: {last_exc}",
        )

    def fetch_run(
        self,
        run_utc: str,
        *,
        fields: Sequence[str] = DEFAULT_DATAMART_FIELDS,
        lead_hours: Sequence[int] = (0, 3, 6, 9, 12, 18, 24),
        now_utc: str,
        max_workers: int = DEFAULT_MAX_WORKERS,
        existing_keys: set[tuple[str, str, str]] | None = None,
    ) -> BackendFetchResult:
        workers = _validate_max_workers(max_workers)
        result = BackendFetchResult()
        supported, gap = self.supports_run(run_utc, now_utc=now_utc)
        if not supported:
            if gap is not None:
                result.gaps.append(gap)
            return result

        run_s = _normalize_utc(run_utc, "run_utc")
        run_dt = parse_rfc3339_instant(run_s, "run_utc")
        rec_s = _normalize_utc(now_utc, "now_utc")
        known = existing_keys or set()

        lead_tasks: list[tuple[int, list[str]]] = []
        for lead_hour in lead_hours:
            lh = int(lead_hour)
            valid_s = _format_utc(run_dt + timedelta(hours=lh))
            needed_fields = [f for f in fields if (f, run_s, valid_s) not in known]
            if needed_fields:
                lead_tasks.append((lh, needed_fields))

        def _fetch_one_lead(lh: int, needed_fields: Sequence[str]) -> tuple[list[DecodedHRDPSSlice], list[str], list[dict[str, str]]]:
            slices_out: list[DecodedHRDPSSlice] = []
            missing_out: list[str] = []
            errors_out: list[dict[str, str]] = []
            absent: Exception | None = None
            for field_name in needed_fields:
                spec = _resolve_field_spec(field_name)
                try:
                    if absent is not None:
                        raise absent  # the lead's first file is not there; do not ask for the rest
                    payload = self._fetch_grib_with_mirrors(run_s, field_name, lh)
                    slc = decode_hrdps_grib2(
                        payload,
                        field=field_name,
                        run_utc=run_s,
                        expected_lead_hour=lh,
                        received_utc=rec_s,
                        now_utc=rec_s,
                        bbox=self.bbox,
                        backend=self.backend_name,
                        revision=self.revision,
                        grid_id=self.grid_id,
                    )
                    slices_out.append(slc)
                except Exception as exc:
                    if field_name == needed_fields[0] and getattr(exc, "code", None) == "not_published":
                        absent = exc
                    if spec.optional:
                        missing_out.append(f"{field_name}@PT{lh:03d}H")
                        errors_out.append(
                            {
                                "backend": self.backend_name,
                                "run_utc": run_s,
                                "field": field_name,
                                "lead_hour": str(lh),
                                "code": getattr(exc, "code", "optional_field_unavailable"),
                                "message": str(exc)[:240],
                                "optional": "true",
                            }
                        )
                    else:
                        errors_out.append(
                            {
                                "backend": self.backend_name,
                                "run_utc": run_s,
                                "field": field_name,
                                "lead_hour": str(lh),
                                "code": getattr(exc, "code", "fetch_error"),
                                "message": str(exc)[:240],
                                "optional": "false",
                            }
                        )
            return slices_out, missing_out, errors_out

        # Workers ONLY perform HTTP fetch + GRIB2 decode + NL crop in memory.
        outcomes: list[tuple[list[DecodedHRDPSSlice], list[str], list[dict[str, str]]]] = []
        if workers == 1 or len(lead_tasks) <= 1:
            for lh, needed_fields in lead_tasks:
                outcomes.append(_fetch_one_lead(lh, needed_fields))
        else:
            with ThreadPoolExecutor(max_workers=min(workers, len(lead_tasks))) as pool:
                futures = [pool.submit(_fetch_one_lead, lh, needed_fields) for lh, needed_fields in lead_tasks]
                for fut in futures:
                    outcomes.append(fut.result())

        for slices_out, missing_out, errors_out in outcomes:
            result.slices.extend(slices_out)
            result.missing_fields.extend(missing_out)
            result.errors.extend(errors_out)
        return result


# ---------------------------------------------------------------------------
# Backend 2: Historical dynamical.org / Source Cooperative Zarr (2026-07-09+)
# ---------------------------------------------------------------------------


class _LazyRunVariables(Mapping[str, Any]):
    """Read each variable of one run at most once, covering all of its leads."""

    def __init__(self, names: Iterable[str], read: Callable[[str], dict[str, Any]]) -> None:
        self._names = frozenset(names)
        self._read = read
        self._entries: dict[str, dict[str, Any]] = {}
        self._failures: dict[str, Exception] = {}

    def __getitem__(self, name: str) -> dict[str, Any]:
        if name not in self._names:
            raise KeyError(name)
        if name in self._failures:
            raise self._failures[name]
        if name not in self._entries:
            try:
                self._entries[name] = self._read(name)
            except Exception as exc:
                # Without this, every lead would repeat the same failed download.
                self._failures[name] = exc
                raise
        return self._entries[name]

    def __contains__(self, name: object) -> bool:
        return name in self._names

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __len__(self) -> int:
        return len(self._names)


class DynamicalCatalogLoader:
    """Read runs from the ``dynamical.org`` ``eccc-hrdps-forecast`` Icechunk repository.

    The dataset is opened once per loader. One stored chunk holds every lead of
    a run, so a variable is read once for all leads, over the bbox window only.
    Rows are returned south to north to match MSC Datamart GRIB2. Both backends
    share one grid geometry record, so their row order must agree.
    """

    def __init__(
        self,
        *,
        open_dataset: Callable[[], Any] | None = None,
        bbox: Mapping[str, float] = NL_ISLAND_BBOX,
    ) -> None:
        self._open_dataset = open_dataset
        self._bbox = dict(bbox)
        self._opened: dict[str, Any] | None = None

    def check_ready(self) -> None:
        """Raise ``dynamical_deps_unavailable`` if the packages cannot be imported (no network)."""
        if self._open_dataset is not None:
            return
        try:
            import dynamical_catalog  # type: ignore[import-untyped]  # noqa: F401
            import xarray  # type: ignore[import-untyped]  # noqa: F401
        except ImportError as exc:
            raise HRDPSIngestError(
                "dynamical_deps_unavailable",
                f"Reading {HRDPS_DYNAMICAL_CATALOG_ID} from dynamical.org needs the dynamical-catalog "
                f"package on Python 3.12+ ({exc}). Re-run with 'uv run --with dynamical-catalog ...'.",
            ) from exc

    def _open(self) -> dict[str, Any]:
        if self._opened is not None:
            return self._opened
        self.check_ready()
        if self._open_dataset is not None:
            ds = self._open_dataset()
        else:
            import dynamical_catalog  # type: ignore[import-untyped]

            # Resolves the repository location from STAC on every open.
            ds = dynamical_catalog.open(HRDPS_DYNAMICAL_CATALOG_ID, chunks=None)

        lat = np.asarray(ds["latitude"].values, dtype=np.float64)
        lon = _normalize_lon_180(ds["longitude"].values)
        if lat.ndim != 2 or lat.shape != lon.shape:
            raise HRDPSIngestError(
                "invalid_coordinates",
                f"Expected matching 2D latitude/longitude; got {lat.shape} and {lon.shape}.",
            )
        inside = (
            (lat >= float(self._bbox["lat_min"]))
            & (lat <= float(self._bbox["lat_max"]))
            & (lon >= float(self._bbox["lon_min"]))
            & (lon <= float(self._bbox["lon_max"]))
        )
        rows, cols = np.nonzero(inside)
        if rows.size == 0:
            raise HRDPSIngestError("empty_crop", "No dataset grid points fall inside the bbox.")
        r0, r1 = int(rows.min()), int(rows.max()) + 1
        c0, c1 = int(cols.min()), int(cols.max()) + 1
        north_up = bool(lat[0, c0] > lat[-1, c0])
        step = -1 if north_up else 1
        self._opened = {
            "ds": ds,
            "window": {"y": slice(r0, r1), "x": slice(c0, c1)},
            "step": step,
            "lat": lat[r0:r1, c0:c1][::step].copy(),
            "lon": lon[r0:r1, c0:c1][::step].copy(),
            "row_offset": lat.shape[0] - r1 if north_up else r0,
            "col_offset": c0,
            "init_times": np.asarray(ds["init_time"].values).astype("datetime64[s]"),
            "lead_hours": [
                int(v) for v in np.asarray(ds["lead_time"].values).astype("timedelta64[h]").astype(np.int64)
            ],
        }
        return self._opened

    def __call__(self, run_utc: str) -> Mapping[str, Any]:
        opened = self._open()
        ds = opened["ds"]
        run_np = np.datetime64(parse_rfc3339_instant(run_utc, "run_utc").replace(tzinfo=None), "s")
        matches = np.flatnonzero(opened["init_times"] == run_np)
        if matches.size == 0:
            raise HRDPSIngestError(
                HRDPS_GAP_REASON_DYNAMICAL_RUN_ABSENT,
                f"Run is not in the {HRDPS_DYNAMICAL_CATALOG_ID} dataset.",
            )
        run_idx = int(matches[0])

        def _read(name: str) -> dict[str, Any]:
            da = ds[name]
            values = np.asarray(da.isel(init_time=run_idx, **opened["window"]).values, dtype=np.float32)
            return {"data": values[:, :: opened["step"], :], "units": str(da.attrs.get("units", ""))}

        return {
            "lead_hours": opened["lead_hours"],
            "lat": opened["lat"],
            "lon": opened["lon"],
            "row_offset": opened["row_offset"],
            "col_offset": opened["col_offset"],
            "variables": _LazyRunVariables((str(v) for v in ds.data_vars), _read),
        }


def _dataset_has_variable(dataset: Mapping[str, Any], var_name: str) -> bool:
    if hasattr(dataset, "data_vars"):
        return var_name in dataset.data_vars
    variables = dataset.get("variables")
    return isinstance(variables, Mapping) and var_name in variables


def _to_kelvin_if_celsius(data: np.ndarray, units: str, field_name: str) -> tuple[np.ndarray, str]:
    """Convert Celsius temperatures to the archive's kelvin; leave other units unchanged."""
    if field_name == "temperature_2m" and units.strip() in ("degree_Celsius", "degrees_Celsius", "degC", "celsius"):
        return data + np.float32(273.15), "K"
    return data, units


def _extract_zarr_field_entry(
    dataset: Mapping[str, Any],
    var_name: str,
    lead_hour: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, str, str | None] | None:
    """Extract ``(data_2d, lat, lon, units, release_utc)`` from a dict or xarray-like object."""
    if hasattr(dataset, "data_vars"):
        if var_name not in dataset.data_vars:
            return None
        da = dataset[var_name]
        if "lead_time" in da.dims:
            da = da.sel(lead_time=np.timedelta64(int(lead_hour), "h"))
        data_2d = np.asarray(da.values, dtype=np.float32)
        lat = np.asarray(dataset["latitude"].values if "latitude" in dataset else dataset["lat"].values, dtype=np.float64)
        lon = np.asarray(dataset["longitude"].values if "longitude" in dataset else dataset["lon"].values, dtype=np.float64)
        units = str(da.attrs.get("units", ""))
        rel_val = dataset.attrs.get("release_utc") if hasattr(dataset, "attrs") else None
        return data_2d, lat, lon, units, (str(rel_val) if rel_val else None)

    variables = dataset.get("variables")
    if not isinstance(variables, Mapping) or var_name not in variables:
        return None
    entry = variables[var_name]
    lead_hours = list(dataset.get("lead_hours", []))
    if lead_hours:
        try:
            lead_idx = lead_hours.index(int(lead_hour))
        except ValueError:
            return None
        arr_full = np.asarray(entry["data"], dtype=np.float32)
        data_2d = arr_full[lead_idx]
    else:
        data_2d = np.asarray(entry["data"], dtype=np.float32)
    lat = np.asarray(dataset["lat"], dtype=np.float64)
    lon = np.asarray(dataset["lon"], dtype=np.float64)
    units = str(entry.get("units", ""))
    rel_val = dataset.get("release_utc")
    return data_2d, lat, lon, units, (str(rel_val) if rel_val else None)


class DynamicalZarrBackend:
    """Historical ``dynamical.org`` / Source Cooperative HRDPS Zarr backend (``2026-07-09+``)."""

    backend_name = "dynamical_zarr"

    def __init__(
        self,
        *,
        dataset_loader: Callable[[str], Mapping[str, Any]] | None = None,
        bbox: Mapping[str, float] = NL_ISLAND_BBOX,
        grid_id: str = HRDPS_GRID_ID,
        revision: str = "r001",
    ) -> None:
        self._dataset_loader = dataset_loader or DynamicalCatalogLoader(bbox=bbox)
        self.bbox = dict(bbox)
        self.grid_id = grid_id
        self.revision = revision

    def check_ready(self) -> None:
        """Raise when the loader cannot work in this environment, before any run is fetched."""
        check = getattr(self._dataset_loader, "check_ready", None)
        if callable(check):
            check()

    def supports_run(self, run_utc: str, *, now_utc: str) -> tuple[bool, CoverageGap | None]:
        run_dt = parse_rfc3339_instant(run_utc, "run_utc")
        now_dt = parse_rfc3339_instant(now_utc, "now_utc")
        if run_dt < HRDPS_DYNAMICAL_START_DT:
            return False, CoverageGap(
                start_utc=_format_utc(run_dt),
                end_utc=_format_utc(run_dt),
                reason=HRDPS_GAP_REASON_PRE_DYNAMICAL,
                backend=self.backend_name,
                note=(
                    "dynamical.org eccc-hrdps-forecast archive starts 2026-07-09T00:00:00Z; "
                    "earlier dates are explicitly unavailable unless local CaSPAr files are supplied."
                ),
            )
        if run_dt > now_dt:
            return False, CoverageGap(
                start_utc=_format_utc(run_dt),
                end_utc=_format_utc(run_dt),
                reason="run_in_future",
                backend=self.backend_name,
                note="Requested run initialization time is in the future.",
            )
        return True, None

    def fetch_run(
        self,
        run_utc: str,
        *,
        fields: Sequence[str] = DEFAULT_DYNAMICAL_FIELDS,
        lead_hours: Sequence[int] = tuple(range(0, 25)),
        now_utc: str,
    ) -> BackendFetchResult:
        result = BackendFetchResult()
        supported, gap = self.supports_run(run_utc, now_utc=now_utc)
        if not supported:
            if gap is not None:
                result.gaps.append(gap)
            return result

        run_s = _normalize_utc(run_utc, "run_utc")
        run_dt = parse_rfc3339_instant(run_s, "run_utc")
        rec_s = _normalize_utc(now_utc, "now_utc")
        rec_dt = parse_rfc3339_instant(rec_s, "now_utc")
        is_retrospective = (rec_dt - run_dt) > timedelta(hours=RETROSPECTIVE_DELAY_HOURS)

        try:
            dataset = self._dataset_loader(run_s)
        except Exception as exc:
            if getattr(exc, "code", None) == HRDPS_GAP_REASON_DYNAMICAL_RUN_ABSENT:
                result.gaps.append(
                    CoverageGap(
                        start_utc=run_s,
                        end_utc=run_s,
                        reason=HRDPS_GAP_REASON_DYNAMICAL_RUN_ABSENT,
                        backend=self.backend_name,
                        note=str(exc)[:240],
                    )
                )
                return result
            result.errors.append(
                {
                    "backend": self.backend_name,
                    "run_utc": run_s,
                    "field": "*",
                    "lead_hour": "*",
                    "code": getattr(exc, "code", "zarr_open_failed"),
                    "message": str(exc)[:240],
                    "optional": "false",
                }
            )
            return result

        want_set = set(fields)
        # Every slice of a run has the same grid. Holding one copy saves hundreds of MB.
        run_geom: dict[str, Any] = {}
        # Use the provider's wind speed when published; otherwise derive it from u/v.
        need_uv_for_speed = "wind_speed_10m" in want_set and not _dataset_has_variable(dataset, "wind_speed_10m")

        for lead_hour in lead_hours:
            lh = int(lead_hour)
            valid_s = _format_utc(run_dt + timedelta(hours=lh))
            tier, expires_utc = _compute_tier_and_expiry(valid_s, run_s, rec_s)
            u_crop: np.ndarray | None = None
            v_crop: np.ndarray | None = None
            uv_grid_meta: dict[str, Any] | None = None
            uv_ext_geom: dict[str, Any] = {}
            uv_rel_s: str | None = None
            uv_rel_src = "unknown_conservative_received"

            ordered_fields = list(fields)
            # Ensure u/v are processed before derived wind_speed_10m.
            if need_uv_for_speed:
                for comp in ("wind_u_10m", "wind_v_10m"):
                    if comp not in ordered_fields:
                        ordered_fields.insert(0, comp)

            for field_name in ordered_fields:
                spec = _resolve_field_spec(field_name)
                if field_name == "wind_speed_10m" and need_uv_for_speed:
                    if u_crop is None or v_crop is None or uv_grid_meta is None:
                        result.missing_fields.append(f"wind_speed_10m@PT{lh:03d}H")
                        continue
                    # Preserve NaN honestly wherever either component is missing.
                    speed = np.full(u_crop.shape, np.nan, dtype=np.float32)
                    both_valid = np.isfinite(u_crop) & np.isfinite(v_crop)
                    if np.any(both_valid):
                        speed[both_valid] = np.hypot(u_crop[both_valid], v_crop[both_valid]).astype(np.float32)
                    valid_count, nan_count = _validate_physical_range(speed, spec)
                    extra_meta: dict[str, Any] = {
                        "backend": self.backend_name,
                        "lead_hour": lh,
                        "derived_from": ["wind_u_10m", "wind_v_10m"],
                        "retrospective_backfill": is_retrospective,
                        "release_utc_source": uv_rel_src,
                        "valid_cell_count": valid_count,
                        "nan_cell_count": nan_count,
                        "is_all_nan": valid_count == 0,
                        "quality_flag": "all_missing" if valid_count == 0 else ("partial_missing" if nan_count > 0 else "ok"),
                    }
                    if uv_ext_geom:
                        extra_meta["_external_grid_geometry"] = uv_ext_geom
                    result.slices.append(
                        DecodedHRDPSSlice(
                            field="wind_speed_10m",
                            data=speed,
                            run_utc=run_s,
                            release_utc=uv_rel_s or rec_s,
                            received_utc=rec_s,
                            valid_utc=valid_s,
                            lead_hour=lh,
                            units=spec.units,
                            grid_id=self.grid_id,
                            grid_meta=dict(uv_grid_meta),
                            backend=self.backend_name,
                            provider_attribution=HRDPS_DYNAMICAL_ATTRIBUTION,
                            licence=HRDPS_DYNAMICAL_LICENCE,
                            revision=self.revision,
                            tier=tier,
                            expires_utc=expires_utc,
                            evidence_kind="provider",
                            extra_meta=extra_meta,
                        )
                    )
                    continue

                if spec.dynamical_var is None:
                    result.missing_fields.append(f"{field_name}@PT{lh:03d}H")
                    continue

                try:
                    extracted = _extract_zarr_field_entry(dataset, spec.dynamical_var, lh)
                    if extracted is None:
                        result.missing_fields.append(f"{field_name}@PT{lh:03d}H")
                        continue
                    data_2d, lat, lon, raw_units, raw_rel = extracted
                    data_2d, converted_units = _to_kelvin_if_celsius(data_2d, raw_units, field_name)
                    units = _canonical_unit(converted_units, field_name)
                    cropped, grid_meta, external_geom = crop_to_nl_bbox(data_2d, lat, lon, bbox=self.bbox)
                    run_geom = run_geom or external_geom
                    external_geom = run_geom
                    if "row_offset" in dataset:
                        # The loader already cropped; keep bounds relative to the full grid.
                        bounds = grid_meta["crop_bounds"]
                        for key, offset in (("r", "row_offset"), ("c", "col_offset")):
                            bounds[f"{key}0"] += int(dataset[offset])
                            bounds[f"{key}1"] += int(dataset[offset])
                    valid_count, nan_count = _validate_physical_range(cropped, spec)
                    rel_s, rel_source = _resolve_release_utc(
                        run_utc=run_s, received_utc=rec_s, release_utc=raw_rel
                    )
                    if field_name == "wind_u_10m":
                        u_crop = cropped
                        uv_grid_meta = grid_meta
                        uv_ext_geom = external_geom
                        uv_rel_s = rel_s
                        uv_rel_src = rel_source
                    elif field_name == "wind_v_10m":
                        v_crop = cropped
                        if uv_grid_meta is None:
                            uv_grid_meta = grid_meta
                            uv_ext_geom = external_geom
                            uv_rel_s = rel_s
                            uv_rel_src = rel_source

                    # Do not write wind_u/wind_v if caller only asked for wind_speed_10m.
                    if field_name not in want_set:
                        continue

                    extra_meta = {
                        "backend": self.backend_name,
                        "source_variable": spec.dynamical_var,
                        "source_units": raw_units,
                        "lead_hour": lh,
                        "retrospective_backfill": is_retrospective,
                        "release_utc_source": rel_source,
                        "valid_cell_count": valid_count,
                        "nan_cell_count": nan_count,
                        "is_all_nan": valid_count == 0,
                        "quality_flag": (
                            "lead_time_0_cloud_missing"
                            if field_name == "total_cloud_cover" and lh == 0 and nan_count > 0
                            else ("all_missing" if valid_count == 0 else ("partial_missing" if nan_count > 0 else "ok"))
                        ),
                    }
                    if field_name == "total_cloud_cover" and lh == 0 and nan_count > 0:
                        extra_meta["lead_zero_cloud_nan"] = True
                    if external_geom:
                        extra_meta["_external_grid_geometry"] = external_geom

                    result.slices.append(
                        DecodedHRDPSSlice(
                            field=field_name,
                            data=cropped,
                            run_utc=run_s,
                            release_utc=rel_s,
                            received_utc=rec_s,
                            valid_utc=valid_s,
                            lead_hour=lh,
                            units=units,
                            grid_id=self.grid_id,
                            grid_meta=grid_meta,
                            backend=self.backend_name,
                            provider_attribution=HRDPS_DYNAMICAL_ATTRIBUTION,
                            licence=HRDPS_DYNAMICAL_LICENCE,
                            revision=self.revision,
                            tier=tier,
                            expires_utc=expires_utc,
                            evidence_kind="provider",
                            extra_meta=extra_meta,
                        )
                    )
                except Exception as exc:
                    result.errors.append(
                        {
                            "backend": self.backend_name,
                            "run_utc": run_s,
                            "field": field_name,
                            "lead_hour": str(lh),
                            "code": getattr(exc, "code", "zarr_decode_error"),
                            "message": str(exc)[:240],
                            "optional": "true" if spec.optional else "false",
                        }
                    )
        # A run can be indexed before it holds data. Cloud at lead 0 is always missing, so ignore it.
        expected = [slc for slc in result.slices if (slc.field, slc.lead_hour) != ("total_cloud_cover", 0)]
        if expected and not result.errors and all(slc.extra_meta["is_all_nan"] for slc in expected):
            result.slices.clear()
            result.gaps.append(
                CoverageGap(
                    start_utc=run_s,
                    end_utc=run_s,
                    reason=HRDPS_GAP_REASON_DYNAMICAL_RUN_ABSENT,
                    backend=self.backend_name,
                    note=f"Run is indexed in {HRDPS_DYNAMICAL_CATALOG_ID} but every requested value is missing.",
                )
            )
        return result


# ---------------------------------------------------------------------------
# Backend 3: Optional local CaSPAr NetCDF / GRIB2 importer (2025-12 -> 2026-07-08)
# ---------------------------------------------------------------------------

_CASPAR_TS_RE = re.compile(r"(\d{4})(\d{2})(\d{2})[_T-]?(\d{2})")


def _infer_caspar_field(path: Path) -> str | None:
    stem_upper = path.stem.upper()
    tokens = re.split(r"[^A-Z0-9]+", stem_upper)
    for tok in tokens:
        if tok in _CASPAR_FILENAME_VAR_MAP:
            return _CASPAR_FILENAME_VAR_MAP[tok]
    for key, canonical in _CASPAR_FILENAME_VAR_MAP.items():
        if key in stem_upper:
            return canonical
    return None


def _default_netcdf_loader(path: Path) -> Mapping[str, Any]:
    """Lazy NetCDF loader for user-supplied local CaSPAr files."""
    try:
        import xarray as xr  # type: ignore[import-untyped]
    except ImportError as exc:
        raise HRDPSIngestError(
            "netcdf_unavailable",
            "xarray/netCDF4 is required to import local CaSPAr NetCDF files (or supply GRIB2 files / nc_loader).",
        ) from exc
    return xr.open_dataset(path)


class LocalCaSPArBackend:
    """Optional local CaSPAr NetCDF/GRIB2 importer for pre-``2026-07-09`` dates.

    Never performs network calls and never synthesizes missing dates: uncovered
    historical intervals are always reported explicitly as
    ``CoverageGap(reason="hrdps_archive_starts_2026_07_09")``.
    """

    backend_name = "caspar_local"

    def __init__(
        self,
        local_dir: str | Path | None = None,
        *,
        nc_loader: Callable[[Path], Mapping[str, Any]] | None = None,
        bbox: Mapping[str, float] = NL_ISLAND_BBOX,
        grid_id: str = HRDPS_GRID_ID,
        revision: str = "r001",
    ) -> None:
        self.local_dir = Path(local_dir).expanduser().resolve() if local_dir is not None else None
        self._nc_loader = nc_loader or _default_netcdf_loader
        self.bbox = dict(bbox)
        self.grid_id = grid_id
        self.revision = revision

    def _list_matching_files(self, run_utc: str) -> list[Path]:
        if self.local_dir is None or not self.local_dir.exists():
            return []
        dt = parse_rfc3339_instant(run_utc, "run_utc")
        compact = dt.strftime("%Y%m%d")
        compact_hh = dt.strftime("%Y%m%d%H")
        iso_hh = dt.strftime("%Y%m%dT%H")
        out: list[Path] = []
        for path in sorted(self.local_dir.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in (".grib2", ".grb2", ".nc", ".nc4"):
                continue
            name = path.name
            if compact_hh in name or iso_hh in name or f"{compact}_{dt.hour:02d}" in name:
                out.append(path)
        return out

    def supports_run(self, run_utc: str, *, now_utc: str) -> tuple[bool, CoverageGap | None]:
        _ = now_utc
        run_dt = parse_rfc3339_instant(run_utc, "run_utc")
        matches = self._list_matching_files(run_utc)
        if matches:
            return True, None
        reason = (
            HRDPS_GAP_REASON_PRE_DYNAMICAL
            if run_dt < HRDPS_DYNAMICAL_START_DT
            else HRDPS_GAP_REASON_NO_LOCAL_CASPAR
        )
        return False, CoverageGap(
            start_utc=_format_utc(run_dt),
            end_utc=_format_utc(run_dt),
            reason=reason,
            backend=self.backend_name,
            note=(
                "No local CaSPAr file found for this run; pre-2026-07-09 HRDPS dates "
                "remain explicitly unavailable."
            ),
        )

    def fetch_run(
        self,
        run_utc: str,
        *,
        fields: Sequence[str] = DEFAULT_CORE_FIELDS,
        lead_hours: Sequence[int] = tuple(range(0, 25)),
        now_utc: str,
    ) -> BackendFetchResult:
        result = BackendFetchResult()
        supported, gap = self.supports_run(run_utc, now_utc=now_utc)
        if not supported:
            if gap is not None:
                result.gaps.append(gap)
            return result

        run_s = _normalize_utc(run_utc, "run_utc")
        run_dt = parse_rfc3339_instant(run_s, "run_utc")
        rec_s = _normalize_utc(now_utc, "now_utc")
        want_fields = set(fields)
        want_leads = {int(h) for h in lead_hours}

        for path in self._list_matching_files(run_s):
            suffix = path.suffix.lower()
            field_guess = _infer_caspar_field(path)
            if field_guess is not None and field_guess not in want_fields:
                continue
            if suffix in (".grib2", ".grb2"):
                if field_guess is None:
                    continue
                try:
                    payload = path.read_bytes()
                    slc = decode_hrdps_grib2(
                        payload,
                        field=field_guess,
                        run_utc=run_s,
                        received_utc=rec_s,
                        now_utc=rec_s,
                        bbox=self.bbox,
                        backend=self.backend_name,
                        revision=self.revision,
                        provider_attribution=HRDPS_CASPAR_ATTRIBUTION,
                        licence=HRDPS_CASPAR_LICENCE,
                        grid_id=self.grid_id,
                    )
                    if slc.lead_hour in want_leads:
                        slc.extra_meta["caspar_file_kind"] = "grib2"
                        slc.extra_meta["retrospective_backfill"] = True
                        result.slices.append(slc)
                except Exception as exc:
                    result.errors.append(
                        {
                            "backend": self.backend_name,
                            "run_utc": run_s,
                            "field": field_guess,
                            "lead_hour": "*",
                            "code": getattr(exc, "code", "caspar_grib_error"),
                            "message": str(exc)[:240],
                            "optional": "false",
                        }
                    )
            else:
                try:
                    ds = self._nc_loader(path)
                except Exception as exc:
                    result.errors.append(
                        {
                            "backend": self.backend_name,
                            "run_utc": run_s,
                            "field": field_guess or "*",
                            "lead_hour": "*",
                            "code": getattr(exc, "code", "caspar_nc_error"),
                            "message": str(exc)[:240],
                            "optional": "false",
                        }
                    )
                    continue
                for lh in sorted(want_leads):
                    valid_s = _format_utc(run_dt + timedelta(hours=lh))
                    for field_name in sorted(want_fields):
                        spec = _resolve_field_spec(field_name)
                        candidate_names = [
                            spec.dynamical_var or "",
                            spec.datamart_var,
                            field_name,
                        ]
                        extracted = None
                        for cname in candidate_names:
                            if not cname:
                                continue
                            extracted = _extract_zarr_field_entry(ds, cname, lh)
                            if extracted is not None:
                                break
                        if extracted is None:
                            continue
                        try:
                            data_2d, lat, lon, raw_units, raw_rel = extracted
                            units = _canonical_unit(raw_units, field_name)
                            cropped, grid_meta, external_geom = crop_to_nl_bbox(data_2d, lat, lon, bbox=self.bbox)
                            valid_count, nan_count = _validate_physical_range(cropped, spec)
                            rel_s, rel_source = _resolve_release_utc(
                                run_utc=run_s, received_utc=rec_s, release_utc=raw_rel
                            )
                            extra_meta: dict[str, Any] = {
                                "backend": self.backend_name,
                                "caspar_file_kind": "netcdf",
                                "lead_hour": lh,
                                "retrospective_backfill": True,
                                "release_utc_source": rel_source,
                                "valid_cell_count": valid_count,
                                "nan_cell_count": nan_count,
                                "is_all_nan": valid_count == 0,
                                "quality_flag": "all_missing" if valid_count == 0 else ("partial_missing" if nan_count > 0 else "ok"),
                            }
                            if external_geom:
                                extra_meta["_external_grid_geometry"] = external_geom
                            result.slices.append(
                                DecodedHRDPSSlice(
                                    field=field_name,
                                    data=cropped,
                                    run_utc=run_s,
                                    release_utc=rel_s,
                                    received_utc=rec_s,
                                    valid_utc=valid_s,
                                    lead_hour=lh,
                                    units=units,
                                    grid_id=self.grid_id,
                                    grid_meta=grid_meta,
                                    backend=self.backend_name,
                                    provider_attribution=HRDPS_CASPAR_ATTRIBUTION,
                                    licence=HRDPS_CASPAR_LICENCE,
                                    revision=self.revision,
                                    tier="historical_archive",
                                    expires_utc=None,
                                    evidence_kind="provider",
                                    extra_meta=extra_meta,
                                )
                            )
                        except Exception as exc:
                            result.errors.append(
                                {
                                    "backend": self.backend_name,
                                    "run_utc": run_s,
                                    "field": field_name,
                                    "lead_hour": str(lh),
                                    "code": getattr(exc, "code", "caspar_decode_error"),
                                    "message": str(exc)[:240],
                                    "optional": "true" if spec.optional else "false",
                                }
                            )
        return result


# ---------------------------------------------------------------------------
# NLArchive writer, resumable sync_once(), and Wave 3 point-series reader
# ---------------------------------------------------------------------------


def _ensure_grid_geometry(
    archive: NLArchive,
    slc: DecodedHRDPSSlice,
    base_id: str,
    payload: Mapping[str, Any],
    cache: dict[str, Any],
) -> str:
    """Return the entity id whose archived record holds exactly ``payload``, adding it once.

    The id carries the payload's SHA-256, so a later pass or another run reuses the
    record whatever its receipt time, and different coordinates (another backend,
    a changed provider grid) get a record of their own.
    """
    for geom_id, known in cache.items():
        if geom_id.startswith(f"{base_id}:") and known == payload:
            return geom_id
    sha = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    geom_id = f"{base_id}:{sha[:16]}"

    def stored() -> bool:
        records = archive.list_json_records(
            HRDPS_SOURCE_ID, record_type=HRDPS_GEOMETRY_RECORD_TYPE, entity_id=geom_id
        )
        return any(record.raw_sha256 == sha for record in records)

    if not stored():
        try:
            archive.put_json_record(
                source=HRDPS_SOURCE_ID,
                record_type=HRDPS_GEOMETRY_RECORD_TYPE,
                entity_id=geom_id,
                payload=payload,
                run_utc=slc.run_utc,
                release_utc=slc.release_utc,
                received_utc=slc.received_utc,
                valid_utc=slc.run_utc,
                revision=slc.revision,
                snapshot_role="latest_valid",
                evidence_kind="provider",
                tier="historical_archive",
                expires_utc=None,
                provider_attribution=slc.provider_attribution,
                licence=slc.licence,
                units="degrees",
            )
        except ArchiveValidationError as exc:
            # Another writer may have stored the same coordinates since the check.
            if exc.code != "immutable_conflict" or not stored():
                raise
    cache[geom_id] = payload
    return geom_id


def write_hrdps_slice(
    archive: NLArchive,
    slc: DecodedHRDPSSlice,
    *,
    geometry_cache: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Quantize and append one :class:`DecodedHRDPSSlice` into ``archive``."""
    spec = _resolve_field_spec(slc.field)
    units = _canonical_unit(slc.units, slc.field)
    arr = np.asarray(slc.data, dtype=np.float32)
    if arr.ndim != 2:
        raise HRDPSIngestError("invalid_shape", f"Expected 2D slice for '{slc.field}', got {arr.shape}.")
    valid_count, nan_count = _validate_physical_range(arr, spec)

    role = snapshot_role_for_run(slc.run_utc)
    extra_meta = dict(slc.extra_meta)
    external_geom = extra_meta.pop("_external_grid_geometry", None)
    if external_geom:
        base_id = _geometry_entity_id(slc.grid_id, (int(arr.shape[0]), int(arr.shape[1])))
        extra_meta["grid_geometry_entity_id"] = _ensure_grid_geometry(
            archive, slc, base_id, external_geom, {} if geometry_cache is None else geometry_cache
        )

    extra_meta.setdefault("backend", slc.backend)
    extra_meta.setdefault("lead_hour", int(slc.lead_hour))
    extra_meta["valid_cell_count"] = valid_count
    extra_meta["nan_cell_count"] = nan_count
    extra_meta["is_all_nan"] = valid_count == 0
    if slc.field == "total_cloud_cover" and int(slc.lead_hour) == 0 and nan_count > 0:
        extra_meta["lead_zero_cloud_nan"] = True
        extra_meta["quality_flag"] = "lead_time_0_cloud_missing"
    _check_no_private_coords(extra_meta, "extra_meta.")

    return archive.put_grid_slice(
        source=HRDPS_SOURCE_ID,
        field=slc.field,
        array=arr,
        run_utc=slc.run_utc,
        release_utc=slc.release_utc,
        received_utc=slc.received_utc,
        valid_utc=slc.valid_utc,
        expires_utc=slc.expires_utc,
        revision=slc.revision,
        snapshot_role=role,
        evidence_kind=slc.evidence_kind,
        tier=slc.tier,
        grid_id=slc.grid_id,
        units=units,
        provider_attribution=slc.provider_attribution,
        licence=slc.licence,
        grid_meta=slc.grid_meta,
        extra_meta=extra_meta,
        dtype=spec.dtype,
        scale=spec.scale,
        offset=spec.offset,
        nodata=spec.nodata,
    )


def _merge_gaps(gaps: Sequence[CoverageGap]) -> list[dict[str, Any]]:
    dedup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for g in gaps:
        key = (g.start_utc, g.end_utc, g.reason)
        if key not in dedup:
            dedup[key] = g.to_dict()
    return sorted(dedup.values(), key=lambda d: (d["start_utc"], d["end_utc"], d["reason"]))


def _select_default_backends(
    *,
    caspar_dir: str | Path | None = None,
) -> list[HRDPSBackend]:
    backends: list[HRDPSBackend] = [
        MSCDatamartBackend(),
        DynamicalZarrBackend(),
    ]
    if caspar_dir is not None:
        backends.append(LocalCaSPArBackend(caspar_dir))
    return backends


def sync_once(
    archive: NLArchive,
    *,
    start_utc: str | None = None,
    end_utc: str | None = None,
    run_utcs: Sequence[str] | None = None,
    fields: Sequence[str] | None = None,
    lead_hours: Sequence[int] = tuple(range(0, 25)),
    backends: Sequence[HRDPSBackend] | None = None,
    now_utc: str | None = None,
    max_runs: int | None = None,
    caspar_dir: str | Path | None = None,
    resume: bool = True,
    max_workers: int = DEFAULT_MAX_WORKERS,
) -> dict[str, Any]:
    """Run one resumable, checkpointed HRDPS sync pass into ``archive``.

    Designed as a direct hook for Wave 3's ``SyncManager`` as well as the CLI.
    Default configuration targets ``$0`` anonymous public sources only.
    """
    workers = _validate_max_workers(max_workers)
    now_s = (
        _normalize_utc(now_utc, "now_utc")
        if now_utc is not None
        else _format_utc(datetime.now(timezone.utc))
    )
    now_dt = parse_rfc3339_instant(now_s, "now_utc")

    if run_utcs is not None:
        planned_runs = sorted({_normalize_utc(r, "run_utc") for r in run_utcs})
    else:
        eff_end = _normalize_utc(end_utc, "end_utc") if end_utc is not None else now_s
        if start_utc is not None:
            eff_start = _normalize_utc(start_utc, "start_utc")
        else:
            # Default rolling catch-up: last 24h when no explicit window is provided.
            eff_start = _format_utc(now_dt - timedelta(hours=24))
        planned_runs = enumerate_synoptic_runs(eff_start, eff_end)

    active_backends = list(backends) if backends is not None else _select_default_backends(caspar_dir=caspar_dir)

    checkpoint = archive.get_sync_checkpoint(HRDPS_SOURCE_ID) if resume else None
    completed_runs: set[str] = set()
    if checkpoint is not None and isinstance(checkpoint.cursor.get("completed_runs"), list):
        completed_runs = {str(r) for r in checkpoint.cursor["completed_runs"]}
    existing_keys = _existing_grid_keys(archive, HRDPS_SOURCE_ID, fields=fields) if resume else set()

    geometry_cache: dict[str, Any] = {}
    runs_processed = 0
    runs_skipped_resumed = 0
    slices_written = 0
    slices_deduplicated = 0
    bytes_written = 0
    all_gaps: list[CoverageGap] = []
    all_errors: list[dict[str, str]] = []
    missing_fields: list[str] = []
    last_run_utc: str | None = checkpoint.last_run_utc if checkpoint else None
    last_valid_utc: str | None = checkpoint.last_valid_utc if checkpoint else None
    last_success_utc: str | None = checkpoint.last_success_utc if checkpoint else None
    covered_pre_boundary: list[str] = []

    if planned_runs:
        all_gaps.extend(
            compute_coverage_gaps(
                planned_runs[0],
                planned_runs[-1],
                covered_run_utcs=list(completed_runs),
            )
        )

    # Clear pre-boundary coarse gap later only if actual pre-boundary runs succeed.
    coarse_gap_replaced = False
    successful_pre_boundary_runs: set[str] = {
        r for r in completed_runs if parse_rfc3339_instant(r, "run_utc") < HRDPS_DYNAMICAL_START_DT
    }

    def _choose_backend(run_utc: str) -> tuple[HRDPSBackend | None, list[CoverageGap]]:
        rejected: list[CoverageGap] = []
        for backend in active_backends:
            ok, gap = backend.supports_run(run_utc, now_utc=now_s)
            if ok:
                return backend, rejected
            if gap is not None:
                rejected.append(gap)
        return None, rejected

    # Report a backend that cannot run here once, before fetching, and skip only its runs.
    blocked_runs: set[str] = set()
    pending_by_backend: dict[int, tuple[HRDPSBackend, list[str]]] = {}
    for run_s in planned_runs:
        if resume and run_s in completed_runs:
            continue
        candidate, _ = _choose_backend(run_s)
        if candidate is not None:
            pending_by_backend.setdefault(id(candidate), (candidate, []))[1].append(run_s)
    for candidate, pending in pending_by_backend.values():
        check_ready = getattr(candidate, "check_ready", None)
        if not callable(check_ready):
            continue
        try:
            check_ready()
        except HRDPSIngestError as exc:
            blocked_runs.update(pending)
            message = f"{len(pending)} planned run(s) from {pending[0]} to {pending[-1]} not fetched. {exc.message}"
            _LOG.warning("HRDPS backend %s unavailable: %s", candidate.backend_name, message)
            all_errors.append(
                {
                    "backend": candidate.backend_name,
                    "run_utc": "*",
                    "first_run_utc": pending[0],
                    "last_run_utc": pending[-1],
                    "blocked_run_count": str(len(pending)),
                    "field": "*",
                    "lead_hour": "*",
                    "code": exc.code,
                    "message": message,
                    "optional": "false",
                }
            )

    for run_s in planned_runs:
        if run_s in blocked_runs:
            continue
        if max_runs is not None and runs_processed >= int(max_runs):
            break
        if resume and run_s in completed_runs:
            runs_skipped_resumed += 1
            continue

        run_dt = parse_rfc3339_instant(run_s, "run_utc")
        chosen, candidate_gaps = _choose_backend(run_s)

        if chosen is None:
            if candidate_gaps:
                # Prefer pre-2026-07-09 gap code when applicable.
                pre_gap = next((g for g in candidate_gaps if g.reason == HRDPS_GAP_REASON_PRE_DYNAMICAL), None)
                all_gaps.append(pre_gap or candidate_gaps[0])
            else:
                reason = (
                    HRDPS_GAP_REASON_PRE_DYNAMICAL
                    if run_dt < HRDPS_DYNAMICAL_START_DT
                    else "no_supporting_backend"
                )
                all_gaps.append(
                    CoverageGap(
                        start_utc=run_s,
                        end_utc=run_s,
                        reason=reason,
                        backend=None,
                        note="No configured HRDPS backend supports this run timestamp.",
                    )
                )
            continue

        if fields is not None:
            run_fields: Sequence[str] = fields
        elif chosen.backend_name == "dynamical_zarr":
            run_fields = DEFAULT_DYNAMICAL_FIELDS
        elif chosen.backend_name == "caspar_local":
            run_fields = DEFAULT_CORE_FIELDS
        else:
            run_fields = DEFAULT_DATAMART_FIELDS

        needed_leads = list(lead_hours)
        if resume:
            needed_leads = [
                int(lh)
                for lh in lead_hours
                if any(
                    (f, run_s, _format_utc(run_dt + timedelta(hours=int(lh)))) not in existing_keys
                    for f in run_fields
                )
            ]
            if not needed_leads:
                completed_runs.add(run_s)
                runs_skipped_resumed += 1
                continue

        if isinstance(chosen, MSCDatamartBackend):
            fetch_res = chosen.fetch_run(
                run_s,
                fields=run_fields,
                lead_hours=needed_leads,
                now_utc=now_s,
                max_workers=workers,
                existing_keys=existing_keys if resume else None,
            )
        else:
            fetch_res = chosen.fetch_run(
                run_s,
                fields=run_fields,
                lead_hours=needed_leads,
                now_utc=now_s,
            )
        all_gaps.extend(fetch_res.gaps)
        missing_fields.extend(fetch_res.missing_fields)
        all_errors.extend(fetch_res.errors)

        run_bytes = 0
        run_written = 0
        run_dedup = 0
        for slc in fetch_res.slices:
            slice_key = (slc.field, slc.run_utc, slc.valid_utc)
            if resume and slice_key in existing_keys:
                run_dedup += 1
                continue
            meta = write_hrdps_slice(archive, slc, geometry_cache=geometry_cache)
            existing_keys.add(slice_key)
            if meta["deduplicated"]:
                run_dedup += 1
            else:
                run_written += 1
                run_bytes += int(meta["blob_bytes"])
            if last_valid_utc is None or parse_rfc3339_instant(slc.valid_utc, "valid_utc") > parse_rfc3339_instant(
                last_valid_utc, "last_valid_utc"
            ):
                last_valid_utc = slc.valid_utc

        slices_written += run_written
        slices_deduplicated += run_dedup
        bytes_written += run_bytes
        runs_processed += 1

        has_required_error = any(err.get("optional") != "true" for err in fetch_res.errors)
        if not has_required_error and (run_written > 0 or run_dedup > 0):
            completed_runs.add(run_s)
            last_run_utc = run_s if last_run_utc is None else max(last_run_utc, run_s)
            last_success_utc = now_s
            if run_dt < HRDPS_DYNAMICAL_START_DT:
                successful_pre_boundary_runs.add(run_s)
                covered_pre_boundary.append(run_s)
                coarse_gap_replaced = True

        # Checkpoint after every run so interruption resumes cleanly.
        trimmed_completed = sorted(completed_runs)[-MAX_CURSOR_COMPLETED_RUNS:]
        partial_gaps = _merge_gaps(all_gaps)
        cp_status = "error" if (has_required_error and run_written == 0 and run_dedup == 0) else (
            "partial" if (has_required_error or partial_gaps) else "ok"
        )
        archive.update_sync_checkpoint(
            HRDPS_SOURCE_ID,
            last_run_utc=last_run_utc,
            last_valid_utc=last_valid_utc,
            last_success_utc=last_success_utc,
            cursor={
                "completed_runs": trimmed_completed,
                "last_backend": chosen.backend_name,
                "gap_count": len(partial_gaps),
                "has_pre_2026_07_09_gap": any(
                    g["reason"] == HRDPS_GAP_REASON_PRE_DYNAMICAL for g in partial_gaps
                ),
            },
            status=cp_status,
            error_code=fetch_res.errors[0]["code"] if has_required_error and fetch_res.errors else None,
            error_message=fetch_res.errors[0]["message"] if has_required_error and fetch_res.errors else None,
            records_ingested_delta=run_written,
            bytes_ingested_delta=run_bytes,
            updated_utc=now_s,
        )

    if planned_runs and coarse_gap_replaced:
        # Recompute precise pre-boundary gaps excluding newly imported CaSPAr days.
        non_pre_gaps = [g for g in all_gaps if g.reason != HRDPS_GAP_REASON_PRE_DYNAMICAL]
        recomputed = compute_coverage_gaps(
            planned_runs[0],
            planned_runs[-1],
            covered_run_utcs=list(successful_pre_boundary_runs),
        )
        all_gaps = non_pre_gaps + recomputed

    merged_gaps = _merge_gaps(all_gaps)
    has_required_errors = any(err.get("optional") != "true" for err in all_errors)
    if has_required_errors and slices_written == 0 and slices_deduplicated == 0:
        final_status = "error"
    elif has_required_errors or merged_gaps:
        final_status = "partial"
    else:
        final_status = "ok"

    # Persist final checkpoint even if every planned run was a coverage gap.
    archive.update_sync_checkpoint(
        HRDPS_SOURCE_ID,
        last_run_utc=last_run_utc,
        last_valid_utc=last_valid_utc,
        last_success_utc=last_success_utc,
        cursor={
            "completed_runs": sorted(completed_runs)[-MAX_CURSOR_COMPLETED_RUNS:],
            "gap_count": len(merged_gaps),
            "coverage_gaps": merged_gaps[:50],
            "has_pre_2026_07_09_gap": any(
                g["reason"] == HRDPS_GAP_REASON_PRE_DYNAMICAL for g in merged_gaps
            ),
        },
        status=final_status,
        error_code=all_errors[0]["code"] if has_required_errors and all_errors else None,
        error_message=all_errors[0]["message"] if has_required_errors and all_errors else None,
        records_ingested_delta=0,
        bytes_ingested_delta=0,
        updated_utc=now_s,
    )

    summary: dict[str, Any] = {
        "schema_version": HRDPS_INGEST_SCHEMA_VERSION,
        "source": HRDPS_SOURCE_ID,
        "status": final_status,
        "now_utc": now_s,
        "now_local": to_st_johns_display(now_s),
        "display_timezone": DISPLAY_TIMEZONE,
        "runs_planned": len(planned_runs),
        "runs_processed": runs_processed,
        "runs_skipped_resumed": runs_skipped_resumed,
        "slices_written": slices_written,
        "slices_deduplicated": slices_deduplicated,
        "bytes_written": bytes_written,
        "missing_fields": sorted(set(missing_fields)),
        "coverage_gaps": merged_gaps,
        "runs_blocked": len(blocked_runs),
        "errors": all_errors[:50],
        "covered_pre_boundary_runs": len(covered_pre_boundary),
        "hrdps_dynamical_start_utc": HRDPS_DYNAMICAL_START_UTC,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _check_no_private_coords(summary, "sync_summary.")
    return summary


def refresh_once(
    archive: NLArchive,
    *,
    now_utc: str,
    fetch_fn: Callable[[str], bytes] | None = None,
    max_workers: int = DEFAULT_MAX_WORKERS,
) -> dict[str, Any]:
    """Bring the archive up to date with what the MSC Datamart has published.

    1. The newest published run: core fields at ``HRDPS_REFRESH_LEAD_HOURS``.
    2. Every other run back to the oldest stored run, at most
       ``HRDPS_CATCH_UP_DAYS``: total cloud at ``HRDPS_CATCH_UP_LEAD_HOURS``.
       This also adds those hours to a partly stored run. An empty archive
       reaches back 30 h.

    A file absent from a run younger than ``HRDPS_OVERDUE_HOURS`` gives
    ``"not_published"``. The first failed fetch stops further requests and gives
    ``"error"``; the next pass continues from what is stored.
    """
    now_s = _normalize_utc(now_utc, "now_utc")
    now_dt = parse_rfc3339_instant(now_s, "now_utc")
    stop_at = time.monotonic() + HRDPS_REFRESH_DEADLINE_SECONDS
    fields = DEFAULT_CORE_FIELDS
    keys = _existing_grid_keys(archive, HRDPS_SOURCE_ID, fields=fields)
    floor = (
        max(
            now_dt - timedelta(days=HRDPS_CATCH_UP_DAYS),
            min(parse_rfc3339_instant(run_s, "run_utc") for _, run_s, _ in keys),
        )
        if keys else now_dt - timedelta(hours=30)
    )

    close_client: Callable[[], None] | None = None
    if fetch_fn is None:
        fetch_fn, close_client = _shared_http_get()
    totals = {"slices_written": 0, "bytes_fetched": 0}
    probed: dict[str, bytes] = {}
    stopped: list[str] = []
    down: set[str] = set()  # mirrors whose last answer was a failure other than 404
    lock = threading.Lock()

    def guarded(url: str) -> bytes:
        if url in probed:
            return probed.pop(url)
        if not stopped and time.monotonic() > stop_at:
            stopped.append("deadline_exceeded")
        if stopped:
            raise HRDPSIngestError(stopped[0], "Refresh stopped.")
        base = next(base for base in HRDPS_DATAMART_BASES if url.startswith(base))
        try:
            payload = fetch_fn(url)
        except Exception as exc:
            if not _is_not_found(exc):
                with lock:
                    down.add(base)
                    if len(down) == len(HRDPS_DATAMART_BASES) and not stopped:
                        stopped.append("fetch_failed")
            raise
        with lock:
            down.discard(base)
            totals["bytes_fetched"] += len(payload)
        return payload

    backend = MSCDatamartBackend(fetch_fn=guarded)
    geometry_cache: dict[str, Any] = {}
    valid_written: list[str] = []
    errors: list[dict[str, str]] = []
    fetch_failed: list[str] = []
    pending: dict[str, int | None] = {}  # run -> first unpublished lead, None for the whole run
    gaps: list[str] = []

    def overdue(run_dt: datetime) -> bool:
        return now_dt - run_dt >= timedelta(hours=HRDPS_OVERDUE_HOURS)

    def take(run_dt: datetime, run_fields: Sequence[str], leads: Sequence[int]) -> None:
        run_s = _format_utc(run_dt)
        res = backend.fetch_run(
            run_s, fields=run_fields, lead_hours=leads, now_utc=now_s, max_workers=max_workers,
            existing_keys=keys,
        )
        for slc in res.slices:
            try:
                meta = write_hrdps_slice(archive, slc, geometry_cache=geometry_cache)
            except (ArchiveValidationError, ArchiveIntegrityError, HRDPSIngestError) as exc:
                _LOG.warning("HRDPS %s %s f%03d not stored: %s", run_s, slc.field, slc.lead_hour, exc)
                errors.append({"stage": "hrdps", "code": exc.code})
                continue
            keys.add((slc.field, slc.run_utc, slc.valid_utc))
            totals["slices_written"] += 0 if meta["deduplicated"] else 1
            valid_written.append(slc.valid_utc)
        absent = sorted(int(e["lead_hour"]) for e in res.errors if e["code"] == "not_published")
        if absent and not overdue(run_dt):
            pending[run_s] = absent[0]
        elif absent:
            gaps.append(f"{run_s} from f{absent[0]:03d}")
        failed = [e for e in res.errors if e["code"] != "not_published" and e["optional"] != "true"]
        if failed:
            fetch_failed.append(failed[0]["code"])
            errors.append({"stage": "hrdps", "code": failed[0]["code"]})

    def has_all(run_s: str, leads: Sequence[int]) -> bool:
        run_dt = parse_rfc3339_instant(run_s, "run_utc")
        return all((f, run_s, _format_utc(run_dt + timedelta(hours=h))) in keys for f in fields for h in leads)

    newest_cycle = now_dt.replace(minute=0, second=0, microsecond=0)
    newest_cycle -= timedelta(hours=newest_cycle.hour % 6)
    try:
        current: datetime | None = None
        for back in range(5):
            run_dt = newest_cycle - timedelta(hours=6 * back)
            run_s = _format_utc(run_dt)
            if any(key[1] == run_s for key in keys):
                current = run_dt
                break
            url_key = build_datamart_url(run_s, fields[0], 0)
            try:
                payload = backend._fetch_grib_with_mirrors(run_s, fields[0], 0)
            except HRDPSIngestError as exc:
                if exc.code != "not_published":
                    errors.append({"stage": "hrdps", "code": exc.code})
                    break
                if overdue(run_dt):
                    errors.append({"stage": "hrdps", "code": "run_overdue"})
                    break
                pending[run_s] = None
                continue
            # Keep the probe for the fetch that follows, under whichever mirror it asks first.
            for base in backend.base_urls:
                probed[build_datamart_url(run_s, fields[0], 0, base_url=base)] = payload
            current = run_dt
            break
        if current is not None and not errors:
            take(current, fields, HRDPS_REFRESH_LEAD_HOURS)
        probed.clear()
        day = floor.replace(hour=0, minute=0, second=0, microsecond=0)
        while day <= now_dt and not fetch_failed and not (errors and current is None):
            run_s = _format_utc(day)
            if day >= floor and day != current and run_s not in pending:
                take(day, HRDPS_CATCH_UP_FIELDS, HRDPS_CATCH_UP_LEAD_HOURS)
            day += timedelta(hours=6)
    finally:
        if close_client is not None:
            close_client()

    if errors and stopped:
        errors.insert(0, {"stage": "hrdps", "code": stopped[0]})
    latest_run = max((key[1] for key in keys), default=None)
    status = "error" if errors else "not_published" if pending else "ok"
    checkpoint = archive.get_sync_checkpoint(HRDPS_SOURCE_ID)
    cursor = dict(checkpoint.cursor or {}) if checkpoint else {}
    completed = set(cursor.get("completed_runs") or ())
    if current is not None and has_all(_format_utc(current), HRDPS_REFRESH_LEAD_HOURS):
        completed.add(_format_utc(current))
    cursor["completed_runs"] = sorted(completed)[-MAX_CURSOR_COMPLETED_RUNS:]
    archive.update_sync_checkpoint(
        HRDPS_SOURCE_ID,
        last_run_utc=latest_run,
        last_valid_utc=max(valid_written, default=None),
        last_success_utc=None if errors else now_s,
        cursor=cursor,
        status="error" if errors else "partial" if pending or gaps else "ok",
        error_code=errors[0]["code"][:64] if errors else None,
        records_ingested_delta=totals["slices_written"],
        bytes_ingested_delta=totals["bytes_fetched"],
        updated_utc=now_s,
    )
    note = "; ".join(
        f"{run_s[:10]} {run_s[11:16]} UTC run not published yet" + (f" from +{lead} h" if lead else "")
        for run_s, lead in sorted(pending.items())
    )
    result: dict[str, Any] = {
        "status": status,
        **totals,
        "latest_run_utc": latest_run,
        "valid_min_utc": min(valid_written, default=None),
        "valid_max_utc": max(valid_written, default=None),
        "next_check_utc": _format_utc(newest_cycle + timedelta(hours=6)),
        "note": note or None,
        "gaps": gaps,
        "errors": errors,
    }
    if errors:
        result["error"] = f"{errors[0]['stage']}:{errors[0]['code']}"
    return result


def load_hrdps_point_series(
    archive: NLArchive,
    lat: float,
    lon: float,
    valid_start_utc: str,
    valid_end_utc: str,
    *,
    decision_cutoff_utc: str,
    snapshot_role: str | None = None,
    fields: Sequence[str] | None = None,
    mode: str = "historical_replay",
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Read a causal, privacy-safe HRDPS point time series from ``archive``.

    Supports Wave 3's UI (``#909``) and backtest (``#910``). Preserves ``None``
    (including ``lead_time=0`` cloud ``NaN``) strictly distinct from ``0.0``,
    enforces ADR 0001 ``decision_cutoff_utc`` filtering, never leaks caller
    ``lat``/``lon`` or filesystem paths, and attaches explicit pre-``2026-07-09``
    coverage gaps.
    """
    start_s = _normalize_utc(valid_start_utc, "valid_start_utc")
    end_s = _normalize_utc(valid_end_utc, "valid_end_utc")
    cutoff_s = _normalize_utc(decision_cutoff_utc, "decision_cutoff_utc")
    field_list = list(fields) if fields is not None else list(ALL_QUERY_FIELDS)
    for fname in field_list:
        _resolve_field_spec(fname)

    geom_records: dict[str, dict[str, Any]] = {}
    per_field: dict[str, dict[str, Any]] = {}
    covered_runs: set[str] = set()

    for fname in field_list:
        spec = HRDPS_FIELD_SPECS[fname]
        rows = archive._query_grid_rows(  # noqa: SLF001 - same package reader
            source=HRDPS_SOURCE_ID,
            field=fname,
            valid_start_dt=parse_rfc3339_instant(start_s, "valid_start_utc"),
            valid_end_dt=parse_rfc3339_instant(end_s, "valid_end_utc"),
            decision_cutoff_dt=parse_rfc3339_instant(cutoff_s, "decision_cutoff_utc"),
            snapshot_role=snapshot_role,
            mode=mode,
            now_dt=archive._current_utc_dt(now_utc),  # noqa: SLF001 - same package clock
            include_array=True,
            latest_per_valid=True,
        )
        points: list[dict[str, Any]] = []
        cell_ref: dict[str, int] | None = None
        for rec, gmeta in rows:
            assert rec.array is not None
            lookup_meta = gmeta
            if "lat_axis" not in gmeta and "lat_grid" not in gmeta:
                geom_id = rec.extra_meta.get("grid_geometry_entity_id")
                if isinstance(geom_id, str):
                    if geom_id not in geom_records:
                        jrec = archive.get_latest_json(
                            HRDPS_SOURCE_ID,
                            HRDPS_GEOMETRY_RECORD_TYPE,
                            geom_id,
                            rec.run_utc,
                            mode="any",
                            include_data=True,
                        )
                        if jrec is None:
                            jmatches = archive.query_json_as_of(
                                HRDPS_SOURCE_ID,
                                HRDPS_GEOMETRY_RECORD_TYPE,
                                geom_id,
                                "1970-01-01T00:00:00Z",
                                "2100-01-01T00:00:00Z",
                                # Fixed coordinates, not forecast content: no availability test.
                                decision_cutoff_utc="9999-12-31T00:00:00Z",
                                mode="any",
                                include_data=True,
                                latest_per_valid=False,
                            )
                            jrec = jmatches[-1] if jmatches else None
                        if jrec is None or not isinstance(jrec.data, dict):
                            raise HRDPSIngestError(
                                "missing_grid_geometry",
                                f"Archived grid geometry '{geom_id}' is missing.",
                            )
                        geom_records[geom_id] = jrec.data
                    lookup_meta = geom_records[geom_id]
            r_idx, c_idx = _find_nearest_cell(lookup_meta, lat, lon)
            if cell_ref is None:
                cell_ref = {"row": r_idx, "col": c_idx}
            raw_val = float(rec.array[r_idx, c_idx])
            value: float | None = raw_val if math.isfinite(raw_val) else None
            covered_runs.add(rec.run_utc)
            points.append(
                {
                    "valid_utc": rec.valid_utc,
                    "valid_local": to_st_johns_display(rec.valid_utc),
                    "run_utc": rec.run_utc,
                    "release_utc": rec.release_utc,
                    "received_utc": rec.received_utc,
                    "expires_utc": rec.expires_utc,
                    "revision": rec.revision,
                    "snapshot_role": rec.snapshot_role,
                    "backend": rec.extra_meta.get("backend"),
                    "lead_hour": rec.extra_meta.get("lead_hour"),
                    "quality_flag": rec.extra_meta.get("quality_flag"),
                    "lead_zero_cloud_nan": bool(rec.extra_meta.get("lead_zero_cloud_nan", False)),
                    "retrospective_backfill": bool(rec.extra_meta.get("retrospective_backfill", False)),
                    "tier": rec.tier,
                    "effective_tier": rec.effective_tier,
                    "freshness_status": rec.freshness_status,
                    "evidence_kind": rec.evidence_kind,
                    "provider_attribution": rec.provider_attribution,
                    "licence": rec.licence,
                    "units": rec.units,
                    "cell_index": {"row": r_idx, "col": c_idx},
                    "value": value,
                    "is_missing": value is None,
                }
            )
        per_field[fname] = {
            "field": fname,
            "units": spec.units,
            "count": len(points),
            "missing_count": sum(1 for p in points if p["is_missing"]),
            "cell_index": cell_ref,
            "series": points,
        }

    gaps = compute_coverage_gaps(start_s, end_s, covered_run_utcs=covered_runs)
    out: dict[str, Any] = {
        "schema_version": HRDPS_INGEST_SCHEMA_VERSION,
        "archive_schema_version": ARCHIVE_SCHEMA_VERSION,
        "source": HRDPS_SOURCE_ID,
        "grid_id": HRDPS_GRID_ID,
        "valid_start_utc": start_s,
        "valid_end_utc": end_s,
        "decision_cutoff_utc": cutoff_s,
        "snapshot_role": snapshot_role,
        "mode": mode,
        "display_timezone": DISPLAY_TIMEZONE,
        "fields": per_field,
        "coverage_gaps": [g.to_dict() for g in gaps],
        "has_coverage_gap": len(gaps) > 0,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _check_no_private_coords(out, "hrdps_point_series.")
    return out


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -B -m avalon.nl_hrdps_ingest",
        description="Resumable Island of Newfoundland ECCC HRDPS (2.5 km) ingestor for NLArchive.",
    )
    parser.add_argument("--archive-dir", default=None, help="Path to private local nl-archive directory.")
    parser.add_argument(
        "--backend",
        choices=("auto", "datamart", "dynamical", "caspar"),
        default="auto",
        help="Source backend selection (default: auto).",
    )
    parser.add_argument("--start-utc", default=None, help="Inclusive start run UTC timestamp (RFC 3339).")
    parser.add_argument("--end-utc", default=None, help="Inclusive end run UTC timestamp (RFC 3339).")
    parser.add_argument("--fields", default=None, help="Comma-separated HRDPS field names.")
    parser.add_argument("--lead-hours", default="0-24", help="Lead hours (e.g. '0-48' or '0,3,6,12,24').")
    parser.add_argument("--caspar-dir", default=None, help="Optional directory containing local CaSPAr files.")
    parser.add_argument("--max-runs", type=int, default=None, help="Maximum runs to process in this invocation.")
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_MAX_WORKERS,
        help=f"Bounded worker threads for HRDPS lead fetches (1..{MAX_WORKERS_LIMIT}, default: {DEFAULT_MAX_WORKERS}).",
    )
    parser.add_argument("--no-resume", action="store_true", help="Ignore prior checkpoint completed runs.")
    parser.add_argument(
        "--coverage-report",
        action="store_true",
        help="Read-only coverage gap & checkpoint summary (zero network access).",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)
    archive_dir = resolve_archive_dir(args.archive_dir)

    if args.coverage_report:
        start_s = args.start_utc or HRDPS_TARGET_HISTORY_START_UTC
        end_s = args.end_utc or _format_utc(datetime.now(timezone.utc))
        gaps = compute_coverage_gaps(start_s, end_s)
        checkpoint_info: dict[str, Any] | None = None
        if archive_exists(archive_dir):
            with NLArchive(archive_dir, read_only=True) as arc:
                cp = arc.get_sync_checkpoint(HRDPS_SOURCE_ID)
                checkpoint_info = cp.to_dict() if cp is not None else None
        payload = {
            "schema_version": HRDPS_INGEST_SCHEMA_VERSION,
            "source": HRDPS_SOURCE_ID,
            "window_start_utc": _normalize_utc(start_s, "start_utc"),
            "window_end_utc": _normalize_utc(end_s, "end_utc"),
            "hrdps_dynamical_start_utc": HRDPS_DYNAMICAL_START_UTC,
            "coverage_gaps": [g.to_dict() for g in gaps],
            "checkpoint": checkpoint_info,
            "display_timezone": DISPLAY_TIMEZONE,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
        print(json.dumps(payload, indent=2))
        return 0

    fields = (
        [tok.strip() for tok in args.fields.split(",") if tok.strip()]
        if args.fields
        else (list(DEFAULT_DYNAMICAL_FIELDS) if args.backend == "dynamical" else list(DEFAULT_DATAMART_FIELDS))
    )
    leads = parse_lead_hours(args.lead_hours)
    if args.backend == "datamart":
        selected_backends: list[HRDPSBackend] = [MSCDatamartBackend()]
    elif args.backend == "dynamical":
        selected_backends = [DynamicalZarrBackend()]
    elif args.backend == "caspar":
        selected_backends = [LocalCaSPArBackend(args.caspar_dir)]
    else:
        selected_backends = _select_default_backends(caspar_dir=args.caspar_dir)

    with NLArchive(archive_dir) as arc:
        summary = sync_once(
            arc,
            start_utc=args.start_utc,
            end_utc=args.end_utc,
            fields=fields,
            lead_hours=leads,
            backends=selected_backends,
            max_runs=args.max_runs,
            caspar_dir=args.caspar_dir,
            resume=not args.no_resume,
            max_workers=_validate_max_workers(args.workers),
        )
    print(json.dumps(summary, indent=2))
    return 0 if summary["status"] in ("ok", "partial") else 1


if __name__ == "__main__":
    raise SystemExit(main())
