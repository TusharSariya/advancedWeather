"""Per-site viewing direction evaluator for Avalon (M6.4.3 / #840).

Joins candidate observing sites (with independent access status from
`site_shortlist.py`) and target sky tracks `(utc, azimuth_deg, altitude_deg)`
(from `event_index.py`) against:
- Site-specific terrain horizon profiles (vertical datum, angular resolution
  `sector_width_deg`, uncertainty `margin_deg`, explicit coverage mask).
- Site-specific building/obstacle footprints (azimuth span, angular elevation,
  uncertainty margin, vertical datum, coverage mask).
- Directional sky brightness / VIIRS glare sectors (radiance, glare band,
  local glare, scattered skyglow, lunar/snow flags, coverage mask).

Critical invariants:
1. A ridge (or building) removes ONLY the obstructed sub-intervals of the
   target track; unobstructed intervals remain `clear` with exact UTC and
   `America/St_Johns` bounds.
2. Missing, masked, stale, expired, late-cutoff, site-mismatched, or
   datum-mismatched terrain coverage CANNOT certify clearance; status stays
   `unknown` with the exact gap code.
3. Darkness NEVER proves access: low VIIRS radiance / dark-sky ratings never
   modify or override `access_status` or `access_disposition`.
4. ADR 0001 (UTC joins, `America/St_Johns` display, explicit release/receipt/
   valid/expiry timestamps, decision-cutoff freeze) and ADR 0002 (explicit
   provenance, `evidence_kind`, `silent_fallback_permitted: False`,
   `probability_claim_status: "uncalibrated-withheld"`).
5. Privacy: private coordinate keys are rejected recursively in inputs and
   guaranteed absent from outputs.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import math
import re
from typing import Any, Mapping, Sequence

from .event_index import _compass_label, _interpolate_azimuth
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PlanValidationError,
    _FORBIDDEN_COORDINATE_KEYS,
    _ID_RE,
    _SITE_ID_RE,
    _format_utc,
    canonical_json,
    parse_local_wall_time,
    parse_rfc3339_instant,
    to_st_johns_display,
)


SCHEMA_VERSION = "avalon-site-viewing-direction/v1"
REQUIRED_VERTICAL_DATUM = "CGVD2013"
DEFAULT_REPLAY_CUTOFF_UTC = "2026-12-23T21:00:00Z"
PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"

VALID_ACCESS_STATUSES = ("verified_open", "closed", "unknown")
VALID_ACCESS_DISPOSITIONS = ("eligible", "excluded", "unresolved")
VALID_OBSTACLE_KINDS = ("building", "tower", "mast", "wall", "tree", "other")
VALID_GLARE_CLASSES = ("dark", "low", "moderate", "high", "severe", "unknown")
VALID_LOCAL_GLARE = ("none", "direct", "blocked", "unknown")
VALID_LUNAR_FLAGS = ("none", "low", "high", "unknown")
VALID_SNOW_FLAGS = ("snow_free", "snow", "unknown")

_RAW_COORD_PAIR_RE = re.compile(r"(?:^|\s)[+-]?\d{1,3}\.\d{3,}\s*,\s*[+-]?\d{1,3}\.\d{3,}(?:$|\s)")
_MAX_SITES = 32
_MAX_TRACK_POINTS = 4096
_MAX_SECTORS = 4096
_MAX_OBSTACLES = 1024
_EPS = 1e-9
_TIME_EPS_S = 1e-6


class ViewingDirectionError(ValueError):
    """Structured validation error (never echoes private coordinates)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _check_no_private_coordinates(value: Any, path: str = "") -> None:
    if isinstance(value, list):
        for idx, item in enumerate(value):
            _check_no_private_coordinates(item, f"{path}[{idx}]")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if isinstance(key, str) and key.lower() in _FORBIDDEN_COORDINATE_KEYS:
                raise ViewingDirectionError(
                    "private_coordinates_forbidden",
                    f"Private coordinate field '{path}{key}' is not permitted in viewing direction input or output.",
                )
            _check_no_private_coordinates(item, f"{path}{key}.")


def _check_no_raw_coord_text(text: str, label: str) -> None:
    if _RAW_COORD_PAIR_RE.search(text):
        raise ViewingDirectionError(
            "private_coordinates_forbidden",
            f"Raw coordinate pairs are not permitted in '{label}'.",
        )


def _require_id(value: Any, label: str, pattern: re.Pattern[str] = _ID_RE) -> str:
    if type(value) is not str or not value.strip() or not pattern.fullmatch(value.strip()):
        raise ViewingDirectionError("invalid_id", f"'{label}' must be a valid bounded identifier.")
    return value.strip()


def _require_nonempty_str(value: Any, label: str, *, max_len: int = 160) -> str:
    if type(value) is not str:
        raise ViewingDirectionError("invalid_string", f"'{label}' must be a string.")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_len:
        raise ViewingDirectionError("invalid_string", f"'{label}' must be a bounded non-empty string.")
    _check_no_raw_coord_text(cleaned, label)
    return cleaned


def _optional_str(value: Any, label: str, *, max_len: int = 160) -> str | None:
    if value is None:
        return None
    return _require_nonempty_str(value, label, max_len=max_len)


def _parse_utc(value: Any, label: str) -> datetime:
    if type(value) is not str:
        raise ViewingDirectionError("invalid_timestamp", f"'{label}' must be an RFC 3339 string with offset.")
    stripped = value.strip()
    try:
        return parse_rfc3339_instant(stripped, label)
    except PlanValidationError as exc:
        try:
            parse_local_wall_time(stripped, DISPLAY_TIMEZONE, label=label)
        except PlanValidationError as wall_exc:
            raise ViewingDirectionError(wall_exc.code, wall_exc.message) from wall_exc
        raise ViewingDirectionError(exc.code, exc.message) from exc


def _parse_optional_utc(value: Any, label: str) -> datetime | None:
    if value is None:
        return None
    return _parse_utc(value, label)


def _finite_number(value: Any, label: str, *, lo: float | None = None, hi: float | None = None) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ViewingDirectionError("invalid_number", f"'{label}' must be a finite number.")
    num = float(value)
    if lo is not None and num < lo:
        raise ViewingDirectionError("invalid_number", f"'{label}' must be >= {lo}.")
    if hi is not None and num > hi:
        raise ViewingDirectionError("invalid_number", f"'{label}' must be <= {hi}.")
    return num


def _optional_finite_number(
    value: Any, label: str, *, lo: float | None = None, hi: float | None = None
) -> float | None:
    if value is None:
        return None
    return _finite_number(value, label, lo=lo, hi=hi)


def _require_bool(value: Any, label: str, default: bool = False) -> bool:
    if value is None:
        return default
    if type(value) is not bool:
        raise ViewingDirectionError("invalid_boolean", f"'{label}' must be a boolean.")
    return value


def _azimuth_in_sector(azimuth_deg: float, az_min: float, az_max: float) -> bool:
    az = azimuth_deg % 360.0
    if az_min == 0.0 and az_max == 360.0:
        return True
    if az_min <= az_max:
        return (az_min - _EPS) <= az <= (az_max + _EPS)
    # Wrap-around sector spanning north (e.g., 355..5).
    return az >= (az_min - _EPS) or az <= (az_max + _EPS)


def _angle_frac_on_arc(az0: float, az1: float, target_az: float) -> float | None:
    """Return interior fraction f in (0, 1) where shortest arc az0->az1 hits target_az."""
    delta = (az1 - az0 + 540.0) % 360.0 - 180.0
    if abs(delta) < _EPS:
        return None
    if delta > 0.0:
        offset = (target_az - az0) % 360.0
        if _EPS < offset < delta - _EPS:
            return offset / delta
    else:
        offset = (az0 - target_az) % 360.0
        if _EPS < offset < -delta - _EPS:
            return offset / (-delta)
    return None


def _check_sector_bounds(raw: Mapping[str, Any], label: str) -> tuple[float, float]:
    az_min = _finite_number(raw.get("azimuth_min_deg"), f"{label}.azimuth_min_deg", lo=0.0, hi=360.0)
    az_max = _finite_number(raw.get("azimuth_max_deg"), f"{label}.azimuth_max_deg", lo=0.0, hi=360.0)
    if az_min == 360.0 and az_max == 360.0:
        az_min, az_max = 0.0, 0.0
    return az_min, az_max


def _classify_glare_band(radiance: float | None) -> str:
    """Uncalibrated relative radiance band (NOT Bortle, magnitude, or probability)."""
    if radiance is None:
        return "unknown"
    if radiance <= 0.5:
        return "dark"
    if radiance <= 2.0:
        return "low"
    if radiance <= 10.0:
        return "moderate"
    if radiance <= 50.0:
        return "high"
    return "severe"


def _normalize_flag(value: Any, allowed: tuple[str, ...], bool_map: tuple[str, str], label: str) -> str:
    if value is None:
        return "unknown"
    if type(value) is bool:
        return bool_map[1] if value else bool_map[0]
    if type(value) is str and value.strip().lower() in allowed:
        return value.strip().lower()
    raise ViewingDirectionError("invalid_enum", f"'{label}' must be one of: {', '.join(allowed)}.")


def _evaluate_layer_provenance(
    layer: Mapping[str, Any],
    *,
    layer_name: str,
    site_id: str,
    cutoff_dt: datetime,
    as_of_dt: datetime,
    observer_datum: str,
    require_datum: bool,
    stale_code: str,
    missing_code: str,
    late_code: str,
    mismatch_code: str,
) -> dict[str, Any]:
    """Validate ADR 0001 cutoff/expiry and datum/site ownership for one layer."""
    declared_site = _optional_str(layer.get("site_id"), f"{layer_name}.site_id", max_len=64)
    source = _require_nonempty_str(layer.get("source"), f"{layer_name}.source")
    edition = _optional_str(layer.get("edition"), f"{layer_name}.edition", max_len=96)
    product = _optional_str(layer.get("product"), f"{layer_name}.product", max_len=64)
    evidence_kind = layer.get("evidence_kind", "unknown")
    if type(evidence_kind) is not str or evidence_kind not in EVIDENCE_KINDS:
        raise ViewingDirectionError(
            "invalid_enum",
            f"'{layer_name}.evidence_kind' must be one of: {', '.join(EVIDENCE_KINDS)}.",
        )
    release_dt = _parse_optional_utc(layer.get("release_utc"), f"{layer_name}.release_utc")
    received_dt = _parse_optional_utc(layer.get("received_utc"), f"{layer_name}.received_utc")
    expires_dt = _parse_optional_utc(layer.get("expires_utc"), f"{layer_name}.expires_utc")
    valid_from_dt = _parse_optional_utc(layer.get("valid_from_utc"), f"{layer_name}.valid_from_utc")
    valid_through_dt = _parse_optional_utc(layer.get("valid_through_utc"), f"{layer_name}.valid_through_utc")
    if valid_from_dt and valid_through_dt and valid_from_dt > valid_through_dt:
        raise ViewingDirectionError("invalid_interval", f"{layer_name} valid_from_utc must be <= valid_through_utc.")

    datum_raw = layer.get("vertical_datum")
    vertical_datum = _optional_str(datum_raw, f"{layer_name}.vertical_datum", max_len=64) if datum_raw is not None else None

    meta: dict[str, Any] = {
        "layer": layer_name,
        "status": "available",
        "usable": True,
        "excluded_late": False,
        "source": source,
        "edition": edition,
        "product": product,
        "evidence_kind": evidence_kind,
        "release_utc": _format_utc(release_dt) if release_dt else None,
        "received_utc": _format_utc(received_dt) if received_dt else None,
        "expires_utc": _format_utc(expires_dt) if expires_dt else None,
        "valid_from_utc": _format_utc(valid_from_dt) if valid_from_dt else None,
        "valid_through_utc": _format_utc(valid_through_dt) if valid_through_dt else None,
        "vertical_datum": vertical_datum,
        "observer_datum": observer_datum,
        "gaps": [],
    }

    if declared_site is not None and declared_site != site_id:
        meta["status"] = "site_mismatch"
        meta["usable"] = False
        meta["gaps"].append(mismatch_code)
        meta["gaps"].append(missing_code)
        return meta

    # ADR 0001 decision-cutoff freeze: exclude late releases/receipts.
    if (received_dt is not None and received_dt > cutoff_dt) or (
        release_dt is not None and release_dt > cutoff_dt
    ):
        meta["status"] = "late_excluded"
        meta["usable"] = False
        meta["excluded_late"] = True
        meta["gaps"].append(late_code)
        meta["gaps"].append(missing_code)
        return meta

    if release_dt is not None and received_dt is not None and release_dt > received_dt:
        meta["status"] = "clock_conflict"
        meta["usable"] = False
        meta["gaps"].append(f"{layer_name}_clock_conflict")
        meta["gaps"].append(missing_code)
        return meta

    # Datum compatibility check (must match before any vertical angle join).
    if require_datum and vertical_datum is None:
        meta["status"] = "datum_mismatch"
        meta["usable"] = False
        meta["gaps"].append("datum_mismatch")
        meta["gaps"].append(f"missing_{layer_name}_datum")
        return meta
    if vertical_datum is not None and vertical_datum != observer_datum:
        meta["status"] = "datum_mismatch"
        meta["usable"] = False
        meta["gaps"].append("datum_mismatch")
        prefix = "building" if layer_name == "buildings" else layer_name
        meta["gaps"].append(f"{prefix}_datum_mismatch")
        return meta

    # Freshness / receipt verification (ADR 0001 + ADR 0002).
    if received_dt is None:
        meta["status"] = "stale"
        meta["usable"] = False
        meta["gaps"].append(stale_code)
        meta["gaps"].append(f"missing_{layer_name}_receipt")
        return meta
    if expires_dt is None:
        meta["status"] = "stale"
        meta["usable"] = False
        meta["gaps"].append(stale_code)
        meta["gaps"].append(f"missing_{layer_name}_expires")
        return meta
    if expires_dt <= as_of_dt:
        meta["status"] = "expired"
        meta["usable"] = False
        meta["gaps"].append(stale_code)
        meta["gaps"].append(f"expired_{layer_name}")
        return meta

    return meta


def _parse_terrain_layer(
    raw_terrain: Any,
    *,
    site_id: str,
    cutoff_dt: datetime,
    as_of_dt: datetime,
    observer_datum: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], float | None, float | None, bool]:
    if raw_terrain is None:
        return (
            {
                "layer": "terrain",
                "status": "missing",
                "usable": False,
                "excluded_late": False,
                "source": None,
                "edition": None,
                "product": None,
                "evidence_kind": "unknown",
                "release_utc": None,
                "received_utc": None,
                "expires_utc": None,
                "valid_from_utc": None,
                "valid_through_utc": None,
                "vertical_datum": None,
                "observer_datum": observer_datum,
                "gaps": ["missing_terrain_coverage"],
            },
            [],
            None,
            None,
            False,
        )
    if type(raw_terrain) is not dict:
        raise ViewingDirectionError("invalid_terrain", "'terrain' must be an object.")
    meta = _evaluate_layer_provenance(
        raw_terrain,
        layer_name="terrain",
        site_id=site_id,
        cutoff_dt=cutoff_dt,
        as_of_dt=as_of_dt,
        observer_datum=observer_datum,
        require_datum=True,
        stale_code="stale_terrain",
        missing_code="missing_terrain_coverage",
        late_code="late_terrain_after_cutoff",
        mismatch_code="terrain_site_mismatch",
    )
    sector_width = _optional_finite_number(raw_terrain.get("sector_width_deg"), "terrain.sector_width_deg", lo=0.0, hi=360.0)
    if sector_width is not None and sector_width <= 0.0:
        raise ViewingDirectionError("invalid_number", "'terrain.sector_width_deg' must be > 0.")
    resolution_m = _optional_finite_number(raw_terrain.get("resolution_m"), "terrain.resolution_m", lo=0.0)
    complete = _require_bool(raw_terrain.get("complete"), "terrain.complete", default=True)

    raw_sectors = raw_terrain.get("sectors", [])
    if type(raw_sectors) is not list or len(raw_sectors) > _MAX_SECTORS:
        raise ViewingDirectionError("invalid_terrain", "'terrain.sectors' must be a bounded list.")
    sectors: list[dict[str, Any]] = []
    for idx, sec in enumerate(raw_sectors):
        label = f"terrain.sectors[{idx}]"
        if type(sec) is not dict:
            raise ViewingDirectionError("invalid_terrain", f"{label} must be an object.")
        az_min, az_max = _check_sector_bounds(sec, label)
        masked = _require_bool(sec.get("masked"), f"{label}.masked", default=False)
        elev = _optional_finite_number(sec.get("elevation_deg"), f"{label}.elevation_deg", lo=-90.0, hi=90.0)
        min_elev = _optional_finite_number(sec.get("min_elevation_deg"), f"{label}.min_elevation_deg", lo=-90.0, hi=90.0)
        max_elev = _optional_finite_number(sec.get("max_elevation_deg"), f"{label}.max_elevation_deg", lo=-90.0, hi=90.0)
        margin = _finite_number(sec.get("margin_deg", 0.0), f"{label}.margin_deg", lo=0.0, hi=90.0)
        if elev is None and min_elev is not None and max_elev is not None:
            if min_elev > max_elev:
                raise ViewingDirectionError("invalid_number", f"{label}.min_elevation_deg must be <= max_elevation_deg.")
            elev = (min_elev + max_elev) / 2.0
            margin = max(margin, (max_elev - min_elev) / 2.0)
        elif elev is not None:
            if min_elev is None:
                min_elev = max(-90.0, elev - margin)
            if max_elev is None:
                max_elev = min(90.0, elev + margin)
            if min_elev > max_elev:
                raise ViewingDirectionError("invalid_number", f"{label}.min_elevation_deg must be <= max_elevation_deg.")

        raw_covered = sec.get("covered")
        covered = _require_bool(raw_covered, f"{label}.covered", default=(elev is not None and not masked))
        if masked or elev is None:
            covered = False
        gaps_raw = sec.get("gaps", [])
        if type(gaps_raw) is not list or any(type(g) is not str for g in gaps_raw):
            raise ViewingDirectionError("invalid_terrain", f"{label}.gaps must be a list of strings.")
        gaps = sorted({g.strip() for g in gaps_raw if g.strip()})
        if masked and "masked_terrain_sector" not in gaps:
            gaps.append("masked_terrain_sector")
        if not covered and "missing_terrain_coverage" not in gaps:
            gaps.append("missing_terrain_coverage")
        sectors.append({
            "azimuth_min_deg": az_min,
            "azimuth_max_deg": az_max,
            "elevation_deg": elev if covered else None,
            "min_elevation_deg": min_elev if covered else None,
            "max_elevation_deg": max_elev if covered else None,
            "margin_deg": margin,
            "covered": covered and not gaps,
            "masked": masked,
            "distance_m": _optional_finite_number(sec.get("distance_m"), f"{label}.distance_m", lo=0.0),
            "source": _optional_str(sec.get("source"), f"{label}.source") or meta["source"],
            "product": _optional_str(sec.get("product"), f"{label}.product", max_len=64) or meta["product"],
            "gaps": sorted(set(gaps)),
        })
    if meta["usable"] and not sectors:
        meta["status"] = "missing"
        meta["usable"] = False
        meta["gaps"].append("missing_terrain_coverage")
    meta["sector_width_deg"] = sector_width
    meta["resolution_m"] = resolution_m
    meta["complete"] = complete
    meta["sector_count"] = len(sectors)
    return meta, sectors, sector_width, resolution_m, complete


def _parse_buildings_layer(
    raw_buildings: Any,
    *,
    site_id: str,
    cutoff_dt: datetime,
    as_of_dt: datetime,
    observer_datum: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], bool]:
    if raw_buildings is None:
        return (
            {
                "layer": "buildings",
                "status": "missing",
                "usable": False,
                "excluded_late": False,
                "source": None,
                "edition": None,
                "product": None,
                "evidence_kind": "unknown",
                "release_utc": None,
                "received_utc": None,
                "expires_utc": None,
                "valid_from_utc": None,
                "valid_through_utc": None,
                "vertical_datum": None,
                "observer_datum": observer_datum,
                "gaps": ["missing_building_coverage"],
                "obstacle_count": 0,
            },
            [],
            [],
            False,
        )
    if type(raw_buildings) is not dict:
        raise ViewingDirectionError("invalid_buildings", "'buildings' must be an object.")
    meta = _evaluate_layer_provenance(
        raw_buildings,
        layer_name="buildings",
        site_id=site_id,
        cutoff_dt=cutoff_dt,
        as_of_dt=as_of_dt,
        observer_datum=observer_datum,
        require_datum=False,
        stale_code="stale_buildings",
        missing_code="missing_building_coverage",
        late_code="late_buildings_after_cutoff",
        mismatch_code="building_site_mismatch",
    )
    survey_covered = _require_bool(raw_buildings.get("covered"), "buildings.covered", default=True)
    raw_cov_sectors = raw_buildings.get("coverage_sectors")
    coverage_sectors: list[dict[str, Any]] = []
    if raw_cov_sectors is not None:
        if type(raw_cov_sectors) is not list or len(raw_cov_sectors) > _MAX_SECTORS:
            raise ViewingDirectionError("invalid_buildings", "'buildings.coverage_sectors' must be a bounded list.")
        for idx, csec in enumerate(raw_cov_sectors):
            label = f"buildings.coverage_sectors[{idx}]"
            if type(csec) is not dict:
                raise ViewingDirectionError("invalid_buildings", f"{label} must be an object.")
            az_min, az_max = _check_sector_bounds(csec, label)
            coverage_sectors.append({
                "azimuth_min_deg": az_min,
                "azimuth_max_deg": az_max,
                "covered": _require_bool(csec.get("covered"), f"{label}.covered", default=True),
            })

    raw_obstacles = raw_buildings.get("obstacles", [])
    if type(raw_obstacles) is not list or len(raw_obstacles) > _MAX_OBSTACLES:
        raise ViewingDirectionError("invalid_buildings", "'buildings.obstacles' must be a bounded list.")
    obstacles: list[dict[str, Any]] = []
    for idx, obs in enumerate(raw_obstacles):
        label = f"buildings.obstacles[{idx}]"
        if type(obs) is not dict:
            raise ViewingDirectionError("invalid_buildings", f"{label} must be an object.")
        obs_id = _require_id(obs.get("obstacle_id"), f"{label}.obstacle_id")
        kind = obs.get("kind", "building")
        if type(kind) is not str or kind not in VALID_OBSTACLE_KINDS:
            raise ViewingDirectionError("invalid_enum", f"{label}.kind must be one of: {', '.join(VALID_OBSTACLE_KINDS)}.")
        az_min, az_max = _check_sector_bounds(obs, label)
        elev = _finite_number(obs.get("elevation_deg"), f"{label}.elevation_deg", lo=-90.0, hi=90.0)
        margin = _finite_number(obs.get("margin_deg", 0.0), f"{label}.margin_deg", lo=0.0, hi=90.0)
        obs_datum = _optional_str(obs.get("vertical_datum"), f"{label}.vertical_datum", max_len=64)
        datum_mismatch = obs_datum is not None and obs_datum != observer_datum
        obstacles.append({
            "obstacle_id": obs_id,
            "kind": kind,
            "azimuth_min_deg": az_min,
            "azimuth_max_deg": az_max,
            "elevation_deg": elev,
            "margin_deg": margin,
            "upper_elevation_deg": min(90.0, elev + margin),
            "height_m": _optional_finite_number(obs.get("height_m"), f"{label}.height_m", lo=0.0),
            "distance_m": _optional_finite_number(obs.get("distance_m"), f"{label}.distance_m", lo=0.0),
            "vertical_datum": obs_datum or meta["vertical_datum"],
            "datum_mismatch": datum_mismatch,
            "source": _optional_str(obs.get("source"), f"{label}.source") or meta["source"],
        })
    if meta["usable"] and not survey_covered:
        meta["status"] = "missing"
        meta["usable"] = False
        meta["gaps"].append("missing_building_coverage")
    meta["obstacle_count"] = len(obstacles)
    return meta, obstacles, coverage_sectors, survey_covered


def _parse_lighting_layer(
    raw_lighting: Any,
    *,
    site_id: str,
    cutoff_dt: datetime,
    as_of_dt: datetime,
    observer_datum: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if raw_lighting is None:
        return (
            {
                "layer": "lighting",
                "status": "missing",
                "usable": False,
                "excluded_late": False,
                "source": None,
                "edition": None,
                "product": None,
                "units": None,
                "evidence_kind": "unknown",
                "release_utc": None,
                "received_utc": None,
                "expires_utc": None,
                "valid_from_utc": None,
                "valid_through_utc": None,
                "vertical_datum": None,
                "observer_datum": observer_datum,
                "gaps": ["missing_lighting_coverage"],
                "sector_count": 0,
            },
            [],
        )
    if type(raw_lighting) is not dict:
        raise ViewingDirectionError("invalid_lighting", "'lighting' must be an object.")
    meta = _evaluate_layer_provenance(
        raw_lighting,
        layer_name="lighting",
        site_id=site_id,
        cutoff_dt=cutoff_dt,
        as_of_dt=as_of_dt,
        observer_datum=observer_datum,
        require_datum=False,
        stale_code="stale_lighting",
        missing_code="missing_lighting_coverage",
        late_code="late_lighting_after_cutoff",
        mismatch_code="lighting_site_mismatch",
    )
    units = _optional_str(raw_lighting.get("units"), "lighting.units", max_len=48) or "nW cm^-2 sr^-1"
    meta["units"] = units
    meta["date"] = _optional_str(raw_lighting.get("date"), "lighting.date", max_len=32)

    raw_sectors = raw_lighting.get("sectors", [])
    if type(raw_sectors) is not list or len(raw_sectors) > _MAX_SECTORS:
        raise ViewingDirectionError("invalid_lighting", "'lighting.sectors' must be a bounded list.")
    sectors: list[dict[str, Any]] = []
    for idx, sec in enumerate(raw_sectors):
        label = f"lighting.sectors[{idx}]"
        if type(sec) is not dict:
            raise ViewingDirectionError("invalid_lighting", f"{label} must be an object.")
        az_min, az_max = _check_sector_bounds(sec, label)
        radiance = _optional_finite_number(sec.get("radiance"), f"{label}.radiance", lo=0.0)
        masked = _require_bool(sec.get("masked"), f"{label}.masked", default=False)
        cloud_masked = _require_bool(sec.get("cloud_masked"), f"{label}.cloud_masked", default=False)
        lunar_flag = _normalize_flag(sec.get("lunar_flag"), VALID_LUNAR_FLAGS, ("none", "high"), f"{label}.lunar_flag")
        snow_flag = _normalize_flag(sec.get("snow_flag"), VALID_SNOW_FLAGS, ("snow_free", "snow"), f"{label}.snow_flag")
        local_glare = _normalize_flag(sec.get("local_glare"), VALID_LOCAL_GLARE, ("none", "direct"), f"{label}.local_glare")
        scattered_skyglow = _optional_str(sec.get("scattered_skyglow"), f"{label}.scattered_skyglow", max_len=64) or "unknown"
        age_raw = sec.get("retrieval_age_days")
        if age_raw is not None:
            if type(age_raw) is not int or age_raw < 0:
                raise ViewingDirectionError("invalid_number", f"{label}.retrieval_age_days must be a non-negative integer.")
        raw_glare = sec.get("glare_class")
        if raw_glare is not None:
            if type(raw_glare) is not str or raw_glare.strip().lower() not in VALID_GLARE_CLASSES:
                raise ViewingDirectionError("invalid_enum", f"{label}.glare_class must be one of: {', '.join(VALID_GLARE_CLASSES)}.")
            glare_class = raw_glare.strip().lower()
            glare_basis = "supplied_label"
        else:
            glare_class = None
            glare_basis = "radiance_band_uncalibrated"

        gaps_raw = sec.get("gaps", [])
        if type(gaps_raw) is not list or any(type(g) is not str for g in gaps_raw):
            raise ViewingDirectionError("invalid_lighting", f"{label}.gaps must be a list of strings.")
        gaps = sorted({g.strip() for g in gaps_raw if g.strip()})

        default_covered = radiance is not None and not masked and not cloud_masked and snow_flag != "snow"
        covered = _require_bool(sec.get("covered"), f"{label}.covered", default=default_covered)
        if masked:
            covered = False
            if "masked_lighting_sector" not in gaps:
                gaps.append("masked_lighting_sector")
        if cloud_masked:
            covered = False
            if "cloud_masked_lighting" not in gaps:
                gaps.append("cloud_masked_lighting")
        if snow_flag == "snow":
            covered = False
            if "snow_contaminated_lighting" not in gaps:
                gaps.append("snow_contaminated_lighting")
        if radiance is None and glare_class is None:
            covered = False
        if not covered and "missing_lighting_coverage" not in gaps:
            gaps.append("missing_lighting_coverage")
        if glare_class is None:
            glare_class = _classify_glare_band(radiance) if covered else "unknown"
        if not covered:
            glare_class = "unknown"

        sectors.append({
            "azimuth_min_deg": az_min,
            "azimuth_max_deg": az_max,
            "radiance": radiance if covered else None,
            "units": units,
            "glare_class": glare_class,
            "glare_class_basis": glare_basis if covered else "unavailable",
            "local_glare": local_glare,
            "scattered_skyglow": scattered_skyglow,
            "lunar_flag": lunar_flag,
            "snow_flag": snow_flag,
            "cloud_masked": cloud_masked,
            "retrieval_age_days": age_raw,
            "covered": covered,
            "masked": masked,
            "gaps": sorted(set(gaps)),
        })
    if meta["usable"] and not sectors:
        meta["status"] = "missing"
        meta["usable"] = False
        meta["gaps"].append("missing_lighting_coverage")
    meta["sector_count"] = len(sectors)
    return meta, sectors


def _parse_track(raw_track: Any, site_id: str) -> list[tuple[datetime, float, float]]:
    if raw_track is None:
        return []
    if type(raw_track) is not list or len(raw_track) > _MAX_TRACK_POINTS:
        raise ViewingDirectionError("invalid_track", f"Track for '{site_id}' must be a bounded list of samples.")
    points: list[tuple[datetime, float, float]] = []
    for idx, item in enumerate(raw_track):
        label = f"site[{site_id}].track[{idx}]"
        if type(item) is not dict:
            raise ViewingDirectionError("invalid_track", f"{label} must be an object.")
        ts_raw = item.get("utc", item.get("valid_utc"))
        if ts_raw is None:
            raise ViewingDirectionError("missing_field", f"{label}.utc is required.")
        dt = _parse_utc(ts_raw, f"{label}.utc")
        az = _finite_number(item.get("azimuth_deg"), f"{label}.azimuth_deg", lo=0.0, hi=360.0) % 360.0
        alt = _finite_number(item.get("altitude_deg"), f"{label}.altitude_deg", lo=-90.0, hi=90.0)
        points.append((dt, az, alt))
    points.sort(key=lambda row: row[0])
    # Deduplicate exact identical timestamps only if identical values; otherwise reject conflict.
    deduped: list[tuple[datetime, float, float]] = []
    for pt in points:
        if deduped and abs((pt[0] - deduped[-1][0]).total_seconds()) <= _TIME_EPS_S:
            if abs(pt[1] - deduped[-1][1]) > _EPS or abs(pt[2] - deduped[-1][2]) > _EPS:
                raise ViewingDirectionError(
                    "conflicting_track_timestamp",
                    f"Conflicting sky positions at identical timestamp for site '{site_id}'.",
                )
            continue
        deduped.append(pt)
    return deduped


def _interpolate_track_at(
    track: Sequence[tuple[datetime, float, float]],
    target_dt: datetime,
) -> tuple[float, float] | None:
    if not track or target_dt < track[0][0] or target_dt > track[-1][0]:
        return None
    for idx, (dt, az, alt) in enumerate(track):
        if abs((dt - target_dt).total_seconds()) <= _TIME_EPS_S:
            return az, alt
        if idx + 1 < len(track):
            dt1, az1, alt1 = track[idx + 1]
            if dt < target_dt < dt1:
                frac = (target_dt - dt).total_seconds() / (dt1 - dt).total_seconds()
                return _interpolate_azimuth(az, az1, frac), alt + frac * (alt1 - alt)
    return None


def _crop_track_to_interval(
    track: Sequence[tuple[datetime, float, float]],
    start_dt: datetime | None,
    end_dt: datetime | None,
) -> tuple[list[tuple[datetime, float, float]], list[tuple[datetime, datetime]]]:
    """Crop track to [start_dt, end_dt] and return any uncovered track gaps."""
    if start_dt is None or end_dt is None:
        return list(track), []
    if not track:
        return [], [(start_dt, end_dt)]
    if track[-1][0] < start_dt or track[0][0] > end_dt:
        return [], [(start_dt, end_dt)]

    gaps: list[tuple[datetime, datetime]] = []
    cropped: list[tuple[datetime, float, float]] = []
    if track[0][0] > start_dt:
        gaps.append((start_dt, track[0][0]))
    else:
        pos = _interpolate_track_at(track, start_dt)
        if pos is not None:
            cropped.append((start_dt, pos[0], pos[1]))
    for pt in track:
        if start_dt < pt[0] < end_dt:
            cropped.append(pt)
    if track[-1][0] < end_dt:
        if not cropped or cropped[-1][0] < track[-1][0]:
            cropped.append(track[-1])
        gaps.append((track[-1][0], end_dt))
    else:
        pos = _interpolate_track_at(track, end_dt)
        if pos is not None and (not cropped or cropped[-1][0] < end_dt):
            cropped.append((end_dt, pos[0], pos[1]))
    if start_dt == end_dt and not cropped:
        pos = _interpolate_track_at(track, start_dt)
        if pos is not None:
            cropped.append((start_dt, pos[0], pos[1]))
    return cropped, gaps


def _evaluate_lighting_at(
    azimuth_deg: float,
    lighting_meta: Mapping[str, Any],
    lighting_sectors: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    if not lighting_meta["usable"]:
        return {
            "lighting_covered": False,
            "radiance": None,
            "units": lighting_meta.get("units"),
            "glare_class": "unknown",
            "glare_class_basis": "unavailable",
            "local_glare": "unknown",
            "scattered_skyglow": "unknown",
            "lunar_flag": "unknown",
            "snow_flag": "unknown",
            "retrieval_age_days": None,
            "gaps": list(lighting_meta["gaps"]),
        }
    matches = [s for s in lighting_sectors if _azimuth_in_sector(azimuth_deg, s["azimuth_min_deg"], s["azimuth_max_deg"])]
    if not matches:
        return {
            "lighting_covered": False,
            "radiance": None,
            "units": lighting_meta.get("units"),
            "glare_class": "unknown",
            "glare_class_basis": "unavailable",
            "local_glare": "unknown",
            "scattered_skyglow": "unknown",
            "lunar_flag": "unknown",
            "snow_flag": "unknown",
            "retrieval_age_days": None,
            "gaps": ["missing_lighting_coverage"],
        }
    gaps = sorted({g for s in matches for g in s["gaps"]})
    covered = all(s["covered"] for s in matches)
    if not covered:
        return {
            "lighting_covered": False,
            "radiance": None,
            "units": lighting_meta.get("units"),
            "glare_class": "unknown",
            "glare_class_basis": "unavailable",
            "local_glare": matches[0]["local_glare"] if len(matches) == 1 else "unknown",
            "scattered_skyglow": matches[0]["scattered_skyglow"] if len(matches) == 1 else "unknown",
            "lunar_flag": matches[0]["lunar_flag"] if len(matches) == 1 else "unknown",
            "snow_flag": matches[0]["snow_flag"] if len(matches) == 1 else "unknown",
            "retrieval_age_days": max((s["retrieval_age_days"] for s in matches if s["retrieval_age_days"] is not None), default=None),
            "gaps": gaps or ["missing_lighting_coverage"],
        }
    # Conservative maximum radiance / worst glare class across overlapping boundary matches.
    glare_rank = {name: i for i, name in enumerate(("unknown", "dark", "low", "moderate", "high", "severe"))}
    worst = max(matches, key=lambda s: (s["radiance"] if s["radiance"] is not None else -1.0, glare_rank.get(s["glare_class"], 0)))
    ages = [s["retrieval_age_days"] for s in matches if s["retrieval_age_days"] is not None]
    # Scattered skyglow stays unknown unless explicitly supplied by a covered measurement.
    lunar_values = {s["lunar_flag"] for s in matches}
    snow_values = {s["snow_flag"] for s in matches}
    local_values = {s["local_glare"] for s in matches}
    return {
        "lighting_covered": True,
        "radiance": worst["radiance"],
        "units": worst["units"],
        "glare_class": worst["glare_class"],
        "glare_class_basis": worst["glare_class_basis"],
        "local_glare": worst["local_glare"] if len(local_values) == 1 else ("direct" if "direct" in local_values else "unknown"),
        "scattered_skyglow": worst["scattered_skyglow"],
        "lunar_flag": next(iter(lunar_values)) if len(lunar_values) == 1 else "unknown",
        "snow_flag": next(iter(snow_values)) if len(snow_values) == 1 else "unknown",
        "retrieval_age_days": max(ages) if ages else None,
        "gaps": [],
    }


def _evaluate_obstruction_at(
    azimuth_deg: float,
    *,
    terrain_meta: Mapping[str, Any],
    terrain_sectors: Sequence[Mapping[str, Any]],
    buildings_meta: Mapping[str, Any],
    obstacles: Sequence[Mapping[str, Any]],
    building_coverage_sectors: Sequence[Mapping[str, Any]],
    building_survey_covered: bool,
) -> dict[str, Any]:
    """Compute per-layer coverage and combined effective obstruction at an azimuth."""
    blocking_gaps: list[str] = []
    info_gaps: list[str] = []

    # 1. Terrain evaluation (mandatory to certify clearance).
    terrain_covered = False
    terrain_elev: float | None = None
    terrain_upper: float | None = None
    terrain_margin: float | None = None
    terrain_source: str | None = None

    if not terrain_meta["usable"]:
        blocking_gaps.extend(terrain_meta["gaps"])
    else:
        t_matches = [s for s in terrain_sectors if _azimuth_in_sector(azimuth_deg, s["azimuth_min_deg"], s["azimuth_max_deg"])]
        if not t_matches:
            blocking_gaps.append("missing_terrain_coverage")
        elif any(not s["covered"] for s in t_matches):
            for s in t_matches:
                blocking_gaps.extend(s["gaps"])
            if "missing_terrain_coverage" not in blocking_gaps:
                blocking_gaps.append("missing_terrain_coverage")
        else:
            terrain_covered = True
            terrain_elev = max(s["elevation_deg"] for s in t_matches)
            terrain_upper = max(s["max_elevation_deg"] for s in t_matches)
            terrain_margin = max(s["margin_deg"] for s in t_matches)
            terrain_source = ", ".join(sorted({s["source"] for s in t_matches}))

    # 2. Building / obstacle evaluation.
    buildings_covered = False
    building_elev: float | None = None
    building_upper: float | None = None
    building_margin: float | None = None
    controlling_obstacle: str | None = None

    if not buildings_meta["usable"]:
        if buildings_meta["status"] in ("datum_mismatch", "late_excluded", "clock_conflict", "site_mismatch", "expired", "stale"):
            blocking_gaps.extend(buildings_meta["gaps"])
        else:
            info_gaps.extend(buildings_meta["gaps"])
    else:
        sector_ok = building_survey_covered
        if building_coverage_sectors:
            c_matches = [
                c for c in building_coverage_sectors
                if _azimuth_in_sector(azimuth_deg, c["azimuth_min_deg"], c["azimuth_max_deg"])
            ]
            sector_ok = bool(c_matches) and all(c["covered"] for c in c_matches)
        if not sector_ok:
            info_gaps.append("missing_building_coverage")
        else:
            o_matches = [o for o in obstacles if _azimuth_in_sector(azimuth_deg, o["azimuth_min_deg"], o["azimuth_max_deg"])]
            datum_bad = [o for o in o_matches if o["datum_mismatch"]]
            if datum_bad:
                blocking_gaps.append("datum_mismatch")
                blocking_gaps.append("building_datum_mismatch")
            else:
                buildings_covered = True
                if o_matches:
                    top_obs = max(o_matches, key=lambda o: (o["upper_elevation_deg"], o["elevation_deg"]))
                    building_elev = top_obs["elevation_deg"]
                    building_upper = top_obs["upper_elevation_deg"]
                    building_margin = top_obs["margin_deg"]
                    controlling_obstacle = top_obs["obstacle_id"]

    # Combined effective obstruction (max where covered).
    eff_nom: float | None = None
    eff_upper: float | None = None
    eff_source: str | None = None
    if terrain_covered and building_elev is not None and building_upper is not None:
        if building_upper > terrain_upper:  # type: ignore[operator]
            eff_upper = building_upper
            eff_source = f"building_obstacle:{controlling_obstacle}"
        else:
            eff_upper = terrain_upper
            eff_source = f"terrain_ridge:{terrain_source}"
        eff_nom = max(terrain_elev, building_elev)  # type: ignore[type-var]
    elif terrain_covered:
        eff_nom = terrain_elev
        eff_upper = terrain_upper
        eff_source = f"terrain_ridge:{terrain_source}"
    elif building_elev is not None and building_upper is not None:
        eff_nom = building_elev
        eff_upper = building_upper
        eff_source = f"building_obstacle:{controlling_obstacle}"

    return {
        "terrain_covered": terrain_covered,
        "buildings_covered": buildings_covered,
        "terrain_elevation_deg": terrain_elev,
        "terrain_upper_deg": terrain_upper,
        "terrain_margin_deg": terrain_margin,
        "terrain_source": terrain_source,
        "building_elevation_deg": building_elev,
        "building_upper_deg": building_upper,
        "building_margin_deg": building_margin,
        "controlling_obstacle_id": controlling_obstacle,
        "effective_obstruction_deg": eff_nom,
        "effective_upper_deg": eff_upper,
        "effective_source": eff_source,
        "blocking_gaps": sorted(set(blocking_gaps)),
        "info_gaps": sorted(set(info_gaps)),
    }


def _classify_point(
    altitude_deg: float,
    obs: Mapping[str, Any],
    min_clearance_deg: float,
) -> tuple[str, str | None, list[str], str | None]:
    """Return (status, cause, gaps, controlling_source) for a single sample."""
    # Missing/stale/mismatched terrain (or building datum mismatch) CANNOT certify clearance.
    if not obs["terrain_covered"] or obs["blocking_gaps"]:
        gaps = sorted(set(obs["blocking_gaps"]) | set(obs["info_gaps"]))
        return "unknown", None, gaps or ["missing_terrain_coverage"], None

    eff_nom = obs["effective_obstruction_deg"]
    eff_upper = obs["effective_upper_deg"]
    if eff_nom is None or eff_upper is None:
        return "unknown", None, sorted(set(["missing_terrain_coverage", *obs["info_gaps"]])), None

    t_upper = obs["terrain_upper_deg"]
    b_upper = obs["building_upper_deg"]
    t_obstructs = t_upper is not None and altitude_deg <= t_upper + _EPS
    b_obstructs = b_upper is not None and altitude_deg <= b_upper + _EPS

    if t_obstructs or b_obstructs:
        if altitude_deg < -_EPS and eff_nom <= _EPS:
            return "obstructed", "below_horizon", list(obs["info_gaps"]), "below_horizon"
        if b_obstructs and (not t_obstructs or (b_upper is not None and t_upper is not None and b_upper > t_upper)):
            return (
                "obstructed",
                "building_obstacle",
                list(obs["info_gaps"]),
                f"building_obstacle:{obs['controlling_obstacle_id']}",
            )
        return "obstructed", "terrain_ridge", list(obs["info_gaps"]), f"terrain_ridge:{obs['terrain_source']}"

    if altitude_deg < eff_nom + min_clearance_deg - _EPS:
        return "obstructed", "below_min_clearance", list(obs["info_gaps"]), obs["effective_source"]

    return "clear", None, list(obs["info_gaps"]), None


def _build_segment(
    *,
    start_dt: datetime,
    end_dt: datetime,
    start_az: float | None,
    end_az: float | None,
    start_alt: float | None,
    end_alt: float | None,
    min_alt: float | None,
    max_alt: float | None,
    status: str,
    cause: str | None,
    gaps: Sequence[str],
    obs: Mapping[str, Any] | None,
    lighting: Mapping[str, Any],
    controlling_source: str | None,
    support: str,
) -> dict[str, Any]:
    start_utc = _format_utc(start_dt)
    end_utc = _format_utc(end_dt)
    start_local = to_st_johns_display(start_utc)
    end_local = to_st_johns_display(end_utc)
    terrain_covered = bool(obs["terrain_covered"]) if obs else False
    buildings_covered = bool(obs["buildings_covered"]) if obs else False
    lighting_covered = bool(lighting["lighting_covered"])
    eff_nom = obs["effective_obstruction_deg"] if obs else None
    eff_upper = obs["effective_upper_deg"] if obs else None
    min_clr: float | None = None
    if status != "unknown" and min_alt is not None and eff_upper is not None:
        min_clr = round(min_alt - eff_upper, 3)

    return {
        "start_utc": start_utc,
        "end_utc": end_utc,
        "duration_seconds": round((end_dt - start_dt).total_seconds(), 3),
        "start_local": start_local,
        "end_local": end_local,
        "crosses_local_midnight": start_local["local_date"] != end_local["local_date"],
        "start_azimuth_deg": round(start_az % 360.0, 3) if start_az is not None else None,
        "end_azimuth_deg": round(end_az % 360.0, 3) if end_az is not None else None,
        "compass_start": _compass_label(start_az) if start_az is not None else None,
        "compass_end": _compass_label(end_az) if end_az is not None else None,
        "start_altitude_deg": round(start_alt, 3) if start_alt is not None else None,
        "end_altitude_deg": round(end_alt, 3) if end_alt is not None else None,
        "min_altitude_deg": round(min_alt, 3) if min_alt is not None else None,
        "max_altitude_deg": round(max_alt, 3) if max_alt is not None else None,
        "status": status,
        "cause": cause,
        "gaps": sorted(set(gaps)),
        "controlling_source": controlling_source,
        "coverage": {
            "terrain_covered": terrain_covered,
            "buildings_covered": buildings_covered,
            "lighting_covered": lighting_covered,
        },
        "terrain_elevation_deg": round(obs["terrain_elevation_deg"], 3) if (obs and obs["terrain_elevation_deg"] is not None) else None,
        "terrain_margin_deg": round(obs["terrain_margin_deg"], 3) if (obs and obs["terrain_margin_deg"] is not None) else None,
        "building_elevation_deg": round(obs["building_elevation_deg"], 3) if (obs and obs["building_elevation_deg"] is not None) else None,
        "effective_obstruction_deg": round(eff_nom, 3) if eff_nom is not None else None,
        "effective_upper_deg": round(eff_upper, 3) if eff_upper is not None else None,
        "min_clearance_above_obstruction_deg": min_clr,
        "lighting": dict(lighting),
        "support": support,
    }


def _merge_key(seg: Mapping[str, Any]) -> tuple[Any, ...]:
    cov = seg["coverage"]
    light = seg["lighting"]
    return (
        seg["status"],
        seg["cause"],
        tuple(seg["gaps"]),
        seg["controlling_source"],
        cov["terrain_covered"],
        cov["buildings_covered"],
        cov["lighting_covered"],
        light["glare_class"],
        light["local_glare"],
        light["lunar_flag"],
        light["snow_flag"],
    )


def _merge_adjacent_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(segments) <= 1:
        return segments
    ordered = sorted(segments, key=lambda s: (s["start_utc"], s["end_utc"]))
    merged: list[dict[str, Any]] = [ordered[0]]
    for seg in ordered[1:]:
        prev = merged[-1]
        if prev["end_utc"] == seg["start_utc"] and _merge_key(prev) == _merge_key(seg):
            start_dt = _parse_utc(prev["start_utc"], "start_utc")
            end_dt = _parse_utc(seg["end_utc"], "end_utc")
            prev["end_utc"] = seg["end_utc"]
            prev["duration_seconds"] = round((end_dt - start_dt).total_seconds(), 3)
            prev["end_local"] = seg["end_local"]
            prev["crosses_local_midnight"] = prev["start_local"]["local_date"] != seg["end_local"]["local_date"]
            prev["end_azimuth_deg"] = seg["end_azimuth_deg"]
            prev["compass_end"] = seg["compass_end"]
            prev["end_altitude_deg"] = seg["end_altitude_deg"]
            if prev["min_altitude_deg"] is not None and seg["min_altitude_deg"] is not None:
                prev["min_altitude_deg"] = min(prev["min_altitude_deg"], seg["min_altitude_deg"])
            if prev["max_altitude_deg"] is not None and seg["max_altitude_deg"] is not None:
                prev["max_altitude_deg"] = max(prev["max_altitude_deg"], seg["max_altitude_deg"])
            if prev["min_clearance_above_obstruction_deg"] is not None and seg["min_clearance_above_obstruction_deg"] is not None:
                prev["min_clearance_above_obstruction_deg"] = min(
                    prev["min_clearance_above_obstruction_deg"],
                    seg["min_clearance_above_obstruction_deg"],
                )
            elif seg["min_clearance_above_obstruction_deg"] is None:
                prev["min_clearance_above_obstruction_deg"] = None
            for key in ("terrain_elevation_deg", "building_elevation_deg", "effective_obstruction_deg", "effective_upper_deg"):
                if prev[key] is not None and seg[key] is not None:
                    prev[key] = max(prev[key], seg[key])
            if prev["support"] != seg["support"]:
                prev["support"] = "interpolated-threshold"
        else:
            merged.append(seg)
    return merged


def _build_sector_profile(
    *,
    terrain_meta: Mapping[str, Any],
    terrain_sectors: Sequence[Mapping[str, Any]],
    buildings_meta: Mapping[str, Any],
    obstacles: Sequence[Mapping[str, Any]],
    building_coverage_sectors: Sequence[Mapping[str, Any]],
    building_survey_covered: bool,
    lighting_meta: Mapping[str, Any],
    lighting_sectors: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Build combined effective obstruction summary per azimuth sector."""
    # Preserve declared terrain angular resolution directly where present.
    spans: list[tuple[float, float]] = []
    seen: set[tuple[float, float]] = set()
    for source_list in (terrain_sectors, obstacles, lighting_sectors):
        for item in source_list:
            pair = (item["azimuth_min_deg"], item["azimuth_max_deg"])
            if pair not in seen:
                seen.add(pair)
                spans.append(pair)
    spans.sort(key=lambda p: (p[0], p[1]))

    profile: list[dict[str, Any]] = []
    for az_min, az_max in spans:
        # Sample midpoint respecting north wrap-around.
        width = ((az_max - az_min) % 360.0) if az_min != az_max else 0.0
        if az_min == 0.0 and az_max == 360.0:
            width = 360.0
        mid_az = (az_min + width / 2.0) % 360.0
        obs = _evaluate_obstruction_at(
            mid_az,
            terrain_meta=terrain_meta,
            terrain_sectors=terrain_sectors,
            buildings_meta=buildings_meta,
            obstacles=obstacles,
            building_coverage_sectors=building_coverage_sectors,
            building_survey_covered=building_survey_covered,
        )
        light = _evaluate_lighting_at(mid_az, lighting_meta, lighting_sectors)
        profile.append({
            "azimuth_min_deg": az_min,
            "azimuth_max_deg": az_max,
            "sector_width_deg": round(width, 4),
            "compass_mid": _compass_label(mid_az),
            "terrain_covered": obs["terrain_covered"],
            "buildings_covered": obs["buildings_covered"],
            "lighting_covered": light["lighting_covered"],
            "terrain_elevation_deg": round(obs["terrain_elevation_deg"], 3) if obs["terrain_elevation_deg"] is not None else None,
            "terrain_margin_deg": round(obs["terrain_margin_deg"], 3) if obs["terrain_margin_deg"] is not None else None,
            "building_elevation_deg": round(obs["building_elevation_deg"], 3) if obs["building_elevation_deg"] is not None else None,
            "effective_obstruction_deg": round(obs["effective_obstruction_deg"], 3) if obs["effective_obstruction_deg"] is not None else None,
            "effective_upper_deg": round(obs["effective_upper_deg"], 3) if obs["effective_upper_deg"] is not None else None,
            "controlling_source": obs["effective_source"],
            "lighting": light,
            "gaps": sorted(set(obs["blocking_gaps"] + obs["info_gaps"] + light["gaps"])),
        })
    return profile


def _evaluate_single_site(
    raw_site: Any,
    *,
    index: int,
    cutoff_dt: datetime,
    as_of_dt: datetime,
    default_datum: str,
    event_start_dt: datetime | None,
    event_end_dt: datetime | None,
    min_clearance_deg: float,
    parent_evidence_kind: str,
) -> dict[str, Any]:
    if type(raw_site) is not dict:
        raise ViewingDirectionError("invalid_site", f"sites[{index}] must be an object.")
    site_id = _require_id(raw_site.get("site_id"), f"sites[{index}].site_id", _SITE_ID_RE)
    label = _optional_str(raw_site.get("label"), f"sites[{index}].label") or site_id
    observer_datum = _optional_str(raw_site.get("observer_datum"), f"sites[{index}].observer_datum", max_len=64) or default_datum

    # Access status is strictly preserved from input (e.g., site_shortlist.py) and NEVER modified by darkness.
    access_status_raw = raw_site.get("access_status", "unknown")
    if type(access_status_raw) is not str or access_status_raw not in VALID_ACCESS_STATUSES:
        raise ViewingDirectionError(
            "invalid_enum",
            f"sites[{index}].access_status must be one of: {', '.join(VALID_ACCESS_STATUSES)}.",
        )
    default_disp = {
        "verified_open": "eligible",
        "closed": "excluded",
        "unknown": "unresolved",
    }[access_status_raw]
    access_disp_raw = raw_site.get("access_disposition", default_disp)
    if type(access_disp_raw) is not str or access_disp_raw not in VALID_ACCESS_DISPOSITIONS:
        raise ViewingDirectionError(
            "invalid_enum",
            f"sites[{index}].access_disposition must be one of: {', '.join(VALID_ACCESS_DISPOSITIONS)}.",
        )
    access_reasons_raw = raw_site.get("access_reasons", [])
    if type(access_reasons_raw) is not list or any(type(r) is not str for r in access_reasons_raw):
        raise ViewingDirectionError("invalid_access", f"sites[{index}].access_reasons must be a list of strings.")
    access_reasons = list(access_reasons_raw)

    terrain_meta, terrain_sectors, sector_width, resolution_m, terrain_complete = _parse_terrain_layer(
        raw_site.get("terrain"),
        site_id=site_id,
        cutoff_dt=cutoff_dt,
        as_of_dt=as_of_dt,
        observer_datum=observer_datum,
    )
    buildings_meta, obstacles, building_cov_sectors, building_survey_covered = _parse_buildings_layer(
        raw_site.get("buildings"),
        site_id=site_id,
        cutoff_dt=cutoff_dt,
        as_of_dt=as_of_dt,
        observer_datum=observer_datum,
    )
    lighting_meta, lighting_sectors = _parse_lighting_layer(
        raw_site.get("lighting"),
        site_id=site_id,
        cutoff_dt=cutoff_dt,
        as_of_dt=as_of_dt,
        observer_datum=observer_datum,
    )

    # Collect all angular boundary azimuths for exact segment splitting.
    boundary_azimuths: set[float] = set()
    for s in terrain_sectors:
        boundary_azimuths.add(s["azimuth_min_deg"] % 360.0)
        boundary_azimuths.add(s["azimuth_max_deg"] % 360.0)
    for o in obstacles:
        boundary_azimuths.add(o["azimuth_min_deg"] % 360.0)
        boundary_azimuths.add(o["azimuth_max_deg"] % 360.0)
    for c in building_cov_sectors:
        boundary_azimuths.add(c["azimuth_min_deg"] % 360.0)
        boundary_azimuths.add(c["azimuth_max_deg"] % 360.0)
    for ls in lighting_sectors:
        boundary_azimuths.add(ls["azimuth_min_deg"] % 360.0)
        boundary_azimuths.add(ls["azimuth_max_deg"] % 360.0)

    raw_track = _parse_track(raw_site.get("track"), site_id)
    cropped_track, missing_track_gaps = _crop_track_to_interval(raw_track, event_start_dt, event_end_dt)

    segments: list[dict[str, Any]] = []
    for g_start, g_end in missing_track_gaps:
        empty_light = _evaluate_lighting_at(0.0, {"usable": False, "units": lighting_meta.get("units"), "gaps": ["missing_track"]}, [])
        segments.append(
            _build_segment(
                start_dt=g_start,
                end_dt=g_end,
                start_az=None,
                end_az=None,
                start_alt=None,
                end_alt=None,
                min_alt=None,
                max_alt=None,
                status="unknown",
                cause=None,
                gaps=["missing_track"],
                obs=None,
                lighting=empty_light,
                controlling_source=None,
                support="no-track",
            )
        )

    def eval_at(az: float, alt: float) -> tuple[str, str | None, list[str], str | None, dict[str, Any], dict[str, Any]]:
        obs = _evaluate_obstruction_at(
            az,
            terrain_meta=terrain_meta,
            terrain_sectors=terrain_sectors,
            buildings_meta=buildings_meta,
            obstacles=obstacles,
            building_coverage_sectors=building_cov_sectors,
            building_survey_covered=building_survey_covered,
        )
        light = _evaluate_lighting_at(az, lighting_meta, lighting_sectors)
        status, cause, gaps, ctrl = _classify_point(alt, obs, min_clearance_deg)
        return status, cause, gaps, ctrl, obs, light

    if len(cropped_track) == 1:
        dt0, az0, alt0 = cropped_track[0]
        status, cause, gaps, ctrl, obs, light = eval_at(az0, alt0)
        segments.append(
            _build_segment(
                start_dt=dt0,
                end_dt=dt0,
                start_az=az0,
                end_az=az0,
                start_alt=alt0,
                end_alt=alt0,
                min_alt=alt0,
                max_alt=alt0,
                status=status,
                cause=cause,
                gaps=gaps,
                obs=obs,
                lighting=light,
                controlling_source=ctrl,
                support="point-sample",
            )
        )
    elif len(cropped_track) >= 2:
        for i in range(len(cropped_track) - 1):
            dt0, az0, alt0 = cropped_track[i]
            dt1, az1, alt1 = cropped_track[i + 1]
            span_s = (dt1 - dt0).total_seconds()
            if span_s <= 0.0:
                continue

            # Split at every exact terrain/building/lighting sector boundary crossed on the shortest arc.
            fracs: list[float] = [0.0, 1.0]
            for b_az in boundary_azimuths:
                frac = _angle_frac_on_arc(az0, az1, b_az)
                if frac is not None:
                    fracs.append(frac)
            fracs.sort()
            dedup_fracs: list[float] = [fracs[0]]
            for f in fracs[1:]:
                if f - dedup_fracs[-1] > 1e-8:
                    dedup_fracs.append(f)
            if dedup_fracs[-1] < 1.0:
                dedup_fracs[-1] = 1.0

            used_boundary_split = len(dedup_fracs) > 2

            for j in range(len(dedup_fracs) - 1):
                fa, fb = dedup_fracs[j], dedup_fracs[j + 1]
                f_mid = (fa + fb) / 2.0
                az_mid = _interpolate_azimuth(az0, az1, f_mid)
                alt_mid = alt0 + f_mid * (alt1 - alt0)
                alt_a = alt0 + fa * (alt1 - alt0)
                alt_b = alt0 + fb * (alt1 - alt0)

                _, _, _, _, obs_mid, light_mid = eval_at(az_mid, alt_mid)

                # Inside a constant-obstruction sub-interval, split at exact altitude thresholds.
                sub_fracs: list[float] = [fa, fb]
                if obs_mid["terrain_covered"] and not obs_mid["blocking_gaps"] and abs(alt_b - alt_a) > _EPS:
                    thresholds: list[float] = [0.0]
                    for val in (
                        obs_mid["terrain_upper_deg"],
                        obs_mid["building_upper_deg"],
                        (obs_mid["effective_obstruction_deg"] + min_clearance_deg)
                        if (obs_mid["effective_obstruction_deg"] is not None and min_clearance_deg > 0.0)
                        else None,
                    ):
                        if val is not None:
                            thresholds.append(val)
                    for thresh in thresholds:
                        da = alt_a - thresh
                        db = alt_b - thresh
                        if (da < -_EPS and db > _EPS) or (da > _EPS and db < -_EPS):
                            f_cross = fa + (fb - fa) * (da / (da - db))
                            if fa + 1e-8 < f_cross < fb - 1e-8:
                                sub_fracs.append(f_cross)
                sub_fracs.sort()
                clean_sub: list[float] = [sub_fracs[0]]
                for sf in sub_fracs[1:]:
                    if sf - clean_sub[-1] > 1e-8:
                        clean_sub.append(sf)
                if clean_sub[-1] < fb:
                    clean_sub[-1] = fb

                used_thresh_split = len(clean_sub) > 2

                for k in range(len(clean_sub) - 1):
                    sa, sb = clean_sub[k], clean_sub[k + 1]
                    smid = (sa + sb) / 2.0
                    s_dt = dt0 + timedelta(seconds=span_s * sa)
                    e_dt = dt0 + timedelta(seconds=span_s * sb)
                    s_az = _interpolate_azimuth(az0, az1, sa)
                    e_az = _interpolate_azimuth(az0, az1, sb)
                    s_alt = alt0 + sa * (alt1 - alt0)
                    e_alt = alt0 + sb * (alt1 - alt0)
                    m_alt = alt0 + smid * (alt1 - alt0)
                    st, cause, gaps, ctrl, obs_s, light_s = eval_at(_interpolate_azimuth(az0, az1, smid), m_alt)
                    support = (
                        "interpolated-threshold"
                        if used_thresh_split
                        else ("sector-boundary-exact" if used_boundary_split else "track-sample")
                    )
                    segments.append(
                        _build_segment(
                            start_dt=s_dt,
                            end_dt=e_dt,
                            start_az=s_az,
                            end_az=e_az,
                            start_alt=s_alt,
                            end_alt=e_alt,
                            min_alt=min(s_alt, e_alt),
                            max_alt=max(s_alt, e_alt),
                            status=st,
                            cause=cause,
                            gaps=gaps,
                            obs=obs_s,
                            lighting=light_s,
                            controlling_source=ctrl,
                            support=support,
                        )
                    )

    merged_segments = _merge_adjacent_segments(segments)

    clear_intervals = [s for s in merged_segments if s["status"] == "clear"]
    obstructed_intervals = [s for s in merged_segments if s["status"] == "obstructed"]
    unknown_intervals = [s for s in merged_segments if s["status"] == "unknown"]

    dur_clear = round(sum(s["duration_seconds"] for s in clear_intervals), 3)
    dur_obstr = round(sum(s["duration_seconds"] for s in obstructed_intervals), 3)
    dur_unk = round(sum(s["duration_seconds"] for s in unknown_intervals), 3)
    dur_total = round(dur_clear + dur_obstr + dur_unk, 3)

    if not merged_segments or (not clear_intervals and not obstructed_intervals):
        overall_status = "unknown"
    elif clear_intervals and not obstructed_intervals and not unknown_intervals:
        overall_status = "clear"
    elif obstructed_intervals and not clear_intervals and not unknown_intervals:
        overall_status = "obstructed"
    elif clear_intervals:
        overall_status = "partial_clear"
    else:
        overall_status = "partial_obstructed"

    all_gaps = sorted(
        set(terrain_meta["gaps"])
        | set(buildings_meta["gaps"])
        | set(lighting_meta["gaps"])
        | {g for s in merged_segments for g in s["gaps"]}
    )
    if not cropped_track and "missing_track" not in all_gaps:
        all_gaps = sorted(set(all_gaps) | {"missing_track"})

    layer_kinds = {
        parent_evidence_kind,
        terrain_meta["evidence_kind"],
        buildings_meta["evidence_kind"],
        lighting_meta["evidence_kind"],
    }
    has_simulation = "simulation" in layer_kinds

    sector_profile = _build_sector_profile(
        terrain_meta=terrain_meta,
        terrain_sectors=terrain_sectors,
        buildings_meta=buildings_meta,
        obstacles=obstacles,
        building_coverage_sectors=building_cov_sectors,
        building_survey_covered=building_survey_covered,
        lighting_meta=lighting_meta,
        lighting_sectors=lighting_sectors,
    )

    cov_flags = [s["coverage"] for s in merged_segments]
    return {
        "site_id": site_id,
        "label": label,
        # Strictly separated access status from site_shortlist.py — NEVER modified by darkness or sky clearance.
        "access_status": access_status_raw,
        "access_disposition": access_disp_raw,
        "access_reasons": access_reasons,
        "access_note": "Access status is strictly independent; darkness and terrain clearance never prove legal access.",
        "darkness_cannot_prove_access": True,
        "overall_status": overall_status,
        "duration_totals_seconds": {
            "clear": dur_clear,
            "obstructed": dur_obstr,
            "unknown": dur_unk,
            "total": dur_total,
        },
        "segments": merged_segments,
        "clear_intervals": clear_intervals,
        "obstructed_intervals": obstructed_intervals,
        "unknown_intervals": unknown_intervals,
        "sector_profile": sector_profile,
        "angular_resolution": {
            "terrain_sector_width_deg": sector_width,
            "terrain_resolution_m": resolution_m,
            "terrain_vertical_datum": terrain_meta["vertical_datum"],
            "terrain_complete": terrain_complete,
            "observer_datum": observer_datum,
        },
        "coverage_summary": {
            "terrain_covered_any": any(c["terrain_covered"] for c in cov_flags),
            "terrain_covered_all": bool(cov_flags) and all(c["terrain_covered"] for c in cov_flags),
            "buildings_covered_any": any(c["buildings_covered"] for c in cov_flags),
            "buildings_covered_all": bool(cov_flags) and all(c["buildings_covered"] for c in cov_flags),
            "lighting_covered_any": any(c["lighting_covered"] for c in cov_flags),
            "lighting_covered_all": bool(cov_flags) and all(c["lighting_covered"] for c in cov_flags),
        },
        "layer_status": {
            "terrain": terrain_meta,
            "buildings": buildings_meta,
            "lighting": lighting_meta,
        },
        "missing_reasons": all_gaps,
        "evidence_kind": parent_evidence_kind,
        "has_simulation": has_simulation,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": False,
    }


def evaluate_sites_viewing_direction(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluate per-site terrain, building, and directional lighting against a target track."""
    if not isinstance(payload, Mapping):
        raise ViewingDirectionError("invalid_type", "Viewing direction payload must be a JSON object.")
    _check_no_private_coordinates(payload)

    allowed_keys = {
        "decision_cutoff_utc",
        "as_of_utc",
        "event_id",
        "target",
        "event_interval",
        "expected_datum",
        "observer_datum",
        "evidence_kind",
        "min_clearance_deg",
        "sites",
    }
    extra = sorted(set(payload.keys()) - allowed_keys)
    if extra:
        raise ViewingDirectionError("unexpected_field", f"Unexpected viewing direction field(s): {', '.join(extra)}.")

    if "decision_cutoff_utc" not in payload:
        raise ViewingDirectionError("missing_field", "'decision_cutoff_utc' is required.")
    cutoff_dt = _parse_utc(payload["decision_cutoff_utc"], "decision_cutoff_utc")
    as_of_dt = _parse_optional_utc(payload.get("as_of_utc"), "as_of_utc") or cutoff_dt

    event_id = _require_id(payload["event_id"], "event_id") if payload.get("event_id") is not None else None
    target = _optional_str(payload.get("target"), "target", max_len=96)
    default_datum = _optional_str(
        payload.get("observer_datum", payload.get("expected_datum")),
        "observer_datum",
        max_len=64,
    ) or REQUIRED_VERTICAL_DATUM

    evidence_kind = payload.get("evidence_kind", "unknown")
    if type(evidence_kind) is not str or evidence_kind not in EVIDENCE_KINDS:
        raise ViewingDirectionError(
            "invalid_enum",
            f"'evidence_kind' must be one of: {', '.join(EVIDENCE_KINDS)}.",
        )
    min_clearance_deg = _finite_number(payload.get("min_clearance_deg", 0.0), "min_clearance_deg", lo=0.0, hi=90.0)

    event_start_dt: datetime | None = None
    event_end_dt: datetime | None = None
    raw_interval = payload.get("event_interval")
    if raw_interval is not None:
        if type(raw_interval) is not dict:
            raise ViewingDirectionError("invalid_interval", "'event_interval' must be an object.")
        if "start_utc" not in raw_interval or "end_utc" not in raw_interval:
            raise ViewingDirectionError("missing_field", "'event_interval' requires start_utc and end_utc.")
        event_start_dt = _parse_utc(raw_interval["start_utc"], "event_interval.start_utc")
        event_end_dt = _parse_utc(raw_interval["end_utc"], "event_interval.end_utc")
        if event_start_dt > event_end_dt:
            raise ViewingDirectionError("invalid_interval", "'event_interval.end_utc' must be >= start_utc.")

    raw_sites = payload.get("sites")
    if type(raw_sites) is not list or not raw_sites or len(raw_sites) > _MAX_SITES:
        raise ViewingDirectionError(
            "invalid_sites",
            f"'sites' must be a non-empty list of 1 to {_MAX_SITES} candidate site objects.",
        )

    seen_ids: set[str] = set()
    evaluated_sites: list[dict[str, Any]] = []
    for idx, raw_site in enumerate(raw_sites):
        site_result = _evaluate_single_site(
            raw_site,
            index=idx,
            cutoff_dt=cutoff_dt,
            as_of_dt=as_of_dt,
            default_datum=default_datum,
            event_start_dt=event_start_dt,
            event_end_dt=event_end_dt,
            min_clearance_deg=min_clearance_deg,
            parent_evidence_kind=evidence_kind,
        )
        sid = site_result["site_id"]
        if sid in seen_ids:
            raise ViewingDirectionError("duplicate_site_id", f"Duplicate site_id '{sid}' in viewing direction request.")
        seen_ids.add(sid)
        evaluated_sites.append(site_result)

    cutoff_iso = _format_utc(cutoff_dt)
    as_of_iso = _format_utc(as_of_dt)
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": cutoff_iso,
        "decision_cutoff_local": to_st_johns_display(cutoff_iso),
        "as_of_utc": as_of_iso,
        "as_of_local": to_st_johns_display(as_of_iso),
        "event_id": event_id,
        "target": target,
        "event_interval": (
            {
                "start_utc": _format_utc(event_start_dt),
                "start_local": to_st_johns_display(_format_utc(event_start_dt)),
                "end_utc": _format_utc(event_end_dt),
                "end_local": to_st_johns_display(_format_utc(event_end_dt)),
            }
            if (event_start_dt is not None and event_end_dt is not None)
            else None
        ),
        "observer_datum": default_datum,
        "min_clearance_deg": min_clearance_deg,
        "evidence_kind": evidence_kind,
        "has_simulation": evidence_kind == "simulation" or any(s["has_simulation"] for s in evaluated_sites),
        "silent_fallback_permitted": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "sites": evaluated_sites,
    }
    rev_payload = {
        "schema_version": result["schema_version"],
        "decision_cutoff_utc": cutoff_iso,
        "as_of_utc": as_of_iso,
        "event_id": event_id,
        "target": target,
        "observer_datum": default_datum,
        "evidence_kind": evidence_kind,
        "sites": [
            {
                "site_id": s["site_id"],
                "access_status": s["access_status"],
                "access_disposition": s["access_disposition"],
                "overall_status": s["overall_status"],
                "duration_totals_seconds": s["duration_totals_seconds"],
                "missing_reasons": s["missing_reasons"],
            }
            for s in evaluated_sites
        ],
    }
    result["evaluation_revision"] = hashlib.sha256(canonical_json(rev_payload).encode("utf-8")).hexdigest()
    # Final defense-in-depth invariant check on serialized output.
    _check_no_private_coordinates(result)
    return result


def build_retained_site_viewing_input(site_id: str, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Lazy wrapper delegating to `retained_horizons.build_retained_site_viewing_input`.

    Kept lazy so importing `site_viewing_direction` never requires `numpy`.
    """
    from .retained_horizons import build_retained_site_viewing_input as _builder

    return _builder(site_id, **kwargs)


def build_retained_viewing_direction_payload(
    site_ids: Sequence[str], **kwargs: Any
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Lazy wrapper delegating to `retained_horizons.build_retained_viewing_direction_payload`."""
    from .retained_horizons import build_retained_viewing_direction_payload as _builder

    return _builder(site_ids, **kwargs)


def evaluate_retained_sites_viewing_direction(
    site_ids: Sequence[str], **kwargs: Any
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Lazy wrapper delegating to `retained_horizons.evaluate_retained_sites_viewing_direction`."""
    from .retained_horizons import evaluate_retained_sites_viewing_direction as _evaluator

    return _evaluator(site_ids, **kwargs)
