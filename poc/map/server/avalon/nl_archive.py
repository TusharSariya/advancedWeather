"""Append-only local Island of Newfoundland weather & context archive (M7.1.1 / #901).

Stores multi-source 2D/3D numerical arrays (e.g., WeatherNext 3 ``64xHxW``,
GEFS ``31xHxW``, HRDPS ``HxW``, GOES-19 ``HxW``, MRDEM ``HxW``) and point /
station / ephemeris / context JSON records outside Git in a private local
directory (default ``~/.local/state/advancedWeather/nl-archive``, ``0o700``
directories and ``0o600`` files).

Enforces:
- ADR 0001: Separate ``run_utc``, ``release_utc``, ``received_utc``,
  ``valid_utc``, and ``expires_utc`` timestamps; UTC joins;
  ``America/St_Johns`` display helpers; strict causal ``decision_cutoff_utc``
  filtering excluding records with ``received_utc > cutoff`` or
  ``release_utc > cutoff``.
- ADR 0002: Explicit provider attribution, licence, units, ``evidence_kind``,
  and ``probability_claim_status = "uncalibrated-withheld"``; no silent
  fallback on missing/corrupt blobs; expired forecasts are never served as
  ``live`` operational advice while remaining queryable for
  ``historical_replay`` / backtesting.
- Dual append-only retention (no destructive purge):
  - ``latest_valid`` tracks the newest ``run_utc`` + ``revision`` for each
    ``(source, field, valid_utc)`` via ``is_latest_for_valid`` / ``superseded``
    flags while keeping every superseded row intact.
  - ``departure_18z`` pins daily 18Z pre-departure snapshots for causal replay.
- Replay safety: ``read_only=True`` opens SQLite strictly with
  ``?mode=ro&immutable=1``, creates zero files/dirs/sidecars, and performs zero
  ``chmod`` or write PRAGMAs, compatible with ``v4_replay.local_guard()``.
- Privacy: ``coverage_summary()`` and ``extract_point_series()`` never emit
  forbidden raw coordinate keys or local filesystem paths.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import threading
from typing import Any, Callable, Iterator, Sequence
import zlib

import numpy as np

from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PlanValidationError,
    _format_utc,
    canonical_json,
    parse_rfc3339_instant,
    to_st_johns_display,
)
from .provider_cache_policy import (
    FORBIDDEN_COORDINATE_KEYS,
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
)

try:
    import blosc2 as _blosc2  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional fallback tested explicitly
    _blosc2 = None


ARCHIVE_SCHEMA_VERSION = "avalon-nl-archive/v1"
ARCHIVE_USER_VERSION = 90101
DEFAULT_ARCHIVE_DIR_ENV = "ADVANCED_WEATHER_NL_ARCHIVE_DIR"
DEFAULT_ARCHIVE_DIR = Path.home() / ".local" / "state" / "advancedWeather" / "nl-archive"

CATALOGS_DIRNAME = "catalogs"
LEGACY_CATALOG_NAME = "catalog.sqlite"
DEFAULT_LEGACY_BACKUP_NAME = "catalog.sqlite.legacy-bak"
VALID_LAYOUTS = ("per_source", "legacy")

GRID_META_DEDUP_THRESHOLD_BYTES = 1024
GRID_META_REF_KEY = "$grid_meta_ref"

NL_ISLAND_BBOX: dict[str, float] = {
    "lat_min": 46.5,
    "lat_max": 51.7,
    "lon_min": -59.5,
    "lon_max": -52.5,
}

SNAPSHOT_ROLES = ("latest_valid", "departure_18z", "both")
RECORD_TIERS = ("live", "historical_archive")
QUERY_MODES = ("live", "historical_replay", "any")

CODEC_BLOSC2_ZSTD = "blosc2-zstd"
CODEC_ZLIB = "zlib"
SUPPORTED_CODECS = (CODEC_BLOSC2_ZSTD, CODEC_ZLIB)

_DTYPE_MAP: dict[str, np.dtype[Any]] = {
    "float32": np.dtype("<f4"),
    "float64": np.dtype("<f8"),
    "int16": np.dtype("<i2"),
    "int32": np.dtype("<i4"),
    "uint8": np.dtype("u1"),
    "uint16": np.dtype("<u2"),
}
_INT_DEFAULT_NODATA: dict[str, int] = {
    "uint8": 255,
    "uint16": 65535,
    "int16": -32768,
    "int32": -2147483648,
}

_SOURCE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_RAW_COORD_PAIR_RE = re.compile(
    r"^\s*[+-]?(?:\d+(?:\.\d+)?)\s*,\s*[+-]?(?:\d+(?:\.\d+)?)\s*$"
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_CHECKPOINT_STATUSES = ("idle", "ok", "partial", "error", "backfilling")


class NLArchiveError(ValueError):
    """Base error for NLArchive operations."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ArchiveIntegrityError(NLArchiveError):
    """Raised when a blob or catalog integrity check fails (no silent fallback)."""


class ArchiveReadOnlyError(NLArchiveError):
    """Raised when a write operation is attempted on a read-only archive."""


class ArchiveValidationError(NLArchiveError):
    """Raised when archive inputs violate schema, clock, privacy, or domain rules."""


def resolve_archive_dir(archive_dir: str | Path | None = None) -> Path:
    """Resolve the archive directory path without creating it."""
    if archive_dir is not None:
        raw = Path(archive_dir)
    else:
        env_val = os.environ.get(DEFAULT_ARCHIVE_DIR_ENV)
        raw = Path(env_val) if env_val else DEFAULT_ARCHIVE_DIR
    return raw.expanduser().resolve()


def _discover_per_source_dbs(catalogs_dir: Path) -> list[tuple[str, Path]]:
    """Return sorted ``(source, db_path)`` pairs for ``catalogs/<source>.sqlite``."""
    if not catalogs_dir.is_dir():
        return []
    found: list[tuple[str, Path]] = []
    for entry in sorted(catalogs_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith(".") or not entry.is_file() or entry.suffix != ".sqlite":
            continue
        source = entry.stem
        if not _SOURCE_ID_RE.fullmatch(source) or ".." in source:
            raise ArchiveValidationError(
                "invalid_catalog_name",
                "Discovered per-source catalog has an invalid source identifier.",
            )
        found.append((source, entry))
    return found


def archive_exists(archive_dir: str | Path | None = None) -> bool:
    """Return ``True`` if ``archive_dir`` holds a per-source or legacy NLArchive catalog.

    Never creates directories, files, or sidecars.
    """
    resolved = resolve_archive_dir(archive_dir)
    if (resolved / LEGACY_CATALOG_NAME).is_file():
        return True
    catalogs_dir = resolved / CATALOGS_DIRNAME
    if not catalogs_dir.is_dir():
        return False
    for entry in catalogs_dir.iterdir():
        if entry.name.startswith(".") or not entry.is_file() or entry.suffix != ".sqlite":
            continue
        return True
    return False


def _sanitize_cli_message(message: str, archive_dir: Path | None = None) -> str:
    """Strip local paths and catalog filenames from CLI output."""
    text = str(message)
    if archive_dir is not None:
        text = text.replace(str(archive_dir), "<archive>")
    home = str(Path.home())
    if home:
        text = text.replace(home, "~")
    text = re.sub(r"[A-Za-z0-9._-]+\.sqlite(?:-(?:wal|shm|journal)|\.legacy-bak)?", "<catalog>", text)
    return text


def _parse_utc(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise ArchiveValidationError("invalid_timestamp", f"{label}: {exc.message}") from exc


def _parse_utc_str(value: Any, label: str) -> str:
    return _format_utc(_parse_utc(value, label))


def _parse_optional_utc_str(value: Any, label: str) -> str | None:
    if value is None:
        return None
    return _parse_utc_str(value, label)


def _require_safe_id(value: Any, label: str, *, pattern: re.Pattern[str] = _SAFE_ID_RE,
                     max_len: int = 128) -> str:
    if type(value) is not str or not value or len(value) > max_len:
        raise ArchiveValidationError("invalid_input", f"'{label}' must be a non-empty string (max {max_len} chars).")
    if _RAW_COORD_PAIR_RE.fullmatch(value):
        raise ArchiveValidationError(
            "private_coordinates_forbidden",
            f"Raw coordinate pairs are forbidden in '{label}'.",
        )
    lowered = value.lower()
    if any(tok in lowered for tok in ("lat=", "lon=", "lng=", "latitude=", "longitude=", "gps=")):
        raise ArchiveValidationError(
            "private_coordinates_forbidden",
            f"Raw coordinate labels are forbidden in '{label}'.",
        )
    if not pattern.fullmatch(value):
        raise ArchiveValidationError("invalid_input", f"'{label}' contains disallowed characters or format.")
    if ".." in value:
        raise ArchiveValidationError("invalid_input", f"'{label}' must not contain '..'.")
    return value


def _require_enum(value: Any, allowed: tuple[str, ...], label: str) -> str:
    if type(value) is not str or value not in allowed:
        raise ArchiveValidationError("invalid_enum", f"'{label}' must be one of: {', '.join(allowed)}.")
    return value


def _check_no_private_coords(obj: Any, path: str = "") -> None:
    if type(obj) is dict:
        for k, v in obj.items():
            if not isinstance(k, str):
                raise ArchiveValidationError("invalid_input", f"Non-string metadata key at '{path}'.")
            if k.lower() in FORBIDDEN_COORDINATE_KEYS:
                raise ArchiveValidationError(
                    "private_coordinates_forbidden",
                    f"Private coordinate key '{path}{k}' is forbidden in public/metadata payloads.",
                )
            _check_no_private_coords(v, f"{path}{k}.")
    elif type(obj) is list or type(obj) is tuple:
        for idx, item in enumerate(obj):
            _check_no_private_coords(item, f"{path}[{idx}].")
    elif type(obj) is float and not math.isfinite(obj):
        raise ArchiveValidationError("invalid_input", f"Non-finite float at '{path}' is forbidden.")


def _validate_provenance_clocks(
    *,
    run_utc: Any,
    release_utc: Any,
    received_utc: Any,
    valid_utc: Any,
    expires_utc: Any,
) -> tuple[str, str, str, str, str | None]:
    run_dt = _parse_utc(run_utc, "run_utc")
    release_dt = _parse_utc(release_utc, "release_utc")
    received_dt = _parse_utc(received_utc, "received_utc")
    valid_dt = _parse_utc(valid_utc, "valid_utc")
    expires_str = _parse_optional_utc_str(expires_utc, "expires_utc")
    if release_dt > received_dt:
        raise ArchiveValidationError(
            "clock_conflict",
            "'release_utc' cannot be later than 'received_utc'.",
        )
    if run_dt > release_dt:
        raise ArchiveValidationError(
            "clock_conflict",
            "'run_utc' cannot be later than 'release_utc'.",
        )
    return (
        _format_utc(run_dt),
        _format_utc(release_dt),
        _format_utc(received_dt),
        _format_utc(valid_dt),
        expires_str,
    )


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _compute_record_digest(fields: Sequence[Any]) -> str:
    return _sha256_bytes(canonical_json(list(fields)).encode("utf-8"))


def _compress_bytes(raw: bytes, *, typesize: int, prefer_blosc2: bool) -> tuple[bytes, str]:
    if prefer_blosc2 and _blosc2 is not None:
        compressed = _blosc2.compress(
            raw,
            typesize=max(1, typesize),
            clevel=5,
            codec=_blosc2.Codec.ZSTD,
            filter=_blosc2.Filter.SHUFFLE,
        )
        return bytes(compressed), CODEC_BLOSC2_ZSTD
    return zlib.compress(raw, level=6), CODEC_ZLIB


def _decompress_bytes(compressed: bytes, codec: str) -> bytes:
    if codec == CODEC_BLOSC2_ZSTD:
        if _blosc2 is None:
            raise ArchiveIntegrityError(
                "codec_unavailable",
                "Blob uses blosc2-zstd codec but blosc2 is not installed in this environment.",
            )
        try:
            return bytes(_blosc2.decompress(compressed))
        except Exception as exc:
            raise ArchiveIntegrityError(
                "corrupt_blob",
                f"Failed to decompress blosc2-zstd blob: {exc}",
            ) from exc
    if codec == CODEC_ZLIB:
        try:
            return zlib.decompress(compressed)
        except zlib.error as exc:
            raise ArchiveIntegrityError(
                "corrupt_blob",
                f"Failed to decompress zlib blob: {exc}",
            ) from exc
    raise ArchiveIntegrityError("unsupported_codec", f"Unsupported blob codec '{codec}'.")


def _encode_array(
    array: np.ndarray,
    *,
    target_dtype: str | None,
    scale: float | None,
    offset: float,
    nodata: float | int | None,
    input_nodata: float | None,
) -> tuple[np.ndarray, str, str, float | None, float | None, float | int | None]:
    arr = np.asarray(array)
    if arr.ndim not in (2, 3):
        raise ArchiveValidationError(
            "invalid_shape",
            f"Grid slice array must be 2D (HxW) or 3D (MxHxW); got shape {arr.shape}.",
        )
    if arr.size == 0:
        raise ArchiveValidationError("invalid_shape", "Grid slice array must be non-empty.")

    if target_dtype is None:
        if arr.dtype == np.float64:
            stored_dtype_name = "float64"
        elif arr.dtype == np.float32:
            stored_dtype_name = "float32"
        elif arr.dtype == np.uint8:
            stored_dtype_name = "uint8"
        elif arr.dtype == np.int16:
            stored_dtype_name = "int16"
        elif arr.dtype == np.uint16:
            stored_dtype_name = "uint16"
        elif arr.dtype == np.int32:
            stored_dtype_name = "int32"
        else:
            stored_dtype_name = "float32"
    else:
        if target_dtype not in _DTYPE_MAP:
            raise ArchiveValidationError(
                "invalid_dtype",
                f"Unsupported dtype '{target_dtype}'; expected one of: {', '.join(sorted(_DTYPE_MAP))}.",
            )
        stored_dtype_name = target_dtype

    stored_dt = _DTYPE_MAP[stored_dtype_name]
    is_int_target = np.issubdtype(stored_dt, np.integer)

    if scale is not None:
        if type(scale) is bool or not isinstance(scale, (int, float)) or not math.isfinite(scale) or scale <= 0:
            raise ArchiveValidationError("invalid_quantization", "'scale' must be a positive finite number.")
        if type(offset) is bool or not isinstance(offset, (int, float)) or not math.isfinite(offset):
            raise ArchiveValidationError("invalid_quantization", "'offset' must be a finite number.")
        if not is_int_target:
            raise ArchiveValidationError(
                "invalid_quantization",
                f"Quantization scale/offset requires an integer dtype; got '{stored_dtype_name}'.",
            )
        scale_f = float(scale)
        offset_f = float(offset)
        info = np.iinfo(stored_dt)
        nodata_val = int(nodata) if nodata is not None else _INT_DEFAULT_NODATA[stored_dtype_name]
        if not (info.min <= nodata_val <= info.max):
            raise ArchiveValidationError(
                "invalid_quantization",
                f"'nodata' value {nodata_val} is out of range for dtype '{stored_dtype_name}'.",
            )
        work = arr.astype(np.float64, copy=False)
        invalid_mask = ~np.isfinite(work)
        if input_nodata is not None and math.isfinite(input_nodata):
            invalid_mask = invalid_mask | (work == float(input_nodata))
        out = np.full(work.shape, nodata_val, dtype=stored_dt)
        valid_mask = ~invalid_mask
        if np.any(valid_mask):
            scaled = np.rint((work[valid_mask] - offset_f) / scale_f)
            if np.any(scaled < info.min) or np.any(scaled > info.max):
                raise ArchiveValidationError(
                    "quantization_overflow",
                    f"Quantized values exceed '{stored_dtype_name}' bounds [{info.min}, {info.max}].",
                )
            q_vals = scaled.astype(stored_dt)
            if np.any(q_vals == nodata_val):
                raise ArchiveValidationError(
                    "nodata_collision",
                    f"Quantized data collides with nodata sentinel {nodata_val} for '{stored_dtype_name}'.",
                )
            out[valid_mask] = q_vals
        logical_dtype_name = "float64" if arr.dtype == np.float64 else "float32"
        return np.ascontiguousarray(out, dtype=stored_dt), stored_dtype_name, logical_dtype_name, scale_f, offset_f, nodata_val

    if is_int_target:
        if not np.issubdtype(arr.dtype, np.integer):
            raise ArchiveValidationError(
                "invalid_quantization",
                f"Storing non-integer array into integer dtype '{stored_dtype_name}' requires an explicit positive 'scale'.",
            )
        info = np.iinfo(stored_dt)
        if arr.size and (int(np.min(arr)) < info.min or int(np.max(arr)) > info.max):
            raise ArchiveValidationError(
                "quantization_overflow",
                f"Integer values exceed '{stored_dtype_name}' bounds [{info.min}, {info.max}].",
            )
        nodata_out = int(nodata) if nodata is not None else None
        if nodata_out is not None and not (info.min <= nodata_out <= info.max):
            raise ArchiveValidationError(
                "invalid_quantization",
                f"'nodata' value {nodata_out} is out of range for dtype '{stored_dtype_name}'.",
            )
        return np.ascontiguousarray(arr, dtype=stored_dt), stored_dtype_name, stored_dtype_name, None, None, nodata_out

    # Floating-point storage preserves NaN/nodata natively.
    out_f = np.ascontiguousarray(arr, dtype=stored_dt)
    nodata_f: float | None = None
    if nodata is not None:
        if type(nodata) is bool or not isinstance(nodata, (int, float)):
            raise ArchiveValidationError("invalid_quantization", "'nodata' must be numeric or None.")
        nodata_f = float(nodata)
    return out_f, stored_dtype_name, stored_dtype_name, None, None, nodata_f


def _decode_array(
    raw: bytes,
    *,
    shape: tuple[int, ...],
    stored_dtype_name: str,
    logical_dtype_name: str,
    scale: float | None,
    offset: float | None,
    nodata_value: float | None,
    raw_bytes: int,
    raw_sha256: str,
) -> np.ndarray:
    if len(raw) != raw_bytes:
        raise ArchiveIntegrityError(
            "corrupt_blob",
            f"Decompressed byte length mismatch: expected {raw_bytes}, got {len(raw)}.",
        )
    if _sha256_bytes(raw) != raw_sha256:
        raise ArchiveIntegrityError(
            "corrupt_blob",
            "Decompressed array SHA-256 mismatch.",
        )
    if stored_dtype_name not in _DTYPE_MAP:
        raise ArchiveIntegrityError("unsupported_dtype", f"Unknown stored dtype '{stored_dtype_name}'.")
    stored_dt = _DTYPE_MAP[stored_dtype_name]
    expected_items = math.prod(shape)
    if len(raw) != expected_items * stored_dt.itemsize:
        raise ArchiveIntegrityError(
            "corrupt_blob",
            f"Array buffer size {len(raw)} does not match shape {shape} * {stored_dt.itemsize}.",
        )
    arr = np.frombuffer(raw, dtype=stored_dt).reshape(shape).copy()
    if scale is not None:
        target_dt = np.float64 if logical_dtype_name == "float64" else np.float32
        off = 0.0 if offset is None else float(offset)
        out = arr.astype(target_dt) * target_dt(scale) + target_dt(off)
        if nodata_value is not None:
            mask = arr == int(nodata_value)
            if np.any(mask):
                out[mask] = np.nan
        return out
    return arr


def _evaluate_tier_and_freshness(
    *,
    stored_tier: str,
    expires_utc: str | None,
    now_dt: datetime,
) -> tuple[str, str, bool]:
    """Return ``(effective_tier, freshness_status, is_expired)`` without lying about expiry."""
    if expires_utc is not None:
        exp_dt = _parse_utc(expires_utc, "expires_utc")
        if exp_dt <= now_dt:
            return "historical_archive", "expired", True
    if stored_tier == "historical_archive":
        return "historical_archive", "historical", False
    if expires_utc is None:
        return "historical_archive", "unverified", False
    return "live", "current", False


def _role_matches(row_role: str, requested_role: str | None) -> bool:
    if requested_role is None:
        return True
    if requested_role == "departure_18z":
        return row_role in ("departure_18z", "both")
    if requested_role == "latest_valid":
        return row_role in ("latest_valid", "both")
    if requested_role == "both":
        return row_role == "both"
    raise ArchiveValidationError("invalid_enum", f"Unknown snapshot_role '{requested_role}'.")


def _sort_key_newest(run_utc: str, revision: str, release_utc: str, received_utc: str, row_id: int) -> tuple[Any, ...]:
    return (
        _parse_utc(run_utc, "run_utc"),
        revision,
        _parse_utc(release_utc, "release_utc"),
        _parse_utc(received_utc, "received_utc"),
        row_id,
    )


def _find_nearest_cell(grid_meta: dict[str, Any], lat: float, lon: float) -> tuple[int, int]:
    if type(lat) is bool or not isinstance(lat, (int, float)) or not math.isfinite(lat):
        raise ArchiveValidationError("invalid_coordinate", "'lat' must be a finite number.")
    if type(lon) is bool or not isinstance(lon, (int, float)) or not math.isfinite(lon):
        raise ArchiveValidationError("invalid_coordinate", "'lon' must be a finite number.")
    lat_f = float(lat)
    lon_f = float(lon)

    if "lat_axis" in grid_meta and "lon_axis" in grid_meta:
        lat_axis = np.asarray(grid_meta["lat_axis"], dtype=np.float64)
        lon_axis = np.asarray(grid_meta["lon_axis"], dtype=np.float64)
        if lat_axis.ndim != 1 or lon_axis.ndim != 1 or lat_axis.size == 0 or lon_axis.size == 0:
            raise ArchiveValidationError("invalid_grid_meta", "'lat_axis' and 'lon_axis' must be non-empty 1D arrays.")
        query_lon = lon_f
        if float(np.max(lon_axis)) > 180.0 and query_lon < 0.0:
            query_lon += 360.0
        elif float(np.min(lon_axis)) < 0.0 and query_lon > 180.0:
            query_lon -= 360.0
        lat_step = float(np.median(np.abs(np.diff(lat_axis)))) if lat_axis.size > 1 else 0.25
        lon_step = float(np.median(np.abs(np.diff(lon_axis)))) if lon_axis.size > 1 else 0.25
        if not (float(np.min(lat_axis)) - lat_step * 0.5 <= lat_f <= float(np.max(lat_axis)) + lat_step * 0.5):
            raise ArchiveValidationError("out_of_bounds", "Requested latitude is outside archived grid extent.")
        if not (float(np.min(lon_axis)) - lon_step * 0.5 <= query_lon <= float(np.max(lon_axis)) + lon_step * 0.5):
            raise ArchiveValidationError("out_of_bounds", "Requested longitude is outside archived grid extent.")
        row = int(np.argmin(np.abs(lat_axis - lat_f)))
        col = int(np.argmin(np.abs(lon_axis - query_lon)))
        return row, col

    if "lat_grid" in grid_meta and "lon_grid" in grid_meta:
        lat_grid = np.asarray(grid_meta["lat_grid"], dtype=np.float64)
        lon_grid = np.asarray(grid_meta["lon_grid"], dtype=np.float64)
        if lat_grid.ndim != 2 or lon_grid.ndim != 2 or lat_grid.shape != lon_grid.shape:
            raise ArchiveValidationError("invalid_grid_meta", "'lat_grid' and 'lon_grid' must be matching 2D arrays.")
        query_lon = lon_f
        if float(np.max(lon_grid)) > 180.0 and query_lon < 0.0:
            query_lon += 360.0
        elif float(np.min(lon_grid)) < 0.0 and query_lon > 180.0:
            query_lon -= 360.0
        dist2 = (lat_grid - lat_f) ** 2 + ((lon_grid - query_lon) * math.cos(math.radians(lat_f))) ** 2
        flat_idx = int(np.argmin(dist2))
        row, col = np.unravel_index(flat_idx, lat_grid.shape)
        return int(row), int(col)

    raise ArchiveValidationError(
        "missing_grid_axes",
        "Grid slice metadata lacks 'lat_axis'/'lon_axis' (or 'lat_grid'/'lon_grid') required for point extraction.",
    )


def _validate_grid_meta(grid_meta: dict[str, Any] | None) -> dict[str, Any]:
    if grid_meta is None:
        return {"bbox": dict(NL_ISLAND_BBOX), "crs": "EPSG:4326"}
    if type(grid_meta) is not dict:
        raise ArchiveValidationError("invalid_grid_meta", "'grid_meta' must be a dict or None.")
    result = dict(grid_meta)
    for key in ("lat_axis", "lon_axis", "lat_grid", "lon_grid"):
        if key in result:
            arr = np.asarray(result[key], dtype=np.float64)
            if not np.all(np.isfinite(arr)):
                raise ArchiveValidationError("invalid_grid_meta", f"'{key}' must contain only finite values.")
            result[key] = arr.tolist()
    return result


def _should_dedup_grid_meta(grid_meta: dict[str, Any], canonical_meta_json: str) -> bool:
    return (
        len(canonical_meta_json.encode("utf-8")) > GRID_META_DEDUP_THRESHOLD_BYTES
        or "lat_grid" in grid_meta
        or "lon_grid" in grid_meta
    )


def _make_grid_meta_ref_stub(grid_meta_sha256: str, grid_id: str) -> str:
    return canonical_json({GRID_META_REF_KEY: grid_meta_sha256, "grid_id": grid_id})


def _parse_grid_meta_ref(raw_json: str) -> tuple[str | None, str | None]:
    """Return ``(grid_meta_sha256, grid_id)`` if ``raw_json`` is a ``$grid_meta_ref`` stub."""
    if len(raw_json) > 2048 or GRID_META_REF_KEY not in raw_json:
        return None, None
    try:
        parsed = json.loads(raw_json)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ArchiveIntegrityError("corrupt_catalog", f"Invalid grid_meta JSON: {exc}") from exc
    if type(parsed) is not dict or GRID_META_REF_KEY not in parsed:
        return None, None
    ref = parsed[GRID_META_REF_KEY]
    if type(ref) is not str or not _SHA256_RE.fullmatch(ref):
        raise ArchiveIntegrityError("corrupt_catalog", "Invalid '$grid_meta_ref' SHA-256 reference.")
    extra_keys = set(parsed.keys()) - {GRID_META_REF_KEY, "grid_id"}
    if extra_keys:
        raise ArchiveIntegrityError(
            "corrupt_catalog",
            f"Unexpected keys in '$grid_meta_ref' stub: {', '.join(sorted(extra_keys))}.",
        )
    gid = parsed.get("grid_id")
    if gid is not None and type(gid) is not str:
        raise ArchiveIntegrityError("corrupt_catalog", "Invalid 'grid_id' in '$grid_meta_ref' stub.")
    return ref, gid


def _chmod_private(path: Path, mode: int) -> None:
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _write_blob_atomic(path: Path, data: bytes, expected_sha256: str) -> None:
    if path.exists():
        existing = path.read_bytes()
        if len(existing) != len(data) or _sha256_bytes(existing) != expected_sha256:
            raise ArchiveIntegrityError(
                "corrupt_blob",
                f"Existing content-addressed blob failed SHA-256 verification.",
            )
        return
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    _chmod_private(path.parent, 0o700)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".bin")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        _chmod_private(tmp_path, 0o600)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _grid_record_digest_fields(
    *,
    source: str,
    field: str,
    run_utc: str,
    release_utc: str,
    received_utc: str,
    valid_utc: str,
    expires_utc: str | None,
    revision: str,
    snapshot_role: str,
    evidence_kind: str,
    tier: str,
    grid_id: str,
    shape_json: str,
    member_count: int | None,
    member_ids_json: str | None,
    stored_dtype: str,
    logical_dtype: str,
    scale: float | None,
    offset: float | None,
    nodata_value: float | None,
    units: str,
    provider_attribution: str,
    licence: str,
    grid_meta_json: str,
    extra_meta_json: str,
    codec: str,
    blob_relpath: str,
    blob_sha256: str,
    blob_bytes: int,
    raw_bytes: int,
    raw_sha256: str,
) -> list[Any]:
    return [
        "grid_slice",
        source,
        field,
        run_utc,
        release_utc,
        received_utc,
        valid_utc,
        expires_utc,
        revision,
        snapshot_role,
        evidence_kind,
        tier,
        grid_id,
        shape_json,
        member_count,
        member_ids_json,
        stored_dtype,
        logical_dtype,
        scale,
        offset,
        nodata_value,
        units,
        provider_attribution,
        licence,
        grid_meta_json,
        extra_meta_json,
        codec,
        blob_relpath,
        blob_sha256,
        blob_bytes,
        raw_bytes,
        raw_sha256,
    ]


def _json_record_digest_fields(
    *,
    source: str,
    record_type: str,
    entity_id: str,
    run_utc: str,
    release_utc: str,
    received_utc: str,
    valid_utc: str,
    expires_utc: str | None,
    revision: str,
    snapshot_role: str,
    evidence_kind: str,
    tier: str,
    provider_attribution: str,
    licence: str,
    units: str | None,
    codec: str,
    blob_relpath: str,
    blob_sha256: str,
    blob_bytes: int,
    raw_bytes: int,
    raw_sha256: str,
) -> list[Any]:
    return [
        "json_record",
        source,
        record_type,
        entity_id,
        run_utc,
        release_utc,
        received_utc,
        valid_utc,
        expires_utc,
        revision,
        snapshot_role,
        evidence_kind,
        tier,
        provider_attribution,
        licence,
        units,
        codec,
        blob_relpath,
        blob_sha256,
        blob_bytes,
        raw_bytes,
        raw_sha256,
    ]


@dataclass(frozen=True)
class GridSliceRecord:
    """Loaded grid slice metadata (and optional decompressed array)."""

    slice_id: int
    source: str
    field: str
    run_utc: str
    release_utc: str
    received_utc: str
    valid_utc: str
    expires_utc: str | None
    revision: str
    snapshot_role: str
    evidence_kind: str
    tier: str
    effective_tier: str
    freshness_status: str
    is_expired: bool
    superseded: bool
    is_latest_for_valid: bool
    grid_id: str
    shape: tuple[int, ...]
    member_count: int | None
    member_ids: tuple[int, ...] | None
    stored_dtype: str
    logical_dtype: str
    scale: float | None
    offset: float | None
    nodata_value: float | None
    units: str
    provider_attribution: str
    licence: str
    codec: str
    blob_sha256: str
    blob_bytes: int
    raw_bytes: int
    raw_sha256: str
    extra_meta: dict[str, Any]
    array: np.ndarray | None = None

    def to_summary(self) -> dict[str, Any]:
        """Return a privacy-safe summary dict (no coordinates or filesystem paths)."""
        summary: dict[str, Any] = {
            "slice_id": self.slice_id,
            "source": self.source,
            "field": self.field,
            "run_utc": self.run_utc,
            "run_local": to_st_johns_display(self.run_utc),
            "release_utc": self.release_utc,
            "received_utc": self.received_utc,
            "valid_utc": self.valid_utc,
            "valid_local": to_st_johns_display(self.valid_utc),
            "expires_utc": self.expires_utc,
            "revision": self.revision,
            "snapshot_role": self.snapshot_role,
            "evidence_kind": self.evidence_kind,
            "tier": self.tier,
            "effective_tier": self.effective_tier,
            "freshness_status": self.freshness_status,
            "is_expired": self.is_expired,
            "superseded": self.superseded,
            "is_latest_for_valid": self.is_latest_for_valid,
            "grid_id": self.grid_id,
            "shape": list(self.shape),
            "member_count": self.member_count,
            "stored_dtype": self.stored_dtype,
            "logical_dtype": self.logical_dtype,
            "units": self.units,
            "provider_attribution": self.provider_attribution,
            "licence": self.licence,
            "codec": self.codec,
            "blob_sha256": self.blob_sha256,
            "blob_bytes": self.blob_bytes,
            "raw_bytes": self.raw_bytes,
            "display_timezone": DISPLAY_TIMEZONE,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
        _check_no_private_coords(summary, "summary.")
        return summary


@dataclass(frozen=True)
class JsonArchiveRecord:
    """Loaded JSON record metadata (and optional decoded payload)."""

    record_id: int
    source: str
    record_type: str
    entity_id: str
    run_utc: str
    release_utc: str
    received_utc: str
    valid_utc: str
    expires_utc: str | None
    revision: str
    snapshot_role: str
    evidence_kind: str
    tier: str
    effective_tier: str
    freshness_status: str
    is_expired: bool
    superseded: bool
    is_latest_for_valid: bool
    provider_attribution: str
    licence: str
    units: str | None
    codec: str
    blob_sha256: str
    blob_bytes: int
    raw_bytes: int
    raw_sha256: str
    data: Any = None

    def to_summary(self) -> dict[str, Any]:
        """Return a privacy-safe summary dict (no coordinates or filesystem paths)."""
        return {
            "record_id": self.record_id,
            "source": self.source,
            "record_type": self.record_type,
            "entity_id": self.entity_id,
            "run_utc": self.run_utc,
            "run_local": to_st_johns_display(self.run_utc),
            "release_utc": self.release_utc,
            "received_utc": self.received_utc,
            "valid_utc": self.valid_utc,
            "valid_local": to_st_johns_display(self.valid_utc),
            "expires_utc": self.expires_utc,
            "revision": self.revision,
            "snapshot_role": self.snapshot_role,
            "evidence_kind": self.evidence_kind,
            "tier": self.tier,
            "effective_tier": self.effective_tier,
            "freshness_status": self.freshness_status,
            "is_expired": self.is_expired,
            "superseded": self.superseded,
            "is_latest_for_valid": self.is_latest_for_valid,
            "provider_attribution": self.provider_attribution,
            "licence": self.licence,
            "units": self.units,
            "codec": self.codec,
            "blob_sha256": self.blob_sha256,
            "blob_bytes": self.blob_bytes,
            "raw_bytes": self.raw_bytes,
            "display_timezone": DISPLAY_TIMEZONE,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }


@dataclass(frozen=True)
class SyncCheckpoint:
    """Resumable per-source ingestion checkpoint."""

    source: str
    last_run_utc: str | None
    last_valid_utc: str | None
    last_success_utc: str | None
    cursor: dict[str, Any]
    status: str
    error_code: str | None
    error_message: str | None
    records_ingested: int
    bytes_ingested: int
    updated_utc: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "last_run_utc": self.last_run_utc,
            "last_valid_utc": self.last_valid_utc,
            "last_success_utc": self.last_success_utc,
            "cursor": self.cursor,
            "status": self.status,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "records_ingested": self.records_ingested,
            "bytes_ingested": self.bytes_ingested,
            "updated_utc": self.updated_utc,
            "display_timezone": DISPLAY_TIMEZONE,
        }


_GRID_SELECT_COLS = """
    slice_id, source, field, run_utc, release_utc, received_utc, valid_utc,
    expires_utc, revision, snapshot_role, evidence_kind, tier, superseded,
    is_latest_for_valid, grid_id, shape_json, member_count, member_ids_json,
    stored_dtype, logical_dtype, scale, offset, nodata_value, units,
    provider_attribution, licence, grid_meta_json, extra_meta_json, codec,
    blob_relpath, blob_sha256, blob_bytes, raw_bytes, raw_sha256, record_sha256
"""

_JSON_SELECT_COLS = """
    record_id, source, record_type, entity_id, run_utc, release_utc,
    received_utc, valid_utc, expires_utc, revision, snapshot_role,
    evidence_kind, tier, superseded, is_latest_for_valid,
    provider_attribution, licence, units, codec, blob_relpath,
    blob_sha256, blob_bytes, raw_bytes, raw_sha256, record_sha256
"""


def _checkpoint_sqlite(db_path: Path) -> None:
    """Truncate and checkpoint the SQLite WAL file for ``db_path``."""
    db = sqlite3.connect(str(db_path), timeout=30.0, isolation_level=None)
    try:
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        db.close()


def _create_catalog_schema(
    db: sqlite3.Connection,
    *,
    now_str: str,
    meta_row: tuple[str, str, str] | None = None,
) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS archive_meta (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            schema_version TEXT NOT NULL,
            created_utc TEXT NOT NULL,
            bbox_json TEXT NOT NULL
        )
        """
    )
    if meta_row is not None:
        db.execute(
            """
            INSERT OR IGNORE INTO archive_meta (id, schema_version, created_utc, bbox_json)
            VALUES (1, ?, ?, ?)
            """,
            meta_row,
        )
    else:
        db.execute(
            """
            INSERT OR IGNORE INTO archive_meta (id, schema_version, created_utc, bbox_json)
            VALUES (1, ?, ?, ?)
            """,
            (ARCHIVE_SCHEMA_VERSION, now_str, canonical_json(NL_ISLAND_BBOX)),
        )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS grid_slices (
            slice_id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            field TEXT NOT NULL,
            run_utc TEXT NOT NULL,
            release_utc TEXT NOT NULL,
            received_utc TEXT NOT NULL,
            valid_utc TEXT NOT NULL,
            expires_utc TEXT,
            revision TEXT NOT NULL,
            snapshot_role TEXT NOT NULL,
            evidence_kind TEXT NOT NULL,
            tier TEXT NOT NULL,
            superseded INTEGER NOT NULL DEFAULT 0,
            is_latest_for_valid INTEGER NOT NULL DEFAULT 0,
            grid_id TEXT NOT NULL,
            shape_json TEXT NOT NULL,
            member_count INTEGER,
            member_ids_json TEXT,
            stored_dtype TEXT NOT NULL,
            logical_dtype TEXT NOT NULL,
            scale REAL,
            offset REAL,
            nodata_value REAL,
            units TEXT NOT NULL,
            provider_attribution TEXT NOT NULL,
            licence TEXT NOT NULL,
            grid_meta_json TEXT NOT NULL,
            extra_meta_json TEXT NOT NULL,
            codec TEXT NOT NULL,
            blob_relpath TEXT NOT NULL,
            blob_sha256 TEXT NOT NULL,
            blob_bytes INTEGER NOT NULL,
            raw_bytes INTEGER NOT NULL,
            raw_sha256 TEXT NOT NULL,
            record_sha256 TEXT NOT NULL,
            UNIQUE (source, field, run_utc, revision, valid_utc, snapshot_role)
        )
        """
    )
    db.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_grid_latest
        ON grid_slices(source, field, valid_utc, is_latest_for_valid)
        """
    )
    db.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_grid_lookup
        ON grid_slices(source, field, snapshot_role, run_utc)
        """
    )
    db.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_grid_exists
        ON grid_slices(source, field, run_utc, valid_utc)
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS grid_geometries (
            grid_meta_sha256 TEXT PRIMARY KEY,
            grid_id TEXT NOT NULL,
            grid_meta_json TEXT NOT NULL,
            created_utc TEXT NOT NULL
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS json_records (
            record_id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            record_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            run_utc TEXT NOT NULL,
            release_utc TEXT NOT NULL,
            received_utc TEXT NOT NULL,
            valid_utc TEXT NOT NULL,
            expires_utc TEXT,
            revision TEXT NOT NULL,
            snapshot_role TEXT NOT NULL,
            evidence_kind TEXT NOT NULL,
            tier TEXT NOT NULL,
            superseded INTEGER NOT NULL DEFAULT 0,
            is_latest_for_valid INTEGER NOT NULL DEFAULT 0,
            provider_attribution TEXT NOT NULL,
            licence TEXT NOT NULL,
            units TEXT,
            codec TEXT NOT NULL,
            blob_relpath TEXT NOT NULL,
            blob_sha256 TEXT NOT NULL,
            blob_bytes INTEGER NOT NULL,
            raw_bytes INTEGER NOT NULL,
            raw_sha256 TEXT NOT NULL,
            record_sha256 TEXT NOT NULL,
            UNIQUE (source, record_type, entity_id, run_utc, revision, valid_utc, snapshot_role)
        )
        """
    )
    db.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_json_latest
        ON json_records(source, record_type, entity_id, valid_utc, is_latest_for_valid)
        """
    )
    db.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_json_lookup
        ON json_records(source, record_type, entity_id, snapshot_role, run_utc)
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_checkpoints (
            source TEXT PRIMARY KEY,
            last_run_utc TEXT,
            last_valid_utc TEXT,
            last_success_utc TEXT,
            cursor_json TEXT NOT NULL,
            status TEXT NOT NULL,
            error_code TEXT,
            error_message TEXT,
            records_ingested INTEGER NOT NULL DEFAULT 0,
            bytes_ingested INTEGER NOT NULL DEFAULT 0,
            updated_utc TEXT NOT NULL
        )
        """
    )
    db.execute(f"PRAGMA user_version={ARCHIVE_USER_VERSION}")


def _init_sqlite_catalog(
    db_path: Path,
    *,
    now_str: str,
    meta_row: tuple[str, str, str] | None = None,
) -> None:
    wal_db = sqlite3.connect(str(db_path), timeout=30.0, isolation_level=None)
    try:
        wal_db.execute("PRAGMA busy_timeout=30000")
        wal_db.execute("PRAGMA journal_mode=WAL")
        wal_db.execute("PRAGMA synchronous=FULL")
        wal_db.execute("BEGIN IMMEDIATE")
        try:
            _create_catalog_schema(wal_db, now_str=now_str, meta_row=meta_row)
            wal_db.execute("COMMIT")
        except BaseException:
            if wal_db.in_transaction:
                wal_db.execute("ROLLBACK")
            raise
    finally:
        wal_db.close()
    _chmod_private(db_path, 0o600)


class _EmptyCursor:
    """Zero-sidecar empty cursor stub for absent per-source catalogs."""

    def fetchall(self) -> list[tuple[Any, ...]]:
        return []

    def fetchone(self) -> None:
        return None

    def __iter__(self) -> Iterator[tuple[Any, ...]]:
        return iter(())


class _ListCursor:
    """Aggregated cursor stub used by ``_MultiSourceReadProxy``."""

    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def __iter__(self) -> Iterator[tuple[Any, ...]]:
        return iter(self._rows)


class _EmptyReadProxy:
    """Zero-sidecar read proxy returning empty results (no ``:memory:`` connect)."""

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> _EmptyCursor:
        return _EmptyCursor()


def _extract_single_source_param(sql: str, parameters: Sequence[Any]) -> str | None:
    """Return bound ``source`` value when ``sql`` strictly filters ``source = ?``."""
    stripped = re.sub(r"'[^']*'", "''", sql)
    if re.search(r"\bOR\b", stripped, flags=re.IGNORECASE):
        return None
    match = re.search(r"\bsource\s*=\s*\?", stripped, flags=re.IGNORECASE)
    if match is None:
        return None
    q_idx = stripped[: match.end() - 1].count("?")
    if q_idx >= len(parameters):
        return None
    candidate = parameters[q_idx]
    if isinstance(candidate, str) and _SOURCE_ID_RE.fullmatch(candidate) and ".." not in candidate:
        return candidate
    return None


class _MultiSourceReadProxy:
    """Backward-compatible proxy when legacy callers invoke ``_read_conn()`` without ``source``."""

    def __init__(self, archive: NLArchive) -> None:
        self._archive = archive

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> Any:
        target_source = _extract_single_source_param(sql, parameters)
        if target_source is not None:
            if not self._archive._source_db_path(target_source).is_file():
                return _EmptyCursor()
            with self._archive._read_conn(target_source) as db:
                return _ListCursor(db.execute(sql, parameters).fetchall())
        rows: list[tuple[Any, ...]] = []
        for src, _ in _discover_per_source_dbs(self._archive.catalogs_dir):
            with self._archive._read_conn(src) as db:
                rows.extend(db.execute(sql, parameters).fetchall())
        return _ListCursor(rows)


class NLArchive:
    """Append-only local archive for the Island of Newfoundland.

    Per-source layout (default for new and migrated archives)::

        <archive_dir>/
            catalogs/<source>.sqlite
            blobs/<source>/<sha256[:2]>/<sha256>.bin

    Legacy single-file layout (backward compatible)::

        <archive_dir>/
            catalog.sqlite
            blobs/<source>/<sha256[:2]>/<sha256>.bin

    In ``read_only=True`` mode, SQLite is opened strictly with
    ``?mode=ro&immutable=1`` and no directory, file, or permission modifications
    are ever performed.
    """

    archive_exists = staticmethod(archive_exists)

    def __init__(
        self,
        archive_dir: str | Path | None = None,
        *,
        read_only: bool = False,
        prefer_blosc2: bool = True,
        now_fn: Callable[[], str] | None = None,
        layout: str | None = None,
    ) -> None:
        if layout is not None and layout not in VALID_LAYOUTS:
            raise ArchiveValidationError(
                "invalid_layout",
                f"'layout' must be None or one of: {', '.join(VALID_LAYOUTS)}.",
            )
        self.archive_dir = resolve_archive_dir(archive_dir)
        self.catalogs_dir = self.archive_dir / CATALOGS_DIRNAME
        self.db_path = self.archive_dir / LEGACY_CATALOG_NAME
        self.blobs_dir = self.archive_dir / "blobs"
        self.read_only = bool(read_only)
        self.prefer_blosc2 = bool(prefer_blosc2)
        self._now_fn = now_fn or (lambda: _format_utc(datetime.now(timezone.utc)))
        self._init_lock = threading.Lock()
        self._source_locks: dict[str, threading.Lock] = {}
        self._initialized_sources: set[str] = set()
        self._cache_lock = threading.Lock()
        self._ro_conn: sqlite3.Connection | None = None
        self._ro_conns: dict[tuple[int, str], sqlite3.Connection] = {}
        self._closed = False
        # Content-addressed cache: (db_key, grid_meta_sha256) -> (canonical_json, parsed_dict).
        self._grid_meta_cache: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}

        if layout is not None:
            self.layout = layout
        else:
            has_per_source = bool(_discover_per_source_dbs(self.catalogs_dir))
            if has_per_source:
                self.layout = "per_source"
            elif self.catalogs_dir.is_dir() and not self.db_path.is_file():
                self.layout = "per_source"
            elif self.db_path.is_file():
                self.layout = "legacy"
            else:
                self.layout = "per_source"

        if self.read_only:
            if self.layout == "legacy":
                if not self.db_path.is_file():
                    raise FileNotFoundError(f"NL archive catalog does not exist: {self.db_path}")
                uri = self.db_path.resolve().as_uri() + "?mode=ro&immutable=1"
                self._ro_conn = sqlite3.connect(uri, uri=True, timeout=30.0)
            else:
                if not self.catalogs_dir.is_dir():
                    raise FileNotFoundError(
                        f"NL archive catalog does not exist: {self.archive_dir}"
                    )
                _discover_per_source_dbs(self.catalogs_dir)
        else:
            self._init_storage()

    def __enter__(self) -> NLArchive:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        self._closed = True
        with self._init_lock:
            if self._ro_conn is not None:
                self._ro_conn.close()
                self._ro_conn = None
            for conn in self._ro_conns.values():
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            self._ro_conns.clear()
        if not self.read_only:
            # Checkpoint WAL cleanly on close so immutable replay readers see zero sidecars.
            try:
                self.checkpoint()
            except sqlite3.Error:
                pass

    def _source_lock_for(self, source_clean: str) -> threading.Lock:
        with self._init_lock:
            lock = self._source_locks.get(source_clean)
            if lock is None:
                lock = threading.Lock()
                self._source_locks[source_clean] = lock
            return lock

    def _source_db_path(self, source: str) -> Path:
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        if self.layout == "legacy":
            return self.db_path
        catalogs_resolved = self.catalogs_dir.resolve()
        path = (catalogs_resolved / f"{source_clean}.sqlite").resolve()
        try:
            path.relative_to(catalogs_resolved)
        except ValueError as exc:
            raise ArchiveIntegrityError("path_escape", "Catalog path escapes catalogs directory.") from exc
        return path

    def _iter_db_targets(self) -> list[tuple[str | None, Path]]:
        if self.layout == "legacy":
            return [(None, self.db_path)] if self.db_path.is_file() else []
        return [(src, path) for src, path in _discover_per_source_dbs(self.catalogs_dir)]

    def checkpoint(self, source: str | None = None) -> None:
        """Truncate and checkpoint SQLite WAL file(s) (write mode only)."""
        self._require_writable()
        if self.layout == "legacy":
            if self.db_path.is_file():
                _checkpoint_sqlite(self.db_path)
            return
        if source is not None:
            path = self._source_db_path(source)
            if path.is_file():
                _checkpoint_sqlite(path)
            return
        for _, path in _discover_per_source_dbs(self.catalogs_dir):
            _checkpoint_sqlite(path)

    def _require_writable(self) -> None:
        if self.read_only:
            raise ArchiveReadOnlyError("read_only", "Write operation rejected on read-only NLArchive.")

    def _current_utc_dt(self, now_utc: str | None) -> datetime:
        if now_utc is not None:
            return _parse_utc(now_utc, "now_utc")
        return _parse_utc(self._now_fn(), "now_utc")

    def _init_storage(self) -> None:
        self.archive_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.blobs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        _chmod_private(self.archive_dir, 0o700)
        _chmod_private(self.blobs_dir, 0o700)

        if self.layout == "legacy":
            now_str = _format_utc(self._current_utc_dt(None))
            _init_sqlite_catalog(self.db_path, now_str=now_str)
        else:
            self.catalogs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            _chmod_private(self.catalogs_dir, 0o700)

    def _ensure_source_db(self, source_clean: str) -> Path:
        if self.layout == "legacy":
            return self.db_path
        db_path = self._source_db_path(source_clean)
        lock = self._source_lock_for(source_clean)
        with lock:
            if source_clean not in self._initialized_sources or not db_path.is_file():
                self.catalogs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                _chmod_private(self.catalogs_dir, 0o700)
                now_str = _format_utc(self._current_utc_dt(None))
                _init_sqlite_catalog(db_path, now_str=now_str)
                self._initialized_sources.add(source_clean)
        return db_path

    @contextmanager
    def _transaction(self, source: str | None = None) -> Iterator[sqlite3.Connection]:
        self._require_writable()
        if self.layout == "legacy":
            db_path = self.db_path
        else:
            if source is None:
                raise ArchiveValidationError(
                    "invalid_input",
                    "Per-source archive write transaction requires an explicit 'source'.",
                )
            source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
            db_path = self._ensure_source_db(source_clean)
        db = sqlite3.connect(str(db_path), timeout=30.0, isolation_level=None)
        try:
            db.execute("PRAGMA busy_timeout=30000")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    @contextmanager
    def _read_conn(self, source: str | None = None) -> Iterator[Any]:
        if self.read_only:
            if self._closed:
                raise NLArchiveError("closed", "Read-only NLArchive connection is closed.")
            if self.layout == "legacy":
                if self._ro_conn is None:
                    raise NLArchiveError("closed", "Read-only NLArchive connection is closed.")
                yield self._ro_conn
                return
            if source is None:
                discovered = _discover_per_source_dbs(self.catalogs_dir)
                if not discovered:
                    yield _EmptyReadProxy()
                    return
                if len(discovered) == 1:
                    with self._read_conn(discovered[0][0]) as db:
                        yield db
                    return
                yield _MultiSourceReadProxy(self)
                return
            source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
            db_path = self._source_db_path(source_clean)
            if not db_path.is_file():
                yield _EmptyReadProxy()
                return
            key = (threading.get_ident(), source_clean)
            with self._init_lock:
                conn = self._ro_conns.get(key)
                if conn is None:
                    uri = db_path.resolve().as_uri() + "?mode=ro&immutable=1"
                    conn = sqlite3.connect(uri, uri=True, timeout=30.0)
                    self._ro_conns[key] = conn
            yield conn
            return

        if self.layout == "legacy":
            db = sqlite3.connect(str(self.db_path), timeout=30.0)
            try:
                db.execute("PRAGMA busy_timeout=30000")
                db.execute("PRAGMA query_only=ON")
                yield db
            finally:
                db.close()
            return

        if source is None:
            discovered = _discover_per_source_dbs(self.catalogs_dir)
            if not discovered:
                yield _EmptyReadProxy()
                return
            if len(discovered) == 1:
                with self._read_conn(discovered[0][0]) as db:
                    yield db
                return
            yield _MultiSourceReadProxy(self)
            return

        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        db_path = self._source_db_path(source_clean)
        if not db_path.is_file():
            yield _EmptyReadProxy()
            return
        db = sqlite3.connect(str(db_path), timeout=30.0)
        try:
            db.execute("PRAGMA busy_timeout=30000")
            db.execute("PRAGMA query_only=ON")
            yield db
        finally:
            db.close()

    def _blob_path_for(self, source: str, blob_sha256: str) -> tuple[str, Path]:
        if not _SHA256_RE.fullmatch(blob_sha256):
            raise ArchiveIntegrityError("corrupt_blob", "Invalid blob SHA-256 digest.")
        rel = f"blobs/{source}/{blob_sha256[:2]}/{blob_sha256}.bin"
        full = (self.archive_dir / rel).resolve()
        try:
            full.relative_to(self.archive_dir)
        except ValueError as exc:
            raise ArchiveIntegrityError("path_escape", "Blob path escapes archive directory.") from exc
        return rel, full

    def _read_verified_blob(self, blob_relpath: str, expected_sha256: str, expected_bytes: int, codec: str) -> bytes:
        full = (self.archive_dir / blob_relpath).resolve()
        try:
            full.relative_to(self.archive_dir)
        except ValueError as exc:
            raise ArchiveIntegrityError("path_escape", "Blob path escapes archive directory.") from exc
        if not full.exists():
            raise ArchiveIntegrityError("missing_blob", f"Archived blob missing: {expected_sha256[:12]}.")
        try:
            compressed = full.read_bytes()
        except OSError as exc:
            raise ArchiveIntegrityError("corrupt_blob", f"Failed reading archived blob: {exc}") from exc
        if len(compressed) != expected_bytes:
            raise ArchiveIntegrityError(
                "corrupt_blob",
                f"Blob size mismatch: expected {expected_bytes} bytes, got {len(compressed)}.",
            )
        actual_sha = _sha256_bytes(compressed)
        if actual_sha != expected_sha256:
            raise ArchiveIntegrityError(
                "corrupt_blob",
                f"Blob SHA-256 mismatch: expected {expected_sha256[:12]}, got {actual_sha[:12]}.",
            )
        return _decompress_bytes(compressed, codec)

    def _recompute_grid_latest_pointer(self, db: sqlite3.Connection, source: str, field: str, valid_utc: str) -> int | None:
        rows = db.execute(
            """
            SELECT slice_id, run_utc, revision, release_utc, received_utc, snapshot_role
            FROM grid_slices
            WHERE source = ? AND field = ? AND valid_utc = ?
            """,
            (source, field, valid_utc),
        ).fetchall()
        eligible = [r for r in rows if r[5] in ("latest_valid", "both")]
        if not eligible:
            db.execute(
                "UPDATE grid_slices SET is_latest_for_valid = 0, superseded = 1 WHERE source = ? AND field = ? AND valid_utc = ?",
                (source, field, valid_utc),
            )
            return None
        winner = max(
            eligible,
            key=lambda r: _sort_key_newest(r[1], r[2], r[3], r[4], int(r[0])),
        )
        winner_id = int(winner[0])
        db.execute(
            """
            UPDATE grid_slices
            SET is_latest_for_valid = CASE WHEN slice_id = ? THEN 1 ELSE 0 END,
                superseded = CASE WHEN slice_id = ? THEN 0 ELSE 1 END
            WHERE source = ? AND field = ? AND valid_utc = ?
            """,
            (winner_id, winner_id, source, field, valid_utc),
        )
        return winner_id

    def _recompute_json_latest_pointer(
        self,
        db: sqlite3.Connection,
        source: str,
        record_type: str,
        entity_id: str,
        valid_utc: str,
    ) -> int | None:
        rows = db.execute(
            """
            SELECT record_id, run_utc, revision, release_utc, received_utc, snapshot_role
            FROM json_records
            WHERE source = ? AND record_type = ? AND entity_id = ? AND valid_utc = ?
            """,
            (source, record_type, entity_id, valid_utc),
        ).fetchall()
        eligible = [r for r in rows if r[5] in ("latest_valid", "both")]
        if not eligible:
            db.execute(
                """
                UPDATE json_records
                SET is_latest_for_valid = 0, superseded = 1
                WHERE source = ? AND record_type = ? AND entity_id = ? AND valid_utc = ?
                """,
                (source, record_type, entity_id, valid_utc),
            )
            return None
        winner = max(
            eligible,
            key=lambda r: _sort_key_newest(r[1], r[2], r[3], r[4], int(r[0])),
        )
        winner_id = int(winner[0])
        db.execute(
            """
            UPDATE json_records
            SET is_latest_for_valid = CASE WHEN record_id = ? THEN 1 ELSE 0 END,
                superseded = CASE WHEN record_id = ? THEN 0 ELSE 1 END
            WHERE source = ? AND record_type = ? AND entity_id = ? AND valid_utc = ?
            """,
            (winner_id, winner_id, source, record_type, entity_id, valid_utc),
        )
        return winner_id

    def _resolve_grid_meta(
        self,
        raw_grid_meta_json: str,
        *,
        source: str | None = None,
        db: sqlite3.Connection | None = None,
        use_cache: bool = True,
        local_cache: dict[str, tuple[str, dict[str, Any]]] | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Resolve an inline or ``$grid_meta_ref`` grid metadata string.

        Returns ``(logical_grid_meta_json, parsed_grid_meta_dict)``. Raises
        ``ArchiveIntegrityError`` if a referenced ``grid_geometries`` row is
        missing, corrupt, or fails SHA-256 verification.
        """
        ref, _ = _parse_grid_meta_ref(raw_grid_meta_json)
        if ref is None:
            try:
                parsed = json.loads(raw_grid_meta_json)
            except (TypeError, json.JSONDecodeError) as exc:
                raise ArchiveIntegrityError("corrupt_catalog", f"Inline grid_meta JSON decode failed: {exc}") from exc
            if type(parsed) is not dict:
                raise ArchiveIntegrityError("corrupt_catalog", "Inline grid_meta JSON is not an object.")
            return raw_grid_meta_json, parsed

        cache_key = ("__legacy__" if self.layout == "legacy" else (source or ""), ref)
        if local_cache is not None and ref in local_cache:
            return local_cache[ref]
        if use_cache:
            with self._cache_lock:
                cached = self._grid_meta_cache.get(cache_key)
            if cached is not None:
                return cached

        def _fetch(conn: Any) -> tuple[str, str] | None:
            try:
                return conn.execute(
                    "SELECT grid_id, grid_meta_json FROM grid_geometries WHERE grid_meta_sha256 = ?",
                    (ref,),
                ).fetchone()
            except sqlite3.OperationalError as exc:
                if "no such table" in str(exc).lower():
                    raise ArchiveIntegrityError(
                        "missing_grid_geometry",
                        f"Referenced grid geometry {ref[:12]} missing: 'grid_geometries' table does not exist.",
                    ) from exc
                raise

        if db is not None:
            geo_row = _fetch(db)
        else:
            with self._read_conn(source) as conn:
                geo_row = _fetch(conn)

        if geo_row is None:
            raise ArchiveIntegrityError(
                "missing_grid_geometry",
                f"Referenced grid geometry {ref[:12]} is missing from 'grid_geometries'.",
            )
        _, geo_meta_json = geo_row
        actual_sha = _sha256_bytes(geo_meta_json.encode("utf-8"))
        if actual_sha != ref:
            raise ArchiveIntegrityError(
                "corrupt_catalog",
                f"Grid geometry {ref[:12]} SHA-256 mismatch (got {actual_sha[:12]}).",
            )
        try:
            parsed_meta = json.loads(geo_meta_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ArchiveIntegrityError(
                "corrupt_catalog",
                f"Grid geometry {ref[:12]} JSON decode failed: {exc}",
            ) from exc
        if type(parsed_meta) is not dict:
            raise ArchiveIntegrityError(
                "corrupt_catalog",
                f"Grid geometry {ref[:12]} is not a JSON object.",
            )
        entry = (geo_meta_json, parsed_meta)
        if local_cache is not None:
            local_cache[ref] = entry
        if use_cache:
            with self._cache_lock:
                self._grid_meta_cache[cache_key] = entry
        return entry

    def _row_to_grid_record(
        self,
        row: tuple[Any, ...],
        *,
        now_dt: datetime,
        include_array: bool,
        db: sqlite3.Connection | None = None,
        use_grid_meta_cache: bool = True,
        local_grid_meta_cache: dict[str, tuple[str, dict[str, Any]]] | None = None,
    ) -> tuple[GridSliceRecord, dict[str, Any]]:
        (
            slice_id, source, field, run_utc, release_utc, received_utc, valid_utc,
            expires_utc, revision, snapshot_role, evidence_kind, tier, superseded,
            is_latest_for_valid, grid_id, shape_json, member_count, member_ids_json,
            stored_dtype, logical_dtype, scale, offset, nodata_value, units,
            provider_attribution, licence, raw_grid_meta_json, extra_meta_json, codec,
            blob_relpath, blob_sha256, blob_bytes, raw_bytes, raw_sha256, record_sha256,
        ) = row
        grid_meta_json, grid_meta = self._resolve_grid_meta(
            raw_grid_meta_json,
            source=source,
            db=db,
            use_cache=use_grid_meta_cache,
            local_cache=local_grid_meta_cache,
        )
        expected_digest = _compute_record_digest(
            _grid_record_digest_fields(
                source=source, field=field, run_utc=run_utc, release_utc=release_utc,
                received_utc=received_utc, valid_utc=valid_utc, expires_utc=expires_utc,
                revision=revision, snapshot_role=snapshot_role, evidence_kind=evidence_kind,
                tier=tier, grid_id=grid_id, shape_json=shape_json, member_count=member_count,
                member_ids_json=member_ids_json, stored_dtype=stored_dtype,
                logical_dtype=logical_dtype, scale=scale, offset=offset,
                nodata_value=nodata_value, units=units, provider_attribution=provider_attribution,
                licence=licence, grid_meta_json=grid_meta_json, extra_meta_json=extra_meta_json,
                codec=codec, blob_relpath=blob_relpath, blob_sha256=blob_sha256,
                blob_bytes=blob_bytes, raw_bytes=raw_bytes, raw_sha256=raw_sha256,
            )
        )
        if record_sha256 != expected_digest:
            raise ArchiveIntegrityError("corrupt_catalog", f"Grid slice {slice_id} provenance digest mismatch.")
        shape = tuple(int(d) for d in json.loads(shape_json))
        member_ids = tuple(int(m) for m in json.loads(member_ids_json)) if member_ids_json is not None else None
        extra_meta = json.loads(extra_meta_json)
        _check_no_private_coords(extra_meta, "extra_meta.")

        decoded_arr: np.ndarray | None = None
        if include_array:
            raw = self._read_verified_blob(blob_relpath, blob_sha256, blob_bytes, codec)
            decoded_arr = _decode_array(
                raw,
                shape=shape,
                stored_dtype_name=stored_dtype,
                logical_dtype_name=logical_dtype,
                scale=scale,
                offset=offset,
                nodata_value=nodata_value,
                raw_bytes=raw_bytes,
                raw_sha256=raw_sha256,
            )

        effective_tier, freshness_status, is_expired = _evaluate_tier_and_freshness(
            stored_tier=tier,
            expires_utc=expires_utc,
            now_dt=now_dt,
        )
        rec = GridSliceRecord(
            slice_id=int(slice_id),
            source=source,
            field=field,
            run_utc=run_utc,
            release_utc=release_utc,
            received_utc=received_utc,
            valid_utc=valid_utc,
            expires_utc=expires_utc,
            revision=revision,
            snapshot_role=snapshot_role,
            evidence_kind=evidence_kind,
            tier=tier,
            effective_tier=effective_tier,
            freshness_status=freshness_status,
            is_expired=is_expired,
            superseded=bool(superseded),
            is_latest_for_valid=bool(is_latest_for_valid),
            grid_id=grid_id,
            shape=shape,
            member_count=int(member_count) if member_count is not None else None,
            member_ids=member_ids,
            stored_dtype=stored_dtype,
            logical_dtype=logical_dtype,
            scale=scale,
            offset=offset,
            nodata_value=nodata_value,
            units=units,
            provider_attribution=provider_attribution,
            licence=licence,
            codec=codec,
            blob_sha256=blob_sha256,
            blob_bytes=int(blob_bytes),
            raw_bytes=int(raw_bytes),
            raw_sha256=raw_sha256,
            extra_meta=extra_meta,
            array=decoded_arr,
        )
        return rec, grid_meta

    def _row_to_json_record(
        self,
        row: tuple[Any, ...],
        *,
        now_dt: datetime,
        include_data: bool,
    ) -> JsonArchiveRecord:
        (
            record_id, source, record_type, entity_id, run_utc, release_utc,
            received_utc, valid_utc, expires_utc, revision, snapshot_role,
            evidence_kind, tier, superseded, is_latest_for_valid,
            provider_attribution, licence, units, codec, blob_relpath,
            blob_sha256, blob_bytes, raw_bytes, raw_sha256, record_sha256,
        ) = row
        expected_digest = _compute_record_digest(
            _json_record_digest_fields(
                source=source, record_type=record_type, entity_id=entity_id,
                run_utc=run_utc, release_utc=release_utc, received_utc=received_utc,
                valid_utc=valid_utc, expires_utc=expires_utc, revision=revision,
                snapshot_role=snapshot_role, evidence_kind=evidence_kind, tier=tier,
                provider_attribution=provider_attribution, licence=licence, units=units,
                codec=codec, blob_relpath=blob_relpath, blob_sha256=blob_sha256,
                blob_bytes=blob_bytes, raw_bytes=raw_bytes, raw_sha256=raw_sha256,
            )
        )
        if record_sha256 != expected_digest:
            raise ArchiveIntegrityError("corrupt_catalog", f"JSON record {record_id} provenance digest mismatch.")
        data: Any = None
        if include_data:
            raw = self._read_verified_blob(blob_relpath, blob_sha256, blob_bytes, codec)
            if len(raw) != raw_bytes or _sha256_bytes(raw) != raw_sha256:
                raise ArchiveIntegrityError("corrupt_blob", f"JSON record {record_id} raw SHA-256 mismatch.")
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ArchiveIntegrityError("corrupt_blob", f"JSON record {record_id} decode failed: {exc}") from exc
        effective_tier, freshness_status, is_expired = _evaluate_tier_and_freshness(
            stored_tier=tier,
            expires_utc=expires_utc,
            now_dt=now_dt,
        )
        return JsonArchiveRecord(
            record_id=int(record_id),
            source=source,
            record_type=record_type,
            entity_id=entity_id,
            run_utc=run_utc,
            release_utc=release_utc,
            received_utc=received_utc,
            valid_utc=valid_utc,
            expires_utc=expires_utc,
            revision=revision,
            snapshot_role=snapshot_role,
            evidence_kind=evidence_kind,
            tier=tier,
            effective_tier=effective_tier,
            freshness_status=freshness_status,
            is_expired=is_expired,
            superseded=bool(superseded),
            is_latest_for_valid=bool(is_latest_for_valid),
            provider_attribution=provider_attribution,
            licence=licence,
            units=units,
            codec=codec,
            blob_sha256=blob_sha256,
            blob_bytes=int(blob_bytes),
            raw_bytes=int(raw_bytes),
            raw_sha256=raw_sha256,
            data=data,
        )

    # ------------------------------------------------------------------
    # Grid slice writes & queries
    # ------------------------------------------------------------------

    def put_grid_slice(
        self,
        *,
        source: str,
        field: str,
        array: np.ndarray,
        run_utc: str,
        release_utc: str,
        received_utc: str,
        valid_utc: str,
        revision: str,
        snapshot_role: str = "latest_valid",
        evidence_kind: str = "provider",
        tier: str = "live",
        expires_utc: str | None = None,
        grid_id: str = "nl-island",
        units: str = "",
        provider_attribution: str = "",
        licence: str = "",
        grid_meta: dict[str, Any] | None = None,
        extra_meta: dict[str, Any] | None = None,
        dtype: str | None = None,
        scale: float | None = None,
        offset: float = 0.0,
        nodata: float | int | None = None,
        input_nodata: float | None = None,
        member_ids: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        """Append a versioned 2D or 3D numerical array slice to the archive.

        Never deletes superseded runs. Re-inserting an identical version key and
        identical content/provenance digest is idempotent (``deduplicated=True``);
        conflicting data for the same version key raises ``ArchiveValidationError``.
        """
        self._require_writable()
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        field_clean = _require_safe_id(field, "field")
        revision_clean = _require_safe_id(revision, "revision")
        grid_id_clean = _require_safe_id(grid_id, "grid_id")
        role_clean = _require_enum(snapshot_role, SNAPSHOT_ROLES, "snapshot_role")
        ev_clean = _require_enum(evidence_kind, EVIDENCE_KINDS, "evidence_kind")
        tier_clean = _require_enum(tier, RECORD_TIERS, "tier")
        run_s, release_s, received_s, valid_s, expires_s = _validate_provenance_clocks(
            run_utc=run_utc,
            release_utc=release_utc,
            received_utc=received_utc,
            valid_utc=valid_utc,
            expires_utc=expires_utc,
        )
        if type(units) is not str or len(units) > 64:
            raise ArchiveValidationError("invalid_input", "'units' must be a string (max 64 chars).")
        if type(provider_attribution) is not str or len(provider_attribution) > 256:
            raise ArchiveValidationError("invalid_input", "'provider_attribution' must be a bounded string.")
        if type(licence) is not str or len(licence) > 256:
            raise ArchiveValidationError("invalid_input", "'licence' must be a bounded string.")

        gmeta = _validate_grid_meta(grid_meta)
        emeta = dict(extra_meta) if extra_meta is not None else {}
        _check_no_private_coords(emeta, "extra_meta.")

        encoded, stored_dtype_name, logical_dtype_name, scale_out, offset_out, nodata_out = _encode_array(
            array,
            target_dtype=dtype,
            scale=scale,
            offset=offset,
            nodata=nodata,
            input_nodata=input_nodata,
        )
        shape = tuple(int(d) for d in encoded.shape)
        if encoded.ndim == 3:
            member_count: int | None = int(shape[0])
            if member_ids is not None:
                mids = [int(m) for m in member_ids]
                if len(mids) != member_count or len(set(mids)) != member_count:
                    raise ArchiveValidationError(
                        "invalid_member_identity",
                        f"'member_ids' must contain {member_count} unique integers.",
                    )
            else:
                mids = list(range(member_count))
            member_ids_json: str | None = canonical_json(mids)
        else:
            member_count = None
            if member_ids is not None:
                raise ArchiveValidationError("invalid_member_identity", "'member_ids' is only valid for 3D arrays.")
            member_ids_json = None

        raw_bytes_data = encoded.tobytes(order="C")
        raw_sha = _sha256_bytes(raw_bytes_data)
        compressed, codec = _compress_bytes(
            raw_bytes_data,
            typesize=encoded.dtype.itemsize,
            prefer_blosc2=self.prefer_blosc2,
        )
        blob_sha = _sha256_bytes(compressed)
        blob_relpath, blob_path = self._blob_path_for(source_clean, blob_sha)
        shape_json = canonical_json(list(shape))
        grid_meta_json = canonical_json(gmeta)
        extra_meta_json = canonical_json(emeta)
        nodata_db = float(nodata_out) if nodata_out is not None else None
        dedup_grid_meta = _should_dedup_grid_meta(gmeta, grid_meta_json)
        if dedup_grid_meta:
            grid_meta_sha: str | None = _sha256_bytes(grid_meta_json.encode("utf-8"))
            stored_grid_meta_json = _make_grid_meta_ref_stub(grid_meta_sha, grid_id_clean)
        else:
            grid_meta_sha = None
            stored_grid_meta_json = grid_meta_json
        record_sha = _compute_record_digest(
            _grid_record_digest_fields(
                source=source_clean, field=field_clean, run_utc=run_s, release_utc=release_s,
                received_utc=received_s, valid_utc=valid_s, expires_utc=expires_s,
                revision=revision_clean, snapshot_role=role_clean, evidence_kind=ev_clean,
                tier=tier_clean, grid_id=grid_id_clean, shape_json=shape_json,
                member_count=member_count, member_ids_json=member_ids_json,
                stored_dtype=stored_dtype_name, logical_dtype=logical_dtype_name,
                scale=scale_out, offset=offset_out, nodata_value=nodata_db,
                units=units, provider_attribution=provider_attribution, licence=licence,
                grid_meta_json=grid_meta_json, extra_meta_json=extra_meta_json,
                codec=codec, blob_relpath=blob_relpath, blob_sha256=blob_sha,
                blob_bytes=len(compressed), raw_bytes=len(raw_bytes_data), raw_sha256=raw_sha,
            )
        )

        # Write content-addressed blob atomically before committing catalog row.
        _write_blob_atomic(blob_path, compressed, blob_sha)

        with self._transaction(source_clean) as db:
            existing = db.execute(
                """
                SELECT slice_id, record_sha256, is_latest_for_valid
                FROM grid_slices
                WHERE source = ? AND field = ? AND run_utc = ? AND revision = ? AND valid_utc = ? AND snapshot_role = ?
                """,
                (source_clean, field_clean, run_s, revision_clean, valid_s, role_clean),
            ).fetchone()
            if existing is not None:
                if existing[1] != record_sha:
                    raise ArchiveValidationError(
                        "immutable_conflict",
                        "Conflicting grid slice for existing append-only version key; bump 'revision' instead.",
                    )
                superseded_cnt = db.execute(
                    "SELECT COUNT(*) FROM grid_slices WHERE source = ? AND field = ? AND valid_utc = ? AND superseded = 1",
                    (source_clean, field_clean, valid_s),
                ).fetchone()[0]
                return {
                    "slice_id": int(existing[0]),
                    "deduplicated": True,
                    "blob_sha256": blob_sha,
                    "raw_sha256": raw_sha,
                    "blob_bytes": len(compressed),
                    "raw_bytes": len(raw_bytes_data),
                    "codec": codec,
                    "is_latest_for_valid": bool(existing[2]),
                    "superseded_count": int(superseded_cnt),
                }

            if dedup_grid_meta and grid_meta_sha is not None:
                db.execute(
                    """
                    INSERT OR IGNORE INTO grid_geometries (
                        grid_meta_sha256, grid_id, grid_meta_json, created_utc
                    ) VALUES (?, ?, ?, ?)
                    """,
                    (
                        grid_meta_sha,
                        grid_id_clean,
                        grid_meta_json,
                        _format_utc(self._current_utc_dt(None)),
                    ),
                )

            cur = db.execute(
                """
                INSERT INTO grid_slices (
                    source, field, run_utc, release_utc, received_utc, valid_utc, expires_utc,
                    revision, snapshot_role, evidence_kind, tier, superseded, is_latest_for_valid,
                    grid_id, shape_json, member_count, member_ids_json, stored_dtype, logical_dtype,
                    scale, offset, nodata_value, units, provider_attribution, licence,
                    grid_meta_json, extra_meta_json, codec, blob_relpath, blob_sha256,
                    blob_bytes, raw_bytes, raw_sha256, record_sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_clean, field_clean, run_s, release_s, received_s, valid_s, expires_s,
                    revision_clean, role_clean, ev_clean, tier_clean,
                    grid_id_clean, shape_json, member_count, member_ids_json, stored_dtype_name, logical_dtype_name,
                    scale_out, offset_out, nodata_db, units, provider_attribution, licence,
                    stored_grid_meta_json, extra_meta_json, codec, blob_relpath, blob_sha,
                    len(compressed), len(raw_bytes_data), raw_sha, record_sha,
                ),
            )
            slice_id = int(cur.lastrowid)
            winner_id = self._recompute_grid_latest_pointer(db, source_clean, field_clean, valid_s)
            superseded_cnt = db.execute(
                "SELECT COUNT(*) FROM grid_slices WHERE source = ? AND field = ? AND valid_utc = ? AND superseded = 1",
                (source_clean, field_clean, valid_s),
            ).fetchone()[0]

        return {
            "slice_id": slice_id,
            "deduplicated": False,
            "blob_sha256": blob_sha,
            "raw_sha256": raw_sha,
            "blob_bytes": len(compressed),
            "raw_bytes": len(raw_bytes_data),
            "codec": codec,
            "is_latest_for_valid": winner_id == slice_id,
            "superseded_count": int(superseded_cnt),
        }

    def existing_grid_slices(
        self,
        source: str,
        *,
        field: str | None = None,
        fields: Sequence[str] | None = None,
        run_utc: str | None = None,
        start_valid_utc: str | None = None,
        end_valid_utc: str | None = None,
    ) -> set[tuple[str, str, str]]:
        """Return ``{(field, run_utc, valid_utc), ...}`` via a fast metadata-only SQL query.

        Never reads blobs or ``grid_meta_json``.
        """
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        if field is not None and fields is not None:
            raise ArchiveValidationError(
                "invalid_input",
                "Specify either 'field' or 'fields', not both.",
            )
        start_dt = _parse_utc(start_valid_utc, "start_valid_utc") if start_valid_utc is not None else None
        end_dt = _parse_utc(end_valid_utc, "end_valid_utc") if end_valid_utc is not None else None
        if start_dt is not None and end_dt is not None and end_dt < start_dt:
            raise ArchiveValidationError("invalid_window", "'end_valid_utc' must be >= 'start_valid_utc'.")
        run_norm = _parse_utc_str(run_utc, "run_utc") if run_utc is not None else None

        clauses = ["source = ?"]
        params: list[Any] = [source_clean]
        if field is not None:
            field_clean = _require_safe_id(field, "field")
            clauses.append("field = ?")
            params.append(field_clean)
        elif fields is not None:
            clean_fields = list(dict.fromkeys(_require_safe_id(f, "field") for f in fields))
            if not clean_fields:
                return set()
            placeholders = ",".join("?" for _ in clean_fields)
            clauses.append(f"field IN ({placeholders})")
            params.extend(clean_fields)
        if run_norm is not None:
            clauses.append("run_utc = ?")
            params.append(run_norm)

        if self.layout == "per_source" and not self._source_db_path(source_clean).is_file():
            return set()

        sql = f"SELECT field, run_utc, valid_utc FROM grid_slices WHERE {' AND '.join(clauses)}"
        with self._read_conn(source_clean) as db:
            rows = db.execute(sql, tuple(params)).fetchall()

        if start_dt is None and end_dt is None:
            return {(str(r[0]), str(r[1]), str(r[2])) for r in rows}

        out: set[tuple[str, str, str]] = set()
        for r_field, r_run, r_valid in rows:
            valid_dt = _parse_utc(r_valid, "valid_utc")
            if start_dt is not None and valid_dt < start_dt:
                continue
            if end_dt is not None and valid_dt > end_dt:
                continue
            out.add((str(r_field), str(r_run), str(r_valid)))
        return out

    def _compact_single_db(self, db_source: str | None, db_path: Path, *, vacuum: bool, now_s: str) -> dict[str, int]:
        if not db_path.is_file():
            return {"rows_compacted": 0, "unique_geometries": 0, "bytes_before": 0, "bytes_after": 0}
        _checkpoint_sqlite(db_path)
        bytes_before = int(db_path.stat().st_size)

        with self._read_conn(db_source) as db:
            candidate_ids = [
                int(r[0])
                for r in db.execute(
                    """
                    SELECT slice_id
                    FROM grid_slices
                    WHERE length(CAST(grid_meta_json AS BLOB)) > ?
                       OR instr(grid_meta_json, '"lat_grid"') > 0
                       OR instr(grid_meta_json, '"lon_grid"') > 0
                    ORDER BY slice_id
                    """,
                    (GRID_META_DEDUP_THRESHOLD_BYTES,),
                ).fetchall()
            ]

        rows_compacted = 0
        with self._transaction(db_source) as db:
            for slice_id in candidate_ids:
                row = db.execute(
                    "SELECT grid_id, grid_meta_json FROM grid_slices WHERE slice_id = ?",
                    (slice_id,),
                ).fetchone()
                if row is None:
                    continue
                grid_id, raw_meta_json = row
                ref, _ = _parse_grid_meta_ref(raw_meta_json)
                if ref is not None:
                    continue
                meta_sha = _sha256_bytes(raw_meta_json.encode("utf-8"))
                db.execute(
                    """
                    INSERT OR IGNORE INTO grid_geometries (
                        grid_meta_sha256, grid_id, grid_meta_json, created_utc
                    ) VALUES (?, ?, ?, ?)
                    """,
                    (meta_sha, grid_id, raw_meta_json, now_s),
                )
                stub = _make_grid_meta_ref_stub(meta_sha, grid_id)
                db.execute(
                    "UPDATE grid_slices SET grid_meta_json = ? WHERE slice_id = ?",
                    (stub, slice_id),
                )
                rows_compacted += 1
            unique_geometries = int(
                db.execute("SELECT COUNT(*) FROM grid_geometries").fetchone()[0]
            )

        if vacuum:
            vdb = sqlite3.connect(str(db_path), timeout=30.0, isolation_level=None)
            try:
                vdb.execute("PRAGMA busy_timeout=30000")
                vdb.execute("VACUUM")
            finally:
                vdb.close()
            _checkpoint_sqlite(db_path)
            _chmod_private(db_path, 0o600)

        bytes_after = int(db_path.stat().st_size)
        return {
            "rows_compacted": rows_compacted,
            "unique_geometries": unique_geometries,
            "bytes_before": bytes_before,
            "bytes_after": bytes_after,
        }

    def compact_grid_geometries(self, *, vacuum: bool = True) -> dict[str, Any]:
        """Deduplicate inline ``grid_slices.grid_meta_json`` rows into ``grid_geometries``.

        Preserves each slice's exact ``record_sha256`` by storing the exact inline
        JSON text keyed by its SHA-256 digest and replacing the row column with a
        compact ``$grid_meta_ref`` stub. Optionally runs ``VACUUM``.
        """
        self._require_writable()
        now_s = _format_utc(self._current_utc_dt(None))
        totals = {
            "rows_compacted": 0,
            "unique_geometries": 0,
            "bytes_before": 0,
            "bytes_after": 0,
        }
        for db_source, db_path in self._iter_db_targets():
            part = self._compact_single_db(db_source, db_path, vacuum=vacuum, now_s=now_s)
            for key in totals:
                totals[key] += part[key]
        return totals

    def _query_grid_rows(
        self,
        *,
        source: str,
        field: str,
        valid_start_dt: datetime | None,
        valid_end_dt: datetime | None,
        decision_cutoff_dt: datetime | None,
        snapshot_role: str | None,
        mode: str,
        now_dt: datetime,
        include_array: bool,
        latest_per_valid: bool,
    ) -> list[tuple[GridSliceRecord, dict[str, Any]]]:
        _require_enum(mode, QUERY_MODES, "mode")
        if snapshot_role is not None:
            _require_enum(snapshot_role, SNAPSHOT_ROLES, "snapshot_role")
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        if self.layout == "per_source" and not self._source_db_path(source_clean).is_file():
            return []

        with self._read_conn(source_clean) as db:
            rows = db.execute(
                f"""
                SELECT {_GRID_SELECT_COLS}
                FROM grid_slices
                WHERE source = ? AND field = ?
                """,
                (source_clean, field),
            ).fetchall()

        eligible: list[tuple[Any, ...]] = []
        for row in rows:
            valid_dt = _parse_utc(row[6], "valid_utc")
            if valid_start_dt is not None and valid_dt < valid_start_dt:
                continue
            if valid_end_dt is not None and valid_dt > valid_end_dt:
                continue
            if not _role_matches(row[9], snapshot_role):
                continue
            if decision_cutoff_dt is not None:
                if _parse_utc(row[5], "received_utc") > decision_cutoff_dt:
                    continue
                if _parse_utc(row[4], "release_utc") > decision_cutoff_dt:
                    continue
            if mode == "live":
                eff_tier, _, is_expired = _evaluate_tier_and_freshness(
                    stored_tier=row[11], expires_utc=row[7], now_dt=now_dt
                )
                if eff_tier != "live" or is_expired:
                    continue
            eligible.append(row)

        if latest_per_valid:
            by_valid: dict[str, tuple[Any, ...]] = {}
            for row in eligible:
                v_utc = row[6]
                prev = by_valid.get(v_utc)
                if prev is None or _sort_key_newest(row[3], row[8], row[4], row[5], int(row[0])) > _sort_key_newest(
                    prev[3], prev[8], prev[4], prev[5], int(prev[0])
                ):
                    by_valid[v_utc] = row
            selected = sorted(by_valid.values(), key=lambda r: (_parse_utc(r[6], "valid_utc"), r[0]))
        else:
            selected = sorted(
                eligible,
                key=lambda r: (_parse_utc(r[6], "valid_utc"), _sort_key_newest(r[3], r[8], r[4], r[5], int(r[0]))),
            )

        return [
            self._row_to_grid_record(row, now_dt=now_dt, include_array=include_array)
            for row in selected
        ]

    def get_latest_valid(
        self,
        source: str,
        field: str,
        valid_utc: str,
        *,
        mode: str = "any",
        now_utc: str | None = None,
        include_array: bool = True,
    ) -> GridSliceRecord | None:
        """Return the newest ``latest_valid`` (or ``both``) slice for ``(source, field, valid_utc)``."""
        target_dt = _parse_utc(valid_utc, "valid_utc")
        now_dt = self._current_utc_dt(now_utc)
        results = self._query_grid_rows(
            source=source,
            field=field,
            valid_start_dt=target_dt,
            valid_end_dt=target_dt,
            decision_cutoff_dt=None,
            snapshot_role="latest_valid",
            mode=mode,
            now_dt=now_dt,
            include_array=include_array,
            latest_per_valid=True,
        )
        return results[0][0] if results else None

    def get_departure_18z(
        self,
        source: str,
        field: str,
        valid_utc: str,
        *,
        decision_cutoff_utc: str | None = None,
        mode: str = "historical_replay",
        now_utc: str | None = None,
        include_array: bool = True,
    ) -> GridSliceRecord | None:
        """Return the pinned ``departure_18z`` (or ``both``) slice for ``(source, field, valid_utc)``."""
        target_dt = _parse_utc(valid_utc, "valid_utc")
        cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc") if decision_cutoff_utc is not None else None
        now_dt = self._current_utc_dt(now_utc)
        results = self._query_grid_rows(
            source=source,
            field=field,
            valid_start_dt=target_dt,
            valid_end_dt=target_dt,
            decision_cutoff_dt=cutoff_dt,
            snapshot_role="departure_18z",
            mode=mode,
            now_dt=now_dt,
            include_array=include_array,
            latest_per_valid=True,
        )
        return results[0][0] if results else None

    def query_grid_as_of(
        self,
        source: str,
        field: str,
        valid_start_utc: str,
        valid_end_utc: str,
        *,
        decision_cutoff_utc: str,
        snapshot_role: str | None = None,
        mode: str = "historical_replay",
        now_utc: str | None = None,
        include_array: bool = True,
        include_superseded: bool = False,
        latest_per_valid: bool = True,
    ) -> list[GridSliceRecord]:
        """Causal ADR 0001 grid query excluding future receipts and releases."""
        start_dt = _parse_utc(valid_start_utc, "valid_start_utc")
        end_dt = _parse_utc(valid_end_utc, "valid_end_utc")
        if end_dt < start_dt:
            raise ArchiveValidationError("invalid_window", "'valid_end_utc' must be >= 'valid_start_utc'.")
        cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc")
        now_dt = self._current_utc_dt(now_utc)
        results = self._query_grid_rows(
            source=source,
            field=field,
            valid_start_dt=start_dt,
            valid_end_dt=end_dt,
            decision_cutoff_dt=cutoff_dt,
            snapshot_role=snapshot_role,
            mode=mode,
            now_dt=now_dt,
            include_array=include_array,
            latest_per_valid=(False if include_superseded else latest_per_valid),
        )
        return [rec for rec, _ in results]

    def list_grid_history(
        self,
        source: str,
        field: str,
        valid_utc: str,
        *,
        include_array: bool = False,
        now_utc: str | None = None,
    ) -> list[GridSliceRecord]:
        """Return all archived versions (active and superseded) for ``(source, field, valid_utc)``."""
        target_dt = _parse_utc(valid_utc, "valid_utc")
        now_dt = self._current_utc_dt(now_utc)
        results = self._query_grid_rows(
            source=source,
            field=field,
            valid_start_dt=target_dt,
            valid_end_dt=target_dt,
            decision_cutoff_dt=None,
            snapshot_role=None,
            mode="any",
            now_dt=now_dt,
            include_array=include_array,
            latest_per_valid=False,
        )
        return [rec for rec, _ in results]

    def extract_point_series(
        self,
        source: str,
        field: str,
        lat: float,
        lon: float,
        valid_start_utc: str,
        valid_end_utc: str,
        *,
        decision_cutoff_utc: str,
        snapshot_role: str | None = None,
        mode: str = "historical_replay",
        now_utc: str | None = None,
    ) -> dict[str, Any]:
        """Extract a nearest-cell time series while preserving member identity and privacy.

        Never returns the caller's raw ``lat``/``lon`` coordinates or local paths.
        """
        start_dt = _parse_utc(valid_start_utc, "valid_start_utc")
        end_dt = _parse_utc(valid_end_utc, "valid_end_utc")
        if end_dt < start_dt:
            raise ArchiveValidationError("invalid_window", "'valid_end_utc' must be >= 'valid_start_utc'.")
        cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc")
        now_dt = self._current_utc_dt(now_utc)
        rows = self._query_grid_rows(
            source=source,
            field=field,
            valid_start_dt=start_dt,
            valid_end_dt=end_dt,
            decision_cutoff_dt=cutoff_dt,
            snapshot_role=snapshot_role,
            mode=mode,
            now_dt=now_dt,
            include_array=True,
            latest_per_valid=True,
        )

        series: list[dict[str, Any]] = []
        cell_ref: dict[str, int] | None = None
        grid_id: str | None = None
        units: str | None = None
        for rec, gmeta in rows:
            assert rec.array is not None
            r_idx, c_idx = _find_nearest_cell(gmeta, lat, lon)
            if cell_ref is None:
                cell_ref = {"row": r_idx, "col": c_idx}
                grid_id = rec.grid_id
                units = rec.units
            if rec.array.ndim == 3:
                raw_vals = rec.array[:, r_idx, c_idx]
                vals_list: list[float | None] = [
                    float(v) if math.isfinite(float(v)) else None for v in raw_vals
                ]
                missing_cnt = sum(1 for v in vals_list if v is None)
                point_payload: dict[str, Any] = {
                    "values": vals_list,
                    "member_count": int(raw_vals.shape[0]),
                    "member_ids": list(rec.member_ids) if rec.member_ids is not None else list(range(int(raw_vals.shape[0]))),
                    "missing_member_count": missing_cnt,
                }
            else:
                scalar = float(rec.array[r_idx, c_idx])
                point_payload = {
                    "values": scalar if math.isfinite(scalar) else None,
                    "member_count": None,
                    "member_ids": None,
                    "missing_member_count": 0 if math.isfinite(scalar) else 1,
                }

            series.append({
                "valid_utc": rec.valid_utc,
                "valid_local": to_st_johns_display(rec.valid_utc),
                "run_utc": rec.run_utc,
                "release_utc": rec.release_utc,
                "received_utc": rec.received_utc,
                "expires_utc": rec.expires_utc,
                "revision": rec.revision,
                "snapshot_role": rec.snapshot_role,
                "tier": rec.tier,
                "effective_tier": rec.effective_tier,
                "freshness_status": rec.freshness_status,
                "evidence_kind": rec.evidence_kind,
                "provider_attribution": rec.provider_attribution,
                "licence": rec.licence,
                "units": rec.units,
                "cell_index": {"row": r_idx, "col": c_idx},
                **point_payload,
            })

        result = {
            "schema_version": ARCHIVE_SCHEMA_VERSION,
            "source": source,
            "field": field,
            "grid_id": grid_id,
            "units": units,
            "cell_index": cell_ref,
            "decision_cutoff_utc": _format_utc(cutoff_dt),
            "mode": mode,
            "display_timezone": DISPLAY_TIMEZONE,
            "count": len(series),
            "series": series,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
        _check_no_private_coords(result, "point_series.")
        return result

    # ------------------------------------------------------------------
    # JSON record writes & queries
    # ------------------------------------------------------------------

    def put_json_record(
        self,
        *,
        source: str,
        record_type: str,
        entity_id: str,
        payload: Any,
        run_utc: str,
        release_utc: str,
        received_utc: str,
        valid_utc: str,
        revision: str,
        snapshot_role: str = "latest_valid",
        evidence_kind: str = "provider",
        tier: str = "live",
        expires_utc: str | None = None,
        provider_attribution: str = "",
        licence: str = "",
        units: str | None = None,
    ) -> dict[str, Any]:
        """Append a versioned JSON record (station obs, ephemeris, context) to the archive."""
        self._require_writable()
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        rtype_clean = _require_safe_id(record_type, "record_type")
        entity_clean = _require_safe_id(entity_id, "entity_id")
        revision_clean = _require_safe_id(revision, "revision")
        role_clean = _require_enum(snapshot_role, SNAPSHOT_ROLES, "snapshot_role")
        ev_clean = _require_enum(evidence_kind, EVIDENCE_KINDS, "evidence_kind")
        tier_clean = _require_enum(tier, RECORD_TIERS, "tier")
        run_s, release_s, received_s, valid_s, expires_s = _validate_provenance_clocks(
            run_utc=run_utc,
            release_utc=release_utc,
            received_utc=received_utc,
            valid_utc=valid_utc,
            expires_utc=expires_utc,
        )
        if units is not None and (type(units) is not str or len(units) > 64):
            raise ArchiveValidationError("invalid_input", "'units' must be a bounded string or None.")
        if type(provider_attribution) is not str or len(provider_attribution) > 256:
            raise ArchiveValidationError("invalid_input", "'provider_attribution' must be a bounded string.")
        if type(licence) is not str or len(licence) > 256:
            raise ArchiveValidationError("invalid_input", "'licence' must be a bounded string.")

        try:
            raw_bytes_data = canonical_json(payload).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ArchiveValidationError("invalid_payload", f"JSON payload is not serializable: {exc}") from exc
        raw_sha = _sha256_bytes(raw_bytes_data)
        compressed, codec = _compress_bytes(raw_bytes_data, typesize=1, prefer_blosc2=self.prefer_blosc2)
        blob_sha = _sha256_bytes(compressed)
        blob_relpath, blob_path = self._blob_path_for(source_clean, blob_sha)
        record_sha = _compute_record_digest(
            _json_record_digest_fields(
                source=source_clean, record_type=rtype_clean, entity_id=entity_clean,
                run_utc=run_s, release_utc=release_s, received_utc=received_s,
                valid_utc=valid_s, expires_utc=expires_s, revision=revision_clean,
                snapshot_role=role_clean, evidence_kind=ev_clean, tier=tier_clean,
                provider_attribution=provider_attribution, licence=licence, units=units,
                codec=codec, blob_relpath=blob_relpath, blob_sha256=blob_sha,
                blob_bytes=len(compressed), raw_bytes=len(raw_bytes_data), raw_sha256=raw_sha,
            )
        )

        _write_blob_atomic(blob_path, compressed, blob_sha)

        with self._transaction(source_clean) as db:
            existing = db.execute(
                """
                SELECT record_id, record_sha256, is_latest_for_valid
                FROM json_records
                WHERE source = ? AND record_type = ? AND entity_id = ?
                  AND run_utc = ? AND revision = ? AND valid_utc = ? AND snapshot_role = ?
                """,
                (source_clean, rtype_clean, entity_clean, run_s, revision_clean, valid_s, role_clean),
            ).fetchone()
            if existing is not None:
                if existing[1] != record_sha:
                    raise ArchiveValidationError(
                        "immutable_conflict",
                        "Conflicting JSON record for existing append-only version key; bump 'revision' instead.",
                    )
                superseded_cnt = db.execute(
                    """
                    SELECT COUNT(*) FROM json_records
                    WHERE source = ? AND record_type = ? AND entity_id = ? AND valid_utc = ? AND superseded = 1
                    """,
                    (source_clean, rtype_clean, entity_clean, valid_s),
                ).fetchone()[0]
                return {
                    "record_id": int(existing[0]),
                    "deduplicated": True,
                    "blob_sha256": blob_sha,
                    "raw_sha256": raw_sha,
                    "blob_bytes": len(compressed),
                    "raw_bytes": len(raw_bytes_data),
                    "codec": codec,
                    "is_latest_for_valid": bool(existing[2]),
                    "superseded_count": int(superseded_cnt),
                }

            cur = db.execute(
                """
                INSERT INTO json_records (
                    source, record_type, entity_id, run_utc, release_utc, received_utc, valid_utc,
                    expires_utc, revision, snapshot_role, evidence_kind, tier, superseded,
                    is_latest_for_valid, provider_attribution, licence, units, codec, blob_relpath,
                    blob_sha256, blob_bytes, raw_bytes, raw_sha256, record_sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_clean, rtype_clean, entity_clean, run_s, release_s, received_s, valid_s,
                    expires_s, revision_clean, role_clean, ev_clean, tier_clean,
                    provider_attribution, licence, units, codec, blob_relpath,
                    blob_sha, len(compressed), len(raw_bytes_data), raw_sha, record_sha,
                ),
            )
            record_id = int(cur.lastrowid)
            winner_id = self._recompute_json_latest_pointer(db, source_clean, rtype_clean, entity_clean, valid_s)
            superseded_cnt = db.execute(
                """
                SELECT COUNT(*) FROM json_records
                WHERE source = ? AND record_type = ? AND entity_id = ? AND valid_utc = ? AND superseded = 1
                """,
                (source_clean, rtype_clean, entity_clean, valid_s),
            ).fetchone()[0]

        return {
            "record_id": record_id,
            "deduplicated": False,
            "blob_sha256": blob_sha,
            "raw_sha256": raw_sha,
            "blob_bytes": len(compressed),
            "raw_bytes": len(raw_bytes_data),
            "codec": codec,
            "is_latest_for_valid": winner_id == record_id,
            "superseded_count": int(superseded_cnt),
        }

    def _query_json_rows(
        self,
        *,
        source: str,
        record_type: str,
        entity_id: str,
        valid_start_dt: datetime | None,
        valid_end_dt: datetime | None,
        decision_cutoff_dt: datetime | None,
        snapshot_role: str | None,
        mode: str,
        now_dt: datetime,
        include_data: bool,
        latest_per_valid: bool,
    ) -> list[JsonArchiveRecord]:
        _require_enum(mode, QUERY_MODES, "mode")
        if snapshot_role is not None:
            _require_enum(snapshot_role, SNAPSHOT_ROLES, "snapshot_role")
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        if self.layout == "per_source" and not self._source_db_path(source_clean).is_file():
            return []

        with self._read_conn(source_clean) as db:
            rows = db.execute(
                f"""
                SELECT {_JSON_SELECT_COLS}
                FROM json_records
                WHERE source = ? AND record_type = ? AND entity_id = ?
                """,
                (source_clean, record_type, entity_id),
            ).fetchall()

        eligible: list[tuple[Any, ...]] = []
        for row in rows:
            valid_dt = _parse_utc(row[7], "valid_utc")
            if valid_start_dt is not None and valid_dt < valid_start_dt:
                continue
            if valid_end_dt is not None and valid_dt > valid_end_dt:
                continue
            if not _role_matches(row[10], snapshot_role):
                continue
            if decision_cutoff_dt is not None:
                if _parse_utc(row[6], "received_utc") > decision_cutoff_dt:
                    continue
                if _parse_utc(row[5], "release_utc") > decision_cutoff_dt:
                    continue
            if mode == "live":
                eff_tier, _, is_expired = _evaluate_tier_and_freshness(
                    stored_tier=row[12], expires_utc=row[8], now_dt=now_dt
                )
                if eff_tier != "live" or is_expired:
                    continue
            eligible.append(row)

        if latest_per_valid:
            by_valid: dict[str, tuple[Any, ...]] = {}
            for row in eligible:
                v_utc = row[7]
                prev = by_valid.get(v_utc)
                if prev is None or _sort_key_newest(row[4], row[9], row[5], row[6], int(row[0])) > _sort_key_newest(
                    prev[4], prev[9], prev[5], prev[6], int(prev[0])
                ):
                    by_valid[v_utc] = row
            selected = sorted(by_valid.values(), key=lambda r: (_parse_utc(r[7], "valid_utc"), r[0]))
        else:
            selected = sorted(
                eligible,
                key=lambda r: (_parse_utc(r[7], "valid_utc"), _sort_key_newest(r[4], r[9], r[5], r[6], int(r[0]))),
            )

        return [self._row_to_json_record(row, now_dt=now_dt, include_data=include_data) for row in selected]

    def get_latest_json(
        self,
        source: str,
        record_type: str,
        entity_id: str,
        valid_utc: str,
        *,
        mode: str = "any",
        now_utc: str | None = None,
        include_data: bool = True,
    ) -> JsonArchiveRecord | None:
        """Return the newest ``latest_valid`` (or ``both``) JSON record for the key."""
        target_dt = _parse_utc(valid_utc, "valid_utc")
        now_dt = self._current_utc_dt(now_utc)
        results = self._query_json_rows(
            source=source,
            record_type=record_type,
            entity_id=entity_id,
            valid_start_dt=target_dt,
            valid_end_dt=target_dt,
            decision_cutoff_dt=None,
            snapshot_role="latest_valid",
            mode=mode,
            now_dt=now_dt,
            include_data=include_data,
            latest_per_valid=True,
        )
        return results[0] if results else None

    def get_departure_18z_json(
        self,
        source: str,
        record_type: str,
        entity_id: str,
        valid_utc: str,
        *,
        decision_cutoff_utc: str | None = None,
        mode: str = "historical_replay",
        now_utc: str | None = None,
        include_data: bool = True,
    ) -> JsonArchiveRecord | None:
        """Return the pinned ``departure_18z`` (or ``both``) JSON record for the key."""
        target_dt = _parse_utc(valid_utc, "valid_utc")
        cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc") if decision_cutoff_utc is not None else None
        now_dt = self._current_utc_dt(now_utc)
        results = self._query_json_rows(
            source=source,
            record_type=record_type,
            entity_id=entity_id,
            valid_start_dt=target_dt,
            valid_end_dt=target_dt,
            decision_cutoff_dt=cutoff_dt,
            snapshot_role="departure_18z",
            mode=mode,
            now_dt=now_dt,
            include_data=include_data,
            latest_per_valid=True,
        )
        return results[0] if results else None

    def query_json_as_of(
        self,
        source: str,
        record_type: str,
        entity_id: str,
        valid_start_utc: str,
        valid_end_utc: str,
        *,
        decision_cutoff_utc: str,
        snapshot_role: str | None = None,
        mode: str = "historical_replay",
        now_utc: str | None = None,
        include_data: bool = True,
        latest_per_valid: bool = True,
    ) -> list[JsonArchiveRecord]:
        """Causal ADR 0001 JSON query excluding future receipts and releases."""
        start_dt = _parse_utc(valid_start_utc, "valid_start_utc")
        end_dt = _parse_utc(valid_end_utc, "valid_end_utc")
        if end_dt < start_dt:
            raise ArchiveValidationError("invalid_window", "'valid_end_utc' must be >= 'valid_start_utc'.")
        cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc")
        now_dt = self._current_utc_dt(now_utc)
        return self._query_json_rows(
            source=source,
            record_type=record_type,
            entity_id=entity_id,
            valid_start_dt=start_dt,
            valid_end_dt=end_dt,
            decision_cutoff_dt=cutoff_dt,
            snapshot_role=snapshot_role,
            mode=mode,
            now_dt=now_dt,
            include_data=include_data,
            latest_per_valid=latest_per_valid,
        )

    def existing_json_keys(
        self,
        source: str,
        *,
        record_type: str | None = None,
        entity_id: str | None = None,
    ) -> set[tuple[str, str, str, str]]:
        """Return ``{(record_type, entity_id, run_utc, valid_utc), ...}`` metadata-only keys."""
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        clauses = ["source = ?"]
        params: list[Any] = [source_clean]
        if record_type is not None:
            clauses.append("record_type = ?")
            params.append(_require_safe_id(record_type, "record_type"))
        if entity_id is not None:
            clauses.append("entity_id = ?")
            params.append(_require_safe_id(entity_id, "entity_id"))
        if self.layout == "per_source" and not self._source_db_path(source_clean).is_file():
            return set()
        sql = f"SELECT record_type, entity_id, run_utc, valid_utc FROM json_records WHERE {' AND '.join(clauses)}"
        with self._read_conn(source_clean) as db:
            rows = db.execute(sql, tuple(params)).fetchall()
        return {(str(r[0]), str(r[1]), str(r[2]), str(r[3])) for r in rows}

    def list_json_records(
        self,
        source: str,
        *,
        record_type: str | None = None,
        entity_id: str | None = None,
        include_data: bool = False,
        now_utc: str | None = None,
    ) -> list[JsonArchiveRecord]:
        """Return integrity-verified JSON records for ``source`` without private DB access."""
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        clauses = ["source = ?"]
        params: list[Any] = [source_clean]
        if record_type is not None:
            clauses.append("record_type = ?")
            params.append(_require_safe_id(record_type, "record_type"))
        if entity_id is not None:
            clauses.append("entity_id = ?")
            params.append(_require_safe_id(entity_id, "entity_id"))
        if self.layout == "per_source" and not self._source_db_path(source_clean).is_file():
            return []
        now_dt = self._current_utc_dt(now_utc)
        sql = (
            f"SELECT {_JSON_SELECT_COLS} FROM json_records "
            f"WHERE {' AND '.join(clauses)} "
            f"ORDER BY valid_utc, run_utc, revision, record_id"
        )
        with self._read_conn(source_clean) as db:
            rows = db.execute(sql, tuple(params)).fetchall()
        return [self._row_to_json_record(row, now_dt=now_dt, include_data=include_data) for row in rows]

    # ------------------------------------------------------------------
    # Sync checkpoints
    # ------------------------------------------------------------------

    def get_sync_checkpoint(self, source: str) -> SyncCheckpoint | None:
        """Return the last persisted sync checkpoint for ``source``, if any."""
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        if self.layout == "per_source" and not self._source_db_path(source_clean).is_file():
            return None
        with self._read_conn(source_clean) as db:
            row = db.execute(
                """
                SELECT source, last_run_utc, last_valid_utc, last_success_utc,
                       cursor_json, status, error_code, error_message,
                       records_ingested, bytes_ingested, updated_utc
                FROM sync_checkpoints
                WHERE source = ?
                """,
                (source_clean,),
            ).fetchone()
        if row is None:
            return None
        return SyncCheckpoint(
            source=row[0],
            last_run_utc=row[1],
            last_valid_utc=row[2],
            last_success_utc=row[3],
            cursor=json.loads(row[4]),
            status=row[5],
            error_code=row[6],
            error_message=row[7],
            records_ingested=int(row[8]),
            bytes_ingested=int(row[9]),
            updated_utc=row[10],
        )

    def list_sync_checkpoints(self) -> list[SyncCheckpoint]:
        """Return all persisted sync checkpoints sorted by ``source``."""
        found: list[SyncCheckpoint] = []
        for db_source, _ in self._iter_db_targets():
            with self._read_conn(db_source) as db:
                rows = db.execute(
                    """
                    SELECT source, last_run_utc, last_valid_utc, last_success_utc,
                           cursor_json, status, error_code, error_message,
                           records_ingested, bytes_ingested, updated_utc
                    FROM sync_checkpoints
                    ORDER BY source
                    """
                ).fetchall()
            for row in rows:
                found.append(
                    SyncCheckpoint(
                        source=row[0],
                        last_run_utc=row[1],
                        last_valid_utc=row[2],
                        last_success_utc=row[3],
                        cursor=json.loads(row[4]),
                        status=row[5],
                        error_code=row[6],
                        error_message=row[7],
                        records_ingested=int(row[8]),
                        bytes_ingested=int(row[9]),
                        updated_utc=row[10],
                    )
                )
        found.sort(key=lambda cp: cp.source)
        return found

    def update_sync_checkpoint(
        self,
        source: str,
        *,
        last_run_utc: str | None = None,
        last_valid_utc: str | None = None,
        last_success_utc: str | None = None,
        cursor: dict[str, Any] | None = None,
        status: str = "ok",
        error_code: str | None = None,
        error_message: str | None = None,
        records_ingested_delta: int = 0,
        bytes_ingested_delta: int = 0,
        updated_utc: str | None = None,
    ) -> SyncCheckpoint:
        """Persist or advance a resumable per-source ingestion checkpoint."""
        self._require_writable()
        source_clean = _require_safe_id(source, "source", pattern=_SOURCE_ID_RE, max_len=64)
        status_clean = _require_enum(status, _CHECKPOINT_STATUSES, "status")
        if type(records_ingested_delta) is not int or records_ingested_delta < 0:
            raise ArchiveValidationError("invalid_input", "'records_ingested_delta' must be a non-negative int.")
        if type(bytes_ingested_delta) is not int or bytes_ingested_delta < 0:
            raise ArchiveValidationError("invalid_input", "'bytes_ingested_delta' must be a non-negative int.")
        cursor_dict = dict(cursor) if cursor is not None else {}
        _check_no_private_coords(cursor_dict, "cursor.")
        upd_str = _parse_utc_str(updated_utc, "updated_utc") if updated_utc is not None else _format_utc(
            self._current_utc_dt(None)
        )
        run_s = _parse_optional_utc_str(last_run_utc, "last_run_utc")
        valid_s = _parse_optional_utc_str(last_valid_utc, "last_valid_utc")
        success_s = _parse_optional_utc_str(last_success_utc, "last_success_utc")

        with self._transaction(source_clean) as db:
            prev = db.execute(
                """
                SELECT last_run_utc, last_valid_utc, last_success_utc, cursor_json,
                       records_ingested, bytes_ingested
                FROM sync_checkpoints
                WHERE source = ?
                """,
                (source_clean,),
            ).fetchone()
            if prev is not None:
                eff_run = run_s if run_s is not None else prev[0]
                eff_valid = valid_s if valid_s is not None else prev[1]
                eff_success = success_s if success_s is not None else prev[2]
                eff_cursor = cursor_dict if cursor is not None else json.loads(prev[3])
                eff_records = int(prev[4]) + records_ingested_delta
                eff_bytes = int(prev[5]) + bytes_ingested_delta
            else:
                eff_run = run_s
                eff_valid = valid_s
                eff_success = success_s
                eff_cursor = cursor_dict
                eff_records = records_ingested_delta
                eff_bytes = bytes_ingested_delta

            db.execute(
                """
                INSERT OR REPLACE INTO sync_checkpoints (
                    source, last_run_utc, last_valid_utc, last_success_utc,
                    cursor_json, status, error_code, error_message,
                    records_ingested, bytes_ingested, updated_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_clean,
                    eff_run,
                    eff_valid,
                    eff_success,
                    canonical_json(eff_cursor),
                    status_clean,
                    error_code[:128] if error_code else None,
                    error_message[:256] if error_message else None,
                    eff_records,
                    eff_bytes,
                    upd_str,
                ),
            )
        return SyncCheckpoint(
            source=source_clean,
            last_run_utc=eff_run,
            last_valid_utc=eff_valid,
            last_success_utc=eff_success,
            cursor=eff_cursor,
            status=status_clean,
            error_code=error_code[:128] if error_code else None,
            error_message=error_message[:256] if error_message else None,
            records_ingested=eff_records,
            bytes_ingested=eff_bytes,
            updated_utc=upd_str,
        )

    # ------------------------------------------------------------------
    # Public summary & integrity verification
    # ------------------------------------------------------------------

    def coverage_summary(self, *, now_utc: str | None = None) -> dict[str, Any]:
        """Return a privacy-safe summary of archive coverage (no paths or private coordinates)."""
        now_dt = self._current_utc_dt(now_utc)
        now_s = _format_utc(now_dt)
        grid_rows: list[tuple[Any, ...]] = []
        json_rows: list[tuple[Any, ...]] = []
        checkpoints: list[tuple[Any, ...]] = []
        for db_source, _ in self._iter_db_targets():
            with self._read_conn(db_source) as db:
                grid_rows.extend(
                    db.execute(
                        """
                        SELECT source, run_utc, valid_utc, expires_utc, tier, superseded, blob_sha256, blob_bytes
                        FROM grid_slices
                        """
                    ).fetchall()
                )
                json_rows.extend(
                    db.execute(
                        """
                        SELECT source, run_utc, valid_utc, expires_utc, tier, superseded, blob_sha256, blob_bytes
                        FROM json_records
                        """
                    ).fetchall()
                )
                checkpoints.extend(
                    db.execute(
                        """
                        SELECT source, status, last_run_utc, last_valid_utc, last_success_utc,
                               records_ingested, bytes_ingested, updated_utc
                        FROM sync_checkpoints
                        ORDER BY source
                        """
                    ).fetchall()
                )
        checkpoints.sort(key=lambda r: r[0])

        per_source: dict[str, dict[str, Any]] = {}
        unique_blobs: dict[str, int] = {}

        def _acc(kind: str, rows: list[tuple[Any, ...]]) -> None:
            for source, run_utc, valid_utc, expires_utc, tier, superseded, blob_sha, blob_bytes in rows:
                unique_blobs[blob_sha] = int(blob_bytes)
                entry = per_source.setdefault(
                    source,
                    {
                        "source": source,
                        "grid_slice_count": 0,
                        "json_record_count": 0,
                        "active_count": 0,
                        "superseded_count": 0,
                        "live_eligible_count": 0,
                        "historical_count": 0,
                        "min_valid_utc": None,
                        "max_valid_utc": None,
                        "latest_run_utc": None,
                        "_min_valid_dt": None,
                        "_max_valid_dt": None,
                        "_latest_run_dt": None,
                        "_blob_bytes": {},
                    },
                )
                entry[f"{kind}_count"] += 1
                if superseded:
                    entry["superseded_count"] += 1
                else:
                    entry["active_count"] += 1
                eff_tier, _, is_expired = _evaluate_tier_and_freshness(
                    stored_tier=tier, expires_utc=expires_utc, now_dt=now_dt
                )
                if eff_tier == "live" and not is_expired:
                    entry["live_eligible_count"] += 1
                else:
                    entry["historical_count"] += 1
                v_dt = _parse_utc(valid_utc, "valid_utc")
                r_dt = _parse_utc(run_utc, "run_utc")
                if entry["_min_valid_dt"] is None or v_dt < entry["_min_valid_dt"]:
                    entry["_min_valid_dt"] = v_dt
                    entry["min_valid_utc"] = valid_utc
                if entry["_max_valid_dt"] is None or v_dt > entry["_max_valid_dt"]:
                    entry["_max_valid_dt"] = v_dt
                    entry["max_valid_utc"] = valid_utc
                if entry["_latest_run_dt"] is None or r_dt > entry["_latest_run_dt"]:
                    entry["_latest_run_dt"] = r_dt
                    entry["latest_run_utc"] = run_utc
                entry["_blob_bytes"][blob_sha] = int(blob_bytes)

        _acc("grid_slice", grid_rows)
        _acc("json_record", json_rows)

        sources_out: dict[str, dict[str, Any]] = {}
        for source in sorted(per_source.keys()):
            e = per_source[source]
            sources_out[source] = {
                "source": e["source"],
                "grid_slice_count": e["grid_slice_count"],
                "json_record_count": e["json_record_count"],
                "active_count": e["active_count"],
                "superseded_count": e["superseded_count"],
                "live_eligible_count": e["live_eligible_count"],
                "historical_count": e["historical_count"],
                "min_valid_utc": e["min_valid_utc"],
                "min_valid_local": to_st_johns_display(e["min_valid_utc"]) if e["min_valid_utc"] else None,
                "max_valid_utc": e["max_valid_utc"],
                "max_valid_local": to_st_johns_display(e["max_valid_utc"]) if e["max_valid_utc"] else None,
                "latest_run_utc": e["latest_run_utc"],
                "latest_run_local": to_st_johns_display(e["latest_run_utc"]) if e["latest_run_utc"] else None,
                "total_bytes": sum(e["_blob_bytes"].values()),
            }

        cp_out = {
            r[0]: {
                "status": r[1],
                "last_run_utc": r[2],
                "last_valid_utc": r[3],
                "last_success_utc": r[4],
                "records_ingested": int(r[5]),
                "bytes_ingested": int(r[6]),
                "updated_utc": r[7],
            }
            for r in checkpoints
        }

        summary = {
            "schema_version": ARCHIVE_SCHEMA_VERSION,
            "catalog_layout": self.layout,
            "generated_utc": now_s,
            "generated_local": to_st_johns_display(now_s),
            "display_timezone": DISPLAY_TIMEZONE,
            "region_bbox_id": "nl-island-v1",
            "read_only": self.read_only,
            "total_grid_slices": len(grid_rows),
            "total_json_records": len(json_rows),
            "unique_blob_count": len(unique_blobs),
            "total_bytes": sum(unique_blobs.values()),
            "sources": sources_out,
            "sync_checkpoints": cp_out,
            "blosc2_available": _blosc2 is not None,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
        _check_no_private_coords(summary, "coverage_summary.")
        return summary

    def verify_integrity(self, *, check_blobs: bool = True) -> dict[str, Any]:
        """Verify catalog provenance digests and (optionally) every content-addressed blob."""
        now_dt = self._current_utc_dt(None)
        grid_checked = 0
        json_checked = 0
        targets = self._iter_db_targets()
        for db_source, _ in targets:
            # Fresh per-DB cache ensures tampered/deleted grid_geometries always fail.
            verified_geoms: dict[str, tuple[str, dict[str, Any]]] = {}
            with self._read_conn(db_source) as db:
                g_rows = db.execute(
                    f"SELECT {_GRID_SELECT_COLS} FROM grid_slices"
                ).fetchall()
                j_rows = db.execute(
                    f"SELECT {_JSON_SELECT_COLS} FROM json_records"
                ).fetchall()
                if db_source is not None:
                    cp_sources = [
                        r[0]
                        for r in db.execute("SELECT source FROM sync_checkpoints").fetchall()
                    ]
                    for cp_src in cp_sources:
                        if cp_src != db_source:
                            raise ArchiveIntegrityError(
                                "source_mismatch",
                                f"Per-source catalog '{db_source}' contains checkpoint for unexpected source '{cp_src}'.",
                            )
                for row in g_rows:
                    if db_source is not None and row[1] != db_source:
                        raise ArchiveIntegrityError(
                            "source_mismatch",
                            f"Per-source catalog '{db_source}' contains grid slice for unexpected source '{row[1]}'.",
                        )
                    self._row_to_grid_record(
                        row,
                        now_dt=now_dt,
                        include_array=check_blobs,
                        db=db,
                        use_grid_meta_cache=False,
                        local_grid_meta_cache=verified_geoms,
                    )
                    grid_checked += 1

            for row in j_rows:
                if db_source is not None and row[1] != db_source:
                    raise ArchiveIntegrityError(
                        "source_mismatch",
                        f"Per-source catalog '{db_source}' contains JSON record for unexpected source '{row[1]}'.",
                    )
                self._row_to_json_record(row, now_dt=now_dt, include_data=check_blobs)
                json_checked += 1

        return {
            "ok": True,
            "catalog_layout": self.layout,
            "sources_verified": len(targets),
            "grid_slices_verified": grid_checked,
            "json_records_verified": json_checked,
            "blobs_checked": bool(check_blobs),
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }


# ---------------------------------------------------------------------------
# Non-destructive legacy -> per-source migration & CLI
# ---------------------------------------------------------------------------

_GRID_INSERT_SQL = """
    INSERT INTO grid_slices (
        slice_id, source, field, run_utc, release_utc, received_utc, valid_utc,
        expires_utc, revision, snapshot_role, evidence_kind, tier, superseded,
        is_latest_for_valid, grid_id, shape_json, member_count, member_ids_json,
        stored_dtype, logical_dtype, scale, offset, nodata_value, units,
        provider_attribution, licence, grid_meta_json, extra_meta_json, codec,
        blob_relpath, blob_sha256, blob_bytes, raw_bytes, raw_sha256, record_sha256
    ) VALUES (
        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
    )
"""

_JSON_INSERT_SQL = """
    INSERT INTO json_records (
        record_id, source, record_type, entity_id, run_utc, release_utc,
        received_utc, valid_utc, expires_utc, revision, snapshot_role,
        evidence_kind, tier, superseded, is_latest_for_valid,
        provider_attribution, licence, units, codec, blob_relpath,
        blob_sha256, blob_bytes, raw_bytes, raw_sha256, record_sha256
    ) VALUES (
        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
    )
"""

_CHECKPOINT_INSERT_SQL = """
    INSERT INTO sync_checkpoints (
        source, last_run_utc, last_valid_utc, last_success_utc,
        cursor_json, status, error_code, error_message,
        records_ingested, bytes_ingested, updated_utc
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _validate_backup_name(backup_name: str) -> str:
    if (
        type(backup_name) is not str
        or not backup_name
        or len(backup_name) > 128
        or backup_name.startswith(".")
        or "/" in backup_name
        or "\\" in backup_name
        or ".." in backup_name
        or backup_name == LEGACY_CATALOG_NAME
    ):
        raise ArchiveValidationError(
            "invalid_input",
            "'backup_name' must be a safe standalone filename distinct from the legacy catalog.",
        )
    return backup_name


def _has_table(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _open_legacy_read_conn(legacy_path: Path, *, allow_wal_read: bool) -> sqlite3.Connection:
    wal_path = legacy_path.with_name(legacy_path.name + "-wal")
    has_wal_data = wal_path.exists() and wal_path.stat().st_size > 0
    if allow_wal_read and has_wal_data:
        uri = legacy_path.resolve().as_uri() + "?mode=ro"
        return sqlite3.connect(uri, uri=True, timeout=30.0)
    uri = legacy_path.resolve().as_uri() + "?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True, timeout=30.0)


def split_legacy_catalog(
    archive_dir: str | Path | None = None,
    *,
    dry_run: bool = False,
    verify: bool = True,
    backup_name: str = DEFAULT_LEGACY_BACKUP_NAME,
) -> dict[str, Any]:
    """Non-destructively split legacy ``catalog.sqlite`` into ``catalogs/<source>.sqlite``.

    Preserves all rows, provenance digests (``record_sha256``), ``superseded`` /
    ``is_latest_for_valid`` flags, and blob files verbatim without rewriting or
    moving any content-addressed blobs. Renames ``catalog.sqlite`` to
    ``backup_name`` only after verification succeeds.
    """
    resolved = resolve_archive_dir(archive_dir)
    backup_clean = _validate_backup_name(backup_name)
    legacy_path = resolved / LEGACY_CATALOG_NAME
    catalogs_dir = resolved / CATALOGS_DIRNAME
    backup_path = resolved / backup_clean

    existing_dbs = _discover_per_source_dbs(catalogs_dir)
    if existing_dbs:
        raise ArchiveValidationError(
            "already_migrated",
            "Per-source catalog database(s) already exist; aborting migration without modifying legacy catalog.",
        )
    if not legacy_path.is_file():
        raise FileNotFoundError("Legacy catalog does not exist in archive directory.")
    if not dry_run and backup_path.exists():
        raise ArchiveValidationError(
            "backup_exists",
            "Legacy backup target already exists; refusing to overwrite.",
        )

    if dry_run:
        src_conn = _open_legacy_read_conn(legacy_path, allow_wal_read=True)
        try:
            g_counts = dict(
                src_conn.execute("SELECT source, COUNT(*) FROM grid_slices GROUP BY source").fetchall()
            ) if _has_table(src_conn, "grid_slices") else {}
            j_counts = dict(
                src_conn.execute("SELECT source, COUNT(*) FROM json_records GROUP BY source").fetchall()
            ) if _has_table(src_conn, "json_records") else {}
            c_counts = dict(
                src_conn.execute("SELECT source, COUNT(*) FROM sync_checkpoints GROUP BY source").fetchall()
            ) if _has_table(src_conn, "sync_checkpoints") else {}
        finally:
            src_conn.close()

        sources = sorted(set(g_counts) | set(j_counts) | set(c_counts))
        for src in sources:
            _require_safe_id(src, "source", pattern=_SOURCE_ID_RE, max_len=64)
        per_source = {
            src: {
                "grid_slices": int(g_counts.get(src, 0)),
                "json_records": int(j_counts.get(src, 0)),
                "sync_checkpoints": int(c_counts.get(src, 0)),
            }
            for src in sources
        }
        return {
            "status": "dry_run",
            "dry_run": True,
            "source_count": len(sources),
            "sources": per_source,
            "total_grid_slices": sum(v["grid_slices"] for v in per_source.values()),
            "total_json_records": sum(v["json_records"] for v in per_source.values()),
            "total_checkpoints": sum(v["sync_checkpoints"] for v in per_source.values()),
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }

    # Live migration: checkpoint legacy WAL before reading/splitting.
    _checkpoint_sqlite(legacy_path)
    now_s = _format_utc(datetime.now(timezone.utc))

    src_conn = _open_legacy_read_conn(legacy_path, allow_wal_read=False)
    try:
        meta_row: tuple[str, str, str] | None = None
        if _has_table(src_conn, "archive_meta"):
            row = src_conn.execute(
                "SELECT schema_version, created_utc, bbox_json FROM archive_meta WHERE id = 1"
            ).fetchone()
            if row is not None:
                meta_row = (str(row[0]), str(row[1]), str(row[2]))

        g_rows = (
            src_conn.execute(f"SELECT {_GRID_SELECT_COLS} FROM grid_slices ORDER BY slice_id").fetchall()
            if _has_table(src_conn, "grid_slices")
            else []
        )
        j_rows = (
            src_conn.execute(f"SELECT {_JSON_SELECT_COLS} FROM json_records ORDER BY record_id").fetchall()
            if _has_table(src_conn, "json_records")
            else []
        )
        c_rows = (
            src_conn.execute(
                """
                SELECT source, last_run_utc, last_valid_utc, last_success_utc,
                       cursor_json, status, error_code, error_message,
                       records_ingested, bytes_ingested, updated_utc
                FROM sync_checkpoints
                ORDER BY source
                """
            ).fetchall()
            if _has_table(src_conn, "sync_checkpoints")
            else []
        )
        geoms_by_sha: dict[str, tuple[str, str, str, str]] = {}
        if _has_table(src_conn, "grid_geometries"):
            for gr in src_conn.execute(
                "SELECT grid_meta_sha256, grid_id, grid_meta_json, created_utc FROM grid_geometries"
            ).fetchall():
                geoms_by_sha[str(gr[0])] = (str(gr[0]), str(gr[1]), str(gr[2]), str(gr[3]))
    finally:
        src_conn.close()

    grid_by_source: dict[str, list[tuple[Any, ...]]] = {}
    json_by_source: dict[str, list[tuple[Any, ...]]] = {}
    cp_by_source: dict[str, list[tuple[Any, ...]]] = {}
    for row in g_rows:
        src = _require_safe_id(row[1], "source", pattern=_SOURCE_ID_RE, max_len=64)
        grid_by_source.setdefault(src, []).append(row)
    for row in j_rows:
        src = _require_safe_id(row[1], "source", pattern=_SOURCE_ID_RE, max_len=64)
        json_by_source.setdefault(src, []).append(row)
    for row in c_rows:
        src = _require_safe_id(row[0], "source", pattern=_SOURCE_ID_RE, max_len=64)
        cp_by_source.setdefault(src, []).append(row)

    sources = sorted(set(grid_by_source) | set(json_by_source) | set(cp_by_source))
    per_source_summary = {
        src: {
            "grid_slices": len(grid_by_source.get(src, [])),
            "json_records": len(json_by_source.get(src, [])),
            "sync_checkpoints": len(cp_by_source.get(src, [])),
        }
        for src in sources
    }
    total_grid = len(g_rows)
    total_json = len(j_rows)
    total_cp = len(c_rows)
    total_geoms_copied = 0

    catalogs_existed = catalogs_dir.is_dir()
    catalogs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    _chmod_private(catalogs_dir, 0o700)
    staging_dir = Path(tempfile.mkdtemp(dir=str(catalogs_dir), prefix=".migrate-staging-"))
    _chmod_private(staging_dir, 0o700)
    moved_paths: list[Path] = []

    try:
        staged_targets: list[tuple[str, Path]] = []
        for src in sources:
            staged_db = staging_dir / f"{src}.sqlite"
            _init_sqlite_catalog(staged_db, now_str=now_s, meta_row=meta_row)

            src_grid_rows = grid_by_source.get(src, [])
            src_json_rows = json_by_source.get(src, [])
            src_cp_rows = cp_by_source.get(src, [])

            referenced_geom_shas: set[str] = set()
            for gr in src_grid_rows:
                ref, _ = _parse_grid_meta_ref(gr[26])
                if ref is not None:
                    referenced_geom_shas.add(ref)

            dst = sqlite3.connect(str(staged_db), timeout=30.0, isolation_level=None)
            try:
                dst.execute("PRAGMA busy_timeout=30000")
                dst.execute("PRAGMA synchronous=FULL")
                dst.execute("BEGIN IMMEDIATE")
                for g_sha in sorted(referenced_geom_shas):
                    geom_row = geoms_by_sha.get(g_sha)
                    if geom_row is not None:
                        dst.execute(
                            """
                            INSERT OR IGNORE INTO grid_geometries (
                                grid_meta_sha256, grid_id, grid_meta_json, created_utc
                            ) VALUES (?, ?, ?, ?)
                            """,
                            geom_row,
                        )
                        total_geoms_copied += 1
                if src_grid_rows:
                    dst.executemany(_GRID_INSERT_SQL, src_grid_rows)
                if src_json_rows:
                    dst.executemany(_JSON_INSERT_SQL, src_json_rows)
                if src_cp_rows:
                    dst.executemany(_CHECKPOINT_INSERT_SQL, src_cp_rows)
                dst.execute("COMMIT")
            except BaseException:
                if dst.in_transaction:
                    dst.execute("ROLLBACK")
                raise
            finally:
                dst.close()

            _checkpoint_sqlite(staged_db)
            _chmod_private(staged_db, 0o600)
            for suffix in ("-wal", "-shm"):
                sc = staged_db.with_name(staged_db.name + suffix)
                if sc.exists() and sc.stat().st_size == 0:
                    sc.unlink(missing_ok=True)
            staged_targets.append((src, staged_db))

        for src, staged_db in staged_targets:
            dest_db = catalogs_dir / f"{src}.sqlite"
            os.replace(staged_db, dest_db)
            _chmod_private(dest_db, 0o600)
            moved_paths.append(dest_db)

        shutil.rmtree(staging_dir, ignore_errors=True)

        # Verify exact row counts before touching legacy catalog.sqlite.
        if sources:
            new_total_grid = 0
            new_total_json = 0
            new_total_cp = 0
            for src in sources:
                dest_db = catalogs_dir / f"{src}.sqlite"
                ro_db = sqlite3.connect(dest_db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True, timeout=30.0)
                try:
                    g_cnt = int(ro_db.execute("SELECT COUNT(*) FROM grid_slices").fetchone()[0])
                    j_cnt = int(ro_db.execute("SELECT COUNT(*) FROM json_records").fetchone()[0])
                    c_cnt = int(ro_db.execute("SELECT COUNT(*) FROM sync_checkpoints").fetchone()[0])
                finally:
                    ro_db.close()
                expected = per_source_summary[src]
                if (g_cnt, j_cnt, c_cnt) != (expected["grid_slices"], expected["json_records"], expected["sync_checkpoints"]):
                    raise ArchiveIntegrityError(
                        "migration_count_mismatch",
                        f"Row count mismatch while verifying migrated catalog for source '{src}'.",
                    )
                new_total_grid += g_cnt
                new_total_json += j_cnt
                new_total_cp += c_cnt
            if (new_total_grid, new_total_json, new_total_cp) != (total_grid, total_json, total_cp):
                raise ArchiveIntegrityError(
                    "migration_count_mismatch",
                    "Aggregate row count mismatch after splitting legacy catalog.",
                )

            if verify:
                with NLArchive(resolved, read_only=True, layout="per_source") as check_arc:
                    check_arc.verify_integrity(check_blobs=False)

    except BaseException:
        shutil.rmtree(staging_dir, ignore_errors=True)
        for moved in moved_paths:
            for suffix in ("", "-wal", "-shm", "-journal"):
                candidate = moved.with_name(moved.name + suffix)
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    pass
        if not catalogs_existed:
            try:
                catalogs_dir.rmdir()
            except OSError:
                pass
        raise

    # All checks passed: preserve legacy catalog non-destructively under backup_name.
    os.replace(legacy_path, backup_path)
    _chmod_private(backup_path, 0o600)
    for suffix in ("-wal", "-shm"):
        legacy_sc = legacy_path.with_name(legacy_path.name + suffix)
        try:
            legacy_sc.unlink(missing_ok=True)
        except OSError:
            pass

    return {
        "status": "migrated",
        "dry_run": False,
        "verified": bool(verify),
        "source_count": len(sources),
        "sources": per_source_summary,
        "total_grid_slices": total_grid,
        "total_json_records": total_json,
        "total_checkpoints": total_cp,
        "total_geometries_copied": total_geoms_copied,
        "legacy_backup_created": True,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


NLArchive.split_legacy_catalog = staticmethod(split_legacy_catalog)


def _cli_main(argv: Sequence[str] | None = None) -> int:
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        prog="python -m avalon.nl_archive",
        description="Local NLArchive maintenance and migration CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_mig = sub.add_parser(
        "migrate-per-source",
        help="Non-destructively split legacy catalog into per-source catalogs.",
    )
    p_mig.add_argument("--archive-dir", type=Path, default=None, help="Private local NLArchive directory.")
    p_mig.add_argument("--dry-run", action="store_true", help="Inspect without creating or modifying files.")
    p_mig.add_argument("--no-verify", action="store_true", help="Skip integrity verification before rename.")
    p_mig.add_argument("--backup-name", default=DEFAULT_LEGACY_BACKUP_NAME, help="Backup filename for legacy catalog.")
    p_mig.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_cmp = sub.add_parser(
        "compact",
        help="Deduplicate inline grid_meta_json rows into grid_geometries.",
    )
    p_cmp.add_argument("--archive-dir", type=Path, default=None, help="Private local NLArchive directory.")
    p_cmp.add_argument("--no-vacuum", action="store_true", help="Skip SQLite VACUUM after compaction.")
    p_cmp.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_ver = sub.add_parser(
        "verify",
        help="Verify archive provenance digests (and optionally blobs).",
    )
    p_ver.add_argument("--archive-dir", type=Path, default=None, help="Private local NLArchive directory.")
    p_ver.add_argument("--check-blobs", action="store_true", help="Also verify every content-addressed blob.")
    p_ver.add_argument("--json", action="store_true", help="Emit JSON output.")

    args = parser.parse_args(list(argv) if argv is not None else None)
    resolved_dir = resolve_archive_dir(args.archive_dir)
    try:
        if args.command == "migrate-per-source":
            result = split_legacy_catalog(
                resolved_dir,
                dry_run=args.dry_run,
                verify=not args.no_verify,
                backup_name=args.backup_name,
            )
        elif args.command == "compact":
            with NLArchive(resolved_dir) as arc:
                result = arc.compact_grid_geometries(vacuum=not args.no_vacuum)
        elif args.command == "verify":
            with NLArchive(resolved_dir, read_only=True) as arc:
                result = arc.verify_integrity(check_blobs=args.check_blobs)
        else:  # pragma: no cover - argparse enforces choices
            return 2
    except Exception as exc:
        msg = _sanitize_cli_message(str(exc), resolved_dir)
        code = getattr(exc, "code", type(exc).__name__)
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error_code": code, "error": msg}, sort_keys=True))
        else:
            print(f"error ({code}): {msg}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main())
