"""Versioned Avalon observing plan contract, validators, and revision store.

Unifies M5's separated selections (map pins, event catalogue picks, V4 Trip
settings, and explicit #739 pinned replay) into one validated contract whose
deterministic SHA-256 revision drives invalidation across Map, Compare, and Trip.

Follows ADR 0001 (UTC joins, America/St_Johns display, explicit release/receipt/
valid times, decision-cutoff freeze) and ADR 0002 (traceable provenance, explicit
unavailable/stale/expired states, no silent fixture fallback, no uncalibrated
trip-success probability claims).
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import re
from typing import Any, Callable
from zoneinfo import ZoneInfo


PLAN_SCHEMA_VERSION = "avalon-observing-plan/v1"
DISPLAY_TIMEZONE = "America/St_Johns"
DISPLAY_ZONE = ZoneInfo(DISPLAY_TIMEZONE)

PLAN_KINDS = ("live", "upcoming", "tonight", "custom", "pinned-replay")
EVENT_CLASSES = (
    "planet",
    "eclipse",
    "aurora",
    "field",
    "radiant",
    "comet",
    "occultation",
    "illuminated-pass",
    "custom",
)
EVIDENCE_KINDS = ("provider", "retained", "simulation", "unknown")
OBSERVING_METHODS = ("visual", "camera", "telescope")
TIMING_MODES = ("continuous", "scheduled")
PATH_MODELS = ("stationary", "advected", "advected-wide", "strips")
ORIGIN_KINDS = ("public-site", "session-alias")
MAP_PIN_KINDS = ("public-site", "session-pin")
DARKNESS_PREFERENCES = ("astronomical", "nautical", "civil", "any")
FRESHNESS_STATUSES = ("current", "stale", "expired", "unavailable", "unverified")
EVIDENCE_STATUSES = ("ready", "partial", "unavailable", "stale", "expired")
PROBABILITY_CLAIM_STATUSES = ("none", "provider-attributed-only", "uncalibrated-withheld")
VIEW_NAMES = ("map", "compare", "trip")
VIEW_STATUSES = ("fresh", "invalidated", "unavailable")

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SITE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_RFC3339_OFFSET_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?(Z|z|([+-])(\d{2}):(\d{2}))$"
)
_LOCAL_WALL_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?$"
)
_FORBIDDEN_COORDINATE_KEYS = frozenset(
    {"lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps"}
)

REVISION_FIELDS = (
    "schema_version",
    "plan_id",
    "plan_kind",
    "replay_ref",
    "event",
    "observer",
    "observing_mode",
    "interval",
    "decision_cutoff",
    "constraints",
)


class PlanValidationError(ValueError):
    """Raised when an observing plan input violates the versioned contract."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _check_no_forbidden_keys(mapping: dict[str, Any], path: str) -> None:
    for key in mapping:
        if key.lower() in _FORBIDDEN_COORDINATE_KEYS:
            raise PlanValidationError(
                "private_coordinates_forbidden",
                f"Private coordinate field '{path}{key}' is not permitted in an observing plan.",
            )


def _require_dict(value: Any, allowed_keys: tuple[str, ...], path: str) -> dict[str, Any]:
    if type(value) is not dict:
        raise PlanValidationError("invalid_type", f"Expected object at '{path}'.")
    _check_no_forbidden_keys(value, f"{path}.")
    expected = set(allowed_keys)
    actual = set(value.keys())
    extra = sorted(actual - expected)
    if extra:
        raise PlanValidationError(
            "unexpected_field",
            f"Unexpected field(s) at '{path}': {', '.join(extra)}.",
        )
    missing = sorted(expected - actual)
    if missing:
        raise PlanValidationError(
            "missing_field",
            f"Missing required field(s) at '{path}': {', '.join(missing)}.",
        )
    return value


def _require_str(value: Any, label: str, *, min_len: int = 1, max_len: int = 128,
                 pattern: re.Pattern[str] | None = None) -> str:
    if type(value) is not str or len(value) < min_len or len(value) > max_len:
        raise PlanValidationError("invalid_string", f"'{label}' must be a bounded non-empty string.")
    if pattern is not None and not pattern.fullmatch(value):
        raise PlanValidationError("invalid_format", f"'{label}' does not match required format.")
    return value


def _require_nullable_str(value: Any, label: str, *, max_len: int = 128,
                          pattern: re.Pattern[str] | None = None) -> str | None:
    if value is None:
        return None
    return _require_str(value, label, min_len=1, max_len=max_len, pattern=pattern)


def _require_enum(value: Any, allowed: tuple[str, ...], label: str) -> str:
    if type(value) is not str or value not in allowed:
        raise PlanValidationError(
            "invalid_enum",
            f"'{label}' must be one of: {', '.join(allowed)}.",
        )
    return value


def _require_bool(value: Any, label: str) -> bool:
    if type(value) is not bool:
        raise PlanValidationError("invalid_boolean", f"'{label}' must be a boolean.")
    return value


def _normalize_number(value: int | float) -> int | float:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _require_number(value: Any, label: str, *, positive: bool = False,
                    minimum: float = 0.0, maximum: float | None = None) -> int | float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise PlanValidationError("invalid_number", f"'{label}' must be a finite number.")
    if positive and value <= 0:
        raise PlanValidationError("invalid_range", f"'{label}' must be positive.")
    if not positive and value < minimum:
        raise PlanValidationError("invalid_range", f"'{label}' must be >= {minimum}.")
    if maximum is not None and value > maximum:
        raise PlanValidationError("invalid_range", f"'{label}' must be <= {maximum}.")
    return _normalize_number(value)


def _format_utc(dt: datetime) -> str:
    utc_dt = dt.astimezone(timezone.utc)
    base = utc_dt.strftime("%Y-%m-%dT%H:%M:%S")
    if utc_dt.microsecond:
        frac = f"{utc_dt.microsecond:06d}".rstrip("0")
        return f"{base}.{frac}Z"
    return f"{base}Z"


def _format_offset(offset: timedelta) -> str:
    total_seconds = int(offset.total_seconds())
    sign = "+" if total_seconds >= 0 else "-"
    total_seconds = abs(total_seconds)
    hours, rem = divmod(total_seconds, 3600)
    minutes = rem // 60
    return f"{sign}{hours:02d}:{minutes:02d}"


def parse_rfc3339_instant(value: Any, label: str = "timestamp") -> datetime:
    """Strictly parse an RFC 3339 timestamp with an explicit UTC offset.

    Rejects naive timestamps, ambiguous DST wall times without offset,
    lowercase/non-standard separators, and out-of-range offsets.
    """
    if type(value) is not str:
        raise PlanValidationError("invalid_timestamp", f"'{label}' must be an RFC 3339 string with offset.")
    match = _RFC3339_OFFSET_RE.fullmatch(value)
    if not match:
        raise PlanValidationError(
            "missing_or_invalid_offset",
            f"'{label}' must be RFC 3339 with explicit UTC offset (Z or ±HH:MM).",
        )
    year, month, day, hour, minute, second = (int(match.group(i)) for i in range(1, 7))
    frac_str = match.group(7) or ""
    microsecond = int(frac_str.ljust(6, "0")) if frac_str else 0
    tz_part = match.group(8)
    if tz_part in ("Z", "z"):
        tz = timezone.utc
    else:
        sign = 1 if match.group(9) == "+" else -1
        off_h, off_m = int(match.group(10)), int(match.group(11))
        if off_h > 23 or off_m > 59:
            raise PlanValidationError("invalid_offset", f"'{label}' has an out-of-range UTC offset.")
        tz = timezone(timedelta(minutes=sign * (off_h * 60 + off_m)))
    try:
        dt = datetime(year, month, day, hour, minute, second, microsecond, tzinfo=tz)
    except ValueError as exc:
        raise PlanValidationError("invalid_timestamp", f"'{label}' is not a valid calendar instant.") from exc
    return dt.astimezone(timezone.utc)


def _require_utc_str(value: Any, label: str) -> str:
    return _format_utc(parse_rfc3339_instant(value, label))


def _require_nullable_utc_str(value: Any, label: str) -> str | None:
    if value is None:
        return None
    return _require_utc_str(value, label)


def parse_local_wall_time(
    value: Any,
    tz_name: str = DISPLAY_TIMEZONE,
    *,
    label: str = "local_time",
) -> datetime:
    """Parse a timestamp in tz_name, rejecting ambiguous DST and gap wall times.

    If value includes an explicit UTC offset (Z or ±HH:MM), verifies that the
    offset matches tz_name at that UTC instant (so an ambiguous fall-back hour
    like 2026-11-01T01:30:00-02:30 vs -03:30 is unambiguously resolved).
    If value omits an offset, rejects ambiguous (fold) and nonexistent (gap)
    wall times explicitly.
    """
    if tz_name != DISPLAY_TIMEZONE:
        zone = ZoneInfo(tz_name)
    else:
        zone = DISPLAY_ZONE
    if type(value) is not str:
        raise PlanValidationError("invalid_timestamp", f"'{label}' must be a string.")
    if _RFC3339_OFFSET_RE.fullmatch(value):
        utc_dt = parse_rfc3339_instant(value, label)
        local_dt = utc_dt.astimezone(zone)
        match = _RFC3339_OFFSET_RE.fullmatch(value)
        assert match is not None
        if match.group(8) not in ("Z", "z"):
            sign = 1 if match.group(9) == "+" else -1
            supplied_offset = timedelta(minutes=sign * (int(match.group(10)) * 60 + int(match.group(11))))
            actual_offset = local_dt.utcoffset()
            if supplied_offset != actual_offset:
                raise PlanValidationError(
                    "dst_offset_mismatch",
                    f"'{label}' offset {_format_offset(supplied_offset)} does not match "
                    f"{tz_name} ({_format_offset(actual_offset)}) at that instant.",
                )
        return utc_dt

    match = _LOCAL_WALL_RE.fullmatch(value)
    if not match:
        raise PlanValidationError(
            "missing_or_invalid_offset",
            f"'{label}' must include an explicit UTC offset (Z or ±HH:MM).",
        )
    year, month, day, hour, minute, second = (int(match.group(i)) for i in range(1, 7))
    frac_str = match.group(7) or ""
    microsecond = int(frac_str.ljust(6, "0")) if frac_str else 0
    try:
        naive0 = datetime(year, month, day, hour, minute, second, microsecond, tzinfo=zone, fold=0)
        naive1 = datetime(year, month, day, hour, minute, second, microsecond, tzinfo=zone, fold=1)
    except ValueError as exc:
        raise PlanValidationError("invalid_timestamp", f"'{label}' is not a valid calendar date/time.") from exc

    utc0 = naive0.astimezone(timezone.utc)
    utc1 = naive1.astimezone(timezone.utc)
    roundtrip0 = utc0.astimezone(zone).replace(tzinfo=None)
    roundtrip1 = utc1.astimezone(zone).replace(tzinfo=None)
    target_naive = datetime(year, month, day, hour, minute, second, microsecond)

    if roundtrip0 != target_naive or roundtrip1 != target_naive:
        raise PlanValidationError(
            "nonexistent_dst_instant",
            f"'{label}' ({value}) does not exist in {tz_name} (spring-forward gap).",
        )
    if utc0 != utc1:
        raise PlanValidationError(
            "ambiguous_dst_instant",
            f"'{label}' ({value}) is ambiguous in {tz_name} (fall-back overlap); explicit UTC offset required.",
        )
    return utc0


def to_st_johns_display(utc_iso: str) -> dict[str, Any]:
    """Convert a UTC RFC 3339 instant to America/St_Johns display with round-trip check."""
    utc_dt = parse_rfc3339_instant(utc_iso, "utc_iso")
    local_dt = utc_dt.astimezone(DISPLAY_ZONE)
    offset = local_dt.utcoffset()
    assert offset is not None
    offset_str = _format_offset(offset)
    base = local_dt.strftime("%Y-%m-%dT%H:%M:%S")
    if local_dt.microsecond:
        frac = f"{local_dt.microsecond:06d}".rstrip("0")
        iso = f"{base}.{frac}{offset_str}"
    else:
        iso = f"{base}{offset_str}"
    # Verify exact round-trip back to UTC.
    if parse_rfc3339_instant(iso, "roundtrip") != utc_dt:
        raise PlanValidationError("roundtrip_mismatch", "America/St_Johns conversion failed round-trip check.")
    return {
        "iso": iso,
        "zone": local_dt.tzname() or DISPLAY_TIMEZONE,
        "offset": offset_str,
        "fold": int(local_dt.fold),
        "local_date": local_dt.strftime("%Y-%m-%d"),
    }


def _canonicalize_for_json(value: Any) -> Any:
    if type(value) is dict:
        return {k: _canonicalize_for_json(value[k]) for k in sorted(value.keys())}
    if type(value) is list:
        return [_canonicalize_for_json(item) for item in value]
    if type(value) is float:
        return _normalize_number(value)
    return value


def canonical_json(value: Any) -> str:
    """Serialize value as deterministic compact JSON with sorted keys."""
    return json.dumps(_canonicalize_for_json(value), separators=(",", ":"), sort_keys=True, ensure_ascii=True)


def revision_payload(plan: dict[str, Any]) -> dict[str, Any]:
    """Extract the canonical decision-affecting payload that defines plan revision."""
    return {
        "schema_version": plan["schema_version"],
        "plan_id": plan["plan_id"],
        "plan_kind": plan["plan_kind"],
        "replay_ref": plan["replay_ref"],
        "event": plan["event"],
        "observer": plan["observer"],
        "observing_mode": plan["observing_mode"],
        "interval": {
            "start_utc": plan["interval"]["start_utc"],
            "end_utc": plan["interval"]["end_utc"],
            "display_timezone": plan["interval"]["display_timezone"],
        },
        "decision_cutoff": {
            "cutoff_utc": plan["decision_cutoff"]["cutoff_utc"],
        },
        "constraints": plan["constraints"],
    }


def compute_plan_revision(plan: dict[str, Any]) -> str:
    """Compute the deterministic SHA-256 hex digest for a plan's decision-affecting fields."""
    digest = hashlib.sha256(canonical_json(revision_payload(plan)).encode("utf-8")).hexdigest()
    return digest


def _changed_fields(previous: dict[str, Any], current: dict[str, Any]) -> list[str]:
    prev_p = revision_payload(previous)
    curr_p = revision_payload(current)
    return sorted(
        key for key in prev_p.keys() | curr_p.keys()
        if canonical_json(prev_p.get(key)) != canonical_json(curr_p.get(key))
    )


def _validate_replay_ref(raw: Any, plan_kind: str) -> dict[str, Any] | None:
    if plan_kind == "pinned-replay":
        if raw is None:
            raise PlanValidationError(
                "missing_replay_ref",
                "plan_kind 'pinned-replay' requires an explicit replay_ref with explicit_selection=true.",
            )
        rec = _require_dict(
            raw,
            ("issue", "pin_id", "source_receipt_utc", "expires_utc", "explicit_selection"),
            "replay_ref",
        )
        issue = rec["issue"]
        if type(issue) is not int or issue < 1:
            raise PlanValidationError("invalid_issue", "'replay_ref.issue' must be a positive integer.")
        pin_id = _require_str(rec["pin_id"], "replay_ref.pin_id")
        receipt = _require_utc_str(rec["source_receipt_utc"], "replay_ref.source_receipt_utc")
        expires = _require_nullable_utc_str(rec["expires_utc"], "replay_ref.expires_utc")
        if rec["explicit_selection"] is not True:
            raise PlanValidationError(
                "implicit_replay_forbidden",
                "Pinned replay must be explicitly selected (replay_ref.explicit_selection must be true).",
            )
        return {
            "issue": issue,
            "pin_id": pin_id,
            "source_receipt_utc": receipt,
            "expires_utc": expires,
            "explicit_selection": True,
        }
    if raw is not None:
        raise PlanValidationError(
            "unexpected_replay_ref",
            f"plan_kind '{plan_kind}' must set replay_ref to null (pinned replays cannot load silently).",
        )
    return None


def _validate_event(raw: Any) -> dict[str, Any]:
    rec = _require_dict(raw, ("event_id", "event_class", "target_id", "evidence_kind", "provider"), "event")
    prov = _require_dict(
        rec["provider"],
        ("source_id", "edition", "release_utc", "receipt_utc", "expires_utc", "content_sha256"),
        "event.provider",
    )
    return {
        "event_id": _require_str(rec["event_id"], "event.event_id"),
        "event_class": _require_enum(rec["event_class"], EVENT_CLASSES, "event.event_class"),
        "target_id": _require_str(rec["target_id"], "event.target_id"),
        "evidence_kind": _require_enum(rec["evidence_kind"], EVIDENCE_KINDS, "event.evidence_kind"),
        "provider": {
            "source_id": _require_str(prov["source_id"], "event.provider.source_id"),
            "edition": _require_nullable_str(prov["edition"], "event.provider.edition"),
            "release_utc": _require_nullable_utc_str(prov["release_utc"], "event.provider.release_utc"),
            "receipt_utc": _require_nullable_utc_str(prov["receipt_utc"], "event.provider.receipt_utc"),
            "expires_utc": _require_nullable_utc_str(prov["expires_utc"], "event.provider.expires_utc"),
            "content_sha256": _require_nullable_str(
                prov["content_sha256"], "event.provider.content_sha256", max_len=64, pattern=_SHA256_RE
            ),
        },
    }


def _validate_observer(raw: Any) -> dict[str, Any]:
    rec = _require_dict(
        raw, ("origin_ref", "candidate_site_ids", "map_pin_ref", "display_timezone"), "observer"
    )
    origin = _require_dict(
        rec["origin_ref"], ("kind", "id", "label", "private_coordinates_redacted"), "observer.origin_ref"
    )
    origin_kind = _require_enum(origin["kind"], ORIGIN_KINDS, "observer.origin_ref.kind")
    origin_id = _require_str(origin["id"], "observer.origin_ref.id")
    origin_label = _require_str(origin["label"], "observer.origin_ref.label")
    redacted = _require_bool(origin["private_coordinates_redacted"], "observer.origin_ref.private_coordinates_redacted")
    if origin_kind == "session-alias" and not redacted:
        raise PlanValidationError(
            "private_origin_not_redacted",
            "Session-alias origins must set private_coordinates_redacted=true in shared plans.",
        )

    candidates = rec["candidate_site_ids"]
    if type(candidates) is not list or not (1 <= len(candidates) <= 32):
        raise PlanValidationError(
            "invalid_candidates",
            "'observer.candidate_site_ids' must be a non-empty list of at most 32 site IDs.",
        )
    norm_candidates = [_require_str(s, "observer.candidate_site_ids[]", max_len=64, pattern=_SITE_ID_RE)
                       for s in candidates]
    if len(set(norm_candidates)) != len(norm_candidates):
        raise PlanValidationError(
            "duplicate_candidates",
            "'observer.candidate_site_ids' must contain distinct site IDs.",
        )

    pin_raw = rec["map_pin_ref"]
    if pin_raw is None:
        map_pin = None
    else:
        pin = _require_dict(pin_raw, ("kind", "ref_id"), "observer.map_pin_ref")
        map_pin = {
            "kind": _require_enum(pin["kind"], MAP_PIN_KINDS, "observer.map_pin_ref.kind"),
            "ref_id": _require_str(pin["ref_id"], "observer.map_pin_ref.ref_id"),
        }

    tz_name = rec["display_timezone"]
    if tz_name != DISPLAY_TIMEZONE:
        raise PlanValidationError(
            "invalid_display_timezone",
            f"'observer.display_timezone' must be '{DISPLAY_TIMEZONE}'.",
        )
    return {
        "origin_ref": {
            "kind": origin_kind,
            "id": origin_id,
            "label": origin_label,
            "private_coordinates_redacted": redacted,
        },
        "candidate_site_ids": norm_candidates,
        "map_pin_ref": map_pin,
        "display_timezone": DISPLAY_TIMEZONE,
    }


def _validate_observing_mode(raw: Any) -> dict[str, Any]:
    rec = _require_dict(
        raw,
        ("method", "timing_mode", "minimum_continuous_seconds", "scheduled_exposure_seconds", "band", "path_models"),
        "observing_mode",
    )
    method = _require_enum(rec["method"], OBSERVING_METHODS, "observing_mode.method")
    timing_mode = _require_enum(rec["timing_mode"], TIMING_MODES, "observing_mode.timing_mode")
    min_cont = _require_number(
        rec["minimum_continuous_seconds"], "observing_mode.minimum_continuous_seconds", positive=True
    )
    sched_raw = rec["scheduled_exposure_seconds"]
    if timing_mode == "scheduled":
        sched_sec = _require_number(
            sched_raw, "observing_mode.scheduled_exposure_seconds", positive=True
        )
    elif sched_raw is not None:
        raise PlanValidationError(
            "unexpected_scheduled_exposure",
            "scheduled_exposure_seconds must be null when timing_mode is 'continuous'.",
        )
    else:
        sched_sec = None
    band = _require_nullable_str(rec["band"], "observing_mode.band", max_len=64)
    models = rec["path_models"]
    if type(models) is not list or not models:
        raise PlanValidationError("invalid_path_models", "'observing_mode.path_models' must be a non-empty list.")
    if any(type(m) is not str or m not in PATH_MODELS for m in models):
        raise PlanValidationError(
            "invalid_path_models",
            f"'observing_mode.path_models' entries must be in: {', '.join(PATH_MODELS)}.",
        )
    if len(set(models)) != len(models):
        raise PlanValidationError("duplicate_path_models", "'observing_mode.path_models' must be distinct.")
    ordered_models = [m for m in PATH_MODELS if m in models]
    return {
        "method": method,
        "timing_mode": timing_mode,
        "minimum_continuous_seconds": min_cont,
        "scheduled_exposure_seconds": sched_sec,
        "band": band,
        "path_models": ordered_models,
    }


def _normalize_interval(raw: Any) -> dict[str, Any]:
    if type(raw) is not dict:
        raise PlanValidationError("invalid_type", "Expected object at 'interval'.")
    _check_no_forbidden_keys(raw, "interval.")
    if "start_utc" not in raw or "end_utc" not in raw:
        raise PlanValidationError("missing_field", "'interval' requires 'start_utc' and 'end_utc'.")
    allowed = {
        "start_utc",
        "end_utc",
        "display_timezone",
        "start_local",
        "end_local",
        "crosses_local_midnight",
        "duration_seconds",
    }
    extra = sorted(set(raw.keys()) - allowed)
    if extra:
        raise PlanValidationError("unexpected_field", f"Unexpected field(s) at 'interval': {', '.join(extra)}.")
    tz_name = raw.get("display_timezone", DISPLAY_TIMEZONE)
    if tz_name != DISPLAY_TIMEZONE:
        raise PlanValidationError(
            "invalid_display_timezone",
            f"'interval.display_timezone' must be '{DISPLAY_TIMEZONE}'.",
        )
    # Use parse_local_wall_time so ambiguous DST or offset mismatches are caught explicitly.
    start_dt = parse_local_wall_time(raw["start_utc"], tz_name, label="interval.start_utc")
    end_dt = parse_local_wall_time(raw["end_utc"], tz_name, label="interval.end_utc")
    if end_dt <= start_dt:
        raise PlanValidationError("invalid_interval", "'interval.end_utc' must be strictly after 'interval.start_utc'.")
    start_utc = _format_utc(start_dt)
    end_utc = _format_utc(end_dt)
    start_local = to_st_johns_display(start_utc)
    end_local = to_st_johns_display(end_utc)
    duration_seconds = _normalize_number((end_dt - start_dt).total_seconds())
    return {
        "start_utc": start_utc,
        "end_utc": end_utc,
        "display_timezone": DISPLAY_TIMEZONE,
        "start_local": start_local,
        "end_local": end_local,
        "crosses_local_midnight": start_local["local_date"] != end_local["local_date"],
        "duration_seconds": duration_seconds,
    }


def _validate_constraints(raw: Any) -> dict[str, Any]:
    rec = _require_dict(
        raw,
        (
            "setup_minutes",
            "pack_up_minutes",
            "cooldown_minutes",
            "max_outbound_drive_seconds",
            "preferred_round_trip_drive_hours",
            "return_deadline_utc",
            "darkness_preference",
            "min_horizon_clearance_deg",
            "switch_hurdle",
            "prices",
            "legacy_sensitivity",
        ),
        "constraints",
    )
    prices_raw = rec["prices"]
    if prices_raw is None:
        prices = None
    else:
        p = _require_dict(prices_raw, ("drive", "excess", "wait", "regret"), "constraints.prices")
        prices = {k: _require_number(p[k], f"constraints.prices.{k}") for k in ("drive", "excess", "wait", "regret")}
    sens_raw = _require_dict(
        rec["legacy_sensitivity"],
        ("strictness", "goal_minutes", "delay_weight"),
        "constraints.legacy_sensitivity",
    )
    return {
        "setup_minutes": _require_number(rec["setup_minutes"], "constraints.setup_minutes"),
        "pack_up_minutes": _require_number(rec["pack_up_minutes"], "constraints.pack_up_minutes"),
        "cooldown_minutes": _require_number(rec["cooldown_minutes"], "constraints.cooldown_minutes"),
        "max_outbound_drive_seconds": _require_number(
            rec["max_outbound_drive_seconds"], "constraints.max_outbound_drive_seconds"
        ),
        "preferred_round_trip_drive_hours": _require_number(
            rec["preferred_round_trip_drive_hours"], "constraints.preferred_round_trip_drive_hours"
        ),
        "return_deadline_utc": _require_nullable_utc_str(rec["return_deadline_utc"], "constraints.return_deadline_utc"),
        "darkness_preference": _require_enum(
            rec["darkness_preference"], DARKNESS_PREFERENCES, "constraints.darkness_preference"
        ),
        "min_horizon_clearance_deg": _require_number(
            rec["min_horizon_clearance_deg"], "constraints.min_horizon_clearance_deg", minimum=0.0, maximum=90.0
        ),
        "switch_hurdle": _require_number(rec["switch_hurdle"], "constraints.switch_hurdle"),
        "prices": prices,
        "legacy_sensitivity": {
            "strictness": _require_number(sens_raw["strictness"], "constraints.legacy_sensitivity.strictness"),
            "goal_minutes": _require_number(
                sens_raw["goal_minutes"], "constraints.legacy_sensitivity.goal_minutes", positive=True
            ),
            "delay_weight": _require_number(sens_raw["delay_weight"], "constraints.legacy_sensitivity.delay_weight"),
        },
    }


def evaluate_receipts(
    receipts: list[dict[str, Any]] | None,
    cutoff_utc: str,
    as_of_utc: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Filter candidate source receipts strictly per ADR 0001.

    Any receipt with receipt_utc > cutoff_utc (or release_utc > cutoff_utc) is
    excluded and never contributes to decision evidence.
    """
    cutoff_dt = parse_rfc3339_instant(cutoff_utc, "cutoff_utc")
    as_of_dt = parse_rfc3339_instant(as_of_utc, "as_of_utc") if as_of_utc is not None else cutoff_dt
    accepted: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    if not receipts:
        return {"accepted": accepted, "excluded": excluded}
    for idx, item in enumerate(receipts):
        rec = _require_dict(
            item,
            ("source_id", "edition", "release_utc", "receipt_utc", "valid_utc", "expires_utc"),
            f"receipts[{idx}]",
        )
        source_id = _require_str(rec["source_id"], f"receipts[{idx}].source_id")
        edition = _require_nullable_str(rec["edition"], f"receipts[{idx}].edition")
        release_s = _require_nullable_utc_str(rec["release_utc"], f"receipts[{idx}].release_utc")
        receipt_s = _require_nullable_utc_str(rec["receipt_utc"], f"receipts[{idx}].receipt_utc")
        valid_s = _require_nullable_utc_str(rec["valid_utc"], f"receipts[{idx}].valid_utc")
        expires_s = _require_nullable_utc_str(rec["expires_utc"], f"receipts[{idx}].expires_utc")

        reason = None
        if receipt_s is None:
            reason = "missing_receipt"
        elif parse_rfc3339_instant(receipt_s, "receipt_utc") > cutoff_dt:
            reason = "receipt_after_cutoff"
        elif release_s is not None and parse_rfc3339_instant(release_s, "release_utc") > cutoff_dt:
            reason = "release_after_cutoff"
        elif release_s is not None and parse_rfc3339_instant(release_s, "release_utc") > parse_rfc3339_instant(receipt_s, "receipt_utc"):
            reason = "clock_conflict"
        elif valid_s is None:
            reason = "missing_valid_time"
        elif expires_s is not None and parse_rfc3339_instant(expires_s, "expires_utc") <= as_of_dt:
            reason = "snapshot_expired"
        elif edition is None:
            reason = "missing_provider_edition"

        norm = {
            "source_id": source_id,
            "edition": edition,
            "release_utc": release_s,
            "receipt_utc": receipt_s,
            "valid_utc": valid_s,
            "expires_utc": expires_s,
        }
        if reason is not None:
            excluded.append({**norm, "reason": reason})
        else:
            accepted.append(norm)
    return {"accepted": accepted, "excluded": excluded}


def _evaluate_freshness(
    event: dict[str, Any],
    replay_ref: dict[str, Any] | None,
    cutoff_utc: str,
    as_of_utc: str | None,
    receipt_audit: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[str, list[str], str | None, str, list[str]]:
    cutoff_dt = parse_rfc3339_instant(cutoff_utc, "decision_cutoff.cutoff_utc")
    as_of_dt = parse_rfc3339_instant(as_of_utc, "decision_cutoff.as_of_utc") if as_of_utc else cutoff_dt
    provider = event["provider"]
    expires_utc = replay_ref["expires_utc"] if replay_ref else provider["expires_utc"]
    stale_reasons: list[str] = []
    unavailable_reasons: list[str] = []

    if event["evidence_kind"] == "unknown":
        unavailable_reasons.append("provider_unavailable")
    if provider["edition"] is None:
        stale_reasons.append("missing_provider_edition")
    if provider["receipt_utc"] is None:
        stale_reasons.append("missing_receipt")
    else:
        receipt_dt = parse_rfc3339_instant(provider["receipt_utc"], "event.provider.receipt_utc")
        if receipt_dt > cutoff_dt:
            stale_reasons.append("receipt_after_cutoff")
            unavailable_reasons.append("receipt_after_cutoff")
    if provider["release_utc"] is not None:
        release_dt = parse_rfc3339_instant(provider["release_utc"], "event.provider.release_utc")
        if release_dt > cutoff_dt:
            stale_reasons.append("release_after_cutoff")
            unavailable_reasons.append("release_after_cutoff")
    if expires_utc is None:
        stale_reasons.append("missing_expires")
    elif parse_rfc3339_instant(expires_utc, "expires_utc") <= as_of_dt:
        stale_reasons.append("snapshot_expired")
        unavailable_reasons.append("snapshot_expired")

    if receipt_audit is not None:
        for ex in receipt_audit["excluded"]:
            if ex["reason"] not in stale_reasons:
                stale_reasons.append(ex["reason"])
        if not receipt_audit["accepted"] and receipt_audit["excluded"]:
            if "no_eligible_receipts" not in unavailable_reasons:
                unavailable_reasons.append("no_eligible_receipts")

    stale_reasons = sorted(set(stale_reasons))
    unavailable_reasons = sorted(set(unavailable_reasons))

    if "snapshot_expired" in unavailable_reasons:
        freshness = "expired"
        ev_status = "expired"
    elif "provider_unavailable" in unavailable_reasons or "receipt_after_cutoff" in unavailable_reasons or "no_eligible_receipts" in unavailable_reasons:
        freshness = "unavailable"
        ev_status = "unavailable"
    elif "missing_receipt" in stale_reasons or "missing_provider_edition" in stale_reasons:
        freshness = "unverified"
        ev_status = "unavailable"
    elif "missing_expires" in stale_reasons:
        freshness = "stale"
        ev_status = "stale"
    elif stale_reasons:
        freshness = "stale"
        ev_status = "partial"
    else:
        freshness = "current"
        ev_status = "ready"

    return freshness, stale_reasons, expires_utc, ev_status, unavailable_reasons


def build_observing_plan(
    raw: dict[str, Any],
    *,
    receipts: list[dict[str, Any]] | None = None,
    now_utc: str | None = None,
    previous_plan: dict[str, Any] | None = None,
    probability_claim_status: str = "uncalibrated-withheld",
) -> dict[str, Any]:
    """Validate, normalize, hash, and evaluate invalidation for an observing plan."""
    if type(raw) is not dict:
        raise PlanValidationError("invalid_type", "Observing plan must be a JSON object.")
    _check_no_forbidden_keys(raw, "")
    allowed_top = {
        "schema_version",
        "plan_id",
        "plan_kind",
        "revision",
        "replay_ref",
        "event",
        "observer",
        "observing_mode",
        "interval",
        "decision_cutoff",
        "constraints",
        "evidence_state",
    }
    extra_top = sorted(set(raw.keys()) - allowed_top)
    if extra_top:
        raise PlanValidationError("unexpected_field", f"Unexpected top-level field(s): {', '.join(extra_top)}.")
    for req in (
        "schema_version",
        "plan_id",
        "plan_kind",
        "event",
        "observer",
        "observing_mode",
        "interval",
        "decision_cutoff",
        "constraints",
    ):
        if req not in raw:
            raise PlanValidationError("missing_field", f"Missing required top-level field '{req}'.")

    version = raw["schema_version"]
    if version != PLAN_SCHEMA_VERSION:
        raise PlanValidationError(
            "unsupported_schema_version",
            f"Unsupported schema_version '{version}'; expected '{PLAN_SCHEMA_VERSION}'.",
        )
    plan_id = _require_str(raw["plan_id"], "plan_id", pattern=_ID_RE)
    plan_kind = _require_enum(raw["plan_kind"], PLAN_KINDS, "plan_kind")
    replay_ref = _validate_replay_ref(raw.get("replay_ref"), plan_kind)
    event = _validate_event(raw["event"])
    observer = _validate_observer(raw["observer"])
    observing_mode = _validate_observing_mode(raw["observing_mode"])
    interval = _normalize_interval(raw["interval"])

    cutoff_raw = raw["decision_cutoff"]
    if type(cutoff_raw) is not dict:
        raise PlanValidationError("invalid_type", "Expected object at 'decision_cutoff'.")
    _check_no_forbidden_keys(cutoff_raw, "decision_cutoff.")
    if "cutoff_utc" not in cutoff_raw:
        raise PlanValidationError("missing_field", "'decision_cutoff.cutoff_utc' is required.")
    cutoff_utc = _require_utc_str(cutoff_raw["cutoff_utc"], "decision_cutoff.cutoff_utc")
    end_dt = parse_rfc3339_instant(interval["end_utc"], "interval.end_utc")
    cutoff_dt = parse_rfc3339_instant(cutoff_utc, "decision_cutoff.cutoff_utc")
    if cutoff_dt > end_dt:
        raise PlanValidationError(
            "cutoff_after_interval_end",
            "'decision_cutoff.cutoff_utc' cannot be after 'interval.end_utc'.",
        )
    as_of_utc = _require_nullable_utc_str(
        now_utc if now_utc is not None else cutoff_raw.get("as_of_utc"),
        "decision_cutoff.as_of_utc",
    )

    constraints = _validate_constraints(raw["constraints"])
    if constraints["return_deadline_utc"] is not None:
        return_dt = parse_rfc3339_instant(constraints["return_deadline_utc"], "constraints.return_deadline_utc")
        if return_dt < cutoff_dt:
            raise PlanValidationError(
                "return_deadline_before_cutoff",
                "'constraints.return_deadline_utc' cannot precede 'decision_cutoff.cutoff_utc'.",
            )

    if probability_claim_status not in PROBABILITY_CLAIM_STATUSES:
        raise PlanValidationError(
            "invalid_probability_claim_status",
            f"Unsupported probability_claim_status '{probability_claim_status}'.",
        )
    if "evidence_state" in raw and raw["evidence_state"] is not None:
        ev_in = raw["evidence_state"]
        if type(ev_in) is not dict:
            raise PlanValidationError("invalid_type", "Expected object at 'evidence_state'.")
        if ev_in.get("silent_fallback_permitted") is True:
            raise PlanValidationError(
                "silent_fallback_forbidden",
                "Observing plan forbids silent fixture fallback (silent_fallback_permitted must be false).",
            )
        if "probability_claim_status" in ev_in:
            probability_claim_status = _require_enum(
                ev_in["probability_claim_status"],
                PROBABILITY_CLAIM_STATUSES,
                "evidence_state.probability_claim_status",
            )

    receipt_audit = evaluate_receipts(receipts, cutoff_utc, as_of_utc) if receipts is not None else None
    freshness, stale_reasons, expires_utc, ev_status, unavailable_reasons = _evaluate_freshness(
        event, replay_ref, cutoff_utc, as_of_utc, receipt_audit
    )

    plan: dict[str, Any] = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_id": plan_id,
        "plan_kind": plan_kind,
        "revision": "",
        "replay_ref": replay_ref,
        "event": event,
        "observer": observer,
        "observing_mode": observing_mode,
        "interval": interval,
        "decision_cutoff": {
            "cutoff_utc": cutoff_utc,
            "as_of_utc": as_of_utc,
            "expires_utc": expires_utc,
            "freshness_status": freshness,
            "stale_reasons": stale_reasons,
        },
        "constraints": constraints,
        "evidence_state": {},
    }
    plan["revision"] = compute_plan_revision(plan)

    if "revision" in raw and raw["revision"] is not None:
        supplied_rev = _require_str(raw["revision"], "revision", max_len=64, pattern=_SHA256_RE)
        if supplied_rev != plan["revision"]:
            raise PlanValidationError(
                "revision_mismatch",
                f"Supplied revision '{supplied_rev}' does not match canonical revision '{plan['revision']}'.",
            )

    changed: list[str] = []
    prev_rev: str | None = None
    if previous_plan is not None:
        validate_observing_plan(previous_plan)
        prev_rev = previous_plan["revision"]
        if prev_rev != plan["revision"]:
            changed = _changed_fields(previous_plan, plan)

    views: dict[str, dict[str, Any]] = {}
    for view in VIEW_NAMES:
        if changed:
            views[view] = {
                "status": "invalidated",
                "bound_revision": prev_rev,
                "invalidated_reason": "plan_revision_changed",
                "changed_fields": list(changed),
                "decision_id": None,
            }
        elif ev_status in ("unavailable", "expired", "stale"):
            views[view] = {
                "status": "unavailable",
                "bound_revision": plan["revision"],
                "invalidated_reason": unavailable_reasons[0] if unavailable_reasons else stale_reasons[0],
                "changed_fields": [],
                "decision_id": None,
            }
        else:
            views[view] = {
                "status": "fresh",
                "bound_revision": plan["revision"],
                "invalidated_reason": None,
                "changed_fields": [],
                "decision_id": None,
            }

    plan["evidence_state"] = {
        "status": ev_status,
        "unavailable_reasons": unavailable_reasons,
        "silent_fallback_permitted": False,
        "probability_claim_status": probability_claim_status,
        "views": views,
    }
    return plan


def validate_observing_plan(
    plan: dict[str, Any],
    *,
    expected_revision: str | None = None,
) -> dict[str, Any]:
    """Validate a complete serialized observing plan and verify its revision hash."""
    if type(plan) is not dict:
        raise PlanValidationError("invalid_type", "Observing plan must be a JSON object.")
    _require_dict(
        plan,
        (
            "schema_version",
            "plan_id",
            "plan_kind",
            "revision",
            "replay_ref",
            "event",
            "observer",
            "observing_mode",
            "interval",
            "decision_cutoff",
            "constraints",
            "evidence_state",
        ),
        "",
    )
    _require_str(plan["revision"], "revision", max_len=64, pattern=_SHA256_RE)
    cutoff = _require_dict(
        plan["decision_cutoff"],
        ("cutoff_utc", "as_of_utc", "expires_utc", "freshness_status", "stale_reasons"),
        "decision_cutoff",
    )
    _require_enum(cutoff["freshness_status"], FRESHNESS_STATUSES, "decision_cutoff.freshness_status")
    ev = _require_dict(
        plan["evidence_state"],
        ("status", "unavailable_reasons", "silent_fallback_permitted", "probability_claim_status", "views"),
        "evidence_state",
    )
    _require_enum(ev["status"], EVIDENCE_STATUSES, "evidence_state.status")
    if ev["silent_fallback_permitted"] is not False:
        raise PlanValidationError(
            "silent_fallback_forbidden",
            "'evidence_state.silent_fallback_permitted' must be false.",
        )
    _require_enum(ev["probability_claim_status"], PROBABILITY_CLAIM_STATUSES, "evidence_state.probability_claim_status")
    views = _require_dict(ev["views"], VIEW_NAMES, "evidence_state.views")
    for view_name in VIEW_NAMES:
        vs = _require_dict(
            views[view_name],
            ("status", "bound_revision", "invalidated_reason", "changed_fields", "decision_id"),
            f"evidence_state.views.{view_name}",
        )
        _require_enum(vs["status"], VIEW_STATUSES, f"evidence_state.views.{view_name}.status")

    interval_in = plan["interval"]
    if type(interval_in) is not dict:
        raise PlanValidationError("invalid_type", "Expected object at 'interval'.")
    _require_dict(
        interval_in,
        (
            "start_utc",
            "end_utc",
            "display_timezone",
            "start_local",
            "end_local",
            "crosses_local_midnight",
            "duration_seconds",
        ),
        "interval",
    )
    normalized = build_observing_plan(
        {k: plan[k] for k in REVISION_FIELDS} | {"revision": plan["revision"], "evidence_state": ev}
    )
    if expected_revision is not None and plan["revision"] != expected_revision:
        raise PlanValidationError(
            "stale_plan_revision",
            f"Plan revision '{plan['revision']}' does not match expected revision '{expected_revision}'.",
        )
    if interval_in["start_local"] != normalized["interval"]["start_local"] or interval_in["end_local"] != normalized["interval"]["end_local"]:
        raise PlanValidationError("local_display_mismatch", "Interval America/St_Johns display does not match UTC bounds.")
    if interval_in["crosses_local_midnight"] != normalized["interval"]["crosses_local_midnight"]:
        raise PlanValidationError("midnight_flag_mismatch", "crosses_local_midnight flag disagrees with local dates.")
    if interval_in["duration_seconds"] != normalized["interval"]["duration_seconds"]:
        raise PlanValidationError("duration_mismatch", "interval.duration_seconds disagrees with UTC bounds.")
    return normalized


def check_decision_binding(
    plan: dict[str, Any],
    *,
    view: str,
    decision_revision: str | None,
    decision_id: str | None = None,
) -> dict[str, Any]:
    """Verify whether a Map, Compare, or Trip decision matches the active plan revision."""
    if view not in VIEW_NAMES:
        raise PlanValidationError("invalid_view", f"Unknown view '{view}'.")
    current_rev = plan["revision"]
    if not decision_revision or decision_revision != current_rev:
        return {
            "valid": False,
            "view": view,
            "status": "invalidated",
            "reason": "stale_revision",
            "active_revision": current_rev,
            "decision_revision": decision_revision,
            "decision_id": decision_id,
        }
    ev_status = plan["evidence_state"]["status"]
    if ev_status in ("unavailable", "stale", "expired"):
        return {
            "valid": False,
            "view": view,
            "status": "unavailable",
            "reason": ev_status,
            "active_revision": current_rev,
            "decision_revision": decision_revision,
            "decision_id": decision_id,
        }
    return {
        "valid": True,
        "view": view,
        "status": "fresh",
        "reason": None,
        "active_revision": current_rev,
        "decision_revision": decision_revision,
        "decision_id": decision_id,
    }


def from_v4_settings(
    settings: dict[str, Any],
    *,
    plan_id: str,
    plan_kind: str,
    event: dict[str, Any],
    observer: dict[str, Any],
    interval: dict[str, Any],
    decision_cutoff_utc: str,
    method: str = "visual",
    scheduled_exposure_seconds: float | None = None,
    band: str | None = None,
    replay_ref: dict[str, Any] | None = None,
    setup_minutes: float = 15,
    pack_up_minutes: float = 10,
    cooldown_minutes: float = 0,
    return_deadline_utc: str | None = None,
    darkness_preference: str = "astronomical",
    min_horizon_clearance_deg: float = 15,
    receipts: list[dict[str, Any]] | None = None,
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Bridge M5 V4 observer settings into the unified versioned Observing Plan."""
    if type(settings) is not dict or settings.get("version") != 1:
        raise PlanValidationError("unsupported_v4_settings", "Expected M5 v4 settings version 1.")
    timing = settings["timing"]
    prefs = settings["preferences"]
    assumptions = settings["assumptions"]
    sens = prefs["legacySensitivity"]
    return build_observing_plan(
        {
            "schema_version": PLAN_SCHEMA_VERSION,
            "plan_id": plan_id,
            "plan_kind": plan_kind,
            "replay_ref": replay_ref,
            "event": event,
            "observer": observer,
            "observing_mode": {
                "method": method,
                "timing_mode": timing["mode"],
                "minimum_continuous_seconds": timing["minimumContinuousSeconds"],
                "scheduled_exposure_seconds": scheduled_exposure_seconds,
                "band": band,
                "path_models": list(assumptions["pathModels"]),
            },
            "interval": interval,
            "decision_cutoff": {"cutoff_utc": decision_cutoff_utc},
            "constraints": {
                "setup_minutes": setup_minutes,
                "pack_up_minutes": pack_up_minutes,
                "cooldown_minutes": cooldown_minutes,
                "max_outbound_drive_seconds": timing["maxOutboundDriveSeconds"],
                "preferred_round_trip_drive_hours": prefs["preferredDriveHours"],
                "return_deadline_utc": return_deadline_utc,
                "darkness_preference": darkness_preference,
                "min_horizon_clearance_deg": min_horizon_clearance_deg,
                "switch_hurdle": prefs["switchHurdle"],
                "prices": deepcopy(prefs["prices"]),
                "legacy_sensitivity": {
                    "strictness": sens["strictness"],
                    "goal_minutes": sens["goalMinutes"],
                    "delay_weight": sens["delayWeight"],
                },
            },
        },
        receipts=receipts,
        now_utc=now_utc,
    )


def to_v4_settings(plan: dict[str, Any]) -> dict[str, Any]:
    """Project a versioned Observing Plan back to M5 V4 Trip settings payload."""
    mode = plan["observing_mode"]
    constraints = plan["constraints"]
    sens = constraints["legacy_sensitivity"]
    return {
        "version": 1,
        "timing": {
            "mode": mode["timing_mode"],
            "minimumContinuousSeconds": mode["minimum_continuous_seconds"],
            "maxOutboundDriveSeconds": constraints["max_outbound_drive_seconds"],
        },
        "preferences": {
            "preferredDriveHours": constraints["preferred_round_trip_drive_hours"],
            "prices": deepcopy(constraints["prices"]),
            "switchHurdle": constraints["switch_hurdle"],
            "legacySensitivity": {
                "strictness": sens["strictness"],
                "goalMinutes": sens["goal_minutes"],
                "delayWeight": sens["delay_weight"],
            },
        },
        "assumptions": {"pathModels": list(mode["path_models"])},
    }


class ObservingPlanStore:
    """In-memory session store that invalidates Map, Compare, and Trip on change."""

    def __init__(self, initial_plan: dict[str, Any] | None = None):
        self._plan: dict[str, Any] | None = None
        self._decisions: dict[str, dict[str, Any]] = {}
        self._listeners: list[Callable[[dict[str, Any] | None, list[str]], None]] = []
        if initial_plan is not None:
            self.update(initial_plan)

    def current(self) -> dict[str, Any] | None:
        return deepcopy(self._plan)

    def subscribe(self, listener: Callable[[dict[str, Any] | None, list[str]], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    def update(
        self,
        raw: dict[str, Any],
        *,
        receipts: list[dict[str, Any]] | None = None,
        now_utc: str | None = None,
    ) -> dict[str, Any]:
        next_plan = build_observing_plan(
            raw, receipts=receipts, now_utc=now_utc, previous_plan=self._plan
        )
        changed = _changed_fields(self._plan, next_plan) if self._plan is not None else []
        if self._plan is None or self._plan["revision"] != next_plan["revision"]:
            self._decisions.clear()
        self._plan = next_plan
        snapshot = deepcopy(next_plan)
        for listener in list(self._listeners):
            listener(deepcopy(snapshot), list(changed))
        return snapshot

    def bind_decision(self, view: str, *, revision: str, decision_id: str, payload: Any = None) -> dict[str, Any]:
        if self._plan is None:
            raise PlanValidationError("no_active_plan", "Cannot bind a decision without an active observing plan.")
        check = check_decision_binding(self._plan, view=view, decision_revision=revision, decision_id=decision_id)
        if not check["valid"]:
            raise PlanValidationError(
                check["reason"] or "stale_revision",
                f"Decision '{decision_id}' for view '{view}' rejected ({check['reason']}).",
            )
        entry = {
            "view": view,
            "decision_id": decision_id,
            "revision": revision,
            "payload": deepcopy(payload),
        }
        self._decisions[view] = entry
        self._plan["evidence_state"]["views"][view].update(
            status="fresh", bound_revision=revision, invalidated_reason=None,
            changed_fields=[], decision_id=decision_id,
        )
        return deepcopy(entry)

    def get_view_decision(self, view: str) -> dict[str, Any] | None:
        if view not in VIEW_NAMES:
            raise PlanValidationError("invalid_view", f"Unknown view '{view}'.")
        if self._plan is None:
            return None
        entry = self._decisions.get(view)
        if entry is None:
            return None
        check = check_decision_binding(
            self._plan, view=view, decision_revision=entry["revision"], decision_id=entry["decision_id"]
        )
        if not check["valid"]:
            return None
        return deepcopy(entry)
