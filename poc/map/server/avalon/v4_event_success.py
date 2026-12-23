"""Event-specific V4 observing-success evaluator for Avalon (M6.5.3 / #844).

Translates site-specific event visibility intervals across all M6.2 event
classes (`planets`, `moon_dark_sky`, `eclipse`, `meteor_shower`, `deep_sky`,
`custom`, `comet`, `occultation`, `satellite_pass`, `aurora`) and matched
directional weather scenarios (`v4_live_scenarios.py`) into V4 observing-success
evaluations across four distinct observing modes:

- `continuous_recording`: uninterrupted run via `v4_exposures.score_recording`
  (any qualifying opening inside the usable session passes).
- `scheduled_exposure`: predeclared fixed or causally triggered interval via
  `v4_exposures.choose_exposure` and `v4_exposures.score_exposure` (a short
  opening that fits a recording can miss a fixed/scheduled exposure).
- `visual`: eye-level contrast/optical gate + clearance + event visibility.
- `telescope`: contrast + independently qualified seeing/blur + dew/wind
  stability gates + clearance + event visibility (unsupported optics yield
  `unknown` for the affected mode without collapsing to failure or corrupting
  unaffected modes).

Follows ADR 0001 (UTC joins, `America/St_Johns` display, explicit release /
receipt / valid / expiry timestamps, strict decision-cutoff exclusion, verbatim
subsecond precision) and ADR 0002 (explicit `evidence_kind`, zero silent
fixture fallback, no uncalibrated trip-success probability claims, privacy-safe
output without private coordinates).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from fractions import Fraction
import hashlib
import math
from typing import Any

from .eclipse_adapter import solar_safety_notice
from .event_geometry import EventSpec
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    _format_utc,
    canonical_json,
    parse_rfc3339_instant,
    to_st_johns_display,
)
from .v4_detection import (
    Aurora,
    Camera,
    Detection,
    Episode,
    Lunar,
    Object as DetectionObject,
    Occultation,
    Planet,
    Satellite,
    Solar,
    Telescope,
    Visual,
    detect,
)
from .v4_exposures import (
    Clearance,
    ExposureChoice,
    Margin,
    Observation,
    Outcome,
    Segment,
    Session,
    Trigger,
    Window,
    _offset,
    choose_exposure,
    clearance,
    score_exposure,
    score_recording,
)
from .v4_live_scenarios import (
    M5_REPLAY_BASELINE_751,
    PROBABILITY_CLAIM_STATUS,
    SCENARIOS_SCHEMA_VERSION,
    SILENT_FALLBACK_PERMITTED,
    _FORBIDDEN_KEYS,
    _FORBIDDEN_PROBABILITY_KEYS,
    _RAW_COORD_PAIR_RE,
)
from .v4_worlds import JointWorlds, PolicyOutcome, Unknown, World, WorldKey, join_worlds
from .wn3_refresh import MEMBER_COUNT, MEMBER_LABELS


EVENT_SUCCESS_SCHEMA_VERSION = "avalon-v4-event-success/v1"
SUPPORTED_EVENT_CLASSES: tuple[str, ...] = (
    "planets",
    "moon_dark_sky",
    "eclipse",
    "meteor_shower",
    "deep_sky",
    "custom",
    "comet",
    "occultation",
    "satellite_pass",
    "aurora",
)
OBSERVING_MODES: tuple[str, ...] = (
    "continuous_recording",
    "scheduled_exposure",
    "visual",
    "telescope",
)
_EXPOSURE_MODES = frozenset({"continuous_recording", "scheduled_exposure"})
_OPTICAL_MODES = frozenset({"visual", "telescope", "continuous_recording", "scheduled_exposure"})
_NOAA_OVATION_METRIC = "noaa_swpc_ovation_probability_pct"
_NOAA_OVATION_ATTRIBUTION = "NOAA/NWS Space Weather Prediction Center"
_NOAA_OVATION_MEANING = (
    "NOAA SWPC OVATION model aurora-oval probability (0-100) at nearest native "
    "grid cell; NOT a calibrated local visual, camera, or telescope "
    "trip-success probability."
)
_ZHR_ATTENUATION_FACTORS: tuple[str, ...] = (
    "radiant_altitude",
    "limiting_magnitude",
    "moonlight",
    "cloud_and_sky_blockage",
    "observer_field_of_view",
)
_DEFAULT_MAX_ORBITAL_AGE_SECONDS: dict[str, float] = {
    "satellite_pass": 86_400.0,
    "occultation": 14.0 * 86_400.0,
    "comet": 30.0 * 86_400.0,
}
DEFAULT_CLEAR_MIN_FRACTION = Fraction(3, 4)
DEFAULT_OVERCAST_MAX_FRACTION = Fraction(1, 20)
_WEATHER_THRESHOLD_KEYS = frozenset({
    "clear_min_fraction",
    "overcast_max_fraction",
})
_WEATHER_THRESHOLDS_MEANING = (
    "Explicit clear/overcast classification thresholds on hourly clear-sky fraction "
    "bounds [f_lo, f_hi]: f_lo >= clear_min_fraction counts as clear (certain + possible), "
    "f_hi <= overcast_max_fraction counts as overcast fail (neither certain nor possible), "
    "and intermediate or unresolved bounds remain unknown (possible only). "
    "These are policy classification thresholds, NOT calibrated trip-success probabilities."
)
_HOUR = timedelta(hours=1)
_ENVELOPE_ALLOWED_KEYS = frozenset({
    "scenarios",
    "event_visibility",
    "session",
    "modes",
    "optics",
    "openings",
    "weather_thresholds",
    "decision_cutoff_utc",
    "as_of_utc",
    "now_utc",
    "evidence_kind",
    "plan_mode",
    "member_ids",
})


class EventSuccessError(ValueError):
    """Structured validation, privacy, or anti-fallback error in V4 event success."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# Privacy, timestamp, fraction, and JSON safety helpers
# ---------------------------------------------------------------------------

def _check_safe_payload(obj: Any, path: str = "") -> None:
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            if type(key) is not str:
                raise EventSuccessError("invalid_type", f"Non-string key at '{path}'.")
            lowered = key.lower()
            if lowered in _FORBIDDEN_KEYS:
                raise EventSuccessError(
                    "private_coordinates_forbidden",
                    f"Private coordinate field '{path}{key}' is forbidden in V4 event-success outputs.",
                )
            if lowered in _FORBIDDEN_PROBABILITY_KEYS:
                raise EventSuccessError(
                    "uncalibrated_probability_forbidden",
                    f"Uncalibrated probability claim field '{path}{key}' is forbidden (ADR 0002).",
                )
            _check_safe_payload(value, f"{path}{key}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _check_safe_payload(item, f"{path}[{idx}].")
    elif type(obj) is str and _RAW_COORD_PAIR_RE.search(obj):
        raise EventSuccessError(
            "private_coordinates_forbidden",
            f"Raw coordinate pair is forbidden at '{path}'.",
        )


def _parse_utc(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except ValueError as exc:
        raise EventSuccessError("invalid_timestamp", f"{label}: {exc}") from exc


def _parse_optional_utc(value: Any, label: str) -> datetime | None:
    if value is None:
        return None
    return _parse_utc(value, label)


def _finite_nonneg_float(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EventSuccessError("invalid_number", f"{label} must be a finite non-negative number.")
    fval = float(value)
    if not math.isfinite(fval) or fval < 0.0:
        raise EventSuccessError("invalid_number", f"{label} must be a finite non-negative number.")
    return fval


def _finite_pos_float(value: Any, label: str) -> float:
    fval = _finite_nonneg_float(value, label)
    if fval <= 0.0:
        raise EventSuccessError("invalid_number", f"{label} must be positive.")
    return fval


def _fraction_record(value: Fraction) -> dict[str, Any]:
    return {
        "exact": f"{value.numerator}/{value.denominator}",
        "numerator": value.numerator,
        "denominator": value.denominator,
        "value": float(value),
    }


def _bound_record(lower: Fraction, upper: Fraction) -> dict[str, Any]:
    return {
        "lower_exact": f"{lower.numerator}/{lower.denominator}",
        "upper_exact": f"{upper.numerator}/{upper.denominator}",
        "lower": float(lower),
        "upper": float(upper),
        "width_exact": f"{(upper - lower).numerator}/{(upper - lower).denominator}",
        "width": float(upper - lower),
    }


def _parse_fraction_unit(value: Any, label: str) -> Fraction:
    """Parse a finite unit-interval fraction in [0, 1] without binary float drift."""
    if isinstance(value, Fraction):
        frac = value
    elif isinstance(value, bool):
        raise EventSuccessError("invalid_weather_thresholds", f"{label} must be a number or fraction string in [0, 1].")
    elif isinstance(value, int):
        frac = Fraction(value)
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise EventSuccessError("invalid_weather_thresholds", f"{label} must be finite.")
        frac = Fraction(str(value))
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise EventSuccessError("invalid_weather_thresholds", f"{label} must not be empty.")
        try:
            frac = Fraction(raw)
        except (ValueError, ZeroDivisionError) as exc:
            raise EventSuccessError("invalid_weather_thresholds", f"{label} is not a valid fraction: {value!r}.") from exc
    else:
        raise EventSuccessError("invalid_weather_thresholds", f"{label} must be a number or fraction string in [0, 1].")
    if frac < 0 or frac > 1:
        raise EventSuccessError("invalid_weather_thresholds", f"{label} must lie in [0, 1] (got {frac}).")
    return frac


def _parse_weather_thresholds(
    weather_thresholds: Mapping[str, Any] | None,
) -> tuple[Fraction, Fraction]:
    """Validate optional clear/overcast clear-sky fraction thresholds."""
    if weather_thresholds is None:
        return DEFAULT_CLEAR_MIN_FRACTION, DEFAULT_OVERCAST_MAX_FRACTION
    if not isinstance(weather_thresholds, Mapping):
        raise EventSuccessError("invalid_type", "weather_thresholds must be a mapping or None.")
    _check_safe_payload(weather_thresholds, "weather_thresholds.")
    extra = sorted(set(weather_thresholds.keys()) - _WEATHER_THRESHOLD_KEYS)
    if extra:
        raise EventSuccessError(
            "unexpected_field",
            f"Unexpected weather_thresholds field(s): {', '.join(extra)}.",
        )
    clear_min = (
        _parse_fraction_unit(weather_thresholds["clear_min_fraction"], "weather_thresholds.clear_min_fraction")
        if "clear_min_fraction" in weather_thresholds
        else DEFAULT_CLEAR_MIN_FRACTION
    )
    overcast_max = (
        _parse_fraction_unit(weather_thresholds["overcast_max_fraction"], "weather_thresholds.overcast_max_fraction")
        if "overcast_max_fraction" in weather_thresholds
        else DEFAULT_OVERCAST_MAX_FRACTION
    )
    if not (Fraction(0) <= overcast_max < clear_min <= Fraction(1)):
        raise EventSuccessError(
            "invalid_weather_thresholds",
            "weather_thresholds must satisfy 0 <= overcast_max_fraction < clear_min_fraction <= 1 "
            f"(got overcast_max_fraction={overcast_max}, clear_min_fraction={clear_min}).",
        )
    return clear_min, overcast_max


def _serialize_weather_thresholds(
    clear_min: Fraction,
    overcast_max: Fraction,
) -> dict[str, Any]:
    return {
        "clear_min_fraction": _fraction_record(clear_min),
        "overcast_max_fraction": _fraction_record(overcast_max),
        "clear_max_cloud_fraction": _fraction_record(Fraction(1) - clear_min),
        "overcast_min_cloud_fraction": _fraction_record(Fraction(1) - overcast_max),
        "is_default": (
            clear_min == DEFAULT_CLEAR_MIN_FRACTION
            and overcast_max == DEFAULT_OVERCAST_MAX_FRACTION
        ),
        "meaning": _WEATHER_THRESHOLDS_MEANING,
    }


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _crosses_local_midnight(start_utc: str, end_utc: str) -> bool:
    s_local = to_st_johns_display(start_utc)
    e_local = to_st_johns_display(end_utc)
    return s_local["local_date"] != e_local["local_date"]


def _precision_seconds_from_rfc3339(raw: str) -> float:
    if "." not in raw:
        return 1.0
    frac_part = raw.split(".", 1)[1]
    digits = []
    for ch in frac_part:
        if ch.isdigit():
            digits.append(ch)
        else:
            break
    return 10.0 ** (-len(digits)) if digits else 1.0


def _merge_intervals(spans: Sequence[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    cleaned = sorted((s, e) for s, e in spans if e > s)
    if not cleaned:
        return []
    merged = [cleaned[0]]
    for s, e in cleaned[1:]:
        ps, pe = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def _subtract_intervals(
    base: Sequence[tuple[datetime, datetime]],
    removals: Sequence[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    out = _merge_intervals(base)
    cuts = _merge_intervals(removals)
    for cs, ce in cuts:
        next_out: list[tuple[datetime, datetime]] = []
        for bs, be in out:
            if ce <= bs or cs >= be:
                next_out.append((bs, be))
                continue
            if bs < cs:
                next_out.append((bs, cs))
            if ce < be:
                next_out.append((ce, be))
        out = next_out
    return out


def _intersect_intervals(
    a: Sequence[tuple[datetime, datetime]],
    b: Sequence[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    res: list[tuple[datetime, datetime]] = []
    for sa, ea in a:
        for sb, eb in b:
            lo = max(sa, sb)
            hi = min(ea, eb)
            if hi > lo:
                res.append((lo, hi))
    return _merge_intervals(res)


# ---------------------------------------------------------------------------
# Event-class normalization (all 6 M6.2 adapters + specific safety guards)
# ---------------------------------------------------------------------------

def _normalize_interval_list(
    raw_intervals: Sequence[Mapping[str, Any]] | None,
    label: str,
    *,
    default_uncertainty_s: float = 0.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split interval dicts into visible/supported intervals and explicitly unavailable ones."""
    visible: list[dict[str, Any]] = []
    unavailable: list[dict[str, Any]] = []
    if not raw_intervals:
        return visible, unavailable
    for idx, row in enumerate(raw_intervals):
        if not isinstance(row, Mapping):
            raise EventSuccessError("invalid_interval", f"{label}[{idx}] must be a mapping.")
        raw_start = row.get("start_utc")
        raw_end = row.get("end_utc")
        if raw_start is None or raw_end is None:
            raise EventSuccessError("invalid_interval", f"{label}[{idx}] requires start_utc and end_utc.")
        s_dt = _parse_utc(raw_start, f"{label}[{idx}].start_utc")
        e_dt = _parse_utc(raw_end, f"{label}[{idx}].end_utc")
        if e_dt <= s_dt:
            raise EventSuccessError("invalid_interval", f"{label}[{idx}] must have end_utc > start_utc.")
        unc_raw = row.get("uncertainty_seconds", default_uncertainty_s)
        unc_s = _finite_nonneg_float(unc_raw, f"{label}[{idx}].uncertainty_seconds")
        prec_s = (
            _finite_pos_float(row["precision_seconds"], f"{label}[{idx}].precision_seconds")
            if row.get("precision_seconds") is not None
            else min(_precision_seconds_from_rfc3339(str(raw_start)), _precision_seconds_from_rfc3339(str(raw_end)))
        )
        is_visible = row.get("visible", True)
        status = str(row.get("status", "visible" if is_visible else "unavailable"))
        entry = {
            "start_dt": s_dt,
            "end_dt": e_dt,
            "start_utc": _format_utc(s_dt),
            "end_utc": _format_utc(e_dt),
            "verbatim_start_utc": str(row.get("verbatim_start_utc", raw_start)),
            "verbatim_end_utc": str(row.get("verbatim_end_utc", raw_end)),
            "start_local": to_st_johns_display(_format_utc(s_dt)),
            "end_local": to_st_johns_display(_format_utc(e_dt)),
            "crosses_local_midnight": _crosses_local_midnight(_format_utc(s_dt), _format_utc(e_dt)),
            "uncertainty_seconds": unc_s,
            "precision_seconds": prec_s,
            "visible": bool(is_visible) and status not in ("unavailable", "unknown", "obstructed", "suppressed", "expired"),
            "status": status,
            "reason": row.get("reason"),
            "phase": row.get("phase"),
        }
        if entry["visible"]:
            visible.append(entry)
        else:
            unavailable.append(entry)
    return visible, unavailable


def _serialize_interval(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "start_utc": entry["start_utc"],
        "end_utc": entry["end_utc"],
        "verbatim_start_utc": entry["verbatim_start_utc"],
        "verbatim_end_utc": entry["verbatim_end_utc"],
        "start_local": entry["start_local"],
        "end_local": entry["end_local"],
        "crosses_local_midnight": entry["crosses_local_midnight"],
        "uncertainty_seconds": entry["uncertainty_seconds"],
        "precision_seconds": entry["precision_seconds"],
        "visible": entry["visible"],
        "status": entry["status"],
        "reason": entry["reason"],
        "phase": entry["phase"],
    }


def _check_event_cutoff_and_expiry(
    record: Mapping[str, Any],
    cutoff_dt: datetime,
    as_of_dt: datetime,
) -> tuple[str | None, str | None]:
    """Return `(override_status, reason)` when ADR 0001 cutoff or expiry excludes the record."""
    prov = record.get("provenance") if isinstance(record.get("provenance"), Mapping) else record
    release_dt = _parse_optional_utc(prov.get("release_utc"), "event.release_utc")
    received_dt = _parse_optional_utc(prov.get("received_utc"), "event.received_utc")
    source_receipt_dt = _parse_optional_utc(prov.get("source_receipt_utc"), "event.source_receipt_utc")
    expires_dt = _parse_optional_utc(prov.get("expires_utc"), "event.expires_utc")
    ev_cutoff_dt = _parse_optional_utc(record.get("decision_cutoff_utc"), "event.decision_cutoff_utc")

    if ev_cutoff_dt is not None and ev_cutoff_dt > cutoff_dt:
        return "excluded", "event_cutoff_after_decision_cutoff"
    if release_dt is not None and release_dt > cutoff_dt:
        return "excluded", "release_after_cutoff"
    if received_dt is not None and received_dt > cutoff_dt:
        return "excluded", "receipt_after_cutoff"
    if source_receipt_dt is not None and source_receipt_dt > cutoff_dt:
        return "excluded", "receipt_after_cutoff"
    if expires_dt is not None and expires_dt <= max(cutoff_dt, as_of_dt):
        return "expired", "event_expired"
    return None, None


def _normalize_site_event_visibility(
    event_visibility: Mapping[str, Any] | None,
    site_id: str,
    cutoff_dt: datetime,
    as_of_dt: datetime,
) -> dict[str, Any]:
    """Normalize event-class visibility for one site with all M6.2 safety invariants."""
    base: dict[str, Any] = {
        "event_class": "unknown",
        "event_id": "",
        "subtype": None,
        "site_id": site_id,
        "evidence_kind": "unknown",
        "status": "unavailable",
        "reason": "event_visibility_unavailable",
        "visible_intervals": [],
        "unavailable_intervals": [],
        "gap_intervals": [],
        "suppressed_events": [],
        "missing_reasons": [],
        "warnings": [],
        "constraints": {},
        "safety_notice": None,
        "crosses_local_midnight": False,
        "single_midnight_id_preserved": True,
        "shared_path_error": None,
    }
    if event_visibility is None:
        base["missing_reasons"] = ["event_visibility_unavailable"]
        return base

    if not isinstance(event_visibility, Mapping):
        raise EventSuccessError("invalid_type", "event_visibility must be a mapping or None.")
    _check_safe_payload(event_visibility, "event_visibility.")

    event_class = str(event_visibility.get("event_class") or event_visibility.get("category") or "").strip()
    if event_class not in SUPPORTED_EVENT_CLASSES:
        raise EventSuccessError(
            "unsupported_event_class",
            f"Unsupported event_class '{event_class}'. Expected one of {SUPPORTED_EVENT_CLASSES}.",
        )
    event_id = str(event_visibility.get("event_id") or "").strip()
    if not event_id:
        raise EventSuccessError("missing_field", "event_visibility.event_id is required.")

    ev_kind = str(event_visibility.get("evidence_kind", "unknown"))
    if ev_kind not in EVIDENCE_KINDS:
        raise EventSuccessError("invalid_enum", f"Unsupported event_visibility.evidence_kind '{ev_kind}'.")

    subtype = event_visibility.get("subtype")
    base.update({
        "event_class": event_class,
        "event_id": event_id,
        "subtype": str(subtype) if subtype is not None else None,
        "evidence_kind": ev_kind,
    })

    # Top-level cutoff & expiry exclusion (ADR 0001).
    top_override, top_reason = _check_event_cutoff_and_expiry(event_visibility, cutoff_dt, as_of_dt)
    if top_override is not None:
        base["status"] = top_override
        base["reason"] = top_reason
        base["missing_reasons"] = [top_reason] if top_reason else []
        if event_class == "eclipse" and str(subtype or "").lower() == "solar":
            base["safety_notice"] = solar_safety_notice(str(event_visibility.get("global_phase", "unknown")), is_global=True)
        return base

    # Locate site-specific record strictly without borrowing from another site.
    sites_map = event_visibility.get("sites")
    if isinstance(sites_map, Mapping):
        site_rec = sites_map.get(site_id)
    elif isinstance(sites_map, Sequence) and not isinstance(sites_map, (str, bytes)):
        site_rec = next(
            (row for row in sites_map if isinstance(row, Mapping) and row.get("site_id") == site_id),
            None,
        )
    elif event_visibility.get("site_id") == site_id:
        site_rec = event_visibility
    else:
        site_rec = None

    if site_rec is None:
        base["status"] = "unknown"
        base["reason"] = "missing_site_track"
        base["missing_reasons"] = ["missing_site_track"]
        if event_class == "eclipse" and str(subtype or "").lower() == "solar":
            base["safety_notice"] = solar_safety_notice(str(event_visibility.get("global_phase", "unknown")), is_global=True)
        return base

    if not isinstance(site_rec, Mapping):
        raise EventSuccessError("invalid_type", f"event_visibility.sites[{site_id}] must be a mapping.")

    # Site-level cutoff/expiry check.
    site_override, site_reason = _check_event_cutoff_and_expiry(site_rec, cutoff_dt, as_of_dt)
    if site_override is not None:
        base["status"] = site_override
        base["reason"] = site_reason
        base["missing_reasons"] = [site_reason] if site_reason else []
        if event_class == "eclipse" and str(subtype or "").lower() == "solar":
            base["safety_notice"] = solar_safety_notice(str(site_rec.get("phase", "unknown")))
        return base

    raw_intervals = site_rec.get("intervals") or site_rec.get("visible_intervals") or site_rec.get("illuminated_intervals") or ()
    default_unc = _finite_nonneg_float(
        site_rec.get("timing_uncertainty_seconds", event_visibility.get("timing_uncertainty_seconds", 0.0)),
        "timing_uncertainty_seconds",
    )
    visible, unavailable = _normalize_interval_list(raw_intervals, f"event_visibility[{site_id}].intervals", default_uncertainty_s=default_unc)
    raw_gaps = site_rec.get("gap_intervals") or ()
    _, gap_from_list = _normalize_interval_list(
        [dict(g, visible=False, status="gap") for g in raw_gaps if isinstance(g, Mapping)],
        f"event_visibility[{site_id}].gap_intervals",
    )
    suppressed = list(site_rec.get("suppressed_events") or ()) + list(site_rec.get("suppressed_crossings") or ())
    missing_reasons = [str(r) for r in (site_rec.get("missing_reasons") or ())]
    warnings: list[str] = [str(w) for w in (site_rec.get("warnings") or ())]
    constraints: dict[str, Any] = {}
    site_status = str(site_rec.get("status", "available"))

    # --- Event-class specific guards ---
    if event_class in ("planets", "moon_dark_sky"):
        # Gap-safe invariant: interior/leading/trailing gaps stay explicit unknown, never bridged.
        if gap_from_list or suppressed:
            constraints["gap_safe"] = True
            constraints["interpolation_suppressed_across_gaps"] = True
            if not visible:
                site_status = "unknown"
                missing_reasons.append("ephemeris_gap_unavailable")
            elif site_status == "available":
                site_status = "partial"
                warnings.append("ephemeris_gap_present_interpolation_suppressed")

    elif event_class == "eclipse":
        ecl_type = str(subtype or site_rec.get("eclipse_type") or event_visibility.get("eclipse_type") or "unknown").lower()
        base["subtype"] = ecl_type
        if ecl_type == "solar":
            site_phase = str(site_rec.get("phase") or "unknown").lower()
            global_phase = str(event_visibility.get("global_phase") or site_phase).lower()
            required_phase = str(event_visibility.get("required_phase") or site_rec.get("required_phase") or "").lower()
            has_totality = bool(site_rec.get("has_totality", False)) and site_phase == "total"
            # Mandatory NASA solar safety notice ALWAYS attached.
            notice = site_rec.get("safety_notice") or solar_safety_notice(site_phase)
            if not isinstance(notice, Mapping) or not notice.get("required"):
                notice = solar_safety_notice(site_phase)
            base["safety_notice"] = dict(notice)
            protection_supported = site_rec.get(
                "protection_supported",
                event_visibility.get("protection_supported"),
            )
            constraints["solar_protection_supported"] = protection_supported is True
            constraints["site_phase"] = site_phase
            constraints["global_phase"] = global_phase
            constraints["has_totality"] = has_totality
            constraints["required_phase"] = required_phase or None
            if protection_supported is not True:
                warnings.append("solar_protection_unsupported")
            # Partial site NEVER inherits totality from global event or another site.
            if site_phase != "total":
                constraints["totality_inherited"] = False
                visible = [iv for iv in visible if str(iv.get("phase") or "").lower() != "total"]
                if required_phase == "total":
                    site_status = "phase_mismatch"
                    base["reason"] = "partial_site_cannot_satisfy_totality"
                    visible = []
                    unavailable.append({
                        "start_dt": None, "end_dt": None,
                        "start_utc": None, "end_utc": None,
                        "verbatim_start_utc": None, "verbatim_end_utc": None,
                        "start_local": None, "end_local": None,
                        "crosses_local_midnight": False,
                        "uncertainty_seconds": default_unc,
                        "precision_seconds": 1.0,
                        "visible": False,
                        "status": "phase_mismatch",
                        "reason": "partial_site_cannot_satisfy_totality",
                        "phase": site_phase,
                    })
        elif ecl_type == "lunar":
            # Clip visible intervals strictly at local moonrise/moonset.
            moonrise_dt = _parse_optional_utc(site_rec.get("moonrise_utc"), f"event_visibility[{site_id}].moonrise_utc")
            moonset_dt = _parse_optional_utc(site_rec.get("moonset_utc"), f"event_visibility[{site_id}].moonset_utc")
            constraints["moonrise_utc"] = _format_utc(moonrise_dt) if moonrise_dt else None
            constraints["moonset_utc"] = _format_utc(moonset_dt) if moonset_dt else None
            constraints["clipped_at_moonset"] = False
            constraints["clipped_at_moonrise"] = False
            clipped_visible: list[dict[str, Any]] = []
            for iv in visible:
                s_dt, e_dt = iv["start_dt"], iv["end_dt"]
                if moonrise_dt is not None and e_dt <= moonrise_dt:
                    unavailable.append({**iv, "visible": False, "status": "below_horizon", "reason": "before_moonrise"})
                    constraints["clipped_at_moonrise"] = True
                    continue
                if moonset_dt is not None and s_dt >= moonset_dt:
                    unavailable.append({**iv, "visible": False, "status": "below_horizon", "reason": "after_moonset"})
                    constraints["clipped_at_moonset"] = True
                    continue
                new_s, new_e = s_dt, e_dt
                if moonrise_dt is not None and new_s < moonrise_dt:
                    unavailable.append({
                        **iv,
                        "end_dt": moonrise_dt,
                        "end_utc": _format_utc(moonrise_dt),
                        "end_local": to_st_johns_display(_format_utc(moonrise_dt)),
                        "visible": False,
                        "status": "below_horizon",
                        "reason": "before_moonrise",
                    })
                    new_s = moonrise_dt
                    constraints["clipped_at_moonrise"] = True
                if moonset_dt is not None and new_e > moonset_dt:
                    unavailable.append({
                        **iv,
                        "start_dt": moonset_dt,
                        "start_utc": _format_utc(moonset_dt),
                        "start_local": to_st_johns_display(_format_utc(moonset_dt)),
                        "visible": False,
                        "status": "below_horizon",
                        "reason": "after_moonset",
                    })
                    new_e = moonset_dt
                    constraints["clipped_at_moonset"] = True
                if new_e > new_s:
                    clipped_visible.append({
                        **iv,
                        "start_dt": new_s,
                        "end_dt": new_e,
                        "start_utc": _format_utc(new_s),
                        "end_utc": _format_utc(new_e),
                        "verbatim_start_utc": _format_utc(new_s) if new_s != s_dt else iv["verbatim_start_utc"],
                        "verbatim_end_utc": _format_utc(new_e) if new_e != e_dt else iv["verbatim_end_utc"],
                        "start_local": to_st_johns_display(_format_utc(new_s)),
                        "end_local": to_st_johns_display(_format_utc(new_e)),
                        "crosses_local_midnight": _crosses_local_midnight(_format_utc(new_s), _format_utc(new_e)),
                    })
            visible = clipped_visible
            if not visible and (constraints["clipped_at_moonset"] or constraints["clipped_at_moonrise"]):
                site_status = "below_horizon"
                base["reason"] = "clipped_after_moonset" if constraints["clipped_at_moonset"] else "clipped_before_moonrise"
                missing_reasons.append(base["reason"])

    elif event_class == "meteor_shower":
        # ZHR honesty + single canonical event_id across local midnight.
        zhr = site_rec.get("nominal_zhr", event_visibility.get("nominal_zhr"))
        constraints["nominal_zhr"] = zhr
        constraints["zhr_is_guaranteed_rate"] = False
        constraints["observed_rate_status"] = "uncalibrated_reference_only"
        constraints["attenuation_factors"] = list(_ZHR_ATTENUATION_FACTORS)
        constraints["single_midnight_id_preserved"] = True
        split_ids = event_visibility.get("split_event_ids") or site_rec.get("split_event_ids")
        if split_ids and len(set(split_ids)) > 1:
            raise EventSuccessError(
                "midnight_split_event_id_forbidden",
                "Meteor shower crossing local midnight must retain one canonical event_id.",
            )
        if any(iv["crosses_local_midnight"] for iv in visible):
            base["crosses_local_midnight"] = True
        moon_sep = site_rec.get("moon_separation_status", event_visibility.get("moon_separation_status", "unknown"))
        constraints["moon_separation_status"] = str(moon_sep)
        if moon_sep == "unknown":
            warnings.append("moon_separation_unknown")

    elif event_class in ("deep_sky", "custom"):
        moon_sep = site_rec.get("moon_separation_status", event_visibility.get("moon_separation_status", "unknown"))
        constraints["moon_separation_status"] = str(moon_sep)
        if moon_sep == "unknown":
            warnings.append("moon_separation_unknown")
        if site_rec.get("field_extent_arcmin") is not None:
            constraints["field_extent_arcmin"] = _finite_pos_float(site_rec["field_extent_arcmin"], "field_extent_arcmin")

    elif event_class in ("comet", "occultation", "satellite_pass"):
        # Strict orbital expiry suppression (ADR 0001 + #832).
        max_age = _finite_pos_float(
            event_visibility.get("max_orbital_age_seconds", _DEFAULT_MAX_ORBITAL_AGE_SECONDS[event_class]),
            "max_orbital_age_seconds",
        )
        orb_epoch_dt = _parse_optional_utc(
            site_rec.get("orbital_epoch_utc", event_visibility.get("orbital_epoch_utc")),
            "orbital_epoch_utc",
        )
        orb_expired = bool(site_rec.get("orbital_elements_expired", event_visibility.get("orbital_elements_expired", False)))
        if orb_epoch_dt is not None:
            check_ref = as_of_dt
            if visible:
                max_end = max(iv["end_dt"] for iv in visible)
                check_ref = max(check_ref, max_end)
                min_start = min(iv["start_dt"] for iv in visible)
                if event_class == "satellite_pass" and min_start < orb_epoch_dt:
                    orb_expired = True
            if (check_ref - orb_epoch_dt).total_seconds() > max_age:
                orb_expired = True
        if orb_expired:
            base["status"] = "expired"
            base["reason"] = "orbital_elements_expired"
            base["missing_reasons"] = ["orbital_elements_expired"]
            base["constraints"] = {"orbital_elements_expired": True, "max_orbital_age_seconds": max_age}
            return base

        # Strict site isolation: covered_sites check.
        covered_sites = event_visibility.get("covered_sites")
        if covered_sites is not None and site_id not in covered_sites:
            base["status"] = "unknown"
            base["reason"] = "missing_site_track"
            base["missing_reasons"] = ["missing_site_track"]
            return base

        # Outside modeled shadow (occultation) is an explicit modeled miss, not unknown.
        if event_class == "occultation" and site_status == "outside-modeled-shadow":
            visible = []
            base["reason"] = "outside-modeled-shadow"

        shared_err = site_rec.get("shared_path_error", event_visibility.get("shared_path_error"))
        if shared_err is not None:
            base["shared_path_error"] = dict(shared_err) if isinstance(shared_err, Mapping) else shared_err
        constraints["subsecond_precision_preserved"] = True
        constraints["max_orbital_age_seconds"] = max_age
        if orb_epoch_dt is not None:
            constraints["orbital_epoch_utc"] = _format_utc(orb_epoch_dt)

    elif event_class == "aurora":
        # Strict native zero vs missing distinction + setup-time support gate (#833).
        raw_pct = site_rec.get("ovation_probability_pct")
        val_status = str(site_rec.get("value_status", "missing" if raw_pct is None else ("native_zero" if raw_pct == 0 else "positive")))
        if raw_pct is None and val_status == "native_zero":
            raise EventSuccessError("invalid_aurora_reading", "native_zero requires ovation_probability_pct == 0.")
        if raw_pct is not None and val_status in ("missing", "stale", "expired", "corrupt", "invalid"):
            raise EventSuccessError(
                "invalid_aurora_reading",
                f"Unavailable value_status '{val_status}' must carry ovation_probability_pct=None.",
            )
        if raw_pct is not None:
            pct_val = _finite_nonneg_float(raw_pct, "ovation_probability_pct")
            if pct_val > 100.0:
                raise EventSuccessError("invalid_aurora_reading", "ovation_probability_pct must be in [0, 100].")
            if pct_val == 0.0:
                val_status = "native_zero"
            elif val_status == "native_zero":
                raise EventSuccessError("invalid_aurora_reading", "Positive ovation_probability_pct cannot be native_zero.")
        else:
            pct_val = None

        constraints[_NOAA_OVATION_METRIC] = pct_val
        constraints["value_status"] = val_status
        constraints["reading_available"] = val_status in ("native_zero", "positive")
        constraints["native_zero_distinct_from_missing"] = True
        constraints["attribution"] = _NOAA_OVATION_ATTRIBUTION
        constraints["metric_meaning"] = _NOAA_OVATION_MEANING
        constraints["emission_height_km"] = site_rec.get("emission_height_km", 110)

        target_dt = _parse_optional_utc(
            site_rec.get("forecast_target_utc", event_visibility.get("forecast_target_utc")),
            "aurora.forecast_target_utc",
        )
        setup_dt = _parse_optional_utc(
            site_rec.get("arrival_plus_setup_utc", event_visibility.get("arrival_plus_setup_utc")),
            "aurora.arrival_plus_setup_utc",
        )
        tol_min = _finite_nonneg_float(
            site_rec.get("tolerance_minutes", event_visibility.get("tolerance_minutes", 0.0)),
            "aurora.tolerance_minutes",
        )
        support_status = str(site_rec.get("forecast_support_status", event_visibility.get("forecast_support_status", "unknown")))
        if target_dt is not None and setup_dt is not None:
            if target_dt + timedelta(minutes=tol_min) < setup_dt:
                support_status = "expired_before_setup"
            else:
                support_status = "supported"
        constraints["forecast_target_utc"] = _format_utc(target_dt) if target_dt else None
        constraints["arrival_plus_setup_utc"] = _format_utc(setup_dt) if setup_dt else None
        constraints["tolerance_minutes"] = tol_min
        constraints["forecast_support_status"] = support_status

        if val_status in ("missing", "stale", "expired", "corrupt", "invalid"):
            visible = []
            site_status = "unavailable" if val_status != "expired" else "expired"
            base["reason"] = f"aurora_reading_{val_status}"
            missing_reasons.append(base["reason"])
        elif support_status in ("expired_before_setup", "unsupported"):
            visible = []
            site_status = "unknown"
            base["reason"] = "forecast_expired_before_setup"
            missing_reasons.append("forecast_expired_before_setup")

    if not base["reason"]:
        if site_status == "outside-modeled-shadow":
            base["reason"] = "outside-modeled-shadow"
        elif site_status == "unavailable":
            base["reason"] = missing_reasons[0] if missing_reasons else "event_visibility_unavailable"
        elif not visible and site_status == "available":
            site_status = "unknown" if missing_reasons or gap_from_list or suppressed else "unavailable"
            base["reason"] = missing_reasons[0] if missing_reasons else "no_visible_event_interval"

    all_cross_midnight = base["crosses_local_midnight"] or any(iv["crosses_local_midnight"] for iv in visible)
    base.update({
        "status": site_status,
        "visible_intervals": visible,
        "unavailable_intervals": unavailable,
        "gap_intervals": gap_from_list,
        "suppressed_events": suppressed,
        "missing_reasons": sorted(set(missing_reasons)),
        "warnings": sorted(set(warnings)),
        "constraints": constraints,
        "crosses_local_midnight": all_cross_midnight,
    })
    return base


def _serialize_site_event(site_ev: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "event_class": site_ev["event_class"],
        "event_id": site_ev["event_id"],
        "subtype": site_ev["subtype"],
        "site_id": site_ev["site_id"],
        "evidence_kind": site_ev["evidence_kind"],
        "status": site_ev["status"],
        "reason": site_ev["reason"],
        "visible_intervals": [_serialize_interval(iv) for iv in site_ev["visible_intervals"]],
        "unavailable_intervals": [_serialize_interval(iv) for iv in site_ev["unavailable_intervals"] if iv.get("start_utc")],
        "gap_intervals": [_serialize_interval(iv) for iv in site_ev["gap_intervals"]],
        "suppressed_events": list(site_ev["suppressed_events"]),
        "missing_reasons": list(site_ev["missing_reasons"]),
        "warnings": list(site_ev["warnings"]),
        "constraints": dict(site_ev["constraints"]),
        "safety_notice": dict(site_ev["safety_notice"]) if site_ev["safety_notice"] else None,
        "crosses_local_midnight": site_ev["crosses_local_midnight"],
        "single_midnight_id_preserved": site_ev["single_midnight_id_preserved"],
        "shared_path_error": site_ev["shared_path_error"],
    }


# ---------------------------------------------------------------------------
# Optical readiness gate (isolates unsupported optics to the affected mode)
# ---------------------------------------------------------------------------

def _evaluate_mode_optics(
    mode: str,
    site_ev: Mapping[str, Any],
    site_optics: Mapping[str, Any] | None,
) -> tuple[Outcome, str, dict[str, Any]]:
    """Evaluate optical support for ONE mode; unsupported optics yield UNKNOWN."""
    details: dict[str, Any] = {"mode": mode, "supplied": site_optics is not None}

    # Solar safety protection gate blocks direct optical/visual/imaging confirmation.
    if site_ev["event_class"] == "eclipse" and site_ev.get("subtype") == "solar":
        if not site_ev["constraints"].get("solar_protection_supported", False):
            details["solar_protection_supported"] = False
            return Outcome.UNKNOWN, "solar-protection-unsupported", details

    if site_optics is None:
        return Outcome.PASS, "optics_not_constrained", details

    # Mode-specific override inside site_optics, falling back to shared keys.
    mode_cfg = site_optics.get(mode) if isinstance(site_optics.get(mode), Mapping) else {}
    def _get(key: str, default: Any = None) -> Any:
        return mode_cfg[key] if key in mode_cfg else site_optics.get(key, default)

    if mode == "visual":
        contrast_supported = _get("contrast_supported", True)
        if contrast_supported is None:
            return Outcome.UNKNOWN, "contrast_unknown", {**details, "contrast_supported": None}
        if contrast_supported is False:
            return Outcome.FAIL, "contrast_outside_limit", {**details, "contrast_supported": False}
        min_contrast = _get("min_contrast")
        contrast_bounds = _get("contrast_bounds")
        if min_contrast is not None:
            lim = _finite_pos_float(min_contrast, "optics.min_contrast")
            if contrast_bounds is None:
                return Outcome.UNKNOWN, "contrast_unknown", {**details, "min_contrast": lim}
            lo, hi = float(contrast_bounds[0]), float(contrast_bounds[1])
            if hi < lim:
                return Outcome.FAIL, "contrast_outside_limit", {**details, "contrast_bounds": [lo, hi], "min_contrast": lim}
            if lo < lim:
                return Outcome.UNKNOWN, "contrast_straddles_limit", {**details, "contrast_bounds": [lo, hi], "min_contrast": lim}
        return Outcome.PASS, "visual_optics_supported", details

    if mode == "telescope":
        # Check seeing / atmospheric turbulence independently.
        seeing_qualified = _get("seeing_qualified")
        max_blur = _get("max_blur_arcsec")
        blur_bounds = _get("blur_arcsec_bounds")
        seeing_supported = _get("seeing_supported")
        if seeing_supported is False:
            return Outcome.UNKNOWN, "seeing_unsupported", {**details, "seeing_supported": False}
        if seeing_qualified is False:
            return Outcome.UNKNOWN, "seeing_unqualified", {**details, "seeing_qualified": False}
        if max_blur is not None:
            lim = _finite_pos_float(max_blur, "optics.max_blur_arcsec")
            if blur_bounds is None or seeing_qualified is None:
                return Outcome.UNKNOWN, "blur_unknown", {**details, "max_blur_arcsec": lim, "seeing_qualified": seeing_qualified}
            lo, hi = float(blur_bounds[0]), float(blur_bounds[1])
            if lo > lim:
                return Outcome.FAIL, "blur_outside_limit", {**details, "blur_arcsec_bounds": [lo, hi], "max_blur_arcsec": lim}
            if hi > lim:
                return Outcome.UNKNOWN, "blur_straddles_limit", {**details, "blur_arcsec_bounds": [lo, hi], "max_blur_arcsec": lim}
        elif seeing_qualified is None and "seeing_qualified" in site_optics:
            return Outcome.UNKNOWN, "blur_unknown", {**details, "seeing_qualified": None}

        # Check dew margin independently (unsupported/missing dew yields UNKNOWN, never FAIL).
        min_dew = _get("min_dew_margin_c")
        dew_bounds = _get("dew_margin_c_bounds")
        if _get("dew_supported") is False:
            return Outcome.UNKNOWN, "dew_unsupported", {**details, "dew_supported": False}
        if min_dew is not None:
            lim_dew = _finite_nonneg_float(min_dew, "optics.min_dew_margin_c")
            if dew_bounds is None:
                return Outcome.UNKNOWN, "dew_margin_unknown", {**details, "min_dew_margin_c": lim_dew}
            lo, hi = float(dew_bounds[0]), float(dew_bounds[1])
            if hi < lim_dew:
                return Outcome.FAIL, "dew_margin_outside_limit", {**details, "dew_margin_c_bounds": [lo, hi], "min_dew_margin_c": lim_dew}
            if lo < lim_dew:
                return Outcome.UNKNOWN, "dew_margin_straddles_limit", {**details, "dew_margin_c_bounds": [lo, hi], "min_dew_margin_c": lim_dew}
        elif "dew_margin_c_bounds" in site_optics and dew_bounds is None:
            return Outcome.UNKNOWN, "dew_margin_unknown", details

        # Check contrast independently.
        contrast_supported = _get("contrast_supported", True)
        if contrast_supported is None:
            return Outcome.UNKNOWN, "contrast_unknown", {**details, "contrast_supported": None}
        if contrast_supported is False:
            return Outcome.FAIL, "contrast_outside_limit", {**details, "contrast_supported": False}
        return Outcome.PASS, "telescope_optics_supported", details

    # Camera / exposure modes: continuous_recording, scheduled_exposure
    if _get("detector_supported") is False:
        return Outcome.UNKNOWN, "detector_unsupported", {**details, "detector_supported": False}
    if _get("band_supported") is False:
        return Outcome.UNKNOWN, "incompatible_detector_band", {**details, "band_supported": False}
    min_snr = _get("min_snr")
    snr_bounds = _get("snr_bounds")
    if min_snr is not None:
        lim_snr = _finite_pos_float(min_snr, "optics.min_snr")
        if snr_bounds is None:
            return Outcome.UNKNOWN, "camera_snr_unknown", {**details, "min_snr": lim_snr}
        lo, hi = float(snr_bounds[0]), float(snr_bounds[1])
        if hi < lim_snr:
            return Outcome.FAIL, "camera_snr_below_limit", {**details, "snr_bounds": [lo, hi], "min_snr": lim_snr}
        if lo < lim_snr:
            return Outcome.UNKNOWN, "camera_snr_uncertain", {**details, "snr_bounds": [lo, hi], "min_snr": lim_snr}
    return Outcome.PASS, "camera_optics_supported", details


# ---------------------------------------------------------------------------
# Clearance construction from worlds + event visibility + timing uncertainty
# ---------------------------------------------------------------------------

def _event_clearance_bounds(
    site_ev: Mapping[str, Any],
    event_window: Window,
) -> tuple[list[tuple[datetime, datetime]], list[tuple[datetime, datetime]], str]:
    """Compute `(certain_intervals, possible_intervals, status)` with timing uncertainty."""
    ev_status = site_ev["status"]
    if ev_status == "phase_mismatch":
        return [], [], "partial_site_cannot_satisfy_totality"
    if ev_status == "outside-modeled-shadow":
        return [], [], "outside-modeled-shadow"
    if ev_status == "below_horizon":
        return [], [], site_ev["reason"] or "below_horizon"

    certain: list[tuple[datetime, datetime]] = []
    possible: list[tuple[datetime, datetime]] = []
    for iv in site_ev["visible_intervals"]:
        s_dt: datetime = iv["start_dt"]
        e_dt: datetime = iv["end_dt"]
        unc = timedelta(seconds=float(iv["uncertainty_seconds"]))
        # Guaranteed interval shrinks inward by timing uncertainty.
        cs, ce = max(event_window.start, s_dt + unc), min(event_window.end, e_dt - unc)
        if ce > cs:
            certain.append((cs, ce))
        # Possible interval expands outward by timing uncertainty.
        ps, pe = max(event_window.start, s_dt - unc), min(event_window.end, e_dt + unc)
        if pe > ps:
            possible.append((ps, pe))
    certain = _merge_intervals(certain)
    possible = _merge_intervals(possible)
    if site_ev["event_class"] == "unknown" or ev_status in ("unavailable", "expired", "excluded"):
        return [], [], site_ev["reason"] or "event_visibility_unavailable"
    return certain, possible, site_ev["reason"] or "event_supported"


def _build_clearance_for_world(
    event_window: Window,
    site_ev: Mapping[str, Any],
    *,
    weather_certain: Sequence[tuple[datetime, datetime]],
    weather_possible: Sequence[tuple[datetime, datetime]],
    weather_unavailable_reason: str | None = None,
    contacts_utc: Sequence[datetime] = (),
) -> tuple[Clearance, str]:
    """Intersect event visibility bounds and weather/directional bounds into `v4_exposures.Clearance`."""
    ev_certain, ev_possible, ev_reason = _event_clearance_bounds(site_ev, event_window)

    # Hard modeled event failures (partial site vs totality, outside shadow, below horizon)
    # cannot be rescued by clear weather.
    if site_ev["status"] in ("phase_mismatch", "outside-modeled-shadow", "below_horizon"):
        segments = (Segment(event_window, Margin(-1, -1), Margin(-1, -1)),)
        return clearance(event_window, (segments,), contacts=contacts_utc), ev_reason

    # Unavailable / expired / excluded / unknown event visibility without visible intervals
    # leaves the whole window UNKNOWN (never silently collapsing to FAIL).
    if site_ev["status"] in ("unavailable", "expired", "excluded") or (
        site_ev["status"] == "unknown" and not ev_possible
    ):
        segments = (Segment(event_window, Margin(-1, 1), Margin(-1, 1)),)
        return clearance(event_window, (segments,), contacts=contacts_utc), ev_reason

    w_certain = _merge_intervals([(max(event_window.start, s), min(event_window.end, e)) for s, e in weather_certain if min(event_window.end, e) > max(event_window.start, s)])
    w_possible = _merge_intervals([(max(event_window.start, s), min(event_window.end, e)) for s, e in weather_possible if min(event_window.end, e) > max(event_window.start, s)])

    certain_both = _intersect_intervals(ev_certain, w_certain)
    possible_both = _intersect_intervals(ev_possible, w_possible)
    # Any interval inside possible_both but outside certain_both is UNKNOWN (-1, 1).
    unknown_both = _subtract_intervals(possible_both, certain_both)
    # Everything outside possible_both is FAIL (-1, -1).
    fail_spans = _subtract_intervals([(event_window.start, event_window.end)], possible_both)

    tagged: list[tuple[datetime, datetime, Margin]] = []
    for s, e in certain_both:
        tagged.append((s, e, Margin(1, 1)))
    for s, e in unknown_both:
        tagged.append((s, e, Margin(-1, 1)))
    for s, e in fail_spans:
        tagged.append((s, e, Margin(-1, -1)))
    tagged.sort(key=lambda row: (row[0], row[1]))

    segments = tuple(Segment(Window(s, e), m, m) for s, e, m in tagged if e > s)
    if not segments:
        segments = (Segment(event_window, Margin(-1, 1), Margin(-1, 1)),)
    reason = weather_unavailable_reason or ev_reason
    return clearance(event_window, (segments,), contacts=contacts_utc), reason


def _parse_session_config(
    session_cfg: Mapping[str, Any],
    fallback_window: tuple[datetime, datetime] | None,
) -> dict[str, Any]:
    if not isinstance(session_cfg, Mapping):
        raise EventSuccessError("invalid_type", "session must be a mapping.")
    _check_safe_payload(session_cfg, "session.")
    if "window_start_utc" in session_cfg and "window_end_utc" in session_cfg:
        ws = _parse_utc(session_cfg["window_start_utc"], "session.window_start_utc")
        we = _parse_utc(session_cfg["window_end_utc"], "session.window_end_utc")
    elif fallback_window is not None:
        ws, we = fallback_window
    else:
        raise EventSuccessError("missing_field", "session requires window_start_utc and window_end_utc.")
    if we <= ws:
        raise EventSuccessError("invalid_window", "session window_end_utc must be after window_start_utc.")
    event_window = Window(ws, we)
    setup_s = _finite_nonneg_float(session_cfg.get("setup_seconds", 0.0), "session.setup_seconds")
    pack_s = _finite_nonneg_float(session_cfg.get("pack_up_seconds", 0.0), "session.pack_up_seconds")
    rec_dur = _finite_pos_float(session_cfg.get("recording_duration_seconds", 60.0), "session.recording_duration_seconds")
    exp_dur = _finite_pos_float(session_cfg.get("exposure_duration_seconds", rec_dur), "session.exposure_duration_seconds")
    vis_dur = _finite_pos_float(session_cfg.get("visual_duration_seconds", 60.0), "session.visual_duration_seconds")
    tel_dur = _finite_pos_float(session_cfg.get("telescope_duration_seconds", 60.0), "session.telescope_duration_seconds")

    # Predeclared scheduled exposure start (or trigger policy).
    scheduled_start = _parse_optional_utc(session_cfg.get("scheduled_start_utc"), "session.scheduled_start_utc")
    raw_trigger = session_cfg.get("trigger")
    trigger_obj: Trigger | None = None
    observations: tuple[Observation, ...] = ()
    if raw_trigger is not None:
        if not isinstance(raw_trigger, Mapping):
            raise EventSuccessError("invalid_type", "session.trigger must be a mapping.")
        checks = tuple(_parse_utc(t, "session.trigger.checks[]") for t in raw_trigger.get("checks", ()))
        delay_s = _finite_nonneg_float(raw_trigger.get("delay_seconds", 0.0), "session.trigger.delay_seconds")
        fallback_dt = _parse_optional_utc(raw_trigger.get("fallback_utc"), "session.trigger.fallback_utc")
        try:
            trigger_obj = Trigger(checks, str(raw_trigger["value"]), delay_s, fallback_dt)
        except (KeyError, ValueError) as exc:
            raise EventSuccessError("invalid_trigger", f"Invalid trigger: {exc}") from exc
        obs_list = []
        for idx, ob in enumerate(session_cfg.get("observations", ())):
            try:
                obs_list.append(Observation(
                    str(ob["value"]),
                    _parse_utc(ob["observed_utc"], f"observations[{idx}].observed_utc"),
                    _parse_utc(ob["received_utc"], f"observations[{idx}].received_utc"),
                    _parse_utc(ob["expires_utc"], f"observations[{idx}].expires_utc"),
                ))
            except (KeyError, ValueError) as exc:
                raise EventSuccessError("invalid_observation", f"Invalid observation[{idx}]: {exc}") from exc
        observations = tuple(obs_list)

    if scheduled_start is None and trigger_obj is None:
        scheduled_start = ws + timedelta(seconds=setup_s)

    contacts_utc = tuple(
        _parse_utc(t, "session.contacts_utc[]")
        for t in session_cfg.get("contacts_utc", ())
    )
    return {
        "window": event_window,
        "setup_seconds": setup_s,
        "pack_up_seconds": pack_s,
        "recording_duration_seconds": rec_dur,
        "exposure_duration_seconds": exp_dur,
        "visual_duration_seconds": vis_dur,
        "telescope_duration_seconds": tel_dur,
        "scheduled_start_utc": scheduled_start,
        "trigger": trigger_obj,
        "observations": observations,
        "contacts_utc": contacts_utc,
        "session_obj": Session(event_window, setup_s, pack_s),
    }


def _extract_worlds_from_scenarios(
    scenarios: Mapping[str, Any],
    candidate_sites: tuple[str, ...],
    member_ids: Sequence[int] | None,
    *,
    clear_min_fraction: Fraction = DEFAULT_CLEAR_MIN_FRACTION,
    overcast_max_fraction: Fraction = DEFAULT_OVERCAST_MAX_FRACTION,
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, Any]]:
    """Build per-member weather/directional interval worlds from `v4_live_scenarios` output."""
    if scenarios.get("schema_version") != SCENARIOS_SCHEMA_VERSION:
        raise EventSuccessError(
            "unsupported_schema_version",
            f"Expected scenarios schema_version '{SCENARIOS_SCHEMA_VERSION}'.",
        )
    if scenarios.get("silent_fallback_permitted") is not False:
        raise EventSuccessError("silent_fallback_forbidden", "scenarios must declare silent_fallback_permitted=False.")
    _check_safe_payload(scenarios, "scenarios.")

    valid_times_utc = tuple(scenarios.get("weather_provenance", {}).get("valid_times_utc", ()))
    valid_dts = tuple(_parse_utc(t, "scenarios.weather_provenance.valid_times_utc") for t in valid_times_utc)
    access_by_site = {
        s: str(scenarios.get("sites", {}).get(s, {}).get("access_status", "unknown"))
        for s in candidate_sites
    }
    by_member = {int(row["member_id"]): row for row in scenarios.get("members", ())}
    selected_members = tuple(sorted(by_member.keys()) if member_ids is None else member_ids)
    if not selected_members:
        raise EventSuccessError("invalid_member_identity", "At least one member_id is required.")

    # Index verbose frames if available (provides exact per-hour status for each member/site).
    frame_index: dict[tuple[int, str, str], Mapping[str, Any]] = {}
    for frame in scenarios.get("frames", ()):
        if isinstance(frame, Mapping) and "member_id" in frame and "site_id" in frame and "valid_utc" in frame:
            frame_index[(int(frame["member_id"]), str(frame["site_id"]), str(frame["valid_utc"]))] = frame

    worlds: list[dict[str, Any]] = []
    n_selected = len(selected_members)
    weight = Fraction(1, n_selected)

    for m in selected_members:
        if m not in by_member:
            raise EventSuccessError("invalid_member_identity", f"Unknown member_id {m}.")
        row = by_member[m]
        m_label = str(row.get("member_label", MEMBER_LABELS[m]))
        site_windows: dict[str, dict[str, Any]] = {}
        for site_id in candidate_sites:
            s_row = row.get("sites", {}).get(site_id, {})
            c_bounds = s_row.get("combined_bounds", {})
            lo = Fraction(c_bounds.get("lower_exact", "0/1"))
            hi = Fraction(c_bounds.get("upper_exact", "1/1"))
            reasons = list(s_row.get("reasons", ()))

            certain: list[tuple[datetime, datetime]] = []
            possible: list[tuple[datetime, datetime]] = []
            dir_status = "available"
            weather_reason: str | None = reasons[0] if reasons else None

            if not valid_dts:
                dir_status = "unavailable"
                weather_reason = weather_reason or "wn3_trajectories_unavailable"
            else:
                for t_utc, t_dt in zip(valid_times_utc, valid_dts, strict=True):
                    span_end = t_dt + _HOUR
                    f = frame_index.get((m, site_id, t_utc))
                    if f is not None:
                        cb = f.get("combined_bounds", {})
                        f_lo = Fraction(cb.get("lower_exact", "0/1"))
                        f_hi = Fraction(cb.get("upper_exact", "1/1"))
                        c_status = str(f.get("combined_status", "unresolved_weather"))
                        if c_status == "obstructed":
                            dir_status = "obstructed"
                            continue
                        if f_lo >= clear_min_fraction:
                            certain.append((t_dt, span_end))
                            possible.append((t_dt, span_end))
                        elif f_hi <= overcast_max_fraction:
                            pass  # Definitely overcast/blocked.
                        else:
                            possible.append((t_dt, span_end))
                    else:
                        # Fallback to member-level conservative bounds when frames were truncated.
                        if lo >= clear_min_fraction:
                            certain.append((t_dt, span_end))
                            possible.append((t_dt, span_end))
                        elif hi <= overcast_max_fraction:
                            pass  # Definitely overcast/blocked.
                        else:
                            possible.append((t_dt, span_end))
            site_windows[site_id] = {
                "certain": _merge_intervals(certain),
                "possible": _merge_intervals(possible),
                "weather_reason": weather_reason,
                "directional_status": dir_status,
                "combined_lower_exact": f"{lo.numerator}/{lo.denominator}",
                "combined_upper_exact": f"{hi.numerator}/{hi.denominator}",
            }
        worlds.append({
            "world_id": f"{scenarios['scenario_id']}:{m_label}",
            "member_id": m,
            "member_label": m_label,
            "weight": weight,
            "sites": site_windows,
        })

    meta = {
        "source": "v4_live_scenarios",
        "scenario_id": str(scenarios["scenario_id"]),
        "status": str(scenarios["status"]),
        "decision_cutoff_utc": str(scenarios["decision_cutoff_utc"]),
        "evidence_kind": str(scenarios.get("evidence_kind", "unknown")),
        "valid_times_utc": list(valid_times_utc),
        "frames_truncated": bool(scenarios.get("frames_truncated", False)),
    }
    return worlds, access_by_site, meta


def _extract_worlds_from_openings(
    openings: Sequence[Mapping[str, Any]],
    candidate_sites: tuple[str, ...],
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, Any]]:
    """Build explicit sub-hourly opening worlds (for short-opening & timing-uncertainty evaluation)."""
    if not openings:
        raise EventSuccessError("invalid_openings", "openings must be a non-empty sequence.")
    access_by_site: dict[str, str] = {s: "unknown" for s in candidate_sites}
    worlds: list[dict[str, Any]] = []
    total_w = Fraction(0)

    for idx, raw in enumerate(openings):
        if not isinstance(raw, Mapping):
            raise EventSuccessError("invalid_openings", f"openings[{idx}] must be a mapping.")
        _check_safe_payload(raw, f"openings[{idx}].")
        wid = str(raw.get("world_id") or f"opening-{idx:02d}")
        m_label = str(raw.get("member_label") or wid)
        m_id = int(raw.get("member_id", idx))
        raw_w = raw.get("weight", Fraction(1, len(openings)))
        weight = raw_w if isinstance(raw_w, Fraction) else Fraction(str(raw_w))
        if weight <= 0 or weight > 1:
            raise EventSuccessError("invalid_weight", f"openings[{idx}].weight must be in (0, 1].")
        total_w += weight

        raw_sites = raw.get("sites", {})
        site_windows: dict[str, dict[str, Any]] = {}
        for site_id in candidate_sites:
            s_cfg = raw_sites.get(site_id, {}) if isinstance(raw_sites, Mapping) else {}
            if "access_status" in s_cfg:
                access_by_site[site_id] = str(s_cfg["access_status"])
            c_raw = s_cfg.get("clear_intervals") or s_cfg.get("certain_intervals") or ()
            p_raw = s_cfg.get("possible_intervals", c_raw)
            certain: list[tuple[datetime, datetime]] = []
            possible: list[tuple[datetime, datetime]] = []
            for j, iv in enumerate(c_raw):
                s = _parse_utc(iv["start_utc"], f"openings[{idx}].sites[{site_id}].clear[{j}].start_utc")
                e = _parse_utc(iv["end_utc"], f"openings[{idx}].sites[{site_id}].clear[{j}].end_utc")
                if e <= s:
                    raise EventSuccessError("invalid_interval", "Opening interval end_utc must exceed start_utc.")
                certain.append((s, e))
            for j, iv in enumerate(p_raw):
                s = _parse_utc(iv["start_utc"], f"openings[{idx}].sites[{site_id}].possible[{j}].start_utc")
                e = _parse_utc(iv["end_utc"], f"openings[{idx}].sites[{site_id}].possible[{j}].end_utc")
                if e <= s:
                    raise EventSuccessError("invalid_interval", "Opening interval end_utc must exceed start_utc.")
                possible.append((s, e))
            site_windows[site_id] = {
                "certain": _merge_intervals(certain),
                "possible": _merge_intervals(possible),
                "weather_reason": s_cfg.get("reason"),
                "directional_status": str(s_cfg.get("directional_status", "available")),
            }
        worlds.append({
            "world_id": wid,
            "member_id": m_id,
            "member_label": m_label,
            "weight": weight,
            "sites": site_windows,
        })

    if total_w != 1:
        raise EventSuccessError("invalid_weight", f"Opening world weights must sum to 1 (got {total_w}).")

    return worlds, access_by_site, {
        "source": "explicit_openings",
        "world_count": len(worlds),
    }


def _evaluate_single_mode(
    mode: str,
    clear: Clearance,
    session_info: Mapping[str, Any],
    site_ev: Mapping[str, Any],
    site_optics: Mapping[str, Any] | None,
    weather_reason: str,
) -> dict[str, Any]:
    """Score one `(world, site, mode)` triple without collapsing unknown to failure."""
    event_window: Window = session_info["window"]
    session_obj: Session = session_info["session_obj"]

    opt_outcome, opt_reason, opt_details = _evaluate_mode_optics(mode, site_ev, site_optics)
    timing_details: dict[str, Any] = {}
    event_fail_override = site_ev["status"] in ("phase_mismatch", "outside-modeled-shadow", "below_horizon")
    if mode == "continuous_recording":
        rec_dur = session_info["recording_duration_seconds"]
        rec = score_recording(clear, session_obj, rec_dur)
        clear_outcome = rec.outcome
        clear_reason = (
            "recording_opening_met" if clear_outcome == Outcome.PASS
            else (
                weather_reason if (clear_outcome == Outcome.FAIL and event_fail_override)
                else ("recording_opening_too_short" if clear_outcome == Outcome.FAIL else weather_reason or "recording_opening_uncertain")
            )
        )
        timing_details = {
            "required_duration_seconds": rec_dur,
            "guaranteed_seconds": float(rec.guaranteed_seconds),
            "possible_seconds": float(rec.possible_seconds),
        }
    elif mode == "scheduled_exposure":
        exp_dur = session_info["exposure_duration_seconds"]
        policy: datetime | Trigger = (
            session_info["trigger"] if session_info["trigger"] is not None else session_info["scheduled_start_utc"]
        )
        choice: ExposureChoice = choose_exposure(event_window, policy, session_info["observations"])
        clear_outcome = score_exposure(clear, session_obj, exp_dur, choice)
        if clear_outcome == Outcome.PASS:
            clear_reason = "scheduled_exposure_met"
        elif clear_outcome == Outcome.FAIL:
            clear_reason = (
                weather_reason if event_fail_override
                else ("scheduled_exposure_missed_opening" if choice.start is not None else choice.reason)
            )
        else:
            clear_reason = weather_reason or "scheduled_exposure_uncertain"
        timing_details = {
            "policy_reason": choice.reason,
            "required_duration_seconds": exp_dur,
            "selected_start_offset_seconds": float(choice.start) if choice.start is not None else None,
            "selected_start_utc": (
                _format_utc(event_window.start + timedelta(seconds=float(choice.start)))
                if choice.start is not None
                else None
            ),
            "selected_start_local": (
                to_st_johns_display(_format_utc(event_window.start + timedelta(seconds=float(choice.start))))
                if choice.start is not None
                else None
            ),
        }
    else:
        dur_key = "visual_duration_seconds" if mode == "visual" else "telescope_duration_seconds"
        req_dur = session_info[dur_key]
        rec = score_recording(clear, session_obj, req_dur)
        clear_outcome = rec.outcome
        clear_reason = (
            f"{mode}_window_met" if clear_outcome == Outcome.PASS
            else (
                weather_reason if (clear_outcome == Outcome.FAIL and event_fail_override)
                else (f"{mode}_window_too_short" if clear_outcome == Outcome.FAIL else weather_reason or f"{mode}_window_uncertain")
            )
        )
        timing_details = {
            "required_duration_seconds": req_dur,
            "guaranteed_seconds": float(rec.guaranteed_seconds),
            "possible_seconds": float(rec.possible_seconds),
        }

    # Combine clearance+event with optics conservatively: FAIL > UNKNOWN > PASS.
    if clear_outcome == Outcome.FAIL:
        final_outcome = Outcome.FAIL
        final_reason = clear_reason
    elif opt_outcome == Outcome.FAIL:
        final_outcome = Outcome.FAIL
        final_reason = opt_reason
    elif clear_outcome == Outcome.UNKNOWN:
        final_outcome = Outcome.UNKNOWN
        final_reason = clear_reason
    elif opt_outcome == Outcome.UNKNOWN:
        final_outcome = Outcome.UNKNOWN
        final_reason = opt_reason
    else:
        final_outcome = Outcome.PASS
        final_reason = "criteria_met"

    # Quality numeric value: 1.0 (pass), 0.0 (fail), None (unknown — never collapsed to 0.0).
    quality: float | None = (
        1.0 if final_outcome == Outcome.PASS else (0.0 if final_outcome == Outcome.FAIL else None)
    )
    return {
        "mode": mode,
        "status": final_outcome.value,
        "outcome": final_outcome.value,
        "quality": quality,
        "reason": final_reason,
        "components": {
            "event_visibility_status": site_ev["status"],
            "clearance_outcome": clear_outcome.value,
            "clearance_reason": clear_reason,
            "optics_outcome": opt_outcome.value,
            "optics_reason": opt_reason,
        },
        "timing": timing_details,
        "optics": opt_details,
    }


# ---------------------------------------------------------------------------
# Public evaluator & bridges
# ---------------------------------------------------------------------------

def evaluate_event_success(
    *,
    scenarios: Mapping[str, Any] | None = None,
    openings: Sequence[Mapping[str, Any]] | None = None,
    event_visibility: Mapping[str, Any] | None = None,
    session: Mapping[str, Any],
    modes: Sequence[str] = OBSERVING_MODES,
    optics: Mapping[str, Any] | None = None,
    weather_thresholds: Mapping[str, Any] | None = None,
    decision_cutoff_utc: str | None = None,
    as_of_utc: str | None = None,
    plan_mode: str = "live_plan",
    member_ids: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Evaluate event-specific V4 observing success across modes, sites, and worlds."""
    if scenarios is None and openings is None:
        raise EventSuccessError("missing_field", "Supply either 'scenarios' or 'openings'.")
    if not isinstance(modes, (list, tuple)) or not modes:
        raise EventSuccessError("invalid_modes", "modes must be a non-empty sequence.")
    mode_tuple = tuple(modes)
    if len(set(mode_tuple)) != len(mode_tuple) or any(m not in OBSERVING_MODES for m in mode_tuple):
        raise EventSuccessError("invalid_modes", f"modes must be unique values from {OBSERVING_MODES}.")
    if optics is not None and not isinstance(optics, Mapping):
        raise EventSuccessError("invalid_type", "optics must be a mapping or None.")
    if optics is not None:
        _check_safe_payload(optics, "optics.")
    clear_min_fraction, overcast_max_fraction = _parse_weather_thresholds(weather_thresholds)
    thresholds_provenance = _serialize_weather_thresholds(clear_min_fraction, overcast_max_fraction)

    # Infer candidate sites and fallback session window.
    if scenarios is not None:
        candidate_sites = tuple(str(s) for s in scenarios.get("candidate_sites", ()))
        if not candidate_sites:
            raise EventSuccessError("invalid_sites", "scenarios.candidate_sites must be non-empty.")
        vt = scenarios.get("weather_provenance", {}).get("valid_times_utc", ())
        fallback_win = (
            (_parse_utc(vt[0], "valid_times_utc[0]"), _parse_utc(vt[-1], "valid_times_utc[-1]") + _HOUR)
            if vt
            else None
        )
        worlds, access_by_site, weather_meta = _extract_worlds_from_scenarios(
            scenarios,
            candidate_sites,
            member_ids,
            clear_min_fraction=clear_min_fraction,
            overcast_max_fraction=overcast_max_fraction,
        )
        cutoff_str = decision_cutoff_utc or str(scenarios["decision_cutoff_utc"])
        as_of_str = as_of_utc or str(scenarios.get("as_of_utc") or cutoff_str)
        weather_kind = str(scenarios.get("evidence_kind", "unknown"))
    else:
        assert openings is not None
        site_set: list[str] = []
        for raw in openings:
            for s in (raw.get("sites", {}) if isinstance(raw, Mapping) else {}):
                if s not in site_set:
                    site_set.append(str(s))
        if not site_set:
            raise EventSuccessError("invalid_sites", "openings must declare at least one site.")
        candidate_sites = tuple(site_set)
        fallback_win = None
        worlds, access_by_site, weather_meta = _extract_worlds_from_openings(openings, candidate_sites)
        cutoff_str = decision_cutoff_utc or str(session.get("window_start_utc") or "")
        if not cutoff_str:
            raise EventSuccessError("missing_field", "decision_cutoff_utc is required when using openings.")
        as_of_str = as_of_utc or cutoff_str
        weather_kind = str(weather_meta.get("evidence_kind", "simulation"))

    cutoff_dt = _parse_utc(cutoff_str, "decision_cutoff_utc")
    as_of_dt = _parse_utc(as_of_str, "as_of_utc")
    session_info = _parse_session_config(session, fallback_win)
    event_window: Window = session_info["window"]

    # Normalize event visibility per site with strict M6.2 safety invariants.
    site_events = {
        site_id: _normalize_site_event_visibility(event_visibility, site_id, cutoff_dt, as_of_dt)
        for site_id in candidate_sites
    }
    event_kind = (
        str(event_visibility.get("evidence_kind", "unknown"))
        if isinstance(event_visibility, Mapping)
        else "unknown"
    )

    # ADR 0002 separation: disallow simulation weather on non-simulation live plans.
    sim_disallowed = (
        plan_mode == "live_plan"
        and event_kind in ("provider", "retained")
        and weather_kind == "simulation"
    )

    # Evaluate every (world, site, mode) triple preserving member identity.
    world_results: list[dict[str, Any]] = []
    mode_mass: dict[str, dict[str, dict[str, Fraction]]] = {
        site_id: {
            mode: {"pass": Fraction(0), "fail": Fraction(0), "unknown": Fraction(0)}
            for mode in mode_tuple
        }
        for site_id in candidate_sites
    }
    mode_counts: dict[str, dict[str, Counter[str]]] = {
        site_id: {mode: Counter() for mode in mode_tuple}
        for site_id in candidate_sites
    }
    gaps: list[dict[str, str]] = []
    if sim_disallowed:
        gaps.append({
            "stage": "evidence_separation",
            "code": "simulation_disallowed_for_non_simulation_plan",
            "message": "Simulation weather cannot satisfy a provider/retained live plan (ADR 0002).",
        })
    for site_id, sev in site_events.items():
        if sev["status"] in ("unavailable", "expired", "excluded"):
            gaps.append({
                "stage": "event_visibility",
                "code": str(sev["reason"] or sev["status"]),
                "message": f"{site_id}: event visibility is {sev['status']} ({sev['reason']}).",
            })

    for w in worlds:
        w_sites_out: dict[str, Any] = {}
        for site_id in candidate_sites:
            w_site = w["sites"][site_id]
            sev = site_events[site_id]
            if sim_disallowed:
                clear = clearance(
                    event_window,
                    ((Segment(event_window, Margin(-1, 1), Margin(-1, 1)),),),
                    contacts=session_info["contacts_utc"],
                )
                w_reason = "simulation_disallowed_for_non_simulation_plan"
            else:
                clear, w_reason = _build_clearance_for_world(
                    event_window,
                    sev,
                    weather_certain=w_site["certain"],
                    weather_possible=w_site["possible"],
                    weather_unavailable_reason=w_site.get("weather_reason"),
                    contacts_utc=session_info["contacts_utc"],
                )

            # Resolve per-site optics if nested under `sites`, else use shared optics mapping.
            site_optics: Mapping[str, Any] | None = None
            if optics is not None:
                by_site = optics.get("sites")
                if isinstance(by_site, Mapping) and site_id in by_site:
                    site_optics = by_site[site_id]
                elif isinstance(by_site, Mapping):
                    site_optics = None
                else:
                    site_optics = optics

            modes_out: dict[str, Any] = {}
            for mode in mode_tuple:
                res = _evaluate_single_mode(mode, clear, session_info, sev, site_optics, w_reason)
                if res["status"] == "unknown":
                    res["unknown_token"] = f"unk:{w['member_label']}:{site_id}:{mode}"
                else:
                    res["unknown_token"] = None
                modes_out[mode] = res
                mode_mass[site_id][mode][res["status"]] += w["weight"]
                mode_counts[site_id][mode][res["status"]] += 1

            w_sites_out[site_id] = {
                "access_status": access_by_site[site_id],
                "darkness_cannot_prove_access": True,
                "directional_status": w_site.get("directional_status", "available"),
                "event_status": sev["status"],
                "modes": modes_out,
            }
        world_results.append({
            "world_id": w["world_id"],
            "member_id": w["member_id"],
            "member_label": w["member_label"],
            "weight": _fraction_record(w["weight"]),
            "sites": w_sites_out,
        })

    # Per-site, per-mode un-renormalized summaries (fixed denominator, mass sums to 1/1).
    sites_summary: dict[str, Any] = {}
    for site_id in candidate_sites:
        sev = site_events[site_id]
        m_summaries: dict[str, Any] = {}
        for mode in mode_tuple:
            p_mass = mode_mass[site_id][mode]["pass"]
            f_mass = mode_mass[site_id][mode]["fail"]
            u_mass = mode_mass[site_id][mode]["unknown"]
            tot_mass = p_mass + f_mass + u_mass
            if tot_mass != Fraction(1):
                raise EventSuccessError("mass_conservation_failed", f"Mass for ({site_id}, {mode}) summed to {tot_mass}, expected 1.")
            c = mode_counts[site_id][mode]
            m_summaries[mode] = {
                "mode": mode,
                "counts": {
                    "pass": c["pass"],
                    "fail": c["fail"],
                    "unknown": c["unknown"],
                    "total": c["pass"] + c["fail"] + c["unknown"],
                },
                "mass": {
                    "pass": _fraction_record(p_mass),
                    "fail": _fraction_record(f_mass),
                    "unknown": _fraction_record(u_mass),
                    "total": _fraction_record(tot_mass),
                },
                "score_bounds": _bound_record(p_mass, p_mass + u_mass),
                "renormalization_applied": False,
                "member_identity_preserved": True,
                "status": (
                    "pass" if p_mass == 1
                    else ("fail" if f_mass == 1 else ("unknown" if u_mass == 1 else "mixed"))
                ),
            }
        sites_summary[site_id] = {
            "site_id": site_id,
            "access_status": access_by_site[site_id],
            "darkness_cannot_prove_access": True,
            "event_visibility": _serialize_site_event(sev),
            "modes": m_summaries,
        }

    # Overall evaluation status.
    ev_statuses = {sev["status"] for sev in site_events.values()}
    if "expired" in ev_statuses and all(s == "expired" for s in ev_statuses):
        overall_status = "expired"
    elif sim_disallowed or weather_meta.get("status") == "unavailable" or all(s in ("unavailable", "excluded") for s in ev_statuses):
        overall_status = "unavailable"
    elif any(
        mode_mass[s][m]["unknown"] > 0
        for s in candidate_sites for m in mode_tuple
    ):
        overall_status = "partial"
    else:
        overall_status = "ready"

    evidence_kinds = sorted({k for k in (event_kind, weather_kind) if k})
    has_simulation = "simulation" in evidence_kinds
    overall_kind = "simulation" if has_simulation else (event_kind if event_kind != "unknown" else weather_kind)

    digest = _sha256_hex(canonical_json({
        "schema_version": EVENT_SUCCESS_SCHEMA_VERSION,
        "cutoff_utc": _format_utc(cutoff_dt),
        "event_id": event_visibility.get("event_id") if isinstance(event_visibility, Mapping) else None,
        "event_class": event_visibility.get("event_class") if isinstance(event_visibility, Mapping) else None,
        "sites": list(candidate_sites),
        "modes": list(mode_tuple),
        "world_count": len(worlds),
        "window_start_utc": _format_utc(event_window.start),
        "window_end_utc": _format_utc(event_window.end),
        "clear_min_fraction": thresholds_provenance["clear_min_fraction"]["exact"],
        "overcast_max_fraction": thresholds_provenance["overcast_max_fraction"]["exact"],
    }))

    return {
        "schema_version": EVENT_SUCCESS_SCHEMA_VERSION,
        "evaluation_id": f"v4ev-{digest[:24]}",
        "status": overall_status,
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": _format_utc(cutoff_dt),
        "decision_cutoff_local": to_st_johns_display(_format_utc(cutoff_dt)),
        "as_of_utc": _format_utc(as_of_dt),
        "as_of_local": to_st_johns_display(_format_utc(as_of_dt)),
        "session": {
            "window_start_utc": _format_utc(event_window.start),
            "window_end_utc": _format_utc(event_window.end),
            "window_start_local": to_st_johns_display(_format_utc(event_window.start)),
            "window_end_local": to_st_johns_display(_format_utc(event_window.end)),
            "crosses_local_midnight": _crosses_local_midnight(_format_utc(event_window.start), _format_utc(event_window.end)),
            "setup_seconds": session_info["setup_seconds"],
            "pack_up_seconds": session_info["pack_up_seconds"],
            "recording_duration_seconds": session_info["recording_duration_seconds"],
            "exposure_duration_seconds": session_info["exposure_duration_seconds"],
            "visual_duration_seconds": session_info["visual_duration_seconds"],
            "telescope_duration_seconds": session_info["telescope_duration_seconds"],
            "scheduled_start_utc": _format_utc(session_info["scheduled_start_utc"]) if session_info["scheduled_start_utc"] else None,
        },
        "weather_source": weather_meta,
        "weather_thresholds": thresholds_provenance,
        "candidate_sites": list(candidate_sites),
        "modes": list(mode_tuple),
        "sites": sites_summary,
        "worlds": world_results,
        "gaps": gaps,
        "evidence_kind": overall_kind,
        "evidence_separation": {
            "event_evidence_kind": event_kind,
            "weather_evidence_kind": weather_kind,
            "evidence_kinds_present": evidence_kinds,
            "contains_provider": "provider" in evidence_kinds,
            "contains_retained": "retained" in evidence_kinds,
            "contains_simulation": has_simulation,
            "contains_unknown": "unknown" in evidence_kinds,
        },
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "demo_fallback_used": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "private_coordinates_redacted": True,
        "handoff_target": "M6.5.4/#845",
    }


def evaluate_detection_episode(
    spec: EventSpec,
    goal: Planet | Solar | Lunar | Aurora | DetectionObject | Occultation | Satellite,
    episode: Episode,
    equipment: Visual | Telescope | Camera,
    clear: Clearance,
    *,
    now: datetime,
    evidence_kind: str = "simulation",
) -> dict[str, Any]:
    """Run exact `v4_detection.detect` and wrap the result in an ADR 0002 envelope."""
    if evidence_kind not in EVIDENCE_KINDS:
        raise EventSuccessError("invalid_enum", f"Unsupported evidence_kind '{evidence_kind}'.")
    res: Detection = detect(spec, goal, episode, equipment, clear, now=now)
    return {
        "schema_version": EVENT_SUCCESS_SCHEMA_VERSION,
        "mode": res.mode,
        "site_id": res.episode.site_id,
        "scenario_id": res.episode.scenario_id,
        "target": res.episode.target,
        "component": res.episode.component,
        "outcome": res.outcome.value,
        "reason": res.reason,
        "snr": [res.snr.lower, res.snr.upper] if res.snr is not None else None,
        "evidence_kind": evidence_kind,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


def build_mode_world_table(
    evaluation: Mapping[str, Any],
    *,
    mode: str,
    policy_prefix: str = "site:",
) -> JointWorlds:
    """Bridge one observing mode's per-world outcomes into `v4_worlds.join_worlds` for M6.5.4 (#845).

    Unknown outcomes remain shared `Unknown` tokens over domain `(0, 1)` rather
    than collapsing to failure or dropping worlds.
    """
    if mode not in evaluation.get("modes", ()):
        raise EventSuccessError("invalid_modes", f"Mode '{mode}' is not present in evaluation.")
    snapshot = str(evaluation["evaluation_id"])
    sites = tuple(evaluation["candidate_sites"])
    policies = tuple(f"{policy_prefix}{s}" for s in sites)

    worlds_in = evaluation["worlds"]
    member_weights: dict[str, Fraction] = {}
    worlds: list[World] = []
    outcomes: list[PolicyOutcome] = []
    domains: dict[str, tuple[Fraction, ...]] = {}

    for w in worlds_in:
        m_label = str(w["member_label"])
        wt = Fraction(w["weight"]["exact"])
        member_weights[m_label] = member_weights.get(m_label, Fraction(0)) + wt
        key = WorldKey(snapshot=snapshot, site="paired", member=m_label, latent_draw=str(w["world_id"]), signal=mode)
        worlds.append(World(key, wt))
        for site_id, policy_id in zip(sites, policies, strict=True):
            m_res = w["sites"][site_id]["modes"][mode]
            if m_res["status"] == "unknown":
                tok = str(m_res["unknown_token"])
                domains[tok] = (Fraction(0), Fraction(1))
                quality: Fraction | Unknown = Unknown(tok)
            else:
                quality = Fraction(1) if m_res["status"] == "pass" else Fraction(0)
            outcomes.append(PolicyOutcome(key, policy_id, quality))

    return join_worlds(snapshot, policies, worlds, outcomes, member_weights, domains)


def compare_with_m5_replay(
    evaluation: Mapping[str, Any],
    *,
    scenarios: Mapping[str, Any] | None = None,
    baseline: Mapping[str, Any] = M5_REPLAY_BASELINE_751,
) -> dict[str, Any]:
    """Summarize behavioral deltas between M6.5.3 evaluation and pinned M5 `#751` replay."""
    cov = scenarios.get("coverage", {}) if scenarios is not None else {}
    frames = cov.get("frames", {})
    parity_with_751 = bool(
        scenarios is not None
        and frames.get("eligible") == baseline["eligible_frames"]
        and frames.get("impossible") == baseline["incompatible_frames"]
        and cov.get("paired_complete_members") == baseline["paired_complete_members"]
        and cov.get("paired_missing_members") == baseline["paired_missing_members"]
    )
    return {
        "schema_version": EVENT_SUCCESS_SCHEMA_VERSION,
        "baseline_issue": baseline["issue"],
        "scenario_parity_with_751": parity_with_751 if scenarios is not None else None,
        "modes_evaluated": list(evaluation.get("modes", ())),
        "m5_behavior": "Single clear-sky fraction summary without event-class gating or separate recording vs. scheduled exposure.",
        "m6_behavior": (
            "Evaluates event-specific visibility intervals across all M6.2 event classes, "
            "distinguishes continuous_recording vs. scheduled_exposure vs. visual vs. telescope, "
            "preserves timing and optical uncertainty as explicit Unknown(0, 1) tokens, "
            "and enforces ADR 0001 cutoff exclusion and ADR 0002 no-fallback invariants."
        ),
        "renormalization_applied": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


def resolve_event_success_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and evaluate a JSON envelope from `POST /avalon/v4/event-success`."""
    if not isinstance(payload, Mapping):
        raise EventSuccessError("invalid_type", "Request body must be a JSON object.")
    _check_safe_payload(payload, "")
    extra = sorted(set(payload.keys()) - _ENVELOPE_ALLOWED_KEYS)
    if extra:
        raise EventSuccessError("unexpected_field", f"Unexpected field(s): {', '.join(extra)}.")
    if "session" not in payload:
        raise EventSuccessError("missing_field", "'session' is required.")
    return evaluate_event_success(
        scenarios=payload.get("scenarios"),
        openings=payload.get("openings"),
        event_visibility=payload.get("event_visibility"),
        session=payload["session"],
        modes=tuple(payload.get("modes", OBSERVING_MODES)),
        optics=payload.get("optics"),
        weather_thresholds=payload.get("weather_thresholds"),
        decision_cutoff_utc=payload.get("decision_cutoff_utc"),
        as_of_utc=payload.get("as_of_utc") or payload.get("now_utc"),
        plan_mode=str(payload.get("plan_mode", "live_plan")),
        member_ids=payload.get("member_ids"),
    )
