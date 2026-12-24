"""NOAA GEFS v12 (31-member) Island of Newfoundland ingestor and V4 adapter (M7.3.2 / #906).

Fetches ONLY the requested cloud and optional surface GRIB2 messages from the
anonymous AWS Open Data bucket (``https://noaa-gefs-pds.s3.amazonaws.com/``,
``$0``, complete 1-year archive back to 2017, 31 members ``gec00`` +
``gep01..gep30``, leads ``0–384h``) using ``.idx`` inventory sidecars and exact
HTTP ``Range: bytes=start-end`` requests. Full global GRIB2 files are never
downloaded.

Enforces:
- ADR 0001: Separate ``run_utc``, ``release_utc``, ``received_utc``,
  ``valid_utc``, and ``expires_utc`` timestamps; UTC joins;
  ``America/St_Johns`` display; strict causal ``decision_cutoff_utc`` queries.
- ADR 0002: Explicit NOAA attribution, NODD public-domain licence, units,
  ``evidence_kind``, ``probability_claim_status = "uncalibrated-withheld"``,
  ``silent_fallback_permitted = False``, and zero ensemble-mean substitution.
  Missing members are stored as ``NaN`` at their exact member index
  (``0 = gec00``, ``1..30 = gep01..gep30``) and are never dropped or
  renormalized.
- ADR 0003: Dual append-only retention (``snapshot_role = "both"`` for ``18Z``
  runs to serve both ``latest_valid`` and ``departure_18z``; ``"latest_valid"``
  for ``00Z/06Z/12Z``), zero purge, privacy-safe metadata (no private
  coordinates or local filesystem paths), and resumable per-source checkpoints
  for Wave 3 ``SyncManager`` via ``sync_once(archive, ...)``.

The V4 adapter ``build_v4_scenarios_from_gefs_archive(...)`` emits an
``avalon-v4-live-scenarios/v1``-compatible 31-member payload feeding directly
into ``v4_event_success.resolve_event_success_payload()`` and
``v4_live_decision.resolve_live_decision_payload()``.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from fractions import Fraction
import json
import math
import re
import sys
import threading
import time
from typing import Any

import numpy as np

from .nl_archive import (
    NLArchive,
    NL_ISLAND_BBOX,
    ArchiveValidationError,
    resolve_archive_dir,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PlanValidationError,
    _format_utc,
    canonical_json,
    parse_rfc3339_instant,
    to_st_johns_display,
)
from .v4_cloud_inputs import CLOUD_FIELDS
from .v4_live_scenarios import (
    DEFAULT_CLEAR_MASK_SCORES,
    DEFAULT_CLOUD_RECONCILIATION,
    DEFAULT_MAX_UNION_RESIDUAL,
    MASK_LABELS,
    SCENARIOS_SCHEMA_VERSION,
    _bound_record,
    _check_safe_payload,
    _directional_slice_for_hour,
    _fraction_record,
    _nominal_site_footprints,
    _parse_viewing_direction,
    _resolve_path_models,
    _sha256_hex,
    _validate_cloud_reconciliation,
    _validate_live_request,
    _validate_mask_scores,
)
from .v4_overlap import (
    Number,
    column_score_bounds,
    overlap_candidates,
    reconciled_column_score_bounds,
    reconciled_overlap_candidates,
    union_residual,
)
from .wn3_refresh import MEMBER_LABELS


try:
    import eccodes as _eccodes  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional in environments without eccodes
    _eccodes = None

try:
    import httpx as _httpx  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional in offline unit tests
    _httpx = None


GEFS_SCHEMA_VERSION = "avalon-nl-gefs-ingest/v1"
GEFS_SOURCE_ID = "noaa-gefs-v12"
GEFS_BASE_URL = "https://noaa-gefs-pds.s3.amazonaws.com"
GEFS_PROVIDER_ATTRIBUTION = "NOAA/NWS Global Ensemble Forecast System (GEFS) v12 via AWS Open Data (NODD)"
GEFS_LICENCE = "U.S. Government Public Domain (17 U.S.C. 105) / NOAA NODD"
PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"
SILENT_FALLBACK_PERMITTED = False

GEFS_MEMBERS: tuple[str, ...] = ("gec00", *(f"gep{i:02d}" for i in range(1, 31)))
GEFS_MEMBER_COUNT = 31
GEFS_MEMBER_IDS: tuple[int, ...] = tuple(range(GEFS_MEMBER_COUNT))
GEFS_MEMBER_INDEX: dict[str, int] = {m: idx for idx, m in enumerate(GEFS_MEMBERS)}

GEFS_GRID_FILES: dict[str, str] = {
    "pgrb2sp25": "pgrb2s.0p25",
    "pgrb2ap5": "pgrb2a.0p50",
    "pgrb2bp5": "pgrb2b.0p50",
}
GEFS_DEFAULT_GRID = "pgrb2sp25"
GEFS_CYCLE_HOURS: tuple[int, ...] = (0, 6, 12, 18)
GEFS_MAX_LEAD_HOUR = 384
GEFS_DEFAULT_LEAD_HOURS: tuple[int, ...] = tuple(range(0, 241, 3)) + tuple(range(246, 385, 6))
GEFS_DEFAULT_EXPIRY_HOURS = 6
GEFS_DEFAULT_TIMEOUT_SECONDS = 30.0
GEFS_DEFAULT_MAX_COMPLETED_CURSOR = 2048
DEFAULT_MAX_WORKERS = 8
MAX_WORKERS_LIMIT = 32

# App-open refresh (#961). One lead of one run is 31 whole-globe messages,
# about 18 MB, so the refresh takes far fewer leads than the 105 available.
GEFS_REFRESH_FIELDS: tuple[str, ...] = ("total_cloud_cover",)  # all that pgrb2sp25 carries
# No lead 0: it has no total cloud. Newest published run only.
GEFS_REFRESH_LEAD_HOURS: tuple[int, ...] = tuple(range(3, 25, 3)) + (30, 36, 42, 48)
# The run and leads that next-day scoring needs (ADR 0004), kept up for missed days.
GEFS_SCORING_CYCLE_HOUR = 6
GEFS_SCORING_LEAD_HOURS: tuple[int, ...] = (18, 24)
GEFS_CATCH_UP_DAYS = 7
# A run still absent this long after it started is a failure, not "not yet published".
GEFS_OVERDUE_HOURS = 10
GEFS_REFRESH_DEADLINE_SECONDS = 600.0

SCORE_ROLE_TOTAL_CLOUD_ONLY = "gefs_total_cloud_only"
SCORE_ROLE_CLEAR_SKY_ONLY = "clear_sky_only"
SCORE_ROLE_CALLER_SUPPLIED = "caller_supplied_mask_scores"
HOUR = timedelta(hours=1)
_BBOX_EPS = 1e-6


@dataclass(frozen=True)
class GEFSFieldSpec:
    """Mapping from canonical archive field name to NOAA GEFS v12 GRIB2 identity."""

    field: str
    grib_var: str
    level_match: str
    units: str
    description: str
    is_cloud_layer: bool = False


GEFS_FIELD_SPECS: dict[str, GEFSFieldSpec] = {
    "total_cloud_cover": GEFSFieldSpec(
        field="total_cloud_cover",
        grib_var="TCDC",
        level_match="entire atmosphere",
        units="%",
        description="Total cloud cover (entire atmosphere)",
        is_cloud_layer=True,
    ),
    "low_cloud_cover": GEFSFieldSpec(
        field="low_cloud_cover",
        grib_var="LCDC",
        level_match="low cloud layer",
        units="%",
        description="Low cloud cover (low cloud layer)",
        is_cloud_layer=True,
    ),
    "medium_cloud_cover": GEFSFieldSpec(
        field="medium_cloud_cover",
        grib_var="MCDC",
        level_match="middle cloud layer",
        units="%",
        description="Middle cloud cover (middle cloud layer)",
        is_cloud_layer=True,
    ),
    "high_cloud_cover": GEFSFieldSpec(
        field="high_cloud_cover",
        grib_var="HCDC",
        level_match="high cloud layer",
        units="%",
        description="High cloud cover (high cloud layer)",
        is_cloud_layer=True,
    ),
    "temperature_2m": GEFSFieldSpec(
        field="temperature_2m",
        grib_var="TMP",
        level_match="2 m above ground",
        units="K",
        description="2 m air temperature",
    ),
    "relative_humidity_2m": GEFSFieldSpec(
        field="relative_humidity_2m",
        grib_var="RH",
        level_match="2 m above ground",
        units="%",
        description="2 m relative humidity",
    ),
    "u_wind_10m": GEFSFieldSpec(
        field="u_wind_10m",
        grib_var="UGRD",
        level_match="10 m above ground",
        units="m/s",
        description="10 m zonal wind component",
    ),
    "v_wind_10m": GEFSFieldSpec(
        field="v_wind_10m",
        grib_var="VGRD",
        level_match="10 m above ground",
        units="m/s",
        description="10 m meridional wind component",
    ),
}

GEFS_CLOUD_FIELDS: tuple[str, ...] = (
    "total_cloud_cover",
    "low_cloud_cover",
    "medium_cloud_cover",
    "high_cloud_cover",
)
GEFS_OPTIONAL_SURFACE_FIELDS: tuple[str, ...] = (
    "temperature_2m",
    "relative_humidity_2m",
    "u_wind_10m",
    "v_wind_10m",
)
GEFS_DEFAULT_FIELDS: tuple[str, ...] = GEFS_CLOUD_FIELDS

_MSG_NUM_RE = re.compile(r"^\d+(?:\.\d+)?$")
_BYTE_INT_RE = re.compile(r"^\d+$")


class GEFSIngestError(ValueError):
    """Structured validation, parsing, decoding, or budget error in GEFS ingest."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class GribIdxEntry:
    """Single message entry parsed from an NCEP GRIB2 ``.idx`` inventory sidecar."""

    message_num: str
    start_byte: int
    end_byte: int | None
    reference_time: str
    variable: str
    level: str
    forecast_info: str
    raw_line: str

    @property
    def range_header(self) -> str:
        """Exact HTTP ``Range`` header selecting ONLY this GRIB2 message."""
        if self.end_byte is None:
            return f"bytes={self.start_byte}-"
        return f"bytes={self.start_byte}-{self.end_byte}"


@dataclass(frozen=True)
class DecodedGribField:
    """Decoded regular lat/lon 2D field returned by ``decode_grib2_message``."""

    values: np.ndarray
    lat_axis: np.ndarray
    lon_axis: np.ndarray
    units: str
    short_name: str
    missing_count: int = 0


@dataclass(frozen=True)
class FetchResponse:
    """Minimal HTTP response envelope for pluggable offline/online fetchers."""

    status_code: int
    content: bytes
    headers: Mapping[str, str] | None = None


FetchFn = Callable[[str, Mapping[str, str]], FetchResponse]
DecoderFn = Callable[[bytes], DecodedGribField]


def _parse_utc(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise GEFSIngestError("invalid_timestamp", f"{label}: {exc.message}") from exc


def _parse_http_last_modified(headers: Mapping[str, str] | None) -> datetime | None:
    if not headers:
        return None
    val = None
    for key, v in headers.items():
        if key.lower() == "last-modified":
            val = v
            break
    if not val:
        return None
    try:
        dt = parsedate_to_datetime(val)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_lon_minus180_to_180(lon_axis: np.ndarray) -> np.ndarray:
    lons = np.asarray(lon_axis, dtype=np.float64).copy()
    if not np.all(np.isfinite(lons)):
        raise GEFSIngestError("invalid_grid", "Longitude axis contains non-finite values.")
    # Wrap values into [-180, 180) consistently so 0..360 grids align with NL_ISLAND_BBOX.
    lons = ((lons + 180.0) % 360.0) - 180.0
    return lons


def _validate_fields(fields: Sequence[str] | None) -> tuple[str, ...]:
    if fields is None:
        return GEFS_DEFAULT_FIELDS
    selected = tuple(fields)
    if not selected:
        raise GEFSIngestError("invalid_fields", "At least one GEFS field is required.")
    if len(set(selected)) != len(selected):
        raise GEFSIngestError("invalid_fields", "GEFS fields list must not contain duplicates.")
    unknown = [f for f in selected if f not in GEFS_FIELD_SPECS]
    if unknown:
        raise GEFSIngestError(
            "unsupported_field",
            f"Unsupported GEFS field(s): {', '.join(unknown)}. "
            f"Supported: {', '.join(sorted(GEFS_FIELD_SPECS))}.",
        )
    return selected


def _validate_lead_hours(lead_hours: Sequence[int] | None) -> tuple[int, ...]:
    if lead_hours is None:
        return GEFS_DEFAULT_LEAD_HOURS
    leads = tuple(lead_hours)
    if not leads:
        raise GEFSIngestError("invalid_leads", "At least one lead hour is required.")
    for h in leads:
        if type(h) is not int or not (0 <= h <= GEFS_MAX_LEAD_HOUR):
            raise GEFSIngestError(
                "invalid_leads",
                f"GEFS lead hour must be an integer in [0, {GEFS_MAX_LEAD_HOUR}]; got {h!r}.",
            )
    if len(set(leads)) != len(leads):
        raise GEFSIngestError("invalid_leads", "Lead hours must not contain duplicates.")
    return tuple(sorted(leads))


def build_gefs_urls(
    run_dt: datetime,
    lead_hour: int,
    member: str,
    *,
    grid: str = GEFS_DEFAULT_GRID,
    base_url: str = GEFS_BASE_URL,
) -> tuple[str, str]:
    """Return ``(grib_url, idx_url)`` for one NOAA GEFS v12 member & lead hour."""
    if run_dt.tzinfo is None:
        raise GEFSIngestError("invalid_timestamp", "run_dt must be timezone-aware UTC.")
    run_utc = run_dt.astimezone(timezone.utc)
    if run_utc.hour not in GEFS_CYCLE_HOURS or run_utc.minute != 0 or run_utc.second != 0:
        raise GEFSIngestError(
            "invalid_cycle",
            f"GEFS v12 synoptic cycles are {GEFS_CYCLE_HOURS} UTC on the hour; got {_format_utc(run_utc)}.",
        )
    if type(lead_hour) is not int or not (0 <= lead_hour <= GEFS_MAX_LEAD_HOUR):
        raise GEFSIngestError(
            "invalid_leads",
            f"GEFS lead hour must be in [0, {GEFS_MAX_LEAD_HOUR}]; got {lead_hour!r}.",
        )
    if member not in GEFS_MEMBER_INDEX:
        raise GEFSIngestError(
            "invalid_member",
            f"Unknown GEFS member {member!r}; expected gec00 or gep01..gep30.",
        )
    if grid not in GEFS_GRID_FILES:
        raise GEFSIngestError(
            "invalid_grid",
            f"Unknown GEFS grid {grid!r}; expected one of {sorted(GEFS_GRID_FILES)}.",
        )
    grid_file = GEFS_GRID_FILES[grid]
    date_part = run_utc.strftime("%Y%m%d")
    hh = f"{run_utc.hour:02d}"
    fff = f"{lead_hour:03d}"
    root = base_url.rstrip("/")
    grib_url = f"{root}/gefs.{date_part}/{hh}/atmos/{grid}/{member}.t{hh}z.{grid_file}.f{fff}"
    return grib_url, f"{grib_url}.idx"


def parse_grib_idx(idx_text: str) -> list[GribIdxEntry]:
    """Parse an NCEP GRIB2 ``.idx`` inventory sidecar into exact byte-range entries.

    Each line follows ``msg:start_byte:d=YYYYMMDDHH:VAR:LEVEL:forecast_info[:...]``.
    ``end_byte`` is computed as ``next_entry.start_byte - 1`` and left as ``None``
    on the final message (emitting open-ended ``Range: bytes=<start>-``).
    """
    if type(idx_text) is not str:
        raise GEFSIngestError("invalid_idx", ".idx payload must be text.")
    raw_rows: list[tuple[str, int, str, str, str, str, str]] = []
    for line_no, raw in enumerate(idx_text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split(":")
        if len(parts) < 6:
            raise GEFSIngestError(
                "invalid_idx",
                f"Malformed .idx line {line_no}: expected at least 6 colon-separated fields.",
            )
        msg_num, start_str, ref_time, var, level = (p.strip() for p in parts[:5])
        forecast_info = ":".join(parts[5:]).rstrip(":").strip()
        if not _MSG_NUM_RE.fullmatch(msg_num):
            raise GEFSIngestError(
                "invalid_idx",
                f"Malformed .idx message number {msg_num!r} at line {line_no}.",
            )
        if not _BYTE_INT_RE.fullmatch(start_str):
            raise GEFSIngestError(
                "invalid_idx",
                f"Malformed .idx byte offset {start_str!r} at line {line_no}.",
            )
        start_byte = int(start_str)
        if not var:
            raise GEFSIngestError("invalid_idx", f"Empty variable name at .idx line {line_no}.")
        if raw_rows and start_byte < raw_rows[-1][1]:
            raise GEFSIngestError(
                "invalid_idx",
                f"Non-monotonic .idx byte offset at line {line_no}: {start_byte} < {raw_rows[-1][1]}.",
            )
        raw_rows.append((msg_num, start_byte, ref_time, var, level, forecast_info, line))

    if not raw_rows:
        raise GEFSIngestError("empty_idx", ".idx inventory contains zero GRIB2 messages.")

    entries: list[GribIdxEntry] = []
    for idx, (msg_num, start_byte, ref_time, var, level, forecast_info, line) in enumerate(raw_rows):
        if idx + 1 < len(raw_rows):
            next_start = raw_rows[idx + 1][1]
            # Sub-messages (e.g. UGRD/VGRD sharing the same start_byte in GRIB2) keep
            # the byte offset of the NEXT distinct physical GRIB2 message.
            end_byte: int | None = None
            for nxt in raw_rows[idx + 1:]:
                if nxt[1] > start_byte:
                    end_byte = nxt[1] - 1
                    break
            if end_byte is not None and end_byte < start_byte:
                raise GEFSIngestError("invalid_idx", f"Invalid byte range ending before start at message {msg_num}.")
            _ = next_start
        else:
            end_byte = None
        entries.append(
            GribIdxEntry(
                message_num=msg_num,
                start_byte=start_byte,
                end_byte=end_byte,
                reference_time=ref_time,
                variable=var,
                level=level,
                forecast_info=forecast_info,
                raw_line=line,
            )
        )
    return entries


def select_idx_entries(
    entries: Sequence[GribIdxEntry],
    fields: Sequence[str] | None = None,
    *,
    forecast_info_contains: str | None = None,
) -> dict[str, GribIdxEntry]:
    """Select ONLY the requested GEFS fields from parsed ``.idx`` entries.

    Missing fields are simply omitted from the returned dict so callers can
    honestly record them as unavailable (for example, when ``pgrb2sp25`` omits
    ``LCDC``/``MCDC``/``HCDC``).
    """
    requested = _validate_fields(fields)
    selected: dict[str, GribIdxEntry] = {}
    hint = forecast_info_contains.lower() if forecast_info_contains else None

    for field_name in requested:
        spec = GEFS_FIELD_SPECS[field_name]
        matches = [
            e
            for e in entries
            if e.variable.upper() == spec.grib_var and spec.level_match in e.level.lower()
        ]
        if not matches:
            continue
        if hint is not None:
            preferred = [e for e in matches if hint in e.forecast_info.lower()]
            if preferred:
                selected[field_name] = preferred[0]
                continue
        selected[field_name] = matches[0]
    return selected


def decode_grib2_message(raw_bytes: bytes) -> DecodedGribField:
    """Decode one regular lat/lon GRIB2 message using ``eccodes``."""
    if _eccodes is None:
        raise GEFSIngestError(
            "eccodes_unavailable",
            "eccodes is required to decode GRIB2 messages (pass a custom decoder_fn for offline tests).",
        )
    if not raw_bytes:
        raise GEFSIngestError("empty_grib_message", "GRIB2 message bytes are empty.")

    try:
        gid = _eccodes.codes_new_from_message(raw_bytes)
    except Exception as exc:
        raise GEFSIngestError("grib_decode_failed", f"Failed to parse GRIB2 message: {exc}") from exc
    if gid is None:
        raise GEFSIngestError("grib_decode_failed", "eccodes returned None for GRIB2 message.")

    try:
        ni = int(_eccodes.codes_get(gid, "Ni"))
        nj = int(_eccodes.codes_get(gid, "Nj"))
        if ni <= 0 or nj <= 0:
            raise GEFSIngestError("invalid_grid", f"Invalid GRIB2 grid dimensions Ni={ni}, Nj={nj}.")

        lat1 = float(_eccodes.codes_get(gid, "latitudeOfFirstGridPointInDegrees"))
        lat2 = float(_eccodes.codes_get(gid, "latitudeOfLastGridPointInDegrees"))
        lon1 = float(_eccodes.codes_get(gid, "longitudeOfFirstGridPointInDegrees"))
        lon2 = float(_eccodes.codes_get(gid, "longitudeOfLastGridPointInDegrees"))
        units = str(_eccodes.codes_get(gid, "units"))
        short_name = str(_eccodes.codes_get(gid, "shortName"))

        bitmap_present = 0
        missing_val = None
        try:
            bitmap_present = int(_eccodes.codes_get(gid, "bitmapPresent"))
            if bitmap_present:
                missing_val = float(_eccodes.codes_get(gid, "missingValue"))
        except Exception:
            bitmap_present = 0
            missing_val = None

        raw_vals = np.asarray(_eccodes.codes_get_values(gid), dtype=np.float64)
        if raw_vals.size != ni * nj:
            raise GEFSIngestError(
                "invalid_grid",
                f"GRIB2 value count {raw_vals.size} does not match Ni*Nj={ni * nj}.",
            )

        i_scans_neg = int(_eccodes.codes_get(gid, "iScansNegatively")) if _eccodes.codes_is_defined(gid, "iScansNegatively") else 0
        j_scans_pos = int(_eccodes.codes_get(gid, "jScansPositively")) if _eccodes.codes_is_defined(gid, "jScansPositively") else 0
        _ = (i_scans_neg, j_scans_pos)

        lat_axis = np.linspace(lat1, lat2, nj, dtype=np.float64)
        if ni == 1:
            lon_axis = np.array([lon1], dtype=np.float64)
        elif not i_scans_neg and lon2 < lon1:
            # Handle prime-meridian wrap such as 350 -> 10.
            span = (lon2 + 360.0) - lon1
            lon_axis = np.linspace(lon1, lon1 + span, ni, dtype=np.float64) % 360.0
        elif i_scans_neg and lon2 > lon1:
            span = (lon1 + 360.0) - lon2
            lon_axis = np.linspace(lon1, lon1 - span, ni, dtype=np.float64) % 360.0
        else:
            lon_axis = np.linspace(lon1, lon2, ni, dtype=np.float64)

        values = raw_vals.reshape((nj, ni)).astype(np.float32)
        missing_count = 0
        if bitmap_present and missing_val is not None and math.isfinite(missing_val):
            mask = np.isclose(raw_vals.reshape((nj, ni)), missing_val, rtol=0.0, atol=1e-6)
            if np.any(mask):
                values[mask] = np.nan
                missing_count = int(np.sum(mask))
        non_finite = ~np.isfinite(values)
        if np.any(non_finite):
            missing_count = int(np.sum(non_finite))

        return DecodedGribField(
            values=values,
            lat_axis=lat_axis,
            lon_axis=lon_axis,
            units=units,
            short_name=short_name,
            missing_count=missing_count,
        )
    except GEFSIngestError:
        raise
    except Exception as exc:
        raise GEFSIngestError("grib_decode_failed", f"Failed reading GRIB2 fields: {exc}") from exc
    finally:
        _eccodes.codes_release(gid)


def crop_to_nl_bbox(
    values: np.ndarray,
    lat_axis: np.ndarray,
    lon_axis: np.ndarray,
    *,
    bbox: Mapping[str, float] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Normalize ``0..360`` longitudes, sort axes ascending, and crop to ``NL_ISLAND_BBOX``."""
    arr = np.asarray(values, dtype=np.float32)
    lats = np.asarray(lat_axis, dtype=np.float64)
    lons_norm = _normalize_lon_minus180_to_180(lon_axis)
    if arr.ndim != 2:
        raise GEFSIngestError("invalid_grid", f"Expected 2D array for crop; got shape {arr.shape}.")
    if lats.ndim != 1 or lons_norm.ndim != 1 or arr.shape != (lats.size, lons_norm.size):
        raise GEFSIngestError(
            "invalid_grid",
            f"Array shape {arr.shape} does not match axes ({lats.size}, {lons_norm.size}).",
        )
    if not np.all(np.isfinite(lats)):
        raise GEFSIngestError("invalid_grid", "Latitude axis contains non-finite values.")

    box = dict(NL_ISLAND_BBOX if bbox is None else bbox)
    lat_order = np.argsort(lats, kind="mergesort")
    lon_order = np.argsort(lons_norm, kind="mergesort")
    lats_sorted = lats[lat_order]
    lons_sorted = lons_norm[lon_order]
    arr_sorted = arr[np.ix_(lat_order, lon_order)]

    lat_mask = (lats_sorted >= box["lat_min"] - _BBOX_EPS) & (lats_sorted <= box["lat_max"] + _BBOX_EPS)
    lon_mask = (lons_sorted >= box["lon_min"] - _BBOX_EPS) & (lons_sorted <= box["lon_max"] + _BBOX_EPS)
    if not np.any(lat_mask) or not np.any(lon_mask):
        raise GEFSIngestError(
            "empty_crop",
            "Cropped Island of Newfoundland bounding box contains zero grid cells.",
        )
    cropped = np.ascontiguousarray(arr_sorted[np.ix_(lat_mask, lon_mask)], dtype=np.float32)
    return cropped, lats_sorted[lat_mask].copy(), lons_sorted[lon_mask].copy()


def _make_default_httpx_fetcher(timeout_seconds: float) -> tuple[FetchFn, Callable[[], None]]:
    if _httpx is None:
        raise GEFSIngestError("httpx_unavailable", "httpx is required for live NOAA GEFS HTTP fetches.")
    client = _httpx.Client(timeout=timeout_seconds, follow_redirects=True)

    def _fetch(url: str, headers: Mapping[str, str]) -> FetchResponse:
        resp = client.get(url, headers=dict(headers))
        return FetchResponse(
            status_code=int(resp.status_code),
            content=bytes(resp.content),
            headers=dict(resp.headers),
        )

    return _fetch, client.close


def _snapshot_role_for_run(run_dt: datetime, override: str | None) -> str:
    if override is not None:
        return override
    # 18Z synoptic runs are pinned for both latest_valid and departure_18z causal replay.
    return "both" if run_dt.hour == 18 else "latest_valid"


def _normalize_gefs_units(raw_units: str, expected_units: str) -> str:
    u = raw_units.strip()
    if expected_units == "%":
        if u in ("%", "(0 - 1)", "percent", "Percent"):
            return "%" if u.lower().startswith("percent") or u == "%" else "1"
    if expected_units == "K" and u in ("K", "degK"):
        return "K"
    if expected_units == "m/s" and u in ("m s**-1", "m/s", "m s-1"):
        return "m/s"
    return u


def _to_compatible_units_array(values: np.ndarray, raw_units: str, expected_units: str) -> tuple[np.ndarray, str]:
    norm = _normalize_gefs_units(raw_units, expected_units)
    if expected_units == "%" and norm == "1":
        # Convert dimensionless 0..1 to provider canonical % explicitly.
        return (values * np.float32(100.0)).astype(np.float32), "%"
    if norm != expected_units:
        raise GEFSIngestError(
            "incompatible_unit",
            f"Unexpected GRIB2 units {raw_units!r}; expected {expected_units!r}.",
        )
    return values, expected_units


def _validate_max_workers(max_workers: int) -> int:
    if type(max_workers) is not int or not (1 <= max_workers <= MAX_WORKERS_LIMIT):
        raise GEFSIngestError(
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


def _fetch_decode_gefs_member(
    *,
    m_idx: int,
    m_name: str,
    run_dt: datetime,
    rec_dt: datetime,
    lead_hour: int,
    grid: str,
    base_url: str,
    selected_fields: Sequence[str],
    forecast_info_contains: str | None,
    bbox: Mapping[str, float] | None,
    fetch_fn: FetchFn,
    decode: DecoderFn,
    max_bytes: int | None,
    byte_lock: threading.Lock,
    byte_state: dict[str, Any],
) -> dict[str, Any]:
    """Pure-memory fetch + decode + NL crop for one GEFS member (worker-thread safe)."""
    idx_requests = 0
    range_requests = 0
    bytes_fetched = 0
    budget_hit = False
    missing_reasons: dict[str, str] = {}
    decoded_fields: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, str]] = {}
    release_candidates: list[datetime] = []
    errors: list[dict[str, str]] = []

    def _budget_exhausted() -> bool:
        if max_bytes is None:
            return False
        with byte_lock:
            return bool(byte_state["budget_hit"] or byte_state["bytes_fetched"] >= max_bytes)

    def _add_bytes(n: int) -> None:
        if max_bytes is None:
            return
        with byte_lock:
            byte_state["bytes_fetched"] += n
            if byte_state["bytes_fetched"] >= max_bytes:
                byte_state["budget_hit"] = True

    if _budget_exhausted():
        budget_hit = True
        for f in selected_fields:
            missing_reasons[f] = "byte_budget_exceeded"
        return {
            "m_idx": m_idx,
            "m_name": m_name,
            "idx_requests": idx_requests,
            "range_requests": range_requests,
            "bytes_fetched": bytes_fetched,
            "budget_hit": budget_hit,
            "missing_reasons": missing_reasons,
            "decoded_fields": decoded_fields,
            "release_candidates": release_candidates,
            "errors": errors,
        }

    grib_url, idx_url = build_gefs_urls(run_dt, lead_hour, m_name, grid=grid, base_url=base_url)
    try:
        idx_resp = fetch_fn(idx_url, {})
        idx_requests += 1
        chunk_len = len(idx_resp.content)
        bytes_fetched += chunk_len
        _add_bytes(chunk_len)
    except Exception as exc:
        for f in selected_fields:
            missing_reasons[f] = f"idx_fetch_error:{type(exc).__name__}"
        errors.append({"member": m_name, "stage": "idx_fetch", "code": type(exc).__name__})
        return {
            "m_idx": m_idx,
            "m_name": m_name,
            "idx_requests": idx_requests,
            "range_requests": range_requests,
            "bytes_fetched": bytes_fetched,
            "budget_hit": budget_hit,
            "missing_reasons": missing_reasons,
            "decoded_fields": decoded_fields,
            "release_candidates": release_candidates,
            "errors": errors,
        }

    if idx_resp.status_code != 200:
        for f in selected_fields:
            missing_reasons[f] = f"idx_http_{idx_resp.status_code}"
        return {
            "m_idx": m_idx,
            "m_name": m_name,
            "idx_requests": idx_requests,
            "range_requests": range_requests,
            "bytes_fetched": bytes_fetched,
            "budget_hit": budget_hit,
            "missing_reasons": missing_reasons,
            "decoded_fields": decoded_fields,
            "release_candidates": release_candidates,
            "errors": errors,
        }

    try:
        idx_entries = parse_grib_idx(idx_resp.content.decode("utf-8", errors="replace"))
        chosen = select_idx_entries(
            idx_entries,
            selected_fields,
            forecast_info_contains=forecast_info_contains,
        )
    except GEFSIngestError as exc:
        for f in selected_fields:
            missing_reasons[f] = f"idx_parse_error:{exc.code}"
        errors.append({"member": m_name, "stage": "idx_parse", "code": exc.code})
        return {
            "m_idx": m_idx,
            "m_name": m_name,
            "idx_requests": idx_requests,
            "range_requests": range_requests,
            "bytes_fetched": bytes_fetched,
            "budget_hit": budget_hit,
            "missing_reasons": missing_reasons,
            "decoded_fields": decoded_fields,
            "release_candidates": release_candidates,
            "errors": errors,
        }

    last_mod = _parse_http_last_modified(idx_resp.headers)
    if last_mod is not None and run_dt <= last_mod <= rec_dt:
        release_candidates.append(last_mod)

    for field_name in selected_fields:
        entry = chosen.get(field_name)
        if entry is None:
            missing_reasons[field_name] = "idx_field_absent"
            continue
        if _budget_exhausted():
            budget_hit = True
            missing_reasons[field_name] = "byte_budget_exceeded"
            continue
        try:
            msg_resp = fetch_fn(grib_url, {"Range": entry.range_header})
            range_requests += 1
            chunk_len = len(msg_resp.content)
            bytes_fetched += chunk_len
            _add_bytes(chunk_len)
        except Exception as exc:
            missing_reasons[field_name] = f"range_fetch_error:{type(exc).__name__}"
            errors.append({"member": m_name, "field": field_name, "stage": "range_fetch", "code": type(exc).__name__})
            continue

        if msg_resp.status_code not in (200, 206):
            missing_reasons[field_name] = f"range_http_{msg_resp.status_code}"
            continue

        msg_last_mod = _parse_http_last_modified(msg_resp.headers)
        if msg_last_mod is not None and run_dt <= msg_last_mod <= rec_dt:
            release_candidates.append(msg_last_mod)

        try:
            decoded = decode(msg_resp.content)
            cropped, lat_crop, lon_crop = crop_to_nl_bbox(
                decoded.values, decoded.lat_axis, decoded.lon_axis, bbox=bbox
            )
            spec = GEFS_FIELD_SPECS[field_name]
            cropped_u, _ = _to_compatible_units_array(cropped, decoded.units, spec.units)
        except GEFSIngestError as exc:
            missing_reasons[field_name] = f"decode_error:{exc.code}"
            errors.append({"member": m_name, "field": field_name, "stage": "decode", "code": exc.code})
            continue

        idx_desc = f"{entry.variable}:{entry.level}:{entry.forecast_info}"
        decoded_fields[field_name] = (cropped_u, lat_crop, lon_crop, idx_desc)

    return {
        "m_idx": m_idx,
        "m_name": m_name,
        "idx_requests": idx_requests,
        "range_requests": range_requests,
        "bytes_fetched": bytes_fetched,
        "budget_hit": budget_hit,
        "missing_reasons": missing_reasons,
        "decoded_fields": decoded_fields,
        "release_candidates": release_candidates,
        "errors": errors,
    }


def ingest_gefs_run_lead(
    archive: NLArchive,
    run_utc: str,
    lead_hour: int,
    *,
    grid: str = GEFS_DEFAULT_GRID,
    fields: Sequence[str] | None = None,
    members: Sequence[str] = GEFS_MEMBERS,
    base_url: str = GEFS_BASE_URL,
    fetch_fn: FetchFn | None = None,
    decoder_fn: DecoderFn | None = None,
    bbox: Mapping[str, float] | None = None,
    snapshot_role: str | None = None,
    revision: str = "r1",
    evidence_kind: str = "provider",
    expiry_hours: int = GEFS_DEFAULT_EXPIRY_HOURS,
    forecast_info_contains: str | None = None,
    max_bytes: int | None = None,
    source_id: str = GEFS_SOURCE_ID,
    now_utc: str | None = None,
    received_utc: str | None = None,
    max_workers: int = DEFAULT_MAX_WORKERS,
    skip_existing: bool = False,
    existing_keys: set[tuple[str, str, str]] | None = None,
    allowed_missing: Collection[str] | None = None,
) -> dict[str, Any]:
    """Ingest one ``(run_utc, lead_hour)`` 31-member GEFS v12 slice set into ``NLArchive``.

    Always allocates ``(31, H, W)`` preserving exact member index
    ``0 = gec00, 1..30 = gep01..gep30``. Missing member messages stay ``NaN`` and
    are never dropped, renormalized, or replaced with an ensemble mean.

    With ``allowed_missing``, nothing is written and ``held`` is true if any
    other member is missing, so a later call can store the whole ensemble.
    """
    workers = _validate_max_workers(max_workers)
    if evidence_kind not in EVIDENCE_KINDS:
        raise GEFSIngestError("invalid_enum", f"Unsupported evidence_kind {evidence_kind!r}.")
    if grid not in GEFS_GRID_FILES:
        raise GEFSIngestError("invalid_grid", f"Unknown GEFS grid {grid!r}.")
    selected_fields = _validate_fields(fields)
    _validate_lead_hours((lead_hour,))
    if not members or any(m not in GEFS_MEMBER_INDEX for m in members):
        raise GEFSIngestError("invalid_member", "members must be valid GEFS IDs (gec00, gep01..gep30).")
    if len(set(members)) != len(members):
        raise GEFSIngestError("invalid_member", "members must be unique.")

    run_dt = _parse_utc(run_utc, "run_utc")
    valid_dt = run_dt + timedelta(hours=lead_hour)
    now_dt = _parse_utc(now_utc, "now_utc") if now_utc is not None else datetime.now(timezone.utc)
    rec_dt = _parse_utc(received_utc, "received_utc") if received_utc is not None else now_dt
    if rec_dt < run_dt:
        raise GEFSIngestError("clock_conflict", "received_utc cannot precede run_utc.")
    exp_dt = valid_dt + timedelta(hours=expiry_hours)
    role = _snapshot_role_for_run(run_dt, snapshot_role)
    tier = "historical_archive" if valid_dt < now_dt else "live"

    run_s = _format_utc(run_dt)
    valid_s = _format_utc(valid_dt)
    if skip_existing:
        known = existing_keys if existing_keys is not None else _existing_grid_keys(
            archive, source_id, fields=selected_fields, run_utc=run_s
        )
        fields_to_fetch = tuple(f for f in selected_fields if (f, run_s, valid_s) not in known)
        if not fields_to_fetch:
            return {
                "schema_version": GEFS_SCHEMA_VERSION,
                "source": source_id,
                "grid": grid,
                "run_utc": run_s,
                "run_local": to_st_johns_display(run_s),
                "valid_utc": valid_s,
                "valid_local": to_st_johns_display(valid_s),
                "lead_hour": lead_hour,
                "snapshot_role": role,
                "tier": tier,
                "slices_written": 0,
                "slices_deduplicated": 0,
                "slices_skipped_existing": len(selected_fields),
                "fields_unavailable": [],
                "fields": {
                    f: {"stored": True, "skipped_existing": True}
                    for f in selected_fields
                },
                "idx_requests": 0,
                "range_requests": 0,
                "bytes_fetched": 0,
                "budget_hit": False,
                "full_file_downloaded": False,
                "errors": [],
                "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
            }
    else:
        fields_to_fetch = selected_fields

    close_client: Callable[[], None] | None = None
    if fetch_fn is None:
        fetch_fn, close_client = _make_default_httpx_fetcher(GEFS_DEFAULT_TIMEOUT_SECONDS)
    decode = decoder_fn or decode_grib2_message

    bytes_fetched = 0
    range_requests = 0
    idx_requests = 0
    budget_hit = False

    stacked_by_field: dict[str, np.ndarray] = {}
    grid_axes_by_field: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    present_ids_by_field: dict[str, list[int]] = {f: [] for f in fields_to_fetch}
    missing_reasons_by_field: dict[str, dict[str, str]] = {f: {} for f in fields_to_fetch}
    idx_desc_by_field: dict[str, str] = {}
    release_candidates: list[datetime] = []
    errors: list[dict[str, str]] = []

    requested_member_set = set(members)
    to_fetch_members: list[tuple[int, str]] = []
    for m_idx, m_name in enumerate(GEFS_MEMBERS):
        if m_name not in requested_member_set:
            for f in fields_to_fetch:
                missing_reasons_by_field[f][str(m_idx)] = "member_not_requested"
        else:
            to_fetch_members.append((m_idx, m_name))

    byte_lock = threading.Lock()
    byte_state: dict[str, Any] = {"bytes_fetched": 0, "budget_hit": False}

    # Fetch + decode + crop strictly in memory; zero NLArchive calls from workers.
    member_results: list[dict[str, Any]] = []
    try:
        if workers == 1 or len(to_fetch_members) <= 1:
            for m_idx, m_name in to_fetch_members:
                member_results.append(
                    _fetch_decode_gefs_member(
                        m_idx=m_idx,
                        m_name=m_name,
                        run_dt=run_dt,
                        rec_dt=rec_dt,
                        lead_hour=lead_hour,
                        grid=grid,
                        base_url=base_url,
                        selected_fields=fields_to_fetch,
                        forecast_info_contains=forecast_info_contains,
                        bbox=bbox,
                        fetch_fn=fetch_fn,
                        decode=decode,
                        max_bytes=max_bytes,
                        byte_lock=byte_lock,
                        byte_state=byte_state,
                    )
                )
        else:
            with ThreadPoolExecutor(max_workers=min(workers, len(to_fetch_members))) as pool:
                futures = [
                    pool.submit(
                        _fetch_decode_gefs_member,
                        m_idx=m_idx,
                        m_name=m_name,
                        run_dt=run_dt,
                        rec_dt=rec_dt,
                        lead_hour=lead_hour,
                        grid=grid,
                        base_url=base_url,
                        selected_fields=fields_to_fetch,
                        forecast_info_contains=forecast_info_contains,
                        bbox=bbox,
                        fetch_fn=fetch_fn,
                        decode=decode,
                        max_bytes=max_bytes,
                        byte_lock=byte_lock,
                        byte_state=byte_state,
                    )
                    for m_idx, m_name in to_fetch_members
                ]
                for fut in futures:
                    member_results.append(fut.result())
    finally:
        if close_client is not None:
            close_client()

    # Assemble stacked (31, H, W) arrays deterministically by ascending member index.
    member_results.sort(key=lambda r: int(r["m_idx"]))
    for m_res in member_results:
        m_idx = int(m_res["m_idx"])
        m_name = str(m_res["m_name"])
        idx_requests += int(m_res["idx_requests"])
        range_requests += int(m_res["range_requests"])
        bytes_fetched += int(m_res["bytes_fetched"])
        if m_res["budget_hit"]:
            budget_hit = True
        release_candidates.extend(m_res["release_candidates"])
        errors.extend(m_res["errors"])
        for field_name, reason in m_res["missing_reasons"].items():
            missing_reasons_by_field[field_name][str(m_idx)] = reason
        for field_name, (cropped_u, lat_crop, lon_crop, idx_desc) in m_res["decoded_fields"].items():
            if field_name not in stacked_by_field:
                h, w = cropped_u.shape
                stacked_by_field[field_name] = np.full((GEFS_MEMBER_COUNT, h, w), np.nan, dtype=np.float32)
                grid_axes_by_field[field_name] = (lat_crop, lon_crop)
                idx_desc_by_field[field_name] = idx_desc
            else:
                ref_lat, ref_lon = grid_axes_by_field[field_name]
                if cropped_u.shape != stacked_by_field[field_name].shape[1:] or not (
                    np.allclose(lat_crop, ref_lat, atol=1e-5) and np.allclose(lon_crop, ref_lon, atol=1e-5)
                ):
                    missing_reasons_by_field[field_name][str(m_idx)] = "grid_geometry_mismatch"
                    errors.append({"member": m_name, "field": field_name, "stage": "grid", "code": "grid_geometry_mismatch"})
                    continue

            stacked_by_field[field_name][m_idx, :, :] = cropped_u
            present_ids_by_field[field_name].append(m_idx)

    if release_candidates:
        release_dt = max(release_candidates)
        release_source = "http_last_modified"
    else:
        release_dt = rec_dt
        release_source = "received_utc_fallback"

    release_s = _format_utc(release_dt)
    rec_s = _format_utc(rec_dt)
    exp_s = _format_utc(exp_dt)
    grid_id = f"nl-gefs-{grid}"

    slices_written = 0
    slices_deduplicated = 0
    slices_skipped_existing = len(selected_fields) - len(fields_to_fetch)
    fields_unavailable: list[str] = []
    field_summaries: dict[str, Any] = {
        f: {"stored": True, "skipped_existing": True}
        for f in selected_fields
        if f not in fields_to_fetch
    }

    held = allowed_missing is not None and any(
        name not in allowed_missing and index not in present_ids_by_field[f]
        for f in fields_to_fetch
        for index, name in enumerate(GEFS_MEMBERS)
    )

    for field_name in () if held else fields_to_fetch:
        if field_name not in stacked_by_field:
            fields_unavailable.append(field_name)
            field_summaries[field_name] = {
                "stored": False,
                "reason": "all_members_unavailable",
                "present_member_count": 0,
                "missing_member_count": GEFS_MEMBER_COUNT,
            }
            continue

        arr = stacked_by_field[field_name]
        lat_crop, lon_crop = grid_axes_by_field[field_name]
        present_ids = sorted(present_ids_by_field[field_name])
        missing_ids = [i for i in GEFS_MEMBER_IDS if i not in present_ids]
        spec = GEFS_FIELD_SPECS[field_name]

        put_res = archive.put_grid_slice(
            source=source_id,
            field=field_name,
            array=arr,
            run_utc=run_s,
            release_utc=release_s,
            received_utc=rec_s,
            valid_utc=valid_s,
            expires_utc=exp_s,
            revision=revision,
            snapshot_role=role,
            evidence_kind=evidence_kind,
            tier=tier,
            grid_id=grid_id,
            units=spec.units,
            provider_attribution=GEFS_PROVIDER_ATTRIBUTION,
            licence=GEFS_LICENCE,
            grid_meta={
                "bbox": dict(NL_ISLAND_BBOX if bbox is None else bbox),
                "crs": "EPSG:4326",
                "grid": grid,
                "lat_axis": lat_crop.tolist(),
                "lon_axis": lon_crop.tolist(),
            },
            extra_meta={
                "schema_version": GEFS_SCHEMA_VERSION,
                "gefs_grid": grid,
                "grib_var": spec.grib_var,
                "lead_hour": lead_hour,
                "idx_descriptor": idx_desc_by_field.get(field_name, ""),
                "release_utc_source": release_source,
                "full_file_downloaded": False,
                "present_member_count": len(present_ids),
                "present_member_ids": present_ids,
                "missing_member_count": len(missing_ids),
                "missing_member_ids": missing_ids,
                "missing_member_reasons": missing_reasons_by_field[field_name],
                "member_index_convention": "0=gec00,1..30=gep01..gep30",
                "ensemble_mean_substituted": False,
                "renormalization_applied": False,
                "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            },
            dtype="float32",
            member_ids=list(GEFS_MEMBER_IDS),
        )
        if put_res["deduplicated"]:
            slices_deduplicated += 1
        else:
            slices_written += 1

        field_summaries[field_name] = {
            "stored": True,
            "deduplicated": bool(put_res["deduplicated"]),
            "slice_id": put_res["slice_id"],
            "shape": list(arr.shape),
            "units": spec.units,
            "present_member_count": len(present_ids),
            "missing_member_count": len(missing_ids),
            "blob_bytes": put_res["blob_bytes"],
            "codec": put_res["codec"],
        }

    return {
        "schema_version": GEFS_SCHEMA_VERSION,
        "source": source_id,
        "grid": grid,
        "run_utc": run_s,
        "run_local": to_st_johns_display(run_s),
        "valid_utc": valid_s,
        "valid_local": to_st_johns_display(valid_s),
        "lead_hour": lead_hour,
        "snapshot_role": role,
        "tier": tier,
        "slices_written": slices_written,
        "slices_deduplicated": slices_deduplicated,
        "slices_skipped_existing": slices_skipped_existing,
        "fields_unavailable": fields_unavailable,
        "fields": field_summaries,
        "idx_requests": idx_requests,
        "range_requests": range_requests,
        "bytes_fetched": bytes_fetched,
        "budget_hit": budget_hit,
        "full_file_downloaded": False,
        "errors": errors,
        "held": held,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }


def _enumerate_run_dts(
    *,
    run_utcs: Sequence[str] | None,
    start_utc: str | None,
    end_utc: str | None,
    cycle_hours: Sequence[int],
    now_dt: datetime,
) -> list[datetime]:
    if run_utcs is not None:
        return sorted({_parse_utc(r, "run_utcs") for r in run_utcs})
    if start_utc is not None and end_utc is not None:
        s_dt = _parse_utc(start_utc, "start_utc")
        e_dt = _parse_utc(end_utc, "end_utc")
        if e_dt < s_dt:
            raise GEFSIngestError("invalid_window", "end_utc must be >= start_utc.")
        allowed = sorted(set(cycle_hours))
        if not allowed or any(h not in GEFS_CYCLE_HOURS for h in allowed):
            raise GEFSIngestError("invalid_cycle", f"cycle_hours must be subset of {GEFS_CYCLE_HOURS}.")
        out: list[datetime] = []
        day = s_dt.replace(hour=0, minute=0, second=0, microsecond=0)
        while day <= e_dt:
            for hh in allowed:
                cand = day.replace(hour=hh)
                if s_dt <= cand <= e_dt:
                    out.append(cand)
            day += timedelta(days=1)
        return out
    # Default: most recent 18Z cycle at least 5 hours before now_dt.
    ref = now_dt - timedelta(hours=5)
    cand = ref.replace(hour=18, minute=0, second=0, microsecond=0)
    if cand > ref:
        cand -= timedelta(days=1)
    return [cand]


def sync_once(
    archive: NLArchive,
    *,
    run_utcs: Sequence[str] | None = None,
    start_utc: str | None = None,
    end_utc: str | None = None,
    cycle_hours: Sequence[int] = (18,),
    lead_hours: Sequence[int] | None = None,
    fields: Sequence[str] | None = None,
    grid: str = GEFS_DEFAULT_GRID,
    members: Sequence[str] = GEFS_MEMBERS,
    base_url: str = GEFS_BASE_URL,
    fetch_fn: FetchFn | None = None,
    decoder_fn: DecoderFn | None = None,
    bbox: Mapping[str, float] | None = None,
    revision: str = "r1",
    evidence_kind: str = "provider",
    expiry_hours: int = GEFS_DEFAULT_EXPIRY_HOURS,
    forecast_info_contains: str | None = None,
    max_runs: int | None = None,
    max_bytes: int | None = None,
    source_id: str = GEFS_SOURCE_ID,
    now_utc: str | None = None,
    received_utc: str | None = None,
    resume: bool = True,
    max_workers: int = DEFAULT_MAX_WORKERS,
) -> dict[str, Any]:
    """Resumable single-pass sync hook for Wave 3's ``SyncManager``.

    Reads ``archive.get_sync_checkpoint(source_id)``, skips already-completed
    ``(run_utc, lead_hour)`` keys when ``resume=True``, enforces ``max_runs`` /
    ``max_bytes`` ceilings, persists incremental checkpoint progress, and never
    deletes existing archive records on partial failure.
    """
    workers = _validate_max_workers(max_workers)
    selected_fields = _validate_fields(fields)
    selected_leads = _validate_lead_hours(lead_hours)
    now_dt = _parse_utc(now_utc, "now_utc") if now_utc is not None else datetime.now(timezone.utc)
    now_s = _format_utc(now_dt)
    target_runs = _enumerate_run_dts(
        run_utcs=run_utcs,
        start_utc=start_utc,
        end_utc=end_utc,
        cycle_hours=cycle_hours,
        now_dt=now_dt,
    )
    if max_runs is not None:
        if type(max_runs) is not int or max_runs < 0:
            raise GEFSIngestError("invalid_input", "max_runs must be a non-negative integer.")
        target_runs = target_runs[:max_runs]

    cp = archive.get_sync_checkpoint(source_id) if resume else None
    completed_list: list[str] = list((cp.cursor or {}).get("completed_run_leads", ())) if cp else []
    completed_set = set(completed_list)
    existing_keys = (
        _existing_grid_keys(archive, source_id, fields=selected_fields)
        if resume
        else set()
    )

    close_client: Callable[[], None] | None = None
    active_fetch = fetch_fn
    if active_fetch is None:
        active_fetch, close_client = _make_default_httpx_fetcher(GEFS_DEFAULT_TIMEOUT_SECONDS)

    total_written = 0
    total_dedup = 0
    total_skipped = 0
    total_bytes = 0
    total_range_reqs = 0
    total_idx_reqs = 0
    missing_member_slices = 0
    runs_processed = 0
    last_run_s: str | None = cp.last_run_utc if cp else None
    last_valid_s: str | None = cp.last_valid_utc if cp else None
    errors: list[dict[str, str]] = []
    budget_hit = False
    had_unavailable_field = False

    try:
        for run_dt in target_runs:
            run_s = _format_utc(run_dt)
            runs_processed += 1
            for lead_h in selected_leads:
                valid_s = _format_utc(run_dt + timedelta(hours=lead_h))
                key = f"{run_s}|f{lead_h:03d}|{grid}|{','.join(sorted(selected_fields))}"
                all_present = resume and all((f, run_s, valid_s) in existing_keys for f in selected_fields)
                if resume and (key in completed_set or all_present):
                    if key not in completed_set:
                        completed_set.add(key)
                        completed_list.append(key)
                        if len(completed_list) > GEFS_DEFAULT_MAX_COMPLETED_CURSOR:
                            completed_list = completed_list[-GEFS_DEFAULT_MAX_COMPLETED_CURSOR:]
                            completed_set = set(completed_list)
                    total_skipped += 1
                    continue
                if max_bytes is not None and total_bytes >= max_bytes:
                    budget_hit = True
                    break
                remaining_bytes = (max_bytes - total_bytes) if max_bytes is not None else None
                res = ingest_gefs_run_lead(
                    archive,
                    run_s,
                    lead_h,
                    grid=grid,
                    fields=selected_fields,
                    members=members,
                    base_url=base_url,
                    fetch_fn=active_fetch,
                    decoder_fn=decoder_fn,
                    bbox=bbox,
                    revision=revision,
                    evidence_kind=evidence_kind,
                    expiry_hours=expiry_hours,
                    forecast_info_contains=forecast_info_contains,
                    max_bytes=remaining_bytes,
                    source_id=source_id,
                    now_utc=now_s,
                    received_utc=received_utc or now_s,
                    max_workers=workers,
                    skip_existing=resume,
                    existing_keys=existing_keys if resume else None,
                )
                for f_name, f_info in res["fields"].items():
                    if f_info.get("stored"):
                        existing_keys.add((f_name, run_s, valid_s))
                total_written += res["slices_written"]
                total_dedup += res["slices_deduplicated"]
                total_bytes += res["bytes_fetched"]
                total_range_reqs += res["range_requests"]
                total_idx_reqs += res["idx_requests"]
                errors.extend(res["errors"])
                for fmeta in res["fields"].values():
                    missing_member_slices += int(fmeta.get("missing_member_count", 0))
                if res["fields_unavailable"]:
                    had_unavailable_field = True
                if res["budget_hit"]:
                    budget_hit = True

                last_run_s = run_s
                if last_valid_s is None or res["valid_utc"] > last_valid_s:
                    last_valid_s = res["valid_utc"]

                if not res["fields_unavailable"] and not res["budget_hit"]:
                    completed_set.add(key)
                    completed_list.append(key)
                    if len(completed_list) > GEFS_DEFAULT_MAX_COMPLETED_CURSOR:
                        completed_list = completed_list[-GEFS_DEFAULT_MAX_COMPLETED_CURSOR:]
                        completed_set = set(completed_list)

                # Persist checkpoint incrementally for crash-safe resumption.
                cp_status = "partial" if (res["fields_unavailable"] or res["errors"] or res["budget_hit"]) else "ok"
                archive.update_sync_checkpoint(
                    source_id,
                    last_run_utc=last_run_s,
                    last_valid_utc=last_valid_s,
                    last_success_utc=now_s if cp_status == "ok" else None,
                    cursor={
                        "grid": grid,
                        "fields": list(selected_fields),
                        "completed_run_leads": completed_list,
                    },
                    status=cp_status,
                    error_code=res["errors"][0]["code"] if res["errors"] else None,
                    error_message=None,
                    records_ingested_delta=res["slices_written"],
                    bytes_ingested_delta=res["bytes_fetched"],
                    updated_utc=now_s,
                )
                if budget_hit:
                    break
            if budget_hit:
                break
    finally:
        if close_client is not None:
            close_client()

    if errors or had_unavailable_field or budget_hit:
        overall_status = "partial" if (total_written > 0 or total_dedup > 0 or total_skipped > 0) else "error"
    else:
        overall_status = "ok"

    # Write final status if nothing ran (e.g. all cached or zero runs).
    if total_written == 0 and total_dedup == 0 and not errors:
        archive.update_sync_checkpoint(
            source_id,
            last_run_utc=last_run_s,
            last_valid_utc=last_valid_s,
            last_success_utc=now_s if overall_status == "ok" else None,
            cursor={
                "grid": grid,
                "fields": list(selected_fields),
                "completed_run_leads": completed_list,
            },
            status=overall_status,
            records_ingested_delta=0,
            bytes_ingested_delta=0,
            updated_utc=now_s,
        )

    result = {
        "schema_version": GEFS_SCHEMA_VERSION,
        "source": source_id,
        "grid": grid,
        "status": overall_status,
        "runs_processed": runs_processed,
        "slices_written": total_written,
        "slices_deduplicated": total_dedup,
        "slices_skipped_cached": total_skipped,
        "missing_member_slices": missing_member_slices,
        "idx_requests": total_idx_reqs,
        "range_requests": total_range_reqs,
        "bytes_fetched": total_bytes,
        "budget_hit": budget_hit,
        "full_file_downloaded": False,
        "errors": errors,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _check_safe_payload(result, "sync_once.")
    return result


# ---------------------------------------------------------------------------
# App-open refresh (#961)
# ---------------------------------------------------------------------------


class _RefreshStopped(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def refresh_once(
    archive: NLArchive,
    *,
    now_utc: str,
    fetch_fn: FetchFn | None = None,
    decoder_fn: DecoderFn | None = None,
    max_workers: int = DEFAULT_MAX_WORKERS,
    source_id: str = GEFS_SOURCE_ID,
) -> dict[str, Any]:
    """Bring the archive up to date with what NOAA has published.

    1. The newest published run, at ``GEFS_REFRESH_LEAD_HOURS``.
    2. Every 06 UTC run missing leads 18 or 24, back to the oldest stored run
       but at most ``GEFS_CATCH_UP_DAYS``. An empty archive does not reach back.

    A lead of a run younger than ``GEFS_OVERDUE_HOURS`` is stored only once all
    31 members are published; until then the status is ``"not_published"``. A
    member that fails to fetch holds the whole lead back. The first failure ends
    the pass with ``"error"``; the next pass continues from what is stored.
    """
    now_dt = _parse_utc(now_utc, "now_utc")
    now_s = _format_utc(now_dt)
    stop_at = time.monotonic() + GEFS_REFRESH_DEADLINE_SECONDS
    fields = GEFS_REFRESH_FIELDS
    keys = _existing_grid_keys(archive, source_id, fields=fields)
    stored = {
        (run_s, int((_parse_utc(valid_s, "valid_utc") - _parse_utc(run_s, "run_utc")) / HOUR))
        for _, run_s, valid_s in keys
    }
    floor = (
        max(now_dt - timedelta(days=GEFS_CATCH_UP_DAYS), min(_parse_utc(r, "run_utc") for r, _ in stored))
        if stored else now_dt - timedelta(hours=30)
    )

    close_client: Callable[[], None] | None = None
    if fetch_fn is None:
        fetch_fn, close_client = _make_default_httpx_fetcher(GEFS_DEFAULT_TIMEOUT_SECONDS)
    idx_cache: dict[str, FetchResponse] = {}
    totals = {"slices_written": 0, "bytes_fetched": 0}
    valid_written: list[str] = []
    completed: list[str] = []
    errors: list[dict[str, str]] = []
    pending: dict[str, int | None] = {}  # run -> first unpublished lead, None for the whole run
    gaps: list[str] = []

    def cached(url: str, headers: Mapping[str, str]) -> FetchResponse:
        if url in idx_cache:
            return idx_cache[url]
        return fetch_fn(url, headers)

    def probe(run_dt: datetime, lead: int, member: str) -> bool:
        """True if the member's inventory is published; raises on a real failure."""
        url = build_gefs_urls(run_dt, lead, member)[1]
        try:
            response = fetch_fn(url, {})
        except Exception as exc:
            raise _RefreshStopped(type(exc).__name__) from exc
        if response.status_code == 404:
            return False
        if response.status_code != 200:
            raise _RefreshStopped(f"idx_http_{response.status_code}")
        idx_cache[url] = response
        return True

    def overdue(run_dt: datetime) -> bool:
        return now_dt - run_dt >= timedelta(hours=GEFS_OVERDUE_HOURS)

    def take(run_dt: datetime, leads: Sequence[int]) -> None:
        run_s = _format_utc(run_dt)
        for lead in leads:
            if (run_s, lead) in stored:
                continue
            if time.monotonic() > stop_at:
                raise _RefreshStopped("deadline_exceeded")
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                published = list(pool.map(lambda m: probe(run_dt, lead, m), GEFS_MEMBERS))
            absent = {m for m, ok in zip(GEFS_MEMBERS, published) if not ok}
            if absent and not overdue(run_dt):
                pending[run_s] = lead  # later leads are not out either
                return
            if len(absent) == GEFS_MEMBER_COUNT:
                gaps.append(f"{run_s} f{lead:03d}")
                continue
            res = ingest_gefs_run_lead(
                archive, run_s, lead, fields=fields, fetch_fn=cached, decoder_fn=decoder_fn,
                source_id=source_id, now_utc=now_s, received_utc=now_s, max_workers=max_workers,
                allowed_missing=absent,
            )
            totals["bytes_fetched"] += res["bytes_fetched"]
            if res["held"]:
                first = res["errors"][0] if res["errors"] else {"code": "member_unavailable"}
                raise _RefreshStopped(first["code"])
            totals["slices_written"] += res["slices_written"]
            stored.add((run_s, lead))
            valid_written.append(res["valid_utc"])
            completed.append(f"{run_s}|f{lead:03d}|{res['grid']}|{','.join(sorted(fields))}")

    newest_cycle = now_dt.replace(minute=0, second=0, microsecond=0)
    newest_cycle -= timedelta(hours=newest_cycle.hour % 6)
    try:
        try:
            current: datetime | None = None
            for back in range(5):
                run_dt = newest_cycle - timedelta(hours=6 * back)
                run_s = _format_utc(run_dt)
                missing = [h for h in GEFS_REFRESH_LEAD_HOURS if (run_s, h) not in stored]
                if len(missing) < len(GEFS_REFRESH_LEAD_HOURS) or probe(run_dt, missing[0], GEFS_MEMBERS[-1]):
                    current = run_dt
                    break
                if overdue(run_dt):
                    raise _RefreshStopped("run_overdue")
                pending[run_s] = None
            if current is not None:
                take(current, GEFS_REFRESH_LEAD_HOURS)
            day = floor.replace(hour=GEFS_SCORING_CYCLE_HOUR, minute=0, second=0, microsecond=0)
            while day <= now_dt:
                if day >= floor and _format_utc(day) not in pending:
                    take(day, GEFS_SCORING_LEAD_HOURS)
                day += timedelta(days=1)
        except _RefreshStopped as stop:
            errors.append({"stage": "gefs", "code": stop.code})
    finally:
        if close_client is not None:
            close_client()

    latest_run = max((run_s for run_s, _ in stored), default=None)
    status = "error" if errors else "not_published" if pending else "ok"
    checkpoint = archive.get_sync_checkpoint(source_id)
    cursor = dict(checkpoint.cursor or {}) if checkpoint else {}
    cursor["completed_run_leads"] = [
        *cursor.get("completed_run_leads", ()), *completed,
    ][-GEFS_DEFAULT_MAX_COMPLETED_CURSOR:]
    archive.update_sync_checkpoint(
        source_id,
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


# ---------------------------------------------------------------------------
# V4 31-member ensemble adapter -> v4_event_success -> v4_live_decision
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GEFSSiteCoord:
    """Internal nearest-cell lookup input (never emitted in public/output payloads)."""

    site_id: str
    lat: float
    lon: float


def _coerce_sites(sites: Sequence[GEFSSiteCoord | Mapping[str, Any]]) -> list[tuple[str, float, float]]:
    out: list[tuple[str, float, float]] = []
    seen: set[str] = set()
    for idx, s in enumerate(sites):
        if isinstance(s, GEFSSiteCoord):
            sid, lat, lon = s.site_id, float(s.lat), float(s.lon)
        elif isinstance(s, Mapping):
            sid = str(s.get("site_id") or "").strip()
            lat = float(s["lat"])
            lon = float(s["lon"])
        else:
            raise GEFSIngestError("invalid_sites", f"sites[{idx}] must be GEFSSiteCoord or mapping.")
        if not sid or sid in seen:
            raise GEFSIngestError("invalid_sites", f"Duplicate or empty site_id {sid!r}.")
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise GEFSIngestError("invalid_sites", f"Non-finite coordinates for site {sid!r}.")
        seen.add(sid)
        out.append((sid, lat, lon))
    if not out:
        raise GEFSIngestError("invalid_sites", "At least one candidate site is required.")
    return out


def _convert_cloud_fraction(raw_value: Any, units: str | None) -> tuple[Fraction | None, str | None]:
    """Convert archived cloud cover (``%`` or ``1``) to exact ``Fraction`` in ``[0, 1]``."""
    if units not in ("%", "1"):
        return None, "incompatible_unit"
    if raw_value is None:
        return None, "member_missing"
    try:
        if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
            return None, "invalid_cloud_fraction"
        fval = float(raw_value)
        if not math.isfinite(fval):
            return None, "member_missing"
        # Use decimal string representation to avoid binary float drift.
        frac = Fraction(str(round(fval, 6)))
        if units == "%":
            frac = frac / Fraction(100)
    except (ValueError, ZeroDivisionError):
        return None, "invalid_cloud_fraction"
    if not Fraction(0) <= frac <= Fraction(1):
        return None, "invalid_cloud_fraction"
    return frac, None


def _evaluate_gefs_cloud_frame(
    *,
    member_id: int,
    site_id: str,
    valid_utc: str,
    values_by_field: Mapping[str, Any],
    units_by_field: Mapping[str, str | None],
    field_present_at_hour: Mapping[str, bool],
    assume_cell_union: bool,
    cloud_reconciliation: str,
    max_union_residual: Fraction,
    allow_total_cloud_only: bool,
    parent_unavailable_reason: str | None,
    mask_scores: tuple[Fraction, ...],
) -> dict[str, Any]:
    """Evaluate one GEFS ``(member_id, site_id, valid_utc)`` frame without renormalization."""
    m_label = MEMBER_LABELS[member_id]
    gefs_name = GEFS_MEMBERS[member_id]

    if parent_unavailable_reason is not None:
        return {
            "member_id": member_id,
            "member_label": m_label,
            "gefs_member": gefs_name,
            "site_id": site_id,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "weather_status": "missing",
            "reason": parent_unavailable_reason,
            "score_role": None,
            "overlap": None,
            "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
            "clear_fraction_exact": None,
            "reconciliation_mode": None,
            "reconciliation_residual": None,
            "reconciliation_residual_exact": None,
            "reconciliation_violation_kind": None,
        }

    # Check total_cloud_cover first (always required).
    t_frac, t_err = _convert_cloud_fraction(
        values_by_field.get("total_cloud_cover"),
        units_by_field.get("total_cloud_cover"),
    ) if field_present_at_hour.get("total_cloud_cover") else (None, "field_missing")

    if t_err == "invalid_cloud_fraction":
        return {
            "member_id": member_id,
            "member_label": m_label,
            "gefs_member": gefs_name,
            "site_id": site_id,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "weather_status": "impossible",
            "reason": "invalid_cloud_fraction",
            "score_role": None,
            "overlap": None,
            "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
            "clear_fraction_exact": None,
            "reconciliation_mode": None,
            "reconciliation_residual": None,
            "reconciliation_residual_exact": None,
            "reconciliation_violation_kind": None,
        }

    if t_frac is None:
        return {
            "member_id": member_id,
            "member_label": m_label,
            "gefs_member": gefs_name,
            "site_id": site_id,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "weather_status": "missing",
            "reason": t_err or "member_missing",
            "score_role": None,
            "overlap": None,
            "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
            "clear_fraction_exact": None,
            "reconciliation_mode": None,
            "reconciliation_residual": None,
            "reconciliation_residual_exact": None,
            "reconciliation_violation_kind": None,
        }

    # Inspect the 3 individual cloud layers (low, medium, high).
    layer_names = ("low_cloud_cover", "medium_cloud_cover", "high_cloud_cover")
    layers_archived = all(field_present_at_hour.get(ln, False) for ln in layer_names)
    if not layers_archived:
        if not allow_total_cloud_only:
            return {
                "member_id": member_id,
                "member_label": m_label,
                "gefs_member": gefs_name,
                "site_id": site_id,
                "valid_utc": valid_utc,
                "valid_local": to_st_johns_display(valid_utc),
                "weather_status": "missing",
                "reason": "cloud_layers_unavailable",
                "score_role": None,
                "overlap": None,
                "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                "clear_fraction_exact": None,
                "reconciliation_mode": None,
                "reconciliation_residual": None,
                "reconciliation_residual_exact": None,
                "reconciliation_violation_kind": None,
            }
        # Honest TCDC-only mode (e.g. pgrb2sp25 without LCDC/MCDC/HCDC): exact [1 - TCDC, 1 - TCDC].
        clear_frac = Fraction(1) - t_frac
        return {
            "member_id": member_id,
            "member_label": m_label,
            "gefs_member": gefs_name,
            "site_id": site_id,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "weather_status": "eligible",
            "reason": None,
            "score_role": SCORE_ROLE_TOTAL_CLOUD_ONLY,
            "overlap": None,
            "weather_bounds": _bound_record(clear_frac, clear_frac),
            "clear_fraction_exact": f"{clear_frac.numerator}/{clear_frac.denominator}",
            "reconciliation_mode": "total_cloud_only",
            "reconciliation_residual": None,
            "reconciliation_residual_exact": None,
            "reconciliation_violation_kind": None,
        }

    layer_fracs: list[Fraction] = []
    for ln in layer_names:
        lf, l_err = _convert_cloud_fraction(values_by_field.get(ln), units_by_field.get(ln))
        if l_err == "invalid_cloud_fraction":
            return {
                "member_id": member_id,
                "member_label": m_label,
                "gefs_member": gefs_name,
                "site_id": site_id,
                "valid_utc": valid_utc,
                "valid_local": to_st_johns_display(valid_utc),
                "weather_status": "impossible",
                "reason": "invalid_cloud_fraction",
                "score_role": None,
                "overlap": None,
                "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                "clear_fraction_exact": None,
                "reconciliation_mode": None,
                "reconciliation_residual": None,
                "reconciliation_residual_exact": None,
                "reconciliation_violation_kind": None,
            }
        if lf is None:
            return {
                "member_id": member_id,
                "member_label": m_label,
                "gefs_member": gefs_name,
                "site_id": site_id,
                "valid_utc": valid_utc,
                "valid_local": to_st_johns_display(valid_utc),
                "weather_status": "missing",
                "reason": l_err or "member_missing",
                "score_role": None,
                "overlap": None,
                "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                "clear_fraction_exact": None,
                "reconciliation_mode": None,
                "reconciliation_residual": None,
                "reconciliation_residual_exact": None,
                "reconciliation_violation_kind": None,
            }
        layer_fracs.append(lf)

    low, mid, high = layer_fracs
    residual, violation_kind = union_residual((low, mid, high), t_frac)
    residual_exact = f"{residual.numerator}/{residual.denominator}"

    if cloud_reconciliation == "exact" and residual > 0:
        return {
            "member_id": member_id,
            "member_label": m_label,
            "gefs_member": gefs_name,
            "site_id": site_id,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "weather_status": "impossible",
            "reason": "exact_union_incompatible",
            "score_role": None,
            "overlap": None,
            "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
            "clear_fraction_exact": None,
            "reconciliation_mode": "exact",
            "reconciliation_residual": float(residual),
            "reconciliation_residual_exact": residual_exact,
            "reconciliation_violation_kind": violation_kind,
        }
    if cloud_reconciliation == "envelope" and residual > max_union_residual:
        return {
            "member_id": member_id,
            "member_label": m_label,
            "gefs_member": gefs_name,
            "site_id": site_id,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "weather_status": "impossible",
            "reason": "exact_union_incompatible",
            "score_role": None,
            "overlap": None,
            "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
            "clear_fraction_exact": None,
            "reconciliation_mode": "envelope",
            "reconciliation_residual": float(residual),
            "reconciliation_residual_exact": residual_exact,
            "reconciliation_violation_kind": violation_kind,
        }

    if not assume_cell_union:
        return {
            "member_id": member_id,
            "member_label": m_label,
            "gefs_member": gefs_name,
            "site_id": site_id,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "weather_status": "unsupported",
            "reason": "common_union_assumption_disabled",
            "score_role": None,
            "overlap": None,
            "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
            "clear_fraction_exact": None,
            "reconciliation_mode": None,
            "reconciliation_residual": float(residual),
            "reconciliation_residual_exact": residual_exact,
            "reconciliation_violation_kind": violation_kind,
        }

    if cloud_reconciliation == "exact":
        candidates = overlap_candidates((low, mid, high), t_frac)
        score_bounds = column_score_bounds((low, mid, high), t_frac, mask_scores)
        score_lo, score_hi = score_bounds.minimum.value, score_bounds.maximum.value
        frame_mode = "exact"
        frame_reconciled = False
        projected_count = 1
    else:
        reconciled = reconciled_overlap_candidates(
            (low, mid, high), t_frac, max_residual=max_union_residual
        )
        r_bounds = reconciled_column_score_bounds(
            (low, mid, high), t_frac, mask_scores, max_residual=max_union_residual
        )
        candidates = reconciled.candidates
        score_lo, score_hi = r_bounds.minimum.value, r_bounds.maximum.value
        frame_mode = reconciled.mode
        frame_reconciled = reconciled.reconciled
        projected_count = len(reconciled.projected_tuples)

    score_role = (
        SCORE_ROLE_CLEAR_SKY_ONLY
        if mask_scores == DEFAULT_CLEAR_MASK_SCORES
        else SCORE_ROLE_CALLER_SUPPLIED
    )
    mask_envelopes = {
        MASK_LABELS[idx]: _bound_record(
            min(law[idx] for law in candidates),
            max(law[idx] for law in candidates),
        )
        for idx in range(8)
    }
    return {
        "member_id": member_id,
        "member_label": m_label,
        "gefs_member": gefs_name,
        "site_id": site_id,
        "valid_utc": valid_utc,
        "valid_local": to_st_johns_display(valid_utc),
        "weather_status": "eligible",
        "reason": None,
        "score_role": score_role,
        "overlap": {
            "vertex_count": len(candidates),
            "mask_envelopes": mask_envelopes,
            "score_bounds": _bound_record(score_lo, score_hi),
            "score_role": score_role,
            "reconciliation_mode": frame_mode,
            "reconciliation_residual": float(residual),
            "reconciliation_residual_exact": residual_exact,
            "reconciliation_violation_kind": violation_kind,
            "reconciled": frame_reconciled,
            "projected_tuple_count": projected_count,
        },
        "weather_bounds": _bound_record(score_lo, score_hi),
        "clear_fraction_exact": None if frame_reconciled else f"{(1 - t_frac).numerator}/{(1 - t_frac).denominator}",
        "reconciliation_mode": frame_mode,
        "reconciliation_residual": float(residual),
        "reconciliation_residual_exact": residual_exact,
        "reconciliation_violation_kind": violation_kind,
    }


def build_v4_scenarios_from_gefs_archive(
    archive: NLArchive,
    *,
    live_request: Mapping[str, Any],
    sites: Sequence[GEFSSiteCoord | Mapping[str, Any]],
    valid_start_utc: str,
    valid_end_utc: str,
    decision_cutoff_utc: str,
    viewing_direction: Mapping[str, Any] | None = None,
    source_id: str = GEFS_SOURCE_ID,
    snapshot_role: str | None = None,
    mode: str = "historical_replay",
    assume_cell_union: bool = True,
    cloud_reconciliation: str = DEFAULT_CLOUD_RECONCILIATION,
    max_union_residual: Number = DEFAULT_MAX_UNION_RESIDUAL,
    allow_total_cloud_only: bool = True,
    mask_scores: Sequence[Number] | None = None,
    now_utc: str | None = None,
    max_verbose_frames: int = 2048,
) -> dict[str, Any]:
    """Read 31-member GEFS slices causally from ``NLArchive`` into a V4 scenario payload.

    - Uses ``reconciled_column_score_bounds`` when all 4 cloud layers
      (``total/low/medium/high_cloud_cover``) are present.
    - Uses honest total-cloud clear-fraction bounds ``[1 - TCDC, 1 - TCDC]`` with
      explicit ``score_role = "gefs_total_cloud_only"`` when only ``TCDC`` is
      archived (e.g. ``pgrb2sp25``) and ``allow_total_cloud_only=True``.
    - Preserves exact 31-member identity (``0..30``, weight ``1/31``) across all
      sites and hours. Missing members are never dropped or renormalized.
    - Emits zero private coordinates; output feeds directly into
      ``resolve_event_success_payload()`` -> ``resolve_live_decision_payload()``.
    """
    req = _validate_live_request(live_request)
    reconciliation_policy, residual_limit = _validate_cloud_reconciliation(
        cloud_reconciliation, max_union_residual
    )
    parsed_scores = _validate_mask_scores(mask_scores, "mask_scores")
    _resolve_path_models(req["path_models"], None)

    site_specs = _coerce_sites(sites)
    site_ids_from_specs = tuple(s[0] for s in site_specs)
    candidate_sites = req["candidate_sites"]
    missing_sites = [s for s in candidate_sites if s not in site_ids_from_specs]
    if missing_sites:
        raise GEFSIngestError("invalid_sites", f"Missing site coordinates for: {', '.join(missing_sites)}.")
    site_coord_map = {sid: (lat, lon) for sid, lat, lon in site_specs}

    cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc")
    start_dt = _parse_utc(valid_start_utc, "valid_start_utc")
    end_dt = _parse_utc(valid_end_utc, "valid_end_utc")
    if end_dt < start_dt:
        raise GEFSIngestError("invalid_window", "valid_end_utc must be >= valid_start_utc.")
    as_of_dt = _parse_utc(now_utc, "now_utc") if now_utc is not None else req["as_of_dt"]
    now_s = _format_utc(as_of_dt)

    # Extract nearest-cell 31-member time series causally via NLArchive (privacy-safe & hash-verified).
    extracted: dict[tuple[str, str], dict[str, Any]] = {}
    all_valid_times: set[str] = set()
    units_by_field: dict[str, str | None] = {f: None for f in CLOUD_FIELDS}
    meta_by_valid: dict[str, dict[str, Any]] = {}
    ev_kinds_seen: set[str] = set()
    revisions_seen: set[str] = set()

    for site_id in candidate_sites:
        lat, lon = site_coord_map[site_id]
        for field_name in CLOUD_FIELDS:
            try:
                series_out = archive.extract_point_series(
                    source_id,
                    field_name,
                    lat,
                    lon,
                    _format_utc(start_dt),
                    _format_utc(end_dt),
                    decision_cutoff_utc=_format_utc(cutoff_dt),
                    snapshot_role=snapshot_role,
                    mode=mode,
                    now_utc=now_s,
                )
            except ArchiveValidationError as exc:
                raise GEFSIngestError(exc.code, exc.message) from exc
            extracted[(site_id, field_name)] = {}
            for row in series_out["series"]:
                v_utc = row["valid_utc"]
                all_valid_times.add(v_utc)
                extracted[(site_id, field_name)][v_utc] = row
                units_by_field[field_name] = row.get("units")
                ev_kinds_seen.add(str(row.get("evidence_kind", "unknown")))
                revisions_seen.add(str(row.get("revision", "")))
                if v_utc not in meta_by_valid:
                    meta_by_valid[v_utc] = row

    valid_times_utc = tuple(sorted(all_valid_times, key=lambda t: _parse_utc(t, "valid_utc")))
    valid_dts = tuple(_parse_utc(t, "valid_utc") for t in valid_times_utc)
    vd_by_site, vd_meta = _parse_viewing_direction(viewing_direction, candidate_sites, cutoff_dt)

    weather_ev_kind = (
        "simulation" if "simulation" in ev_kinds_seen
        else ("provider" if "provider" in ev_kinds_seen
              else ("retained" if "retained" in ev_kinds_seen else "unknown"))
    )
    parent_reason: str | None = None
    if not valid_times_utc:
        parent_reason = "gefs_archive_unavailable"
    elif (
        req["mode"] == "live_plan"
        and req["event_kind"] in ("provider", "retained")
        and weather_ev_kind == "simulation"
    ):
        parent_reason = "simulation_disallowed_for_non_simulation_plan"

    # Pre-compute per-(site, hour) directional slice.
    dir_slices: dict[str, dict[str, dict[str, Any]]] = {}
    dir_summary_by_site: dict[str, dict[str, Any]] = {}
    for site_id in candidate_sites:
        s_slices: dict[str, dict[str, Any]] = {}
        s_summary: dict[str, Any] = {}
        for t_utc, t_dt in zip(valid_times_utc, valid_dts, strict=True):
            sl = _directional_slice_for_hour(vd_by_site[site_id], t_dt)
            s_slices[t_utc] = sl
            s_summary[t_utc] = {
                "valid_local": to_st_johns_display(t_utc),
                "directional_status": sl["directional_status"],
                "alignment": sl["alignment"],
                "obstruction_causes": sl["obstruction_causes"],
                "terrain_gaps": sl["terrain_gaps"],
                "has_terrain_gap": sl["has_terrain_gap"],
                "clear_fraction": sl["clear_fraction"],
                "obstructed_fraction": sl["obstructed_fraction"],
                "unknown_fraction": sl["unknown_fraction"],
            }
        dir_slices[site_id] = s_slices
        dir_summary_by_site[site_id] = s_summary

    frame_counts_total: Counter[str] = Counter()
    frame_counts_by_site: dict[str, Counter[str]] = {s: Counter() for s in candidate_sites}
    score_roles_seen: set[str] = set()
    reconciled_frames_count = 0
    total_cloud_only_frames_count = 0

    member_weather_bounds: dict[str, dict[int, tuple[Fraction, Fraction]]] = {s: {} for s in candidate_sites}
    member_combined_bounds: dict[str, dict[int, tuple[Fraction, Fraction]]] = {s: {} for s in candidate_sites}
    member_weather_complete: dict[str, dict[int, bool]] = {s: {} for s in candidate_sites}
    member_combined_complete: dict[str, dict[int, bool]] = {s: {} for s in candidate_sites}

    paired_complete_members: list[int] = []
    paired_missing_members: list[int] = []
    paired_combined_complete_members: list[int] = []
    paired_combined_missing_members: list[int] = []
    verbose_frames: list[dict[str, Any]] = []
    member_records: list[dict[str, Any]] = []

    for m in GEFS_MEMBER_IDS:
        m_all_weather_ok = bool(valid_times_utc)
        m_all_combined_ok = bool(valid_times_utc)
        m_site_summary: dict[str, Any] = {}

        for site_id in candidate_sites:
            s_w_ok = bool(valid_times_utc)
            s_c_ok = bool(valid_times_utc)
            w_hour_lowers: list[Fraction] = []
            w_hour_uppers: list[Fraction] = []
            c_hour_lowers: list[Fraction] = []
            c_hour_uppers: list[Fraction] = []
            site_reasons: set[str] = set()

            for t_utc in valid_times_utc:
                vals_f: dict[str, Any] = {}
                units_f: dict[str, str | None] = {}
                present_f: dict[str, bool] = {}
                for fn in CLOUD_FIELDS:
                    row = extracted[(site_id, fn)].get(t_utc)
                    present_f[fn] = row is not None
                    if row is None:
                        vals_f[fn] = None
                        units_f[fn] = units_by_field.get(fn)
                        continue
                    units_f[fn] = row.get("units")
                    row_mids = row.get("member_ids")
                    row_vals = row.get("values")
                    if isinstance(row_mids, list) and isinstance(row_vals, list) and m in row_mids:
                        vals_f[fn] = row_vals[row_mids.index(m)]
                    else:
                        vals_f[fn] = None

                fmeta = _evaluate_gefs_cloud_frame(
                    member_id=m,
                    site_id=site_id,
                    valid_utc=t_utc,
                    values_by_field=vals_f,
                    units_by_field=units_f,
                    field_present_at_hour=present_f,
                    assume_cell_union=assume_cell_union,
                    cloud_reconciliation=reconciliation_policy,
                    max_union_residual=residual_limit,
                    allow_total_cloud_only=allow_total_cloud_only,
                    parent_unavailable_reason=parent_reason,
                    mask_scores=parsed_scores,
                )
                w_status = fmeta["weather_status"]
                frame_counts_total[w_status] += 1
                frame_counts_by_site[site_id][w_status] += 1
                if fmeta.get("score_role"):
                    score_roles_seen.add(str(fmeta["score_role"]))
                if w_status == "eligible" and fmeta.get("reconciliation_mode") == "envelope":
                    reconciled_frames_count += 1
                if w_status == "eligible" and fmeta.get("reconciliation_mode") == "total_cloud_only":
                    total_cloud_only_frames_count += 1

                w_lo = Fraction(fmeta["weather_bounds"]["lower_exact"])
                w_hi = Fraction(fmeta["weather_bounds"]["upper_exact"])
                w_hour_lowers.append(w_lo)
                w_hour_uppers.append(w_hi)

                if w_status != "eligible":
                    s_w_ok = False
                    s_c_ok = False
                    if fmeta["reason"]:
                        site_reasons.add(fmeta["reason"])

                dsl = dir_slices[site_id][t_utc]
                d_lo: Fraction = dsl["lower_factor"]
                d_hi: Fraction = dsl["upper_factor"]
                if dsl["directional_status"] == "obstructed":
                    c_lo, c_hi = Fraction(0), Fraction(0)
                    c_status = "obstructed"
                elif w_status != "eligible":
                    c_lo, c_hi = Fraction(0), d_hi
                    c_status = "unresolved_weather"
                elif dsl["has_terrain_gap"]:
                    if vd_meta["provided"]:
                        c_lo, c_hi = Fraction(0), d_hi
                        c_status = "unresolved_terrain"
                        s_c_ok = False
                        site_reasons.update(dsl["terrain_gaps"])
                    else:
                        # Weather-only mode when caller explicitly omits viewing_direction.
                        c_lo, c_hi = w_lo, w_hi
                        c_status = "eligible_weather_only"
                        site_reasons.add("viewing_direction_unavailable")
                else:
                    c_lo = max(Fraction(0), w_lo + d_lo - Fraction(1))
                    c_hi = min(w_hi, d_hi)
                    c_status = "eligible"

                c_hour_lowers.append(c_lo)
                c_hour_uppers.append(c_hi)

                fmeta["directional_status"] = dsl["directional_status"]
                fmeta["obstruction_causes"] = dsl["obstruction_causes"]
                fmeta["terrain_gaps"] = dsl["terrain_gaps"]
                fmeta["combined_status"] = c_status
                fmeta["combined_bounds"] = _bound_record(c_lo, c_hi)
                if len(verbose_frames) < max_verbose_frames:
                    verbose_frames.append(fmeta)

            if valid_times_utc:
                h_count = Fraction(len(valid_times_utc))
                m_w_lo = sum(w_hour_lowers, Fraction(0)) / h_count
                m_w_hi = sum(w_hour_uppers, Fraction(0)) / h_count
                m_c_lo = sum(c_hour_lowers, Fraction(0)) / h_count
                m_c_hi = sum(c_hour_uppers, Fraction(0)) / h_count
            else:
                m_w_lo, m_w_hi = Fraction(0), Fraction(1)
                m_c_lo, m_c_hi = Fraction(0), Fraction(1)

            member_weather_bounds[site_id][m] = (m_w_lo, m_w_hi)
            member_combined_bounds[site_id][m] = (m_c_lo, m_c_hi)
            member_weather_complete[site_id][m] = s_w_ok
            member_combined_complete[site_id][m] = s_c_ok
            if not s_w_ok:
                m_all_weather_ok = False
            if not s_c_ok:
                m_all_combined_ok = False

            m_site_summary[site_id] = {
                "weather_complete": s_w_ok,
                "combined_complete": s_c_ok,
                "weather_bounds": _bound_record(m_w_lo, m_w_hi),
                "combined_bounds": _bound_record(m_c_lo, m_c_hi),
                "reasons": sorted(site_reasons),
            }

        if m_all_weather_ok:
            paired_complete_members.append(m)
        else:
            paired_missing_members.append(m)
        if m_all_combined_ok:
            paired_combined_complete_members.append(m)
        else:
            paired_combined_missing_members.append(m)

        member_records.append({
            "member_id": m,
            "member_label": MEMBER_LABELS[m],
            "gefs_member": GEFS_MEMBERS[m],
            "weight": _fraction_record(Fraction(1, GEFS_MEMBER_COUNT)),
            "paired_weather_complete": m_all_weather_ok,
            "paired_combined_complete": m_all_combined_ok,
            "sites": m_site_summary,
        })

    mass_ok = (
        len(paired_complete_members) + len(paired_missing_members) == GEFS_MEMBER_COUNT
        and len(paired_combined_complete_members) + len(paired_combined_missing_members) == GEFS_MEMBER_COUNT
    )
    if not mass_ok:
        raise GEFSIngestError("mass_conservation_failed", "GEFS 31-member mass failed to sum to 1.")

    n_frac = Fraction(GEFS_MEMBER_COUNT)
    sites_summary: dict[str, Any] = {}
    for site_id in candidate_sites:
        w_comp = sum(1 for ok in member_weather_complete[site_id].values() if ok)
        w_unres = GEFS_MEMBER_COUNT - w_comp
        c_comp = sum(1 for ok in member_combined_complete[site_id].values() if ok)
        c_unres = GEFS_MEMBER_COUNT - c_comp
        w_lo = sum((b[0] for b in member_weather_bounds[site_id].values()), Fraction(0)) / n_frac
        w_hi = sum((b[1] for b in member_weather_bounds[site_id].values()), Fraction(0)) / n_frac
        c_lo = sum((b[0] for b in member_combined_bounds[site_id].values()), Fraction(0)) / n_frac
        c_hi = sum((b[1] for b in member_combined_bounds[site_id].values()), Fraction(0)) / n_frac
        svd = vd_by_site[site_id]
        sites_summary[site_id] = {
            "site_id": site_id,
            "access_status": svd["access_status"],
            "access_disposition": svd["access_disposition"],
            "access_reasons": list(svd["access_reasons"]),
            "darkness_cannot_prove_access": True,
            "viewing_overall_status": svd["overall_status"],
            "viewing_available": bool(svd["available"]),
            "viewing_missing_reasons": list(svd["missing_reasons"]),
            "frame_counts": {
                "total": len(valid_times_utc) * GEFS_MEMBER_COUNT,
                "eligible": frame_counts_by_site[site_id]["eligible"],
                "impossible": frame_counts_by_site[site_id]["impossible"],
                "missing": frame_counts_by_site[site_id]["missing"],
                "unsupported": frame_counts_by_site[site_id]["unsupported"],
            },
            "weather_coverage": {
                "complete_members": w_comp,
                "unresolved_members": w_unres,
                "present_mass": _fraction_record(Fraction(w_comp, GEFS_MEMBER_COUNT)),
                "missing_mass": _fraction_record(Fraction(w_unres, GEFS_MEMBER_COUNT)),
                "score_bounds": _bound_record(w_lo, w_hi),
                "renormalization_applied": False,
            },
            "combined_directional": {
                "complete_members": c_comp,
                "unresolved_members": c_unres,
                "present_mass": _fraction_record(Fraction(c_comp, GEFS_MEMBER_COUNT)),
                "missing_mass": _fraction_record(Fraction(c_unres, GEFS_MEMBER_COUNT)),
                "score_bounds": _bound_record(c_lo, c_hi),
                "renormalization_applied": False,
                "directional_hours": dir_summary_by_site[site_id],
            },
        }

    paired_comparisons: list[dict[str, Any]] = []
    for i, site_a in enumerate(candidate_sites):
        for site_b in candidate_sites[i + 1:]:
            w_lo = sum(
                (member_weather_bounds[site_a][m][0] - member_weather_bounds[site_b][m][1] for m in GEFS_MEMBER_IDS),
                Fraction(0),
            ) / n_frac
            w_hi = sum(
                (member_weather_bounds[site_a][m][1] - member_weather_bounds[site_b][m][0] for m in GEFS_MEMBER_IDS),
                Fraction(0),
            ) / n_frac
            c_lo = sum(
                (member_combined_bounds[site_a][m][0] - member_combined_bounds[site_b][m][1] for m in GEFS_MEMBER_IDS),
                Fraction(0),
            ) / n_frac
            c_hi = sum(
                (member_combined_bounds[site_a][m][1] - member_combined_bounds[site_b][m][0] for m in GEFS_MEMBER_IDS),
                Fraction(0),
            ) / n_frac
            paired_comparisons.append({
                "site_a": site_a,
                "site_b": site_b,
                "weather_difference_bounds": _bound_record(w_lo, w_hi),
                "combined_difference_bounds": _bound_record(c_lo, c_hi),
                "member_identity_preserved": True,
                "renormalization_applied": False,
            })

    first_meta = meta_by_valid[valid_times_utc[0]] if valid_times_utc else None
    last_meta = meta_by_valid[valid_times_utc[-1]] if valid_times_utc else None
    paired_input_mass = Fraction(len(paired_complete_members), GEFS_MEMBER_COUNT)
    paired_missing_mass = Fraction(len(paired_missing_members), GEFS_MEMBER_COUNT)
    combined_input_mass = Fraction(len(paired_combined_complete_members), GEFS_MEMBER_COUNT)
    combined_missing_mass = Fraction(len(paired_combined_missing_members), GEFS_MEMBER_COUNT)

    if total_cloud_only_frames_count > 0 and len(score_roles_seen) == 1:
        primary_score_role = SCORE_ROLE_TOTAL_CLOUD_ONLY
    elif score_roles_seen == {SCORE_ROLE_CLEAR_SKY_ONLY}:
        primary_score_role = SCORE_ROLE_CLEAR_SKY_ONLY
    elif len(score_roles_seen) > 1:
        primary_score_role = "mixed"
    else:
        primary_score_role = next(iter(score_roles_seen), None)

    gaps: list[dict[str, str]] = list(req["gaps"])
    if parent_reason is not None:
        gaps.append({"stage": "weather", "code": parent_reason, "message": f"GEFS archive unavailable ({parent_reason})."})
    if primary_score_role == SCORE_ROLE_TOTAL_CLOUD_ONLY:
        gaps.append({
            "stage": "cloud_layers",
            "code": SCORE_ROLE_TOTAL_CLOUD_ONLY,
            "message": "Only total_cloud_cover (TCDC) archived; using honest [1 - TCDC, 1 - TCDC] clear-fraction bounds without fabricating LCDC/MCDC/HCDC.",
        })
    if not vd_meta["provided"] or vd_meta["status"] != "available":
        gaps.append({
            "stage": "viewing_direction",
            "code": str(vd_meta["reason"] or "viewing_direction_unavailable"),
            "message": "Directional viewing path is unavailable or excluded at decision cutoff.",
        })

    if parent_reason is not None or not valid_times_utc:
        status = "unavailable"
    elif paired_missing_members or (vd_meta["provided"] and paired_combined_missing_members) or not vd_meta["provided"]:
        status = "partial"
    else:
        status = "ready"

    evidence_kinds = sorted({k for k in (req["event_kind"], weather_ev_kind, vd_meta["evidence_kind"]) if k})
    has_simulation = "simulation" in evidence_kinds or bool(vd_meta["has_simulation"])
    overall_ev_kind = "simulation" if has_simulation else weather_ev_kind

    digest = _sha256_hex(canonical_json({
        "schema_version": SCENARIOS_SCHEMA_VERSION,
        "source": source_id,
        "request_id": req["request_id"],
        "cutoff_utc": _format_utc(cutoff_dt),
        "valid_times_utc": list(valid_times_utc),
        "candidate_sites": list(candidate_sites),
        "member_count": GEFS_MEMBER_COUNT,
        "score_role": primary_score_role,
        "paired_complete": len(paired_complete_members),
        "paired_missing": len(paired_missing_members),
    }))

    result = {
        "schema_version": SCENARIOS_SCHEMA_VERSION,
        "scenario_id": f"v4gefs-{digest[:24]}",
        "status": status,
        "mode": req["mode"],
        "request_id": req["request_id"],
        "trace_id": req["trace_id"],
        "plan_id": req["plan_id"],
        "plan_revision": req["plan_revision"],
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": _format_utc(cutoff_dt),
        "decision_cutoff_local": to_st_johns_display(_format_utc(cutoff_dt)),
        "as_of_utc": now_s,
        "as_of_local": to_st_johns_display(now_s),
        "score_role": primary_score_role,
        "weather_provenance": {
            "source": source_id,
            "provider_attribution": GEFS_PROVIDER_ATTRIBUTION,
            "licence": GEFS_LICENCE,
            "revision": ",".join(sorted(r for r in revisions_seen if r)) or None,
            "run_utc": first_meta["run_utc"] if first_meta else None,
            "run_local": to_st_johns_display(first_meta["run_utc"]) if first_meta else None,
            "release_utc": last_meta["release_utc"] if last_meta else None,
            "received_utc": last_meta["received_utc"] if last_meta else None,
            "received_local": to_st_johns_display(last_meta["received_utc"]) if last_meta else None,
            "expires_utc": first_meta["expires_utc"] if first_meta else None,
            "expires_local": to_st_johns_display(first_meta["expires_utc"]) if first_meta and first_meta["expires_utc"] else None,
            "valid_times_utc": list(valid_times_utc),
            "valid_times_local": [to_st_johns_display(t) for t in valid_times_utc],
            "units": dict(units_by_field),
            "evidence_kind": weather_ev_kind,
            "member_index_convention": "0=gec00,1..30=gep01..gep30",
        },
        "viewing_direction_provenance": vd_meta,
        "candidate_sites": list(candidate_sites),
        "nominal_footprints_km": {
            sid: [float(v) for v in bounds]
            for sid, bounds in _nominal_site_footprints(candidate_sites, None).items()
        },
        "assume_cell_union": assume_cell_union,
        "cloud_reconciliation_policy": reconciliation_policy,
        "max_union_residual": _fraction_record(residual_limit),
        "reconciled_frames_count": reconciled_frames_count,
        "total_cloud_only_frames_count": total_cloud_only_frames_count,
        "coverage": {
            "member_count": GEFS_MEMBER_COUNT,
            "cloud_reconciliation_policy": reconciliation_policy,
            "max_union_residual": _fraction_record(residual_limit),
            "reconciled_frames_count": reconciled_frames_count,
            "total_cloud_only_frames_count": total_cloud_only_frames_count,
            "frames": {
                "total": sum(frame_counts_total.values()),
                "eligible": frame_counts_total["eligible"],
                "reconciled": reconciled_frames_count,
                "impossible": frame_counts_total["impossible"],
                "missing": frame_counts_total["missing"],
                "unsupported": frame_counts_total["unsupported"],
            },
            "eligible_by_site": {
                sid: frame_counts_by_site[sid]["eligible"] for sid in candidate_sites
            },
            "paired_complete_members": len(paired_complete_members),
            "paired_complete_member_ids": paired_complete_members,
            "paired_missing_members": len(paired_missing_members),
            "paired_missing_member_ids": paired_missing_members,
            "paired_input_mass": _fraction_record(paired_input_mass),
            "paired_missing_mass": _fraction_record(paired_missing_mass),
            "combined_paired_complete_members": len(paired_combined_complete_members),
            "combined_paired_missing_members": len(paired_combined_missing_members),
            "combined_input_mass": _fraction_record(combined_input_mass),
            "combined_missing_mass": _fraction_record(combined_missing_mass),
            "total_mass": _fraction_record(paired_input_mass + paired_missing_mass),
            "mass_conservation_ok": mass_ok,
            "renormalization_applied": False,
        },
        "sites": sites_summary,
        "paired_comparisons": paired_comparisons,
        "path_hypotheses": {},
        "members": member_records,
        "frames": verbose_frames,
        "frames_truncated": sum(frame_counts_total.values()) > len(verbose_frames),
        "gaps": gaps,
        "evidence_kind": overall_ev_kind,
        "evidence_separation": {
            "event_evidence_kind": req["event_kind"],
            "weather_evidence_kind": weather_ev_kind,
            "viewing_direction_evidence_kind": vd_meta["evidence_kind"],
            "evidence_kinds_present": evidence_kinds,
            "contains_provider": "provider" in evidence_kinds,
            "contains_retained": "retained" in evidence_kinds,
            "contains_simulation": has_simulation,
            "contains_unknown": "unknown" in evidence_kinds,
        },
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "ensemble_mean_substituted": False,
        "demo_fallback_used": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "private_coordinates_redacted": True,
        "handoff_target": "M6.5.3/#844",
    }
    _check_safe_payload(result, "")
    return result


# ---------------------------------------------------------------------------
# CLI entrypoint: python -B -m avalon.nl_gefs_ingest
# ---------------------------------------------------------------------------

def _parse_csv_ints(raw: str) -> tuple[int, ...]:
    items = [tok.strip() for tok in raw.split(",") if tok.strip()]
    try:
        return tuple(int(tok) for tok in items)
    except ValueError as exc:
        raise GEFSIngestError("invalid_input", f"Expected comma-separated integers; got {raw!r}.") from exc


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -B -m avalon.nl_gefs_ingest",
        description="Resumable NOAA GEFS v12 (31-member) byte-range ingestor for the local NL archive.",
    )
    parser.add_argument("--archive-dir", default=None, help="Override local NL archive directory.")
    parser.add_argument("--grid", default=GEFS_DEFAULT_GRID, choices=sorted(GEFS_GRID_FILES))
    parser.add_argument(
        "--fields",
        default=",".join(GEFS_DEFAULT_FIELDS),
        help=f"Comma-separated canonical fields (supported: {','.join(sorted(GEFS_FIELD_SPECS))}).",
    )
    parser.add_argument("--run-utc", action="append", default=None, help="Explicit cycle UTC (repeatable).")
    parser.add_argument("--start-utc", default=None, help="Start UTC for cycle backfill.")
    parser.add_argument("--end-utc", default=None, help="End UTC for cycle backfill.")
    parser.add_argument("--cycle-hours", default="18", help="Comma-separated cycle hours (0,6,12,18).")
    parser.add_argument("--leads", default=None, help="Comma-separated lead hours (default: 0..384h GEFS cadence).")
    parser.add_argument("--max-runs", type=int, default=None, help="Optional cap on runs per invocation.")
    parser.add_argument("--max-bytes", type=int, default=None, help="Optional cap on bytes fetched.")
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_MAX_WORKERS,
        help=f"Bounded worker threads for GEFS member fetches (1..{MAX_WORKERS_LIMIT}, default: {DEFAULT_MAX_WORKERS}).",
    )
    parser.add_argument("--revision", default="r1", help="Archive revision tag.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned URLs and exit without fetching.")
    parser.add_argument("--no-resume", action="store_true", help="Ignore sync checkpoint cursor.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    fields = tuple(tok.strip() for tok in args.fields.split(",") if tok.strip())
    _validate_fields(fields)
    cycle_hours = _parse_csv_ints(args.cycle_hours)
    leads = _parse_csv_ints(args.leads) if args.leads is not None else GEFS_DEFAULT_LEAD_HOURS
    _validate_lead_hours(leads)
    now_dt = datetime.now(timezone.utc)

    if args.dry_run:
        runs = _enumerate_run_dts(
            run_utcs=args.run_utc,
            start_utc=args.start_utc,
            end_utc=args.end_utc,
            cycle_hours=cycle_hours,
            now_dt=now_dt,
        )
        if args.max_runs is not None:
            runs = runs[:args.max_runs]
        sample_urls = []
        for r in runs[:1]:
            g_url, i_url = build_gefs_urls(r, leads[0], GEFS_MEMBERS[0], grid=args.grid)
            sample_urls.append({"grib_url": g_url, "idx_url": i_url})
        print(
            json.dumps(
                {
                    "schema_version": GEFS_SCHEMA_VERSION,
                    "dry_run": True,
                    "source": GEFS_SOURCE_ID,
                    "grid": args.grid,
                    "fields": list(fields),
                    "member_count": GEFS_MEMBER_COUNT,
                    "runs": [_format_utc(r) for r in runs],
                    "lead_count": len(leads),
                    "planned_idx_requests": len(runs) * len(leads) * GEFS_MEMBER_COUNT,
                    "max_range_requests": len(runs) * len(leads) * GEFS_MEMBER_COUNT * len(fields),
                    "sample_urls": sample_urls,
                    "full_file_downloaded": False,
                    "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                },
                indent=2,
            )
        )
        return 0

    archive_dir = resolve_archive_dir(args.archive_dir)
    with NLArchive(archive_dir) as archive:
        summary = sync_once(
            archive,
            run_utcs=args.run_utc,
            start_utc=args.start_utc,
            end_utc=args.end_utc,
            cycle_hours=cycle_hours,
            lead_hours=leads,
            fields=fields,
            grid=args.grid,
            revision=args.revision,
            max_runs=args.max_runs,
            max_bytes=args.max_bytes,
            now_utc=_format_utc(now_dt),
            resume=not args.no_resume,
            max_workers=_validate_max_workers(args.workers),
        )
    print(json.dumps(summary, indent=2))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
