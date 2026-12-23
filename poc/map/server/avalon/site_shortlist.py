"""Public observing site shortlist with strict access, cutoff, and privacy rules.

Combines licensed public Avalon/Terra Nova site metadata, an explicit ``home``
baseline candidate, and optional manual ``custom`` pins. Deduplicates entries
deterministically without dropping user candidates, excludes closed or
inaccessible sites over the full arrival-through-pack-up/exit interval, and
keeps missing, stale, expired, conflicting, or unverified access strictly
``unknown`` / ``unresolved``.

Follows:
- ADR 0001: UTC joins, ``America/St_Johns`` local display and opening-hour
  evaluation, separate release/receipt/valid/expiry timestamps, decision-cutoff
  freeze excluding late updates.
- ADR 0002: traceable provider/source provenance, explicit unavailable/stale
  states, no silent fixture fallback, clear distinction between retained and
  simulated evidence, and no uncalibrated trip-success probability claims.
- V4 (#682) and #32 / ``site_access.mjs``: component-level access verification
  across ``road_endpoint``, ``parking``, ``walk``, ``observing_position``,
  ``exit``, and ``gate``.
- Privacy invariant: raw private coordinates (``lat``, ``lon``, ``lng``,
  ``latitude``, ``longitude``, ``coordinates``, ``coord``, ``coords``, ``gps``)
  are rejected in inputs and never emitted in outputs.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from .observing_plan import (
    DISPLAY_TIMEZONE,
    DISPLAY_ZONE,
    PlanValidationError,
    _format_utc,
    canonical_json,
    parse_local_wall_time,
    parse_rfc3339_instant,
    to_st_johns_display,
)


SCHEMA_VERSION = "avalon-site-shortlist/v1"
CATALOGUE_SCHEMA_VERSION = "avalon-site-catalogue/v1"
CATALOGUE_ID = "avalon-public-sites-v1"
CATALOGUE_CHECKED_UTC = "2026-12-21T00:00:00Z"
CATALOGUE_MAX_AGE_DAYS = 7

DEFAULT_REPLAY_CUTOFF_UTC = "2026-12-23T21:00:00Z"
DEFAULT_REPLAY_ARRIVAL_UTC = "2026-12-23T22:00:00Z"
DEFAULT_REPLAY_PACKUP_END_UTC = "2026-12-23T23:30:00Z"

VALID_DISPOSITIONS = ("eligible", "excluded", "unresolved")
VALID_ACCESS_STATUSES = ("verified_open", "closed", "unknown")
VALID_EVIDENCE_MODES = ("retained", "simulation")
VALID_SITE_KINDS = ("home", "custom", "public")
VALID_VEHICLES = ("passenger_car", "high_clearance", "foot")
VALID_PERMISSIONS = ("allowed", "closed", "unknown")
VALID_RESERVATIONS = ("not_required", "confirmed", "unavailable", "unknown")
VALID_DIRECTIONS = ("outbound", "return", "both")
VALID_BASES = ("official_notice", "operator_confirmation", "simulated")
REQUIRED_COMPONENTS = (
    "road_endpoint",
    "parking",
    "walk",
    "observing_position",
    "exit",
    "gate",
)
COMPONENT_DIRECTIONS: dict[str, str] = {
    "road_endpoint": "outbound",
    "parking": "both",
    "walk": "both",
    "observing_position": "both",
    "exit": "return",
    "gate": "both",
}
PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"

MAX_CATALOGUE_BYTES = 1_048_576
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_WEEKDAY_SET = frozenset(_WEEKDAYS)
_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_MMDD_RE = re.compile(r"^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_FORBIDDEN_COORDINATE_KEYS = frozenset(
    {"lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps"}
)

# Role precedence when merging deduplicated entries for the same canonical site.
_ROLE_PRIORITY = {"home": 0, "custom": 1, "public": 2}

# Verified public Avalon / Terra Nova site metadata from dated repository audits:
# - docs/experiments/m5/693-acquisition/738-routing/reference.json (OSM ODbL 1.0)
# - docs/experiments/32-access-evidence/README.md (checked 2026-12-21)
# - docs/experiments/source-parks/README.md (checked 2026-12-21)
# None of these static records grant nighttime access permission by themselves.
PUBLIC_SITE_CATALOGUE: tuple[dict[str, Any], ...] = (
    {
        "site_id": "st-johns",
        "label": "St. John's",
        "kind": "public",
        "aliases": ["stjohns", "st. john's", "st johns", "st-johns-anchor"],
        "spatial_ref": "osm:nl:st-johns",
        "private_coordinates_redacted": True,
        "policy_notes": [
            "Public town anchor from OSM extract; not a verified observing park or parking area.",
            "Nighttime parking, walk, and observing permission remain unknown without a valid access record.",
        ],
        "source_provenance": [
            {
                "source_id": "osm-nl-261201",
                "name": "OpenStreetMap Newfoundland and Labrador extract (routing reference)",
                "url": "https://www.openstreetmap.org/copyright",
                "licence": "ODbL 1.0",
                "licence_verified": True,
                "edition": "newfoundland-and-labrador-261201.osm.pbf",
                "checked_utc": "2026-12-01T20:58:13Z",
                "source_modified_utc": "2026-12-01T20:58:13Z",
                "attribution": "(c) OpenStreetMap contributors",
            }
        ],
    },
    {
        "site_id": "whitbourne",
        "label": "Whitbourne",
        "kind": "public",
        "aliases": ["whitbourne-anchor", "whitbourne nl"],
        "spatial_ref": "osm:nl:whitbourne",
        "private_coordinates_redacted": True,
        "policy_notes": [
            "Public town anchor from OSM extract; not a verified observing park or parking area.",
            "Nighttime parking, walk, and observing permission remain unknown without a valid access record.",
        ],
        "source_provenance": [
            {
                "source_id": "osm-nl-261201",
                "name": "OpenStreetMap Newfoundland and Labrador extract (routing reference)",
                "url": "https://www.openstreetmap.org/copyright",
                "licence": "ODbL 1.0",
                "licence_verified": True,
                "edition": "newfoundland-and-labrador-261201.osm.pbf",
                "checked_utc": "2026-12-01T20:58:13Z",
                "source_modified_utc": "2026-12-01T20:58:13Z",
                "attribution": "(c) OpenStreetMap contributors",
            }
        ],
    },
    {
        "site_id": "cape-spear",
        "label": "Cape Spear Lighthouse NHS",
        "kind": "public",
        "aliases": ["cape spear", "cape spear nhs", "spear", "parks-canada-cape-spear"],
        "spatial_ref": "parks-canada:nl:spear",
        "private_coordinates_redacted": True,
        "policy_notes": [
            "Grounds reported open year-round; building hours June 1-October 8, 2027 (10:00-18:00 local) are not gate hours.",
            "Construction bulletin (2026-11-10 to 2026-12-12) expired prior to 2026-12-23; replacement status unknown.",
            "Vehicles restricted to roads and parking; snowmobiles/ATVs prohibited except authorized administration.",
            "Nighttime gate, parking, winter surface, telescope permission, and exit remain unknown.",
        ],
        "source_provenance": [
            {
                "source_id": "parks-canada-cape-spear-hours",
                "name": "Parks Canada Cape Spear hours",
                "url": "https://parks.canada.ca/lhn-nhs/nl/spear/visit/heures-hours",
                "licence": "public webpage; redistribution/archive licence unverified",
                "licence_verified": False,
                "edition": "html-audit-2026-12-21",
                "checked_utc": "2026-12-21T00:00:00Z",
                "source_modified_utc": "2026-11-19T00:00:00Z",
                "attribution": "Parks Canada",
            },
            {
                "source_id": "parks-canada-cape-spear-notices",
                "name": "Parks Canada Cape Spear superintendent notices",
                "url": "https://parks.canada.ca/lhn-nhs/nl/spear/info/avis-notices",
                "licence": "public webpage; redistribution/archive licence unverified",
                "licence_verified": False,
                "edition": "signed-2025-07-14",
                "checked_utc": "2026-12-21T00:00:00Z",
                "source_modified_utc": "2025-07-14T00:00:00Z",
                "attribution": "Parks Canada",
            },
        ],
    },
    {
        "site_id": "sandy-pond",
        "label": "Sandy Pond (Terra Nova)",
        "kind": "public",
        "aliases": ["sandy pond", "sandy pond day use area", "terranova-sandy-pond"],
        "spatial_ref": "parks-canada:nl:terranova:sandy-pond",
        "private_coordinates_redacted": True,
        "policy_notes": [
            "Listed as a stargazing location; designation does not grant nighttime road, parking, or gate permission.",
            "Shared visitor/harvester season 2026-10-13 through 2027-01-31; conditional plowing on Sandy Pond Road.",
            "Published May-October 2027 day-use schedule does not establish December 2026 closure or opening.",
        ],
        "source_provenance": [
            {
                "source_id": "parks-canada-terranova-sky",
                "name": "Parks Canada Terra Nova dark sky guidance",
                "url": "https://parks.canada.ca/pn-np/nl/terranova/nature/ciel-sky",
                "licence": "public webpage; redistribution/archive licence unverified",
                "licence_verified": False,
                "edition": "html-audit-2026-12-21",
                "checked_utc": "2026-12-21T00:00:00Z",
                "source_modified_utc": "2025-03-10T00:00:00Z",
                "attribution": "Parks Canada",
            },
            {
                "source_id": "parks-canada-terranova-harvest",
                "name": "Parks Canada Terra Nova harvest visitor guidance",
                "url": "https://parks.canada.ca/pn-np/nl/terranova/nature/forets-forests/visit",
                "licence": "public webpage; redistribution/archive licence unverified",
                "licence_verified": False,
                "edition": "season-2026-2027",
                "checked_utc": "2026-12-21T00:00:00Z",
                "source_modified_utc": None,
                "attribution": "Parks Canada",
            },
        ],
    },
    {
        "site_id": "ochre-hill",
        "label": "Ochre Hill (Terra Nova)",
        "kind": "public",
        "aliases": ["ochre hill", "terranova-ochre-hill"],
        "spatial_ref": "parks-canada:nl:terranova:ochre-hill",
        "private_coordinates_redacted": True,
        "policy_notes": [
            "Named in Terra Nova dark-sky viewing guidance; no verified closure API or nighttime access record.",
        ],
        "source_provenance": [
            {
                "source_id": "parks-canada-terranova-sky",
                "name": "Parks Canada Terra Nova dark sky guidance",
                "url": "https://parks.canada.ca/pn-np/nl/terranova/nature/ciel-sky",
                "licence": "public webpage; redistribution/archive licence unverified",
                "licence_verified": False,
                "edition": "html-audit-2026-12-21",
                "checked_utc": "2026-12-21T00:00:00Z",
                "source_modified_utc": "2025-03-10T00:00:00Z",
                "attribution": "Parks Canada",
            }
        ],
    },
    {
        "site_id": "blue-hill",
        "label": "Blue Hill (Terra Nova)",
        "kind": "public",
        "aliases": ["blue hill", "terranova-blue-hill"],
        "spatial_ref": "parks-canada:nl:terranova:blue-hill",
        "private_coordinates_redacted": True,
        "policy_notes": [
            "Named in Terra Nova dark-sky viewing guidance; no verified closure API or nighttime access record.",
        ],
        "source_provenance": [
            {
                "source_id": "parks-canada-terranova-sky",
                "name": "Parks Canada Terra Nova dark sky guidance",
                "url": "https://parks.canada.ca/pn-np/nl/terranova/nature/ciel-sky",
                "licence": "public webpage; redistribution/archive licence unverified",
                "licence_verified": False,
                "edition": "html-audit-2026-12-21",
                "checked_utc": "2026-12-21T00:00:00Z",
                "source_modified_utc": "2025-03-10T00:00:00Z",
                "attribution": "Parks Canada",
            }
        ],
    },
)


class ShortlistValidationError(ValueError):
    """Raised when shortlist inputs violate schema, time, or privacy invariants."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _normalize_alias(value: str) -> str:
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
                raise ShortlistValidationError(
                    "private_coordinates_forbidden",
                    f"Private coordinate field '{path}{key}' must not appear in site shortlist input or output.",
                )
            _check_no_private_coordinates(item, f"{path}{key}.")


def _parse_utc(value: Any, label: str) -> datetime:
    if type(value) is not str:
        raise ShortlistValidationError("invalid_timestamp", f"'{label}' must be an RFC 3339 string with offset.")
    stripped = value.strip()
    try:
        return parse_rfc3339_instant(stripped, label)
    except PlanValidationError as exc:
        # Also run local wall-time validator when offset is missing so DST ambiguity/gap errors are explicit.
        try:
            parse_local_wall_time(stripped, DISPLAY_TIMEZONE, label=label)
        except PlanValidationError as wall_exc:
            raise ShortlistValidationError(wall_exc.code, wall_exc.message) from wall_exc
        raise ShortlistValidationError(exc.code, exc.message) from exc


def _parse_optional_utc(value: Any, label: str) -> datetime | None:
    if value is None:
        return None
    return _parse_utc(value, label)


def _require_nonempty_str(value: Any, label: str, *, max_len: int = 128) -> str:
    if type(value) is not str:
        raise ShortlistValidationError("invalid_string", f"'{label}' must be a string.")
    trimmed = value.strip()
    if not trimmed or len(trimmed) > max_len:
        raise ShortlistValidationError("invalid_string", f"'{label}' must be a bounded non-empty string.")
    return trimmed


def _require_id(value: Any, label: str) -> str:
    raw = _require_nonempty_str(value, label, max_len=96)
    if not _ID_RE.fullmatch(raw):
        raise ShortlistValidationError("invalid_id", f"'{label}' contains unsupported characters.")
    return raw


def _parse_hhmm(value: Any, label: str) -> int:
    if type(value) is not str:
        raise ShortlistValidationError("invalid_hours", f"'{label}' must be HH:MM.")
    match = _HHMM_RE.fullmatch(value.strip())
    if not match:
        raise ShortlistValidationError("invalid_hours", f"'{label}' must be HH:MM (24-hour).")
    return int(match.group(1)) * 60 + int(match.group(2))


def _parse_mmdd(value: Any, label: str) -> tuple[int, int]:
    if type(value) is not str:
        raise ShortlistValidationError("invalid_seasonal_date", f"'{label}' must be MM-DD.")
    match = _MMDD_RE.fullmatch(value.strip())
    if not match:
        raise ShortlistValidationError("invalid_seasonal_date", f"'{label}' must be MM-DD.")
    return int(match.group(1)), int(match.group(2))


def _validate_catalogue_entry(raw: Any, index: int) -> dict[str, Any]:
    if type(raw) is not dict:
        raise ShortlistValidationError("catalogue_invalid", f"Catalogue entry [{index}] must be an object.")
    _check_no_private_coordinates(raw, f"sites[{index}].")
    site_id = _require_id(raw.get("site_id"), f"sites[{index}].site_id")
    label = _require_nonempty_str(raw.get("label"), f"sites[{index}].label")
    kind = raw.get("kind", "public")
    if kind not in VALID_SITE_KINDS:
        raise ShortlistValidationError("invalid_site_kind", f"Unsupported site kind '{kind}' at sites[{index}].")
    aliases_raw = raw.get("aliases", [])
    if type(aliases_raw) is not list or any(type(a) is not str for a in aliases_raw):
        raise ShortlistValidationError("invalid_aliases", f"sites[{index}].aliases must be a list of strings.")
    spatial_ref = raw.get("spatial_ref")
    if spatial_ref is not None:
        spatial_ref = _require_nonempty_str(spatial_ref, f"sites[{index}].spatial_ref", max_len=128)
    policy_notes = raw.get("policy_notes", [])
    if type(policy_notes) is not list or any(type(n) is not str for n in policy_notes):
        raise ShortlistValidationError("invalid_notes", f"sites[{index}].policy_notes must be a list of strings.")
    source_prov = raw.get("source_provenance", [])
    if type(source_prov) is not list or any(type(p) is not dict for p in source_prov):
        raise ShortlistValidationError("invalid_provenance", f"sites[{index}].source_provenance must be a list of objects.")
    for p_idx, prov in enumerate(source_prov):
        _require_nonempty_str(prov.get("source_id"), f"sites[{index}].source_provenance[{p_idx}].source_id")
        if prov.get("checked_utc") is not None:
            _parse_utc(prov["checked_utc"], f"sites[{index}].source_provenance[{p_idx}].checked_utc")
        if prov.get("source_modified_utc") is not None:
            _parse_utc(prov["source_modified_utc"], f"sites[{index}].source_provenance[{p_idx}].source_modified_utc")
    return {
        "site_id": site_id,
        "label": label,
        "kind": kind,
        "aliases": [a.strip() for a in aliases_raw if a.strip()],
        "spatial_ref": spatial_ref,
        "private_coordinates_redacted": True,
        "policy_notes": list(policy_notes),
        "source_provenance": deepcopy(source_prov),
        "access_records": deepcopy(raw.get("access_records", [])),
        "opening_hours": deepcopy(raw.get("opening_hours", [])),
        "seasonal_closures": deepcopy(raw.get("seasonal_closures", [])),
        "gate": deepcopy(raw.get("gate")),
    }


def get_public_catalogue() -> dict[str, Any]:
    """Return a defensive copy of the licensed public Avalon site catalogue."""
    sites = [deepcopy(entry) for entry in PUBLIC_SITE_CATALOGUE]
    for entry in sites:
        entry["access_status"] = "unknown"
        entry["access_note"] = "Visit-specific access record required before any site can be marked eligible."
    return {
        "schema_version": CATALOGUE_SCHEMA_VERSION,
        "catalogue_id": CATALOGUE_ID,
        "checked_utc": CATALOGUE_CHECKED_UTC,
        "max_age_days": CATALOGUE_MAX_AGE_DAYS,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "sites": sites,
    }


def load_site_catalogue(path: str | Path) -> dict[str, Any]:
    """Read and validate a local site catalogue JSON file without network access."""
    file_path = Path(path)
    if file_path.is_symlink():
        raise ShortlistValidationError("catalogue_symlink_forbidden", "Catalogue file path must not be a symlink.")
    if not file_path.exists():
        raise ShortlistValidationError("catalogue_file_missing", f"Site catalogue file not found: {file_path.name}.")
    if not file_path.is_file():
        raise ShortlistValidationError("catalogue_file_invalid", "Site catalogue path is not a regular file.")
    size = file_path.stat().st_size
    if size > MAX_CATALOGUE_BYTES:
        raise ShortlistValidationError("catalogue_too_large", "Site catalogue exceeds maximum allowed size.")
    try:
        raw_text = file_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ShortlistValidationError("catalogue_file_invalid", f"Could not parse site catalogue: {exc}") from exc
    if type(data) is not dict:
        raise ShortlistValidationError("catalogue_file_invalid", "Catalogue JSON root must be an object.")
    _check_no_private_coordinates(data)
    if data.get("schema_version") != CATALOGUE_SCHEMA_VERSION:
        raise ShortlistValidationError(
            "catalogue_schema_mismatch",
            f"Expected schema_version '{CATALOGUE_SCHEMA_VERSION}'.",
        )
    catalogue_id = _require_nonempty_str(data.get("catalogue_id"), "catalogue_id")
    checked_utc = _format_utc(_parse_utc(data.get("checked_utc"), "checked_utc"))
    raw_sites = data.get("sites")
    if type(raw_sites) is not list:
        raise ShortlistValidationError("catalogue_file_invalid", "Catalogue 'sites' must be a list.")
    sites = [_validate_catalogue_entry(item, i) for i, item in enumerate(raw_sites)]
    return {
        "schema_version": CATALOGUE_SCHEMA_VERSION,
        "catalogue_id": catalogue_id,
        "checked_utc": checked_utc,
        "max_age_days": int(data.get("max_age_days", CATALOGUE_MAX_AGE_DAYS)),
        "sites": sites,
    }


def _normalize_visit(raw_visit: Any, decision_dt: datetime) -> dict[str, Any]:
    if type(raw_visit) is not dict:
        raise ShortlistValidationError("invalid_visit", "'visit' must be an object.")
    _check_no_private_coordinates(raw_visit, "visit.")
    allowed_keys = {
        "arrival_utc",
        "observing_start_utc",
        "observing_end_utc",
        "packup_end_utc",
        "departure_utc",
        "exit_utc",
    }
    extra = sorted(set(raw_visit.keys()) - allowed_keys)
    if extra:
        raise ShortlistValidationError("unexpected_field", f"Unexpected visit field(s): {', '.join(extra)}.")
    if "arrival_utc" not in raw_visit:
        raise ShortlistValidationError("missing_field", "'visit.arrival_utc' is required.")
    packup_raw = raw_visit.get("packup_end_utc", raw_visit.get("departure_utc"))
    if packup_raw is None:
        raise ShortlistValidationError("missing_field", "'visit.packup_end_utc' (or 'departure_utc') is required.")
    arrival = _parse_utc(raw_visit["arrival_utc"], "visit.arrival_utc")
    packup_end = _parse_utc(packup_raw, "visit.packup_end_utc")
    obs_start = (
        _parse_utc(raw_visit["observing_start_utc"], "visit.observing_start_utc")
        if raw_visit.get("observing_start_utc") is not None
        else arrival
    )
    obs_end = (
        _parse_utc(raw_visit["observing_end_utc"], "visit.observing_end_utc")
        if raw_visit.get("observing_end_utc") is not None
        else packup_end
    )
    exit_dt = (
        _parse_utc(raw_visit["exit_utc"], "visit.exit_utc")
        if raw_visit.get("exit_utc") is not None
        else packup_end
    )
    if decision_dt > arrival:
        raise ShortlistValidationError(
            "arrival_before_cutoff",
            "'visit.arrival_utc' must be at or after 'decision_cutoff_utc'.",
        )
    if not (arrival <= obs_start <= obs_end <= packup_end <= exit_dt):
        raise ShortlistValidationError(
            "invalid_visit_interval",
            "Visit times must satisfy arrival <= observing_start <= observing_end <= packup_end <= exit.",
        )
    arrival_iso = _format_utc(arrival)
    obs_start_iso = _format_utc(obs_start)
    obs_end_iso = _format_utc(obs_end)
    packup_iso = _format_utc(packup_end)
    exit_iso = _format_utc(exit_dt)
    arr_local = to_st_johns_display(arrival_iso)
    pack_local = to_st_johns_display(packup_iso)
    exit_local = to_st_johns_display(exit_iso)
    return {
        "arrival_dt": arrival,
        "observing_start_dt": obs_start,
        "observing_end_dt": obs_end,
        "packup_end_dt": packup_end,
        "exit_dt": exit_dt,
        "public": {
            "arrival_utc": arrival_iso,
            "arrival_local": arr_local,
            "observing_start_utc": obs_start_iso,
            "observing_start_local": to_st_johns_display(obs_start_iso),
            "observing_end_utc": obs_end_iso,
            "observing_end_local": to_st_johns_display(obs_end_iso),
            "packup_end_utc": packup_iso,
            "packup_end_local": pack_local,
            "exit_utc": exit_iso,
            "exit_local": exit_local,
            "crosses_local_midnight": arr_local["local_date"] != exit_local["local_date"],
        },
    }


def _normalize_candidate_input(raw: Any, role_hint: str | None, index: int) -> dict[str, Any]:
    if type(raw) is not dict:
        raise ShortlistValidationError("invalid_candidate", f"Candidate [{index}] must be an object.")
    _check_no_private_coordinates(raw, f"candidate[{index}].")
    raw_id = raw.get("site_id") or raw.get("id")
    if raw_id is None and role_hint == "home":
        raw_id = "home"
    site_id = _require_id(raw_id, f"candidate[{index}].site_id")
    kind = raw.get("kind") or role_hint or "public"
    if kind not in VALID_SITE_KINDS:
        raise ShortlistValidationError("invalid_site_kind", f"Invalid site kind '{kind}' for '{site_id}'.")
    label = _require_nonempty_str(raw.get("label", site_id), f"candidate[{index}].label")
    aliases_raw = raw.get("aliases", [])
    if type(aliases_raw) is not list or any(type(a) is not str for a in aliases_raw):
        raise ShortlistValidationError("invalid_aliases", f"Aliases for '{site_id}' must be strings.")
    alias_of = raw.get("alias_of")
    if alias_of is not None:
        alias_of = _require_nonempty_str(alias_of, f"candidate[{index}].alias_of", max_len=96)
    spatial_ref = raw.get("spatial_ref")
    if spatial_ref is not None:
        spatial_ref = _require_nonempty_str(spatial_ref, f"candidate[{index}].spatial_ref", max_len=128)
    policy_notes = raw.get("policy_notes", [])
    if type(policy_notes) is not list or any(type(n) is not str for n in policy_notes):
        raise ShortlistValidationError("invalid_notes", f"policy_notes for '{site_id}' must be strings.")
    source_prov = raw.get("source_provenance", [])
    if type(source_prov) is not list or any(type(p) is not dict for p in source_prov):
        raise ShortlistValidationError("invalid_provenance", f"source_provenance for '{site_id}' must be objects.")
    for p_idx, prov in enumerate(source_prov):
        _require_nonempty_str(prov.get("source_id"), f"candidate[{index}].source_provenance[{p_idx}].source_id")
        if prov.get("checked_utc") is not None:
            _parse_utc(prov["checked_utc"], f"candidate[{index}].source_provenance[{p_idx}].checked_utc")
        if prov.get("source_modified_utc") is not None:
            _parse_utc(prov["source_modified_utc"], f"candidate[{index}].source_provenance[{p_idx}].source_modified_utc")
    access_records = raw.get("access_records", [])
    if type(access_records) is not list:
        raise ShortlistValidationError("invalid_access_records", f"access_records for '{site_id}' must be a list.")
    opening_hours = raw.get("opening_hours", [])
    if type(opening_hours) is not list:
        raise ShortlistValidationError("invalid_opening_hours", f"opening_hours for '{site_id}' must be a list.")
    seasonal_closures = raw.get("seasonal_closures", [])
    if type(seasonal_closures) is not list:
        raise ShortlistValidationError("invalid_seasonal_closures", f"seasonal_closures for '{site_id}' must be a list.")
    return {
        "input_id": site_id,
        "site_id": site_id,
        "label": label,
        "kind": kind,
        "aliases": [a.strip() for a in aliases_raw if a.strip()],
        "alias_of": alias_of,
        "spatial_ref": spatial_ref,
        "private_coordinates_redacted": True,
        "policy_notes": list(policy_notes),
        "source_provenance": deepcopy(source_prov),
        "access_records": deepcopy(access_records),
        "opening_hours": deepcopy(opening_hours),
        "seasonal_closures": deepcopy(seasonal_closures),
        "gate": deepcopy(raw.get("gate")),
    }


def _deduplicate_candidates(
    entries: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Transitively deduplicate by canonical ID, alias, or opaque spatial_ref.

    Order-independent grouping ensures alias links declared on a catalogue entry
    collapse earlier custom/extra entries cleanly. Preserves ``home`` and
    ``custom`` roles whenever they match a public entry and merges all access /
    restriction records so duplicates never mask closures.
    """
    n = len(entries)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    token_owner: dict[str, int] = {}
    match_reasons_per_root: dict[int, set[str]] = {}

    def register(key: str, idx: int, reason_label: str) -> None:
        prev = token_owner.get(key)
        if prev is None:
            token_owner[key] = idx
            return
        ra, rb = find(prev), find(idx)
        union(ra, rb)
        root = find(ra)
        merged = match_reasons_per_root.setdefault(root, set())
        merged.update(match_reasons_per_root.get(ra, set()))
        merged.update(match_reasons_per_root.get(rb, set()))
        merged.add(reason_label)

    for idx, entry in enumerate(entries):
        id_tokens = {_normalize_alias(entry["site_id"])}
        if entry.get("alias_of"):
            id_tokens.add(_normalize_alias(entry["alias_of"]))
        for tok in sorted(id_tokens):
            if tok:
                register(f"id:{tok}", idx, f"canonical_id:{tok}")
        alias_tokens = {_normalize_alias(a) for a in entry.get("aliases", []) if _normalize_alias(a)}
        alias_tokens.add(_normalize_alias(entry["label"]))
        alias_tokens.update(id_tokens)
        for tok in sorted(alias_tokens):
            if tok:
                register(f"alias:{tok}", idx, f"alias:{tok}")
        spatial_key = entry.get("spatial_ref").strip().lower() if entry.get("spatial_ref") else None
        if spatial_key:
            register(f"spatial:{spatial_key}", idx, f"spatial_ref:{spatial_key}")

    buckets: dict[int, list[dict[str, Any]]] = {}
    bucket_reasons: dict[int, set[str]] = {}
    for idx, entry in enumerate(entries):
        root = find(idx)
        buckets.setdefault(root, []).append(entry)
        bucket_reasons.setdefault(root, set()).update(match_reasons_per_root.get(idx, set()))

    dedup_log: list[dict[str, Any]] = []
    finalized: list[dict[str, Any]] = []
    for root in sorted(buckets.keys()):
        members = buckets[root]
        # Pick primary site_id & label deterministically by role priority (home > custom > public).
        ordered = sorted(members, key=lambda e: (_ROLE_PRIORITY[e["kind"]], e["input_id"]))
        primary = ordered[0]
        roles = {e["kind"] for e in members}
        aliases: set[str] = set()
        merged_ids: list[str] = []
        spatial_ref: str | None = None
        policy_notes: list[str] = []
        source_prov: list[dict[str, Any]] = []
        seen_prov: set[tuple[Any, Any, Any]] = set()
        access_records: list[dict[str, Any]] = []
        opening_hours: list[dict[str, Any]] = []
        seasonal_closures: list[dict[str, Any]] = []
        gates: list[dict[str, Any]] = []

        for e in members:
            merged_ids.append(e["input_id"])
            if e["input_id"] != primary["site_id"]:
                aliases.add(e["input_id"])
            aliases.update(e.get("aliases", []))
            if not spatial_ref and e.get("spatial_ref"):
                spatial_ref = e["spatial_ref"]
            for note in e.get("policy_notes", []):
                if note not in policy_notes:
                    policy_notes.append(note)
            for prov in e.get("source_provenance", []):
                pkey = (prov.get("source_id"), prov.get("url"), prov.get("checked_utc"))
                if pkey not in seen_prov:
                    source_prov.append(prov)
                    seen_prov.add(pkey)
            access_records.extend(e.get("access_records", []))
            opening_hours.extend(e.get("opening_hours", []))
            seasonal_closures.extend(e.get("seasonal_closures", []))
            if e.get("gate") is not None:
                gates.append(e["gate"])

        if len(members) > 1:
            dedup_log.append(
                {
                    "canonical_site_id": primary["site_id"],
                    "merged_ids": sorted(merged_ids),
                    "match_reasons": sorted(bucket_reasons[root]),
                    "roles_preserved": sorted(roles),
                }
            )
        finalized.append(
            {
                "site_id": primary["site_id"],
                "label": primary["label"],
                "kind": primary["kind"],
                "candidate_roles": sorted(roles),
                "deduplicated_aliases": sorted(a for a in aliases if a and a != primary["site_id"]),
                "merged_input_ids": sorted(merged_ids),
                "spatial_ref": spatial_ref,
                "policy_notes": policy_notes,
                "source_provenance": source_prov,
                "access_records": access_records,
                "opening_hours": opening_hours,
                "seasonal_closures": seasonal_closures,
                "gates": gates,
            }
        )
    return finalized, dedup_log


def _parse_provenance_times(record: dict[str, Any]) -> tuple[datetime, datetime, datetime, datetime, datetime] | None:
    try:
        released = _parse_utc(record.get("released_at"), "released_at")
        received = _parse_utc(record.get("received_at"), "received_at")
        valid_from = _parse_utc(record.get("valid_from"), "valid_from")
        valid_through = _parse_utc(record.get("valid_through"), "valid_through")
        expires_at = _parse_utc(record.get("expires_at"), "expires_at")
    except ShortlistValidationError:
        return None
    if not (released <= received and valid_from <= valid_through and received <= expires_at):
        return None
    return released, received, valid_from, valid_through, expires_at


def _is_late(record: dict[str, Any], decision_dt: datetime) -> bool:
    for key in ("released_at", "received_at"):
        raw = record.get(key)
        if raw is None:
            continue
        try:
            if _parse_utc(raw, key) > decision_dt:
                return True
        except ShortlistValidationError:
            return False
    return False


def _local_minutes_open(dt_utc: datetime, schedule: dict[str, Any]) -> bool:
    if schedule.get("always_open") is True:
        return True
    local_dt = dt_utc.astimezone(DISPLAY_ZONE)
    weekday = _WEEKDAYS[local_dt.weekday()]
    prev_weekday = _WEEKDAYS[(local_dt.weekday() - 1) % 7]
    now_min = local_dt.hour * 60 + local_dt.minute
    rules = schedule.get("rules")
    if type(rules) is not list:
        return False
    for rule in rules:
        if type(rule) is not dict:
            continue
        days_raw = rule.get("days", "all")
        if days_raw == "all":
            days = _WEEKDAY_SET
        elif type(days_raw) is list:
            days = {str(d).strip().lower()[:3] for d in days_raw}
        else:
            continue
        open_min = _parse_hhmm(rule.get("open_local"), "open_local")
        close_min = _parse_hhmm(rule.get("close_local"), "close_local")
        if open_min == close_min:
            # 24-hour open for matching weekday
            if weekday in days:
                return True
        elif open_min < close_min:
            if weekday in days and open_min <= now_min < close_min:
                return True
        else:
            # Overnight interval (e.g., 18:00 -> 04:00 next local day)
            if weekday in days and now_min >= open_min:
                return True
            if prev_weekday in days and now_min < close_min:
                return True
    return False


def _evaluate_opening_hours(
    schedules: list[dict[str, Any]],
    *,
    decision_dt: datetime,
    as_of_dt: datetime,
    arrival_dt: datetime,
    packup_end_dt: datetime,
    exit_dt: datetime,
    evidence_mode: str,
    allow_simulation: bool,
) -> tuple[list[str], list[str], list[str], list[str], list[dict[str, Any]], bool]:
    """Check opening-hour schedules in America/St_Johns across [arrival, exit].

    Returns ``(hard_reasons, unresolved_reasons, explanations, late_ids, details, saw_valid_schedule)``.
    """
    hard_reasons: list[str] = []
    unresolved_reasons: list[str] = []
    explanations: list[str] = []
    late_ids: list[str] = []
    details: list[dict[str, Any]] = []
    saw_valid = False

    for idx, sched in enumerate(schedules):
        if type(sched) is not dict:
            unresolved_reasons.append("incomplete_evidence")
            explanations.append(f"Opening-hours entry #{idx + 1} is malformed.")
            continue
        sched_id = str(sched.get("id") or f"hours-{idx + 1}")
        basis = sched.get("basis", "official_notice")
        if basis == "simulated" and evidence_mode != "simulation" and not allow_simulation:
            unresolved_reasons.append("simulation_only_not_retained")
            explanations.append(f"Opening-hours record '{sched_id}' is simulated and cannot grant retained access.")
            continue
        if _is_late(sched, decision_dt):
            late_ids.append(sched_id)
            continue
        # Validate provenance timestamps when present.
        has_any_prov = any(k in sched for k in ("released_at", "received_at", "valid_from", "valid_through", "expires_at"))
        if has_any_prov:
            parsed = _parse_provenance_times(sched)
            if parsed is None:
                unresolved_reasons.append("incomplete_evidence")
                explanations.append(f"Opening-hours record '{sched_id}' has missing or invalid timestamps.")
                continue
            _, _, valid_from, valid_through, expires_at = parsed
            if expires_at < as_of_dt or expires_at < exit_dt:
                unresolved_reasons.append("stale_evidence")
                explanations.append(
                    f"Opening-hours record '{sched_id}' expired before the planned exit ({_format_utc(expires_at)})."
                )
                continue
            if valid_from > arrival_dt or valid_through < exit_dt:
                unresolved_reasons.append("stale_evidence")
                explanations.append(
                    f"Opening-hours record '{sched_id}' does not cover the full visit interval."
                )
                continue
        else:
            unresolved_reasons.append("incomplete_evidence")
            explanations.append(f"Opening-hours record '{sched_id}' lacks release/receipt/expiry provenance.")
            continue

        # Validate schedule syntax up front.
        try:
            open_at_arrival = _local_minutes_open(arrival_dt, sched)
        except ShortlistValidationError as exc:
            unresolved_reasons.append("incomplete_evidence")
            explanations.append(f"Opening-hours record '{sched_id}' is invalid: {exc.message}")
            continue

        saw_valid = True
        if not open_at_arrival:
            arr_local = to_st_johns_display(_format_utc(arrival_dt))["iso"]
            hard_reasons.append("closed_at_arrival")
            explanations.append(
                f"Site is closed at arrival ({arr_local} {DISPLAY_TIMEZONE}) under schedule '{sched_id}'."
            )
            details.append({"schedule_id": sched_id, "open_at_arrival": False, "first_closed_utc": _format_utc(arrival_dt)})
            continue

        # Check arrival, every intervening minute boundary, and exit (inclusive).
        first_closed: datetime | None = None
        cursor = arrival_dt.replace(second=0, microsecond=0) + timedelta(minutes=1)
        step = timedelta(minutes=1)
        while cursor < exit_dt:
            if not _local_minutes_open(cursor, sched):
                first_closed = cursor
                break
            cursor = cursor + step
        if first_closed is None and not _local_minutes_open(exit_dt, sched):
            # Exact boundary equality at close_local (e.g. closing at 21:00 and exit at 21:00):
            # verify the minute strictly before exit was open; allow exact boundary exit only if
            # explicitly permitted via inclusive_close=True.
            if not sched.get("inclusive_close", False):
                first_closed = exit_dt

        if first_closed is not None:
            close_local = to_st_johns_display(_format_utc(first_closed))["iso"]
            hard_reasons.append("closes_before_packup")
            target_label = "pack-up/exit" if first_closed >= packup_end_dt else "end of observing/pack-up"
            explanations.append(
                f"Site closes at {close_local} {DISPLAY_TIMEZONE}, before {target_label} under schedule '{sched_id}'."
            )
            details.append(
                {
                    "schedule_id": sched_id,
                    "open_at_arrival": True,
                    "first_closed_utc": _format_utc(first_closed),
                    "first_closed_local": close_local,
                }
            )
        else:
            details.append({"schedule_id": sched_id, "open_at_arrival": True, "first_closed_utc": None})

    return hard_reasons, unresolved_reasons, explanations, late_ids, details, saw_valid


def _mmdd_in_range(local_mmdd: tuple[int, int], start_mmdd: tuple[int, int], end_mmdd: tuple[int, int]) -> bool:
    if start_mmdd <= end_mmdd:
        return start_mmdd <= local_mmdd <= end_mmdd
    # Wraps across New Year (e.g., 11-01 to 04-30)
    return local_mmdd >= start_mmdd or local_mmdd <= end_mmdd


def _evaluate_seasonal_closures(
    closures: list[dict[str, Any]],
    *,
    decision_dt: datetime,
    as_of_dt: datetime,
    arrival_dt: datetime,
    exit_dt: datetime,
    evidence_mode: str,
    allow_simulation: bool,
) -> tuple[list[str], list[str], list[str], list[str]]:
    hard_reasons: list[str] = []
    unresolved_reasons: list[str] = []
    explanations: list[str] = []
    late_ids: list[str] = []

    for idx, closure in enumerate(closures):
        if type(closure) is not dict:
            unresolved_reasons.append("incomplete_evidence")
            explanations.append(f"Seasonal closure entry #{idx + 1} is malformed.")
            continue
        cid = str(closure.get("id") or f"seasonal-{idx + 1}")
        basis = closure.get("basis", "official_notice")
        if basis == "simulated" and evidence_mode != "simulation" and not allow_simulation:
            unresolved_reasons.append("simulation_only_not_retained")
            explanations.append(f"Seasonal closure '{cid}' is simulated and excluded in retained mode.")
            continue
        if _is_late(closure, decision_dt):
            late_ids.append(cid)
            continue
        if any(k in closure for k in ("released_at", "received_at", "expires_at")):
            try:
                rel = _parse_utc(closure["released_at"], "released_at")
                rec = _parse_utc(closure["received_at"], "received_at")
                exp = _parse_utc(closure["expires_at"], "expires_at")
            except (KeyError, ShortlistValidationError):
                unresolved_reasons.append("incomplete_evidence")
                explanations.append(f"Seasonal closure '{cid}' has missing or invalid provenance timestamps.")
                continue
            if rel > rec or rec > exp:
                unresolved_reasons.append("incomplete_evidence")
                explanations.append(f"Seasonal closure '{cid}' has inconsistent release/receipt/expiry times.")
                continue
            if exp < as_of_dt or exp < exit_dt:
                unresolved_reasons.append("stale_evidence")
                explanations.append(f"Seasonal closure '{cid}' expired before exit; stale denial stays unresolved.")
                continue

        if "start_utc" in closure and "end_utc" in closure:
            try:
                c_start = _parse_utc(closure["start_utc"], "start_utc")
                c_end = _parse_utc(closure["end_utc"], "end_utc")
            except ShortlistValidationError:
                unresolved_reasons.append("incomplete_evidence")
                explanations.append(f"Seasonal closure '{cid}' has invalid UTC bounds.")
                continue
            if c_start <= exit_dt and c_end >= arrival_dt:
                note = str(closure.get("reason") or "Seasonal closure active during planned visit.")
                hard_reasons.append("seasonal_closure")
                explanations.append(f"{note} (closure '{cid}').")
        elif "start_local_date" in closure and "end_local_date" in closure:
            try:
                s_mmdd = _parse_mmdd(closure["start_local_date"], "start_local_date")
                e_mmdd = _parse_mmdd(closure["end_local_date"], "end_local_date")
            except ShortlistValidationError:
                unresolved_reasons.append("incomplete_evidence")
                explanations.append(f"Seasonal closure '{cid}' has invalid MM-DD bounds.")
                continue
            arr_local = arrival_dt.astimezone(DISPLAY_ZONE)
            exit_local = exit_dt.astimezone(DISPLAY_ZONE)
            arr_mmdd = (arr_local.month, arr_local.day)
            exit_mmdd = (exit_local.month, exit_local.day)
            if _mmdd_in_range(arr_mmdd, s_mmdd, e_mmdd) or _mmdd_in_range(exit_mmdd, s_mmdd, e_mmdd):
                note = str(closure.get("reason") or "Seasonal closure active during planned visit.")
                hard_reasons.append("seasonal_closure")
                explanations.append(f"{note} (closure '{cid}').")
        else:
            unresolved_reasons.append("incomplete_evidence")
            explanations.append(f"Seasonal closure '{cid}' lacks date/time bounds.")

    return hard_reasons, unresolved_reasons, explanations, late_ids


def _evaluate_gate_specs(
    gates: list[dict[str, Any]],
    *,
    decision_dt: datetime,
    as_of_dt: datetime,
    arrival_dt: datetime,
    exit_dt: datetime,
    evidence_mode: str,
    allow_simulation: bool,
) -> tuple[list[str], list[str], list[str], list[str]]:
    hard_reasons: list[str] = []
    unresolved_reasons: list[str] = []
    explanations: list[str] = []
    late_ids: list[str] = []

    for idx, gate in enumerate(gates):
        if type(gate) is not dict:
            unresolved_reasons.append("incomplete_evidence")
            explanations.append(f"Gate rule #{idx + 1} is malformed.")
            continue
        gid = str(gate.get("id") or f"gate-{idx + 1}")
        basis = gate.get("basis", "official_notice")
        if basis == "simulated" and evidence_mode != "simulation" and not allow_simulation:
            unresolved_reasons.append("simulation_only_not_retained")
            explanations.append(f"Gate rule '{gid}' is simulated and excluded in retained mode.")
            continue
        if _is_late(gate, decision_dt):
            late_ids.append(gid)
            continue
        if any(k in gate for k in ("released_at", "received_at", "expires_at")):
            try:
                rel = _parse_utc(gate["released_at"], "released_at")
                rec = _parse_utc(gate["received_at"], "received_at")
                exp = _parse_utc(gate["expires_at"], "expires_at")
            except (KeyError, ShortlistValidationError):
                unresolved_reasons.append("incomplete_evidence")
                explanations.append(f"Gate rule '{gid}' has missing or invalid provenance timestamps.")
                continue
            if rel > rec or rec > exp:
                unresolved_reasons.append("incomplete_evidence")
                explanations.append(f"Gate rule '{gid}' has inconsistent timestamps.")
                continue
            if exp < as_of_dt or exp < exit_dt:
                unresolved_reasons.append("stale_evidence")
                explanations.append(f"Gate rule '{gid}' expired before planned exit.")
                continue
        if gate.get("locked") is True:
            hard_reasons.append("gate_locked")
            explanations.append(str(gate.get("reason") or f"Gate is locked during visit (rule '{gid}')."))
            continue
        p_from = gate.get("permitted_from")
        p_through = gate.get("permitted_through")
        if p_from is not None and p_through is not None:
            try:
                open_dt = _parse_utc(p_from, "permitted_from")
                close_dt = _parse_utc(p_through, "permitted_through")
            except ShortlistValidationError:
                unresolved_reasons.append("incomplete_evidence")
                explanations.append(f"Gate rule '{gid}' has invalid permitted bounds.")
                continue
            if arrival_dt < open_dt:
                hard_reasons.append("closed_at_arrival")
                explanations.append(
                    f"Gate does not open until {to_st_johns_display(_format_utc(open_dt))['iso']} {DISPLAY_TIMEZONE}."
                )
            elif exit_dt > close_dt:
                hard_reasons.append("closes_before_packup")
                explanations.append(
                    f"Gate closes at {to_st_johns_display(_format_utc(close_dt))['iso']} {DISPLAY_TIMEZONE}, before complete exit."
                )

    return hard_reasons, unresolved_reasons, explanations, late_ids


def _active_records_for_component(
    records: list[dict[str, Any]],
    *,
    component: str,
    direction: str,
    vehicle: str,
    decision_dt: datetime,
    evidence_mode: str,
    allow_simulation: bool,
) -> tuple[list[dict[str, Any]], list[str], bool, bool]:
    """Filter, apply decision-cutoff freeze, validate, and apply supersession."""
    allowed_bases = (
        ("simulated",) if evidence_mode == "simulation"
        else ("official_notice", "operator_confirmation", "simulated") if allow_simulation
        else ("official_notice", "operator_confirmation")
    )
    late_ids: list[str] = []
    rejected_sim = False
    incomplete = False
    candidates: list[dict[str, Any]] = []

    for rec in records:
        if type(rec) is not dict:
            incomplete = True
            continue
        if rec.get("component") != component:
            continue
        rec_vehicle = rec.get("vehicle")
        if rec_vehicle != vehicle:
            continue
        rec_dir = rec.get("direction", "both")
        if rec_dir != direction and rec_dir != "both":
            continue
        basis = rec.get("basis")
        if basis not in allowed_bases:
            if basis == "simulated" and evidence_mode != "simulation" and not allow_simulation:
                rejected_sim = True
            continue
        if _is_late(rec, decision_dt):
            if isinstance(rec.get("id"), str):
                late_ids.append(rec["id"])
            continue
        candidates.append(rec)

    id_counts: dict[str, int] = {}
    for rec in candidates:
        rid = rec.get("id")
        if isinstance(rid, str) and rid.strip():
            id_counts[rid] = id_counts.get(rid, 0) + 1

    valid: list[dict[str, Any]] = []
    for rec in candidates:
        rid = rec.get("id")
        source_id = rec.get("source_id")
        revision = rec.get("revision")
        times = _parse_provenance_times(rec)
        perm = rec.get("permission")
        season = rec.get("season")
        reservation = rec.get("reservation")
        if (
            not isinstance(rid, str)
            or not rid.strip()
            or id_counts.get(rid) != 1
            or not isinstance(source_id, str)
            or not source_id.strip()
            or type(revision) is not int
            or revision <= 0
            or times is None
            or perm not in VALID_PERMISSIONS
            or season not in VALID_PERMISSIONS
            or reservation not in VALID_RESERVATIONS
        ):
            incomplete = True
            continue
        released, received, valid_from, valid_through, expires_at = times
        gate_locked = rec.get("gate_locked") is True
        permitted_from: datetime | None = None
        permitted_through: datetime | None = None
        if component == "gate" and perm == "allowed" and season == "allowed" and reservation not in ("unavailable", "unknown") and not gate_locked:
            p_from_raw = rec.get("permitted_from")
            p_through_raw = rec.get("permitted_through")
            if p_from_raw is None or p_through_raw is None:
                incomplete = True
                continue
            try:
                permitted_from = _parse_utc(p_from_raw, "permitted_from")
                permitted_through = _parse_utc(p_through_raw, "permitted_through")
            except ShortlistValidationError:
                incomplete = True
                continue
            if permitted_from > permitted_through:
                incomplete = True
                continue
        valid.append(
            {
                **rec,
                "_id": rid,
                "_released": released,
                "_received": received,
                "_valid_from": valid_from,
                "_valid_through": valid_through,
                "_expires_at": expires_at,
                "_gate_locked": gate_locked,
                "_permitted_from": permitted_from,
                "_permitted_through": permitted_through,
            }
        )

    by_id = {r["_id"]: r for r in valid}
    superseded: set[str] = set()
    for rec in valid:
        prev_id = rec.get("supersedes")
        if not isinstance(prev_id, str):
            continue
        prev = by_id.get(prev_id)
        if (
            prev is not None
            and prev["source_id"] == rec["source_id"]
            and prev.get("direction", "both") == rec.get("direction", "both")
            and prev["vehicle"] == rec["vehicle"]
            and prev["revision"] < rec["revision"]
            and prev["_released"] <= rec["_released"]
        ):
            superseded.add(prev["_id"])

    active = [r for r in valid if r["_id"] not in superseded]
    return active, sorted(set(late_ids)), incomplete, rejected_sim


def _evaluate_component(
    component: str,
    records: list[dict[str, Any]],
    *,
    vehicle: str,
    decision_dt: datetime,
    as_of_dt: datetime,
    interval_start: datetime,
    interval_end: datetime,
    evidence_mode: str,
    allow_simulation: bool,
) -> dict[str, Any]:
    direction = COMPONENT_DIRECTIONS[component]
    active, late_ids, incomplete, rejected_sim = _active_records_for_component(
        records,
        component=component,
        direction=direction,
        vehicle=vehicle,
        decision_dt=decision_dt,
        evidence_mode=evidence_mode,
        allow_simulation=allow_simulation,
    )

    allowed_ranges: list[tuple[str, datetime, datetime]] = []
    denied_ranges: list[tuple[str, datetime, datetime, str]] = []
    stale_ids: list[str] = []
    uncertain_ids: list[str] = []
    stale_denial = False
    used_sim = False

    for rec in active:
        rid = rec["_id"]
        if rec.get("basis") == "simulated":
            used_sim = True
        left = max(interval_start, rec["_valid_from"])
        right = min(interval_end, rec["_valid_through"])
        if left > right:
            stale_ids.append(rid)
            continue

        perm = rec["permission"]
        season = rec["season"]
        reservation = rec["reservation"]
        denied_reason: str | None = None
        if rec["_gate_locked"]:
            denied_reason = "gate_locked"
        elif season == "closed":
            denied_reason = "seasonal_closure"
        elif perm == "closed":
            denied_reason = "closed_at_arrival" if component == "gate" and left == interval_start else "access_closed"
        elif reservation == "unavailable":
            denied_reason = "reservation_unavailable"

        is_unknown = (perm == "unknown" or season == "unknown" or reservation == "unknown") and denied_reason is None
        open_from = left
        open_through = right
        if component == "gate" and denied_reason is None and not is_unknown:
            open_from = max(left, rec["_permitted_from"])
            open_through = min(right, rec["_permitted_through"])
        blocks = denied_reason is not None or (
            not is_unknown and (left < open_from or right > open_through)
        )

        if rec["_expires_at"] < right or rec["_expires_at"] < as_of_dt:
            stale_ids.append(rid)
            if blocks:
                stale_denial = True
            continue

        if denied_reason is not None:
            denied_ranges.append((rid, left, right, denied_reason))
        elif is_unknown:
            uncertain_ids.append(rid)
        else:
            if left < open_from:
                denied_ranges.append((rid, left, min(right, open_from - timedelta(microseconds=1)), "closed_at_arrival"))
            if right > open_through:
                denied_ranges.append((rid, max(left, open_through + timedelta(microseconds=1)), right, "closes_before_packup"))
            if open_from <= open_through:
                allowed_ranges.append((rid, open_from, open_through))

    record_ids = sorted(
        {
            *(r[0] for r in allowed_ranges),
            *(r[0] for r in denied_ranges),
            *stale_ids,
            *uncertain_ids,
        }
    )

    # Check overlapping contradictions between active allowed and denied ranges.
    for _, d_start, d_end, _ in denied_ranges:
        for _, a_start, a_end in allowed_ranges:
            if d_start <= a_end and a_start <= d_end:
                return {
                    "component": component,
                    "status": "unknown",
                    "reason": "conflicting_evidence",
                    "record_ids": record_ids,
                    "late_record_ids": late_ids,
                    "stale_denial": stale_denial,
                    "used_simulation": used_sim,
                }

    if denied_ranges:
        denied_codes = sorted({r[3] for r in denied_ranges})
        primary = denied_codes[0]
        if component == "gate" and any(r[2] == interval_end for r in denied_ranges):
            if "closes_before_packup" in denied_codes:
                primary = "closes_before_packup"
            elif "gate_locked" in denied_codes:
                primary = "gate_locked"
        return {
            "component": component,
            "status": "closed",
            "reason": primary,
            "denied_reasons": denied_codes,
            "record_ids": record_ids,
            "late_record_ids": late_ids,
            "stale_denial": stale_denial,
            "used_simulation": used_sim,
        }

    if (
        not incomplete
        and not stale_denial
        and any(a_start == interval_start and a_end == interval_end for _, a_start, a_end in allowed_ranges)
    ):
        return {
            "component": component,
            "status": "verified_open",
            "reason": "access_verified",
            "record_ids": record_ids,
            "late_record_ids": late_ids,
            "stale_denial": False,
            "used_simulation": used_sim,
        }

    if rejected_sim and not active and not stale_ids and not uncertain_ids:
        reason = "simulation_only_not_retained"
    elif stale_denial:
        reason = "stale_evidence"
    elif not incomplete and (stale_ids or allowed_ranges):
        reason = "stale_evidence"
    elif incomplete:
        reason = "incomplete_evidence"
    elif not record_ids:
        reason = "missing_access_record"
    else:
        reason = "unknown_access"

    return {
        "component": component,
        "status": "unknown",
        "reason": reason,
        "record_ids": record_ids,
        "late_record_ids": late_ids,
        "stale_denial": stale_denial,
        "used_simulation": used_sim,
    }


def _evaluate_site(
    site: dict[str, Any],
    *,
    visit: dict[str, Any],
    decision_dt: datetime,
    as_of_dt: datetime,
    vehicle: str,
    evidence_mode: str,
    allow_simulation: bool,
    catalogue_stale: bool,
) -> dict[str, Any]:
    arrival_dt = visit["arrival_dt"]
    obs_start_dt = visit["observing_start_dt"]
    obs_end_dt = visit["observing_end_dt"]
    packup_end_dt = visit["packup_end_dt"]
    exit_dt = visit["exit_dt"]

    component_intervals: dict[str, tuple[datetime, datetime]] = {
        "road_endpoint": (arrival_dt, arrival_dt),
        "parking": (arrival_dt, packup_end_dt),
        "walk": (arrival_dt, packup_end_dt),
        "observing_position": (obs_start_dt, obs_end_dt),
        "exit": (packup_end_dt, exit_dt),
        "gate": (arrival_dt, exit_dt),
    }

    components_out: dict[str, dict[str, Any]] = {}
    late_ids: set[str] = set()
    applicable_ids: set[str] = set()
    hard_reasons: list[str] = []
    unresolved_reasons: list[str] = []
    explanations: list[str] = []
    stale_denial = False
    used_sim = False

    # 1. Evaluate component-level access records.
    for comp in REQUIRED_COMPONENTS:
        start_dt, end_dt = component_intervals[comp]
        res = _evaluate_component(
            comp,
            site["access_records"],
            vehicle=vehicle,
            decision_dt=decision_dt,
            as_of_dt=as_of_dt,
            interval_start=start_dt,
            interval_end=end_dt,
            evidence_mode=evidence_mode,
            allow_simulation=allow_simulation,
        )
        components_out[comp] = res
        late_ids.update(res["late_record_ids"])
        applicable_ids.update(res["record_ids"])
        stale_denial = stale_denial or res["stale_denial"]
        used_sim = used_sim or res["used_simulation"]
        if res["status"] == "closed":
            for code in res.get("denied_reasons", [res["reason"]]):
                if code not in hard_reasons:
                    hard_reasons.append(code)
            explanations.append(f"Component '{comp}' is closed ({res['reason']}).")
        elif res["status"] == "unknown":
            if res["reason"] not in unresolved_reasons:
                unresolved_reasons.append(res["reason"])

    # 2. Evaluate explicit opening-hours schedules in America/St_Johns.
    h_hard, h_unres, h_expl, h_late, hours_details, _ = _evaluate_opening_hours(
        site["opening_hours"],
        decision_dt=decision_dt,
        as_of_dt=as_of_dt,
        arrival_dt=arrival_dt,
        packup_end_dt=packup_end_dt,
        exit_dt=exit_dt,
        evidence_mode=evidence_mode,
        allow_simulation=allow_simulation,
    )
    for code in h_hard:
        if code not in hard_reasons:
            hard_reasons.append(code)
    for code in h_unres:
        if code not in unresolved_reasons:
            unresolved_reasons.append(code)
    explanations.extend(h_expl)
    late_ids.update(h_late)

    # 3. Evaluate explicit seasonal closures.
    s_hard, s_unres, s_expl, s_late = _evaluate_seasonal_closures(
        site["seasonal_closures"],
        decision_dt=decision_dt,
        as_of_dt=as_of_dt,
        arrival_dt=arrival_dt,
        exit_dt=exit_dt,
        evidence_mode=evidence_mode,
        allow_simulation=allow_simulation,
    )
    for code in s_hard:
        if code not in hard_reasons:
            hard_reasons.append(code)
    for code in s_unres:
        if code not in unresolved_reasons:
            unresolved_reasons.append(code)
    explanations.extend(s_expl)
    late_ids.update(s_late)

    # 4. Evaluate explicit gate rules.
    g_hard, g_unres, g_expl, g_late = _evaluate_gate_specs(
        site["gates"],
        decision_dt=decision_dt,
        as_of_dt=as_of_dt,
        arrival_dt=arrival_dt,
        exit_dt=exit_dt,
        evidence_mode=evidence_mode,
        allow_simulation=allow_simulation,
    )
    for code in g_hard:
        if code not in hard_reasons:
            hard_reasons.append(code)
    for code in g_unres:
        if code not in unresolved_reasons:
            unresolved_reasons.append(code)
    explanations.extend(g_expl)
    late_ids.update(g_late)

    if catalogue_stale and "public" in site["candidate_roles"]:
        if "catalogue_stale" not in unresolved_reasons:
            unresolved_reasons.append("catalogue_stale")

    # 5. Final disposition precedence:
    #    - Conflicting active evidence -> unresolved (never excluded or eligible)
    #    - Active hard closure -> excluded (closed)
    #    - Any missing/stale/expired/incomplete/simulation-only gap -> unresolved (unknown)
    #    - All required components verified unexpired -> eligible (verified_open)
    if "conflicting_evidence" in unresolved_reasons:
        disposition = "unresolved"
        access_status = "unknown"
        reasons = sorted(set(unresolved_reasons))
        explanations.append("Conflicting active access records prevent determination; held as unresolved.")
    elif hard_reasons:
        disposition = "excluded"
        access_status = "closed"
        reasons = sorted(set(hard_reasons))
    elif unresolved_reasons:
        disposition = "unresolved"
        access_status = "unknown"
        reasons = sorted(set(unresolved_reasons))
        if stale_denial:
            explanations.append("A prior closure notice is expired or stale; held as unresolved and never defaulted to open.")
        if not explanations:
            missing = sorted(c for c, v in components_out.items() if v["status"] == "unknown")
            if site["kind"] == "home" and not applicable_ids:
                explanations.append(
                    "Home candidate is preserved as the baseline, but access confirmation records were not supplied; status remains unknown."
                )
            elif "stale_evidence" in reasons:
                explanations.append(f"Access evidence is stale or expired for: {', '.join(missing) or 'schedule'}.")
            elif "simulation_only_not_retained" in reasons:
                explanations.append("Only simulated access evidence was supplied in retained mode; status remains unknown.")
            else:
                explanations.append(
                    f"Unknown access never grants permission; unverified component(s): {', '.join(missing) or 'site'}."
                )
    else:
        disposition = "eligible"
        access_status = "verified_open"
        reasons = ["access_verified"]
        mode_label = "simulated" if (used_sim or evidence_mode == "simulation") else "retained"
        explanations.append(
            f"All required access components verified unexpired through exit under {mode_label} evidence."
        )

    site_evidence_mode = (
        "simulation" if (used_sim or evidence_mode == "simulation")
        else ("retained" if applicable_ids else "unknown")
    )
    freshness = (
        "stale" if ("stale_evidence" in reasons or "catalogue_stale" in reasons)
        else ("unavailable" if not applicable_ids and disposition == "unresolved" else "current")
    )

    return {
        "site_id": site["site_id"],
        "label": site["label"],
        "kind": site["kind"],
        "candidate_roles": site["candidate_roles"],
        "deduplicated_aliases": site["deduplicated_aliases"],
        "disposition": disposition,
        "access_status": access_status,
        "reasons": reasons,
        "explanations": explanations,
        "evidence_mode": site_evidence_mode,
        "simulated": site_evidence_mode == "simulation",
        "freshness_status": freshness,
        "stale_denial": stale_denial,
        "private_coordinates_redacted": True,
        "spatial_ref": site["spatial_ref"],
        "policy_notes": site["policy_notes"],
        "source_provenance": site["source_provenance"],
        "applicable_record_ids": sorted(applicable_ids),
        "late_record_ids_excluded": sorted(late_ids),
        "opening_hours_check": hours_details,
        "components": components_out,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


def _compute_shortlist_revision(payload: dict[str, Any]) -> str:
    digest_basis = {
        "schema_version": payload["schema_version"],
        "decision_cutoff_utc": payload["decision_cutoff_utc"],
        "as_of_utc": payload["as_of_utc"],
        "visit": {
            k: payload["visit"][k]
            for k in ("arrival_utc", "observing_start_utc", "observing_end_utc", "packup_end_utc", "exit_utc")
        },
        "vehicle": payload["vehicle"],
        "evidence_mode": payload["evidence_mode"],
        "evidence_status": payload["evidence_status"],
        "unavailable_reasons": payload["unavailable_reasons"],
        "catalogue_id": payload["provenance"]["catalogue_id"],
        "eligible": [(s["site_id"], s["reasons"], s["applicable_record_ids"]) for s in payload["eligible"]],
        "excluded": [(s["site_id"], s["reasons"], s["applicable_record_ids"]) for s in payload["excluded"]],
        "unresolved": [(s["site_id"], s["reasons"], s["applicable_record_ids"]) for s in payload["unresolved"]],
        "late_records_excluded": payload["late_records_excluded"],
    }
    return hashlib.sha256(canonical_json(digest_basis).encode("utf-8")).hexdigest()


def _unavailable_response(
    *,
    decision_iso: str,
    as_of_iso: str,
    visit_public: dict[str, Any],
    vehicle: str,
    evidence_mode: str,
    unavailable_reasons: list[str],
    catalogue_id: str | None = None,
    catalogue_checked_utc: str | None = None,
) -> dict[str, Any]:
    result = {
        "schema_version": SCHEMA_VERSION,
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": decision_iso,
        "decision_cutoff_local": to_st_johns_display(decision_iso),
        "as_of_utc": as_of_iso,
        "as_of_local": to_st_johns_display(as_of_iso),
        "visit": visit_public,
        "vehicle": vehicle,
        "evidence_mode": evidence_mode,
        "evidence_status": "unavailable",
        "silent_fallback_permitted": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "unavailable_reasons": sorted(set(unavailable_reasons)),
        "summary": {
            "total_input_candidates": 0,
            "total_unique_sites": 0,
            "duplicates_removed": 0,
            "eligible_count": 0,
            "excluded_count": 0,
            "unresolved_count": 0,
            "late_records_excluded_count": 0,
        },
        "eligible": [],
        "excluded": [],
        "unresolved": [],
        "deduplication_log": [],
        "late_records_excluded": [],
        "provenance": {
            "catalogue_id": catalogue_id,
            "catalogue_checked_utc": catalogue_checked_utc,
            "sources": [],
        },
    }
    result["shortlist_revision"] = _compute_shortlist_revision(result)
    return result


def build_site_shortlist(request: dict[str, Any], *, catalogue_path: str | Path | None = None) -> dict[str, Any]:
    """Build a deterministic, access-checked public observing site shortlist.

    Args:
        request: Validated request mapping with ``decision_cutoff_utc``,
            ``visit``, and optional ``as_of_utc``, ``vehicle``, ``evidence_mode``,
            ``allow_simulation``, ``use_catalogue``, ``home``,
            ``custom_candidates``, ``sites``, and ``include_catalogue_ids``.
        catalogue_path: Optional local JSON catalogue path. When specified and
            missing/invalid, returns ``evidence_status: "unavailable"`` with
            zero silent fallback to the built-in catalogue.
    """
    if type(request) is not dict:
        raise ShortlistValidationError("invalid_type", "Shortlist request must be a JSON object.")
    _check_no_private_coordinates(request)

    allowed_top = {
        "decision_cutoff_utc",
        "as_of_utc",
        "visit",
        "vehicle",
        "evidence_mode",
        "allow_simulation",
        "use_catalogue",
        "home",
        "custom_candidates",
        "sites",
        "include_catalogue_ids",
    }
    extra = sorted(set(request.keys()) - allowed_top)
    if extra:
        raise ShortlistValidationError("unexpected_field", f"Unexpected field(s): {', '.join(extra)}.")
    if "decision_cutoff_utc" not in request:
        raise ShortlistValidationError("missing_field", "'decision_cutoff_utc' is required.")
    if "visit" not in request:
        raise ShortlistValidationError("missing_field", "'visit' is required.")

    decision_dt = _parse_utc(request["decision_cutoff_utc"], "decision_cutoff_utc")
    as_of_dt = (
        _parse_utc(request["as_of_utc"], "as_of_utc")
        if request.get("as_of_utc") is not None
        else decision_dt
    )
    decision_iso = _format_utc(decision_dt)
    as_of_iso = _format_utc(as_of_dt)

    vehicle = request.get("vehicle", "passenger_car")
    if vehicle not in VALID_VEHICLES:
        raise ShortlistValidationError("invalid_vehicle", f"'vehicle' must be one of: {', '.join(VALID_VEHICLES)}.")
    evidence_mode = request.get("evidence_mode", "retained")
    if evidence_mode not in VALID_EVIDENCE_MODES:
        raise ShortlistValidationError(
            "invalid_evidence_mode",
            f"'evidence_mode' must be one of: {', '.join(VALID_EVIDENCE_MODES)}.",
        )
    allow_simulation = request.get("allow_simulation", False)
    if type(allow_simulation) is not bool:
        raise ShortlistValidationError("invalid_boolean", "'allow_simulation' must be a boolean.")
    use_catalogue = request.get("use_catalogue", True)
    if type(use_catalogue) is not bool:
        raise ShortlistValidationError("invalid_boolean", "'use_catalogue' must be a boolean.")

    visit = _normalize_visit(request["visit"], decision_dt)

    # Load catalogue without silent fallback on missing/invalid caller file.
    catalogue_entries: list[dict[str, Any]] = []
    catalogue_id: str | None = None
    catalogue_checked_utc: str | None = None
    catalogue_stale = False
    unavailable_reasons: list[str] = []

    if catalogue_path is not None:
        try:
            loaded = load_site_catalogue(catalogue_path)
        except ShortlistValidationError as exc:
            return _unavailable_response(
                decision_iso=decision_iso,
                as_of_iso=as_of_iso,
                visit_public=visit["public"],
                vehicle=vehicle,
                evidence_mode=evidence_mode,
                unavailable_reasons=[exc.code],
            )
        catalogue_id = loaded["catalogue_id"]
        catalogue_checked_utc = loaded["checked_utc"]
        checked_dt = _parse_utc(catalogue_checked_utc, "checked_utc")
        max_age = timedelta(days=loaded["max_age_days"])
        if as_of_dt - checked_dt > max_age:
            catalogue_stale = True
            unavailable_reasons.append("catalogue_stale")
        catalogue_entries = loaded["sites"]
    elif use_catalogue:
        catalogue_id = CATALOGUE_ID
        catalogue_checked_utc = CATALOGUE_CHECKED_UTC
        checked_dt = _parse_utc(CATALOGUE_CHECKED_UTC, "checked_utc")
        if as_of_dt - checked_dt > timedelta(days=CATALOGUE_MAX_AGE_DAYS):
            catalogue_stale = True
            unavailable_reasons.append("catalogue_stale")
        catalogue_entries = [deepcopy(e) for e in PUBLIC_SITE_CATALOGUE]

    include_ids = request.get("include_catalogue_ids")
    if include_ids is not None:
        if type(include_ids) is not list or any(type(i) is not str for i in include_ids):
            raise ShortlistValidationError("invalid_filter", "'include_catalogue_ids' must be a list of strings.")
        wanted = {_normalize_alias(i) for i in include_ids}
        catalogue_entries = [
            e for e in catalogue_entries
            if _normalize_alias(e["site_id"]) in wanted
            or any(_normalize_alias(a) in wanted for a in e.get("aliases", []))
        ]

    # Collect raw candidate inputs: home + custom pins + caller public sites + catalogue entries.
    raw_inputs: list[dict[str, Any]] = []
    idx = 0
    if request.get("home") is not None:
        raw_inputs.append(_normalize_candidate_input(request["home"], "home", idx))
        idx += 1
    else:
        # Always include a redacted baseline home candidate.
        raw_inputs.append(
            _normalize_candidate_input(
                {"site_id": "home", "label": "Home (baseline)", "kind": "home"},
                "home",
                idx,
            )
        )
        idx += 1

    custom_list = request.get("custom_candidates", [])
    if type(custom_list) is not list:
        raise ShortlistValidationError("invalid_candidates", "'custom_candidates' must be a list.")
    for item in custom_list:
        raw_inputs.append(_normalize_candidate_input(item, "custom", idx))
        idx += 1

    extra_sites = request.get("sites", [])
    if type(extra_sites) is not list:
        raise ShortlistValidationError("invalid_sites", "'sites' must be a list.")
    for item in extra_sites:
        raw_inputs.append(_normalize_candidate_input(item, None, idx))
        idx += 1

    for item in catalogue_entries:
        raw_inputs.append(_normalize_candidate_input(item, "public", idx))
        idx += 1

    if not use_catalogue and catalogue_path is None and not extra_sites and not custom_list:
        unavailable_reasons.append("site_catalogue_missing")
        # Return explicit unavailable status with zero silent fixture fallback.
        return _unavailable_response(
            decision_iso=decision_iso,
            as_of_iso=as_of_iso,
            visit_public=visit["public"],
            vehicle=vehicle,
            evidence_mode=evidence_mode,
            unavailable_reasons=unavailable_reasons,
        )

    deduped, dedup_log = _deduplicate_candidates(raw_inputs)
    evaluated = [
        _evaluate_site(
            site,
            visit=visit,
            decision_dt=decision_dt,
            as_of_dt=as_of_dt,
            vehicle=vehicle,
            evidence_mode=evidence_mode,
            allow_simulation=allow_simulation,
            catalogue_stale=catalogue_stale,
        )
        for site in deduped
    ]
    evaluated.sort(key=lambda s: (_ROLE_PRIORITY[s["kind"]], s["site_id"]))

    eligible = [s for s in evaluated if s["disposition"] == "eligible"]
    excluded = [s for s in evaluated if s["disposition"] == "excluded"]
    unresolved = [s for s in evaluated if s["disposition"] == "unresolved"]
    all_late = sorted({rid for s in evaluated for rid in s["late_record_ids_excluded"]})

    # Collect unique source provenance references.
    sources_seen: dict[tuple[Any, Any, Any], dict[str, Any]] = {}
    for s in evaluated:
        for prov in s["source_provenance"]:
            key = (prov.get("source_id"), prov.get("url"), prov.get("checked_utc"))
            if key not in sources_seen:
                sources_seen[key] = prov

    if catalogue_stale:
        evidence_status = "stale"
    elif not eligible and not excluded and unresolved:
        evidence_status = "unavailable"
        if "no_verified_access_evidence" not in unavailable_reasons:
            unavailable_reasons.append("no_verified_access_evidence")
    elif unresolved:
        evidence_status = "partial"
    else:
        evidence_status = "ready"

    result = {
        "schema_version": SCHEMA_VERSION,
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": decision_iso,
        "decision_cutoff_local": to_st_johns_display(decision_iso),
        "as_of_utc": as_of_iso,
        "as_of_local": to_st_johns_display(as_of_iso),
        "visit": visit["public"],
        "vehicle": vehicle,
        "evidence_mode": evidence_mode,
        "evidence_status": evidence_status,
        "silent_fallback_permitted": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "unavailable_reasons": sorted(set(unavailable_reasons)),
        "summary": {
            "total_input_candidates": len(raw_inputs),
            "total_unique_sites": len(evaluated),
            "duplicates_removed": len(raw_inputs) - len(evaluated),
            "eligible_count": len(eligible),
            "excluded_count": len(excluded),
            "unresolved_count": len(unresolved),
            "late_records_excluded_count": len(all_late),
        },
        "eligible": eligible,
        "excluded": excluded,
        "unresolved": unresolved,
        "deduplication_log": dedup_log,
        "late_records_excluded": all_late,
        "provenance": {
            "catalogue_id": catalogue_id,
            "catalogue_checked_utc": catalogue_checked_utc,
            "sources": list(sources_seen.values()),
        },
    }
    _check_no_private_coordinates(result)
    result["shortlist_revision"] = _compute_shortlist_revision(result)
    return result
