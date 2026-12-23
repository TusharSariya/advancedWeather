"""Matched directional weather scenario constructor for Avalon V4 (M6.5.2 / #842).

Joins low, middle, high, and total cloud cover by `(utc_instant, site_id, member_id)`
from native 64-member WeatherNext 3 trajectories (`wn3_refresh.py`) and live V4
request envelopes (`v4_live_adapter.py`) to per-site directional viewing paths
(`site_viewing_direction.py`), while carrying:

- Exact 8-mask overlap feasible envelopes (`v4_overlap.py`) — never substituting
  ensemble means or discarding incompatible frames.
- Paired regional path hypotheses and sub-hourly timing uncertainty (`v4_paths.py`)
  coherently across all candidate sites in each matched world.
- Incompatible and missing probability mass (`missing_mass`) conserved strictly
  at total mass `1` (`64/64`) without renormalization, so dropping or corrupting
  any frame (including hard cloudy worlds) can NEVER increase a site's guaranteed
  lower-bound score.
- Directional obstructions (`terrain_ridge`, `building_obstacle`, `below_horizon`,
  `below_min_clearance`) and unknown terrain gaps (`unknown_intervals`) from #840,
  keeping `access_status` strictly separate from sky clearance or darkness.

Follows ADR 0001 (UTC joins, `America/St_Johns` display, explicit release/receipt/
valid times, decision-cutoff freeze, expiry rejection) and ADR 0002 (explicit
`evidence_kind`, zero silent fixture fallback, no uncalibrated trip-success
probability claims, privacy-safe metadata without private coordinates).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from fractions import Fraction
import hashlib
from pathlib import Path
from typing import Any

from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    _format_utc,
    canonical_json,
    parse_rfc3339_instant,
    to_st_johns_display,
)
from .site_viewing_direction import SCHEMA_VERSION as VIEWING_DIRECTION_SCHEMA_VERSION
from .v4_cloud_inputs import CLOUD_FIELDS
from .v4_live_adapter import (
    LIVE_REQUEST_SCHEMA_VERSION,
    _FORBIDDEN_KEYS,
    _FORBIDDEN_PROBABILITY_KEYS,
    _RAW_COORD_PAIR_RE,
)
from .v4_overlap import (
    Number,
    _number,
    _numbers,
    column_score_bounds,
    overlap_candidates,
    reconciled_overlap_candidates,
    union_residual,
)
from .v4_paths import CloudFrame, Footprint, PathModel, PinnedMember, build_paths
from .v4_worlds import JointWorlds, PolicyOutcome, Unknown, World, WorldKey, join_worlds
from .wn3_refresh import (
    MEMBER_COUNT,
    MEMBER_LABELS,
    MEMBERS,
    WN3_REFRESH_SCHEMA_VERSION,
    CandidateSite,
    read_retained_wn3_slice,
)


SCENARIOS_SCHEMA_VERSION = "avalon-v4-live-scenarios/v1"
PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"
SILENT_FALLBACK_PERMITTED = False
HOUR = timedelta(hours=1)
MASK_LABELS: tuple[str, ...] = (
    "clear",          # 0 (000)
    "low",            # 1 (001)
    "middle",         # 2 (010)
    "low+middle",     # 3 (011)
    "high",           # 4 (100)
    "low+high",       # 5 (101)
    "middle+high",    # 6 (110)
    "low+mid+high",   # 7 (111)
)
# Clear-sky-only default weights: never invent uncalibrated cloud transmittance values.
DEFAULT_CLEAR_MASK_SCORES: tuple[Fraction, ...] = (
    Fraction(1), Fraction(0), Fraction(0), Fraction(0),
    Fraction(0), Fraction(0), Fraction(0), Fraction(0),
)
# Matches the canonical PathModel presets used in Avalon's /avalon/trip-v4 handler.
DEFAULT_PATH_MODELS: dict[str, PathModel] = {
    "stationary": PathModel("stationary"),
    "advected": PathModel("advected", 1, (Fraction(1, 100), 0)),
    "advected-wide": PathModel("advected", 12, (Fraction(1, 100), 0)),
    "strips": PathModel("strips", 1, (Fraction(1, 100), 0)),
}
# Pinned M5 replay baseline (#751) for St. John's + Whitbourne, leads 17-18, 64 members.
M5_REPLAY_BASELINE_751: dict[str, Any] = {
    "issue": 751,
    "parent_issue": 739,
    "anchors": ("st-johns", "whitbourne"),
    "leads": (17, 18),
    "member_count": 64,
    "cloud_fields": CLOUD_FIELDS,
    "native_values": 1024,
    "total_frames": 256,
    "eligible_frames": 222,
    "incompatible_frames": 34,
    "eligible_by_site": {"st-johns": 116, "whitbourne": 106},
    "paired_complete_members": 36,
    "paired_missing_members": 28,
    "paired_input_mass": "36/64",
    "paired_missing_mass": "28/64",
}
CLOUD_RECONCILIATION_POLICIES = frozenset({"exact", "envelope"})
DEFAULT_CLOUD_RECONCILIATION = "envelope"
DEFAULT_MAX_UNION_RESIDUAL = Fraction(1, 10)
_DEFAULT_MAX_VERBOSE_FRAMES = 2048
_ENVELOPE_ALLOWED_KEYS = frozenset({
    "live_request",
    "wn3_result",
    "viewing_direction",
    "assume_cell_union",
    "cloud_reconciliation",
    "max_union_residual",
    "seed",
    "replicates",
    "timing_offsets_seconds",
    "subhourly_window_seconds",
    "mask_scores",
    "overlap_probe_scores",
    "now_utc",
})


class LiveScenarioError(ValueError):
    """Structured validation or anti-fallback error in scenario construction."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _check_safe_payload(obj: Any, path: str = "") -> None:
    """Reject private coordinate keys, bare coordinate pairs, and uncalibrated claims."""
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            if type(key) is not str:
                raise LiveScenarioError("invalid_type", f"Non-string key at '{path}'.")
            lowered = key.lower()
            if lowered in _FORBIDDEN_KEYS:
                raise LiveScenarioError(
                    "private_coordinates_forbidden",
                    f"Private coordinate field '{path}{key}' is forbidden in V4 live scenarios.",
                )
            if lowered in _FORBIDDEN_PROBABILITY_KEYS:
                raise LiveScenarioError(
                    "uncalibrated_probability_forbidden",
                    f"Uncalibrated probability claim field '{path}{key}' is forbidden (ADR 0002).",
                )
            _check_safe_payload(value, f"{path}{key}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _check_safe_payload(item, f"{path}[{idx}].")
    elif type(obj) is str and _RAW_COORD_PAIR_RE.search(obj):
        raise LiveScenarioError(
            "private_coordinates_forbidden",
            f"Raw coordinate pair is forbidden at '{path}'.",
        )


def _parse_utc(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except ValueError as exc:
        raise LiveScenarioError("invalid_timestamp", f"{label}: {exc}") from exc


def _parse_optional_utc(value: Any, label: str) -> datetime | None:
    if value is None:
        return None
    return _parse_utc(value, label)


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


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _validate_live_request(live_request: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(live_request, Mapping):
        raise LiveScenarioError("invalid_type", "live_request must be a mapping.")
    _check_safe_payload(live_request, "live_request.")
    if live_request.get("schema_version") != LIVE_REQUEST_SCHEMA_VERSION:
        raise LiveScenarioError(
            "unsupported_schema_version",
            f"Expected live_request schema_version '{LIVE_REQUEST_SCHEMA_VERSION}'.",
        )
    if live_request.get("silent_fallback_permitted") is not False:
        raise LiveScenarioError(
            "silent_fallback_forbidden",
            "live_request must declare silent_fallback_permitted=False.",
        )
    if live_request.get("probability_claim_status") != PROBABILITY_CLAIM_STATUS:
        raise LiveScenarioError(
            "uncalibrated_probability_forbidden",
            f"live_request must declare probability_claim_status='{PROBABILITY_CLAIM_STATUS}'.",
        )
    plan = live_request.get("plan")
    if not isinstance(plan, Mapping):
        raise LiveScenarioError("missing_field", "live_request.plan is required.")
    candidate_sites = plan.get("candidate_site_ids")
    if (
        not isinstance(candidate_sites, (list, tuple))
        or not candidate_sites
        or any(type(s) is not str or not s.strip() for s in candidate_sites)
        or len(set(candidate_sites)) != len(candidate_sites)
    ):
        raise LiveScenarioError("invalid_sites", "live_request.plan.candidate_site_ids must be unique nonempty strings.")
    cutoff_block = plan.get("decision_cutoff")
    if not isinstance(cutoff_block, Mapping) or "cutoff_utc" not in cutoff_block:
        raise LiveScenarioError("missing_field", "live_request.plan.decision_cutoff.cutoff_utc is required.")
    cutoff_dt = _parse_utc(cutoff_block["cutoff_utc"], "live_request.plan.decision_cutoff.cutoff_utc")
    as_of_dt = _parse_optional_utc(cutoff_block.get("as_of_utc"), "live_request.plan.decision_cutoff.as_of_utc") or cutoff_dt
    return {
        "raw": live_request,
        "mode": str(live_request.get("mode", "live_plan")),
        "status": str(live_request.get("status", "unavailable")),
        "request_id": str(live_request.get("request_id", "")),
        "trace_id": str(live_request.get("trace_id", "")),
        "plan_id": str(plan.get("plan_id", "")),
        "plan_revision": str(plan.get("revision", "")),
        "candidate_sites": tuple(candidate_sites),
        "cutoff_dt": cutoff_dt,
        "cutoff_utc": _format_utc(cutoff_dt),
        "as_of_dt": as_of_dt,
        "as_of_utc": _format_utc(as_of_dt),
        "event_kind": str(live_request.get("evidence_separation", {}).get("event_evidence_kind", "unknown")),
        "path_models": tuple(
            live_request.get("v4_settings", {}).get("assumptions", {}).get(
                "pathModels", list(DEFAULT_PATH_MODELS.keys())
            )
        ),
        "gaps": list(live_request.get("gaps", ())),
    }


def _validate_mask_scores(scores: Sequence[Number] | None, label: str) -> tuple[Fraction, ...]:
    if scores is None:
        return DEFAULT_CLEAR_MASK_SCORES
    parsed = _numbers(scores, 8)
    if any(not 0 <= value <= 1 for value in parsed):
        raise LiveScenarioError("invalid_mask_scores", f"{label} must contain 8 finite values in [0, 1].")
    return parsed


def _validate_cloud_reconciliation(
    cloud_reconciliation: str,
    max_union_residual: Number,
) -> tuple[str, Fraction]:
    if type(cloud_reconciliation) is not str or cloud_reconciliation not in CLOUD_RECONCILIATION_POLICIES:
        raise LiveScenarioError(
            "invalid_cloud_reconciliation",
            f"cloud_reconciliation must be one of {sorted(CLOUD_RECONCILIATION_POLICIES)}.",
        )
    try:
        limit = _number(max_union_residual)
    except ValueError as exc:
        raise LiveScenarioError(
            "invalid_max_union_residual",
            "max_union_residual must be a finite number in [0, 1].",
        ) from exc
    if not Fraction(0) <= limit <= Fraction(1):
        raise LiveScenarioError(
            "invalid_max_union_residual",
            "max_union_residual must lie within [0, 1].",
        )
    return cloud_reconciliation, limit


def _resolve_path_models(
    requested_names: Sequence[str],
    custom_models: Mapping[str, PathModel] | None,
) -> dict[str, PathModel]:
    if custom_models is not None:
        if not isinstance(custom_models, Mapping) or not custom_models:
            raise LiveScenarioError("invalid_path_models", "path_models must be a non-empty mapping.")
        for name, model in custom_models.items():
            if type(name) is not str or not name.strip() or not isinstance(model, PathModel):
                raise LiveScenarioError("invalid_path_models", "path_models entries must map names to PathModel.")
        return dict(custom_models)
    resolved: dict[str, PathModel] = {}
    for name in requested_names:
        if name not in DEFAULT_PATH_MODELS:
            raise LiveScenarioError("invalid_path_models", f"Unsupported path model '{name}'.")
        resolved[name] = DEFAULT_PATH_MODELS[name]
    if not resolved:
        raise LiveScenarioError("invalid_path_models", "At least one path model is required.")
    return resolved


def _nominal_site_footprints(
    sites: tuple[str, ...],
    supplied: Mapping[str, tuple[Number, Number, Number, Number]] | None,
) -> dict[str, tuple[Fraction, Fraction, Fraction, Fraction]]:
    """Build disjoint synthetic local km footprints (zero private lat/lon)."""
    footprints: dict[str, tuple[Fraction, Fraction, Fraction, Fraction]] = {}
    if supplied is not None:
        for site_id in sites:
            if site_id not in supplied:
                raise LiveScenarioError("invalid_footprint", f"Missing nominal footprint for site '{site_id}'.")
            bounds = _numbers(supplied[site_id], 4)
            west, south, east, north = bounds
            if west >= east or south >= north:
                raise LiveScenarioError("invalid_footprint", f"Non-positive footprint bounds for '{site_id}'.")
            for other_id, existing in footprints.items():
                ew, es, ee, en = existing
                if max(west, ew) < min(east, ee) and max(south, es) < min(north, en):
                    raise LiveScenarioError(
                        "invalid_footprint",
                        f"Nominal footprints for '{site_id}' and '{other_id}' overlap.",
                    )
            footprints[site_id] = bounds
        return footprints
    for idx, site_id in enumerate(sites):
        west = Fraction(idx * 20)
        footprints[site_id] = (west, Fraction(0), west + Fraction(10), Fraction(10))
    return footprints


def _evaluate_cloud_frame(
    *,
    member_id: int,
    site_id: str,
    valid_utc: str,
    raw_values: Mapping[str, Any],
    raw_reasons: Mapping[str, str | None],
    units_ok: bool,
    assume_cell_union: bool,
    cloud_reconciliation: str = DEFAULT_CLOUD_RECONCILIATION,
    max_union_residual: Fraction = DEFAULT_MAX_UNION_RESIDUAL,
    parent_unavailable_reason: str | None,
    mask_scores: tuple[Fraction, ...],
    overlap_probe_scores: tuple[Fraction, ...] | None,
) -> tuple[CloudFrame, dict[str, Any]]:
    """Validate union compatibility and compute 8-mask overlap bounds for one frame."""
    field_values: list[float | None] = []
    field_fractions: list[Fraction | None] = []
    field_gaps: list[str | None] = []

    if parent_unavailable_reason is not None:
        for _ in CLOUD_FIELDS:
            field_values.append(None)
            field_fractions.append(None)
            field_gaps.append(parent_unavailable_reason)
        return (
            CloudFrame(valid_utc, (None, None, None, None), False),
            {
                "member_id": member_id,
                "member_label": MEMBER_LABELS[member_id],
                "site_id": site_id,
                "valid_utc": valid_utc,
                "valid_local": to_st_johns_display(valid_utc),
                "weather_status": "missing",
                "reason": parent_unavailable_reason,
                "field_gaps": dict(zip(CLOUD_FIELDS, field_gaps, strict=True)),
                "overlap": None,
                "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                "clear_fraction_exact": None,
                "reconciliation_mode": None,
                "reconciliation_residual": None,
                "reconciliation_residual_exact": None,
                "reconciliation_violation_kind": None,
            },
        )

    invalid_value = False
    for field in CLOUD_FIELDS:
        val = raw_values.get(field)
        reason = raw_reasons.get(field)
        if not units_ok:
            field_values.append(None)
            field_fractions.append(None)
            field_gaps.append("incompatible_unit")
            continue
        if val is None:
            field_values.append(None)
            field_fractions.append(None)
            field_gaps.append(reason or "member_missing")
            continue
        try:
            frac = _number(val)
        except ValueError:
            field_values.append(None)
            field_fractions.append(None)
            field_gaps.append("invalid_cloud_fraction")
            invalid_value = True
            continue
        if not Fraction(0) <= frac <= Fraction(1):
            field_values.append(None)
            field_fractions.append(None)
            field_gaps.append("invalid_cloud_fraction")
            invalid_value = True
            continue
        field_values.append(float(val))
        field_fractions.append(frac)
        field_gaps.append(None)

    if not units_ok:
        return (
            CloudFrame(valid_utc, (None, None, None, None), False),
            {
                "member_id": member_id,
                "member_label": MEMBER_LABELS[member_id],
                "site_id": site_id,
                "valid_utc": valid_utc,
                "valid_local": to_st_johns_display(valid_utc),
                "weather_status": "missing",
                "reason": "incompatible_unit",
                "field_gaps": dict(zip(CLOUD_FIELDS, field_gaps, strict=True)),
                "overlap": None,
                "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                "clear_fraction_exact": None,
                "reconciliation_mode": None,
                "reconciliation_residual": None,
                "reconciliation_residual_exact": None,
                "reconciliation_violation_kind": None,
            },
        )

    if invalid_value:
        return (
            CloudFrame(valid_utc, (None, None, None, None), False),
            {
                "member_id": member_id,
                "member_label": MEMBER_LABELS[member_id],
                "site_id": site_id,
                "valid_utc": valid_utc,
                "valid_local": to_st_johns_display(valid_utc),
                "weather_status": "impossible",
                "reason": "invalid_cloud_fraction",
                "field_gaps": dict(zip(CLOUD_FIELDS, field_gaps, strict=True)),
                "overlap": None,
                "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                "clear_fraction_exact": None,
                "reconciliation_mode": None,
                "reconciliation_residual": None,
                "reconciliation_residual_exact": None,
                "reconciliation_violation_kind": None,
            },
        )

    if any(frac is None for frac in field_fractions):
        first_gap = next(g for g in field_gaps if g is not None)
        return (
            CloudFrame(valid_utc, tuple(field_values), False),
            {
                "member_id": member_id,
                "member_label": MEMBER_LABELS[member_id],
                "site_id": site_id,
                "valid_utc": valid_utc,
                "valid_local": to_st_johns_display(valid_utc),
                "weather_status": "missing",
                "reason": first_gap,
                "field_gaps": dict(zip(CLOUD_FIELDS, field_gaps, strict=True)),
                "overlap": None,
                "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                "clear_fraction_exact": None,
                "reconciliation_mode": None,
                "reconciliation_residual": None,
                "reconciliation_residual_exact": None,
                "reconciliation_violation_kind": None,
            },
        )

    low, mid, high, total = (f for f in field_fractions if f is not None)
    residual, violation_kind = union_residual((low, mid, high), total)
    residual_exact = f"{residual.numerator}/{residual.denominator}"

    if cloud_reconciliation == "exact":
        if residual > 0:
            return (
                CloudFrame(valid_utc, tuple(field_values), False),
                {
                    "member_id": member_id,
                    "member_label": MEMBER_LABELS[member_id],
                    "site_id": site_id,
                    "valid_utc": valid_utc,
                    "valid_local": to_st_johns_display(valid_utc),
                    "weather_status": "impossible",
                    "reason": "exact_union_incompatible",
                    "field_gaps": dict(zip(CLOUD_FIELDS, field_gaps, strict=True)),
                    "overlap": None,
                    "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                    "clear_fraction_exact": None,
                    "reconciliation_mode": "exact",
                    "reconciliation_residual": float(residual),
                    "reconciliation_residual_exact": residual_exact,
                    "reconciliation_violation_kind": violation_kind,
                },
            )
    else:
        if residual > max_union_residual:
            return (
                CloudFrame(valid_utc, tuple(field_values), False),
                {
                    "member_id": member_id,
                    "member_label": MEMBER_LABELS[member_id],
                    "site_id": site_id,
                    "valid_utc": valid_utc,
                    "valid_local": to_st_johns_display(valid_utc),
                    "weather_status": "impossible",
                    "reason": "exact_union_incompatible",
                    "field_gaps": dict(zip(CLOUD_FIELDS, field_gaps, strict=True)),
                    "overlap": None,
                    "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                    "clear_fraction_exact": None,
                    "reconciliation_mode": "envelope",
                    "reconciliation_residual": float(residual),
                    "reconciliation_residual_exact": residual_exact,
                    "reconciliation_violation_kind": violation_kind,
                },
            )

    if not assume_cell_union:
        return (
            CloudFrame(valid_utc, tuple(field_values), False),
            {
                "member_id": member_id,
                "member_label": MEMBER_LABELS[member_id],
                "site_id": site_id,
                "valid_utc": valid_utc,
                "valid_local": to_st_johns_display(valid_utc),
                "weather_status": "unsupported",
                "reason": "common_union_assumption_disabled",
                "field_gaps": dict(zip(CLOUD_FIELDS, field_gaps, strict=True)),
                "overlap": None,
                "weather_bounds": _bound_record(Fraction(0), Fraction(1)),
                "clear_fraction_exact": None,
                "reconciliation_mode": None,
                "reconciliation_residual": float(residual),
                "reconciliation_residual_exact": residual_exact,
                "reconciliation_violation_kind": violation_kind,
            },
        )

    if cloud_reconciliation == "exact":
        candidates = overlap_candidates((low, mid, high), total)
        score_bounds = column_score_bounds((low, mid, high), total, mask_scores)
        score_lo, score_hi = score_bounds.minimum.value, score_bounds.maximum.value
        frame_mode = "exact"
        frame_reconciled = False
        projected_tuple_count = 1
    else:
        reconciled = reconciled_overlap_candidates(
            (low, mid, high), total, max_residual=max_union_residual
        )
        candidates = reconciled.candidates
        scored_values = [
            sum(weight * mass for weight, mass in zip(mask_scores, masses))
            for masses in candidates
        ]
        score_lo, score_hi = min(scored_values), max(scored_values)
        frame_mode = reconciled.mode
        frame_reconciled = reconciled.reconciled
        projected_tuple_count = len(reconciled.projected_tuples)

    mask_envelopes = {
        MASK_LABELS[idx]: _bound_record(
            min(law[idx] for law in candidates),
            max(law[idx] for law in candidates),
        )
        for idx in range(8)
    }
    overlap_info: dict[str, Any] = {
        "vertex_count": len(candidates),
        "mask_envelopes": mask_envelopes,
        "score_bounds": _bound_record(score_lo, score_hi),
        "score_role": "clear_sky_only" if mask_scores == DEFAULT_CLEAR_MASK_SCORES else "caller_supplied_mask_scores",
        "reconciliation_mode": frame_mode,
        "reconciliation_residual": float(residual),
        "reconciliation_residual_exact": residual_exact,
        "reconciliation_violation_kind": violation_kind,
        "reconciled": frame_reconciled,
        "projected_tuple_count": projected_tuple_count,
    }
    if overlap_probe_scores is not None:
        probe_values = [
            sum(weight * mass for weight, mass in zip(overlap_probe_scores, masses))
            for masses in candidates
        ]
        overlap_info["probe_bounds"] = {
            **_bound_record(min(probe_values), max(probe_values)),
            "role": "overlap_sensitivity_probe",
            "calibrated": False,
        }

    return (
        CloudFrame(valid_utc, tuple(field_values), True),
        {
            "member_id": member_id,
            "member_label": MEMBER_LABELS[member_id],
            "site_id": site_id,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "weather_status": "eligible",
            "reason": None,
            "field_gaps": dict(zip(CLOUD_FIELDS, field_gaps, strict=True)),
            "overlap": overlap_info,
            "weather_bounds": _bound_record(score_lo, score_hi),
            "clear_fraction_exact": None if frame_reconciled else f"{(1 - total).numerator}/{(1 - total).denominator}",
            "reconciliation_mode": frame_mode,
            "reconciliation_residual": float(residual),
            "reconciliation_residual_exact": residual_exact,
            "reconciliation_violation_kind": violation_kind,
        },
    )


def _segment_duration_overlap(
    a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime
) -> float:
    lo = max(a_start, b_start)
    hi = min(a_end, b_end)
    if hi <= lo:
        return 0.0
    return (hi - lo).total_seconds()


def _parse_viewing_direction(
    viewing_direction: Mapping[str, Any] | None,
    candidate_sites: tuple[str, ...],
    cutoff_dt: datetime,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Validate and extract per-site directional viewing paths without altering access_status."""
    meta: dict[str, Any] = {
        "provided": viewing_direction is not None,
        "status": "unavailable",
        "evidence_kind": "unknown",
        "has_simulation": False,
        "decision_cutoff_utc": None,
        "event_interval": None,
        "reason": None,
    }
    by_site: dict[str, dict[str, Any]] = {}

    if viewing_direction is None:
        meta["reason"] = "viewing_direction_unavailable"
        for site_id in candidate_sites:
            by_site[site_id] = {
                "site_id": site_id,
                "available": False,
                "reason": "viewing_direction_unavailable",
                "access_status": "unknown",
                "access_disposition": "unknown",
                "access_reasons": ["viewing_direction_unavailable"],
                "darkness_cannot_prove_access": True,
                "overall_status": "unknown",
                "segments": (),
                "unknown_intervals": (),
                "missing_reasons": ["viewing_direction_unavailable"],
                "evidence_kind": "unknown",
                "has_simulation": False,
            }
        return by_site, meta

    if not isinstance(viewing_direction, Mapping):
        raise LiveScenarioError("invalid_type", "viewing_direction must be a mapping or None.")
    _check_safe_payload(viewing_direction, "viewing_direction.")
    if viewing_direction.get("schema_version") != VIEWING_DIRECTION_SCHEMA_VERSION:
        raise LiveScenarioError(
            "unsupported_schema_version",
            f"Expected viewing_direction schema_version '{VIEWING_DIRECTION_SCHEMA_VERSION}'.",
        )
    if viewing_direction.get("silent_fallback_permitted") is not False:
        raise LiveScenarioError(
            "silent_fallback_forbidden",
            "viewing_direction must declare silent_fallback_permitted=False.",
        )

    vd_cutoff = _parse_utc(viewing_direction.get("decision_cutoff_utc"), "viewing_direction.decision_cutoff_utc")
    vd_kind = str(viewing_direction.get("evidence_kind", "unknown"))
    if vd_kind not in EVIDENCE_KINDS:
        raise LiveScenarioError("invalid_enum", f"Unsupported viewing_direction evidence_kind '{vd_kind}'.")
    meta["decision_cutoff_utc"] = _format_utc(vd_cutoff)
    meta["evidence_kind"] = vd_kind
    meta["has_simulation"] = bool(viewing_direction.get("has_simulation", vd_kind == "simulation"))

    raw_interval = viewing_direction.get("event_interval")
    vd_start: datetime | None = None
    vd_end: datetime | None = None
    if isinstance(raw_interval, Mapping) and "start_utc" in raw_interval and "end_utc" in raw_interval:
        vd_start = _parse_utc(raw_interval["start_utc"], "viewing_direction.event_interval.start_utc")
        vd_end = _parse_utc(raw_interval["end_utc"], "viewing_direction.event_interval.end_utc")
        meta["event_interval"] = {
            "start_utc": _format_utc(vd_start),
            "end_utc": _format_utc(vd_end),
        }

    # ADR 0001: refuse late directional viewing information from leaking into an earlier cutoff.
    if vd_cutoff > cutoff_dt:
        meta["status"] = "excluded"
        meta["reason"] = "viewing_cutoff_after_decision_cutoff"
        for site_id in candidate_sites:
            by_site[site_id] = {
                "site_id": site_id,
                "available": False,
                "reason": "viewing_cutoff_after_decision_cutoff",
                "access_status": "unknown",
                "access_disposition": "unknown",
                "access_reasons": ["viewing_cutoff_after_decision_cutoff"],
                "darkness_cannot_prove_access": True,
                "overall_status": "unknown",
                "segments": (),
                "unknown_intervals": (),
                "missing_reasons": ["viewing_cutoff_after_decision_cutoff"],
                "evidence_kind": vd_kind,
                "has_simulation": meta["has_simulation"],
            }
        return by_site, meta

    meta["status"] = "available"
    raw_sites = viewing_direction.get("sites", ())
    indexed = {
        str(row["site_id"]): row
        for row in raw_sites
        if isinstance(row, Mapping) and "site_id" in row
    }
    for site_id in candidate_sites:
        row = indexed.get(site_id)
        if row is None:
            by_site[site_id] = {
                "site_id": site_id,
                "available": False,
                "reason": "site_viewing_direction_missing",
                "access_status": "unknown",
                "access_disposition": "unknown",
                "access_reasons": ["site_viewing_direction_missing"],
                "darkness_cannot_prove_access": True,
                "overall_status": "unknown",
                "segments": (),
                "unknown_intervals": (),
                "missing_reasons": ["site_viewing_direction_missing"],
                "evidence_kind": vd_kind,
                "has_simulation": meta["has_simulation"],
            }
            continue
        parsed_segments = []
        for seg in row.get("segments", ()):
            parsed_segments.append({
                "start_dt": _parse_utc(seg["start_utc"], f"viewing_direction[{site_id}].segment.start_utc"),
                "end_dt": _parse_utc(seg["end_utc"], f"viewing_direction[{site_id}].segment.end_utc"),
                "start_utc": seg["start_utc"],
                "end_utc": seg["end_utc"],
                "status": str(seg.get("status", "unknown")),
                "cause": seg.get("cause"),
                "gaps": tuple(str(g) for g in seg.get("gaps", ())),
                "controlling_source": seg.get("controlling_source"),
            })
        parsed_unknown = []
        for iv in row.get("unknown_intervals", ()):
            parsed_unknown.append({
                "start_dt": _parse_utc(iv["start_utc"], f"viewing_direction[{site_id}].unknown.start_utc"),
                "end_dt": _parse_utc(iv["end_utc"], f"viewing_direction[{site_id}].unknown.end_utc"),
                "gaps": tuple(str(g) for g in iv.get("gaps", ())),
            })
        by_site[site_id] = {
            "site_id": site_id,
            "available": True,
            "reason": None,
            "access_status": str(row.get("access_status", "unknown")),
            "access_disposition": str(row.get("access_disposition", "unknown")),
            "access_reasons": list(row.get("access_reasons", ())),
            "darkness_cannot_prove_access": True,
            "overall_status": str(row.get("overall_status", "unknown")),
            "segments": tuple(parsed_segments),
            "unknown_intervals": tuple(parsed_unknown),
            "missing_reasons": list(row.get("missing_reasons", ())),
            "evidence_kind": str(row.get("evidence_kind", vd_kind)),
            "has_simulation": bool(row.get("has_simulation", False)),
            "event_start_dt": vd_start,
            "event_end_dt": vd_end,
        }
    return by_site, meta


def _directional_slice_for_hour(
    site_vd: Mapping[str, Any],
    valid_dt: datetime,
) -> dict[str, Any]:
    """Intersect a weather valid hour with a site's directional viewing path conservatively."""
    if not site_vd.get("available"):
        reason = site_vd.get("reason") or "viewing_direction_unavailable"
        return {
            "directional_status": "unknown",
            "alignment": "unavailable",
            "obstruction_causes": [],
            "terrain_gaps": [reason],
            "has_terrain_gap": True,
            "clear_fraction": _fraction_record(Fraction(0)),
            "obstructed_fraction": _fraction_record(Fraction(0)),
            "unknown_fraction": _fraction_record(Fraction(1)),
            "lower_factor": Fraction(0),
            "upper_factor": Fraction(1),
        }

    # Align hour bracket with viewing event interval; handle the closing endpoint (e.g., lead 18).
    w_start, w_end = valid_dt, valid_dt + HOUR
    ev_start = site_vd.get("event_start_dt")
    ev_end = site_vd.get("event_end_dt")
    alignment = "hour_bracket"
    if ev_start is not None and ev_end is not None and ev_end > ev_start:
        if w_start >= ev_end and valid_dt == ev_end:
            w_start = max(ev_start, valid_dt - HOUR)
            w_end = ev_end
            alignment = "closing_hour_bracket"
        else:
            clipped_start = max(w_start, ev_start)
            clipped_end = min(w_end, ev_end)
            if clipped_end > clipped_start:
                w_start, w_end = clipped_start, clipped_end

    total_s = (w_end - w_start).total_seconds()
    if total_s <= 0:
        return {
            "directional_status": "unknown",
            "alignment": "outside_viewing_interval",
            "obstruction_causes": [],
            "terrain_gaps": ["outside_viewing_interval"],
            "has_terrain_gap": True,
            "clear_fraction": _fraction_record(Fraction(0)),
            "obstructed_fraction": _fraction_record(Fraction(0)),
            "unknown_fraction": _fraction_record(Fraction(1)),
            "lower_factor": Fraction(0),
            "upper_factor": Fraction(1),
        }

    clear_s = 0.0
    obstructed_s = 0.0
    unknown_s = 0.0
    causes: set[str] = set()
    gaps: set[str] = set()
    for seg in site_vd["segments"]:
        ov = _segment_duration_overlap(w_start, w_end, seg["start_dt"], seg["end_dt"])
        if ov <= 0:
            continue
        status = seg["status"]
        if status == "clear":
            clear_s += ov
        elif status == "obstructed":
            obstructed_s += ov
            if seg["cause"]:
                causes.add(seg["cause"])
        else:
            unknown_s += ov
            gaps.update(seg["gaps"] or ("unknown_directional_coverage",))

    # Any uncovered fraction within [w_start, w_end] is treated as unknown (never assumed clear).
    covered_s = clear_s + obstructed_s + unknown_s
    if covered_s + 1e-6 < total_s:
        unknown_s += max(0.0, total_s - covered_s)
        gaps.add("outside_viewing_interval")

    # Also propagate explicit unknown_intervals even if segments overlapped imperfectly.
    explicit_unk_s = 0.0
    for iv in site_vd["unknown_intervals"]:
        ov = _segment_duration_overlap(w_start, w_end, iv["start_dt"], iv["end_dt"])
        if ov > 0:
            explicit_unk_s += ov
            gaps.update(iv["gaps"] or ("unknown_terrain_interval",))
    if explicit_unk_s > unknown_s:
        delta = min(explicit_unk_s - unknown_s, clear_s)
        unknown_s += delta
        clear_s -= delta

    # Convert durations cleanly into exact fractions bounded in [0, 1].
    clear_ms = round(clear_s * 1000)
    obstr_ms = round(obstructed_s * 1000)
    unk_ms = round(unknown_s * 1000)
    tot_ms = max(1, round(total_s * 1000))
    # Clamp rounding drift conservatively into unknown.
    residual = tot_ms - (clear_ms + obstr_ms + unk_ms)
    if residual > 0:
        unk_ms += residual
    elif residual < 0 and clear_ms >= -residual:
        clear_ms += residual
    elif residual < 0 and unk_ms >= -residual:
        unk_ms += residual
    elif residual < 0:
        obstr_ms = max(0, obstr_ms + residual)

    clear_f = Fraction(clear_ms, tot_ms)
    obstr_f = Fraction(obstr_ms, tot_ms)
    unk_f = Fraction(unk_ms, tot_ms)
    has_gap = unk_f > 0

    if has_gap:
        # Terrain/layer gap cannot certify clearance: lower factor is 0, upper retains unknown mass.
        directional_status = "unknown" if clear_f == 0 and obstr_f == 0 else "partial_unknown"
        lower_factor = Fraction(0)
        upper_factor = clear_f + unk_f
    elif obstr_f == 1:
        directional_status = "obstructed"
        lower_factor = Fraction(0)
        upper_factor = Fraction(0)
    elif clear_f == 1:
        directional_status = "clear"
        lower_factor = Fraction(1)
        upper_factor = Fraction(1)
    else:
        directional_status = "partial_clear"
        lower_factor = clear_f
        upper_factor = clear_f

    return {
        "directional_status": directional_status,
        "alignment": alignment,
        "obstruction_causes": sorted(causes),
        "terrain_gaps": sorted(gaps),
        "has_terrain_gap": has_gap,
        "clear_fraction": _fraction_record(clear_f),
        "obstructed_fraction": _fraction_record(obstr_f),
        "unknown_fraction": _fraction_record(unk_f),
        "lower_factor": lower_factor,
        "upper_factor": upper_factor,
    }


def _evaluate_path_hypotheses(
    pinned_members: tuple[PinnedMember, ...],
    path_models: dict[str, PathModel],
    footprints_km: dict[str, tuple[Fraction, Fraction, Fraction, Fraction]],
    valid_times_utc: tuple[str, ...],
    *,
    seed: int,
    replicates: int,
    timing_offsets_seconds: tuple[int, ...],
    subhourly_window_seconds: int,
) -> dict[str, Any]:
    """Run paired regional path draws coherently across candidate sites for each hypothesis."""
    if not pinned_members:
        return {}
    centers = {
        site_id: ((bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2)
        for site_id, bounds in footprints_km.items()
    }
    first_dt = _parse_utc(valid_times_utc[0], "valid_times_utc[0]")
    last_dt = _parse_utc(valid_times_utc[-1], "valid_times_utc[-1]")
    can_interpolate = last_dt > first_dt

    results: dict[str, Any] = {}
    for model_id, model in path_models.items():
        draws = build_paths(pinned_members, model, seed=seed, replicates=replicates)
        counts_by_site: dict[str, Counter[str]] = {site_id: Counter() for site_id in footprints_km}
        offset_counts: dict[str, Counter[str]] = {
            f"{offset:+d}s": Counter() for offset in timing_offsets_seconds
        }
        member_pass_mass = Fraction(0)
        member_fail_mass = Fraction(0)
        member_unknown_mass = Fraction(0)
        paired_by_member: dict[int, dict[str, list[str]]] = {}

        for draw in draws:
            m_id = int(draw.parent.member)
            member_statuses: list[str] = []
            site_map = paired_by_member.setdefault(m_id, {s: [] for s in footprints_km})
            for site_id, center in centers.items():
                for offset_s in timing_offsets_seconds:
                    win_start = first_dt + timedelta(seconds=offset_s)
                    win_end = win_start + timedelta(seconds=subhourly_window_seconds)
                    if not can_interpolate or win_start < first_dt or win_end > last_dt:
                        verdict = "unknown"
                    else:
                        verdict = draw.clear_window(
                            site_id,
                            _format_utc(win_start),
                            _format_utc(win_end),
                            center,
                            center,
                        )
                    counts_by_site[site_id][verdict] += 1
                    offset_counts[f"{offset_s:+d}s"][verdict] += 1
                    site_map[site_id].append(verdict)
                    member_statuses.append(verdict)
            if "fail" in member_statuses:
                member_fail_mass += draw.mass
            elif "unknown" in member_statuses:
                member_unknown_mass += draw.mass
            else:
                member_pass_mass += draw.mass

        # Conserve draw mass across pass + fail + unknown == 1.
        results[model_id] = {
            "model_kind": model.kind,
            "width_km": float(_number(model.width_km)),
            "velocity_km_s": [float(_number(v)) for v in model.velocity_km_s],
            "strip_normal": [float(_number(v)) for v in model.strip_normal],
            "seed": seed,
            "replicates": replicates,
            "timing_offsets_seconds": list(timing_offsets_seconds),
            "subhourly_window_seconds": subhourly_window_seconds,
            "draw_count": len(draws),
            "paired_member_identity_preserved": True,
            "paired_mass": {
                "pass": _fraction_record(member_pass_mass),
                "fail": _fraction_record(member_fail_mass),
                "unknown": _fraction_record(member_unknown_mass),
                "total": _fraction_record(member_pass_mass + member_fail_mass + member_unknown_mass),
            },
            "by_site_verdict_counts": {
                site_id: {
                    "pass": counts_by_site[site_id]["pass"],
                    "fail": counts_by_site[site_id]["fail"],
                    "unknown": counts_by_site[site_id]["unknown"],
                }
                for site_id in footprints_km
            },
            "by_timing_offset_counts": {
                label: {
                    "pass": c["pass"],
                    "fail": c["fail"],
                    "unknown": c["unknown"],
                }
                for label, c in offset_counts.items()
            },
            "overlap_law_note": (
                "v4_paths draws use the feasible triple-overlap midpoint law; exact "
                "8-mask overlap extrema are carried separately in frame overlap envelopes."
            ),
        }
    return results


def _validate_wn3_result(
    wn3_result: Mapping[str, Any] | None,
    candidate_sites: tuple[str, ...],
    cutoff_dt: datetime,
    as_of_dt: datetime,
) -> dict[str, Any]:
    """Validate native 64-member WN3 trajectories under ADR 0001 and ADR 0002."""
    if wn3_result is None:
        return {
            "provided": False,
            "parent_unavailable_reason": "wn3_trajectories_unavailable",
            "evidence_kind": "unknown",
            "run_utc": None,
            "revision": None,
            "release_utc": None,
            "readiness_utc": None,
            "received_utc": None,
            "expires_utc": None,
            "valid_times_utc": (),
            "units_by_field": {f: None for f in CLOUD_FIELDS},
            "trajectories": {},
            "member_gaps": {},
        }
    if not isinstance(wn3_result, Mapping):
        raise LiveScenarioError("invalid_type", "wn3_result must be a mapping or None.")
    _check_safe_payload(wn3_result, "wn3_result.")
    if wn3_result.get("schema_version") != WN3_REFRESH_SCHEMA_VERSION:
        raise LiveScenarioError(
            "unsupported_schema_version",
            f"Expected wn3_result schema_version '{WN3_REFRESH_SCHEMA_VERSION}'.",
        )
    if wn3_result.get("ensemble_mean_substituted") is not False:
        raise LiveScenarioError(
            "ensemble_mean_forbidden",
            "Matched scenarios forbid ensemble mean substitution.",
        )
    if wn3_result.get("silent_fallback_permitted") is not False:
        raise LiveScenarioError(
            "silent_fallback_forbidden",
            "wn3_result must declare silent_fallback_permitted=False.",
        )

    evidence_kind = str(wn3_result.get("evidence_kind", "unknown"))
    if evidence_kind not in EVIDENCE_KINDS:
        raise LiveScenarioError("invalid_enum", f"Unsupported wn3_result evidence_kind '{evidence_kind}'.")

    member_id_block = wn3_result.get("member_identity", {})
    if (
        member_id_block.get("expected_member_count") != MEMBER_COUNT
        or list(member_id_block.get("expected_member_labels", ())) != list(MEMBER_LABELS)
    ):
        raise LiveScenarioError(
            "invalid_member_identity",
            "wn3_result must preserve canonical ordered 64 member labels (member-00..member-63).",
        )

    window = wn3_result.get("window", {})
    run_utc = window.get("run_utc")
    valid_raw = window.get("valid_times_utc")
    if valid_raw is None and "valid_start_utc" in window and "valid_end_utc" in window:
        start_dt = _parse_utc(window["valid_start_utc"], "wn3_result.window.valid_start_utc")
        end_dt = _parse_utc(window["valid_end_utc"], "wn3_result.window.valid_end_utc")
        if end_dt < start_dt or (end_dt - start_dt) % HOUR != timedelta(0):
            raise LiveScenarioError("invalid_window", "wn3_result window must be an hourly range with end >= start.")
        count = (end_dt - start_dt) // HOUR + 1
        if count > 360:
            raise LiveScenarioError("invalid_window", "wn3_result window exceeds 360 hourly steps.")
        valid_dts = tuple(start_dt + i * HOUR for i in range(count))
    elif isinstance(valid_raw, (list, tuple)) and valid_raw:
        valid_dts = tuple(_parse_utc(t, "wn3_result.window.valid_times_utc") for t in valid_raw)
    else:
        raise LiveScenarioError(
            "missing_field",
            "wn3_result.window requires valid_times_utc or valid_start_utc/valid_end_utc.",
        )
    if any(b <= a for a, b in zip(valid_dts, valid_dts[1:])):
        raise LiveScenarioError("invalid_window", "wn3_result valid_times_utc must be strictly increasing.")
    valid_times_utc = tuple(_format_utc(dt) for dt in valid_dts)

    run_dt = _parse_optional_utc(run_utc, "wn3_result.window.run_utc")
    provenance = wn3_result.get("provenance", {})
    release_dt = _parse_optional_utc(provenance.get("release_utc"), "wn3_result.provenance.release_utc")
    readiness_dt = _parse_optional_utc(provenance.get("readiness_utc"), "wn3_result.provenance.readiness_utc")
    received_dt = _parse_optional_utc(provenance.get("received_utc"), "wn3_result.provenance.received_utc")
    expires_dt = _parse_optional_utc(provenance.get("expires_utc"), "wn3_result.provenance.expires_utc")

    # ADR 0001 decision-cutoff and retention-expiry enforcement.
    parent_reason: str | None = None
    if expires_dt is not None and expires_dt <= max(cutoff_dt, as_of_dt):
        parent_reason = "snapshot_expired"
    elif run_dt is not None and run_dt > cutoff_dt:
        parent_reason = "run_after_cutoff"
    elif release_dt is not None and release_dt > cutoff_dt:
        parent_reason = "release_after_cutoff"
    elif readiness_dt is not None and readiness_dt > cutoff_dt:
        parent_reason = "readiness_after_cutoff"
    elif received_dt is not None and received_dt > cutoff_dt:
        parent_reason = "receipt_after_cutoff"
    elif wn3_result.get("status") == "unavailable":
        parent_reason = str(wn3_result.get("reason") or "wn3_unavailable")

    units_raw = wn3_result.get("units", {})
    units_by_field = {f: units_raw.get(f) for f in CLOUD_FIELDS}

    # Index member-level gap reasons from wn3_result.member_identity.member_gaps.
    gap_index: dict[tuple[int, str, str, str], str] = {}
    for entry in member_id_block.get("member_gaps", ()):
        if isinstance(entry, Mapping):
            key = (
                int(entry["member_id"]),
                str(entry["site_id"]),
                str(entry["field"]),
                _format_utc(_parse_utc(entry["valid_utc"], "member_gap.valid_utc")),
            )
            gap_index[key] = str(entry.get("reason") or "member_missing")

    # Normalize trajectory valid-time keys to canonical RFC 3339 Z format.
    trajectories = wn3_result.get("trajectories", {})
    if not isinstance(trajectories, Mapping) or set(trajectories.keys()) != set(MEMBER_LABELS):
        raise LiveScenarioError(
            "invalid_member_identity",
            "wn3_result.trajectories must contain exactly member-00..member-63 keys.",
        )

    normalized_traj: dict[int, dict[str, dict[str, dict[str, Any]]]] = {}
    for m in MEMBERS:
        m_label = MEMBER_LABELS[m]
        m_sites = trajectories[m_label]
        site_map: dict[str, dict[str, dict[str, Any]]] = {}
        for site_id in candidate_sites:
            raw_fields = m_sites.get(site_id, {}) if isinstance(m_sites, Mapping) else {}
            field_map: dict[str, dict[str, Any]] = {}
            for field in CLOUD_FIELDS:
                raw_times = raw_fields.get(field, {}) if isinstance(raw_fields, Mapping) else {}
                t_norm: dict[str, Any] = {}
                if isinstance(raw_times, Mapping):
                    for k, v in raw_times.items():
                        t_norm[_format_utc(_parse_utc(k, "trajectory.valid_utc"))] = v
                field_map[field] = t_norm
            site_map[site_id] = field_map
        normalized_traj[m] = site_map

    return {
        "provided": True,
        "parent_unavailable_reason": parent_reason,
        "evidence_kind": evidence_kind,
        "run_utc": _format_utc(run_dt) if run_dt is not None else None,
        "revision": provenance.get("revision"),
        "release_utc": _format_utc(release_dt) if release_dt is not None else None,
        "readiness_utc": _format_utc(readiness_dt) if readiness_dt is not None else None,
        "received_utc": _format_utc(received_dt) if received_dt is not None else None,
        "expires_utc": _format_utc(expires_dt) if expires_dt is not None else None,
        "valid_times_utc": valid_times_utc,
        "units_by_field": units_by_field,
        "trajectories": normalized_traj,
        "gap_index": gap_index,
        "source": str(provenance.get("source") or wn3_result.get("provider_id") or "weathernext-3"),
    }


def _build_conservative_site_summary(
    *,
    site_id: str,
    valid_times_utc: tuple[str, ...],
    member_weather_bounds: dict[int, tuple[Fraction, Fraction]],
    member_combined_bounds: dict[int, tuple[Fraction, Fraction]],
    member_weather_complete: dict[int, bool],
    member_combined_complete: dict[int, bool],
    frame_status_counts: Counter[str],
    dir_summary: dict[str, Any],
    site_vd: Mapping[str, Any],
) -> dict[str, Any]:
    n = Fraction(MEMBER_COUNT)
    w_complete = sum(1 for ok in member_weather_complete.values() if ok)
    w_unresolved = MEMBER_COUNT - w_complete
    c_complete = sum(1 for ok in member_combined_complete.values() if ok)
    c_unresolved = MEMBER_COUNT - c_complete

    # Un-renormalized fixed-denominator (1/64) expectation bounds across ALL 64 members.
    w_lower = sum((b[0] for b in member_weather_bounds.values()), Fraction(0)) / n
    w_upper = sum((b[1] for b in member_weather_bounds.values()), Fraction(0)) / n
    c_lower = sum((b[0] for b in member_combined_bounds.values()), Fraction(0)) / n
    c_upper = sum((b[1] for b in member_combined_bounds.values()), Fraction(0)) / n

    return {
        "site_id": site_id,
        "access_status": site_vd["access_status"],
        "access_disposition": site_vd["access_disposition"],
        "access_reasons": list(site_vd["access_reasons"]),
        "darkness_cannot_prove_access": True,
        "viewing_overall_status": site_vd["overall_status"],
        "viewing_available": bool(site_vd["available"]),
        "viewing_missing_reasons": list(site_vd["missing_reasons"]),
        "frame_counts": {
            "total": len(valid_times_utc) * MEMBER_COUNT,
            "eligible": frame_status_counts["eligible"],
            "impossible": frame_status_counts["impossible"],
            "missing": frame_status_counts["missing"],
            "unsupported": frame_status_counts["unsupported"],
        },
        "weather_coverage": {
            "complete_members": w_complete,
            "unresolved_members": w_unresolved,
            "present_mass": _fraction_record(Fraction(w_complete, MEMBER_COUNT)),
            "missing_mass": _fraction_record(Fraction(w_unresolved, MEMBER_COUNT)),
            "score_bounds": _bound_record(w_lower, w_upper),
            "renormalization_applied": False,
        },
        "combined_directional": {
            "complete_members": c_complete,
            "unresolved_members": c_unresolved,
            "present_mass": _fraction_record(Fraction(c_complete, MEMBER_COUNT)),
            "missing_mass": _fraction_record(Fraction(c_unresolved, MEMBER_COUNT)),
            "score_bounds": _bound_record(c_lower, c_upper),
            "renormalization_applied": False,
            "directional_hours": dir_summary,
        },
    }


def _build_paired_comparisons(
    candidate_sites: tuple[str, ...],
    member_combined_bounds: dict[str, dict[int, tuple[Fraction, Fraction]]],
    member_weather_bounds: dict[str, dict[int, tuple[Fraction, Fraction]]],
) -> list[dict[str, Any]]:
    """Compute member-matched paired difference intervals `[lower(A - B), upper(A - B)]`."""
    n = Fraction(MEMBER_COUNT)
    pairs: list[dict[str, Any]] = []
    for i, site_a in enumerate(candidate_sites):
        for site_b in candidate_sites[i + 1:]:
            w_lo = sum(
                (member_weather_bounds[site_a][m][0] - member_weather_bounds[site_b][m][1] for m in MEMBERS),
                Fraction(0),
            ) / n
            w_hi = sum(
                (member_weather_bounds[site_a][m][1] - member_weather_bounds[site_b][m][0] for m in MEMBERS),
                Fraction(0),
            ) / n
            c_lo = sum(
                (member_combined_bounds[site_a][m][0] - member_combined_bounds[site_b][m][1] for m in MEMBERS),
                Fraction(0),
            ) / n
            c_hi = sum(
                (member_combined_bounds[site_a][m][1] - member_combined_bounds[site_b][m][0] for m in MEMBERS),
                Fraction(0),
            ) / n
            pairs.append({
                "site_a": site_a,
                "site_b": site_b,
                "weather_difference_bounds": _bound_record(w_lo, w_hi),
                "combined_difference_bounds": _bound_record(c_lo, c_hi),
                "member_identity_preserved": True,
                "renormalization_applied": False,
            })
    return pairs


def build_matched_directional_scenarios(
    live_request: Mapping[str, Any],
    wn3_result: Mapping[str, Any] | None,
    viewing_direction: Mapping[str, Any] | None = None,
    *,
    path_models: Mapping[str, PathModel] | None = None,
    assume_cell_union: bool = True,
    cloud_reconciliation: str = DEFAULT_CLOUD_RECONCILIATION,
    max_union_residual: Number = DEFAULT_MAX_UNION_RESIDUAL,
    seed: int = 842,
    replicates: int = 1,
    timing_offsets_seconds: Sequence[int] = (0,),
    subhourly_window_seconds: int = 600,
    mask_scores: Sequence[Number] | None = None,
    overlap_probe_scores: Sequence[Number] | None = None,
    site_footprints_km: Mapping[str, tuple[Number, Number, Number, Number]] | None = None,
    now_utc: str | None = None,
    max_verbose_frames: int = _DEFAULT_MAX_VERBOSE_FRAMES,
) -> dict[str, Any]:
    """Construct matched directional weather scenarios for V4 (M6.5.2 / #842).

    Joins 64-member low/mid/high/total cloud cover to per-site directional viewing
    paths strictly by `(utc_instant, site_id, member_id)` under ADR 0001 and ADR 0002.
    """
    if type(assume_cell_union) is not bool:
        raise LiveScenarioError("invalid_type", "assume_cell_union must be a boolean.")
    reconciliation_policy, residual_limit = _validate_cloud_reconciliation(
        cloud_reconciliation, max_union_residual
    )
    if type(seed) is not int or type(replicates) is not int or replicates <= 0:
        raise LiveScenarioError("invalid_type", "seed must be an int and replicates a positive int.")
    if type(subhourly_window_seconds) is not int or subhourly_window_seconds <= 0:
        raise LiveScenarioError("invalid_type", "subhourly_window_seconds must be a positive int.")
    if not isinstance(timing_offsets_seconds, (list, tuple)) or not timing_offsets_seconds:
        raise LiveScenarioError("invalid_type", "timing_offsets_seconds must be a non-empty sequence of ints.")
    offsets = tuple(timing_offsets_seconds)
    if any(type(v) is not int for v in offsets):
        raise LiveScenarioError("invalid_type", "timing_offsets_seconds entries must be integers.")

    req = _validate_live_request(live_request)
    as_of_dt = _parse_utc(now_utc, "now_utc") if now_utc is not None else req["as_of_dt"]
    cutoff_dt = req["cutoff_dt"]
    candidate_sites = req["candidate_sites"]

    parsed_scores = _validate_mask_scores(mask_scores, "mask_scores")
    parsed_probe = _validate_mask_scores(overlap_probe_scores, "overlap_probe_scores") if overlap_probe_scores is not None else None
    resolved_models = _resolve_path_models(req["path_models"], path_models)
    footprints_km = _nominal_site_footprints(candidate_sites, site_footprints_km)

    wn3 = _validate_wn3_result(wn3_result, candidate_sites, cutoff_dt, as_of_dt)
    vd_by_site, vd_meta = _parse_viewing_direction(viewing_direction, candidate_sites, cutoff_dt)

    # Strict ADR 0002 separation: reject simulation weather on provider/retained live plans.
    parent_reason = wn3["parent_unavailable_reason"]
    if (
        parent_reason is None
        and req["mode"] == "live_plan"
        and req["event_kind"] in ("provider", "retained")
        and wn3["evidence_kind"] == "simulation"
    ):
        parent_reason = "simulation_disallowed_for_non_simulation_plan"

    valid_times_utc = wn3["valid_times_utc"]
    valid_dts = tuple(_parse_utc(t, "valid_utc") for t in valid_times_utc)
    units_ok = all(wn3["units_by_field"].get(f) == "1" for f in CLOUD_FIELDS)

    # Pre-compute per-(site, hour) directional slice so every member shares the exact geometry.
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
    reconciled_frames_count = 0
    member_weather_bounds: dict[str, dict[int, tuple[Fraction, Fraction]]] = {s: {} for s in candidate_sites}
    member_combined_bounds: dict[str, dict[int, tuple[Fraction, Fraction]]] = {s: {} for s in candidate_sites}
    member_weather_complete: dict[str, dict[int, bool]] = {s: {} for s in candidate_sites}
    member_combined_complete: dict[str, dict[int, bool]] = {s: {} for s in candidate_sites}

    paired_complete_members: list[int] = []
    paired_missing_members: list[int] = []
    paired_combined_complete_members: list[int] = []
    paired_combined_missing_members: list[int] = []
    verbose_frames: list[dict[str, Any]] = []
    pinned_members: list[PinnedMember] = []
    member_records: list[dict[str, Any]] = []

    origin_utc = wn3["run_utc"] or (valid_times_utc[0] if valid_times_utc else req["cutoff_utc"])
    revision_id = str(wn3["revision"] or _sha256_hex(req["trace_id"] or req["request_id"]))

    for m in MEMBERS:
        m_all_weather_ok = bool(valid_times_utc)
        m_all_combined_ok = bool(valid_times_utc)
        site_footprints_for_member: list[Footprint] = []
        m_site_summary: dict[str, Any] = {}

        for site_id in candidate_sites:
            frames_for_site: list[CloudFrame] = []
            s_w_ok = bool(valid_times_utc)
            s_c_ok = bool(valid_times_utc)
            w_hour_lowers: list[Fraction] = []
            w_hour_uppers: list[Fraction] = []
            c_hour_lowers: list[Fraction] = []
            c_hour_uppers: list[Fraction] = []
            site_reasons: set[str] = set()

            for t_utc in valid_times_utc:
                raw_vals = {
                    f: wn3["trajectories"].get(m, {}).get(site_id, {}).get(f, {}).get(t_utc)
                    for f in CLOUD_FIELDS
                }
                raw_rsns = {
                    f: wn3["gap_index"].get((m, site_id, f, t_utc))
                    for f in CLOUD_FIELDS
                }
                cframe, fmeta = _evaluate_cloud_frame(
                    member_id=m,
                    site_id=site_id,
                    valid_utc=t_utc,
                    raw_values=raw_vals,
                    raw_reasons=raw_rsns,
                    units_ok=units_ok,
                    assume_cell_union=assume_cell_union,
                    cloud_reconciliation=reconciliation_policy,
                    max_union_residual=residual_limit,
                    parent_unavailable_reason=parent_reason,
                    mask_scores=parsed_scores,
                    overlap_probe_scores=parsed_probe,
                )
                frames_for_site.append(cframe)
                w_status = fmeta["weather_status"]
                frame_counts_total[w_status] += 1
                frame_counts_by_site[site_id][w_status] += 1
                if w_status == "eligible" and fmeta.get("reconciliation_mode") == "envelope":
                    reconciled_frames_count += 1

                w_lo = Fraction(fmeta["weather_bounds"]["lower_exact"])
                w_hi = Fraction(fmeta["weather_bounds"]["upper_exact"])
                w_hour_lowers.append(w_lo)
                w_hour_uppers.append(w_hi)

                if w_status != "eligible":
                    s_w_ok = False
                    s_c_ok = False
                    if fmeta["reason"]:
                        site_reasons.add(fmeta["reason"])

                # Combine weather bounds conservatively with directional path bounds.
                dsl = dir_slices[site_id][t_utc]
                d_lo: Fraction = dsl["lower_factor"]
                d_hi: Fraction = dsl["upper_factor"]
                if dsl["directional_status"] == "obstructed":
                    c_lo, c_hi = Fraction(0), Fraction(0)
                    c_status = "obstructed"
                elif w_status != "eligible":
                    # Dropped/incompatible/missing frame retains worst-case lower=0 and upper=d_hi.
                    c_lo, c_hi = Fraction(0), d_hi
                    c_status = "unresolved_weather"
                elif dsl["has_terrain_gap"]:
                    # Terrain gap retains unresolved mass: lower=0, upper=d_hi (cannot certify clear).
                    c_lo, c_hi = Fraction(0), d_hi
                    c_status = "unresolved_terrain"
                    s_c_ok = False
                    site_reasons.update(dsl["terrain_gaps"])
                else:
                    # Exact Fréchet bounds require no independence assumption between cloud and terrain.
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

            # Arithmetic average across valid hours ensures every single dropped frame
            # strictly reduces (or never increases) the guaranteed lower-bound score.
            if valid_times_utc:
                h_count = Fraction(len(valid_times_utc))
                m_w_lo = sum(w_hour_lowers, Fraction(0)) / h_count
                m_w_hi = sum(w_hour_uppers, Fraction(0)) / h_count
                m_c_lo = sum(c_hour_lowers, Fraction(0)) / h_count
                m_c_hi = sum(c_hour_uppers, Fraction(0)) / h_count
            else:
                m_w_lo, m_w_hi = Fraction(0), Fraction(1)
                m_c_lo, m_c_hi = Fraction(0), Fraction(1)

            # Anti-inflation safety: if ANY frame at (member, site) is unresolved,
            # worst-case member-level lower bound is conservatively clamped to 0 when
            # requiring full-window continuity. Average lower bound also never increases.
            member_weather_bounds[site_id][m] = (m_w_lo, m_w_hi)
            member_combined_bounds[site_id][m] = (m_c_lo, m_c_hi)
            member_weather_complete[site_id][m] = s_w_ok
            member_combined_complete[site_id][m] = s_c_ok
            if not s_w_ok:
                m_all_weather_ok = False
            if not s_c_ok:
                m_all_combined_ok = False
            site_footprints_for_member.append(
                Footprint(site_id, footprints_km[site_id], tuple(frames_for_site))
            )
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

        if valid_times_utc:
            pinned_members.append(
                PinnedMember(
                    wn3["source"],
                    origin_utc,
                    revision_id,
                    m,
                    Fraction(1, MEMBER_COUNT),
                    tuple(site_footprints_for_member),
                )
            )
        member_records.append({
            "member_id": m,
            "member_label": MEMBER_LABELS[m],
            "weight": _fraction_record(Fraction(1, MEMBER_COUNT)),
            "paired_weather_complete": m_all_weather_ok,
            "paired_combined_complete": m_all_combined_ok,
            "sites": m_site_summary,
        })

    # Conservation checks (ADR 0002 anti-renormalization invariants).
    mass_conservation_ok = (
        len(paired_complete_members) + len(paired_missing_members) == MEMBER_COUNT
        and len(paired_combined_complete_members) + len(paired_combined_missing_members) == MEMBER_COUNT
    )
    if not mass_conservation_ok:
        raise LiveScenarioError("mass_conservation_failed", "Member probability mass failed to sum to 1.")

    path_hypotheses = (
        _evaluate_path_hypotheses(
            tuple(pinned_members),
            resolved_models,
            footprints_km,
            valid_times_utc,
            seed=seed,
            replicates=replicates,
            timing_offsets_seconds=offsets,
            subhourly_window_seconds=subhourly_window_seconds,
        )
        if valid_times_utc and parent_reason is None and assume_cell_union
        else {}
    )

    sites_summary = {
        site_id: _build_conservative_site_summary(
            site_id=site_id,
            valid_times_utc=valid_times_utc,
            member_weather_bounds=member_weather_bounds[site_id],
            member_combined_bounds=member_combined_bounds[site_id],
            member_weather_complete=member_weather_complete[site_id],
            member_combined_complete=member_combined_complete[site_id],
            frame_status_counts=frame_counts_by_site[site_id],
            dir_summary=dir_summary_by_site[site_id],
            site_vd=vd_by_site[site_id],
        )
        for site_id in candidate_sites
    }
    paired_comparisons = _build_paired_comparisons(
        candidate_sites, member_combined_bounds, member_weather_bounds
    )

    gaps: list[dict[str, str]] = list(req["gaps"])
    if parent_reason is not None:
        gaps.append({"stage": "weather", "code": parent_reason, "message": f"WN3 inputs unavailable ({parent_reason})."})
    if not units_ok and parent_reason is None:
        gaps.append({"stage": "weather", "code": "incompatible_unit", "message": "One or more cloud fields lack dimensionless unit '1'."})
    if not vd_meta["provided"] or vd_meta["status"] != "available":
        gaps.append({
            "stage": "viewing_direction",
            "code": str(vd_meta["reason"] or "viewing_direction_unavailable"),
            "message": "Directional viewing path is unavailable or excluded at decision cutoff.",
        })
    if not assume_cell_union:
        gaps.append({
            "stage": "overlap",
            "code": "common_union_assumption_disabled",
            "message": "Exact-union overlap laws withheld because assume_cell_union=False.",
        })

    # Determine overall scenario status honestly (never claiming ready on unavailable/expired data).
    if parent_reason == "snapshot_expired":
        status = "expired"
    elif parent_reason is not None or not valid_times_utc:
        status = "unavailable"
    elif not vd_meta["provided"] or vd_meta["status"] != "available":
        status = "partial"
    elif paired_missing_members or paired_combined_missing_members or not assume_cell_union:
        status = "partial"
    else:
        status = "ready"

    evidence_kinds = sorted({k for k in (req["event_kind"], wn3["evidence_kind"], vd_meta["evidence_kind"]) if k})
    has_simulation = "simulation" in evidence_kinds or bool(vd_meta["has_simulation"])
    overall_evidence_kind = (
        "simulation" if has_simulation
        else (wn3["evidence_kind"] if wn3["provided"] else "unknown")
    )

    paired_input_mass = Fraction(len(paired_complete_members), MEMBER_COUNT)
    paired_missing_mass = Fraction(len(paired_missing_members), MEMBER_COUNT)
    combined_input_mass = Fraction(len(paired_combined_complete_members), MEMBER_COUNT)
    combined_missing_mass = Fraction(len(paired_combined_missing_members), MEMBER_COUNT)

    scenario_digest = _sha256_hex(canonical_json({
        "schema_version": SCENARIOS_SCHEMA_VERSION,
        "request_id": req["request_id"],
        "plan_revision": req["plan_revision"],
        "cutoff_utc": req["cutoff_utc"],
        "wn3_revision": wn3["revision"],
        "wn3_received_utc": wn3["received_utc"],
        "valid_times_utc": list(valid_times_utc),
        "candidate_sites": list(candidate_sites),
        "assume_cell_union": assume_cell_union,
        "cloud_reconciliation": reconciliation_policy,
        "max_union_residual": f"{residual_limit.numerator}/{residual_limit.denominator}",
        "seed": seed,
        "replicates": replicates,
        "timing_offsets_seconds": list(offsets),
        "paired_complete": len(paired_complete_members),
        "paired_missing": len(paired_missing_members),
    }))

    return {
        "schema_version": SCENARIOS_SCHEMA_VERSION,
        "scenario_id": f"v4scn-{scenario_digest[:24]}",
        "status": status,
        "mode": req["mode"],
        "request_id": req["request_id"],
        "trace_id": req["trace_id"],
        "plan_id": req["plan_id"],
        "plan_revision": req["plan_revision"],
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": req["cutoff_utc"],
        "decision_cutoff_local": to_st_johns_display(req["cutoff_utc"]),
        "as_of_utc": _format_utc(as_of_dt),
        "as_of_local": to_st_johns_display(_format_utc(as_of_dt)),
        "weather_provenance": {
            "source": wn3["source"] if wn3["provided"] else None,
            "revision": wn3["revision"],
            "run_utc": wn3["run_utc"],
            "run_local": to_st_johns_display(wn3["run_utc"]) if wn3["run_utc"] else None,
            "release_utc": wn3["release_utc"],
            "readiness_utc": wn3["readiness_utc"],
            "received_utc": wn3["received_utc"],
            "received_local": to_st_johns_display(wn3["received_utc"]) if wn3["received_utc"] else None,
            "expires_utc": wn3["expires_utc"],
            "expires_local": to_st_johns_display(wn3["expires_utc"]) if wn3["expires_utc"] else None,
            "valid_times_utc": list(valid_times_utc),
            "valid_times_local": [to_st_johns_display(t) for t in valid_times_utc],
            "units": dict(wn3["units_by_field"]),
            "evidence_kind": wn3["evidence_kind"],
        },
        "viewing_direction_provenance": vd_meta,
        "candidate_sites": list(candidate_sites),
        "nominal_footprints_km": {
            site_id: [float(v) for v in bounds]
            for site_id, bounds in footprints_km.items()
        },
        "assume_cell_union": assume_cell_union,
        "cloud_reconciliation_policy": reconciliation_policy,
        "max_union_residual": _fraction_record(residual_limit),
        "reconciled_frames_count": reconciled_frames_count,
        "coverage": {
            "member_count": MEMBER_COUNT,
            "cloud_reconciliation_policy": reconciliation_policy,
            "max_union_residual": _fraction_record(residual_limit),
            "reconciled_frames_count": reconciled_frames_count,
            "frames": {
                "total": sum(frame_counts_total.values()),
                "eligible": frame_counts_total["eligible"],
                "reconciled": reconciled_frames_count,
                "impossible": frame_counts_total["impossible"],
                "missing": frame_counts_total["missing"],
                "unsupported": frame_counts_total["unsupported"],
            },
            "eligible_by_site": {
                site_id: frame_counts_by_site[site_id]["eligible"]
                for site_id in candidate_sites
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
            "mass_conservation_ok": mass_conservation_ok,
            "renormalization_applied": False,
        },
        "sites": sites_summary,
        "paired_comparisons": paired_comparisons,
        "path_hypotheses": path_hypotheses,
        "members": member_records,
        "frames": verbose_frames,
        "frames_truncated": sum(frame_counts_total.values()) > len(verbose_frames),
        "gaps": gaps,
        "evidence_kind": overall_evidence_kind,
        "evidence_separation": {
            "event_evidence_kind": req["event_kind"],
            "weather_evidence_kind": wn3["evidence_kind"],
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


def build_scenarios_from_retained_wn3(
    db_path: str | Path,
    *,
    live_request: Mapping[str, Any],
    run_utc: str,
    revision: str,
    sites: Sequence[CandidateSite],
    valid_start_utc: str,
    valid_end_utc: str,
    decision_cutoff_utc: str,
    viewing_direction: Mapping[str, Any] | None = None,
    cloud_reconciliation: str = DEFAULT_CLOUD_RECONCILIATION,
    max_union_residual: Number = DEFAULT_MAX_UNION_RESIDUAL,
    now_utc: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Read-only immutable replay helper feeding retained M5 WeatherNext 3 into V4 scenarios."""
    wn3_result = read_retained_wn3_slice(
        db_path,
        run_utc=run_utc,
        revision=revision,
        sites=sites,
        fields=CLOUD_FIELDS,
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_end_utc,
        decision_cutoff_utc=decision_cutoff_utc,
        now_utc=now_utc,
    )
    return build_matched_directional_scenarios(
        live_request,
        wn3_result,
        viewing_direction,
        cloud_reconciliation=cloud_reconciliation,
        max_union_residual=max_union_residual,
        now_utc=now_utc,
        **kwargs,
    )


def compare_with_m5_replay(
    scenarios: Mapping[str, Any],
    *,
    baseline: Mapping[str, Any] = M5_REPLAY_BASELINE_751,
) -> dict[str, Any]:
    """Compare scenario coverage against the pinned #751 M5 replay counts."""
    cov = scenarios["coverage"]
    frames = cov["frames"]
    eligible_by_site = cov["eligible_by_site"]
    base_by_site = baseline["eligible_by_site"]
    exact_parity = (
        frames["eligible"] == baseline["eligible_frames"]
        and frames["impossible"] == baseline["incompatible_frames"]
        and cov["paired_complete_members"] == baseline["paired_complete_members"]
        and cov["paired_missing_members"] == baseline["paired_missing_members"]
        and all(eligible_by_site.get(k) == v for k, v in base_by_site.items())
    )
    return {
        "schema_version": SCENARIOS_SCHEMA_VERSION,
        "baseline_issue": baseline["issue"],
        "exact_parity": exact_parity,
        "eligible_frames_delta": frames["eligible"] - baseline["eligible_frames"],
        "incompatible_frames_delta": frames["impossible"] - baseline["incompatible_frames"],
        "paired_complete_members_delta": cov["paired_complete_members"] - baseline["paired_complete_members"],
        "paired_missing_members_delta": cov["paired_missing_members"] - baseline["paired_missing_members"],
        "eligible_by_site": dict(eligible_by_site),
        "baseline_eligible_by_site": dict(base_by_site),
        "paired_input_mass_exact": cov["paired_input_mass"]["exact"],
        "paired_missing_mass_exact": cov["paired_missing_mass"]["exact"],
        "baseline_paired_input_mass_exact": baseline["paired_input_mass"],
        "baseline_paired_missing_mass_exact": baseline["paired_missing_mass"],
        "renormalization_applied": cov["renormalization_applied"],
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


def build_world_table_for_scenarios(
    scenarios: Mapping[str, Any],
    *,
    member_ids: Sequence[int] | None = None,
    use_combined: bool = True,
    policy_prefix: str = "site:",
) -> JointWorlds:
    """Bridge matched directional scenarios into `v4_worlds.join_worlds` for M6.5.3 (#844).

    Unresolved member outcomes are preserved as shared `Unknown` tokens over domain
    `(0, 1)` rather than dropped or renormalized.
    """
    selected = tuple(MEMBERS if member_ids is None else member_ids)
    if not selected or any(type(m) is not int or m not in MEMBERS for m in selected):
        raise LiveScenarioError("invalid_member_identity", "member_ids must be valid member integers 0..63.")
    if len(set(selected)) != len(selected):
        raise LiveScenarioError("invalid_member_identity", "member_ids must be unique.")

    snapshot = str(scenarios["scenario_id"])
    sites = tuple(scenarios["candidate_sites"])
    policies = tuple(f"{policy_prefix}{s}" for s in sites)
    weight = Fraction(1, len(selected))
    member_weights = {MEMBER_LABELS[m]: weight for m in selected}
    by_member = {row["member_id"]: row for row in scenarios["members"]}

    worlds: list[World] = []
    outcomes: list[PolicyOutcome] = []
    domains: dict[str, tuple[Fraction, ...]] = {}
    for m in selected:
        m_label = MEMBER_LABELS[m]
        row = by_member[m]
        key = WorldKey(snapshot=snapshot, site="paired", member=m_label, latent_draw="matched", signal="none")
        worlds.append(World(key, weight))
        for site_id, policy_id in zip(sites, policies, strict=True):
            s_row = row["sites"][site_id]
            complete = s_row["combined_complete"] if use_combined else s_row["weather_complete"]
            bounds = s_row["combined_bounds"] if use_combined else s_row["weather_bounds"]
            lo = Fraction(bounds["lower_exact"])
            hi = Fraction(bounds["upper_exact"])
            if complete and lo == hi:
                quality: Fraction | Unknown = lo
            else:
                unk_id = f"unk:{m_label}:{site_id}"
                quality = Unknown(unk_id)
                domains[unk_id] = (lo, hi) if lo < hi else (lo,)
            outcomes.append(PolicyOutcome(key, policy_id, quality))

    return join_worlds(snapshot, policies, worlds, outcomes, member_weights, domains)


def resolve_live_scenarios_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and evaluate a JSON envelope from `POST /avalon/v4/live-scenarios`."""
    if not isinstance(payload, Mapping):
        raise LiveScenarioError("invalid_type", "Request body must be a JSON object.")
    _check_safe_payload(payload, "")
    extra = sorted(set(payload.keys()) - _ENVELOPE_ALLOWED_KEYS)
    if extra:
        raise LiveScenarioError("unexpected_field", f"Unexpected field(s): {', '.join(extra)}.")
    if "live_request" not in payload:
        raise LiveScenarioError("missing_field", "'live_request' is required.")
    return build_matched_directional_scenarios(
        payload["live_request"],
        payload.get("wn3_result"),
        payload.get("viewing_direction"),
        assume_cell_union=payload.get("assume_cell_union", True),
        cloud_reconciliation=payload.get("cloud_reconciliation", DEFAULT_CLOUD_RECONCILIATION),
        max_union_residual=payload.get("max_union_residual", DEFAULT_MAX_UNION_RESIDUAL),
        seed=payload.get("seed", 842),
        replicates=payload.get("replicates", 1),
        timing_offsets_seconds=payload.get("timing_offsets_seconds", (0,)),
        subhourly_window_seconds=payload.get("subhourly_window_seconds", 600),
        mask_scores=payload.get("mask_scores"),
        overlap_probe_scores=payload.get("overlap_probe_scores"),
        now_utc=payload.get("now_utc"),
    )
