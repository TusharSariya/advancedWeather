"""Read-only CGVD2013 directional horizon builder from retained DEM/building cache.

Derives 360-degree terrain horizon profiles (default 5-degree sectors = 72 bins)
and optional building obstacle overlays from retained NRCan HRDEM 1 m DTM
(`hrdem-470`), NRCan MRDEM 30 m DTM (`mrdem-470`), and Overture Maps building
footprints (`overture-470`) stored in `m4-cache.sqlite`.

Key invariants:
1. Read-only access: `m4-cache.sqlite` is opened strictly via
   `?mode=ro&immutable=1`. Missing, unreadable, or corrupt caches degrade
   cleanly to unavailable (`terrain: None`) without raising or mutating files.
2. Datum & mask fidelity: only `CGVD2013` DEM grids are accepted. `nodata`,
   non-finite values, and masked cells (`mask == 0`, matching repo raster
   conventions in `terrain_samples.mjs`) are NEVER treated as 0 m. Sectors
   with zero valid cells stay `masked: True, covered: False`.
3. True-north azimuths: EPSG:3979 (Canada Atlas Lambert) grid north is tilted
   ~37-38 degrees east of true north over the Avalon Peninsula. When
   `wgs84Vertices` are present, cell centers are projected to a local WGS84
   east-north tangent plane relative to the observer cell so bearings are true
   north clockwise and HRDEM/MRDEM grids share the exact same observer origin.
   Synthetic test grids without `wgs84Vertices` fall back cleanly to their
   affine `transform` in meters.
4. Honest uncertainty margins: accounts for observer eye height (~1.7 m),
   optional geometric Earth curvature drop (airless convention matching
   `planets_moon_adapter.py`), vertical/grid uncertainty, and an explicit
   far-field margin beyond the sampled radius (~1.5-2.1 km for MRDEM).
5. Building height honesty: underground buildings are skipped and buildings
   with missing `height` attributes are NEVER given invented heights.
6. Strict ADR 0001 / ADR 0002 & privacy compliance: never emits private
   coordinates, raw DEM grids, or local filesystem paths; never infers
   `access_status="verified_open"` from terrain or darkness.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Any, Literal, Mapping, Sequence

import numpy as np

from .observing_plan import (
    PlanValidationError,
    _format_utc,
    parse_rfc3339_instant,
)


REQUIRED_VERTICAL_DATUM = "CGVD2013"
DEFAULT_HRDEM_SOURCE = "hrdem-470"
DEFAULT_MRDEM_SOURCE = "mrdem-470"
DEFAULT_OVERTURE_SOURCE = "overture-470"

DEFAULT_SECTOR_WIDTH_DEG = 5.0
DEFAULT_OBSERVER_EYE_HEIGHT_M = 1.7
DEFAULT_MIN_SAMPLE_DISTANCE_M = 2.0
DEFAULT_FAR_FIELD_MARGIN_DEG = 2.0
DEFAULT_BASE_MARGIN_DEG = 0.5
DEFAULT_BUILDING_MARGIN_DEG = 1.5
DEFAULT_MAX_OBSTACLES = 256
EARTH_RADIUS_M = 6_371_000.0

_VERTICAL_ERR_BY_KIND_M = {
    "hrdem": 0.5,
    "mrdem": 1.5,
}
_VALID_ACCESS_STATUSES = ("verified_open", "closed", "unknown")
_VALID_ACCESS_DISPOSITIONS = ("eligible", "excluded", "unresolved")


def _default_cache_path() -> Path:
    return Path.home() / ".local" / "state" / "advancedWeather" / "m4-cache.sqlite"


def _parse_utc_optional(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value):
            return None
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if type(value) is not str or not value.strip():
        return None
    try:
        return parse_rfc3339_instant(value.strip(), "timestamp")
    except PlanValidationError:
        return None


def _truncate(text: str | None, max_len: int) -> str | None:
    if text is None:
        return None
    cleaned = " ".join(str(text).split())
    if not cleaned:
        return None
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def _read_cache_entry(
    cache_path: Path,
    source: str,
    site_id: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Read a single retained object strictly read-only (`?mode=ro&immutable=1`)."""
    try:
        resolved = cache_path.expanduser()
        if not resolved.is_file():
            return None, "cache_unavailable"
        uri = f"{resolved.resolve().as_uri()}?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            row = conn.execute(
                """
                SELECT valid, receipt, expires, payload
                FROM objects
                WHERE source = ? AND json_extract(key, '$.field') = ?
                ORDER BY receipt DESC
                LIMIT 1
                """,
                (source, site_id),
            ).fetchone()
    except (OSError, sqlite3.Error, ValueError):
        return None, "cache_read_error"

    if row is None:
        return None, "site_not_in_cache"

    valid_raw, receipt_raw, expires_raw, payload_raw = row
    try:
        if isinstance(payload_raw, (bytes, bytearray)):
            data = json.loads(payload_raw.decode("utf-8"))
        elif isinstance(payload_raw, str):
            data = json.loads(payload_raw)
        else:
            return None, "corrupt_cache_payload"
    except (UnicodeDecodeError, ValueError, TypeError):
        return None, "corrupt_cache_payload"

    if not isinstance(data, dict):
        return None, "corrupt_cache_payload"

    return {
        "source_key": source,
        "valid_raw": valid_raw,
        "receipt_raw": receipt_raw,
        "expires_raw": expires_raw,
        "data": data,
    }, None


def _normalize_entry(
    raw: Mapping[str, Any] | None,
    *,
    default_source_key: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Normalize either a cache-row wrapper or a bare in-memory dict (for tests)."""
    if raw is None:
        return None, None
    if not isinstance(raw, Mapping):
        return None, "invalid_entry"
    if isinstance(raw.get("data"), Mapping):
        data = dict(raw["data"])
        source_key = str(raw.get("source_key") or default_source_key)
        valid_raw = raw.get("valid_raw", data.get("valid"))
        receipt_raw = raw.get("receipt_raw", data.get("receipt"))
        expires_raw = raw.get("expires_raw", data.get("expires"))
    else:
        data = dict(raw)
        source_key = str(data.get("source_key") or default_source_key)
        valid_raw = data.get("valid")
        receipt_raw = data.get("receipt")
        expires_raw = data.get("expires")
    return {
        "source_key": source_key,
        "valid_dt": _parse_utc_optional(valid_raw),
        "received_dt": _parse_utc_optional(receipt_raw),
        "expires_dt": _parse_utc_optional(expires_raw),
        "data": data,
    }, None


def _wgs84_meters_per_degree(lat_deg: float) -> tuple[float, float]:
    """Local WGS84 meridian/parallel arc lengths (m/deg) at latitude."""
    phi = math.radians(lat_deg)
    m_lat = (
        111_132.92
        - 559.82 * math.cos(2.0 * phi)
        + 1.175 * math.cos(4.0 * phi)
    )
    m_lon = (
        111_412.84 * math.cos(phi)
        - 93.5 * math.cos(3.0 * phi)
    )
    return m_lon, m_lat


def _parse_numeric_grid(raw: Any, height: int, width: int) -> np.ndarray | None:
    if not isinstance(raw, list) or len(raw) != height:
        return None
    try:
        arr = np.empty((height, width), dtype=np.float64)
        for r, row in enumerate(raw):
            if not isinstance(row, list) or len(row) != width:
                return None
            for c, val in enumerate(row):
                if val is None or isinstance(val, bool):
                    arr[r, c] = np.nan
                else:
                    arr[r, c] = float(val)
    except (TypeError, ValueError):
        return None
    return arr


def _parse_validity_mask(raw_mask: Any, height: int, width: int) -> tuple[np.ndarray | None, bool]:
    """Parse raster validity mask (`1`/True = valid, `0`/False/None = masked).

    Returns (valid_bool_array, ok). If raw_mask is None, returns (None, True).
    """
    if raw_mask is None:
        return None, True
    if not isinstance(raw_mask, list) or len(raw_mask) != height:
        return None, False
    valid = np.zeros((height, width), dtype=bool)
    for r, row in enumerate(raw_mask):
        if not isinstance(row, list) or len(row) != width:
            return None, False
        for c, cell in enumerate(row):
            if cell is None:
                valid[r, c] = False
            elif isinstance(cell, bool):
                valid[r, c] = cell
            elif isinstance(cell, (int, float)) and math.isfinite(cell):
                valid[r, c] = cell != 0
            else:
                return None, False
    return valid, True


def _parse_dem_grid(
    entry: Mapping[str, Any],
    *,
    kind: str,
    expected_site_id: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and extract a single CGVD2013 DEM grid from an entry."""
    data = entry["data"]
    declared_site = data.get("site")
    if declared_site is not None and str(declared_site) != expected_site_id:
        return None, "terrain_site_mismatch"

    datum = data.get("datum")
    if datum != REQUIRED_VERTICAL_DATUM:
        return None, "datum_mismatch"

    width = data.get("width")
    height = data.get("height")
    if type(width) is not int or type(height) is not int or width <= 0 or height <= 0:
        return None, "corrupt_dem_grid"

    values = _parse_numeric_grid(data.get("values"), height, width)
    if values is None:
        return None, "corrupt_dem_grid"

    surface_raw = data.get("surfaceValues")
    surface_values = _parse_numeric_grid(surface_raw, height, width) if surface_raw is not None else None

    mask_valid, mask_ok = _parse_validity_mask(data.get("mask"), height, width)
    if not mask_ok:
        return None, "corrupt_dem_mask"

    surface_mask_valid, smask_ok = _parse_validity_mask(data.get("surfaceMask"), height, width)
    if not smask_ok:
        surface_mask_valid = None

    nodata_raw = data.get("nodata")
    nodata = float(nodata_raw) if isinstance(nodata_raw, (int, float)) and not isinstance(nodata_raw, bool) and math.isfinite(nodata_raw) else None

    valid = np.isfinite(values)
    if nodata is not None:
        valid &= np.abs(values - nodata) > 1e-6
    if mask_valid is not None:
        valid &= mask_valid

    surface_valid: np.ndarray | None = None
    if surface_values is not None:
        surface_valid = np.isfinite(surface_values)
        if nodata is not None:
            surface_valid &= np.abs(surface_values - nodata) > 1e-6
        if surface_mask_valid is not None:
            surface_valid &= surface_mask_valid

    # Parse optional wgs84Vertices (H+1, W+1, 2) [lon, lat].
    cell_lon: np.ndarray | None = None
    cell_lat: np.ndarray | None = None
    wv_raw = data.get("wgs84Vertices")
    if isinstance(wv_raw, list) and len(wv_raw) == height + 1:
        try:
            wv = np.asarray(wv_raw, dtype=np.float64)
            if wv.shape == (height + 1, width + 1, 2) and np.all(np.isfinite(wv)):
                cell_lon = 0.25 * (wv[:-1, :-1, 0] + wv[:-1, 1:, 0] + wv[1:, :-1, 0] + wv[1:, 1:, 0])
                cell_lat = 0.25 * (wv[:-1, :-1, 1] + wv[:-1, 1:, 1] + wv[1:, :-1, 1] + wv[1:, 1:, 1])
        except (TypeError, ValueError):
            cell_lon = None
            cell_lat = None

    transform_raw = data.get("transform")
    transform: dict[str, float] | None = None
    if isinstance(transform_raw, Mapping):
        try:
            transform = {
                "x0": float(transform_raw["x0"]),
                "dx": float(transform_raw["dx"]),
                "rx": float(transform_raw.get("rx", 0.0)),
                "y0": float(transform_raw["y0"]),
                "ry": float(transform_raw.get("ry", 0.0)),
                "dy": float(transform_raw["dy"]),
            }
            if not all(math.isfinite(v) for v in transform.values()):
                transform = None
        except (KeyError, TypeError, ValueError):
            transform = None

    res_raw = data.get("resolutionMetres")
    resolution_m = (
        float(res_raw)
        if isinstance(res_raw, (int, float)) and not isinstance(res_raw, bool) and math.isfinite(res_raw) and res_raw > 0
        else None
    )
    if resolution_m is None and transform is not None:
        resolution_m = math.hypot(transform["dx"], transform["ry"])

    return {
        "kind": kind,
        "source_key": entry["source_key"],
        "product": "HRDEM" if kind == "hrdem" else "MRDEM",
        "source_label": str(data.get("source") or entry["source_key"]),
        "edition": str(data["edition"]) if data.get("edition") else None,
        "datum": REQUIRED_VERTICAL_DATUM,
        "crs": str(data.get("crs")) if data.get("crs") else None,
        "width": width,
        "height": height,
        "resolution_m": resolution_m,
        "vertical_err_m": _VERTICAL_ERR_BY_KIND_M.get(kind, 1.5),
        "values": values,
        "valid": valid,
        "surface_values": surface_values,
        "surface_valid": surface_valid,
        "cell_lon": cell_lon,
        "cell_lat": cell_lat,
        "transform": transform,
        "received_dt": entry["received_dt"],
        "expires_dt": entry["expires_dt"],
        "valid_dt": entry["valid_dt"],
    }, None


def _project_grid_to_enu(
    grid: Mapping[str, Any],
    *,
    obs_lon_lat: tuple[float, float] | None,
    obs_xy: tuple[float, float] | None,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Compute local (east_m, north_m) arrays for every cell center relative to observer."""
    if obs_lon_lat is not None and grid["cell_lon"] is not None and grid["cell_lat"] is not None:
        lon0, lat0 = obs_lon_lat
        m_lon, m_lat = _wgs84_meters_per_degree(lat0)
        east = (grid["cell_lon"] - lon0) * m_lon
        north = (grid["cell_lat"] - lat0) * m_lat
        return east, north

    tr = grid["transform"]
    if tr is not None and obs_xy is not None:
        h, w = grid["height"], grid["width"]
        rows = np.arange(h, dtype=np.float64)[:, None] + 0.5
        cols = np.arange(w, dtype=np.float64)[None, :] + 0.5
        x = tr["x0"] + cols * tr["dx"] + rows * tr["rx"]
        y = tr["y0"] + cols * tr["ry"] + rows * tr["dy"]
        return x - obs_xy[0], y - obs_xy[1]

    if obs_xy is not None and grid["resolution_m"] is not None:
        # Fallback for minimal unit-test grids with resolutionMetres but no transform.
        h, w = grid["height"], grid["width"]
        res = grid["resolution_m"]
        r0, c0 = h // 2, w // 2
        cols = (np.arange(w, dtype=np.float64)[None, :] - c0) * res
        rows = (r0 - np.arange(h, dtype=np.float64)[:, None]) * res
        return np.broadcast_to(cols, (h, w)).copy(), np.broadcast_to(rows, (h, w)).copy()

    return None


def _sample_dem_elevation(
    grids: Sequence[Mapping[str, Any]],
    *,
    east_m: float,
    north_m: float,
    obs_lon_lat: tuple[float, float] | None,
    obs_xy: tuple[float, float] | None,
) -> float | None:
    """Sample underlying CGVD2013 DTM elevation (preferring finest resolution grid)."""
    for grid in sorted(grids, key=lambda g: g["resolution_m"] or 1e9):
        tr = grid["transform"]
        if obs_lon_lat is not None and grid["cell_lon"] is not None and grid["cell_lat"] is not None:
            # Nearest-cell lookup via precomputed ENU if available.
            east_arr = grid.get("_east_m")
            north_arr = grid.get("_north_m")
            if east_arr is None or north_arr is None:
                continue
            # Fast bounding-box check.
            if (
                east_m < float(east_arr.min()) - (grid["resolution_m"] or 30.0)
                or east_m > float(east_arr.max()) + (grid["resolution_m"] or 30.0)
                or north_m < float(north_arr.min()) - (grid["resolution_m"] or 30.0)
                or north_m > float(north_arr.max()) + (grid["resolution_m"] or 30.0)
            ):
                continue
            # For rotated grids, locate nearest cell by squared distance.
            d2 = (east_arr - east_m) ** 2 + (north_arr - north_m) ** 2
            idx = int(np.argmin(d2))
            r, c = divmod(idx, grid["width"])
            if bool(grid["valid"][r, c]):
                max_step = (grid["resolution_m"] or 30.0) * 1.5
                if math.sqrt(float(d2[r, c])) <= max_step:
                    return float(grid["values"][r, c])
        elif tr is not None and obs_xy is not None:
            det = tr["dx"] * tr["dy"] - tr["rx"] * tr["ry"]
            if abs(det) < 1e-12:
                continue
            wx = obs_xy[0] + east_m - tr["x0"]
            wy = obs_xy[1] + north_m - tr["y0"]
            col_f = (wx * tr["dy"] - wy * tr["rx"]) / det
            row_f = (tr["dx"] * wy - tr["ry"] * wx) / det
            c = int(math.floor(col_f))
            r = int(math.floor(row_f))
            if 0 <= r < grid["height"] and 0 <= c < grid["width"] and bool(grid["valid"][r, c]):
                return float(grid["values"][r, c])
    return None


def _minimal_azimuth_span(azimuths_deg: Sequence[float]) -> tuple[float, float]:
    """Compute minimal covering clockwise azimuth interval [az_min, az_max] handling north wrap."""
    if not azimuths_deg:
        return 0.0, 0.0
    if len(azimuths_deg) == 1:
        az = round(azimuths_deg[0] % 360.0, 3)
        return az, az
    ordered = sorted(a % 360.0 for a in azimuths_deg)
    max_gap = -1.0
    gap_idx = 0
    n = len(ordered)
    for i in range(n):
        nxt = ordered[(i + 1) % n]
        gap = (nxt - ordered[i]) % 360.0
        if gap > max_gap:
            max_gap = gap
            gap_idx = i
    az_min = ordered[(gap_idx + 1) % n]
    az_max = ordered[gap_idx]
    return round(az_min % 360.0, 3), round(az_max % 360.0, 3)


def _extract_building_layer(
    entry: Mapping[str, Any] | None,
    *,
    site_id: str,
    dem_grids: Sequence[Mapping[str, Any]],
    obs_lon_lat: tuple[float, float] | None,
    obs_xy: tuple[float, float] | None,
    obs_elev_m: float,
    min_sample_distance_m: float,
    include_curvature: bool,
    building_margin_deg: float,
    max_obstacles: int,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Extract height-bearing Overture building obstacles without inventing missing heights."""
    summary: dict[str, Any] = {
        "available": False,
        "source_key": None,
        "release": None,
        "total_footprints": 0,
        "with_height_count": 0,
        "missing_height_count": 0,
        "underground_skipped": 0,
        "outside_dem_count": 0,
        "too_close_skipped": 0,
        "invalid_geometry_count": 0,
        "obstacles_kept": 0,
        "obstacles_truncated": 0,
        "height_coverage_fraction": None,
        "notes": [],
    }
    if entry is None:
        return None, summary

    data = entry["data"]
    summary["source_key"] = entry["source_key"]
    summary["release"] = data.get("release")

    declared_site = data.get("site")
    if declared_site is not None and str(declared_site) != site_id:
        summary["notes"].append("building_site_mismatch")
        return None, summary

    buildings_fc = data.get("buildings")
    features = buildings_fc.get("features") if isinstance(buildings_fc, Mapping) else None
    if not isinstance(features, list):
        summary["notes"].append("corrupt_building_features")
        return None, summary

    received_dt = entry["received_dt"]
    expires_dt = entry["expires_dt"]
    if obs_lon_lat is None:
        summary["notes"].append("missing_observer_origin_for_buildings")
        return None, summary

    lon0, lat0 = obs_lon_lat
    m_lon, m_lat = _wgs84_meters_per_degree(lat0)

    candidates: list[dict[str, Any]] = []
    for feat in features:
        if not isinstance(feat, Mapping):
            summary["invalid_geometry_count"] += 1
            continue
        props = feat.get("properties") or {}
        if not isinstance(props, Mapping):
            props = {}
        if props.get("isUnderground") is True:
            summary["underground_skipped"] += 1
            continue
        summary["total_footprints"] += 1

        height_raw = props.get("height")
        if not isinstance(height_raw, (int, float)) or isinstance(height_raw, bool) or not math.isfinite(height_raw) or height_raw <= 0.0:
            summary["missing_height_count"] += 1
            continue
        summary["with_height_count"] += 1
        height_m = float(height_raw)

        geom = feat.get("geometry")
        if not isinstance(geom, Mapping) or geom.get("type") != "Polygon":
            summary["invalid_geometry_count"] += 1
            continue
        coords = geom.get("coordinates")
        if not isinstance(coords, list) or not coords or not isinstance(coords[0], list):
            summary["invalid_geometry_count"] += 1
            continue
        ring = coords[0]
        pts: list[tuple[float, float]] = []
        for vertex in ring:
            if (
                isinstance(vertex, (list, tuple))
                and len(vertex) >= 2
                and isinstance(vertex[0], (int, float))
                and isinstance(vertex[1], (int, float))
                and math.isfinite(vertex[0])
                and math.isfinite(vertex[1])
            ):
                pts.append(((float(vertex[0]) - lon0) * m_lon, (float(vertex[1]) - lat0) * m_lat))
        if len(pts) < 3:
            summary["invalid_geometry_count"] += 1
            continue

        dists = [math.hypot(x, y) for x, y in pts]
        min_d = min(dists)
        if min_d < min_sample_distance_m:
            summary["too_close_skipped"] += 1
            continue

        cx = sum(x for x, _ in pts) / len(pts)
        cy = sum(y for _, y in pts) / len(pts)
        ground_z = _sample_dem_elevation(
            dem_grids,
            east_m=cx,
            north_m=cy,
            obs_lon_lat=obs_lon_lat,
            obs_xy=obs_xy,
        )
        if ground_z is None:
            summary["outside_dem_count"] += 1
            continue

        curv_drop = -(min_d * min_d) / (2.0 * EARTH_RADIUS_M) if include_curvature else 0.0
        roof_z = ground_z + height_m + curv_drop
        elev_deg = math.degrees(math.atan2(roof_z - obs_elev_m, min_d))
        if elev_deg <= 0.0:
            continue

        azimuths = [(math.degrees(math.atan2(x, y)) + 360.0) % 360.0 for x, y in pts]
        az_min, az_max = _minimal_azimuth_span(azimuths)
        raw_id = str(props.get("id") or f"{round(cx, 1)}:{round(cy, 1)}:{round(height_m, 1)}")
        digest = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:12]
        candidates.append({
            "obstacle_id": f"overture-{digest}",
            "kind": "building",
            "azimuth_min_deg": az_min,
            "azimuth_max_deg": az_max,
            "elevation_deg": round(max(-90.0, min(90.0, elev_deg)), 3),
            "margin_deg": round(building_margin_deg, 3),
            "height_m": round(height_m, 2),
            "distance_m": round(min_d, 1),
            "vertical_datum": REQUIRED_VERTICAL_DATUM,
        })

    # Keep highest angular obstructions first so we stay well under _MAX_OBSTACLES.
    candidates.sort(key=lambda o: (o["elevation_deg"] + o["margin_deg"], o["elevation_deg"]), reverse=True)
    kept = candidates[:max_obstacles]
    truncated = max(0, len(candidates) - len(kept))

    total = summary["total_footprints"]
    if total > 0:
        summary["height_coverage_fraction"] = round(summary["with_height_count"] / total, 4)
    summary["obstacles_kept"] = len(kept)
    summary["obstacles_truncated"] = truncated
    if summary["missing_height_count"] > 0:
        summary["notes"].append(
            f"{summary['missing_height_count']} of {total} building footprint(s) lack height attributes; heights were not invented."
        )
    if summary["outside_dem_count"] > 0:
        summary["notes"].append(
            f"{summary['outside_dem_count']} height-bearing building(s) fell outside CGVD2013 DEM bounds and were excluded."
        )
    if truncated > 0:
        summary["notes"].append(
            f"{truncated} lower-angle building obstacle(s) omitted to keep payload bounded at {max_obstacles}."
        )

    # Mark covered only if there are no footprints OR at least some height data was usable.
    covered = (total == 0) or (summary["with_height_count"] > 0)
    summary["available"] = True

    edition = _truncate(
        f"release {data.get('release')}" if data.get("release") else None,
        96,
    )
    buildings_layer: dict[str, Any] = {
        "site_id": site_id,
        "source": _truncate(str(data.get("source") or entry["source_key"]), 160),
        "edition": edition,
        "product": "overture-buildings",
        "vertical_datum": REQUIRED_VERTICAL_DATUM,
        "evidence_kind": "retained",
        "release_utc": None,
        "received_utc": _format_utc(received_dt) if received_dt else None,
        "expires_utc": _format_utc(expires_dt) if expires_dt else None,
        "covered": covered,
        "obstacles": kept,
    }
    return buildings_layer, summary


def build_retained_site_viewing_input(
    site_id: str,
    *,
    label: str | None = None,
    cache_path: str | Path | Literal[False] | None = None,
    hrdem_entry: Mapping[str, Any] | None = None,
    mrdem_entry: Mapping[str, Any] | None = None,
    overture_entry: Mapping[str, Any] | None = None,
    hrdem_source: str = DEFAULT_HRDEM_SOURCE,
    mrdem_source: str = DEFAULT_MRDEM_SOURCE,
    overture_source: str = DEFAULT_OVERTURE_SOURCE,
    access_status: str = "unknown",
    access_disposition: str | None = None,
    access_reasons: Sequence[str] | None = None,
    track: Sequence[Mapping[str, Any]] | None = None,
    sector_width_deg: float = DEFAULT_SECTOR_WIDTH_DEG,
    observer_eye_height_m: float = DEFAULT_OBSERVER_EYE_HEIGHT_M,
    min_sample_distance_m: float = DEFAULT_MIN_SAMPLE_DISTANCE_M,
    far_field_margin_deg: float = DEFAULT_FAR_FIELD_MARGIN_DEG,
    base_margin_deg: float = DEFAULT_BASE_MARGIN_DEG,
    building_margin_deg: float = DEFAULT_BUILDING_MARGIN_DEG,
    max_obstacles: int = DEFAULT_MAX_OBSTACLES,
    include_curvature: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a single site dict accepted by `evaluate_sites_viewing_direction()`.

    Returns `(site_payload, diagnostics)`. Neither returned object contains
    private coordinates, raw DEM grids, or local filesystem paths.
    """
    if access_status not in _VALID_ACCESS_STATUSES:
        raise ValueError(f"Invalid access_status '{access_status}'.")
    if access_disposition is None:
        access_disposition = {
            "verified_open": "eligible",
            "closed": "excluded",
            "unknown": "unresolved",
        }[access_status]
    if access_disposition not in _VALID_ACCESS_DISPOSITIONS:
        raise ValueError(f"Invalid access_disposition '{access_disposition}'.")
    if sector_width_deg <= 0.0 or sector_width_deg > 90.0:
        raise ValueError("sector_width_deg must be in (0, 90].")
    if not math.isfinite(observer_eye_height_m) or observer_eye_height_m < 0.0:
        raise ValueError("observer_eye_height_m must be finite and >= 0.")
    if not math.isfinite(min_sample_distance_m) or min_sample_distance_m <= 0.0:
        raise ValueError("min_sample_distance_m must be finite and > 0.")
    if not math.isfinite(far_field_margin_deg) or not (0.0 <= far_field_margin_deg <= 90.0):
        raise ValueError("far_field_margin_deg must be finite and in [0, 90].")
    if not math.isfinite(base_margin_deg) or not (0.0 <= base_margin_deg <= 90.0):
        raise ValueError("base_margin_deg must be finite and in [0, 90].")
    if not math.isfinite(building_margin_deg) or not (0.0 <= building_margin_deg <= 90.0):
        raise ValueError("building_margin_deg must be finite and in [0, 90].")
    if type(max_obstacles) is not int or max_obstacles < 0:
        raise ValueError("max_obstacles must be a non-negative integer.")

    n_sectors_f = 360.0 / sector_width_deg
    n_sectors = int(round(n_sectors_f))
    if abs(n_sectors_f - n_sectors) > 1e-6:
        raise ValueError("sector_width_deg must evenly divide 360 degrees.")

    has_explicit_entries = (
        hrdem_entry is not None or mrdem_entry is not None or overture_entry is not None
    )
    if cache_path is False:
        resolved_cache: Path | None = None
        use_cache = False
    elif cache_path is not None:
        resolved_cache = Path(cache_path)
        use_cache = True
    elif has_explicit_entries:
        resolved_cache = None
        use_cache = False
    else:
        resolved_cache = _default_cache_path()
        use_cache = True
    diagnostics: dict[str, Any] = {
        "site_id": site_id,
        "status": "unavailable",
        "reason": None,
        "gaps": [],
        "sources_used": [],
        "excluded_layers": {},
        "vertical_datum": REQUIRED_VERTICAL_DATUM,
        "refraction_convention": "airless",
        "include_curvature": include_curvature,
        "observer_eye_height_m": observer_eye_height_m,
        "min_sample_distance_m": min_sample_distance_m,
        "max_sampled_radius_m": None,
        "far_field_margin_deg": far_field_margin_deg,
        "base_margin_deg": base_margin_deg,
        "sector_width_deg": sector_width_deg,
        "sector_count": 0,
        "covered_sector_count": 0,
        "masked_sector_count": 0,
        "horizon_min_deg": None,
        "horizon_max_deg": None,
        "horizon_peak_azimuth_deg": None,
        "dsm_max_elevation_deg": None,
        "buildings": None,
        "notes": [],
    }

    site_payload: dict[str, Any] = {
        "site_id": site_id,
        "label": label or site_id,
        "observer_datum": REQUIRED_VERTICAL_DATUM,
        "access_status": access_status,
        "access_disposition": access_disposition,
        "access_reasons": list(access_reasons or ()),
        "track": list(track or ()),
        "terrain": None,
        "buildings": None,
    }

    # Load from read-only cache only for entries not explicitly supplied.
    if hrdem_entry is None and use_cache and resolved_cache is not None:
        hrdem_entry, err = _read_cache_entry(resolved_cache, hrdem_source, site_id)
        if err:
            diagnostics["excluded_layers"][hrdem_source] = err
    if mrdem_entry is None and use_cache and resolved_cache is not None:
        mrdem_entry, err = _read_cache_entry(resolved_cache, mrdem_source, site_id)
        if err:
            diagnostics["excluded_layers"][mrdem_source] = err
    if overture_entry is None and use_cache and resolved_cache is not None:
        overture_entry, err = _read_cache_entry(resolved_cache, overture_source, site_id)
        if err:
            diagnostics["excluded_layers"][overture_source] = err

    norm_hrdem, err_h = _normalize_entry(hrdem_entry, default_source_key=hrdem_source)
    if err_h:
        diagnostics["excluded_layers"][hrdem_source] = err_h
    norm_mrdem, err_m = _normalize_entry(mrdem_entry, default_source_key=mrdem_source)
    if err_m:
        diagnostics["excluded_layers"][mrdem_source] = err_m
    norm_overture, err_o = _normalize_entry(overture_entry, default_source_key=overture_source)
    if err_o:
        diagnostics["excluded_layers"][overture_source] = err_o

    dem_grids: list[dict[str, Any]] = []
    for kind, norm_entry, src_key in (
        ("hrdem", norm_hrdem, hrdem_source),
        ("mrdem", norm_mrdem, mrdem_source),
    ):
        if norm_entry is None:
            continue
        parsed, perr = _parse_dem_grid(norm_entry, kind=kind, expected_site_id=site_id)
        if perr is not None:
            diagnostics["excluded_layers"][src_key] = perr
            diagnostics["gaps"].append(perr)
        elif parsed is not None:
            dem_grids.append(parsed)

    if not dem_grids:
        reason = "datum_mismatch" if "datum_mismatch" in diagnostics["gaps"] else "viewing_direction_unavailable"
        diagnostics["reason"] = reason
        if "missing_terrain_coverage" not in diagnostics["gaps"]:
            diagnostics["gaps"].append("missing_terrain_coverage")
        diagnostics["gaps"] = sorted(set(diagnostics["gaps"]))
        return site_payload, diagnostics

    # Observer origin is the center of the finest available DEM (HRDEM preferred over MRDEM).
    origin = min(dem_grids, key=lambda g: g["resolution_m"] or 1e9)
    r0, c0 = origin["height"] // 2, origin["width"] // 2
    if not bool(origin["valid"][r0, c0]):
        diagnostics["reason"] = "observer_cell_masked"
        diagnostics["gaps"] = sorted(set(diagnostics["gaps"] + ["observer_cell_masked", "missing_terrain_coverage"]))
        return site_payload, diagnostics

    obs_ground_m = float(origin["values"][r0, c0])
    obs_elev_m = obs_ground_m + observer_eye_height_m
    obs_lon_lat: tuple[float, float] | None = None
    if origin["cell_lon"] is not None and origin["cell_lat"] is not None:
        obs_lon_lat = (float(origin["cell_lon"][r0, c0]), float(origin["cell_lat"][r0, c0]))

    obs_xy: tuple[float, float] | None = None
    if origin["transform"] is not None:
        tr = origin["transform"]
        obs_xy = (
            tr["x0"] + (c0 + 0.5) * tr["dx"] + (r0 + 0.5) * tr["rx"],
            tr["y0"] + (c0 + 0.5) * tr["ry"] + (r0 + 0.5) * tr["dy"],
        )
    elif origin["resolution_m"] is not None:
        obs_xy = (0.0, 0.0)

    # Bin elevation angles from every valid DTM cell across all accepted CGVD2013 grids.
    sector_best_elev = [-math.inf] * n_sectors
    sector_best_dist: list[float | None] = [None] * n_sectors
    sector_best_source: list[str | None] = [None] * n_sectors
    sector_best_product: list[str | None] = [None] * n_sectors
    sector_best_verr: list[float] = [0.0] * n_sectors
    sector_valid_count = [0] * n_sectors

    max_sampled_radius_m = 0.0
    dsm_max_angle: float | None = None

    for grid in dem_grids:
        proj = _project_grid_to_enu(grid, obs_lon_lat=obs_lon_lat, obs_xy=obs_xy)
        if proj is None:
            diagnostics["excluded_layers"][grid["source_key"]] = "missing_georeferencing"
            diagnostics["gaps"].append("missing_georeferencing")
            continue
        east, north = proj
        grid["_east_m"] = east
        grid["_north_m"] = north

        dist = np.hypot(east, north)
        sample_mask = grid["valid"] & (dist >= min_sample_distance_m)
        if np.any(sample_mask):
            d_v = dist[sample_mask]
            z_v = grid["values"][sample_mask]
            e_v = east[sample_mask]
            n_v = north[sample_mask]
            max_sampled_radius_m = max(max_sampled_radius_m, float(np.max(d_v)))

            curv_drop = -(d_v * d_v) / (2.0 * EARTH_RADIUS_M) if include_curvature else 0.0
            angles_v = np.degrees(np.arctan2((z_v + curv_drop) - obs_elev_m, d_v))
            az_v = (np.degrees(np.arctan2(e_v, n_v)) + 360.0) % 360.0
            bins_v = (az_v // sector_width_deg).astype(np.int64) % n_sectors

            for s_idx in np.unique(bins_v):
                sel = bins_v == s_idx
                cnt = int(np.sum(sel))
                sector_valid_count[int(s_idx)] += cnt
                local_max_pos = int(np.argmax(angles_v[sel]))
                local_max_ang = float(angles_v[sel][local_max_pos])
                if local_max_ang > sector_best_elev[int(s_idx)]:
                    sector_best_elev[int(s_idx)] = local_max_ang
                    sector_best_dist[int(s_idx)] = float(d_v[sel][local_max_pos])
                    sector_best_source[int(s_idx)] = grid["source_key"]
                    sector_best_product[int(s_idx)] = grid["product"]
                    sector_best_verr[int(s_idx)] = grid["vertical_err_m"]

        # Optional diagnostic DSM peak (surfaceValues includes trees/buildings; NOT mixed into bare-earth DTM).
        if grid["surface_values"] is not None and grid["surface_valid"] is not None:
            smask = grid["surface_valid"] & (dist >= max(5.0, min_sample_distance_m))
            if np.any(smask):
                ds = dist[smask]
                zs = grid["surface_values"][smask]
                curv_s = -(ds * ds) / (2.0 * EARTH_RADIUS_M) if include_curvature else 0.0
                ang_s = float(np.max(np.degrees(np.arctan2((zs + curv_s) - obs_elev_m, ds))))
                dsm_max_angle = ang_s if dsm_max_angle is None else max(dsm_max_angle, ang_s)

        diagnostics["sources_used"].append(grid["source_key"])

    if not diagnostics["sources_used"]:
        diagnostics["reason"] = "missing_georeferencing"
        diagnostics["gaps"] = sorted(set(diagnostics["gaps"] + ["missing_terrain_coverage"]))
        return site_payload, diagnostics

    effective_far_margin = max(base_margin_deg, far_field_margin_deg)
    sectors: list[dict[str, Any]] = []
    covered_elevs: list[float] = []
    peak_elev = -math.inf
    peak_az: float | None = None

    for idx in range(n_sectors):
        az_min = round(idx * sector_width_deg, 4)
        az_max = round((idx + 1) * sector_width_deg, 4)
        if sector_valid_count[idx] == 0 or not math.isfinite(sector_best_elev[idx]):
            sectors.append({
                "azimuth_min_deg": az_min,
                "azimuth_max_deg": az_max,
                "elevation_deg": None,
                "margin_deg": round(effective_far_margin, 3),
                "covered": False,
                "masked": True,
                "gaps": ["masked_terrain_sector"],
            })
            continue

        elev_deg = max(-90.0, min(90.0, sector_best_elev[idx]))
        ctrl_dist = sector_best_dist[idx] or 1.0
        vert_err_deg = math.degrees(math.atan2(sector_best_verr[idx], ctrl_dist))
        margin_deg = min(90.0, round(effective_far_margin + vert_err_deg, 3))
        covered_elevs.append(elev_deg)
        if elev_deg > peak_elev:
            peak_elev = elev_deg
            peak_az = round((az_min + az_max) / 2.0, 2)

        sectors.append({
            "azimuth_min_deg": az_min,
            "azimuth_max_deg": az_max,
            "elevation_deg": round(elev_deg, 3),
            "min_elevation_deg": round(max(-90.0, elev_deg - margin_deg), 3),
            "max_elevation_deg": round(min(90.0, elev_deg + margin_deg), 3),
            "margin_deg": margin_deg,
            "covered": True,
            "masked": False,
            "distance_m": round(ctrl_dist, 1),
            "source": sector_best_source[idx],
            "product": sector_best_product[idx],
        })

    used_grids = [g for g in dem_grids if g["source_key"] in diagnostics["sources_used"]]
    # Conservative ADR 0001 timestamps across combined grids:
    # - received_utc = latest component receipt (cutoff rejects if ANY part arrived late)
    # - expires_utc  = earliest component expiry (expires as soon as ANY part expires)
    received_dts = [g["received_dt"] for g in used_grids]
    expires_dts = [g["expires_dt"] for g in used_grids]
    received_utc = _format_utc(max(received_dts)) if all(d is not None for d in received_dts) else None
    expires_utc = _format_utc(min(expires_dts)) if all(d is not None for d in expires_dts) else None

    products = [g["product"] for g in used_grids]
    source_labels = [g["source_label"] for g in used_grids]
    editions = [g["edition"] for g in used_grids if g["edition"]]
    finest_res = min((g["resolution_m"] for g in used_grids if g["resolution_m"] is not None), default=None)
    covered_count = len(covered_elevs)
    masked_count = n_sectors - covered_count

    site_payload["terrain"] = {
        "site_id": site_id,
        "source": _truncate(" + ".join(source_labels), 160),
        "edition": _truncate(" | ".join(editions), 96) if editions else None,
        "product": _truncate("+".join(products), 64),
        "resolution_m": round(finest_res, 3) if finest_res is not None else None,
        "sector_width_deg": sector_width_deg,
        "vertical_datum": REQUIRED_VERTICAL_DATUM,
        "evidence_kind": "retained",
        "release_utc": None,
        "received_utc": received_utc,
        "expires_utc": expires_utc,
        "complete": masked_count == 0,
        "sectors": sectors,
    }

    buildings_layer, b_summary = _extract_building_layer(
        norm_overture,
        site_id=site_id,
        dem_grids=used_grids,
        obs_lon_lat=obs_lon_lat,
        obs_xy=obs_xy,
        obs_elev_m=obs_elev_m,
        min_sample_distance_m=min_sample_distance_m,
        include_curvature=include_curvature,
        building_margin_deg=building_margin_deg,
        max_obstacles=max_obstacles,
    )
    site_payload["buildings"] = buildings_layer
    diagnostics["buildings"] = b_summary
    if b_summary["available"] and b_summary["source_key"]:
        diagnostics["sources_used"].append(b_summary["source_key"])

    diagnostics["status"] = "available" if masked_count == 0 else "partial"
    diagnostics["max_sampled_radius_m"] = round(max_sampled_radius_m, 1)
    diagnostics["sector_count"] = n_sectors
    diagnostics["covered_sector_count"] = covered_count
    diagnostics["masked_sector_count"] = masked_count
    diagnostics["horizon_min_deg"] = round(min(covered_elevs), 3) if covered_elevs else None
    diagnostics["horizon_max_deg"] = round(max(covered_elevs), 3) if covered_elevs else None
    diagnostics["horizon_peak_azimuth_deg"] = peak_az
    diagnostics["dsm_max_elevation_deg"] = round(dsm_max_angle, 3) if dsm_max_angle is not None else None
    diagnostics["notes"].append(
        f"Terrain horizon sampled to {round(max_sampled_radius_m, 1)} m in CGVD2013 (airless geometric, "
        f"eye height {observer_eye_height_m} m); far-field uncertainty margin {effective_far_margin} deg applied "
        "for terrain beyond the sampled radius."
    )
    if dsm_max_angle is not None:
        diagnostics["notes"].append(
            f"Retained DSM (surfaceValues) peaks at {round(dsm_max_angle, 2)} deg near the anchor; "
            "bare-earth DTM is used for the terrain layer so nearby buildings/trees are not conflated with terrain."
        )
    if b_summary["notes"]:
        diagnostics["notes"].extend(b_summary["notes"])
    if masked_count > 0:
        diagnostics["gaps"].append("masked_terrain_sector")
    diagnostics["gaps"] = sorted(set(diagnostics["gaps"]))

    return site_payload, diagnostics


def build_retained_viewing_direction_payload(
    site_ids: Sequence[str],
    *,
    decision_cutoff_utc: str,
    tracks_by_site: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    cache_path: str | Path | Literal[False] | None = None,
    access_by_site: Mapping[str, Mapping[str, Any]] | None = None,
    labels_by_site: Mapping[str, str] | None = None,
    event_id: str | None = None,
    target: str | None = None,
    event_interval: Mapping[str, str] | None = None,
    as_of_utc: str | None = None,
    min_clearance_deg: float = 0.0,
    sector_width_deg: float = DEFAULT_SECTOR_WIDTH_DEG,
    observer_eye_height_m: float = DEFAULT_OBSERVER_EYE_HEIGHT_M,
    far_field_margin_deg: float = DEFAULT_FAR_FIELD_MARGIN_DEG,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Build a complete request payload for `evaluate_sites_viewing_direction()`."""
    sites: list[dict[str, Any]] = []
    diagnostics_by_site: dict[str, dict[str, Any]] = {}

    for sid in site_ids:
        acc = (access_by_site or {}).get(sid) or {}
        site_payload, diag = build_retained_site_viewing_input(
            sid,
            label=(labels_by_site or {}).get(sid),
            cache_path=cache_path,
            access_status=str(acc.get("access_status", "unknown")),
            access_disposition=acc.get("access_disposition"),
            access_reasons=acc.get("access_reasons"),
            track=(tracks_by_site or {}).get(sid) or (),
            sector_width_deg=sector_width_deg,
            observer_eye_height_m=observer_eye_height_m,
            far_field_margin_deg=far_field_margin_deg,
        )
        sites.append(site_payload)
        diagnostics_by_site[sid] = diag

    payload: dict[str, Any] = {
        "decision_cutoff_utc": decision_cutoff_utc,
        "observer_datum": REQUIRED_VERTICAL_DATUM,
        "evidence_kind": "retained",
        "min_clearance_deg": min_clearance_deg,
        "sites": sites,
    }
    if as_of_utc is not None:
        payload["as_of_utc"] = as_of_utc
    if event_id is not None:
        payload["event_id"] = event_id
    if target is not None:
        payload["target"] = target
    if event_interval is not None:
        payload["event_interval"] = dict(event_interval)
    return payload, diagnostics_by_site


def evaluate_retained_sites_viewing_direction(
    site_ids: Sequence[str],
    *,
    decision_cutoff_utc: str,
    tracks_by_site: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    cache_path: str | Path | Literal[False] | None = None,
    access_by_site: Mapping[str, Mapping[str, Any]] | None = None,
    labels_by_site: Mapping[str, str] | None = None,
    event_id: str | None = None,
    target: str | None = None,
    event_interval: Mapping[str, str] | None = None,
    as_of_utc: str | None = None,
    min_clearance_deg: float = 0.0,
    sector_width_deg: float = DEFAULT_SECTOR_WIDTH_DEG,
    observer_eye_height_m: float = DEFAULT_OBSERVER_EYE_HEIGHT_M,
    far_field_margin_deg: float = DEFAULT_FAR_FIELD_MARGIN_DEG,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Read retained DEM/building entries read-only and evaluate viewing direction."""
    from .site_viewing_direction import evaluate_sites_viewing_direction

    payload, diagnostics_by_site = build_retained_viewing_direction_payload(
        site_ids,
        decision_cutoff_utc=decision_cutoff_utc,
        tracks_by_site=tracks_by_site,
        cache_path=cache_path,
        access_by_site=access_by_site,
        labels_by_site=labels_by_site,
        event_id=event_id,
        target=target,
        event_interval=event_interval,
        as_of_utc=as_of_utc,
        min_clearance_deg=min_clearance_deg,
        sector_width_deg=sector_width_deg,
        observer_eye_height_m=observer_eye_height_m,
        far_field_margin_deg=far_field_margin_deg,
    )
    result = evaluate_sites_viewing_direction(payload)
    return result, diagnostics_by_site
