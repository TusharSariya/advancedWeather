"""Local round-trip routing using the #738 OSRM directed road-graph contract.

Computes separate departure, outbound drive, setup, observation, pack-up, and
return legs for each candidate site (from ``site_shortlist.py`` or explicit
redacted candidates) over a retained or simulated local directed road graph.

Enforces:
- ADR 0001: UTC joins, ``America/St_Johns`` local display, explicit release /
  receipt / valid / expiry timestamps, strict RFC 3339 / DST validation, and
  decision-cutoff freeze excluding late graph/edge updates.
- ADR 0002: traceable OSRM graph provenance/digest/attribution, explicit
  ``unavailable`` / ``stale`` / ``expired`` states, ZERO straight-line travel
  time fallback when road graph coverage is missing, clear distinction between
  retained and simulated evidence, and no uncalibrated probability claims.
- Per-leg cap and deadline enforcement: outbound drive cap, return drive cap,
  round-trip drive cap, and ``return_deadline_utc`` (including latest feasible
  finish computed backwards as
  ``return_deadline_utc - return_drive_seconds - packup_seconds``).
- Access preservation: a road never overrides ``excluded`` or ``unresolved``
  site access from ``site_shortlist.py`` (#836).
- Privacy invariant: raw private coordinate keys (``lat``, ``lon``, ``lng``,
  ``latitude``, ``longitude``, ``coordinates``, ``coord``, ``coords``, ``gps``)
  are rejected recursively in inputs and never emitted in outputs or audit
  metadata. Route geometry is preserved only for public-to-public legs using
  keyless ``[lon, lat]`` arrays (``geometry.points``) and/or
  ``encoded_polyline`` strings, never fabricated when absent.
"""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import heapq
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

from .observing_plan import (
    DISPLAY_TIMEZONE,
    PlanValidationError,
    _format_utc,
    canonical_json,
    parse_local_wall_time,
    parse_rfc3339_instant,
    to_st_johns_display,
)


SCHEMA_VERSION = "avalon-local-routing/v1"
GRAPH_SCHEMA_VERSION = "avalon-osrm-graph/v1"
DEFAULT_OSRM_REFERENCE_PATH = (
    Path(__file__).resolve().parents[4]
    / "docs/experiments/m5/693-acquisition/738-routing/reference.json"
)
DEFAULT_GRAPH_MAX_AGE_DAYS = 30
MAX_SNAP_M = 1500.0
MAX_GRAPH_BYTES = 2 * 1024 * 1024
MAX_PATH_HOPS = 128

PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"
VALID_EVIDENCE_MODES = ("retained", "simulation")
VALID_ROUTE_STATUSES = ("routed", "excluded", "unavailable")
VALID_SITE_KINDS = ("home", "custom", "public")
VALID_DISPOSITIONS = ("eligible", "excluded", "unresolved")
VALID_ACCESS_STATUSES = ("verified_open", "closed", "unknown")

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_FORBIDDEN_COORDINATE_KEYS = frozenset(
    {"lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps"}
)


class RoutingValidationError(ValueError):
    """Raised when local routing inputs violate schema, time, or privacy invariants."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _normalize_site_id(value: str) -> str:
    cleaned = value.strip().lower().replace("\u2019", "").replace("'", "")
    return _SLUG_RE.sub("-", cleaned).strip("-")


def _check_no_private_coordinates(value: Any, path: str = "") -> None:
    if isinstance(value, list):
        for idx, item in enumerate(value):
            _check_no_private_coordinates(item, f"{path}[{idx}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and key.lower() in _FORBIDDEN_COORDINATE_KEYS:
                raise RoutingValidationError(
                    "private_coordinates_forbidden",
                    f"Private coordinate field '{path}{key}' must not appear in routing input or output.",
                )
            _check_no_private_coordinates(item, f"{path}{key}.")


def _parse_utc(value: Any, label: str) -> datetime:
    if type(value) is not str:
        raise RoutingValidationError("invalid_timestamp", f"'{label}' must be an RFC 3339 string with offset.")
    stripped = value.strip()
    try:
        return parse_rfc3339_instant(stripped, label)
    except PlanValidationError as exc:
        try:
            parse_local_wall_time(stripped, DISPLAY_TIMEZONE, label=label)
        except PlanValidationError as wall_exc:
            raise RoutingValidationError(wall_exc.code, wall_exc.message) from wall_exc
        raise RoutingValidationError(exc.code, exc.message) from exc


def _require_nonempty_str(value: Any, label: str, *, max_len: int = 128) -> str:
    if type(value) is not str:
        raise RoutingValidationError("invalid_string", f"'{label}' must be a string.")
    trimmed = value.strip()
    if not trimmed or len(trimmed) > max_len:
        raise RoutingValidationError("invalid_string", f"'{label}' must be a bounded non-empty string.")
    return trimmed


def _require_id(value: Any, label: str) -> str:
    raw = _require_nonempty_str(value, label, max_len=96)
    if not _ID_RE.fullmatch(raw):
        raise RoutingValidationError("invalid_id", f"'{label}' contains unsupported characters.")
    return raw


def _require_duration(value: Any, label: str, *, positive: bool = False) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise RoutingValidationError("invalid_duration", f"'{label}' must be a finite number of seconds.")
    if positive and value <= 0:
        raise RoutingValidationError("invalid_duration", f"'{label}' must be > 0 seconds.")
    if not positive and value < 0:
        raise RoutingValidationError("invalid_duration", f"'{label}' must be >= 0 seconds.")
    return float(value)


def _require_optional_duration(value: Any, label: str, *, positive: bool = False) -> float | None:
    if value is None:
        return None
    return _require_duration(value, label, positive=positive)


def _round_seconds(value: float) -> int | float:
    rounded = round(value, 3)
    if rounded.is_integer():
        return int(rounded)
    return rounded


def _round_meters(value: float) -> int | float:
    rounded = round(value, 1)
    if rounded.is_integer():
        return int(rounded)
    return rounded


def _time_display(dt: datetime) -> dict[str, Any]:
    iso = _format_utc(dt)
    return to_st_johns_display(iso)


def _validate_geometry(raw: Any, label: str) -> dict[str, Any] | None:
    """Validate optional public road polyline geometry without forbidden coordinate keys."""
    if raw is None:
        return None
    if type(raw) is not dict:
        raise RoutingValidationError("invalid_geometry", f"'{label}' must be an object or null.")
    _check_no_private_coordinates(raw, f"{label}.")
    allowed = {"geometry_kind", "points", "encoded_polyline", "lon_lat_order", "point_count"}
    extra = sorted(set(raw.keys()) - allowed)
    if extra:
        raise RoutingValidationError(
            "unexpected_field",
            f"Unexpected geometry field(s) at '{label}': {', '.join(extra)}.",
        )
    points_raw = raw.get("points")
    encoded = raw.get("encoded_polyline")
    points: list[list[float]] | None = None
    if points_raw is not None:
        if type(points_raw) is not list or len(points_raw) < 2:
            raise RoutingValidationError(
                "invalid_geometry",
                f"'{label}.points' must be a list of at least 2 [lon, lat] pairs.",
            )
        points = []
        for idx, pt in enumerate(points_raw):
            if (
                type(pt) is not list
                or len(pt) != 2
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in pt)
            ):
                raise RoutingValidationError(
                    "invalid_geometry",
                    f"'{label}.points[{idx}]' must be a finite [lon, lat] pair.",
                )
            lon, lat = float(pt[0]), float(pt[1])
            if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
                raise RoutingValidationError(
                    "invalid_geometry",
                    f"'{label}.points[{idx}]' is outside valid lon/lat bounds.",
                )
            points.append([lon, lat])
    if encoded is not None:
        if type(encoded) is not str or not encoded.strip():
            raise RoutingValidationError(
                "invalid_geometry",
                f"'{label}.encoded_polyline' must be a non-empty string.",
            )
        encoded = encoded.strip()
    if points is None and encoded is None:
        raise RoutingValidationError(
            "invalid_geometry",
            f"'{label}' must include 'points' or 'encoded_polyline'.",
        )
    return {
        "geometry_kind": str(raw.get("geometry_kind") or "public-road-linestring"),
        "lon_lat_order": True,
        "point_count": len(points) if points is not None else None,
        "points": points,
        "encoded_polyline": encoded,
    }


def _validate_snap_offsets(raw: Any, label: str) -> list[float] | None:
    if raw is None:
        return None
    if type(raw) is not list or len(raw) != 2:
        raise RoutingValidationError("invalid_snap_offsets", f"'{label}' must be a 2-element list.")
    offsets: list[float] = []
    for idx, val in enumerate(raw):
        if type(val) not in (int, float) or not math.isfinite(val) or val < 0:
            raise RoutingValidationError("invalid_snap_offsets", f"'{label}[{idx}]' must be a finite number >= 0.")
        if val > MAX_SNAP_M:
            raise RoutingValidationError(
                "snap_offset_exceeded",
                f"'{label}[{idx}]' ({val} m) exceeds MAX_SNAP_M ({MAX_SNAP_M} m).",
            )
        offsets.append(float(val))
    return offsets


def _normalize_edge(
    raw: Any,
    index: int,
    *,
    default_mode: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate one directed road edge.

    Returns ``(edge, unusable_reason)``. If ``duration_seconds`` is ``None`` or
    missing (e.g. OSRM returned null for an unreachable pair), returns
    ``(None, 'missing_road_graph_coverage')`` rather than fabricating a duration.
    """
    if type(raw) is not dict:
        return None, "graph_invalid"
    _check_no_private_coordinates(raw, f"graph.edges[{index}].")
    from_raw = raw.get("from_site")
    to_raw = raw.get("to_site")
    if type(from_raw) is not str or type(to_raw) is not str:
        return None, "graph_invalid"
    from_site = _normalize_site_id(from_raw)
    to_site = _normalize_site_id(to_raw)
    if not from_site or not to_site:
        return None, "graph_invalid"
    edge_id = str(raw.get("edge_id") or f"{from_site}->{to_site}")

    duration_raw = raw.get("duration_seconds")
    distance_raw = raw.get("distance_meters")
    if duration_raw is None or distance_raw is None:
        return None, "missing_road_graph_coverage"
    if (
        type(duration_raw) not in (int, float)
        or not math.isfinite(duration_raw)
        or duration_raw <= 0
    ):
        return None, "invalid_edge_metric"
    if (
        type(distance_raw) not in (int, float)
        or not math.isfinite(distance_raw)
        or distance_raw < 0
    ):
        return None, "invalid_edge_metric"

    snap_offsets = None
    if raw.get("snap_offsets_m") is not None:
        try:
            snap_offsets = _validate_snap_offsets(raw["snap_offsets_m"], f"graph.edges[{index}].snap_offsets_m")
        except RoutingValidationError as exc:
            return None, exc.code

    geometry = None
    if raw.get("geometry") is not None:
        try:
            geometry = _validate_geometry(raw["geometry"], f"graph.edges[{index}].geometry")
        except RoutingValidationError as exc:
            return None, exc.code

    # Optional ADR 0001 temporal evidence for edge availability/closures.
    released_dt = None
    received_dt = None
    valid_from_dt = None
    valid_through_dt = None
    expires_dt = None
    temporal_invalid = False
    for key, target in (
        ("released_at", "released"),
        ("received_at", "received"),
        ("valid_from", "valid_from"),
        ("valid_through", "valid_through"),
        ("expires_at", "expires"),
    ):
        val = raw.get(key)
        if val is None:
            continue
        try:
            parsed = _parse_utc(val, f"graph.edges[{index}].{key}")
        except RoutingValidationError:
            temporal_invalid = True
            break
        if target == "released":
            released_dt = parsed
        elif target == "received":
            received_dt = parsed
        elif target == "valid_from":
            valid_from_dt = parsed
        elif target == "valid_through":
            valid_through_dt = parsed
        else:
            expires_dt = parsed
    if temporal_invalid:
        return None, "invalid_route_evidence"
    if released_dt and received_dt and released_dt > received_dt:
        return None, "invalid_route_evidence"
    if valid_from_dt and valid_through_dt and valid_from_dt > valid_through_dt:
        return None, "invalid_route_evidence"
    if received_dt and expires_dt and received_dt > expires_dt:
        return None, "invalid_route_evidence"

    closures: list[tuple[datetime, datetime, str]] = []
    closures_raw = raw.get("closures", [])
    if type(closures_raw) is not list:
        return None, "invalid_route_evidence"
    for c_idx, c in enumerate(closures_raw):
        if type(c) is not dict:
            return None, "invalid_route_evidence"
        try:
            c_start = _parse_utc(c.get("start_utc"), f"graph.edges[{index}].closures[{c_idx}].start_utc")
            c_end = _parse_utc(c.get("end_utc"), f"graph.edges[{index}].closures[{c_idx}].end_utc")
        except RoutingValidationError:
            return None, "invalid_route_evidence"
        if c_start >= c_end:
            return None, "invalid_route_evidence"
        closures.append((c_start, c_end, str(c.get("reason") or "segment_closed")))

    edge_mode = raw.get("evidence_mode", default_mode)
    if edge_mode not in VALID_EVIDENCE_MODES:
        edge_mode = default_mode

    return {
        "edge_id": edge_id,
        "from_site": from_site,
        "to_site": to_site,
        "duration_seconds": float(duration_raw),
        "distance_meters": float(distance_raw),
        "snap_offsets_m": snap_offsets,
        "geometry": geometry,
        "evidence_mode": edge_mode,
        "released_dt": released_dt,
        "received_dt": received_dt,
        "valid_from_dt": valid_from_dt,
        "valid_through_dt": valid_through_dt,
        "expires_dt": expires_dt,
        "closures": closures,
    }, None


def _parse_reference_json_as_graph(
    data: dict[str, Any],
    *,
    source_label: str,
    max_age_days: float | None = None,
) -> dict[str, Any]:
    """Convert a #738 OSRM reference JSON object into a normalized graph dict."""
    _check_no_private_coordinates(data, "reference.")
    edition = _require_nonempty_str(data.get("source_edition"), "reference.source_edition")
    attribution = _require_nonempty_str(data.get("attribution"), "reference.attribution")
    if "openstreetmap" not in attribution.lower():
        raise RoutingValidationError(
            "missing_attribution",
            "OSRM reference attribution must credit OpenStreetMap contributors (ODbL 1.0).",
        )
    replication_dt = _parse_utc(data.get("pbf_replication_utc"), "reference.pbf_replication_utc")
    raw_legs = data.get("legs")
    if type(raw_legs) is not list or not raw_legs:
        raise RoutingValidationError("graph_invalid", "OSRM reference must contain a non-empty 'legs' list.")
    edges: list[dict[str, Any]] = []
    for idx, leg in enumerate(raw_legs):
        if type(leg) is not dict:
            raise RoutingValidationError("graph_invalid", f"reference.legs[{idx}] must be an object.")
        origin_raw = _require_nonempty_str(leg.get("origin"), f"reference.legs[{idx}].origin")
        dest_raw = _require_nonempty_str(leg.get("destination"), f"reference.legs[{idx}].destination")
        from_id = _normalize_site_id(origin_raw)
        to_id = _normalize_site_id(dest_raw)
        route_dur = leg.get("route_duration_s")
        route_dist = leg.get("route_distance_m")
        table_dur = leg.get("table_duration_s")
        table_dist = leg.get("table_distance_m")
        # Require positive finite durations/distances matching #738 contract.
        if (
            route_dur is None
            or route_dist is None
            or table_dur is None
            or table_dist is None
        ):
            raise RoutingValidationError(
                "missing_road_graph_coverage",
                f"reference.legs[{idx}] contains null duration or distance.",
            )
        r_dur = _require_duration(route_dur, f"reference.legs[{idx}].route_duration_s", positive=True)
        r_dist = _require_duration(route_dist, f"reference.legs[{idx}].route_distance_m", positive=True)
        _require_duration(table_dur, f"reference.legs[{idx}].table_duration_s", positive=True)
        _require_duration(table_dist, f"reference.legs[{idx}].table_distance_m", positive=True)
        snaps = _validate_snap_offsets(leg.get("snap_offsets_m"), f"reference.legs[{idx}].snap_offsets_m")
        edges.append(
            {
                "edge_id": f"738:{from_id}:{to_id}",
                "from_site": from_id,
                "to_site": to_id,
                "duration_seconds": r_dur,
                "distance_meters": r_dist,
                "snap_offsets_m": snaps,
                "geometry": None,  # #738 summary used overview=false
                "evidence_mode": "retained",
            }
        )
    digest = hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()
    return {
        "schema_version": GRAPH_SCHEMA_VERSION,
        "graph_id": f"osrm6-mld:{edition}",
        "source_edition": edition,
        "source_label": source_label,
        "attribution": attribution,
        "licence": "ODbL 1.0",
        "pbf_replication_utc": _format_utc(replication_dt),
        "received_utc": data.get("received_utc"),
        "expires_utc": data.get("expires_utc"),
        "max_age_days": max_age_days if max_age_days is not None else data.get("max_age_days", DEFAULT_GRAPH_MAX_AGE_DAYS),
        "algorithm": data.get("algorithm", "MLD"),
        "engine": data.get("engine", "osrm-backend@v6.0.0"),
        "manifest_sha256": digest,
        "evidence_mode": "retained",
        "data_kind": "static_osrm_model",
        "geometry_note": "Summary #738 reference used overview=false; geometry unavailable without OSRM polyline export.",
        "edges": edges,
    }


def load_osrm_reference(path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate a local #738 OSRM reference JSON or graph snapshot file.

    Never falls back silently to another file when the path is missing, corrupt,
    or a symlink.
    """
    file_path = Path(path) if path is not None else DEFAULT_OSRM_REFERENCE_PATH
    if file_path.is_symlink():
        raise RoutingValidationError("graph_symlink_forbidden", "OSRM reference path must not be a symlink.")
    if not file_path.exists():
        raise RoutingValidationError("graph_file_missing", f"OSRM reference file not found: {file_path.name}.")
    if not file_path.is_file():
        raise RoutingValidationError("graph_invalid", "OSRM reference path is not a regular file.")
    if file_path.stat().st_size > MAX_GRAPH_BYTES:
        raise RoutingValidationError("graph_too_large", "OSRM reference exceeds maximum allowed size.")
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise RoutingValidationError("graph_invalid", f"Could not parse OSRM reference: {exc}") from exc
    if type(data) is not dict:
        raise RoutingValidationError("graph_invalid", "OSRM reference root must be a JSON object.")
    if data.get("schema_version") == GRAPH_SCHEMA_VERSION:
        _check_no_private_coordinates(data, "graph.")
        return deepcopy(data)
    return _parse_reference_json_as_graph(data, source_label=file_path.name)


def _evaluate_graph(
    raw_graph: dict[str, Any] | None,
    *,
    reference_path: str | Path | None,
    decision_dt: datetime,
    as_of_dt: datetime,
    return_deadline_dt: datetime,
    expected_manifest_sha256: str | None,
    max_age_days_override: float | None,
) -> dict[str, Any]:
    """Load, validate, verify digest/freshness/cutoff, and index directed edges."""
    if raw_graph is None:
        try:
            graph_doc = load_osrm_reference(reference_path)
        except RoutingValidationError as exc:
            return {
                "graph_status": "unavailable",
                "unavailable_reasons": [exc.code],
                "provenance": {
                    "graph_id": None,
                    "source_edition": None,
                    "attribution": None,
                    "licence": None,
                    "pbf_replication_utc": None,
                    "received_utc": None,
                    "expires_utc": None,
                    "manifest_sha256": None,
                    "algorithm": None,
                    "engine": None,
                    "evidence_mode": "unknown",
                    "data_kind": "unavailable",
                    "geometry_note": None,
                },
                "edges_by_from": {},
                "rejected_edges": [],
                "late_edges_excluded": [],
            }
    else:
        if type(raw_graph) is not dict:
            return _unavailable_graph("graph_invalid")
        try:
            _check_no_private_coordinates(raw_graph, "graph.")
        except RoutingValidationError:
            raise
        if "legs" in raw_graph and raw_graph.get("schema_version") != GRAPH_SCHEMA_VERSION:
            try:
                graph_doc = _parse_reference_json_as_graph(
                    raw_graph,
                    source_label="caller_reference",
                    max_age_days=max_age_days_override,
                )
            except RoutingValidationError as exc:
                return _unavailable_graph(exc.code)
        elif raw_graph.get("schema_version") == GRAPH_SCHEMA_VERSION:
            graph_doc = deepcopy(raw_graph)
        else:
            return _unavailable_graph("graph_schema_mismatch")

    reasons: list[str] = []
    try:
        edition = _require_nonempty_str(graph_doc.get("source_edition"), "graph.source_edition")
        attribution = _require_nonempty_str(graph_doc.get("attribution"), "graph.attribution")
        replication_dt = _parse_utc(graph_doc.get("pbf_replication_utc"), "graph.pbf_replication_utc")
    except RoutingValidationError as exc:
        return _unavailable_graph(exc.code)

    evidence_mode = graph_doc.get("evidence_mode", "retained")
    if evidence_mode not in VALID_EVIDENCE_MODES:
        return _unavailable_graph("invalid_evidence_mode")

    manifest_sha = graph_doc.get("manifest_sha256")
    if manifest_sha is not None:
        if type(manifest_sha) is not str or not _SHA256_RE.fullmatch(manifest_sha):
            reasons.append("graph_corrupt_digest")
            manifest_sha = None
    if expected_manifest_sha256 is not None:
        if manifest_sha is None or manifest_sha != expected_manifest_sha256:
            reasons.append("graph_corrupt_digest")

    received_iso = None
    if graph_doc.get("received_utc") is not None:
        try:
            received_dt = _parse_utc(graph_doc["received_utc"], "graph.received_utc")
            received_iso = _format_utc(received_dt)
            if received_dt > decision_dt:
                reasons.append("graph_after_cutoff")
        except RoutingValidationError:
            reasons.append("graph_invalid")

    expires_iso = None
    if graph_doc.get("expires_utc") is not None:
        try:
            expires_dt = _parse_utc(graph_doc["expires_utc"], "graph.expires_utc")
            expires_iso = _format_utc(expires_dt)
            if expires_dt <= as_of_dt or expires_dt < return_deadline_dt:
                reasons.append("graph_expired")
        except RoutingValidationError:
            reasons.append("graph_invalid")

    max_age_val = (
        max_age_days_override
        if max_age_days_override is not None
        else graph_doc.get("max_age_days", DEFAULT_GRAPH_MAX_AGE_DAYS)
    )
    if type(max_age_val) not in (int, float) or not math.isfinite(max_age_val) or max_age_val <= 0:
        reasons.append("graph_invalid")
    else:
        if as_of_dt - replication_dt > timedelta(days=float(max_age_val)):
            reasons.append("graph_stale")

    if replication_dt > decision_dt:
        reasons.append("graph_after_cutoff")

    provenance = {
        "graph_id": str(graph_doc.get("graph_id") or f"osrm6-mld:{edition}"),
        "source_edition": edition,
        "attribution": attribution,
        "licence": graph_doc.get("licence", "ODbL 1.0" if "openstreetmap" in attribution.lower() else None),
        "pbf_replication_utc": _format_utc(replication_dt),
        "pbf_replication_local": _time_display(replication_dt),
        "received_utc": received_iso,
        "expires_utc": expires_iso,
        "max_age_days": max_age_val if type(max_age_val) in (int, float) and math.isfinite(max_age_val) else None,
        "manifest_sha256": manifest_sha,
        "algorithm": graph_doc.get("algorithm"),
        "engine": graph_doc.get("engine"),
        "evidence_mode": evidence_mode,
        "data_kind": graph_doc.get("data_kind", "static_osrm_model"),
        "geometry_note": graph_doc.get("geometry_note"),
    }

    if reasons:
        status = (
            "expired" if "graph_expired" in reasons
            else ("stale" if "graph_stale" in reasons and len(reasons) == 1 else "unavailable")
        )
        return {
            "graph_status": status,
            "unavailable_reasons": sorted(set(reasons)),
            "provenance": provenance,
            "edges_by_from": {},
            "rejected_edges": [],
            "late_edges_excluded": [],
        }

    raw_edges = graph_doc.get("edges")
    if type(raw_edges) is not list:
        return {
            "graph_status": "unavailable",
            "unavailable_reasons": ["graph_invalid"],
            "provenance": provenance,
            "edges_by_from": {},
            "rejected_edges": [],
            "late_edges_excluded": [],
        }

    edges_by_from: dict[str, list[dict[str, Any]]] = defaultdict(list)
    rejected_edges: list[dict[str, str]] = []
    late_edges: list[str] = []

    for idx, raw_edge in enumerate(raw_edges):
        edge, err_code = _normalize_edge(raw_edge, idx, default_mode=evidence_mode)
        if err_code is not None or edge is None:
            rejected_edges.append({"index": str(idx), "reason": err_code or "graph_invalid"})
            continue
        # ADR 0001 decision-cutoff freeze for edge status evidence.
        if (edge["released_dt"] is not None and edge["released_dt"] > decision_dt) or (
            edge["received_dt"] is not None and edge["received_dt"] > decision_dt
        ):
            late_edges.append(edge["edge_id"])
            continue
        edges_by_from[edge["from_site"]].append(edge)

    return {
        "graph_status": "ready",
        "unavailable_reasons": [],
        "provenance": provenance,
        "edges_by_from": dict(edges_by_from),
        "rejected_edges": rejected_edges,
        "late_edges_excluded": sorted(set(late_edges)),
    }


def _unavailable_graph(code: str) -> dict[str, Any]:
    return {
        "graph_status": "unavailable",
        "unavailable_reasons": [code],
        "provenance": {
            "graph_id": None,
            "source_edition": None,
            "attribution": None,
            "licence": None,
            "pbf_replication_utc": None,
            "received_utc": None,
            "expires_utc": None,
            "manifest_sha256": None,
            "algorithm": None,
            "engine": None,
            "evidence_mode": "unknown",
            "data_kind": "unavailable",
            "geometry_note": None,
        },
        "edges_by_from": {},
        "rejected_edges": [],
        "late_edges_excluded": [],
    }


def _edge_temporal_issue(
    edge: dict[str, Any],
    *,
    enter_dt: datetime,
    exit_dt: datetime,
    as_of_dt: datetime,
) -> str | None:
    if edge["expires_dt"] is not None and (edge["expires_dt"] < exit_dt or edge["expires_dt"] < as_of_dt):
        return "stale_route_evidence"
    if edge["valid_from_dt"] is not None and enter_dt < edge["valid_from_dt"]:
        return "stale_route_evidence"
    if edge["valid_through_dt"] is not None and exit_dt > edge["valid_through_dt"]:
        return "stale_route_evidence"
    for c_start, c_end, _ in edge["closures"]:
        if enter_dt < c_end and c_start < exit_dt:
            return "segment_closed"
    return None


def _combine_geometry(
    edges: list[dict[str, Any]],
    *,
    redact: bool,
) -> tuple[dict[str, Any] | None, str]:
    if redact:
        return None, "redacted_private_endpoint"
    if not edges:
        return None, "unavailable"
    if all(e["geometry"] is not None and e["geometry"]["points"] is not None for e in edges):
        merged: list[list[float]] = []
        for idx, edge in enumerate(edges):
            pts = edge["geometry"]["points"]
            if idx > 0 and merged and pts and merged[-1] == pts[0]:
                merged.extend(pts[1:])
            else:
                merged.extend(pts)
        encoded = edges[0]["geometry"]["encoded_polyline"] if len(edges) == 1 else None
        return (
            {
                "geometry_kind": "public-road-linestring",
                "lon_lat_order": True,
                "point_count": len(merged),
                "points": merged,
                "encoded_polyline": encoded,
            },
            "available",
        )
    if len(edges) == 1 and edges[0]["geometry"] is not None:
        return deepcopy(edges[0]["geometry"]), "available_encoded_only"
    return None, "unavailable_in_summary_reference"


def _find_directed_leg(
    graph_info: dict[str, Any],
    *,
    from_site: str,
    to_site: str,
    depart_dt: datetime,
    as_of_dt: datetime,
    redact_geometry: bool,
    direction: str,
    check_closures: bool = True,
) -> tuple[dict[str, Any] | None, str | None]:
    """Find the shortest valid directed path using Dijkstra.

    NEVER falls back to straight-line / haversine distance when coverage is
    missing. Returns ``(leg_dict, None)`` or ``(None, reason_code)``.
    """
    if graph_info["graph_status"] != "ready":
        reasons = graph_info["unavailable_reasons"]
        return None, reasons[0] if reasons else "graph_unavailable"

    edges_by_from = graph_info["edges_by_from"]
    if from_site not in edges_by_from:
        # Surface late-edge status explicitly if an edge was excluded only by cutoff.
        return None, "missing_road_graph_coverage"

    # Dijkstra over (total_duration_s, edge_id_tuple, current_node, edge_list)
    heap: list[tuple[float, tuple[str, ...], str, list[dict[str, Any]]]] = [
        (0.0, (), from_site, [])
    ]
    best_seen: dict[str, float] = {from_site: 0.0}
    blocking_reasons: set[str] = set()

    while heap:
        elapsed, path_ids, node, path_edges = heapq.heappop(heap)
        if node == to_site:
            if not path_edges:
                return None, "missing_road_graph_coverage"
            total_dist = sum(e["distance_meters"] for e in path_edges)
            arrive_dt = depart_dt + timedelta(seconds=elapsed)
            geom, geom_status = _combine_geometry(path_edges, redact=redact_geometry)
            snaps = (
                path_edges[0]["snap_offsets_m"]
                if len(path_edges) == 1
                else [
                    path_edges[0]["snap_offsets_m"][0] if path_edges[0]["snap_offsets_m"] else None,
                    path_edges[-1]["snap_offsets_m"][1] if path_edges[-1]["snap_offsets_m"] else None,
                ]
            )
            if snaps == [None, None]:
                snaps = None
            leg_mode = (
                "simulation"
                if any(e["evidence_mode"] == "simulation" for e in path_edges)
                else "retained"
            )
            return (
                {
                    "direction": direction,
                    "from_site": from_site,
                    "to_site": to_site,
                    "status": "routed",
                    "straight_line_fallback_used": False,
                    "duration_seconds": _round_seconds(elapsed),
                    "distance_meters": _round_meters(total_dist),
                    "depart_utc": _format_utc(depart_dt),
                    "depart_local": _time_display(depart_dt),
                    "arrive_utc": _format_utc(arrive_dt),
                    "arrive_local": _time_display(arrive_dt),
                    "edge_ids": [e["edge_id"] for e in path_edges],
                    "hop_count": len(path_edges),
                    "snap_offsets_m": snaps,
                    "geometry_status": geom_status,
                    "geometry": geom,
                    "evidence_mode": leg_mode,
                    "simulated": leg_mode == "simulation",
                    "graph_id": graph_info["provenance"]["graph_id"],
                    "source_edition": graph_info["provenance"]["source_edition"],
                    "attribution": graph_info["provenance"]["attribution"],
                },
                None,
            )
        if elapsed > best_seen.get(node, math.inf):
            continue
        if len(path_edges) >= MAX_PATH_HOPS:
            continue
        enter_dt = depart_dt + timedelta(seconds=elapsed)
        for edge in edges_by_from.get(node, []):
            next_node = edge["to_site"]
            if any(e["from_site"] == next_node for e in path_edges):
                continue
            exit_dt = enter_dt + timedelta(seconds=edge["duration_seconds"])
            issue = _edge_temporal_issue(edge, enter_dt=enter_dt, exit_dt=exit_dt, as_of_dt=as_of_dt)
            if issue == "segment_closed" and not check_closures:
                issue = None
            if issue is not None:
                blocking_reasons.add(issue)
                continue
            new_elapsed = elapsed + edge["duration_seconds"]
            if new_elapsed < best_seen.get(next_node, math.inf):
                best_seen[next_node] = new_elapsed
                heapq.heappush(heap, (new_elapsed, path_ids + (edge["edge_id"],), next_node, path_edges + [edge]))

    if "segment_closed" in blocking_reasons:
        return None, "segment_closed"
    if "stale_route_evidence" in blocking_reasons:
        return None, "stale_route_evidence"
    return None, "missing_road_graph_coverage"


def _extract_candidates(request: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract redacted candidates from a #836 shortlist or explicit candidate list."""
    shortlist = request.get("shortlist")
    explicit = request.get("candidates")
    if shortlist is None and explicit is None:
        raise RoutingValidationError(
            "missing_field",
            "Either 'shortlist' (from site_shortlist.py) or 'candidates' is required.",
        )

    items: list[dict[str, Any]] = []
    if shortlist is not None:
        if type(shortlist) is not dict:
            raise RoutingValidationError("invalid_shortlist", "'shortlist' must be an object.")
        _check_no_private_coordinates(shortlist, "shortlist.")
        for bucket, default_disp in (
            ("eligible", "eligible"),
            ("excluded", "excluded"),
            ("unresolved", "unresolved"),
        ):
            entries = shortlist.get(bucket, [])
            if type(entries) is not list:
                raise RoutingValidationError("invalid_shortlist", f"shortlist.{bucket} must be a list.")
            for entry in entries:
                if type(entry) is not dict:
                    raise RoutingValidationError("invalid_shortlist", f"shortlist.{bucket} entries must be objects.")
                sid = _normalize_site_id(_require_id(entry.get("site_id"), f"shortlist.{bucket}.site_id"))
                items.append(
                    {
                        "site_id": sid,
                        "label": _require_nonempty_str(entry.get("label", sid), f"shortlist.{bucket}.label"),
                        "kind": entry.get("kind", "public"),
                        "access_disposition": entry.get("disposition", default_disp),
                        "access_status": entry.get("access_status", "unknown"),
                        "access_reasons": list(entry.get("reasons", [])),
                        "access_evidence_mode": entry.get("evidence_mode", "unknown"),
                        "spatial_ref": entry.get("spatial_ref"),
                        "private_endpoint": entry.get("kind", "public") in ("home", "custom"),
                    }
                )

    if explicit is not None:
        if type(explicit) is not list:
            raise RoutingValidationError("invalid_candidates", "'candidates' must be a list.")
        for idx, entry in enumerate(explicit):
            if type(entry) is not dict:
                raise RoutingValidationError("invalid_candidates", f"candidates[{idx}] must be an object.")
            _check_no_private_coordinates(entry, f"candidates[{idx}].")
            sid = _normalize_site_id(_require_id(entry.get("site_id"), f"candidates[{idx}].site_id"))
            kind = entry.get("kind", "public")
            if kind not in VALID_SITE_KINDS:
                raise RoutingValidationError("invalid_site_kind", f"Invalid kind '{kind}' at candidates[{idx}].")
            disp = entry.get("access_disposition", entry.get("disposition", "unresolved"))
            if disp not in VALID_DISPOSITIONS:
                raise RoutingValidationError("invalid_disposition", f"Invalid access disposition '{disp}'.")
            astat = entry.get("access_status", "unknown")
            if astat not in VALID_ACCESS_STATUSES:
                raise RoutingValidationError("invalid_access_status", f"Invalid access status '{astat}'.")
            access_reasons = entry.get("access_reasons", entry.get("reasons", []))
            if type(access_reasons) is not list or any(type(r) is not str for r in access_reasons):
                raise RoutingValidationError("invalid_reasons", f"candidates[{idx}].access_reasons must be strings.")
            items.append(
                {
                    "site_id": sid,
                    "label": _require_nonempty_str(entry.get("label", sid), f"candidates[{idx}].label"),
                    "kind": kind,
                    "access_disposition": disp,
                    "access_status": astat,
                    "access_reasons": list(access_reasons),
                    "access_evidence_mode": entry.get("access_evidence_mode", "unknown"),
                    "spatial_ref": entry.get("spatial_ref"),
                    "private_endpoint": bool(entry.get("private_endpoint", kind in ("home", "custom"))),
                }
            )

    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in items:
        if item["site_id"] in seen:
            continue
        seen.add(item["site_id"])
        deduped.append(item)
    return deduped


def _build_schedule(
    *,
    departure_dt: datetime,
    outbound_drive_s: float,
    setup_s: float,
    packup_s: float,
    return_drive_s: float,
    return_deadline_dt: datetime,
    desired_observing_s: float | None,
) -> dict[str, Any]:
    arrival_dt = departure_dt + timedelta(seconds=outbound_drive_s)
    obs_start_dt = arrival_dt + timedelta(seconds=setup_s)
    latest_finish_dt = return_deadline_dt - timedelta(seconds=return_drive_s + packup_s)
    max_feasible_obs_s = max(0.0, (latest_finish_dt - obs_start_dt).total_seconds())

    if desired_observing_s is not None:
        obs_end_dt = obs_start_dt + timedelta(seconds=desired_observing_s)
        usable_obs_s = max(0.0, desired_observing_s)
    else:
        obs_end_dt = max(obs_start_dt, latest_finish_dt)
        usable_obs_s = max_feasible_obs_s

    return_depart_dt = obs_end_dt + timedelta(seconds=packup_s)
    return_arrive_dt = return_depart_dt + timedelta(seconds=return_drive_s)
    total_drive_s = outbound_drive_s + return_drive_s
    slack_s = (return_deadline_dt - return_arrive_dt).total_seconds()

    dep_local = _time_display(departure_dt)
    ret_local = _time_display(return_arrive_dt)

    return {
        "departure_utc": _format_utc(departure_dt),
        "departure_local": dep_local,
        "outbound_drive_seconds": _round_seconds(outbound_drive_s),
        "arrival_utc": _format_utc(arrival_dt),
        "arrival_local": _time_display(arrival_dt),
        "setup_seconds": _round_seconds(setup_s),
        "observing_start_utc": _format_utc(obs_start_dt),
        "observing_start_local": _time_display(obs_start_dt),
        "observing_end_utc": _format_utc(obs_end_dt),
        "observing_end_local": _time_display(obs_end_dt),
        "latest_feasible_finish_utc": _format_utc(latest_finish_dt),
        "latest_feasible_finish_local": _time_display(latest_finish_dt),
        "usable_observing_seconds": _round_seconds(usable_obs_s),
        "max_feasible_observing_seconds": _round_seconds(max_feasible_obs_s),
        "packup_seconds": _round_seconds(packup_s),
        "return_departure_utc": _format_utc(return_depart_dt),
        "return_departure_local": _time_display(return_depart_dt),
        "return_drive_seconds": _round_seconds(return_drive_s),
        "return_arrival_utc": _format_utc(return_arrive_dt),
        "return_arrival_local": ret_local,
        "return_deadline_utc": _format_utc(return_deadline_dt),
        "return_deadline_local": _time_display(return_deadline_dt),
        "total_drive_seconds": _round_seconds(total_drive_s),
        "slack_seconds": _round_seconds(slack_s),
        "crosses_local_midnight": dep_local["local_date"] != ret_local["local_date"],
        "_raw": {
            "obs_start_dt": obs_start_dt,
            "obs_end_dt": obs_end_dt,
            "latest_finish_dt": latest_finish_dt,
            "return_depart_dt": return_depart_dt,
            "return_arrive_dt": return_arrive_dt,
            "usable_obs_s": usable_obs_s,
            "max_feasible_obs_s": max_feasible_obs_s,
            "total_drive_s": total_drive_s,
            "slack_s": slack_s,
        },
    }


def _evaluate_candidate(
    candidate: dict[str, Any],
    *,
    origin_site_id: str,
    origin_is_private: bool,
    departure_dt: datetime,
    return_deadline_dt: datetime,
    as_of_dt: datetime,
    setup_s: float,
    packup_s: float,
    desired_observing_s: float | None,
    min_observing_s: float,
    max_outbound_drive_s: float | None,
    max_return_drive_s: float | None,
    max_round_trip_drive_s: float | None,
    graph_info: dict[str, Any],
) -> dict[str, Any]:
    sid = candidate["site_id"]
    is_home = candidate["kind"] == "home" or sid == "home"
    access_disp = candidate["access_disposition"]
    access_status = candidate["access_status"]
    access_reasons = list(candidate["access_reasons"])
    redact_geometry = origin_is_private or candidate["private_endpoint"]

    reasons: list[str] = []
    explanations: list[str] = []

    # Home baseline: 0 drive seconds, no road geometry required.
    if is_home:
        schedule = _build_schedule(
            departure_dt=departure_dt,
            outbound_drive_s=0.0,
            setup_s=setup_s,
            packup_s=packup_s,
            return_drive_s=0.0,
            return_deadline_dt=return_deadline_dt,
            desired_observing_s=desired_observing_s,
        )
        raw = schedule.pop("_raw")
        if raw["return_arrive_dt"] > return_deadline_dt:
            reasons.append("return_deadline_exceeded")
            explanations.append(
                f"Home schedule finishes at {schedule['return_arrival_local']['iso']} {DISPLAY_TIMEZONE}, "
                f"after return deadline {schedule['return_deadline_local']['iso']}."
            )
        if raw["obs_start_dt"] > raw["latest_finish_dt"]:
            reasons.append("no_observing_time")
        elif raw["usable_obs_s"] < min_observing_s:
            reasons.append("insufficient_observing_time")

        route_status = "excluded" if reasons else "routed"
        if access_status == "closed" or access_disp == "excluded":
            reasons.append("access_excluded")
            for ar in access_reasons:
                if ar not in reasons:
                    reasons.append(ar)
            overall_status = "excluded"
            site_disposition = "excluded"
            can_recommend = False
        elif route_status == "excluded":
            overall_status = "excluded"
            site_disposition = "excluded"
            can_recommend = False
        else:
            overall_status = "routed"
            site_disposition = access_disp if access_disp == "eligible" else "unresolved"
            can_recommend = access_status == "verified_open"
            if not reasons:
                reasons.append("home_baseline_zero_drive")
                explanations.append("Home baseline requires 0 drive seconds and no road geometry.")

        return {
            "site_id": sid,
            "label": candidate["label"],
            "kind": candidate["kind"],
            "is_baseline": True,
            "status": overall_status,
            "route_status": route_status,
            "site_disposition": site_disposition,
            "access_status": access_status,
            "access_preserved": True,
            "access_reasons": sorted(set(access_reasons)),
            "confirmation_required": access_status == "unknown",
            "can_recommend": can_recommend,
            "straight_line_fallback_used": False,
            "road_geometry_required": False,
            "duration_seconds": 0,
            "total_distance_meters": 0,
            "outbound": None,
            "return": None,
            "schedule": schedule,
            "reasons": sorted(set(reasons)),
            "explanations": explanations,
            "evidence_mode": "baseline",
            "simulated": False,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "private_coordinates_redacted": True,
            "spatial_ref": candidate["spatial_ref"],
        }

    # Away site: route outbound leg first using local directed graph only.
    outbound_leg, out_err = _find_directed_leg(
        graph_info,
        from_site=origin_site_id,
        to_site=sid,
        depart_dt=departure_dt,
        as_of_dt=as_of_dt,
        redact_geometry=redact_geometry,
        direction="outbound",
    )

    if outbound_leg is None:
        err = out_err or "missing_road_graph_coverage"
        reasons.append(err)
        explanations.append(
            f"Outbound route {origin_site_id} -> {sid} unavailable ({err}); "
            "no straight-line fallback used."
        )
        if access_status == "closed" or access_disp == "excluded":
            reasons.append("access_excluded")
            for ar in access_reasons:
                if ar not in reasons:
                    reasons.append(ar)
            site_disposition = "excluded"
            overall_status = "excluded"
        else:
            site_disposition = "unavailable"
            overall_status = "unavailable"
        return {
            "site_id": sid,
            "label": candidate["label"],
            "kind": candidate["kind"],
            "is_baseline": False,
            "status": overall_status,
            "route_status": "unavailable",
            "site_disposition": site_disposition,
            "access_status": access_status,
            "access_preserved": True,
            "access_reasons": sorted(set(access_reasons)),
            "confirmation_required": access_status == "unknown",
            "can_recommend": False,
            "straight_line_fallback_used": False,
            "road_geometry_required": True,
            "duration_seconds": None,
            "total_distance_meters": None,
            "outbound": None,
            "return": None,
            "schedule": None,
            "reasons": sorted(set(reasons)),
            "explanations": explanations,
            "evidence_mode": graph_info["provenance"]["evidence_mode"],
            "simulated": graph_info["provenance"]["evidence_mode"] == "simulation",
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "private_coordinates_redacted": True,
            "spatial_ref": candidate["spatial_ref"],
        }

    # Initial return lookup to compute backwards finish deadline; closures are
    # enforced at the actual computed return_departure_utc below.
    return_probe, ret_err = _find_directed_leg(
        graph_info,
        from_site=sid,
        to_site=origin_site_id,
        depart_dt=departure_dt,
        as_of_dt=as_of_dt,
        redact_geometry=redact_geometry,
        direction="return",
        check_closures=False,
    )

    if return_probe is None:
        err = ret_err or "missing_road_graph_coverage"
        reasons.append(err)
        explanations.append(
            f"Return route {sid} -> {origin_site_id} unavailable ({err}); "
            "no straight-line fallback used."
        )
        if access_status == "closed" or access_disp == "excluded":
            reasons.append("access_excluded")
            for ar in access_reasons:
                if ar not in reasons:
                    reasons.append(ar)
            site_disposition = "excluded"
            overall_status = "excluded"
        else:
            site_disposition = "unavailable"
            overall_status = "unavailable"
        return {
            "site_id": sid,
            "label": candidate["label"],
            "kind": candidate["kind"],
            "is_baseline": False,
            "status": overall_status,
            "route_status": "unavailable",
            "site_disposition": site_disposition,
            "access_status": access_status,
            "access_preserved": True,
            "access_reasons": sorted(set(access_reasons)),
            "confirmation_required": access_status == "unknown",
            "can_recommend": False,
            "straight_line_fallback_used": False,
            "road_geometry_required": True,
            "duration_seconds": None,
            "total_distance_meters": None,
            "outbound": outbound_leg,
            "return": None,
            "schedule": None,
            "reasons": sorted(set(reasons)),
            "explanations": explanations,
            "evidence_mode": graph_info["provenance"]["evidence_mode"],
            "simulated": graph_info["provenance"]["evidence_mode"] == "simulation",
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "private_coordinates_redacted": True,
            "spatial_ref": candidate["spatial_ref"],
        }

    # Build full leg-by-leg schedule using directed outbound & return durations.
    out_s = float(outbound_leg["duration_seconds"])
    ret_s = float(return_probe["duration_seconds"])
    schedule = _build_schedule(
        departure_dt=departure_dt,
        outbound_drive_s=out_s,
        setup_s=setup_s,
        packup_s=packup_s,
        return_drive_s=ret_s,
        return_deadline_dt=return_deadline_dt,
        desired_observing_s=desired_observing_s,
    )
    raw = schedule.pop("_raw")

    # Re-evaluate return leg at its actual scheduled departure time to catch
    # return-window closures or stale/expired edge evidence.
    return_leg, ret_actual_err = _find_directed_leg(
        graph_info,
        from_site=sid,
        to_site=origin_site_id,
        depart_dt=raw["return_depart_dt"],
        as_of_dt=as_of_dt,
        redact_geometry=redact_geometry,
        direction="return",
    )
    if return_leg is None:
        err = ret_actual_err or "missing_road_graph_coverage"
        reasons.append(err)
        explanations.append(
            f"Return leg {sid} -> {origin_site_id} at {schedule['return_departure_local']['iso']} "
            f"{DISPLAY_TIMEZONE} is blocked or unavailable ({err})."
        )
        if access_status == "closed" or access_disp == "excluded":
            reasons.append("access_excluded")
            for ar in access_reasons:
                if ar not in reasons:
                    reasons.append(ar)
            site_disposition = "excluded"
            overall_status = "excluded"
        else:
            site_disposition = "unavailable"
            overall_status = "unavailable"
        return {
            "site_id": sid,
            "label": candidate["label"],
            "kind": candidate["kind"],
            "is_baseline": False,
            "status": overall_status,
            "route_status": "unavailable",
            "site_disposition": site_disposition,
            "access_status": access_status,
            "access_preserved": True,
            "access_reasons": sorted(set(access_reasons)),
            "confirmation_required": access_status == "unknown",
            "can_recommend": False,
            "straight_line_fallback_used": False,
            "road_geometry_required": True,
            "duration_seconds": None,
            "total_distance_meters": None,
            "outbound": outbound_leg,
            "return": None,
            "schedule": schedule,
            "reasons": sorted(set(reasons)),
            "explanations": explanations,
            "evidence_mode": graph_info["provenance"]["evidence_mode"],
            "simulated": graph_info["provenance"]["evidence_mode"] == "simulation",
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "private_coordinates_redacted": True,
            "spatial_ref": candidate["spatial_ref"],
        }

    # If return duration changed across a time-dependent detour, rebuild schedule once.
    actual_ret_s = float(return_leg["duration_seconds"])
    if actual_ret_s != ret_s:
        ret_s = actual_ret_s
        schedule = _build_schedule(
            departure_dt=departure_dt,
            outbound_drive_s=out_s,
            setup_s=setup_s,
            packup_s=packup_s,
            return_drive_s=ret_s,
            return_deadline_dt=return_deadline_dt,
            desired_observing_s=desired_observing_s,
        )
        raw = schedule.pop("_raw")

    total_drive_s = out_s + ret_s
    total_dist_m = float(outbound_leg["distance_meters"]) + float(return_leg["distance_meters"])

    # Enforce per-leg drive caps and return deadline.
    cap_failed = False
    if max_outbound_drive_s is not None and out_s > max_outbound_drive_s:
        cap_failed = True
        reasons.extend(["drive_cap_exceeded", "outbound_drive_cap_exceeded"])
        explanations.append(
            f"Outbound drive ({_round_seconds(out_s / 60)} min) exceeds cap "
            f"({_round_seconds(max_outbound_drive_s / 60)} min)."
        )
    if max_return_drive_s is not None and ret_s > max_return_drive_s:
        cap_failed = True
        reasons.extend(["drive_cap_exceeded", "return_drive_cap_exceeded"])
        explanations.append(
            f"Return drive ({_round_seconds(ret_s / 60)} min) exceeds cap "
            f"({_round_seconds(max_return_drive_s / 60)} min)."
        )
    if max_round_trip_drive_s is not None and total_drive_s > max_round_trip_drive_s:
        cap_failed = True
        reasons.extend(["drive_cap_exceeded", "round_trip_drive_cap_exceeded"])
        explanations.append(
            f"Round-trip drive ({_round_seconds(total_drive_s / 60)} min) exceeds cap "
            f"({_round_seconds(max_round_trip_drive_s / 60)} min)."
        )
    if raw["return_arrive_dt"] > return_deadline_dt:
        cap_failed = True
        reasons.append("return_deadline_exceeded")
        explanations.append(
            f"Return arrival ({schedule['return_arrival_local']['iso']} {DISPLAY_TIMEZONE}) "
            f"exceeds return deadline ({schedule['return_deadline_local']['iso']})."
        )
    if raw["obs_start_dt"] > raw["latest_finish_dt"]:
        cap_failed = True
        reasons.append("no_observing_time")
        explanations.append(
            "No observing time remains between arrival+setup and latest feasible finish."
        )
    elif raw["usable_obs_s"] < min_observing_s:
        cap_failed = True
        reasons.append("insufficient_observing_time")
        explanations.append(
            f"Usable observing time ({_round_seconds(raw['usable_obs_s'] / 60)} min) is below "
            f"minimum ({_round_seconds(min_observing_s / 60)} min)."
        )

    route_status = "excluded" if cap_failed else "routed"

    # Preserve site access disposition from #836 (road never overrides closed/unknown access).
    if access_status == "closed" or access_disp == "excluded":
        reasons.append("access_excluded")
        for ar in access_reasons:
            if ar not in reasons:
                reasons.append(ar)
        explanations.append("Site access is excluded (#836); road availability does not override closure.")
        overall_status = "excluded"
        site_disposition = "excluded"
        can_recommend = False
    elif route_status == "excluded":
        overall_status = "excluded"
        site_disposition = "excluded"
        can_recommend = False
    elif access_status == "unknown" or access_disp == "unresolved":
        reasons.append("access_unresolved")
        for ar in access_reasons:
            if ar not in reasons:
                reasons.append(ar)
        explanations.append(
            "Directed road legs are modeled, but site access remains unknown (#836); confirmation required."
        )
        overall_status = "routed"
        site_disposition = "unresolved"
        can_recommend = False
    else:
        overall_status = "routed"
        site_disposition = "eligible"
        can_recommend = True

    combined_mode = (
        "simulation"
        if (outbound_leg["simulated"] or return_leg["simulated"])
        else "retained"
    )

    return {
        "site_id": sid,
        "label": candidate["label"],
        "kind": candidate["kind"],
        "is_baseline": False,
        "status": overall_status,
        "route_status": route_status,
        "site_disposition": site_disposition,
        "access_status": access_status,
        "access_preserved": True,
        "access_reasons": sorted(set(access_reasons)),
        "confirmation_required": access_status == "unknown",
        "can_recommend": can_recommend,
        "straight_line_fallback_used": False,
        "road_geometry_required": True,
        "duration_seconds": _round_seconds(total_drive_s),
        "total_distance_meters": _round_meters(total_dist_m),
        "outbound": outbound_leg,
        "return": return_leg,
        "schedule": schedule,
        "reasons": sorted(set(reasons)),
        "explanations": explanations,
        "evidence_mode": combined_mode,
        "simulated": combined_mode == "simulation",
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "private_coordinates_redacted": True,
        "spatial_ref": candidate["spatial_ref"],
    }


def _compute_routing_revision(result: dict[str, Any]) -> str:
    basis = {
        "schema_version": result["schema_version"],
        "decision_cutoff_utc": result["decision_cutoff_utc"],
        "as_of_utc": result["as_of_utc"],
        "origin_site_id": result["origin_site_id"],
        "departure_utc": result["departure_utc"],
        "return_deadline_utc": result["return_deadline_utc"],
        "limits": result["limits"],
        "graph_status": result["graph_status"],
        "graph_manifest_sha256": result["graph_provenance"]["manifest_sha256"],
        "routes": [
            (
                r["site_id"],
                r["status"],
                r["route_status"],
                r["site_disposition"],
                r["duration_seconds"],
                r["reasons"],
            )
            for r in result["routes"]
        ],
    }
    return hashlib.sha256(canonical_json(basis).encode("utf-8")).hexdigest()


def route_round_trip(
    request: dict[str, Any],
    *,
    reference_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compute local round-trip legs and schedules for shortlist candidates.

    Never makes network calls and never falls back to straight-line travel time
    when road graph coverage is missing, corrupt, stale, or expired.
    """
    if type(request) is not dict:
        raise RoutingValidationError("invalid_type", "Routing request must be a JSON object.")
    _check_no_private_coordinates(request)

    allowed_top = {
        "decision_cutoff_utc",
        "as_of_utc",
        "origin_site_id",
        "origin_is_private",
        "departure_utc",
        "return_deadline_utc",
        "setup_seconds",
        "packup_seconds",
        "desired_observing_seconds",
        "min_observing_seconds",
        "max_outbound_drive_seconds",
        "max_return_drive_seconds",
        "max_round_trip_drive_seconds",
        "max_graph_age_days",
        "expected_manifest_sha256",
        "graph",
        "shortlist",
        "candidates",
    }
    extra = sorted(set(request.keys()) - allowed_top)
    if extra:
        raise RoutingValidationError("unexpected_field", f"Unexpected field(s): {', '.join(extra)}.")
    for req_key in ("decision_cutoff_utc", "departure_utc", "return_deadline_utc"):
        if req_key not in request:
            raise RoutingValidationError("missing_field", f"'{req_key}' is required.")

    decision_dt = _parse_utc(request["decision_cutoff_utc"], "decision_cutoff_utc")
    as_of_dt = (
        _parse_utc(request["as_of_utc"], "as_of_utc")
        if request.get("as_of_utc") is not None
        else decision_dt
    )
    departure_dt = _parse_utc(request["departure_utc"], "departure_utc")
    return_deadline_dt = _parse_utc(request["return_deadline_utc"], "return_deadline_utc")

    if departure_dt < decision_dt:
        raise RoutingValidationError(
            "departure_before_cutoff",
            "'departure_utc' must be at or after 'decision_cutoff_utc'.",
        )
    if return_deadline_dt <= departure_dt:
        raise RoutingValidationError(
            "invalid_deadline",
            "'return_deadline_utc' must be strictly after 'departure_utc'.",
        )

    origin_raw = request.get("origin_site_id", "st-johns")
    origin_site_id = _normalize_site_id(_require_id(origin_raw, "origin_site_id"))
    origin_is_private = request.get("origin_is_private", False)
    if type(origin_is_private) is not bool:
        raise RoutingValidationError("invalid_boolean", "'origin_is_private' must be a boolean.")

    setup_s = _require_duration(request.get("setup_seconds", 0), "setup_seconds")
    packup_s = _require_duration(request.get("packup_seconds", 0), "packup_seconds")
    desired_obs_s = _require_optional_duration(
        request.get("desired_observing_seconds"),
        "desired_observing_seconds",
        positive=False,
    )
    min_obs_s = _require_duration(request.get("min_observing_seconds", 0), "min_observing_seconds")
    max_outbound_s = _require_optional_duration(
        request.get("max_outbound_drive_seconds"),
        "max_outbound_drive_seconds",
    )
    max_return_s = _require_optional_duration(
        request.get("max_return_drive_seconds"),
        "max_return_drive_seconds",
    )
    max_round_trip_s = _require_optional_duration(
        request.get("max_round_trip_drive_seconds"),
        "max_round_trip_drive_seconds",
    )
    max_age_override = _require_optional_duration(
        request.get("max_graph_age_days"),
        "max_graph_age_days",
        positive=True,
    )
    expected_sha = request.get("expected_manifest_sha256")
    if expected_sha is not None and (type(expected_sha) is not str or not _SHA256_RE.fullmatch(expected_sha)):
        raise RoutingValidationError(
            "invalid_sha256",
            "'expected_manifest_sha256' must be a 64-character lowercase hex digest.",
        )

    candidates = _extract_candidates(request)
    graph_info = _evaluate_graph(
        request.get("graph"),
        reference_path=reference_path,
        decision_dt=decision_dt,
        as_of_dt=as_of_dt,
        return_deadline_dt=return_deadline_dt,
        expected_manifest_sha256=expected_sha,
        max_age_days_override=max_age_override,
    )

    routes = [
        _evaluate_candidate(
            cand,
            origin_site_id=origin_site_id,
            origin_is_private=origin_is_private,
            departure_dt=departure_dt,
            return_deadline_dt=return_deadline_dt,
            as_of_dt=as_of_dt,
            setup_s=setup_s,
            packup_s=packup_s,
            desired_observing_s=desired_obs_s,
            min_observing_s=min_obs_s,
            max_outbound_drive_s=max_outbound_s,
            max_return_drive_s=max_return_s,
            max_round_trip_drive_s=max_round_trip_s,
            graph_info=graph_info,
        )
        for cand in candidates
    ]

    summary = {
        "total_candidates": len(routes),
        "routed_count": sum(1 for r in routes if r["route_status"] == "routed"),
        "excluded_count": sum(1 for r in routes if r["status"] == "excluded"),
        "unavailable_count": sum(1 for r in routes if r["route_status"] == "unavailable"),
        "recommendable_count": sum(1 for r in routes if r["can_recommend"]),
        "late_edges_excluded_count": len(graph_info["late_edges_excluded"]),
        "rejected_edges_count": len(graph_info["rejected_edges"]),
    }

    result = {
        "schema_version": SCHEMA_VERSION,
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": _format_utc(decision_dt),
        "decision_cutoff_local": _time_display(decision_dt),
        "as_of_utc": _format_utc(as_of_dt),
        "as_of_local": _time_display(as_of_dt),
        "origin_site_id": origin_site_id,
        "origin_is_private": origin_is_private,
        "departure_utc": _format_utc(departure_dt),
        "departure_local": _time_display(departure_dt),
        "return_deadline_utc": _format_utc(return_deadline_dt),
        "return_deadline_local": _time_display(return_deadline_dt),
        "limits": {
            "setup_seconds": _round_seconds(setup_s),
            "packup_seconds": _round_seconds(packup_s),
            "desired_observing_seconds": _round_seconds(desired_obs_s) if desired_obs_s is not None else None,
            "min_observing_seconds": _round_seconds(min_obs_s),
            "max_outbound_drive_seconds": _round_seconds(max_outbound_s) if max_outbound_s is not None else None,
            "max_return_drive_seconds": _round_seconds(max_return_s) if max_return_s is not None else None,
            "max_round_trip_drive_seconds": _round_seconds(max_round_trip_s) if max_round_trip_s is not None else None,
        },
        "graph_status": graph_info["graph_status"],
        "unavailable_reasons": graph_info["unavailable_reasons"],
        "straight_line_fallback_permitted": False,
        "silent_fallback_permitted": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "graph_provenance": graph_info["provenance"],
        "late_edges_excluded": graph_info["late_edges_excluded"],
        "rejected_edges": graph_info["rejected_edges"],
        "summary": summary,
        "routes": routes,
    }
    _check_no_private_coordinates(result)
    result["routing_revision"] = _compute_routing_revision(result)
    return result
