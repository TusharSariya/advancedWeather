"""Island of Newfoundland context & ephemeris ingestor (M7.2.2 / #904).

Populates and queries the append-only local ``NLArchive`` for four $0 public
context layers spanning the Island of Newfoundland (``46.5-51.7N, -59.5..-52.5W``):

1. **Regional NASA/JPL Horizons anchor grid (``-1y -> +1y``, $0):**
   Seven public town anchors spanning west-to-east Newfoundland
   (``st-johns``, ``whitbourne``, ``terra-nova``, ``gander``, ``grand-falls``,
   ``corner-brook``, ``st-anthony``) for ``sun``, ``moon``, ``jupiter``,
   ``saturn``, ``mars``, and ``venus`` (topocentric AIRLESS hourly CSV tables).
2. **Island-wide NRCan MRDEM 30 m (``CGVD2013``) baseline terrain horizons +
   on-demand HRDEM 1 m / Overture caching:**
   Stores MRDEM 30 m tiles in ``NLArchive.put_grid_slice(...)`` (never
   pre-downloading 1 m HRDEM for the whole island) and computes 72-sector
   ``CGVD2013`` horizon profiles for any point on the Island of Newfoundland,
   automatically upgrading to cached on-demand HRDEM 1 m + Overture buildings
   when present for that site. Output plugs directly into
   ``site_viewing_direction.evaluate_sites_viewing_direction()`` and keeps
   ``access_status="unknown"`` unless the caller supplies a verified status.
3. **NRCan ``STJ`` Magnetometer (``-1y -> now``) + live NOAA SWPC OVATION:**
   Parses provisional hourly geomagnetic disturbance rows (preserving missing-
   value sentinels as ``None``, tagged private/non-redistributed per ADR 0003)
   and live OVATION snapshots (preserving ``Observation Time``,
   ``Forecast Time``, overhead + northern-sky ``52-57N`` values, native ``0``
   distinct from missing, and policy expiry ``Forecast Time + 30 min``).
4. **NASA VIIRS Black Marble (``VNP46A2``) & MODIS Snow (``MOD10C1`` v007):**
   Stores radiance/snow metadata with explicit QA, snow flags, cloud-obscured
   fractions, and retrieval age (never coercing masked pixels to ``0`` and
   never skipping missing-token guards).

Design guarantees:
- **Zero network by default:** ``sync_once(..., offline=True)`` and the CLI
  ``--offline`` / ``--dry-run`` modes perform zero outbound network calls.
  Live HTTP fetching happens only when explicitly invoked with
  ``offline=False`` (or via caller-injected fetchers in tests).
- **ADR 0001 / ADR 0002 / ADR 0003:** Separate ``run_utc``, ``release_utc``,
  ``received_utc``, ``valid_utc``, and ``expires_utc``; UTC joins;
  ``America/St_Johns`` display; causal ``decision_cutoff_utc`` filtering;
  explicit provider attribution, licence, and ``probability_claim_status``.
- **Privacy:** Summaries, diagnostics, checkpoints, and horizon outputs never
  emit forbidden raw coordinate keys or local filesystem paths.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np

from .aurora_adapter import (
    DEFAULT_CADENCE_MINUTES as OVATION_CADENCE_MINUTES,
    EMISSION_HEIGHTS_KM,
    NOAA_ATTRIBUTION,
    PROBABILITY_CLAIM_STATUS as OVATION_PROBABILITY_CLAIM_STATUS,
    PROVIDER_METRIC as OVATION_PROVIDER_METRIC,
    PROVIDER_METRIC_MEANING as OVATION_PROVIDER_METRIC_MEANING,
    compute_viewing_sectors,
    ovation_reading_from_raw,
)
from .event_geometry import ObserverSite, PUBLIC_SITES
from .event_index import EventIndexError
from .local_ephemeris import (
    HORIZONS_TARGETS,
    OVATION_EXPIRY_TTL_MINUTES,
    OVATION_NORTH_LAT_MAX,
    OVATION_NORTH_LAT_MIN,
    OVATION_NORTH_LON_HALF_WIDTH_DEG,
    parse_horizons_csv_document,
)
from .nl_archive import (
    NLArchive,
    NL_ISLAND_BBOX,
    _check_no_private_coords,
    _parse_utc,
    _parse_utc_str,
    _require_safe_id,
    resolve_archive_dir,
)
from .observing_plan import DISPLAY_TIMEZONE, _format_utc, to_st_johns_display
from .provider_cache_policy import (
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
)
from .retained_horizons import (
    DEFAULT_BASE_MARGIN_DEG,
    DEFAULT_BUILDING_MARGIN_DEG,
    DEFAULT_FAR_FIELD_MARGIN_DEG,
    DEFAULT_MAX_OBSTACLES,
    DEFAULT_MIN_SAMPLE_DISTANCE_M,
    DEFAULT_OBSERVER_EYE_HEIGHT_M,
    DEFAULT_SECTOR_WIDTH_DEG,
    REQUIRED_VERTICAL_DATUM,
    build_retained_site_viewing_input,
)


CONTEXT_INGEST_VERSION = "avalon-nl-context-ingest/v1"

# Source IDs stored in NLArchive.
HORIZONS_SOURCE = "jpl-horizons"
MRDEM_SOURCE = "nrcan-mrdem-30m"
HRDEM_SOURCE = "nrcan-hrdem-1m"
OVERTURE_SOURCE = "overture-buildings"
STJ_SOURCE = "nrcan-stj-mag"
OVATION_SOURCE = "noaa-swpc-ovation"
VIIRS_SOURCE = "nasa-viirs-vnp46a2"
MODIS_SNOW_SOURCE = "nasa-modis-mod10c1"

ALL_CONTEXT_SOURCES: tuple[str, ...] = (
    HORIZONS_SOURCE,
    MRDEM_SOURCE,
    STJ_SOURCE,
    OVATION_SOURCE,
    VIIRS_SOURCE,
    MODIS_SNOW_SOURCE,
)

# Public provider endpoints (documented 2026-12-24 UTC in M7.1.2 audit).
HORIZONS_API_URL = "https://ssd.jpl.nasa.gov/api/horizons.api"
MRDEM_STAC_ITEMS_URL = "https://datacube.services.geo.ca/stac/api/collections/mrdem-30/items"
SWPC_OVATION_URL = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"
EARTHDATA_TOKEN_ENV = "EARTHDATA_TOKEN"
USER_AGENT = "advancedWeather-nl-context-ingest/1.0 (local archive CLI)"
_HTTP_TIMEOUT_S = 30

# Licences & attributions (ADR 0003).
HORIZONS_ATTRIBUTION = "NASA/JPL Horizons"
HORIZONS_LICENCE = "Public NASA/JPL service (U.S. Gov public domain; cite JPL Horizons)"

MRDEM_ATTRIBUTION = "NRCan / CanElevation Series (MRDEM 30 m)"
MRDEM_LICENCE = "Open Government Licence - Canada"
HRDEM_ATTRIBUTION = "NRCan / CanElevation Series (HRDEM 1 m)"
HRDEM_LICENCE = "Open Government Licence - Canada"
OVERTURE_ATTRIBUTION = "Overture Maps Foundation (buildings)"
OVERTURE_LICENCE = "CDLA-Permissive-2.0 / ODbL (layer-dependent)"

STJ_ATTRIBUTION = "NRCan Canadian Magnetic Observatory System (STJ)"
STJ_LICENCE = (
    "private-local-non-redistributed "
    "(NRCan 2019-03-01 magnetic data guide; OGL-CA portal metadata)"
)
PRIVATE_NO_REDIST_RIGHTS_TAG = "owner-personal-experiment-private-no-redistribution"

OVATION_LICENCE = "U.S. Gov public domain (credit NOAA/SWPC, no implied endorsement)"

VIIRS_ATTRIBUTION = "NASA EOSDIS / LAADS DAAC (Black Marble VNP46A2)"
VIIRS_LICENCE = "CC0 1.0 / U.S. Gov public domain (include dataset citation & access date)"
VIIRS_DEFAULT_VERSION = "002"
VIIRS_RADIANCE_UNITS = "nW cm^-2 sr^-1"

MODIS_ATTRIBUTION = "NASA NSIDC DAAC (MODIS/Terra Snow Cover MOD10C1 v007)"
MODIS_LICENCE = "CC0 1.0 / U.S. Gov public domain (include NSIDC citation & access date)"
MODIS_DEFAULT_VERSION = "007"
MODIS_DEPRECATED_V061_END_UTC = "2026-12-01T00:00:00Z"

# Policy TTLs for static/context layers.
STATIC_TERRAIN_TTL_DAYS = 365
STATIC_OVERTURE_TTL_DAYS = 180
DEFAULT_HORIZONS_HALF_SPAN_DAYS = 365
DEFAULT_MRDEM_RESOLUTION_M = 30.0
DEFAULT_HRDEM_RESOLUTION_M = 1.0
DEFAULT_MAX_HORIZON_RADIUS_M = 3000.0
_MAX_MRDEM_WINDOW_HALF_CELLS = 150

# Missing-value sentinels commonly used by NRCan / IAGA-2002 hourly magnetometer files.
STJ_MISSING_SENTINELS: frozenset[float] = frozenset({
    99999.0,
    99999.9,
    99999.99,
    88888.0,
    88888.8,
    88888.88,
    9999.9,
    999.9,
    -9999.0,
    -999.0,
})
_STJ_SENTINEL_TEXT: frozenset[str] = frozenset({
    "",
    "n/a",
    "na",
    "n.a.",
    "nan",
    "null",
    "none",
    "missing",
    "---",
    "*",
})

# Public regional anchor grid spanning west-to-east Island of Newfoundland.
# Reuses existing PUBLIC_SITES coordinates for st-johns and whitbourne.
NL_ANCHORS: dict[str, ObserverSite] = {
    "st-johns": PUBLIC_SITES["st-johns"],
    "whitbourne": PUBLIC_SITES["whitbourne"],
    "terra-nova": ObserverSite("terra-nova", 48.55, -53.97, 30.0, "WGS84 ellipsoid"),
    "gander": ObserverSite("gander", 48.95, -54.57, 151.0, "WGS84 ellipsoid"),
    "grand-falls": ObserverSite("grand-falls", 48.93, -55.66, 65.0, "WGS84 ellipsoid"),
    "corner-brook": ObserverSite("corner-brook", 48.95, -57.95, 25.0, "WGS84 ellipsoid"),
    "st-anthony": ObserverSite("st-anthony", 51.37, -55.59, 30.0, "WGS84 ellipsoid"),
}

NL_ANCHOR_REGIONS: dict[str, str] = {
    "st-johns": "Avalon Peninsula (east)",
    "whitbourne": "Avalon Isthmus",
    "terra-nova": "Eastern-Central / Terra Nova",
    "gander": "Central-East / Gander",
    "grand-falls": "Central / Grand Falls-Windsor",
    "corner-brook": "West Coast / Corner Brook",
    "st-anthony": "Great Northern Peninsula",
}

_EARTH_RADIUS_KM = 6371.0088
_VALID_ACCESS_STATUSES = ("verified_open", "closed", "unknown")
_VALID_SNOW_FLAGS = ("snow_free", "snow", "unknown")
_SAFE_REVISION_CHARS = re.compile(r"[^A-Za-z0-9._:/-]+")


class ContextIngestError(ValueError):
    """Structured error raised on invalid context data, datum mismatch, or missing inputs."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _safe_revision(raw: str, fallback: str = "r001") -> str:
    cleaned = _SAFE_REVISION_CHARS.sub("-", raw.strip()).strip("-")
    if not cleaned:
        return fallback
    return cleaned[:96]


def _signed_angle_diff(target_deg: float, ref_deg: float) -> float:
    return ((target_deg - ref_deg + 180.0) % 360.0) - 180.0


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * _EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def _validate_query_lat_lon(lat: float, lon: float) -> tuple[float, float]:
    if type(lat) is bool or not isinstance(lat, (int, float)) or not math.isfinite(lat):
        raise ContextIngestError("invalid_coordinate", "'lat' must be a finite number.")
    if type(lon) is bool or not isinstance(lon, (int, float)) or not math.isfinite(lon):
        raise ContextIngestError("invalid_coordinate", "'lon' must be a finite number.")
    lat_f = float(lat)
    lon_f = float(lon)
    if not (-90.0 <= lat_f <= 90.0):
        raise ContextIngestError("invalid_coordinate", "'lat' must be in [-90, 90].")
    if not (-180.0 <= lon_f <= 180.0):
        raise ContextIngestError("invalid_coordinate", "'lon' must be in [-180, 180].")
    return lat_f, lon_f


def _in_nl_island_bbox(lat: float, lon: float) -> bool:
    return (
        NL_ISLAND_BBOX["lat_min"] <= lat <= NL_ISLAND_BBOX["lat_max"]
        and NL_ISLAND_BBOX["lon_min"] <= lon <= NL_ISLAND_BBOX["lon_max"]
    )


def _fetch_http_bytes(url: str, *, headers: Mapping[str, str] | None = None) -> bytes:
    """Manual/live-only HTTP fetch (never called in offline mode or tests)."""
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = Request(url, headers=req_headers)
    with urlopen(req, timeout=_HTTP_TIMEOUT_S) as resp:  # noqa: S310
        return resp.read()


def _parse_iso_dt(value: Any, label: str) -> datetime:
    return _parse_utc(value, label)


def _iso_utc(dt: datetime) -> str:
    return _format_utc(dt.astimezone(timezone.utc))


def _wgs84_m_per_deg(lat_deg: float) -> tuple[float, float]:
    phi = math.radians(lat_deg)
    m_lat = 111_132.92 - 559.82 * math.cos(2.0 * phi) + 1.175 * math.cos(4.0 * phi)
    m_lon = 111_412.84 * math.cos(phi) - 93.5 * math.cos(3.0 * phi)
    return m_lon, m_lat


# ---------------------------------------------------------------------------
# 1. Regional Newfoundland NASA/JPL Horizons anchor grid (-1y -> +1y, $0)
# ---------------------------------------------------------------------------

def nearest_nl_anchor(
    lat: float,
    lon: float,
    *,
    anchors: Mapping[str, ObserverSite] = NL_ANCHORS,
) -> dict[str, Any]:
    """Return the nearest public NL Horizons anchor (privacy-safe; omits caller coords)."""
    lat_f, lon_f = _validate_query_lat_lon(lat, lon)
    if not anchors:
        raise ContextIngestError("no_anchors", "Anchor table must not be empty.")
    best_id: str | None = None
    best_dist = math.inf
    for anchor_id in sorted(anchors.keys()):
        site = anchors[anchor_id]
        dist = _haversine_km(lat_f, lon_f, site.latitude_deg, site.longitude_deg)
        if dist < best_dist:
            best_dist = dist
            best_id = anchor_id
    assert best_id is not None
    site = anchors[best_id]
    result = {
        "anchor_id": best_id,
        "region": NL_ANCHOR_REGIONS.get(best_id, best_id),
        "distance_km": round(best_dist, 2),
        "within_nl_island_bbox": _in_nl_island_bbox(lat_f, lon_f),
        "height_m": site.height_m,
        "height_datum": site.height_datum,
    }
    _check_no_private_coords(result, "nearest_nl_anchor.")
    return result


def build_nl_horizons_url(
    target_id: str,
    anchor_id: str,
    start_dt: datetime,
    stop_dt: datetime,
    *,
    step_size: str = "60m",
    anchors: Mapping[str, ObserverSite] = NL_ANCHORS,
) -> str:
    """Build the free ($0) NASA/JPL Horizons API GET URL for an NL public anchor."""
    if target_id not in HORIZONS_TARGETS:
        raise ContextIngestError("unknown_target", f"Unsupported Horizons target '{target_id}'.")
    if anchor_id not in anchors:
        raise ContextIngestError("unknown_anchor", f"Unknown NL anchor '{anchor_id}'.")
    if stop_dt <= start_dt:
        raise ContextIngestError("invalid_window", "Horizons stop_dt must be later than start_dt.")
    naif_id, _label = HORIZONS_TARGETS[target_id]
    site = anchors[anchor_id]
    lon_e = site.longitude_deg % 360.0
    alt_km = site.height_m / 1000.0
    params = {
        "format": "json",
        "COMMAND": f"'{naif_id}'",
        "OBJ_DATA": "'NO'",
        "MAKE_EPHEM": "'YES'",
        "EPHEM_TYPE": "'OBSERVER'",
        "CENTER": "'coord@399'",
        "COORD_TYPE": "'GEODETIC'",
        "SITE_COORD": f"'{lon_e:.4f},{site.latitude_deg:.4f},{alt_km:.3f}'",
        "START_TIME": f"'{start_dt.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M')}'",
        "STOP_TIME": f"'{stop_dt.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M')}'",
        "STEP_SIZE": f"'{step_size}'",
        "QUANTITIES": "'1,4,9,10,20,23,24'",
        "CSV_FORMAT": "'YES'",
        "REF_SYSTEM": "'ICRF'",
        "ANG_FORMAT": "'DEG'",
        "APPARENT": "'AIRLESS'",
    }
    return f"{HORIZONS_API_URL}?{urlencode(params)}"


def ingest_horizons_table(
    archive: NLArchive,
    document: Mapping[str, Any],
    *,
    anchor_id: str,
    target_id: str,
    received_utc: str,
    raw_bytes: bytes | None = None,
    revision: str | None = None,
    evidence_kind: str = "provider",
    anchors: Mapping[str, ObserverSite] = NL_ANCHORS,
) -> dict[str, Any]:
    """Parse and append a NASA/JPL Horizons hourly table to ``NLArchive`` (``latest_valid``)."""
    if anchor_id not in anchors:
        raise ContextIngestError("unknown_anchor", f"Unknown NL anchor '{anchor_id}'.")
    if target_id not in HORIZONS_TARGETS:
        raise ContextIngestError("unknown_target", f"Unsupported Horizons target '{target_id}'.")
    norm_received = _parse_utc_str(received_utc, "received_utc")
    try:
        table = parse_horizons_csv_document(
            document,
            site_id=anchor_id,
            target_id=target_id,
            received_utc=norm_received,
            raw_bytes=raw_bytes,
            registered_sites=anchors,
        )
    except EventIndexError as exc:
        raise ContextIngestError(exc.code, exc.message) from exc

    rows_payload: list[dict[str, Any]] = []
    for dt in sorted(table.rows.keys()):
        r = table.rows[dt]
        rows_payload.append({
            "valid_utc": r.valid_utc,
            "azimuth_deg": round(r.azimuth_deg, 5),
            "altitude_deg": round(r.altitude_deg, 5),
            "apparent_mag": round(r.apparent_mag, 4) if r.apparent_mag is not None else None,
            "illumination_pct": round(r.illumination_pct, 4) if r.illumination_pct is not None else None,
        })

    # Determine tier honestly: tables ending before receipt are historical_archive.
    rec_dt = _parse_iso_dt(norm_received, "received_utc")
    end_dt = _parse_iso_dt(table.valid_end_utc, "valid_end_utc")
    tier = "historical_archive" if end_dt < rec_dt else "live"

    rev_str = _safe_revision(
        revision or f"{table.source_version}-{table.model}-{table.valid_start_utc[:10]}-{table.valid_end_utc[:10]}"
    )
    payload = {
        "schema_version": CONTEXT_INGEST_VERSION,
        "anchor_id": anchor_id,
        "target_id": target_id,
        "naif_id": HORIZONS_TARGETS[target_id][0],
        "convention": "true-north-clockwise;topocentric;AIRLESS",
        "cadence_seconds": table.cadence_seconds,
        "model": table.model,
        "source_version": table.source_version,
        "earth_orientation": table.earth_orientation,
        "provider_release_utc": None,
        "release_utc_note": "NASA/JPL Horizons omits release_utc; catalog release_utc mirrors received_utc.",
        "valid_start_utc": table.valid_start_utc,
        "valid_end_utc": table.valid_end_utc,
        "row_count": len(rows_payload),
        "missing_rows": list(table.missing_rows),
        "source_sha256": table.content_sha256,
        "rows": rows_payload,
        "probability_claim_status": "none",
    }
    _check_no_private_coords(payload, "horizons_payload.")

    res = archive.put_json_record(
        source=HORIZONS_SOURCE,
        record_type="ephemeris_hourly",
        entity_id=f"{anchor_id}:{target_id}",
        payload=payload,
        run_utc=norm_received,
        release_utc=norm_received,
        received_utc=norm_received,
        valid_utc=table.valid_start_utc,
        expires_utc=table.expires_utc,
        revision=rev_str,
        snapshot_role="latest_valid",
        evidence_kind=evidence_kind,
        tier=tier,
        provider_attribution=HORIZONS_ATTRIBUTION,
        licence=HORIZONS_LICENCE,
        units="deg",
    )
    return {
        "anchor_id": anchor_id,
        "target_id": target_id,
        "valid_start_utc": table.valid_start_utc,
        "valid_end_utc": table.valid_end_utc,
        "row_count": len(rows_payload),
        "missing_row_count": len(table.missing_rows),
        "tier": tier,
        "revision": rev_str,
        **res,
    }


def load_anchor_ephemeris(
    archive: NLArchive,
    anchor_id: str,
    target: str,
    start_utc: str,
    end_utc: str,
    *,
    decision_cutoff_utc: str | None = None,
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Load hourly ephemeris rows for ``(anchor_id, target)`` over ``[start_utc, end_utc]``.

    Merges across archived chunks without interpolating across missing rows.
    When ``decision_cutoff_utc`` is provided, records received or released after
    the cutoff are strictly excluded per ADR 0001.
    """
    if anchor_id not in NL_ANCHORS:
        raise ContextIngestError("unknown_anchor", f"Unknown NL anchor '{anchor_id}'.")
    if target not in HORIZONS_TARGETS:
        raise ContextIngestError("unknown_target", f"Unsupported Horizons target '{target}'.")
    start_dt = _parse_iso_dt(start_utc, "start_utc")
    end_dt = _parse_iso_dt(end_utc, "end_utc")
    if end_dt < start_dt:
        raise ContextIngestError("invalid_window", "'end_utc' must be >= 'start_utc'.")
    cutoff_s = _parse_utc_str(decision_cutoff_utc, "decision_cutoff_utc") if decision_cutoff_utc else None

    # Chunks are keyed by chunk valid_start_utc, so query broadly then filter exact rows.
    records = archive.query_json_as_of(
        HORIZONS_SOURCE,
        "ephemeris_hourly",
        f"{anchor_id}:{target}",
        "1970-01-01T00:00:00Z",
        _iso_utc(end_dt),
        decision_cutoff_utc=cutoff_s or _iso_utc(archive._current_utc_dt(now_utc)),
        snapshot_role="latest_valid",
        mode="any",
        now_utc=now_utc,
        include_data=True,
        latest_per_valid=False,
    )

    merged_rows: dict[str, tuple[tuple[str, str], dict[str, Any]]] = {}
    missing_set: set[str] = set()
    models: set[str] = set()
    cadences: set[int] = set()
    revisions: list[str] = []

    for rec in records:
        data = rec.data
        if not isinstance(data, Mapping):
            continue
        models.add(str(data.get("model") or "unknown"))
        if isinstance(data.get("cadence_seconds"), int):
            cadences.add(data["cadence_seconds"])
        revisions.append(rec.revision)
        sort_key = (rec.received_utc, rec.revision)
        for m_ts in data.get("missing_rows") or ():
            try:
                m_dt = _parse_iso_dt(m_ts, "missing_row")
            except Exception:
                continue
            if start_dt <= m_dt <= end_dt:
                missing_set.add(_iso_utc(m_dt))
        for row in data.get("rows") or ():
            if not isinstance(row, Mapping) or "valid_utc" not in row:
                continue
            r_dt = _parse_iso_dt(row["valid_utc"], "row.valid_utc")
            if start_dt <= r_dt <= end_dt:
                ts = _iso_utc(r_dt)
                prev = merged_rows.get(ts)
                if prev is None or sort_key >= prev[0]:
                    merged_rows[ts] = (sort_key, dict(row))

    rows_out = [merged_rows[ts][1] for ts in sorted(merged_rows.keys())]
    # Drop timestamps from missing_set if a newer valid revision supplied them.
    missing_out = sorted(ts for ts in missing_set if ts not in merged_rows)

    result = {
        "schema_version": CONTEXT_INGEST_VERSION,
        "source": HORIZONS_SOURCE,
        "anchor_id": anchor_id,
        "target_id": target,
        "start_utc": _iso_utc(start_dt),
        "end_utc": _iso_utc(end_dt),
        "decision_cutoff_utc": cutoff_s,
        "status": "available" if rows_out else "unavailable",
        "row_count": len(rows_out),
        "missing_rows": missing_out,
        "cadence_seconds": max(cadences) if cadences else None,
        "models": sorted(models),
        "revisions": sorted(set(revisions)),
        "convention": "true-north-clockwise;topocentric;AIRLESS",
        "interpolation_across_gaps": False,
        "provider_attribution": HORIZONS_ATTRIBUTION,
        "licence": HORIZONS_LICENCE,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": "none",
        "rows": rows_out,
    }
    _check_no_private_coords(result, "anchor_ephemeris.")
    return result


# ---------------------------------------------------------------------------
# 2. Island-wide NRCan MRDEM 30 m (CGVD2013) + on-demand HRDEM 1 m / Overture
# ---------------------------------------------------------------------------

def _axis_edges(centers: np.ndarray) -> np.ndarray:
    """Compute cell edge coordinates (length N+1) from 1D cell centers (length N)."""
    if centers.size == 1:
        step = 0.0003
        return np.array([centers[0] - step * 0.5, centers[0] + step * 0.5], dtype=np.float64)
    edges = np.empty(centers.size + 1, dtype=np.float64)
    edges[1:-1] = 0.5 * (centers[:-1] + centers[1:])
    edges[0] = centers[0] - 0.5 * (centers[1] - centers[0])
    edges[-1] = centers[-1] + 0.5 * (centers[-1] - centers[-2])
    return edges


def _validate_cgvd2013_datum(datum: Any, label: str = "vertical_datum") -> str:
    if datum != REQUIRED_VERTICAL_DATUM:
        raise ContextIngestError(
            "datum_mismatch",
            f"{label} must be '{REQUIRED_VERTICAL_DATUM}'; got {datum!r}.",
        )
    return REQUIRED_VERTICAL_DATUM


def _validate_dem_grid_meta(grid_meta: Mapping[str, Any], shape: tuple[int, int]) -> dict[str, Any]:
    if not isinstance(grid_meta, Mapping):
        raise ContextIngestError("invalid_grid_meta", "'grid_meta' must be a dict.")
    h, w = shape
    if "lat_axis" not in grid_meta or "lon_axis" not in grid_meta:
        raise ContextIngestError(
            "missing_grid_axes",
            "DEM tile grid_meta requires 1D 'lat_axis' and 'lon_axis' arrays.",
        )
    lat_axis = np.asarray(grid_meta["lat_axis"], dtype=np.float64)
    lon_axis = np.asarray(grid_meta["lon_axis"], dtype=np.float64)
    if lat_axis.ndim != 1 or lon_axis.ndim != 1:
        raise ContextIngestError("invalid_grid_meta", "'lat_axis' and 'lon_axis' must be 1D arrays.")
    if lat_axis.size != h or lon_axis.size != w:
        raise ContextIngestError(
            "invalid_grid_meta",
            f"Axis sizes ({lat_axis.size}, {lon_axis.size}) do not match DEM shape ({h}, {w}).",
        )
    if not (np.all(np.isfinite(lat_axis)) and np.all(np.isfinite(lon_axis))):
        raise ContextIngestError("invalid_grid_meta", "'lat_axis' and 'lon_axis' must be finite.")
    out = dict(grid_meta)
    out["lat_axis"] = lat_axis.tolist()
    out["lon_axis"] = lon_axis.tolist()
    out.setdefault("crs", "EPSG:4326")
    return out


def ingest_mrdem_tile(
    archive: NLArchive,
    *,
    tile_id: str,
    dtm_array: np.ndarray,
    grid_meta: Mapping[str, Any],
    received_utc: str,
    vertical_datum: str = REQUIRED_VERTICAL_DATUM,
    resolution_m: float = DEFAULT_MRDEM_RESOLUTION_M,
    edition: str = "1.2",
    revision: str | None = None,
    expires_utc: str | None = None,
    evidence_kind: str = "provider",
    nodata: float | None = None,
) -> dict[str, Any]:
    """Store an NRCan MRDEM 30 m (``CGVD2013``) island tile in ``NLArchive``."""
    _validate_cgvd2013_datum(vertical_datum, "mrdem.vertical_datum")
    tile_clean = _require_safe_id(tile_id, "tile_id")
    arr = np.asarray(dtm_array, dtype=np.float32)
    if arr.ndim != 2 or arr.size == 0:
        raise ContextIngestError("invalid_shape", "MRDEM DTM array must be a non-empty 2D grid.")
    if nodata is not None and math.isfinite(nodata):
        arr = arr.copy()
        arr[arr == np.float32(nodata)] = np.nan
    gmeta = _validate_dem_grid_meta(grid_meta, (int(arr.shape[0]), int(arr.shape[1])))
    if not math.isfinite(resolution_m) or resolution_m <= 0:
        raise ContextIngestError("invalid_resolution", "'resolution_m' must be positive and finite.")
    norm_received = _parse_utc_str(received_utc, "received_utc")
    rec_dt = _parse_iso_dt(norm_received, "received_utc")
    exp_s = _parse_utc_str(expires_utc, "expires_utc") if expires_utc else _iso_utc(
        rec_dt + timedelta(days=STATIC_TERRAIN_TTL_DAYS)
    )
    rev_s = _safe_revision(revision or f"mrdem-{edition}-{tile_clean}")

    extra_meta = {
        "product": "MRDEM",
        "vertical_datum": REQUIRED_VERTICAL_DATUM,
        "resolution_m": float(resolution_m),
        "edition": str(edition),
        "tile_id": tile_clean,
        "provider_release_utc": None,
        "near_field_note": "30 m MRDEM captures regional terrain; cannot verify nearby trees/buildings.",
    }
    res = archive.put_grid_slice(
        source=MRDEM_SOURCE,
        field=f"dtm_{tile_clean}",
        array=arr,
        run_utc=norm_received,
        release_utc=norm_received,
        received_utc=norm_received,
        valid_utc=norm_received,
        expires_utc=exp_s,
        revision=rev_s,
        snapshot_role="latest_valid",
        evidence_kind=evidence_kind,
        tier="historical_archive",
        grid_id=tile_clean,
        units="m",
        provider_attribution=MRDEM_ATTRIBUTION,
        licence=MRDEM_LICENCE,
        grid_meta=gmeta,
        extra_meta=extra_meta,
        dtype="float32",
    )
    return {
        "source": MRDEM_SOURCE,
        "tile_id": tile_clean,
        "vertical_datum": REQUIRED_VERTICAL_DATUM,
        "resolution_m": float(resolution_m),
        "shape": [int(arr.shape[0]), int(arr.shape[1])],
        "edition": str(edition),
        "revision": rev_s,
        **res,
    }


def cache_on_demand_hrdem_site(
    archive: NLArchive,
    *,
    site_id: str,
    dtm_array: np.ndarray,
    grid_meta: Mapping[str, Any],
    received_utc: str,
    vertical_datum: str = REQUIRED_VERTICAL_DATUM,
    surface_array: np.ndarray | None = None,
    resolution_m: float = DEFAULT_HRDEM_RESOLUTION_M,
    edition: str = "hrdem-on-demand",
    revision: str | None = None,
    expires_utc: str | None = None,
    evidence_kind: str = "provider",
    nodata: float | None = None,
) -> dict[str, Any]:
    """Cache an on-demand per-site NRCan HRDEM 1 m (``CGVD2013``) cutout in ``NLArchive``.

    Strictly scoped to a single ``site_id`` (never pre-downloads 1 m HRDEM for
    the whole Island of Newfoundland). Optional DSM (``surface_array``) is
    stored separately so bare-earth DTM is never conflated with trees/buildings.
    """
    _validate_cgvd2013_datum(vertical_datum, "hrdem.vertical_datum")
    sid = _require_safe_id(site_id, "site_id")
    arr = np.asarray(dtm_array, dtype=np.float32)
    if arr.ndim != 2 or arr.size == 0:
        raise ContextIngestError("invalid_shape", "HRDEM DTM array must be a non-empty 2D grid.")
    if nodata is not None and math.isfinite(nodata):
        arr = arr.copy()
        arr[arr == np.float32(nodata)] = np.nan
    gmeta = _validate_dem_grid_meta(grid_meta, (int(arr.shape[0]), int(arr.shape[1])))
    if not math.isfinite(resolution_m) or resolution_m <= 0:
        raise ContextIngestError("invalid_resolution", "'resolution_m' must be positive and finite.")
    norm_received = _parse_utc_str(received_utc, "received_utc")
    rec_dt = _parse_iso_dt(norm_received, "received_utc")
    exp_s = _parse_utc_str(expires_utc, "expires_utc") if expires_utc else _iso_utc(
        rec_dt + timedelta(days=STATIC_TERRAIN_TTL_DAYS)
    )
    rev_s = _safe_revision(revision or f"hrdem-{edition}-{sid}")

    extra_meta = {
        "product": "HRDEM",
        "vertical_datum": REQUIRED_VERTICAL_DATUM,
        "resolution_m": float(resolution_m),
        "edition": str(edition),
        "site_id": sid,
        "on_demand_only": True,
    }
    dtm_res = archive.put_grid_slice(
        source=HRDEM_SOURCE,
        field=f"dtm_{sid}",
        array=arr,
        run_utc=norm_received,
        release_utc=norm_received,
        received_utc=norm_received,
        valid_utc=norm_received,
        expires_utc=exp_s,
        revision=rev_s,
        snapshot_role="latest_valid",
        evidence_kind=evidence_kind,
        tier="historical_archive",
        grid_id=sid,
        units="m",
        provider_attribution=HRDEM_ATTRIBUTION,
        licence=HRDEM_LICENCE,
        grid_meta=gmeta,
        extra_meta=extra_meta,
        dtype="float32",
    )

    dsm_res = None
    if surface_array is not None:
        s_arr = np.asarray(surface_array, dtype=np.float32)
        if s_arr.shape != arr.shape:
            raise ContextIngestError(
                "invalid_shape",
                f"HRDEM DSM shape {s_arr.shape} must match DTM shape {arr.shape}.",
            )
        if nodata is not None and math.isfinite(nodata):
            s_arr = s_arr.copy()
            s_arr[s_arr == np.float32(nodata)] = np.nan
        dsm_res = archive.put_grid_slice(
            source=HRDEM_SOURCE,
            field=f"dsm_{sid}",
            array=s_arr,
            run_utc=norm_received,
            release_utc=norm_received,
            received_utc=norm_received,
            valid_utc=norm_received,
            expires_utc=exp_s,
            revision=rev_s,
            snapshot_role="latest_valid",
            evidence_kind=evidence_kind,
            tier="historical_archive",
            grid_id=sid,
            units="m",
            provider_attribution=HRDEM_ATTRIBUTION,
            licence=HRDEM_LICENCE,
            grid_meta=gmeta,
            extra_meta={**extra_meta, "layer_kind": "dsm_surface"},
            dtype="float32",
        )

    return {
        "source": HRDEM_SOURCE,
        "site_id": sid,
        "vertical_datum": REQUIRED_VERTICAL_DATUM,
        "resolution_m": float(resolution_m),
        "shape": [int(arr.shape[0]), int(arr.shape[1])],
        "edition": str(edition),
        "revision": rev_s,
        "dsm_cached": dsm_res is not None,
        **dtm_res,
    }


def cache_on_demand_overture_site(
    archive: NLArchive,
    *,
    site_id: str,
    buildings_geojson: Mapping[str, Any],
    release: str,
    received_utc: str,
    revision: str | None = None,
    expires_utc: str | None = None,
    evidence_kind: str = "provider",
) -> dict[str, Any]:
    """Cache on-demand per-site Overture building footprints in ``NLArchive``.

    Preserves missing heights as missing (never invents heights).
    """
    sid = _require_safe_id(site_id, "site_id")
    if not isinstance(buildings_geojson, Mapping) or not isinstance(buildings_geojson.get("features"), list):
        raise ContextIngestError(
            "invalid_buildings",
            "'buildings_geojson' must be a GeoJSON FeatureCollection with a 'features' list.",
        )
    norm_received = _parse_utc_str(received_utc, "received_utc")
    rec_dt = _parse_iso_dt(norm_received, "received_utc")
    exp_s = _parse_utc_str(expires_utc, "expires_utc") if expires_utc else _iso_utc(
        rec_dt + timedelta(days=STATIC_OVERTURE_TTL_DAYS)
    )
    rev_s = _safe_revision(revision or f"overture-{release}-{sid}")
    payload = {
        "site": sid,
        "source": OVERTURE_ATTRIBUTION,
        "release": str(release),
        "buildings": dict(buildings_geojson),
    }
    res = archive.put_json_record(
        source=OVERTURE_SOURCE,
        record_type="buildings_site",
        entity_id=sid,
        payload=payload,
        run_utc=norm_received,
        release_utc=norm_received,
        received_utc=norm_received,
        valid_utc=norm_received,
        expires_utc=exp_s,
        revision=rev_s,
        snapshot_role="latest_valid",
        evidence_kind=evidence_kind,
        tier="historical_archive",
        provider_attribution=OVERTURE_ATTRIBUTION,
        licence=OVERTURE_LICENCE,
    )
    return {
        "source": OVERTURE_SOURCE,
        "site_id": sid,
        "release": str(release),
        "feature_count": len(buildings_geojson["features"]),
        "revision": rev_s,
        **res,
    }


def _load_latest_grid_slices_for_source(
    archive: NLArchive,
    source: str,
    *,
    field: str | None = None,
    decision_cutoff_utc: str | None = None,
    now_utc: str | None = None,
) -> list[tuple[Any, dict[str, Any]]]:
    """Read and integrity-verify latest grid slices for ``source`` (read-only safe)."""
    cutoff_dt = _parse_iso_dt(decision_cutoff_utc, "decision_cutoff_utc") if decision_cutoff_utc else None
    now_dt = archive._current_utc_dt(now_utc)
    with archive._read_conn() as db:
        if field is not None:
            raw_rows = db.execute(
                """
                SELECT
                    slice_id, source, field, run_utc, release_utc, received_utc, valid_utc,
                    expires_utc, revision, snapshot_role, evidence_kind, tier, superseded,
                    is_latest_for_valid, grid_id, shape_json, member_count, member_ids_json,
                    stored_dtype, logical_dtype, scale, offset, nodata_value, units,
                    provider_attribution, licence, grid_meta_json, extra_meta_json, codec,
                    blob_relpath, blob_sha256, blob_bytes, raw_bytes, raw_sha256, record_sha256
                FROM grid_slices
                WHERE source = ? AND field = ?
                """,
                (source, field),
            ).fetchall()
        else:
            raw_rows = db.execute(
                """
                SELECT
                    slice_id, source, field, run_utc, release_utc, received_utc, valid_utc,
                    expires_utc, revision, snapshot_role, evidence_kind, tier, superseded,
                    is_latest_for_valid, grid_id, shape_json, member_count, member_ids_json,
                    stored_dtype, logical_dtype, scale, offset, nodata_value, units,
                    provider_attribution, licence, grid_meta_json, extra_meta_json, codec,
                    blob_relpath, blob_sha256, blob_bytes, raw_bytes, raw_sha256, record_sha256
                FROM grid_slices
                WHERE source = ?
                """,
                (source,),
            ).fetchall()

    # Keep newest eligible version per field (respecting ADR 0001 decision cutoff).
    best_by_field: dict[str, tuple[Any, ...]] = {}
    for row in raw_rows:
        if row[9] not in ("latest_valid", "both"):
            continue
        if cutoff_dt is not None:
            if _parse_iso_dt(row[5], "received_utc") > cutoff_dt:
                continue
            if _parse_iso_dt(row[4], "release_utc") > cutoff_dt:
                continue
        fld = row[2]
        key = (_parse_iso_dt(row[3], "run_utc"), row[8], _parse_iso_dt(row[5], "received_utc"), int(row[0]))
        prev = best_by_field.get(fld)
        if prev is None or key > (
            _parse_iso_dt(prev[3], "run_utc"),
            prev[8],
            _parse_iso_dt(prev[5], "received_utc"),
            int(prev[0]),
        ):
            best_by_field[fld] = row

    out: list[tuple[Any, dict[str, Any]]] = []
    for fld in sorted(best_by_field.keys()):
        out.append(archive._row_to_grid_record(best_by_field[fld], now_dt=now_dt, include_array=True))
    return out


def _build_dem_entry_from_slice(
    rec: Any,
    grid_meta: Mapping[str, Any],
    *,
    site_id: str,
    target_lat: float | None = None,
    target_lon: float | None = None,
    max_radius_m: float | None = None,
    surface_rec: Any | None = None,
    source_key: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Convert an ``NLArchive`` DEM grid slice into a ``retained_horizons`` entry."""
    emeta = rec.extra_meta or {}
    datum = emeta.get("vertical_datum")
    if datum != REQUIRED_VERTICAL_DATUM:
        return None, "datum_mismatch"
    if rec.array is None or rec.array.ndim != 2:
        return None, "corrupt_dem_grid"
    if "lat_axis" not in grid_meta or "lon_axis" not in grid_meta:
        return None, "missing_grid_axes"

    lat_axis = np.asarray(grid_meta["lat_axis"], dtype=np.float64)
    lon_axis = np.asarray(grid_meta["lon_axis"], dtype=np.float64)
    arr = np.asarray(rec.array, dtype=np.float64)
    h, w = arr.shape
    if lat_axis.size != h or lon_axis.size != w:
        return None, "corrupt_dem_grid"

    surf_arr: np.ndarray | None = None
    if surface_rec is not None and surface_rec.array is not None and surface_rec.array.shape == arr.shape:
        surf_arr = np.asarray(surface_rec.array, dtype=np.float64)

    res_m = float(emeta.get("resolution_m") or DEFAULT_MRDEM_RESOLUTION_M)
    if target_lat is not None and target_lon is not None:
        # Check whether target lies inside tile extent (within half a grid cell).
        dlat = float(np.median(np.abs(np.diff(lat_axis)))) if h > 1 else 0.0003
        dlon = float(np.median(np.abs(np.diff(lon_axis)))) if w > 1 else 0.0004
        if not (float(lat_axis.min()) - dlat * 0.5 <= target_lat <= float(lat_axis.max()) + dlat * 0.5):
            return None, "outside_tile"
        if not (float(lon_axis.min()) - dlon * 0.5 <= target_lon <= float(lon_axis.max()) + dlon * 0.5):
            return None, "outside_tile"

        r_obs = int(np.argmin(np.abs(lat_axis - target_lat)))
        c_obs = int(np.argmin(np.abs(lon_axis - target_lon)))

        # Symmetric odd window centered precisely on (r_obs, c_obs) so retained_horizons
        # picks (height//2, width//2) == the observer cell. Out-of-tile borders stay NaN/mask=0.
        if max_radius_m is not None:
            half_req = max(1, min(_MAX_MRDEM_WINDOW_HALF_CELLS, int(math.ceil(max_radius_m / res_m))))
        else:
            half_req = _MAX_MRDEM_WINDOW_HALF_CELLS
        # Avoid needless huge NaN padding on small cutouts.
        tile_span_half = max(r_obs, h - 1 - r_obs, c_obs, w - 1 - c_obs)
        half = max(1, min(half_req, tile_span_half))
        win_size = 2 * half + 1

        win = np.full((win_size, win_size), np.nan, dtype=np.float64)
        win_surf = np.full((win_size, win_size), np.nan, dtype=np.float64) if surf_arr is not None else None

        r_src0 = max(0, r_obs - half)
        r_src1 = min(h, r_obs + half + 1)
        c_src0 = max(0, c_obs - half)
        c_src1 = min(w, c_obs + half + 1)
        r_dst0 = r_src0 - (r_obs - half)
        r_dst1 = r_dst0 + (r_src1 - r_src0)
        c_dst0 = c_src0 - (c_obs - half)
        c_dst1 = c_dst0 + (c_src1 - c_src0)

        win[r_dst0:r_dst1, c_dst0:c_dst1] = arr[r_src0:r_src1, c_src0:c_src1]
        if win_surf is not None and surf_arr is not None:
            win_surf[r_dst0:r_dst1, c_dst0:c_dst1] = surf_arr[r_src0:r_src1, c_src0:c_src1]

        # Build monotonic extrapolated lat/lon axes for padded window.
        lat_step = float(np.median(np.diff(lat_axis))) if h > 1 else 0.00027
        lon_step = float(np.median(np.diff(lon_axis))) if w > 1 else 0.00040
        lat_win = lat_axis[r_obs] + (np.arange(win_size, dtype=np.float64) - half) * lat_step
        lon_win = lon_axis[c_obs] + (np.arange(win_size, dtype=np.float64) - half) * lon_step
        lat_win[r_dst0:r_dst1] = lat_axis[r_src0:r_src1]
        lon_win[c_dst0:c_dst1] = lon_axis[c_src0:c_src1]
    else:
        win = arr
        win_surf = surf_arr
        lat_win = lat_axis
        lon_win = lon_axis

    wh, ww = win.shape
    lat_edges = _axis_edges(lat_win)
    lon_edges = _axis_edges(lon_win)
    # Build (H+1, W+1, 2) [lon, lat] vertices for true-north ENU projection.
    lon_grid_e, lat_grid_e = np.meshgrid(lon_edges, lat_edges)
    wgs84_vertices = np.stack([lon_grid_e, lat_grid_e], axis=-1).tolist()

    valid_mask = np.isfinite(win).astype(np.int8)
    values_list: list[list[float | None]] = [
        [round(float(v), 3) if math.isfinite(float(v)) else None for v in row]
        for row in win
    ]
    entry_data: dict[str, Any] = {
        "site": site_id,
        "datum": REQUIRED_VERTICAL_DATUM,
        "crs": str(grid_meta.get("crs") or "EPSG:4326"),
        "source": rec.provider_attribution or source_key,
        "edition": str(emeta.get("edition") or rec.revision),
        "resolutionMetres": res_m,
        "width": ww,
        "height": wh,
        "values": values_list,
        "mask": valid_mask.tolist(),
        "wgs84Vertices": wgs84_vertices,
    }
    if win_surf is not None:
        entry_data["surfaceValues"] = [
            [round(float(v), 3) if math.isfinite(float(v)) else None for v in row]
            for row in win_surf
        ]
        entry_data["surfaceMask"] = np.isfinite(win_surf).astype(np.int8).tolist()

    return {
        "source_key": source_key,
        "valid_raw": rec.valid_utc,
        "receipt_raw": rec.received_utc,
        "expires_raw": rec.expires_utc,
        "data": entry_data,
    }, None


def compute_island_horizon(
    archive: NLArchive,
    lat: float,
    lon: float,
    *,
    site_id: str | None = None,
    label: str | None = None,
    sector_width_deg: float = DEFAULT_SECTOR_WIDTH_DEG,
    far_field_margin_deg: float = DEFAULT_FAR_FIELD_MARGIN_DEG,
    base_margin_deg: float = DEFAULT_BASE_MARGIN_DEG,
    building_margin_deg: float = DEFAULT_BUILDING_MARGIN_DEG,
    observer_eye_height_m: float = DEFAULT_OBSERVER_EYE_HEIGHT_M,
    min_sample_distance_m: float = DEFAULT_MIN_SAMPLE_DISTANCE_M,
    max_obstacles: int = DEFAULT_MAX_OBSTACLES,
    max_radius_m: float = DEFAULT_MAX_HORIZON_RADIUS_M,
    include_curvature: bool = True,
    access_status: str = "unknown",
    access_disposition: str | None = None,
    access_reasons: Sequence[str] | None = None,
    track: Sequence[Mapping[str, Any]] | None = None,
    decision_cutoff_utc: str | None = None,
    now_utc: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute a 72-sector ``CGVD2013`` horizon profile for ANY point on Newfoundland.

    Uses cached MRDEM 30 m tiles as the island-wide baseline, automatically
    upgrading to cached on-demand HRDEM 1 m + Overture buildings when present
    for ``site_id``. Returns ``(site_payload, diagnostics)`` where
    ``site_payload`` plugs directly into
    ``site_viewing_direction.evaluate_sites_viewing_direction()``.

    Strict invariants:
    - Never fabricates ``access_status="verified_open"`` (defaults to ``"unknown"``).
    - Rejects non-``CGVD2013`` DEM tiles explicitly.
    - Never emits raw caller ``lat``/``lon`` or local filesystem paths.
    """
    lat_f, lon_f = _validate_query_lat_lon(lat, lon)
    if access_status not in _VALID_ACCESS_STATUSES:
        raise ContextIngestError("invalid_access_status", f"Invalid access_status '{access_status}'.")
    resolved_site_id = (
        _require_safe_id(site_id, "site_id")
        if site_id is not None
        else f"nl-point-{hashlib.sha256(f'{lat_f:.5f},{lon_f:.5f}'.encode('utf-8')).hexdigest()[:10]}"
    )

    mrdem_slices = _load_latest_grid_slices_for_source(
        archive, MRDEM_SOURCE, decision_cutoff_utc=decision_cutoff_utc, now_utc=now_utc
    )
    mrdem_entry: dict[str, Any] | None = None
    excluded_reasons: dict[str, str] = {}
    for rec, gmeta in mrdem_slices:
        candidate, err = _build_dem_entry_from_slice(
            rec,
            gmeta,
            site_id=resolved_site_id,
            target_lat=lat_f,
            target_lon=lon_f,
            max_radius_m=max_radius_m,
            source_key=MRDEM_SOURCE,
        )
        if candidate is not None:
            mrdem_entry = candidate
            break
        if err and err != "outside_tile":
            excluded_reasons[f"{MRDEM_SOURCE}:{rec.field}"] = err

    # Optional on-demand per-site HRDEM 1 m upgrade.
    hrdem_entry: dict[str, Any] | None = None
    hrdem_slices = _load_latest_grid_slices_for_source(
        archive,
        HRDEM_SOURCE,
        field=f"dtm_{resolved_site_id}",
        decision_cutoff_utc=decision_cutoff_utc,
        now_utc=now_utc,
    )
    if hrdem_slices:
        dsm_slices = _load_latest_grid_slices_for_source(
            archive,
            HRDEM_SOURCE,
            field=f"dsm_{resolved_site_id}",
            decision_cutoff_utc=decision_cutoff_utc,
            now_utc=now_utc,
        )
        dsm_rec = dsm_slices[0][0] if dsm_slices else None
        h_rec, h_gmeta = hrdem_slices[0]
        h_cand, h_err = _build_dem_entry_from_slice(
            h_rec,
            h_gmeta,
            site_id=resolved_site_id,
            target_lat=lat_f,
            target_lon=lon_f,
            max_radius_m=None,
            surface_rec=dsm_rec,
            source_key=HRDEM_SOURCE,
        )
        if h_cand is not None:
            hrdem_entry = h_cand
        elif h_err and h_err != "outside_tile":
            excluded_reasons[HRDEM_SOURCE] = h_err

    # Optional on-demand per-site Overture buildings overlay.
    overture_entry: dict[str, Any] | None = None
    ov_cutoff = decision_cutoff_utc or _iso_utc(archive._current_utc_dt(now_utc))
    ov_recs = archive.query_json_as_of(
        OVERTURE_SOURCE,
        "buildings_site",
        resolved_site_id,
        "1970-01-01T00:00:00Z",
        ov_cutoff,
        decision_cutoff_utc=ov_cutoff,
        snapshot_role="latest_valid",
        mode="any",
        now_utc=now_utc,
        include_data=True,
        latest_per_valid=True,
    )
    if ov_recs:
        ov_rec = ov_recs[-1]
        if isinstance(ov_rec.data, Mapping):
            overture_entry = {
                "source_key": OVERTURE_SOURCE,
                "valid_raw": ov_rec.valid_utc,
                "receipt_raw": ov_rec.received_utc,
                "expires_raw": ov_rec.expires_utc,
                "data": dict(ov_rec.data),
            }

    site_payload, diagnostics = build_retained_site_viewing_input(
        resolved_site_id,
        label=label,
        cache_path=False,
        hrdem_entry=hrdem_entry,
        mrdem_entry=mrdem_entry,
        overture_entry=overture_entry,
        hrdem_source=HRDEM_SOURCE,
        mrdem_source=MRDEM_SOURCE,
        overture_source=OVERTURE_SOURCE,
        access_status=access_status,
        access_disposition=access_disposition,
        access_reasons=access_reasons,
        track=track,
        sector_width_deg=sector_width_deg,
        observer_eye_height_m=observer_eye_height_m,
        min_sample_distance_m=min_sample_distance_m,
        far_field_margin_deg=far_field_margin_deg,
        base_margin_deg=base_margin_deg,
        building_margin_deg=building_margin_deg,
        max_obstacles=max_obstacles,
        include_curvature=include_curvature,
    )

    if excluded_reasons:
        diagnostics["excluded_layers"].update(excluded_reasons)
        if not diagnostics["sources_used"] and "datum_mismatch" in excluded_reasons.values():
            diagnostics["reason"] = "datum_mismatch"
            if "datum_mismatch" not in diagnostics["gaps"]:
                diagnostics["gaps"].append("datum_mismatch")
                diagnostics["gaps"].sort()

    hrdem_used = HRDEM_SOURCE in diagnostics["sources_used"]
    mrdem_used = MRDEM_SOURCE in diagnostics["sources_used"]
    overture_used = OVERTURE_SOURCE in diagnostics["sources_used"]

    if hrdem_used:
        resolution = "hrdem-1m"
        terrain_tier = "hrdem-1m+overture" if overture_used else "hrdem-1m"
        near_field_note = (
            "On-demand HRDEM 1 m DTM applied for this site"
            + (" with Overture building footprints." if overture_used else " (no Overture buildings cached).")
        )
    elif mrdem_used:
        resolution = "mrdem-30m"
        terrain_tier = "mrdem-30m+overture" if overture_used else "mrdem-30m"
        near_field_note = (
            "MRDEM 30 m baseline only: far-field terrain captured with "
            f"{max(base_margin_deg, far_field_margin_deg)} deg uncertainty margin; "
            "nearby trees, buildings, and utility poles remain unverified."
        )
    else:
        resolution = "unavailable"
        terrain_tier = "unavailable"
        near_field_note = "No CGVD2013 MRDEM/HRDEM tile covers this location in the local archive."

    anchor_ref = nearest_nl_anchor(lat_f, lon_f)
    diagnostics["resolution"] = resolution
    diagnostics["terrain_tier"] = terrain_tier
    diagnostics["hrdem_upgraded"] = hrdem_used
    diagnostics["overture_attached"] = overture_used
    diagnostics["within_nl_island_bbox"] = _in_nl_island_bbox(lat_f, lon_f)
    diagnostics["nearest_anchor_id"] = anchor_ref["anchor_id"]
    diagnostics["access_status"] = site_payload["access_status"]
    diagnostics["near_field_uncertainty_note"] = near_field_note
    diagnostics["probability_claim_status"] = PROBABILITY_CLAIM_STATUS

    _check_no_private_coords(site_payload, "site_payload.")
    _check_no_private_coords(diagnostics, "diagnostics.")
    return site_payload, diagnostics


# ---------------------------------------------------------------------------
# 3. NRCan STJ Magnetometer (-1y -> now, private/non-redistributed per ADR 0003)
# ---------------------------------------------------------------------------

def _parse_stj_value(raw: Any) -> tuple[float | None, bool]:
    """Parse an STJ field value; returns ``(value_or_none, was_missing_sentinel)``."""
    if raw is None:
        return None, True
    if type(raw) is bool:
        return None, True
    if isinstance(raw, str):
        cleaned = raw.strip()
        if cleaned.lower() in _STJ_SENTINEL_TEXT:
            return None, True
        try:
            val = float(cleaned)
        except ValueError:
            return None, True
    elif isinstance(raw, (int, float)):
        val = float(raw)
    else:
        return None, True

    if not math.isfinite(val):
        return None, True
    for sentinel in STJ_MISSING_SENTINELS:
        if abs(val - sentinel) <= 1e-3:
            return None, True
    return val, False


def parse_stj_hourly_records(
    raw_input: str | Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Parse provisional NRCan ``STJ`` hourly geomagnetic disturbance records.

    Handles both structured JSON lists of dicts and whitespace-delimited
    IAGA-2002 / simple hourly tabular text. Missing-value sentinels
    (``99999``, ``88888``, ``999.9``, ``-999``, ``NaN``, ``n/a``) become
    ``None`` — NEVER coerced to ``0.0``. Quiet-field ``0.0`` stays ``0.0``.
    """
    rows: list[dict[str, Any]] = []
    sentinel_count = 0
    valid_value_count = 0

    def _consume_component_map(ts_iso: str, components_raw: Mapping[str, Any]) -> None:
        nonlocal sentinel_count, valid_value_count
        parsed_comps: dict[str, float | None] = {}
        row_missing = 0
        for comp_name in sorted(components_raw.keys()):
            val, is_missing = _parse_stj_value(components_raw[comp_name])
            parsed_comps[comp_name] = round(val, 3) if val is not None else None
            if is_missing:
                sentinel_count += 1
                row_missing += 1
            else:
                valid_value_count += 1
        rows.append({
            "valid_utc": ts_iso,
            "components_nT": parsed_comps,
            "missing_component_count": row_missing,
        })

    if isinstance(raw_input, str):
        header_cols: list[str] | None = None
        for raw_line in raw_input.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.endswith("|"):
                continue
            # IAGA-2002 column header line: DATE TIME DOY STJX STJY STJZ STJF |
            tokens = line.replace("|", "").split()
            if len(tokens) >= 4 and tokens[0].upper() == "DATE" and tokens[1].upper() == "TIME":
                header_cols = [t.upper() for t in tokens]
                continue
            # Simple RFC3339 row: 2026-01-01T00:00:00Z X Y Z F [range]
            if "T" in tokens[0] and (tokens[0].endswith("Z") or "+" in tokens[0]):
                ts_iso = _parse_utc_str(tokens[0], "stj.valid_utc")
                default_names = ("X", "Y", "Z", "F", "hourly_range")
                comp_map = {
                    (default_names[i] if i < len(default_names) else f"c{i}"): tok
                    for i, tok in enumerate(tokens[1:])
                }
                _consume_component_map(ts_iso, comp_map)
                continue
            # IAGA-2002 row: YYYY-MM-DD HH:MM:SS.sss DOY v1 v2 v3 v4
            if re.match(r"^\d{4}-\d{2}-\d{2}$", tokens[0]) and len(tokens) >= 4 and ":" in tokens[1]:
                time_part = tokens[1].split(".")[0]
                ts_iso = _parse_utc_str(f"{tokens[0]}T{time_part}Z", "stj.valid_utc")
                val_tokens = tokens[3:] if re.match(r"^\d{1,3}$", tokens[2]) else tokens[2:]
                if header_cols is not None:
                    start_idx = 3 if (len(header_cols) > 2 and header_cols[2] == "DOY") else 2
                    names = [c for c in header_cols[start_idx:]]
                else:
                    names = ["STJX", "STJY", "STJZ", "STJF"]
                comp_map = {
                    (names[i] if i < len(names) else f"c{i}"): tok
                    for i, tok in enumerate(val_tokens)
                }
                _consume_component_map(ts_iso, comp_map)
                continue
    else:
        for item in raw_input:
            if not isinstance(item, Mapping):
                raise ContextIngestError("invalid_stj_row", "Each STJ entry must be a dict.")
            ts_raw = item.get("valid_utc") or item.get("timestamp_utc")
            if not ts_raw:
                raise ContextIngestError("invalid_stj_row", "STJ entry missing 'valid_utc'.")
            ts_iso = _parse_utc_str(ts_raw, "stj.valid_utc")
            comp_map = {
                str(k): v
                for k, v in item.items()
                if k not in ("valid_utc", "timestamp_utc", "station")
            }
            _consume_component_map(ts_iso, comp_map)

    rows.sort(key=lambda r: r["valid_utc"])
    return {
        "station": "STJ",
        "row_count": len(rows),
        "valid_value_count": valid_value_count,
        "missing_sentinel_count": sentinel_count,
        "valid_start_utc": rows[0]["valid_utc"] if rows else None,
        "valid_end_utc": rows[-1]["valid_utc"] if rows else None,
        "rows": rows,
    }


def ingest_stj_records(
    archive: NLArchive,
    raw_input: str | Sequence[Mapping[str, Any]],
    *,
    received_utc: str,
    revision: str | None = None,
    evidence_kind: str = "provider",
) -> dict[str, Any]:
    """Store provisional NRCan ``STJ`` hourly records privately (non-redistributed)."""
    norm_received = _parse_utc_str(received_utc, "received_utc")
    parsed = parse_stj_hourly_records(raw_input)
    if parsed["row_count"] == 0:
        raise ContextIngestError("stj_empty", "No STJ hourly records parsed.")
    v_start = parsed["valid_start_utc"]
    v_end = parsed["valid_end_utc"]
    rev_s = _safe_revision(revision or f"stj-{v_start[:10]}-{v_end[:10]}")

    payload = {
        "schema_version": CONTEXT_INGEST_VERSION,
        "station": "STJ",
        "units": "nT",
        "provisional": True,
        "private_non_redistributed": True,
        "rights_tag": PRIVATE_NO_REDIST_RIGHTS_TAG,
        "coverage_note": (
            "Single eastern Newfoundland observatory (STJ). Geomagnetic activity "
            "is a covariate, not a direct measurement of visible aurora."
        ),
        "missing_sentinel_policy": "sentinels_mapped_to_null_never_zero",
        "row_count": parsed["row_count"],
        "valid_value_count": parsed["valid_value_count"],
        "missing_sentinel_count": parsed["missing_sentinel_count"],
        "valid_start_utc": v_start,
        "valid_end_utc": v_end,
        "rows": parsed["rows"],
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }
    _check_no_private_coords(payload, "stj_payload.")

    res = archive.put_json_record(
        source=STJ_SOURCE,
        record_type="magnetometer_hourly",
        entity_id="STJ",
        payload=payload,
        run_utc=norm_received,
        release_utc=norm_received,
        received_utc=norm_received,
        valid_utc=v_start,
        expires_utc=None,
        revision=rev_s,
        snapshot_role="latest_valid",
        evidence_kind=evidence_kind,
        tier="historical_archive",
        provider_attribution=STJ_ATTRIBUTION,
        licence=STJ_LICENCE,
        units="nT",
    )
    return {
        "source": STJ_SOURCE,
        "station": "STJ",
        "private_non_redistributed": True,
        "valid_start_utc": v_start,
        "valid_end_utc": v_end,
        "row_count": parsed["row_count"],
        "valid_value_count": parsed["valid_value_count"],
        "missing_sentinel_count": parsed["missing_sentinel_count"],
        "revision": rev_s,
        **res,
    }


def load_stj_series(
    archive: NLArchive,
    start_utc: str,
    end_utc: str,
    *,
    decision_cutoff_utc: str | None = None,
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Load private ``STJ`` hourly records over ``[start_utc, end_utc]``."""
    start_dt = _parse_iso_dt(start_utc, "start_utc")
    end_dt = _parse_iso_dt(end_utc, "end_utc")
    if end_dt < start_dt:
        raise ContextIngestError("invalid_window", "'end_utc' must be >= 'start_utc'.")
    cutoff_s = _parse_utc_str(decision_cutoff_utc, "decision_cutoff_utc") if decision_cutoff_utc else None

    records = archive.query_json_as_of(
        STJ_SOURCE,
        "magnetometer_hourly",
        "STJ",
        "1970-01-01T00:00:00Z",
        _iso_utc(end_dt),
        decision_cutoff_utc=cutoff_s or _iso_utc(archive._current_utc_dt(now_utc)),
        snapshot_role="latest_valid",
        mode="any",
        now_utc=now_utc,
        include_data=True,
        latest_per_valid=False,
    )
    merged: dict[str, tuple[tuple[str, str], dict[str, Any]]] = {}
    for rec in records:
        if not isinstance(rec.data, Mapping):
            continue
        skey = (rec.received_utc, rec.revision)
        for row in rec.data.get("rows") or ():
            r_dt = _parse_iso_dt(row["valid_utc"], "row.valid_utc")
            if start_dt <= r_dt <= end_dt:
                ts = _iso_utc(r_dt)
                prev = merged.get(ts)
                if prev is None or skey >= prev[0]:
                    merged[ts] = (skey, dict(row))

    rows_out = [merged[ts][1] for ts in sorted(merged.keys())]
    result = {
        "source": STJ_SOURCE,
        "station": "STJ",
        "private_non_redistributed": True,
        "rights_tag": PRIVATE_NO_REDIST_RIGHTS_TAG,
        "start_utc": _iso_utc(start_dt),
        "end_utc": _iso_utc(end_dt),
        "row_count": len(rows_out),
        "units": "nT",
        "provisional": True,
        "licence": STJ_LICENCE,
        "provider_attribution": STJ_ATTRIBUTION,
        "rows": rows_out,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }
    _check_no_private_coords(result, "stj_series.")
    return result


# ---------------------------------------------------------------------------
# 4. NOAA SWPC OVATION live snapshots (no 1-year numerical archive)
# ---------------------------------------------------------------------------

def parse_ovation_snapshot(
    doc: Mapping[str, Any],
    *,
    received_utc: str,
    anchors: Mapping[str, ObserverSite] = NL_ANCHORS,
    ttl_minutes: int = OVATION_EXPIRY_TTL_MINUTES,
) -> dict[str, Any]:
    """Parse a live NOAA SWPC OVATION JSON snapshot for all NL regional anchors."""
    if not isinstance(doc, Mapping):
        raise ContextIngestError("invalid_ovation", "OVATION payload must be a JSON object.")
    obs_raw = doc.get("Observation Time")
    fcst_raw = doc.get("Forecast Time")
    coords_raw = doc.get("coordinates")
    if type(obs_raw) is not str or type(fcst_raw) is not str or not isinstance(coords_raw, list):
        raise ContextIngestError(
            "invalid_ovation",
            "OVATION snapshot requires 'Observation Time', 'Forecast Time', and 'coordinates'.",
        )
    obs_utc = _parse_utc_str(obs_raw, "Observation Time")
    fcst_utc = _parse_utc_str(fcst_raw, "Forecast Time")
    obs_dt = _parse_iso_dt(obs_utc, "Observation Time")
    fcst_dt = _parse_iso_dt(fcst_utc, "Forecast Time")
    if fcst_dt < obs_dt:
        raise ContextIngestError("clock_conflict", "OVATION 'Forecast Time' precedes 'Observation Time'.")

    norm_received = _parse_utc_str(received_utc, "received_utc")
    expires_utc = _iso_utc(fcst_dt + timedelta(minutes=ttl_minutes))

    grid: dict[tuple[int, int], float] = {}
    for entry in coords_raw:
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            continue
        lon_v, lat_v, prob_v = entry
        if any(type(v) is bool or not isinstance(v, (int, float)) for v in (lon_v, lat_v, prob_v)):
            continue
        if not (math.isfinite(lon_v) and math.isfinite(lat_v) and math.isfinite(prob_v)):
            continue
        lon_i = int(round(lon_v)) % 360
        lat_i = int(round(lat_v))
        if -90 <= lat_i <= 90:
            grid[(lon_i, lat_i)] = float(prob_v)
    if not grid:
        raise ContextIngestError("invalid_ovation", "OVATION snapshot contains no valid grid entries.")

    anchor_summaries: dict[str, dict[str, Any]] = {}
    for anchor_id in sorted(anchors.keys()):
        site = anchors[anchor_id]
        site_lon_i = int(round(site.longitude_deg % 360.0)) % 360
        site_lat_i = int(round(site.latitude_deg))
        raw_over = grid.get((site_lon_i, site_lat_i))
        overhead = ovation_reading_from_raw(
            anchor_id,
            raw_over,
            cell_latitude_deg=float(site_lat_i) if raw_over is not None else None,
            cell_native_longitude_deg=float(site_lon_i) if raw_over is not None else None,
        )

        north_candidates: list[tuple[float, int, int]] = []
        for lat_i in range(OVATION_NORTH_LAT_MIN, OVATION_NORTH_LAT_MAX + 1):
            for dl in range(-OVATION_NORTH_LON_HALF_WIDTH_DEG, OVATION_NORTH_LON_HALF_WIDTH_DEG + 1):
                lon_i = (site_lon_i + dl) % 360
                val = grid.get((lon_i, lat_i))
                if val is not None and 0.0 <= val <= 100.0:
                    north_candidates.append((val, lat_i, lon_i))

        if north_candidates:
            max_val, max_lat, max_lon = max(
                north_candidates,
                key=lambda item: (
                    item[0],
                    -abs(_signed_angle_diff(float(item[2]), float(site_lon_i))),
                    -item[1],
                ),
            )
            north_reading = ovation_reading_from_raw(
                anchor_id,
                max_val,
                cell_latitude_deg=float(max_lat),
                cell_native_longitude_deg=float(max_lon),
            )
            sectors = compute_viewing_sectors(site, float(max_lat), float(max_lon), heights_km=EMISSION_HEIGHTS_KM)
        else:
            north_reading = ovation_reading_from_raw(anchor_id, None, reason="missing_northern_sky_cells")
            sectors = []

        # Strip forbidden coordinate keys from reading dicts if present.
        over_dict = {
            "ovation_probability_pct": overhead.ovation_probability_pct,
            "value_status": overhead.value_status,
            "available": overhead.available,
            "reason": overhead.reason,
        }
        north_dict = {
            "ovation_probability_pct": north_reading.ovation_probability_pct,
            "value_status": north_reading.value_status,
            "available": north_reading.available,
            "reason": north_reading.reason,
            "latitude_band_deg": [OVATION_NORTH_LAT_MIN, OVATION_NORTH_LAT_MAX],
            "viewing_sectors": sectors,
        }
        anchor_summaries[anchor_id] = {
            "overhead": over_dict,
            "northern_sky_52_57n": north_dict,
            "observing_outcomes": {"visual": "unknown", "camera": "unknown", "telescope": "unknown"},
            "probability_claim_status": OVATION_PROBABILITY_CLAIM_STATUS,
        }

    payload = {
        "schema_version": CONTEXT_INGEST_VERSION,
        "observation_utc": obs_utc,
        "observation_local": to_st_johns_display(obs_utc),
        "forecast_target_utc": fcst_utc,
        "forecast_target_local": to_st_johns_display(fcst_utc),
        "received_utc": norm_received,
        "expires_utc": expires_utc,
        "expiry_ttl_minutes": ttl_minutes,
        "cadence_minutes": OVATION_CADENCE_MINUTES,
        "provider_metric": OVATION_PROVIDER_METRIC,
        "provider_metric_meaning": OVATION_PROVIDER_METRIC_MEANING,
        "historical_backfill_available": False,
        "grid_cell_count": len(grid),
        "anchors": anchor_summaries,
        "probability_claim_status": OVATION_PROBABILITY_CLAIM_STATUS,
    }
    _check_no_private_coords(payload, "ovation_payload.")
    return payload


def ingest_ovation_snapshot(
    archive: NLArchive,
    doc: Mapping[str, Any],
    *,
    received_utc: str,
    revision: str | None = None,
    evidence_kind: str = "provider",
    anchors: Mapping[str, ObserverSite] = NL_ANCHORS,
    ttl_minutes: int = OVATION_EXPIRY_TTL_MINUTES,
) -> dict[str, Any]:
    """Store a NOAA SWPC OVATION snapshot in ``NLArchive`` preserving exact expiry."""
    payload = parse_ovation_snapshot(doc, received_utc=received_utc, anchors=anchors, ttl_minutes=ttl_minutes)
    obs_utc = payload["observation_utc"]
    fcst_utc = payload["forecast_target_utc"]
    exp_utc = payload["expires_utc"]
    norm_received = payload["received_utc"]
    run_s = min(obs_utc, norm_received)
    rev_s = _safe_revision(revision or f"ovation-{obs_utc.replace(':', '').replace('-', '')}")
    rec_dt = _parse_iso_dt(norm_received, "received_utc")
    exp_dt = _parse_iso_dt(exp_utc, "expires_utc")
    tier = "live" if exp_dt > rec_dt else "historical_archive"

    res = archive.put_json_record(
        source=OVATION_SOURCE,
        record_type="ovation_snapshot",
        entity_id="nl-island",
        payload=payload,
        run_utc=run_s,
        release_utc=run_s,
        received_utc=norm_received,
        valid_utc=fcst_utc,
        expires_utc=exp_utc,
        revision=rev_s,
        snapshot_role="latest_valid",
        evidence_kind=evidence_kind,
        tier=tier,
        provider_attribution=NOAA_ATTRIBUTION,
        licence=OVATION_LICENCE,
        units="%",
    )
    return {
        "source": OVATION_SOURCE,
        "observation_utc": obs_utc,
        "forecast_target_utc": fcst_utc,
        "expires_utc": exp_utc,
        "tier": tier,
        "revision": rev_s,
        "anchor_count": len(payload["anchors"]),
        **res,
    }


def load_latest_ovation(
    archive: NLArchive,
    *,
    now_utc: str | None = None,
    mode: str = "live",
    decision_cutoff_utc: str | None = None,
) -> dict[str, Any] | None:
    """Load the newest OVATION snapshot.

    In ``mode="live"``, expired snapshots are never returned as live advice.
    In ``mode="historical_replay"`` or ``"any"``, expired snapshots remain
    accessible with ``is_expired=True``.
    """
    cutoff_s = _parse_utc_str(decision_cutoff_utc, "decision_cutoff_utc") if decision_cutoff_utc else _iso_utc(
        archive._current_utc_dt(now_utc)
    )
    end_s = _iso_utc(archive._current_utc_dt(now_utc) + timedelta(days=365))
    records = archive.query_json_as_of(
        OVATION_SOURCE,
        "ovation_snapshot",
        "nl-island",
        "1970-01-01T00:00:00Z",
        end_s,
        decision_cutoff_utc=cutoff_s,
        snapshot_role="latest_valid",
        mode=mode,
        now_utc=now_utc,
        include_data=True,
        latest_per_valid=True,
    )
    if not records:
        return None
    rec = records[-1]
    result = {
        **rec.to_summary(),
        "snapshot": rec.data,
    }
    _check_no_private_coords(result, "latest_ovation.")
    return result


# ---------------------------------------------------------------------------
# 5. NASA VIIRS Black Marble (VNP46A2) & MODIS Snow (MOD10C1 v007) metadata
# ---------------------------------------------------------------------------

def ingest_viirs_metadata(
    archive: NLArchive,
    metadata: Mapping[str, Any],
    *,
    tile_id: str,
    valid_utc: str,
    received_utc: str,
    revision: str | None = None,
    evidence_kind: str = "provider",
) -> dict[str, Any]:
    """Ingest VIIRS Black Marble (``VNP46A2``) radiance & QA metadata into ``NLArchive``."""
    tile_clean = _require_safe_id(tile_id, "tile_id")
    valid_s = _parse_utc_str(valid_utc, "valid_utc")
    rec_s = _parse_utc_str(received_utc, "received_utc")
    version = str(metadata.get("version") or VIIRS_DEFAULT_VERSION)

    radiance_raw = metadata.get("radiance_mean")
    if radiance_raw is not None:
        if type(radiance_raw) is bool or not isinstance(radiance_raw, (int, float)) or not math.isfinite(radiance_raw) or radiance_raw < 0:
            raise ContextIngestError("invalid_viirs_radiance", "'radiance_mean' must be non-negative and finite or None.")
        radiance_mean: float | None = round(float(radiance_raw), 4)
    else:
        radiance_mean = None

    age_raw = metadata.get("retrieval_age_days")
    if age_raw is not None:
        if type(age_raw) is not int or age_raw < 0:
            raise ContextIngestError("invalid_viirs_age", "'retrieval_age_days' must be a non-negative integer or None.")
        retrieval_age_days: int | None = age_raw
    else:
        retrieval_age_days = None

    cloud_frac_raw = metadata.get("cloud_masked_fraction")
    if cloud_frac_raw is not None:
        if type(cloud_frac_raw) is bool or not isinstance(cloud_frac_raw, (int, float)) or not (0.0 <= float(cloud_frac_raw) <= 1.0):
            raise ContextIngestError("invalid_viirs_cloud", "'cloud_masked_fraction' must be in [0, 1] or None.")
        cloud_masked_fraction: float | None = round(float(cloud_frac_raw), 4)
    else:
        cloud_masked_fraction = None

    snow_flag = str(metadata.get("snow_flag") or "unknown").lower()
    if snow_flag not in _VALID_SNOW_FLAGS:
        raise ContextIngestError("invalid_snow_flag", f"'snow_flag' must be one of {_VALID_SNOW_FLAGS}.")

    gap_filled = (retrieval_age_days is not None and retrieval_age_days > 0) or bool(metadata.get("gap_filled", False))
    payload = {
        "schema_version": CONTEXT_INGEST_VERSION,
        "short_name": "VNP46A2",
        "version": version,
        "tile_id": tile_clean,
        "granule_id": str(metadata.get("granule_id") or "") or None,
        "valid_utc": valid_s,
        "radiance_mean": radiance_mean,
        "radiance_units": VIIRS_RADIANCE_UNITS,
        "cloud_masked_fraction": cloud_masked_fraction,
        "snow_flag": snow_flag,
        "lunar_irradiance_corrected": bool(metadata.get("lunar_irradiance_corrected", True)),
        "retrieval_age_days": retrieval_age_days,
        "gap_filled": gap_filled,
        "qa_summary": dict(metadata["qa_summary"]) if isinstance(metadata.get("qa_summary"), Mapping) else None,
        "earthdata_auth_required": True,
        "honesty_note": (
            "Gap-filled pixels carry the age of the last good retrieval (not a fresh observation); "
            "cloud/snow-masked values remain null and are never coerced to 0."
        ),
        "probability_claim_status": "none",
    }
    _check_no_private_coords(payload, "viirs_payload.")
    rev_s = _safe_revision(revision or f"vnp46a2-v{version}-{tile_clean}-{valid_s[:10]}")

    res = archive.put_json_record(
        source=VIIRS_SOURCE,
        record_type="black_marble_daily",
        entity_id=tile_clean,
        payload=payload,
        run_utc=rec_s,
        release_utc=rec_s,
        received_utc=rec_s,
        valid_utc=valid_s,
        expires_utc=None,
        revision=rev_s,
        snapshot_role="latest_valid",
        evidence_kind=evidence_kind,
        tier="historical_archive",
        provider_attribution=VIIRS_ATTRIBUTION,
        licence=VIIRS_LICENCE,
        units=VIIRS_RADIANCE_UNITS,
    )
    return {
        "source": VIIRS_SOURCE,
        "tile_id": tile_clean,
        "valid_utc": valid_s,
        "gap_filled": gap_filled,
        "snow_flag": snow_flag,
        "revision": rev_s,
        **res,
    }


def ingest_modis_snow_metadata(
    archive: NLArchive,
    metadata: Mapping[str, Any],
    *,
    valid_utc: str,
    received_utc: str,
    entity_id: str = "nl-island",
    revision: str | None = None,
    evidence_kind: str = "provider",
) -> dict[str, Any]:
    """Ingest MODIS Snow (``MOD10C1`` v007) metadata into ``NLArchive``."""
    eid = _require_safe_id(entity_id, "entity_id")
    valid_s = _parse_utc_str(valid_utc, "valid_utc")
    rec_s = _parse_utc_str(received_utc, "received_utc")
    version = str(metadata.get("version") or MODIS_DEFAULT_VERSION)

    warnings: list[str] = []
    if version in ("061", "6.1", "v061") and valid_s >= MODIS_DEPRECATED_V061_END_UTC:
        warnings.append("MOD10C1 v061 ended 2026-12-01; migrate to v007.")

    snow_raw = metadata.get("snow_cover_pct")
    if snow_raw is not None:
        if type(snow_raw) is bool or not isinstance(snow_raw, (int, float)) or not (0.0 <= float(snow_raw) <= 100.0):
            raise ContextIngestError("invalid_modis_snow", "'snow_cover_pct' must be in [0, 100] or None.")
        snow_cover_pct: float | None = round(float(snow_raw), 2)
    else:
        snow_cover_pct = None

    cloud_raw = metadata.get("cloud_obscured_pct")
    if cloud_raw is not None:
        if type(cloud_raw) is bool or not isinstance(cloud_raw, (int, float)) or not (0.0 <= float(cloud_raw) <= 100.0):
            raise ContextIngestError("invalid_modis_cloud", "'cloud_obscured_pct' must be in [0, 100] or None.")
        cloud_obscured_pct: float | None = round(float(cloud_raw), 2)
    else:
        cloud_obscured_pct = None

    payload = {
        "schema_version": CONTEXT_INGEST_VERSION,
        "short_name": "MOD10C1",
        "version": version,
        "resolution_deg": 0.05,
        "granule_id": str(metadata.get("granule_id") or "") or None,
        "valid_utc": valid_s,
        "snow_cover_pct": snow_cover_pct,
        "cloud_obscured_pct": cloud_obscured_pct,
        "qa_summary": dict(metadata["qa_summary"]) if isinstance(metadata.get("qa_summary"), Mapping) else None,
        "warnings": warnings,
        "earthdata_auth_required": True,
        "honesty_note": "Cloud and polar-darkness masks are not zero snow; masked values stay null.",
        "probability_claim_status": "none",
    }
    _check_no_private_coords(payload, "modis_payload.")
    rev_s = _safe_revision(revision or f"mod10c1-v{version}-{eid}-{valid_s[:10]}")

    res = archive.put_json_record(
        source=MODIS_SNOW_SOURCE,
        record_type="snow_cover_daily",
        entity_id=eid,
        payload=payload,
        run_utc=rec_s,
        release_utc=rec_s,
        received_utc=rec_s,
        valid_utc=valid_s,
        expires_utc=None,
        revision=rev_s,
        snapshot_role="latest_valid",
        evidence_kind=evidence_kind,
        tier="historical_archive",
        provider_attribution=MODIS_ATTRIBUTION,
        licence=MODIS_LICENCE,
        units="%",
    )
    return {
        "source": MODIS_SNOW_SOURCE,
        "entity_id": eid,
        "version": version,
        "valid_utc": valid_s,
        "snow_cover_pct": snow_cover_pct,
        "cloud_obscured_pct": cloud_obscured_pct,
        "warnings": warnings,
        "revision": rev_s,
        **res,
    }


# ---------------------------------------------------------------------------
# 6. Resumable sync_once() hook for Wave 3 SyncManager & CLI
# ---------------------------------------------------------------------------

def sync_once(
    archive: NLArchive,
    *,
    now_utc: str | None = None,
    start_utc: str | None = None,
    end_utc: str | None = None,
    sources: Sequence[str] | None = None,
    anchors: Sequence[str] | None = None,
    targets: Sequence[str] | None = None,
    dry_run: bool = False,
    offline: bool = True,
    horizons_fetcher: Callable[[str, str, datetime, datetime], tuple[Mapping[str, Any], bytes | None]] | None = None,
    ovation_fetcher: Callable[[], Mapping[str, Any]] | None = None,
    stj_fetcher: Callable[[datetime, datetime], str | Sequence[Mapping[str, Any]]] | None = None,
    mrdem_fetcher: Callable[[], Sequence[Mapping[str, Any]]] | None = None,
    viirs_fetcher: Callable[[datetime, datetime], Sequence[Mapping[str, Any]]] | None = None,
    modis_fetcher: Callable[[datetime, datetime], Sequence[Mapping[str, Any]]] | None = None,
    max_items_per_source: int | None = None,
    earthdata_token: str | None = None,
) -> dict[str, Any]:
    """Run one resumable sync pass across requested NL context sources.

    Safe defaults:
    - ``offline=True`` makes ZERO outbound network calls unless explicit
      caller-supplied fetchers are provided.
    - ``dry_run=True`` makes ZERO writes and ZERO network calls.
    - Per-source checkpoints track ``completed_pairs`` (Horizons) and
      ``last_valid_utc`` so interrupted runs resume without redoing completed work.
    """
    now_dt = archive._current_utc_dt(now_utc)
    now_s = _iso_utc(now_dt)
    start_dt = _parse_iso_dt(start_utc, "start_utc") if start_utc else (now_dt - timedelta(days=DEFAULT_HORIZONS_HALF_SPAN_DAYS))
    end_dt = _parse_iso_dt(end_utc, "end_utc") if end_utc else (now_dt + timedelta(days=DEFAULT_HORIZONS_HALF_SPAN_DAYS))
    if end_dt < start_dt:
        raise ContextIngestError("invalid_window", "'end_utc' must be >= 'start_utc'.")

    selected_sources = tuple(sources) if sources is not None else ALL_CONTEXT_SOURCES
    unknown_sources = sorted(set(selected_sources) - set(ALL_CONTEXT_SOURCES))
    if unknown_sources:
        raise ContextIngestError("unknown_source", f"Unknown context source(s): {', '.join(unknown_sources)}.")

    selected_anchors = tuple(anchors) if anchors is not None else tuple(sorted(NL_ANCHORS.keys()))
    unknown_anchors = sorted(set(selected_anchors) - set(NL_ANCHORS.keys()))
    if unknown_anchors:
        raise ContextIngestError("unknown_anchor", f"Unknown anchor(s): {', '.join(unknown_anchors)}.")

    selected_targets = tuple(targets) if targets is not None else tuple(HORIZONS_TARGETS.keys())
    unknown_targets = sorted(set(selected_targets) - set(HORIZONS_TARGETS.keys()))
    if unknown_targets:
        raise ContextIngestError("unknown_target", f"Unknown target(s): {', '.join(unknown_targets)}.")

    if dry_run:
        token_present = bool(earthdata_token or os.environ.get(EARTHDATA_TOKEN_ENV))
        plan: dict[str, Any] = {
            "schema_version": CONTEXT_INGEST_VERSION,
            "mode": "dry_run",
            "offline": offline,
            "generated_utc": now_s,
            "window": {"start_utc": _iso_utc(start_dt), "end_utc": _iso_utc(end_dt)},
            "sources": {},
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
        for src in selected_sources:
            if src == HORIZONS_SOURCE:
                cp = archive.get_sync_checkpoint(HORIZONS_SOURCE)
                done = set((cp.cursor or {}).get("completed_pairs", [])) if cp else set()
                pending = [
                    f"{a}:{t}"
                    for a in selected_anchors
                    for t in selected_targets
                    if f"{a}:{t}" not in done
                ]
                plan["sources"][src] = {
                    "status": "planned",
                    "pending_pairs": len(pending),
                    "completed_pairs": len(done),
                    "sample_url": (
                        build_nl_horizons_url(
                            selected_targets[0], selected_anchors[0], start_dt, end_dt
                        )
                        if selected_anchors and selected_targets
                        else None
                    ),
                }
            elif src == MRDEM_SOURCE:
                plan["sources"][src] = {"status": "planned", "endpoint": MRDEM_STAC_ITEMS_URL}
            elif src == OVATION_SOURCE:
                plan["sources"][src] = {"status": "planned", "endpoint": SWPC_OVATION_URL}
            elif src == STJ_SOURCE:
                plan["sources"][src] = {
                    "status": "planned",
                    "private_non_redistributed": True,
                }
            elif src in (VIIRS_SOURCE, MODIS_SNOW_SOURCE):
                plan["sources"][src] = {
                    "status": "planned" if token_present else "missing_earthdata_token",
                    "earthdata_token_present": token_present,
                }
        _check_no_private_coords(plan, "sync_dry_run.")
        return plan

    report: dict[str, Any] = {
        "schema_version": CONTEXT_INGEST_VERSION,
        "mode": "offline_inject" if offline else "live",
        "generated_utc": now_s,
        "window": {"start_utc": _iso_utc(start_dt), "end_utc": _iso_utc(end_dt)},
        "sources": {},
        "total_records_ingested": 0,
        "total_bytes_ingested": 0,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }

    for src in selected_sources:
        if src == HORIZONS_SOURCE:
            fetcher = horizons_fetcher
            if fetcher is None and not offline:
                def _live_horizons(a_id: str, t_id: str, s_dt: datetime, e_dt: datetime) -> tuple[Mapping[str, Any], bytes]:
                    url = build_nl_horizons_url(t_id, a_id, s_dt, e_dt)
                    raw = _fetch_http_bytes(url, headers={"Accept": "application/json"})
                    return json.loads(raw.decode("utf-8")), raw
                fetcher = _live_horizons
            if fetcher is None:
                report["sources"][src] = {"status": "skipped_offline", "records_ingested": 0}
                continue

            cp = archive.get_sync_checkpoint(HORIZONS_SOURCE)
            completed = set((cp.cursor or {}).get("completed_pairs", [])) if cp else set()
            ingested = 0
            b_ingested = 0
            errors: list[str] = []
            processed = 0
            for a_id in selected_anchors:
                for t_id in selected_targets:
                    pair_key = f"{a_id}:{t_id}"
                    if pair_key in completed:
                        continue
                    if max_items_per_source is not None and processed >= max_items_per_source:
                        break
                    processed += 1
                    try:
                        doc, raw_b = fetcher(a_id, t_id, start_dt, end_dt)
                        out = ingest_horizons_table(
                            archive,
                            doc,
                            anchor_id=a_id,
                            target_id=t_id,
                            received_utc=now_s,
                            raw_bytes=raw_b,
                        )
                        completed.add(pair_key)
                        if not out["deduplicated"]:
                            ingested += 1
                            b_ingested += int(out["blob_bytes"])
                    except Exception as exc:
                        errors.append(f"{pair_key}: {type(exc).__name__}")
                if max_items_per_source is not None and processed >= max_items_per_source:
                    break

            total_requested = len(selected_anchors) * len(selected_targets)
            done_requested = sum(
                1 for a in selected_anchors for t in selected_targets if f"{a}:{t}" in completed
            )
            status = "ok" if (not errors and done_requested >= total_requested) else "partial"
            archive.update_sync_checkpoint(
                HORIZONS_SOURCE,
                last_run_utc=now_s,
                last_valid_utc=_iso_utc(end_dt) if status == "ok" else None,
                last_success_utc=now_s if status == "ok" else None,
                cursor={"completed_pairs": sorted(completed)},
                status=status,
                error_code=("horizons_pair_error" if errors else None),
                error_message=("; ".join(errors)[:240] if errors else None),
                records_ingested_delta=ingested,
                bytes_ingested_delta=b_ingested,
                updated_utc=now_s,
            )
            report["sources"][src] = {
                "status": status,
                "records_ingested": ingested,
                "bytes_ingested": b_ingested,
                "completed_pairs": len(completed),
                "errors": errors,
            }
            report["total_records_ingested"] += ingested
            report["total_bytes_ingested"] += b_ingested

        elif src == OVATION_SOURCE:
            o_fetcher = ovation_fetcher
            if o_fetcher is None and not offline:
                def _live_ovation() -> Mapping[str, Any]:
                    raw = _fetch_http_bytes(SWPC_OVATION_URL, headers={"Accept": "application/json"})
                    return json.loads(raw.decode("utf-8"))
                o_fetcher = _live_ovation
            if o_fetcher is None:
                report["sources"][src] = {"status": "skipped_offline", "records_ingested": 0}
                continue
            try:
                doc = o_fetcher()
                out = ingest_ovation_snapshot(archive, doc, received_utc=now_s)
                ingested = 0 if out["deduplicated"] else 1
                b_ingested = 0 if out["deduplicated"] else int(out["blob_bytes"])
                archive.update_sync_checkpoint(
                    OVATION_SOURCE,
                    last_run_utc=now_s,
                    last_valid_utc=out["forecast_target_utc"],
                    last_success_utc=now_s,
                    cursor={"observation_utc": out["observation_utc"], "expires_utc": out["expires_utc"]},
                    status="ok",
                    records_ingested_delta=ingested,
                    bytes_ingested_delta=b_ingested,
                    updated_utc=now_s,
                )
                report["sources"][src] = {
                    "status": "ok",
                    "records_ingested": ingested,
                    "bytes_ingested": b_ingested,
                    "forecast_target_utc": out["forecast_target_utc"],
                    "expires_utc": out["expires_utc"],
                }
                report["total_records_ingested"] += ingested
                report["total_bytes_ingested"] += b_ingested
            except Exception as exc:
                archive.update_sync_checkpoint(
                    OVATION_SOURCE,
                    last_run_utc=now_s,
                    status="error",
                    error_code=type(exc).__name__,
                    error_message=str(exc)[:240],
                    updated_utc=now_s,
                )
                report["sources"][src] = {"status": "error", "error_code": type(exc).__name__}

        elif src == STJ_SOURCE:
            if stj_fetcher is None:
                report["sources"][src] = {"status": "skipped_offline" if offline else "fetcher_unconfigured", "records_ingested": 0}
                continue
            try:
                raw_stj = stj_fetcher(start_dt, now_dt)
                out = ingest_stj_records(archive, raw_stj, received_utc=now_s)
                ingested = 0 if out["deduplicated"] else 1
                b_ingested = 0 if out["deduplicated"] else int(out["blob_bytes"])
                archive.update_sync_checkpoint(
                    STJ_SOURCE,
                    last_run_utc=now_s,
                    last_valid_utc=out["valid_end_utc"],
                    last_success_utc=now_s,
                    cursor={"missing_sentinel_count": out["missing_sentinel_count"]},
                    status="ok",
                    records_ingested_delta=ingested,
                    bytes_ingested_delta=b_ingested,
                    updated_utc=now_s,
                )
                report["sources"][src] = {
                    "status": "ok",
                    "records_ingested": ingested,
                    "bytes_ingested": b_ingested,
                    "missing_sentinel_count": out["missing_sentinel_count"],
                    "private_non_redistributed": True,
                }
                report["total_records_ingested"] += ingested
                report["total_bytes_ingested"] += b_ingested
            except Exception as exc:
                archive.update_sync_checkpoint(
                    STJ_SOURCE,
                    last_run_utc=now_s,
                    status="error",
                    error_code=type(exc).__name__,
                    error_message=str(exc)[:240],
                    updated_utc=now_s,
                )
                report["sources"][src] = {"status": "error", "error_code": type(exc).__name__}

        elif src == MRDEM_SOURCE:
            if mrdem_fetcher is None:
                report["sources"][src] = {"status": "skipped_offline" if offline else "fetcher_unconfigured", "records_ingested": 0}
                continue
            ingested = 0
            b_ingested = 0
            errors = []
            try:
                tiles = mrdem_fetcher()
            except Exception as exc:
                archive.update_sync_checkpoint(
                    MRDEM_SOURCE, last_run_utc=now_s, status="error",
                    error_code=type(exc).__name__, error_message=str(exc)[:240], updated_utc=now_s,
                )
                report["sources"][src] = {"status": "error", "error_code": type(exc).__name__}
                continue
            cp = archive.get_sync_checkpoint(MRDEM_SOURCE)
            done_tiles = set((cp.cursor or {}).get("completed_tiles", [])) if cp else set()
            for tile in tiles:
                tid = str(tile.get("tile_id") or "")
                if tid in done_tiles:
                    continue
                try:
                    out = ingest_mrdem_tile(
                        archive,
                        tile_id=tid,
                        dtm_array=tile["dtm_array"],
                        grid_meta=tile["grid_meta"],
                        received_utc=str(tile.get("received_utc") or now_s),
                        vertical_datum=str(tile.get("vertical_datum") or REQUIRED_VERTICAL_DATUM),
                        resolution_m=float(tile.get("resolution_m") or DEFAULT_MRDEM_RESOLUTION_M),
                        edition=str(tile.get("edition") or "1.2"),
                        revision=tile.get("revision"),
                    )
                    done_tiles.add(tid)
                    if not out["deduplicated"]:
                        ingested += 1
                        b_ingested += int(out["blob_bytes"])
                except Exception as exc:
                    errors.append(f"{tid}: {type(exc).__name__}")
            status = "ok" if not errors else "partial"
            archive.update_sync_checkpoint(
                MRDEM_SOURCE,
                last_run_utc=now_s,
                last_valid_utc=now_s if status == "ok" else None,
                last_success_utc=now_s if status == "ok" else None,
                cursor={"completed_tiles": sorted(done_tiles)},
                status=status,
                error_code=("mrdem_tile_error" if errors else None),
                error_message=("; ".join(errors)[:240] if errors else None),
                records_ingested_delta=ingested,
                bytes_ingested_delta=b_ingested,
                updated_utc=now_s,
            )
            report["sources"][src] = {
                "status": status,
                "records_ingested": ingested,
                "bytes_ingested": b_ingested,
                "completed_tiles": len(done_tiles),
                "errors": errors,
            }
            report["total_records_ingested"] += ingested
            report["total_bytes_ingested"] += b_ingested

        elif src in (VIIRS_SOURCE, MODIS_SNOW_SOURCE):
            v_fetcher = viirs_fetcher if src == VIIRS_SOURCE else modis_fetcher
            token_present = bool(earthdata_token or os.environ.get(EARTHDATA_TOKEN_ENV))
            if v_fetcher is None and not token_present:
                archive.update_sync_checkpoint(
                    src,
                    last_run_utc=now_s,
                    status="partial",
                    error_code="missing_earthdata_token",
                    error_message="EARTHDATA_TOKEN not set; live Earthdata pull skipped.",
                    updated_utc=now_s,
                )
                report["sources"][src] = {
                    "status": "missing_earthdata_token",
                    "records_ingested": 0,
                }
                continue
            if v_fetcher is None:
                report["sources"][src] = {"status": "skipped_offline" if offline else "fetcher_unconfigured", "records_ingested": 0}
                continue
            ingested = 0
            b_ingested = 0
            errors = []
            last_v: str | None = None
            try:
                items = v_fetcher(start_dt, now_dt)
            except Exception as exc:
                archive.update_sync_checkpoint(
                    src, last_run_utc=now_s, status="error",
                    error_code=type(exc).__name__, error_message=str(exc)[:240], updated_utc=now_s,
                )
                report["sources"][src] = {"status": "error", "error_code": type(exc).__name__}
                continue
            for item in items:
                try:
                    if src == VIIRS_SOURCE:
                        out = ingest_viirs_metadata(
                            archive,
                            item["metadata"],
                            tile_id=str(item["tile_id"]),
                            valid_utc=str(item["valid_utc"]),
                            received_utc=str(item.get("received_utc") or now_s),
                            revision=item.get("revision"),
                        )
                    else:
                        out = ingest_modis_snow_metadata(
                            archive,
                            item["metadata"],
                            valid_utc=str(item["valid_utc"]),
                            received_utc=str(item.get("received_utc") or now_s),
                            entity_id=str(item.get("entity_id") or "nl-island"),
                            revision=item.get("revision"),
                        )
                    last_v = max(last_v, out["valid_utc"]) if last_v else out["valid_utc"]
                    if not out["deduplicated"]:
                        ingested += 1
                        b_ingested += int(out["blob_bytes"])
                except Exception as exc:
                    errors.append(type(exc).__name__)
            status = "ok" if not errors else "partial"
            archive.update_sync_checkpoint(
                src,
                last_run_utc=now_s,
                last_valid_utc=last_v,
                last_success_utc=now_s if status == "ok" else None,
                status=status,
                error_code=(f"{src}_error" if errors else None),
                error_message=("; ".join(errors)[:240] if errors else None),
                records_ingested_delta=ingested,
                bytes_ingested_delta=b_ingested,
                updated_utc=now_s,
            )
            report["sources"][src] = {
                "status": status,
                "records_ingested": ingested,
                "bytes_ingested": b_ingested,
                "errors": errors,
            }
            report["total_records_ingested"] += ingested
            report["total_bytes_ingested"] += b_ingested

    _check_no_private_coords(report, "sync_report.")
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Resumable Island of Newfoundland context & ephemeris ingestor (M7.2.2)."
    )
    parser.add_argument("--archive-dir", type=Path, default=None, help="Private NLArchive directory.")
    parser.add_argument("--start-utc", default=None, help="RFC3339 UTC start (default: now - 365d).")
    parser.add_argument("--end-utc", default=None, help="RFC3339 UTC end (default: now + 365d).")
    parser.add_argument(
        "--only",
        nargs="+",
        choices=ALL_CONTEXT_SOURCES,
        default=None,
        help="Restrict sync to selected context sources.",
    )
    parser.add_argument(
        "--anchors",
        nargs="+",
        choices=sorted(NL_ANCHORS.keys()),
        default=None,
        help="Restrict Horizons sync to selected NL public anchors.",
    )
    parser.add_argument(
        "--targets",
        nargs="+",
        choices=sorted(HORIZONS_TARGETS.keys()),
        default=None,
        help="Restrict Horizons sync to selected targets.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print plan without writing or fetching.")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Allow live HTTP fetches for configured $0 public sources (default: offline).",
    )
    parser.add_argument("--max-items", type=int, default=None, help="Cap Horizons pairs processed per run.")
    args = parser.parse_args(argv)

    archive_path = resolve_archive_dir(args.archive_dir)
    if args.dry_run:
        # Read-only open if archive exists; otherwise synthesize an in-memory plan summary.
        if (archive_path / "catalog.sqlite").is_file():
            with NLArchive(archive_path, read_only=True) as arc:
                summary = sync_once(
                    arc,
                    start_utc=args.start_utc,
                    end_utc=args.end_utc,
                    sources=args.only,
                    anchors=args.anchors,
                    targets=args.targets,
                    dry_run=True,
                    offline=(not args.live),
                )
        else:
            now_dt = datetime.now(timezone.utc)
            s_dt = _parse_iso_dt(args.start_utc, "start_utc") if args.start_utc else (now_dt - timedelta(days=DEFAULT_HORIZONS_HALF_SPAN_DAYS))
            e_dt = _parse_iso_dt(args.end_utc, "end_utc") if args.end_utc else (now_dt + timedelta(days=DEFAULT_HORIZONS_HALF_SPAN_DAYS))
            sel_a = args.anchors or sorted(NL_ANCHORS.keys())
            sel_t = args.targets or list(HORIZONS_TARGETS.keys())
            summary = {
                "schema_version": CONTEXT_INGEST_VERSION,
                "mode": "dry_run",
                "archive_initialized": False,
                "window": {"start_utc": _iso_utc(s_dt), "end_utc": _iso_utc(e_dt)},
                "sources": list(args.only or ALL_CONTEXT_SOURCES),
                "horizons_pairs_planned": len(sel_a) * len(sel_t),
                "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            }
        print(json.dumps(summary, indent=2))
        return 0

    with NLArchive(archive_path) as arc:
        summary = sync_once(
            arc,
            start_utc=args.start_utc,
            end_utc=args.end_utc,
            sources=args.only,
            anchors=args.anchors,
            targets=args.targets,
            dry_run=False,
            offline=(not args.live),
            max_items_per_source=args.max_items,
        )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
