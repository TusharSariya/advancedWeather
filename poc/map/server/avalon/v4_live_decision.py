"""Live V4 stay / wait / drive decision engine for Avalon (M6.5.4 / #845).

Integrates:
- M6.5.3 (`v4_event_success.py`, #844): event-specific per-world observing outcomes
  across `continuous_recording`, `scheduled_exposure`, `visual`, and `telescope`.
- M6.4.3 (`local_routing.py`, #839): directed round-trip road routing with cap,
  return-deadline, and access preservation (zero straight-line fallback).
- M6.3.4 (`weather_check_schedule.py`, #838): forecast-horizon gating so distant
  events trigger zero downloads and expired/stale snapshots never trigger fallback.
- Existing V4 exact math modules (`v4_worlds.py`, `v4_margins.py`, `v4_error.py`,
  `v4_decision.py`) implementing Discussion #682 V4 Sections 7–8.

Utility formula (exact rational arithmetic via `Fraction`):
    regret = max(0, q_home - q_pi)
    U_pi   = q_pi - a*D - b*max(0, D - B) - rho*regret - lambda*W

Decision rules (fail-closed, zero silent fallback):
- Every feasible candidate (`stay`, `wait`, `drive`) is evaluated over the SAME
  common future observing window.
- Hard caps and exclusions (drive cap, return deadline, closed/unknown access,
  blocked/unknown viewing direction, distant/expired weather, late receipt after
  cutoff) are enforced BEFORE crowning any winner. A site with
  `access_status in ("unknown", "closed")` or exceeding drive cap / return
  deadline MUST NEVER win.
- Paired margins are evaluated across ALL declared physical hypotheses
  (`stationary`, `advected`, `advected-wide`, `strips`), shared unknowns, mass
  ranges, and simultaneous Hoeffding / numerical error allowances.
- A fragile winner abstains: when uncertainty, missing mass, sampling error, or
  the switching hurdle removes the lead, returns `action="abstain"` (never an
  automatic win to home on a tie or unresolved comparison).
- Switching hurdle is applied separately from home (`wait`/`drive` must satisfy
  `adjusted_lower_vs_home >= switch_hurdle` in addition to `> 0` vs. every rival).
- Follow ADR 0001 (UTC joins, `America/St_Johns` display, explicit release /
  receipt / valid / expiry timestamps, strict decision-cutoff freeze) and
  ADR 0002 (explicit `evidence_kind`, zero silent fixture fallback, no
  uncalibrated trip-success probability claims, privacy-safe outputs).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
import hashlib
from itertools import permutations, product
import math
from typing import Any

from .local_routing import RoutingValidationError, route_round_trip
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PlanValidationError,
    _format_utc,
    canonical_json,
    parse_rfc3339_instant,
    to_st_johns_display,
)
from .v4_decision import MAX_COMPLETIONS, MODEL_KINDS
from .v4_error import (
    FIXED_SUITE,
    PayoffRange,
    SamplingPlan,
    evaluate_exact,
    evaluate_sample,
)
from .v4_event_success import (
    OBSERVING_MODES,
    EventSuccessError,
    build_mode_world_table,
)
from .v4_live_adapter import (
    _FORBIDDEN_KEYS,
    _FORBIDDEN_PROBABILITY_KEYS,
    _RAW_COORD_PAIR_RE,
)
from .v4_live_scenarios import M5_REPLAY_BASELINE_751
from .v4_margins import (
    Bounds,
    Burden,
    Case,
    Comparison,
    Endpoint,
    METRICS,
    MassRange,
    Prices,
    Result,
    Witness,
    _WeightBudget,
    _dominates,
    _evaluate as _evaluate_exhaustive,
    _weights,
    compare_margins,
)
from .v4_worlds import JointWorlds, PolicyOutcome, Unknown, World, WorldKey, join_worlds
from .weather_check_schedule import ScheduleValidationError, schedule_from_payload


LIVE_DECISION_SCHEMA_VERSION = "avalon-v4-live-decision/v1"
PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"
SILENT_FALLBACK_PERMITTED = False
UTILITY_FORMULA = (
    "U_pi = q_pi - a*D - b*max(0, D - B) - rho*max(0, q_home - q_pi) - lambda*W"
)
VALID_ACTIONS: tuple[str, ...] = ("stay", "wait", "drive", "abstain")
VALID_OPTION_KINDS: tuple[str, ...] = ("stay", "wait", "drive")
VALID_PLAN_MODES: tuple[str, ...] = ("live_plan", "simulation", "replay")
DEFAULT_PATH_MODELS: tuple[str, ...] = (
    "stationary",
    "advected",
    "advected-wide",
    "strips",
)
VALID_ACCESS_STATUSES: tuple[str, ...] = ("verified_open", "closed", "unknown")
VALID_DISPOSITIONS: tuple[str, ...] = ("eligible", "excluded", "unresolved")
VALID_VIEWING_STATUSES: tuple[str, ...] = ("clear", "obstructed", "unknown")
_UNAVAILABLE_EVENT_STATUSES = frozenset(
    {"unavailable", "expired", "excluded", "phase_mismatch", "below_horizon", "outside-modeled-shadow"}
)
_EXTRA_FORBIDDEN_PROB_KEYS = frozenset(
    {
        "success_probability_pct",
        "go_probability",
        "probability_pct",
        "trip_probability",
        "confidence_pct",
    }
)
_ALL_FORBIDDEN_PROB_KEYS = _FORBIDDEN_PROBABILITY_KEYS | _EXTRA_FORBIDDEN_PROB_KEYS
_ENVELOPE_ALLOWED_KEYS = frozenset(
    {
        "decision_cutoff_utc",
        "as_of_utc",
        "now_utc",
        "common_window",
        "home_policy_id",
        "options",
        "prices",
        "switch_hurdle",
        "numerical_error",
        "path_models",
        "require_all_path_models",
        "hypotheses",
        "event_success",
        "mode",
        "routing",
        "routing_request",
        "weather_schedule",
        "schedule_request",
        "sampling",
        "evidence_kind",
        "plan_mode",
        "dropped_worlds_detected",
        "strict_switch_hurdle",
        "metadata",
    }
)


class LiveDecisionError(ValueError):
    """Structured validation, privacy, temporal, or anti-fallback error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# Privacy, timestamp, exact number, and serialization helpers
# ---------------------------------------------------------------------------

def _check_safe_payload(obj: Any, path: str = "") -> None:
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            if type(key) is not str:
                raise LiveDecisionError("invalid_type", f"Non-string key at '{path}'.")
            lowered = key.lower()
            if lowered in _FORBIDDEN_KEYS:
                raise LiveDecisionError(
                    "private_coordinates_forbidden",
                    f"Private coordinate field '{path}{key}' is forbidden in V4 live decisions.",
                )
            if lowered in _ALL_FORBIDDEN_PROB_KEYS:
                raise LiveDecisionError(
                    "uncalibrated_probability_forbidden",
                    f"Uncalibrated probability claim field '{path}{key}' is forbidden (ADR 0002).",
                )
            _check_safe_payload(value, f"{path}{key}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _check_safe_payload(item, f"{path}[{idx}].")
    elif type(obj) is str and _RAW_COORD_PAIR_RE.search(obj):
        raise LiveDecisionError(
            "private_coordinates_forbidden",
            f"Raw coordinate pair is forbidden at '{path}'.",
        )


def _parse_utc(value: Any, label: str) -> datetime:
    if type(value) is not str:
        raise LiveDecisionError("invalid_timestamp", f"'{label}' must be an RFC 3339 string with offset.")
    try:
        return parse_rfc3339_instant(value.strip(), label)
    except PlanValidationError as exc:
        raise LiveDecisionError("invalid_timestamp", f"{label}: {exc.message}") from exc


def _parse_optional_utc(value: Any, label: str) -> datetime | None:
    if value is None:
        return None
    return _parse_utc(value, label)


def _nonneg_fraction(value: Any, label: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, Fraction, str)):
        raise LiveDecisionError("invalid_number", f"'{label}' must be a finite nonnegative number.")
    try:
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("non-finite")
            frac = Fraction(str(value))
        elif isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("empty")
            frac = Fraction(stripped)
        else:
            frac = Fraction(value)
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        raise LiveDecisionError("invalid_number", f"'{label}' must be a finite nonnegative number.") from exc
    if frac < 0:
        raise LiveDecisionError("invalid_number", f"'{label}' must be nonnegative.")
    return frac


def _any_fraction(value: Any, label: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, Fraction, str)):
        raise LiveDecisionError("invalid_number", f"'{label}' must be a finite number.")
    try:
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("non-finite")
            return Fraction(str(value))
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("empty")
            return Fraction(stripped)
        return Fraction(value)
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        raise LiveDecisionError("invalid_number", f"'{label}' must be a finite number.") from exc


def _prob_fraction(value: Any, label: str) -> Fraction:
    frac = _nonneg_fraction(value, label)
    if frac > 1:
        raise LiveDecisionError("invalid_number", f"'{label}' must be in [0, 1].")
    return frac


def _frac_exact(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def _frac_float(value: Fraction) -> float:
    return float(value)


def _bounds_pair(bounds: Any) -> list[float] | None:
    if bounds is None:
        return None
    return [float(bounds.low.value), float(bounds.high.value)]


def _bounds_exact(bounds: Any) -> list[str] | None:
    if bounds is None:
        return None
    return [_frac_exact(bounds.low.value), _frac_exact(bounds.high.value)]


def _crosses_local_midnight(start_utc: str, end_utc: str) -> bool:
    return to_st_johns_display(start_utc)["local_date"] != to_st_johns_display(end_utc)["local_date"]


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _local_display(utc_str: str | None) -> dict[str, Any] | None:
    return to_st_johns_display(utc_str) if utc_str is not None else None


# ---------------------------------------------------------------------------
# Prices, options, and constraint validation (BEFORE ranking/selection)
# ---------------------------------------------------------------------------

def _parse_prices(raw: Mapping[str, Any] | None) -> Prices:
    if raw is None:
        return Prices(preferred_drive=Fraction(1), drive=Fraction(0), excess=Fraction(0),
                      wait=Fraction(0), regret=Fraction(0))
    if not isinstance(raw, Mapping):
        raise LiveDecisionError("invalid_type", "'prices' must be a mapping or None.")
    allowed = {"preferred_drive_hours", "preferred_drive", "drive", "excess", "wait", "regret"}
    extra = sorted(set(raw.keys()) - allowed)
    if extra:
        raise LiveDecisionError("unexpected_field", f"Unexpected prices field(s): {', '.join(extra)}.")
    if "preferred_drive_hours" in raw and "preferred_drive" in raw:
        raise LiveDecisionError("invalid_input", "Supply 'preferred_drive_hours' or 'preferred_drive', not both.")
    preferred_raw = raw.get("preferred_drive_hours", raw.get("preferred_drive", 1))
    return Prices(
        preferred_drive=_nonneg_fraction(preferred_raw, "prices.preferred_drive_hours"),
        drive=_nonneg_fraction(raw.get("drive", 0), "prices.drive"),
        excess=_nonneg_fraction(raw.get("excess", 0), "prices.excess"),
        wait=_nonneg_fraction(raw.get("wait", 0), "prices.wait"),
        regret=_nonneg_fraction(raw.get("regret", 0), "prices.regret"),
    )


def _serialize_prices(prices: Prices) -> dict[str, Any]:
    return {
        "preferred_drive_hours": float(prices.preferred_drive),
        "preferred_drive_hours_exact": _frac_exact(prices.preferred_drive),
        "drive": float(prices.drive),
        "drive_exact": _frac_exact(prices.drive),
        "excess": float(prices.excess),
        "excess_exact": _frac_exact(prices.excess),
        "wait": float(prices.wait),
        "wait_exact": _frac_exact(prices.wait),
        "regret": float(prices.regret),
        "regret_exact": _frac_exact(prices.regret),
    }


def _check_record_cutoff_and_expiry(
    record: Mapping[str, Any],
    cutoff_dt: datetime,
    as_of_dt: datetime,
    label: str,
) -> tuple[str | None, str | None]:
    release_dt = _parse_optional_utc(record.get("release_utc"), f"{label}.release_utc")
    received_dt = _parse_optional_utc(record.get("received_utc"), f"{label}.received_utc")
    source_receipt_dt = _parse_optional_utc(record.get("source_receipt_utc"), f"{label}.source_receipt_utc")
    expires_dt = _parse_optional_utc(record.get("expires_utc"), f"{label}.expires_utc")
    if release_dt is not None and release_dt > cutoff_dt:
        return "excluded", "release_after_cutoff"
    if received_dt is not None and received_dt > cutoff_dt:
        return "excluded", "receipt_after_cutoff"
    if source_receipt_dt is not None and source_receipt_dt > cutoff_dt:
        return "excluded", "receipt_after_cutoff"
    if expires_dt is not None and expires_dt <= max(cutoff_dt, as_of_dt):
        return "expired", "evidence_expired"
    return None, None


def _resolve_option_constraints(
    raw_options: Sequence[Mapping[str, Any]],
    *,
    home_policy_id: str,
    window_start_dt: datetime,
    window_end_dt: datetime,
    cutoff_dt: datetime,
    as_of_dt: datetime,
    routes_by_site: Mapping[str, Mapping[str, Any]],
    event_site_map: Mapping[str, Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Classify every option into feasible, excluded, or unresolved BEFORE comparison."""
    if not isinstance(raw_options, Sequence) or isinstance(raw_options, (str, bytes)) or not raw_options:
        raise LiveDecisionError("invalid_options", "'options' must be a non-empty list.")

    seen_ids: set[str] = set()
    feasible: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}

    for idx, opt in enumerate(raw_options):
        if not isinstance(opt, Mapping):
            raise LiveDecisionError("invalid_options", f"options[{idx}] must be a mapping.")
        policy_id = str(opt.get("policy_id") or "").strip()
        site_id = str(opt.get("site_id") or "").strip()
        if not policy_id or not site_id:
            raise LiveDecisionError("missing_field", f"options[{idx}] requires 'policy_id' and 'site_id'.")
        if policy_id in seen_ids:
            raise LiveDecisionError("duplicate_policy", f"Duplicate policy_id '{policy_id}'.")
        seen_ids.add(policy_id)

        kind = str(opt.get("kind") or ("stay" if policy_id == home_policy_id else "drive")).strip()
        if kind not in VALID_OPTION_KINDS:
            raise LiveDecisionError(
                "invalid_enum",
                f"options[{idx}].kind '{kind}' must be one of {VALID_OPTION_KINDS}.",
            )
        if policy_id == home_policy_id and kind != "stay":
            raise LiveDecisionError("invalid_options", f"Home policy '{home_policy_id}' must have kind='stay'.")

        ev_kind = str(opt.get("evidence_kind", "unknown"))
        if ev_kind not in EVIDENCE_KINDS:
            raise LiveDecisionError("invalid_enum", f"options[{idx}].evidence_kind '{ev_kind}' is invalid.")

        exclude_reasons: list[str] = []
        unresolved_reasons: list[str] = []

        # Cutoff / expiry on option-level evidence metadata.
        t_status, t_reason = _check_record_cutoff_and_expiry(opt, cutoff_dt, as_of_dt, f"options[{policy_id}]")
        if t_status == "excluded" and t_reason:
            exclude_reasons.append(t_reason)
        elif t_status == "expired" and t_reason:
            exclude_reasons.append(t_reason)

        # Access status & disposition (#836 preservation: never infer open from darkness/clear sky).
        raw_access = opt.get("access_status")
        route_entry = routes_by_site.get(site_id)
        if raw_access is None and route_entry is not None:
            raw_access = route_entry.get("access_status")
        if raw_access is None and policy_id == home_policy_id:
            raw_access = "verified_open"
        access_status = str(raw_access) if raw_access is not None else "unknown"
        if access_status not in VALID_ACCESS_STATUSES:
            raise LiveDecisionError(
                "invalid_enum",
                f"options[{policy_id}].access_status '{access_status}' must be one of {VALID_ACCESS_STATUSES}.",
            )

        raw_disp = opt.get("site_disposition")
        if raw_disp is None and route_entry is not None:
            raw_disp = route_entry.get("site_disposition")
        if raw_disp is None:
            if access_status == "verified_open":
                site_disposition = "eligible"
            elif access_status == "closed":
                site_disposition = "excluded"
            else:
                site_disposition = "unresolved"
        else:
            site_disposition = str(raw_disp)
        if site_disposition not in VALID_DISPOSITIONS:
            raise LiveDecisionError(
                "invalid_enum",
                f"options[{policy_id}].site_disposition '{site_disposition}' is invalid.",
            )

        if access_status == "closed" or site_disposition == "excluded":
            exclude_reasons.append("access_denied" if access_status == "closed" else "site_excluded")
        elif access_status == "unknown" or site_disposition == "unresolved":
            unresolved_reasons.append("access_unknown")

        # Viewing direction check (#840).
        raw_view = opt.get("viewing_direction_status")
        if raw_view is not None:
            view_status = str(raw_view)
            if view_status not in VALID_VIEWING_STATUSES:
                raise LiveDecisionError(
                    "invalid_enum",
                    f"options[{policy_id}].viewing_direction_status '{view_status}' is invalid.",
                )
            if view_status == "obstructed":
                exclude_reasons.append("viewing_direction_obstructed")
            elif view_status == "unknown":
                unresolved_reasons.append("viewing_direction_unknown")
        else:
            view_status = "clear"

        # Event visibility status check (#844).
        ev_site = event_site_map.get(site_id)
        raw_ev_status = opt.get("event_visibility_status")
        if raw_ev_status is None and ev_site is not None:
            ev_vis = ev_site.get("event_visibility") or {}
            raw_ev_status = ev_vis.get("status")
        ev_status = str(raw_ev_status) if raw_ev_status is not None else "available"
        if ev_status in _UNAVAILABLE_EVENT_STATUSES:
            exclude_reasons.append(f"event_visibility_{ev_status}")
        elif ev_status == "unknown":
            unresolved_reasons.append("event_visibility_unknown")

        # Travel durations & setup/packup (override/verify from #839 routing when supplied).
        outbound_s = _nonneg_fraction(opt.get("outbound_seconds", 0), f"options[{policy_id}].outbound_seconds")
        return_s = _nonneg_fraction(opt.get("return_seconds", 0), f"options[{policy_id}].return_seconds")
        wait_s = _nonneg_fraction(opt.get("wait_seconds", 0), f"options[{policy_id}].wait_seconds")
        setup_s = _nonneg_fraction(opt.get("setup_seconds", 0), f"options[{policy_id}].setup_seconds")
        packup_s = _nonneg_fraction(opt.get("packup_seconds", 0), f"options[{policy_id}].packup_seconds")

        route_status = "baseline" if policy_id == home_policy_id else "not_supplied"
        route_evidence_mode: str | None = None
        if route_entry is not None and policy_id != home_policy_id:
            route_status = str(route_entry.get("route_status", "unavailable"))
            route_evidence_mode = route_entry.get("evidence_mode")
            r_reasons = [str(r) for r in route_entry.get("reasons") or ()]
            if route_status == "excluded" or route_entry.get("status") == "excluded":
                for rr in r_reasons or ["route_excluded"]:
                    if rr not in exclude_reasons:
                        exclude_reasons.append(rr)
            elif route_status == "unavailable" or route_entry.get("status") == "unavailable":
                for rr in r_reasons or ["route_unavailable"]:
                    if rr not in unresolved_reasons:
                        unresolved_reasons.append(rr)
            else:
                out_leg = route_entry.get("outbound") or {}
                ret_leg = route_entry.get("return") or {}
                if out_leg.get("duration_seconds") is not None:
                    outbound_s = _nonneg_fraction(out_leg["duration_seconds"], f"route[{site_id}].outbound")
                if ret_leg.get("duration_seconds") is not None:
                    return_s = _nonneg_fraction(ret_leg["duration_seconds"], f"route[{site_id}].return")
                if route_entry.get("can_recommend") is False:
                    for rr in r_reasons or ["route_cannot_recommend"]:
                        if rr not in exclude_reasons and rr not in unresolved_reasons:
                            if rr in (
                                "access_unknown",
                                "access_unresolved",
                                "missing_road_graph_coverage",
                                "stale_route_evidence",
                            ):
                                unresolved_reasons.append(rr)
                            else:
                                exclude_reasons.append(rr)

        # Common-window timing checks: depart + outbound + setup <= obs_end; obs_end + packup + return <= deadline.
        depart_dt = _parse_optional_utc(opt.get("depart_utc"), f"options[{policy_id}].depart_utc")
        deadline_dt = _parse_optional_utc(
            opt.get("return_deadline_utc"), f"options[{policy_id}].return_deadline_utc"
        )
        obs_start_dt = _parse_optional_utc(
            opt.get("session_start_utc"), f"options[{policy_id}].session_start_utc"
        ) or window_start_dt
        obs_end_dt = _parse_optional_utc(
            opt.get("session_end_utc"), f"options[{policy_id}].session_end_utc"
        ) or window_end_dt

        if obs_end_dt <= obs_start_dt:
            raise LiveDecisionError("invalid_window", f"options[{policy_id}] session_end_utc must be after session_start_utc.")
        if obs_start_dt < window_start_dt or obs_end_dt > window_end_dt:
            exclude_reasons.append("outside_common_window")

        # Hard drive caps.
        max_out_s = (
            _nonneg_fraction(opt["max_outbound_drive_seconds"], f"options[{policy_id}].max_outbound_drive_seconds")
            if opt.get("max_outbound_drive_seconds") is not None
            else None
        )
        max_ret_s = (
            _nonneg_fraction(opt["max_return_drive_seconds"], f"options[{policy_id}].max_return_drive_seconds")
            if opt.get("max_return_drive_seconds") is not None
            else None
        )
        max_rt_s = (
            _nonneg_fraction(opt["max_round_trip_drive_seconds"], f"options[{policy_id}].max_round_trip_drive_seconds")
            if opt.get("max_round_trip_drive_seconds") is not None
            else None
        )
        round_trip_s = outbound_s + return_s
        if max_out_s is not None and outbound_s > max_out_s:
            exclude_reasons.append("outbound_cap_exceeded")
        if max_ret_s is not None and return_s > max_ret_s:
            exclude_reasons.append("return_cap_exceeded")
        if max_rt_s is not None and round_trip_s > max_rt_s:
            exclude_reasons.append("round_trip_cap_exceeded")

        # Departure, arrival+setup, and return deadline feasibility.
        if depart_dt is not None:
            if depart_dt < cutoff_dt:
                exclude_reasons.append("departure_before_cutoff")
            arrive_dt = depart_dt + timedelta(seconds=float(outbound_s))
            if arrive_dt + timedelta(seconds=float(setup_s)) > obs_end_dt:
                exclude_reasons.append("arrival_after_window_end")
            if arrive_dt > obs_start_dt and opt.get("strict_full_window", False):
                exclude_reasons.append("arrival_after_window_start")
        else:
            arrive_dt = None

        home_again_dt = obs_end_dt + timedelta(seconds=float(packup_s + return_s))
        if deadline_dt is not None and home_again_dt > deadline_dt:
            exclude_reasons.append("return_deadline_exceeded")

        drive_hours = round_trip_s / Fraction(3600)
        wait_hours = wait_s / Fraction(3600)
        # Keep drive/wait burden if explicitly overridden in simulation.
        if opt.get("drive_hours") is not None and route_entry is None:
            drive_hours = _nonneg_fraction(opt["drive_hours"], f"options[{policy_id}].drive_hours")
        if opt.get("wait_hours") is not None:
            wait_hours = _nonneg_fraction(opt["wait_hours"], f"options[{policy_id}].wait_hours")

        if exclude_reasons:
            status = "excluded"
        elif unresolved_reasons:
            status = "unresolved"
        else:
            status = "feasible"

        entry = {
            "policy_id": policy_id,
            "site_id": site_id,
            "kind": kind,
            "status": status,
            "access_status": access_status,
            "site_disposition": site_disposition,
            "viewing_direction_status": view_status,
            "event_visibility_status": ev_status,
            "route_status": route_status,
            "route_evidence_mode": route_evidence_mode,
            "evidence_kind": ev_kind,
            "outbound_seconds": float(outbound_s),
            "return_seconds": float(return_s),
            "round_trip_seconds": float(round_trip_s),
            "drive_hours": drive_hours,
            "wait_hours": wait_hours,
            "setup_seconds": float(setup_s),
            "packup_seconds": float(packup_s),
            "depart_utc": _format_utc(depart_dt) if depart_dt else None,
            "depart_local": _local_display(_format_utc(depart_dt)) if depart_dt else None,
            "arrive_utc": _format_utc(arrive_dt) if arrive_dt else None,
            "home_again_utc": _format_utc(home_again_dt),
            "return_deadline_utc": _format_utc(deadline_dt) if deadline_dt else None,
            "session_start_utc": _format_utc(obs_start_dt),
            "session_end_utc": _format_utc(obs_end_dt),
            "reasons": sorted(set(exclude_reasons + unresolved_reasons)),
            "exclude_reasons": sorted(set(exclude_reasons)),
            "unresolved_reasons": sorted(set(unresolved_reasons)),
        }
        by_id[policy_id] = entry
        if status == "feasible":
            feasible.append(entry)
        elif status == "excluded":
            excluded.append(entry)
        else:
            unresolved.append(entry)

    if home_policy_id not in by_id:
        raise LiveDecisionError("missing_home_policy", f"Home policy '{home_policy_id}' is required in 'options'.")

    return feasible, excluded, unresolved, by_id


def _serialize_alternative_issue(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "policy_id": entry["policy_id"],
        "site_id": entry["site_id"],
        "kind": entry["kind"],
        "status": entry["status"],
        "access_status": entry["access_status"],
        "site_disposition": entry["site_disposition"],
        "viewing_direction_status": entry["viewing_direction_status"],
        "event_visibility_status": entry["event_visibility_status"],
        "route_status": entry["route_status"],
        "reasons": list(entry["reasons"]),
    }


# ---------------------------------------------------------------------------
# Hypothesis / world construction (exact Fraction mass conservation)
# ---------------------------------------------------------------------------

def _build_case_from_hypothesis(
    model_id: str,
    raw_hyp: Mapping[str, Any],
    *,
    snapshot: str,
    feasible_options: Sequence[Mapping[str, Any]],
    cutoff_dt: datetime,
    as_of_dt: datetime,
) -> tuple[Case, dict[str, Any]]:
    """Build a `v4_margins.Case` for one physical hypothesis with strict mass conservation."""
    if not isinstance(raw_hyp, Mapping):
        raise LiveDecisionError("invalid_hypothesis", f"Hypothesis '{model_id}' must be a mapping.")
    t_status, t_reason = _check_record_cutoff_and_expiry(
        raw_hyp, cutoff_dt, as_of_dt, f"hypotheses[{model_id}]"
    )
    if t_status is not None:
        raise LiveDecisionError(t_reason or t_status, f"Hypothesis '{model_id}' blocked: {t_reason}.")

    policy_ids = tuple(opt["policy_id"] for opt in feasible_options)
    opt_by_id = {opt["policy_id"]: opt for opt in feasible_options}

    dropped_count = int(raw_hyp.get("dropped_worlds_count", 0) or 0)
    if dropped_count < 0:
        raise LiveDecisionError("invalid_number", "dropped_worlds_count must be >= 0.")

    member_weights_raw = raw_hyp.get("member_weights")
    if not isinstance(member_weights_raw, Mapping) or not member_weights_raw:
        raise LiveDecisionError("invalid_hypothesis", f"Hypothesis '{model_id}' requires 'member_weights'.")
    member_weights = {
        str(k): _prob_fraction(v, f"hypotheses[{model_id}].member_weights[{k}]")
        for k, v in member_weights_raw.items()
    }
    member_sum = sum(member_weights.values(), Fraction(0))
    if member_sum != Fraction(1):
        raise LiveDecisionError(
            "world_mass_not_conserved",
            f"Hypothesis '{model_id}' member_weights sum to {_frac_exact(member_sum)}, expected 1/1 (renormalization forbidden).",
        )

    raw_worlds = raw_hyp.get("worlds")
    if not isinstance(raw_worlds, Sequence) or isinstance(raw_worlds, (str, bytes)) or not raw_worlds:
        raise LiveDecisionError("invalid_hypothesis", f"Hypothesis '{model_id}' requires non-empty 'worlds'.")

    worlds: list[World] = []
    outcomes: list[PolicyOutcome] = []
    burdens: dict[tuple[WorldKey, str], Burden] = {}
    domains_in: dict[str, tuple[Fraction, ...]] = {}
    if raw_hyp.get("domains"):
        for d_name, d_vals in raw_hyp["domains"].items():
            domains_in[str(d_name)] = tuple(
                _prob_fraction(v, f"hypotheses[{model_id}].domains[{d_name}]") for v in d_vals
            )

    world_key_by_draw: dict[tuple[str, str], WorldKey] = {}
    world_key_by_id: dict[str, WorldKey] = {}
    weight_by_member: dict[str, Fraction] = {}
    for idx, w in enumerate(raw_worlds):
        if not isinstance(w, Mapping):
            raise LiveDecisionError("invalid_hypothesis", f"hypotheses[{model_id}].worlds[{idx}] must be a mapping.")
        member = str(w.get("member") or w.get("member_id") or "").strip()
        draw = str(w.get("draw") or w.get("latent_draw") or w.get("world_id") or f"w-{idx}").strip()
        signal = str(w.get("signal") or "absent").strip()
        if not member:
            raise LiveDecisionError("invalid_hypothesis", f"hypotheses[{model_id}].worlds[{idx}] requires 'member'.")
        wt = _prob_fraction(w.get("weight", w.get("mass")), f"hypotheses[{model_id}].worlds[{idx}].weight")
        key = WorldKey(snapshot=snapshot, site="joint", member=member, latent_draw=draw, signal=signal)
        worlds.append(World(key, wt))
        world_key_by_draw[(member, draw)] = key
        world_key_by_id[draw] = key
        weight_by_member[member] = weight_by_member.get(member, Fraction(0)) + wt

        raw_q = w.get("outcomes") or w.get("qualities") or {}
        if not isinstance(raw_q, Mapping):
            raise LiveDecisionError("invalid_hypothesis", f"hypotheses[{model_id}].worlds[{idx}].outcomes must be a mapping.")
        raw_b = w.get("burdens") or {}
        for pid in policy_ids:
            if pid not in raw_q:
                # Missing outcome becomes explicit Unknown(0, 1) — never dropped or zeroed!
                unk_name = f"missing/{model_id}/{idx}/{pid}"
                domains_in.setdefault(unk_name, (Fraction(0), Fraction(1)))
                q_val: Fraction | Unknown = Unknown(unk_name)
            else:
                entry = raw_q[pid]
                if entry is None:
                    unk_name = f"missing/{model_id}/{idx}/{pid}"
                    domains_in.setdefault(unk_name, (Fraction(0), Fraction(1)))
                    q_val = Unknown(unk_name)
                elif isinstance(entry, Mapping) and "unknown" in entry:
                    unk_name = str(entry["unknown"]).strip()
                    if not unk_name:
                        raise LiveDecisionError("invalid_hypothesis", "Unknown token ID must be non-empty.")
                    if unk_name not in domains_in:
                        dom = entry.get("domain", (0, 1))
                        domains_in[unk_name] = tuple(_prob_fraction(v, f"domain[{unk_name}]") for v in dom)
                    q_val = Unknown(unk_name)
                else:
                    q_val = _prob_fraction(entry, f"hypotheses[{model_id}].worlds[{idx}].outcomes[{pid}]")
            outcomes.append(PolicyOutcome(key, pid, q_val))

            opt = opt_by_id[pid]
            if pid in raw_b and isinstance(raw_b[pid], Mapping):
                d_h = _nonneg_fraction(raw_b[pid].get("drive_hours", opt["drive_hours"]), f"burden[{pid}].drive_hours")
                w_h = _nonneg_fraction(raw_b[pid].get("wait_hours", opt["wait_hours"]), f"burden[{pid}].wait_hours")
            else:
                d_h, w_h = opt["drive_hours"], opt["wait_hours"]
            burdens[(key, pid)] = Burden(d_h, w_h)

    if weight_by_member != member_weights:
        raise LiveDecisionError(
            "world_mass_not_conserved",
            f"Hypothesis '{model_id}' world weights do not match member_weights (hard worlds may have been dropped).",
        )

    # Filter domains to only unknowns actually referenced in outcomes.
    referenced_unknowns = {o.quality.name for o in outcomes if isinstance(o.quality, Unknown)}
    domains = {k: v for k, v in domains_in.items() if k in referenced_unknowns}
    for u_name in referenced_unknowns:
        domains.setdefault(u_name, (Fraction(0), Fraction(1)))

    compatible_raw = raw_hyp.get("compatible")
    compatible: tuple[dict[str, Fraction], ...] | None = None
    if compatible_raw is not None:
        compatible = tuple(
            {str(k): _prob_fraction(v, f"compatible[{k}]") for k, v in row.items()}
            for row in compatible_raw
        )

    joined = join_worlds(snapshot, policy_ids, worlds, outcomes, member_weights, domains, compatible=compatible)

    mass_ranges_raw = raw_hyp.get("mass_ranges")
    mass_ranges: tuple[MassRange, ...] | None = None
    if mass_ranges_raw is not None:
        parsed_ranges: list[MassRange] = []
        for r_idx, mr in enumerate(mass_ranges_raw):
            if not isinstance(mr, Mapping):
                raise LiveDecisionError("invalid_mass_range", f"mass_ranges[{r_idx}] must be a mapping.")
            w_keys: list[WorldKey] = []
            for ref in mr.get("worlds") or ():
                if isinstance(ref, Mapping):
                    pair = (str(ref.get("member", "")), str(ref.get("draw", "")))
                    if pair not in world_key_by_draw:
                        raise LiveDecisionError("invalid_mass_range", f"Unknown world reference {pair}.")
                    w_keys.append(world_key_by_draw[pair])
                else:
                    ref_s = str(ref)
                    if ref_s not in world_key_by_id:
                        raise LiveDecisionError("invalid_mass_range", f"Unknown world ID '{ref_s}'.")
                    w_keys.append(world_key_by_id[ref_s])
            lo = _prob_fraction(mr.get("lower", 0), f"mass_ranges[{r_idx}].lower")
            hi = _prob_fraction(mr.get("upper", 1), f"mass_ranges[{r_idx}].upper")
            if lo > hi:
                raise LiveDecisionError("invalid_mass_range", f"mass_ranges[{r_idx}] has lower > upper.")
            parsed_ranges.append(MassRange(tuple(w_keys), lo, hi))
        mass_ranges = tuple(parsed_ranges)

    missing_mass = joined.unknown_weight()
    meta = {
        "worlds": len(worlds),
        "missing_mass": float(missing_mass),
        "missing_mass_exact": _frac_exact(missing_mass),
        "dropped_worlds_count": dropped_count,
        "reversal_draw": raw_hyp.get("reversal_draw"),
        "policy_missing_mass": {pid: float(joined.unknown_weight(pid)) for pid in policy_ids},
        "policy_missing_mass_exact": {pid: _frac_exact(joined.unknown_weight(pid)) for pid in policy_ids},
    }
    return Case(joined, burdens, mass_ranges), meta


def _build_case_from_event_success(
    event_success: Mapping[str, Any],
    *,
    mode: str,
    feasible_options: Sequence[Mapping[str, Any]],
) -> tuple[Case, dict[str, Any]]:
    """Bridge `v4_event_success` output directly into a `v4_margins.Case`."""
    if mode not in OBSERVING_MODES:
        raise LiveDecisionError("invalid_enum", f"Unsupported observing mode '{mode}'.")
    try:
        full_table: JointWorlds = build_mode_world_table(event_success, mode=mode, policy_prefix="")
    except EventSuccessError as exc:
        raise LiveDecisionError(exc.code, exc.message) from exc

    # Map feasible options onto their site_id outcome column in `full_table`.
    site_index = {s: i for i, s in enumerate(full_table.policies)}
    policy_ids = tuple(opt["policy_id"] for opt in feasible_options)
    for opt in feasible_options:
        if opt["site_id"] not in site_index:
            raise LiveDecisionError(
                "missing_site_in_event_success",
                f"Site '{opt['site_id']}' for policy '{opt['policy_id']}' is absent from event_success.",
            )

    worlds: list[World] = []
    outcomes: list[PolicyOutcome] = []
    burdens: dict[tuple[WorldKey, str], Burden] = {}
    member_weights: dict[str, Fraction] = {}
    domains: dict[str, tuple[Fraction, ...]] = {}
    domain_map = dict(full_table._domains)

    for jw in full_table.worlds:
        worlds.append(World(jw.key, jw.weight))
        member_weights[jw.key.member] = member_weights.get(jw.key.member, Fraction(0)) + jw.weight
        for opt in feasible_options:
            pid = opt["policy_id"]
            q = jw.qualities[site_index[opt["site_id"]]]
            if isinstance(q, Unknown):
                domains[q.name] = domain_map.get(q.name, (Fraction(0), Fraction(1)))
            outcomes.append(PolicyOutcome(jw.key, pid, q))
            burdens[(jw.key, pid)] = Burden(opt["drive_hours"], opt["wait_hours"])

    snapshot = str(event_success["evaluation_id"])
    joined = join_worlds(snapshot, policy_ids, worlds, outcomes, member_weights, domains)
    missing_mass = joined.unknown_weight()
    meta = {
        "worlds": len(worlds),
        "missing_mass": float(missing_mass),
        "missing_mass_exact": _frac_exact(missing_mass),
        "dropped_worlds_count": 0,
        "reversal_draw": None,
        "policy_missing_mass": {pid: float(joined.unknown_weight(pid)) for pid in policy_ids},
        "policy_missing_mass_exact": {pid: _frac_exact(joined.unknown_weight(pid)) for pid in policy_ids},
    }
    return Case(joined, burdens, None), meta


# ---------------------------------------------------------------------------
# Reversal threshold & simultaneous sampling allowance
# ---------------------------------------------------------------------------

def _compute_reversals(
    cases: Mapping[str, Case],
    hyp_meta: Mapping[str, Mapping[str, Any]],
    *,
    home: str,
    prices: Prices,
) -> list[dict[str, Any]]:
    reversals: list[dict[str, Any]] = []
    for model_id, case in cases.items():
        draw = hyp_meta[model_id].get("reversal_draw")
        rows = case.worlds.worlds
        if (
            draw is None
            or len(rows) != 2
            or len({row.key.member for row in rows}) != 1
            or any(isinstance(q, Unknown) for row in rows for q in row.qualities)
        ):
            continue
        group = tuple(row.key for row in rows if row.key.latent_draw == str(draw))
        if len(group) != 1:
            continue
        endpoints = [
            compare_margins({model_id: Case(case.worlds, case.burdens, (MassRange(group, w, w),))},
                            home=home, prices=prices)
            for w in (Fraction(0), Fraction(1))
        ]
        for pair, comp in endpoints[0].comparisons.items():
            a = comp.utility.low.value
            b = endpoints[1].comparisons[pair].utility.low.value
            if a != b:
                threshold = -a / (b - a)
                if 0 <= threshold <= 1:
                    reversals.append({
                        "case": model_id,
                        "candidate": pair[0],
                        "rival": pair[1],
                        "mass_at_tie": float(threshold),
                        "mass_at_tie_exact": _frac_exact(threshold),
                        "positive_above": bool(b > a),
                    })
    return reversals


def _evaluate_sampling_allowance(
    raw_sampling: Mapping[str, Any] | None,
    *,
    numerical_error: Fraction,
) -> tuple[Fraction, dict[str, Any] | None]:
    if raw_sampling is None:
        return Fraction(0), None
    if not isinstance(raw_sampling, Mapping):
        raise LiveDecisionError("invalid_sampling", "'sampling' must be a mapping or None.")
    design = str(raw_sampling.get("sampling_design", ""))
    replications = raw_sampling.get("replications")
    alpha = _prob_fraction(raw_sampling.get("alpha"), "sampling.alpha")
    raw_comps = raw_sampling.get("comparisons")
    if not isinstance(raw_comps, Sequence) or isinstance(raw_comps, (str, bytes)) or not raw_comps:
        raise LiveDecisionError("invalid_sampling", "'sampling.comparisons' must be a non-empty list.")
    payoff_ranges: list[PayoffRange] = []
    for idx, c in enumerate(raw_comps):
        if not isinstance(c, Mapping):
            raise LiveDecisionError("invalid_sampling", f"sampling.comparisons[{idx}] must be a mapping.")
        key_raw = c.get("key")
        if not isinstance(key_raw, (list, tuple)) or len(key_raw) != 4:
            raise LiveDecisionError("invalid_sampling", f"sampling.comparisons[{idx}].key must have 4 elements.")
        key = tuple(str(p) for p in key_raw)
        lo = _any_fraction(c.get("lower"), f"sampling.comparisons[{idx}].lower")
        hi = _any_fraction(c.get("upper"), f"sampling.comparisons[{idx}].upper")
        try:
            payoff_ranges.append(PayoffRange(key, lo, hi))
        except ValueError as exc:
            raise LiveDecisionError("invalid_sampling", str(exc)) from exc
    try:
        plan = SamplingPlan(tuple(payoff_ranges), replications, alpha, design)
    except ValueError as exc:
        raise LiveDecisionError("invalid_sampling", str(exc)) from exc

    raw_replicates = raw_sampling.get("replicates")
    if raw_replicates is not None:
        parsed_rows: list[dict[tuple[str, str, str, str], Fraction]] = []
        for r_idx, row in enumerate(raw_replicates):
            if not isinstance(row, Mapping):
                raise LiveDecisionError("invalid_sampling", f"sampling.replicates[{r_idx}] must be a mapping.")
            parsed_row: dict[tuple[str, str, str, str], Fraction] = {}
            for k, v in row.items():
                if isinstance(k, tuple) and len(k) == 4:
                    parsed_row[k] = _any_fraction(v, f"replicates[{r_idx}][{k}]")
                elif isinstance(k, str):
                    parts = tuple(k.split("|"))
                    if len(parts) != 4:
                        raise LiveDecisionError("invalid_sampling", f"Invalid replicate key '{k}'; use 'case|vertex|cand|rival'.")
                    parsed_row[parts] = _any_fraction(v, f"replicates[{r_idx}][{k}]")
                else:
                    raise LiveDecisionError("invalid_sampling", f"Invalid replicate key at index {r_idx}.")
            parsed_rows.append(parsed_row)
        try:
            estimates = evaluate_sample(plan, parsed_rows, numerical_error=numerical_error)
        except ValueError as exc:
            raise LiveDecisionError("invalid_sampling", str(exc)) from exc
        sim_allowance = max(est.simulation_allowance for est in estimates.values())
        return sim_allowance, {
            "sampling_design": design,
            "replications": replications,
            "comparisons_count": len(payoff_ranges),
            "alpha": float(alpha),
            "alpha_exact": _frac_exact(alpha),
            "simulation_allowance": float(sim_allowance),
            "simulation_allowance_exact": _frac_exact(sim_allowance),
            "source": "evaluate_sample",
        }
    else:
        # Compute pure exact Hoeffding simultaneous allowance from the declared SamplingPlan.
        from .v4_error import _simultaneous_factor

        factor = _simultaneous_factor(plan)
        sim_allowance = max((entry.upper - entry.lower) * factor for entry in plan.comparisons)
        return sim_allowance, {
            "sampling_design": design,
            "replications": replications,
            "comparisons_count": len(payoff_ranges),
            "alpha": float(alpha),
            "alpha_exact": _frac_exact(alpha),
            "simulation_allowance": float(sim_allowance),
            "simulation_allowance_exact": _frac_exact(sim_allowance),
            "source": "hoeffding_simultaneous_factor",
        }


# ---------------------------------------------------------------------------
# Public `#751` opening reversal builder (runs through the exact same engine)
# ---------------------------------------------------------------------------

def build_751_opening_request(
    *,
    late_lower: Fraction | float | str = Fraction(0),
    late_upper: Fraction | float | str = Fraction(1),
    switch_hurdle: Fraction | float | str = Fraction(15, 100),
    preferred_drive_hours: Fraction | float | str = Fraction(1),
    drive_price: Fraction | float | str = Fraction(8, 100),
    excess_price: Fraction | float | str = Fraction(0),
    with_sampling_control: bool = False,
    access_status: str = "verified_open",
) -> dict[str, Any]:
    """Build the exact Discussion #682 / #751 opening-reversal replay request.

    Uses the St. John's (`home`) vs. Whitbourne (`drive`) synthetic strip paths:
    - `early`: gap 9–21 min -> home 12 min (PASS=1), drive 0 min (FAIL=0)
    - `late`:  gap 39–51 min -> home 0 min (FAIL=0), drive 12 min (PASS=1)
    - `drive` round-trip = 1.0 h (1800s out + 1800s back), `drive_price = 0.08`
    - Unknown late weights `[0, 1]` -> `Drive - Home = [-1.08, +0.92]`, tie `0.54`
    - Stipulated late weights `[0.60, 0.80]` -> `[+0.12, +0.52]` (fails `0.15` hurdle)
    - Hoeffding control (4 contrasts, width 2, alpha=0.05, N=500) -> `0.1323937557...`
    """
    lo = _prob_fraction(late_lower, "late_lower")
    hi = _prob_fraction(late_upper, "late_upper")
    pref = _nonneg_fraction(preferred_drive_hours, "preferred_drive_hours")
    d_price = _nonneg_fraction(drive_price, "drive_price")
    e_price = _nonneg_fraction(excess_price, "excess_price")
    hurdle = _nonneg_fraction(switch_hurdle, "switch_hurdle")

    req: dict[str, Any] = {
        "decision_cutoff_utc": "2027-01-11T00:00:00Z",
        "as_of_utc": "2027-01-11T00:00:00Z",
        "common_window": {
            "start_utc": "2027-01-11T01:00:00Z",
            "end_utc": "2027-01-11T02:00:00Z",
        },
        "home_policy_id": "home",
        "evidence_kind": "simulation",
        "plan_mode": "simulation",
        "path_models": ["stationary"],
        "prices": {
            "preferred_drive_hours": _frac_exact(pref),
            "drive": _frac_exact(d_price),
            "excess": _frac_exact(e_price),
            "wait": "0",
            "regret": "0",
        },
        "switch_hurdle": _frac_exact(hurdle),
        "options": [
            {
                "policy_id": "home",
                "site_id": "st-johns",
                "kind": "stay",
                "outbound_seconds": 0,
                "return_seconds": 0,
                "wait_seconds": 0,
                "setup_seconds": 60,
                "packup_seconds": 60,
                "depart_utc": "2027-01-11T01:04:00Z",
                "return_deadline_utc": "2027-01-11T02:30:00Z",
                "access_status": "verified_open",
                "evidence_kind": "simulation",
            },
            {
                "policy_id": "drive",
                "site_id": "whitbourne",
                "kind": "drive",
                "outbound_seconds": 1800,
                "return_seconds": 1800,
                "wait_seconds": 0,
                "setup_seconds": 60,
                "packup_seconds": 60,
                "max_outbound_drive_seconds": 3600,
                "depart_utc": "2027-01-11T00:30:00Z",
                "return_deadline_utc": "2027-01-11T02:45:00Z",
                "access_status": access_status,
                "evidence_kind": "simulation",
            },
        ],
        "hypotheses": {
            "stationary": {
                "member_weights": {"fixture-member": "1"},
                "reversal_draw": "late",
                "worlds": [
                    {
                        "member": "fixture-member",
                        "draw": "early",
                        "weight": "1/2",
                        "outcomes": {"home": "1", "drive": "0"},
                    },
                    {
                        "member": "fixture-member",
                        "draw": "late",
                        "weight": "1/2",
                        "outcomes": {"home": "0", "drive": "1"},
                    },
                ],
                "mass_ranges": [
                    {"worlds": ["late"], "lower": _frac_exact(lo), "upper": _frac_exact(hi)},
                ],
            }
        },
    }

    if with_sampling_control:
        # Exact Discussion #682 Hoeffding control: 4 comparisons, payoff width 2, alpha=1/20, N=500.
        excess = max(Fraction(0), Fraction(1) - pref)
        drive_cost = d_price + e_price * excess
        lo_val = lo * (Fraction(1) - drive_cost) + (Fraction(1) - lo) * (-Fraction(1) - drive_cost)
        hi_val = hi * (Fraction(1) - drive_cost) + (Fraction(1) - hi) * (-Fraction(1) - drive_cost)
        comp_defs = (
            ("stationary", "lower", "drive", "home", lo_val, Fraction(-1) - drive_cost, Fraction(1) - drive_cost),
            ("stationary", "lower", "home", "drive", -lo_val, Fraction(-1) + drive_cost, Fraction(1) + drive_cost),
            ("stationary", "upper", "drive", "home", hi_val, Fraction(-1) - drive_cost, Fraction(1) - drive_cost),
            ("stationary", "upper", "home", "drive", -hi_val, Fraction(-1) + drive_cost, Fraction(1) + drive_cost),
        )
        comparisons = [
            {"key": [c, v, left, right], "lower": _frac_exact(r_lo), "upper": _frac_exact(r_hi)}
            for c, v, left, right, _, r_lo, r_hi in comp_defs
        ]
        row = {f"{c}|{v}|{left}|{right}": _frac_exact(val) for c, v, left, right, val, _, _ in comp_defs}
        req["sampling"] = {
            "sampling_design": FIXED_SUITE,
            "replications": 500,
            "alpha": "1/20",
            "comparisons": comparisons,
            "replicates": [row] * 500,
        }
    return req


# ---------------------------------------------------------------------------
# Core live V4 decision evaluator
# ---------------------------------------------------------------------------

def _total_completion_count(worlds: JointWorlds, *, limit: int = MAX_COMPLETIONS) -> int:
    """Count total joint unknown completions, short-circuiting once past ``limit``."""
    if worlds._compatible is not None:
        return len(worlds._compatible)
    count = 1
    for _, domain in worlds._domains:
        count *= len(domain)
        if count > limit:
            return count
    return count


def _decompose_world_components(
    worlds: JointWorlds,
) -> tuple[list[int], list[tuple[list[int], tuple[str, ...]]]]:
    """Partition worlds into deterministic worlds and connected unknown components.

    Two worlds belong to the same connected component iff they share an unknown
    token (transitively). When ``worlds._compatible is None``, unknown domains
    across distinct components are mathematically independent, so exact global
    min/max expected metrics, component deltas, quality gain/loss, and paired
    utility margins (including within-world regret) equal the sum of the exact
    per-component minima and maxima.
    """
    n_worlds = len(worlds.worlds)
    parent = list(range(n_worlds))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    domain_order = {name: idx for idx, (name, _) in enumerate(worlds._domains)}
    owner: dict[str, int] = {}
    world_unknowns: list[tuple[str, ...]] = []
    det_worlds: list[int] = []
    for idx, world in enumerate(worlds.worlds):
        u_names = tuple(dict.fromkeys(q.name for q in world.qualities if isinstance(q, Unknown)))
        world_unknowns.append(u_names)
        if not u_names:
            det_worlds.append(idx)
            continue
        for name in u_names:
            if name in owner:
                union(idx, owner[name])
            else:
                owner[name] = idx

    grouped_worlds: dict[int, list[int]] = {}
    grouped_names: dict[int, set[str]] = {}
    for idx, u_names in enumerate(world_unknowns):
        if not u_names:
            continue
        root = find(idx)
        grouped_worlds.setdefault(root, []).append(idx)
        grouped_names.setdefault(root, set()).update(u_names)

    comp_worlds: list[tuple[list[int], tuple[str, ...]]] = []
    for root in sorted(grouped_worlds):
        ordered_names = tuple(sorted(grouped_names[root], key=lambda n: domain_order[n]))
        comp_worlds.append((grouped_worlds[root], ordered_names))
    return det_worlds, comp_worlds


def _completion_count(worlds: JointWorlds, *, limit: int = MAX_COMPLETIONS) -> int:
    """Count the largest coupled unknown completion space, short-circuiting past ``limit``.

    For ``worlds._compatible is not None``, returns the explicit coupled table size.
    For independent unknown domains (``_compatible is None``), returns the largest
    connected component's Cartesian product size so separable 64-member ensembles
    solve in exact O(N) linear time instead of hitting a global 2^u cap.
    """
    if worlds._compatible is not None:
        return len(worlds._compatible)
    domain_map = dict(worlds._domains)
    _, comp_worlds = _decompose_world_components(worlds)
    worst = 1
    for _, u_names in comp_worlds:
        count = 1
        for name in u_names:
            count *= len(domain_map[name])
            if count > limit:
                return count
        if count > worst:
            worst = count
    return worst


def _record_bound(bounds_map: dict[str, Bounds], name: str, value: Fraction, witness: Witness) -> None:
    if name in bounds_map:
        bounds_map[name].record(value, witness)
    else:
        endpoint = Endpoint(value, witness)
        bounds_map[name] = Bounds(endpoint, endpoint)


def _extend_bound(bounds: Bounds | None, value: Fraction, witness: Witness) -> Bounds:
    if bounds is None:
        endpoint = Endpoint(value, witness)
        return Bounds(endpoint, endpoint)
    bounds.record(value, witness)
    return bounds


def _evaluate_case_vertex_components(
    result: Result,
    label: str,
    case: Case,
    burdens: Mapping[tuple[WorldKey, str], tuple[Fraction, Fraction]],
    vertex: tuple[Fraction, ...],
    preferred: Fraction,
    costs: tuple[Fraction, Fraction, Fraction, Fraction] | None,
    home: str,
    det_worlds: list[int],
    comp_worlds: list[tuple[list[int], tuple[str, ...]]],
    domain_map: Mapping[str, tuple[Fraction, ...]],
) -> None:
    """Compute exact per-vertex min/max bounds via connected-component separability."""
    zero = Fraction(0)
    jw_list = case.worlds.worlds
    policies = case.worlds.policies
    n_policies = len(policies)
    sorted_policies = sorted(policies)
    home_index = policies.index(home)
    keys = tuple(w.key for w in jw_list)
    weights_tuple = tuple(zip(keys, vertex))
    pairs = tuple(permutations(sorted_policies, 2))
    n_pairs = len(pairs)
    pair_indices = tuple((policies.index(left), policies.index(right)) for left, right in pairs)
    all_u_names = tuple(name for name, _ in case.worlds._domains)
    default_assign = {name: domain_map[name][0] for name in all_u_names}
    default_witness = Witness(label, tuple((name, default_assign[name]) for name in all_u_names), weights_tuple)

    # Precompute constant per-world, per-policy burdens (drive, excess, wait).
    drive_vals = [
        [burdens[(jw.key, p)][0] for p in policies]
        for jw in jw_list
    ]
    excess_vals = [
        [max(zero, drive_vals[i][p_idx] - preferred) for p_idx in range(n_policies)]
        for i in range(len(jw_list))
    ]
    wait_vals = [
        [burdens[(jw.key, p)][1] for p in policies]
        for jw in jw_list
    ]

    # Exact constant expected burdens (drive, excess, wait) & maximum drive hours.
    const_exp = [[zero, zero, zero] for _ in range(n_policies)]
    for p_idx, policy in enumerate(policies):
        longest: Fraction | None = None
        for i, w_val in enumerate(vertex):
            if w_val:
                d_v = drive_vals[i][p_idx]
                const_exp[p_idx][0] += w_val * d_v
                const_exp[p_idx][1] += w_val * excess_vals[i][p_idx]
                const_exp[p_idx][2] += w_val * wait_vals[i][p_idx]
                if longest is None or d_v > longest:
                    longest = d_v
        if longest is not None and (policy not in result.maximum_drive or longest > result.maximum_drive[policy].value):
            result.maximum_drive[policy] = Endpoint(longest, default_witness)
        for m_offset, metric in enumerate(METRICS[1:4]):
            _record_bound(result.expected[policy], metric, const_exp[p_idx][m_offset], default_witness)

    const_pair_burden = [zero] * n_pairs
    for pr_idx, ((left, right), (l_idx, r_idx)) in enumerate(zip(pairs, pair_indices)):
        comp = result.comparisons[(left, right)]
        dd = const_exp[l_idx][0] - const_exp[r_idx][0]
        de = const_exp[l_idx][1] - const_exp[r_idx][1]
        dw = const_exp[l_idx][2] - const_exp[r_idx][2]
        _record_bound(comp.components, "drive", dd, default_witness)
        _record_bound(comp.components, "excess", de, default_witness)
        _record_bound(comp.components, "wait", dw, default_witness)
        if costs is not None:
            const_pair_burden[pr_idx] = costs[0] * dd + costs[1] * de + costs[2] * dw

    # Base sums from deterministic worlds (no unknown tokens).
    exp_q_lo = [zero] * n_policies
    exp_q_hi = [zero] * n_policies
    exp_r_lo = [zero] * n_policies
    exp_r_hi = [zero] * n_policies
    cmp_dq_lo = [zero] * n_pairs
    cmp_dq_hi = [zero] * n_pairs
    cmp_dr_lo = [zero] * n_pairs
    cmp_dr_hi = [zero] * n_pairs
    cmp_gain_lo = [zero] * n_pairs
    cmp_gain_hi = [zero] * n_pairs
    cmp_loss_lo = [zero] * n_pairs
    cmp_loss_hi = [zero] * n_pairs
    cmp_uvar_lo = [zero] * n_pairs
    cmp_uvar_hi = [zero] * n_pairs
    c_regret = costs[3] if costs is not None else zero

    for i in det_worlds:
        w_val = vertex[i]
        if not w_val:
            continue
        quals = jw_list[i].qualities
        h_q = quals[home_index]
        regs = [max(zero, h_q - q) for q in quals]
        for p_idx in range(n_policies):
            wq = w_val * quals[p_idx]
            wr = w_val * regs[p_idx]
            exp_q_lo[p_idx] += wq
            exp_q_hi[p_idx] += wq
            exp_r_lo[p_idx] += wr
            exp_r_hi[p_idx] += wr
        for pr_idx, (l_idx, r_idx) in enumerate(pair_indices):
            diff_q = quals[l_idx] - quals[r_idx]
            diff_r = regs[l_idx] - regs[r_idx]
            wdq = w_val * diff_q
            wdr = w_val * diff_r
            cmp_dq_lo[pr_idx] += wdq
            cmp_dq_hi[pr_idx] += wdq
            cmp_dr_lo[pr_idx] += wdr
            cmp_dr_hi[pr_idx] += wdr
            if diff_q > 0:
                wg = w_val * diff_q
                cmp_gain_lo[pr_idx] += wg
                cmp_gain_hi[pr_idx] += wg
            elif diff_q < 0:
                wl = -w_val * diff_q
                cmp_loss_lo[pr_idx] += wl
                cmp_loss_hi[pr_idx] += wl
            if costs is not None:
                wu = wdq - c_regret * wdr
                cmp_uvar_lo[pr_idx] += wu
                cmp_uvar_hi[pr_idx] += wu

    # Track attaining global assignments for every separable bound.
    a_exp_q_lo = [dict(default_assign) for _ in range(n_policies)]
    a_exp_q_hi = [dict(default_assign) for _ in range(n_policies)]
    a_exp_r_lo = [dict(default_assign) for _ in range(n_policies)]
    a_exp_r_hi = [dict(default_assign) for _ in range(n_policies)]
    a_cmp_dq_lo = [dict(default_assign) for _ in range(n_pairs)]
    a_cmp_dq_hi = [dict(default_assign) for _ in range(n_pairs)]
    a_cmp_dr_lo = [dict(default_assign) for _ in range(n_pairs)]
    a_cmp_dr_hi = [dict(default_assign) for _ in range(n_pairs)]
    a_cmp_gain_lo = [dict(default_assign) for _ in range(n_pairs)]
    a_cmp_gain_hi = [dict(default_assign) for _ in range(n_pairs)]
    a_cmp_loss_lo = [dict(default_assign) for _ in range(n_pairs)]
    a_cmp_loss_hi = [dict(default_assign) for _ in range(n_pairs)]
    a_cmp_uvar_lo = [dict(default_assign) for _ in range(n_pairs)]
    a_cmp_uvar_hi = [dict(default_assign) for _ in range(n_pairs)]

    # Solve each connected unknown component exactly and additively.
    for w_indices, u_names in comp_worlds:
        active_indices = [i for i in w_indices if vertex[i]]
        if not active_indices:
            continue
        domains = tuple(domain_map[name] for name in u_names)
        c_exp_q_lo: list[Fraction] | None = None
        c_exp_q_hi: list[Fraction] = []
        c_exp_r_lo: list[Fraction] = []
        c_exp_r_hi: list[Fraction] = []
        c_dq_lo: list[Fraction] = []
        c_dq_hi: list[Fraction] = []
        c_dr_lo: list[Fraction] = []
        c_dr_hi: list[Fraction] = []
        c_g_lo: list[Fraction] = []
        c_g_hi: list[Fraction] = []
        c_l_lo: list[Fraction] = []
        c_l_hi: list[Fraction] = []
        c_u_lo: list[Fraction] = []
        c_u_hi: list[Fraction] = []

        c_a_eq_lo: list[tuple[Fraction, ...]] = []
        c_a_eq_hi: list[tuple[Fraction, ...]] = []
        c_a_er_lo: list[tuple[Fraction, ...]] = []
        c_a_er_hi: list[tuple[Fraction, ...]] = []
        c_a_dq_lo: list[tuple[Fraction, ...]] = []
        c_a_dq_hi: list[tuple[Fraction, ...]] = []
        c_a_dr_lo: list[tuple[Fraction, ...]] = []
        c_a_dr_hi: list[tuple[Fraction, ...]] = []
        c_a_g_lo: list[tuple[Fraction, ...]] = []
        c_a_g_hi: list[tuple[Fraction, ...]] = []
        c_a_l_lo: list[tuple[Fraction, ...]] = []
        c_a_l_hi: list[tuple[Fraction, ...]] = []
        c_a_u_lo: list[tuple[Fraction, ...]] = []
        c_a_u_hi: list[tuple[Fraction, ...]] = []

        for combo in product(*domains):
            resolved = dict(zip(u_names, combo))
            loc_q = [zero] * n_policies
            loc_r = [zero] * n_policies
            loc_dq = [zero] * n_pairs
            loc_dr = [zero] * n_pairs
            loc_g = [zero] * n_pairs
            loc_l = [zero] * n_pairs
            loc_u = [zero] * n_pairs
            for i in active_indices:
                w_val = vertex[i]
                quals = [
                    resolved[q.name] if isinstance(q, Unknown) else q
                    for q in jw_list[i].qualities
                ]
                h_q = quals[home_index]
                regs = [max(zero, h_q - q) for q in quals]
                for p_idx in range(n_policies):
                    loc_q[p_idx] += w_val * quals[p_idx]
                    loc_r[p_idx] += w_val * regs[p_idx]
                for pr_idx, (l_idx, r_idx) in enumerate(pair_indices):
                    diff_q = quals[l_idx] - quals[r_idx]
                    diff_r = regs[l_idx] - regs[r_idx]
                    wdq = w_val * diff_q
                    wdr = w_val * diff_r
                    loc_dq[pr_idx] += wdq
                    loc_dr[pr_idx] += wdr
                    if diff_q > 0:
                        loc_g[pr_idx] += w_val * diff_q
                    elif diff_q < 0:
                        loc_l[pr_idx] += -w_val * diff_q
                    if costs is not None:
                        loc_u[pr_idx] += wdq - c_regret * wdr

            if c_exp_q_lo is None:
                c_exp_q_lo = list(loc_q)
                c_exp_q_hi = list(loc_q)
                c_exp_r_lo = list(loc_r)
                c_exp_r_hi = list(loc_r)
                c_dq_lo = list(loc_dq)
                c_dq_hi = list(loc_dq)
                c_dr_lo = list(loc_dr)
                c_dr_hi = list(loc_dr)
                c_g_lo = list(loc_g)
                c_g_hi = list(loc_g)
                c_l_lo = list(loc_l)
                c_l_hi = list(loc_l)
                c_u_lo = list(loc_u)
                c_u_hi = list(loc_u)
                c_a_eq_lo = [combo] * n_policies
                c_a_eq_hi = [combo] * n_policies
                c_a_er_lo = [combo] * n_policies
                c_a_er_hi = [combo] * n_policies
                c_a_dq_lo = [combo] * n_pairs
                c_a_dq_hi = [combo] * n_pairs
                c_a_dr_lo = [combo] * n_pairs
                c_a_dr_hi = [combo] * n_pairs
                c_a_g_lo = [combo] * n_pairs
                c_a_g_hi = [combo] * n_pairs
                c_a_l_lo = [combo] * n_pairs
                c_a_l_hi = [combo] * n_pairs
                c_a_u_lo = [combo] * n_pairs
                c_a_u_hi = [combo] * n_pairs
            else:
                for p_idx in range(n_policies):
                    vq = loc_q[p_idx]
                    vr = loc_r[p_idx]
                    if vq < c_exp_q_lo[p_idx]:
                        c_exp_q_lo[p_idx] = vq
                        c_a_eq_lo[p_idx] = combo
                    if vq > c_exp_q_hi[p_idx]:
                        c_exp_q_hi[p_idx] = vq
                        c_a_eq_hi[p_idx] = combo
                    if vr < c_exp_r_lo[p_idx]:
                        c_exp_r_lo[p_idx] = vr
                        c_a_er_lo[p_idx] = combo
                    if vr > c_exp_r_hi[p_idx]:
                        c_exp_r_hi[p_idx] = vr
                        c_a_er_hi[p_idx] = combo
                for pr_idx in range(n_pairs):
                    vdq = loc_dq[pr_idx]
                    vdr = loc_dr[pr_idx]
                    vg = loc_g[pr_idx]
                    vl = loc_l[pr_idx]
                    if vdq < c_dq_lo[pr_idx]:
                        c_dq_lo[pr_idx] = vdq
                        c_a_dq_lo[pr_idx] = combo
                    if vdq > c_dq_hi[pr_idx]:
                        c_dq_hi[pr_idx] = vdq
                        c_a_dq_hi[pr_idx] = combo
                    if vdr < c_dr_lo[pr_idx]:
                        c_dr_lo[pr_idx] = vdr
                        c_a_dr_lo[pr_idx] = combo
                    if vdr > c_dr_hi[pr_idx]:
                        c_dr_hi[pr_idx] = vdr
                        c_a_dr_hi[pr_idx] = combo
                    if vg < c_g_lo[pr_idx]:
                        c_g_lo[pr_idx] = vg
                        c_a_g_lo[pr_idx] = combo
                    if vg > c_g_hi[pr_idx]:
                        c_g_hi[pr_idx] = vg
                        c_a_g_hi[pr_idx] = combo
                    if vl < c_l_lo[pr_idx]:
                        c_l_lo[pr_idx] = vl
                        c_a_l_lo[pr_idx] = combo
                    if vl > c_l_hi[pr_idx]:
                        c_l_hi[pr_idx] = vl
                        c_a_l_hi[pr_idx] = combo
                    if costs is not None:
                        vu = loc_u[pr_idx]
                        if vu < c_u_lo[pr_idx]:
                            c_u_lo[pr_idx] = vu
                            c_a_u_lo[pr_idx] = combo
                        if vu > c_u_hi[pr_idx]:
                            c_u_hi[pr_idx] = vu
                            c_a_u_hi[pr_idx] = combo

        assert c_exp_q_lo is not None
        for p_idx in range(n_policies):
            exp_q_lo[p_idx] += c_exp_q_lo[p_idx]
            exp_q_hi[p_idx] += c_exp_q_hi[p_idx]
            exp_r_lo[p_idx] += c_exp_r_lo[p_idx]
            exp_r_hi[p_idx] += c_exp_r_hi[p_idx]
            for name, val in zip(u_names, c_a_eq_lo[p_idx]):
                a_exp_q_lo[p_idx][name] = val
            for name, val in zip(u_names, c_a_eq_hi[p_idx]):
                a_exp_q_hi[p_idx][name] = val
            for name, val in zip(u_names, c_a_er_lo[p_idx]):
                a_exp_r_lo[p_idx][name] = val
            for name, val in zip(u_names, c_a_er_hi[p_idx]):
                a_exp_r_hi[p_idx][name] = val
        for pr_idx in range(n_pairs):
            cmp_dq_lo[pr_idx] += c_dq_lo[pr_idx]
            cmp_dq_hi[pr_idx] += c_dq_hi[pr_idx]
            cmp_dr_lo[pr_idx] += c_dr_lo[pr_idx]
            cmp_dr_hi[pr_idx] += c_dr_hi[pr_idx]
            cmp_gain_lo[pr_idx] += c_g_lo[pr_idx]
            cmp_gain_hi[pr_idx] += c_g_hi[pr_idx]
            cmp_loss_lo[pr_idx] += c_l_lo[pr_idx]
            cmp_loss_hi[pr_idx] += c_l_hi[pr_idx]
            for name, val in zip(u_names, c_a_dq_lo[pr_idx]):
                a_cmp_dq_lo[pr_idx][name] = val
            for name, val in zip(u_names, c_a_dq_hi[pr_idx]):
                a_cmp_dq_hi[pr_idx][name] = val
            for name, val in zip(u_names, c_a_dr_lo[pr_idx]):
                a_cmp_dr_lo[pr_idx][name] = val
            for name, val in zip(u_names, c_a_dr_hi[pr_idx]):
                a_cmp_dr_hi[pr_idx][name] = val
            for name, val in zip(u_names, c_a_g_lo[pr_idx]):
                a_cmp_gain_lo[pr_idx][name] = val
            for name, val in zip(u_names, c_a_g_hi[pr_idx]):
                a_cmp_gain_hi[pr_idx][name] = val
            for name, val in zip(u_names, c_a_l_lo[pr_idx]):
                a_cmp_loss_lo[pr_idx][name] = val
            for name, val in zip(u_names, c_a_l_hi[pr_idx]):
                a_cmp_loss_hi[pr_idx][name] = val
            if costs is not None:
                cmp_uvar_lo[pr_idx] += c_u_lo[pr_idx]
                cmp_uvar_hi[pr_idx] += c_u_hi[pr_idx]
                for name, val in zip(u_names, c_a_u_lo[pr_idx]):
                    a_cmp_uvar_lo[pr_idx][name] = val
                for name, val in zip(u_names, c_a_u_hi[pr_idx]):
                    a_cmp_uvar_hi[pr_idx][name] = val

    def _make_witness(assign_map: Mapping[str, Fraction]) -> Witness:
        return Witness(label, tuple((name, assign_map[name]) for name in all_u_names), weights_tuple)

    for p_idx, policy in enumerate(policies):
        _record_bound(result.expected[policy], "quality", exp_q_lo[p_idx], _make_witness(a_exp_q_lo[p_idx]))
        _record_bound(result.expected[policy], "quality", exp_q_hi[p_idx], _make_witness(a_exp_q_hi[p_idx]))
        _record_bound(result.expected[policy], "regret", exp_r_lo[p_idx], _make_witness(a_exp_r_lo[p_idx]))
        _record_bound(result.expected[policy], "regret", exp_r_hi[p_idx], _make_witness(a_exp_r_hi[p_idx]))

    for pr_idx, (left, right) in enumerate(pairs):
        comp = result.comparisons[(left, right)]
        _record_bound(comp.components, "quality", cmp_dq_lo[pr_idx], _make_witness(a_cmp_dq_lo[pr_idx]))
        _record_bound(comp.components, "quality", cmp_dq_hi[pr_idx], _make_witness(a_cmp_dq_hi[pr_idx]))
        _record_bound(comp.components, "regret", cmp_dr_lo[pr_idx], _make_witness(a_cmp_dr_lo[pr_idx]))
        _record_bound(comp.components, "regret", cmp_dr_hi[pr_idx], _make_witness(a_cmp_dr_hi[pr_idx]))
        comp.quality_gain = _extend_bound(comp.quality_gain, cmp_gain_lo[pr_idx], _make_witness(a_cmp_gain_lo[pr_idx]))
        comp.quality_gain = _extend_bound(comp.quality_gain, cmp_gain_hi[pr_idx], _make_witness(a_cmp_gain_hi[pr_idx]))
        comp.quality_loss = _extend_bound(comp.quality_loss, cmp_loss_lo[pr_idx], _make_witness(a_cmp_loss_lo[pr_idx]))
        comp.quality_loss = _extend_bound(comp.quality_loss, cmp_loss_hi[pr_idx], _make_witness(a_cmp_loss_hi[pr_idx]))
        if costs is not None:
            u_lo = cmp_uvar_lo[pr_idx] - const_pair_burden[pr_idx]
            u_hi = cmp_uvar_hi[pr_idx] - const_pair_burden[pr_idx]
            w_lo = _make_witness(a_cmp_uvar_lo[pr_idx])
            w_hi = _make_witness(a_cmp_uvar_hi[pr_idx])
            comp.utility = _extend_bound(comp.utility, u_lo, w_lo)
            comp.utility = _extend_bound(comp.utility, u_hi, w_hi)
            if comp.tie_at_vertex is None:
                if u_lo == 0:
                    comp.tie_at_vertex = w_lo
                elif u_hi == 0:
                    comp.tie_at_vertex = w_hi


def _compare_margins_component_linear(
    cases: Mapping[str, Case],
    *,
    home: str,
    prices: Prices | None = None,
    preferred_drive: Fraction = Fraction(0),
    switch_hurdle: Fraction = Fraction(0),
    error_allowance: Fraction = Fraction(0),
    unresolved: tuple[str, ...] = (),
    _allow_small_coupled: bool = False,
) -> Result:
    """Exact component-decomposed O(N) linear interval-margin solver for V4 live decisions.

    Produces mathematically identical exact ``Fraction`` bounds, Pareto frontier,
    winner, limiting rival, adjusted margin, hurdle check, and abstention status
    as ``v4_margins.compare_margins`` for any cases with ``worlds._compatible is None``.
    """
    if not cases:
        return Result("abstain", reason="no declared cases")

    hurdle = _nonneg_fraction(switch_hurdle, "switch hurdle")
    allowance = _nonneg_fraction(error_allowance, "error allowance")
    preferred = _nonneg_fraction(preferred_drive, "preferred drive")
    costs: tuple[Fraction, Fraction, Fraction, Fraction] | None = None
    if prices is not None:
        preferred = _nonneg_fraction(prices.preferred_drive, "priced preferred drive")
        costs = tuple(_nonneg_fraction(getattr(prices, metric), f"{metric} price") for metric in METRICS[1:])

    prepared: dict[str, tuple[Case, dict[tuple[WorldKey, str], tuple[Fraction, Fraction]]]] = {}
    policies: tuple[str, ...] = ()
    signature: tuple[frozenset[str], str] | None = None
    for label, case in cases.items():
        if case.worlds._compatible is not None and not _allow_small_coupled:
            raise ValueError(f"case '{label}' has coupled _compatible constraints")
        if case.worlds._compatible is not None and len(case.worlds._compatible) > MAX_COMPLETIONS:
            raise ValueError(f"case '{label}' coupled _compatible table exceeds MAX_COMPLETIONS={MAX_COMPLETIONS}")
        policies = case.worlds.policies
        worlds = case.worlds.worlds
        if not worlds or home not in policies:
            raise ValueError("cases need joined worlds and the home policy")
        current = (frozenset(policies), worlds[0].key.snapshot)
        if signature is not None and signature != current:
            raise ValueError("all cases must cover the same snapshot and policies")
        signature = current
        burdens = {
            key: (_nonneg_fraction(b.drive, "drive hours"), _nonneg_fraction(b.wait, "wait hours"))
            for key, b in case.burdens.items()
        }
        prepared[label] = (case, burdens)

    if set(unresolved) & set(policies):
        raise ValueError("unresolved alternatives overlap complete policies")

    result = Result(
        "trade-offs" if costs is None else "abstain",
        comparisons={pair: Comparison() for pair in permutations(sorted(policies), 2)},
        expected={policy: {} for policy in sorted(policies)},
    )
    for label, (case, burdens) in prepared.items():
        try:
            vertices = _weights(case.worlds.worlds, case.mass_ranges)
        except _WeightBudget:
            return Result("abstain", reason=f"weight enumeration budget exceeded in {label}")
        if not vertices:
            return Result("abstain", reason=f"inconsistent weight constraints in {label}")
        if case.worlds._compatible is not None:
            _evaluate_exhaustive(result, label, case, burdens, vertices, preferred, costs, home)
        else:
            det_worlds, comp_worlds = _decompose_world_components(case.worlds)
            domain_map = dict(case.worlds._domains)
            for vertex in vertices:
                _evaluate_case_vertex_components(
                    result,
                    label,
                    case,
                    burdens,
                    vertex,
                    preferred,
                    costs,
                    home,
                    det_worlds,
                    comp_worlds,
                    domain_map,
                )

    result.frontier = tuple(
        policy for policy in result.expected
        if not any(
            right == policy and _dominates(comparison)
            for (_, right), comparison in result.comparisons.items()
        )
    )
    if unresolved:
        result.status = "abstain"
        result.reason = "unresolved alternatives: " + ", ".join(unresolved)
    elif costs is not None:
        for policy in result.expected:
            rivals = [
                (right, comparison.utility.low.value - allowance)
                for (left, right), comparison in result.comparisons.items()
                if left == policy
            ]
            if rivals:
                rival, margin = min(rivals, key=lambda entry: entry[1])
                if margin > 0:
                    result.status = "conditional-winner"
                    result.winner, result.limiting_rival, result.adjusted_margin = policy, rival, margin
                    if policy != home:
                        lower = result.comparisons[policy, home].utility.low.value - allowance
                        result.clears_switch_hurdle = lower >= hurdle
                    return result
        result.reason = "no strict positive adjusted margin against every rival"
    return result


def _compare_margins_exact(
    cases: Mapping[str, Case],
    *,
    home: str,
    prices: Prices | None = None,
    switch_hurdle: Fraction = Fraction(0),
    error_allowance: Fraction = Fraction(0),
    unresolved: tuple[str, ...] = (),
) -> Result:
    """Use exact exhaustive enumeration when small or coupled, else O(N) component bounds."""
    use_exhaustive = all(
        case.worlds._compatible is not None
        or _total_completion_count(case.worlds) <= MAX_COMPLETIONS
        for case in cases.values()
    )
    if use_exhaustive:
        if not unresolved and error_allowance == 0:
            return compare_margins(cases, home=home, prices=prices, switch_hurdle=switch_hurdle)
        return evaluate_exact(
            cases,
            home=home,
            prices=prices,
            switch_hurdle=switch_hurdle,
            numerical_error=error_allowance,
            unresolved=unresolved,
        ).margins
    return _compare_margins_component_linear(
        cases,
        home=home,
        prices=prices,
        switch_hurdle=switch_hurdle,
        error_allowance=error_allowance,
        unresolved=unresolved,
        _allow_small_coupled=True,
    )


def _empty_envelope(
    *,
    status: str,
    cutoff_dt: datetime,
    as_of_dt: datetime,
    window_start_dt: datetime,
    window_end_dt: datetime,
    prices: Prices,
    switch_hurdle: Fraction,
    path_models: Sequence[str],
    reasons: list[str],
    pivotal_kind: str,
    pivotal_detail: str,
    excluded_alts: list[dict[str, Any]],
    unresolved_alts: list[dict[str, Any]],
    weather_schedule_state: str | None,
    weather_schedule_summary: dict[str, Any] | None,
    routing_summary: dict[str, Any] | None,
    evidence_separation: dict[str, Any],
    plan_mode: str,
    missing_models: list[str] | None = None,
    numerical_allowance: Fraction = Fraction(0),
    sampling_allowance: Fraction = Fraction(0),
    sampling_summary: dict[str, Any] | None = None,
    missing_mass: float | None = None,
) -> dict[str, Any]:
    start_s = _format_utc(window_start_dt)
    end_s = _format_utc(window_end_dt)
    cutoff_s = _format_utc(cutoff_dt)
    as_of_s = _format_utc(as_of_dt)
    total_err = numerical_allowance + sampling_allowance
    digest = _sha256_hex(canonical_json({
        "schema_version": LIVE_DECISION_SCHEMA_VERSION,
        "status": status,
        "cutoff_utc": cutoff_s,
        "window": [start_s, end_s],
        "reasons": reasons,
        "path_models": list(path_models),
    }))
    ev_kinds = evidence_separation["evidence_kinds_present"]
    has_sim = "simulation" in ev_kinds
    overall_kind = "simulation" if has_sim else (
        "provider" if "provider" in ev_kinds else ("retained" if "retained" in ev_kinds else "unknown")
    )
    return {
        "schema_version": LIVE_DECISION_SCHEMA_VERSION,
        "decision_id": f"v4dec-{digest[:24]}",
        "status": status,
        "action": "abstain",
        "recommended_site_id": None,
        "winner_site_id": None,
        "recommended_policy_id": None,
        "conditional_leader": None,
        "clears_switch_hurdle": None,
        "switch_hurdle": float(switch_hurdle),
        "switch_hurdle_exact": _frac_exact(switch_hurdle),
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": cutoff_s,
        "decision_cutoff_local": _local_display(cutoff_s),
        "as_of_utc": as_of_s,
        "as_of_local": _local_display(as_of_s),
        "common_window": {
            "start_utc": start_s,
            "end_utc": end_s,
            "start_local": _local_display(start_s),
            "end_local": _local_display(end_s),
            "duration_seconds": (window_end_dt - window_start_dt).total_seconds(),
            "crosses_local_midnight": _crosses_local_midnight(start_s, end_s),
        },
        "utility_formula": UTILITY_FORMULA,
        "prices": _serialize_prices(prices),
        "plan_mode": plan_mode,
        "path_models_evaluated": [],
        "path_models_missing": list(missing_models or ()),
        "ranked_alternatives": [],
        "paired_margins": [],
        "margin_range": None,
        "limiting_rival": None,
        "pivotal_uncertainty": {
            "kind": pivotal_kind,
            "detail": pivotal_detail,
            "limiting_hypothesis": None,
            "tie_weight": None,
            "missing_mass": missing_mass,
            "error_allowance": float(total_err),
            "switch_hurdle": float(switch_hurdle),
            "margin_gap_to_hurdle": None,
        },
        "reasons": reasons,
        "excluded_alternatives": excluded_alts,
        "unresolved_alternatives": unresolved_alts,
        "weather_schedule_state": weather_schedule_state,
        "weather_schedule": weather_schedule_summary,
        "routing_summary": routing_summary,
        "sampling_allowance": float(sampling_allowance),
        "sampling_allowance_exact": _frac_exact(sampling_allowance),
        "numerical_allowance": float(numerical_allowance),
        "numerical_allowance_exact": _frac_exact(numerical_allowance),
        "total_error_allowance": float(total_err),
        "total_error_allowance_exact": _frac_exact(total_err),
        "sampling_summary": sampling_summary,
        "sensitivity": {},
        "pareto_frontier": [],
        "reversals": [],
        "m5_comparison": _m5_comparison_summary(status="abstain", action="abstain", models_evaluated=[]),
        "evidence_kind": overall_kind,
        "evidence_separation": evidence_separation,
        "has_simulation": has_sim,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "demo_fallback_used": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "private_coordinates_redacted": True,
        "handoff_targets": ["M6.5.5/#846", "M6.6.2/#847"],
    }


def _m5_comparison_summary(
    *,
    status: str,
    action: str,
    models_evaluated: Sequence[str],
    baseline: Mapping[str, Any] = M5_REPLAY_BASELINE_751,
) -> dict[str, Any]:
    return {
        "schema_version": LIVE_DECISION_SCHEMA_VERSION,
        "baseline_issue": baseline["issue"],
        "decision_status": status,
        "action": action,
        "path_models_evaluated": list(models_evaluated),
        "m5_behavior": (
            "Static replay endpoint (/avalon/trip-v4) on pinned #751 window without "
            "live #838 weather-horizon gating, #839 road-graph routing integration, "
            "or #844 event-class observing-success bridge."
        ),
        "m6_behavior": (
            "Integrates #838 weather-check schedule (zero downloads when distant), "
            "#839 local round-trip routing (hard caps/deadlines + access preservation), "
            "and #844 event-success worlds with exact V4 utility, regret, switching hurdle, "
            "simultaneous Hoeffding error allowance, and fragile-winner abstention."
        ),
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


def _summarize_weather_schedule(sched: Mapping[str, Any] | None) -> tuple[str | None, dict[str, Any] | None]:
    if sched is None:
        return None, None
    state = str(sched.get("state", "unknown"))
    totals = sched.get("totals") or {}
    summary = {
        "state": state,
        "offline": bool(sched.get("offline", False)),
        "download_permitted": bool(sched.get("download_permitted", False)),
        "network_attempts": int(totals.get("network_attempts", 0)),
        "network_fetches": int(totals.get("network_fetches", 0)),
        "cache_hits": int(totals.get("cache_hits", 0)),
        "late_excluded_count": int(totals.get("late_excluded_count", 0)),
        "next_useful_check_utc": sched.get("next_useful_check_utc"),
        "next_useful_check_local": sched.get("next_useful_check_local"),
        "next_useful_check_provider": sched.get("next_useful_check_provider"),
        "stale_providers": list(sched.get("stale_providers") or ()),
        "expired_providers": list(sched.get("expired_providers") or ()),
        "unavailable_providers": list(sched.get("unavailable_providers") or ()),
        "invented_weather": bool(sched.get("invented_weather", False)),
        "evidence_kind": sched.get("evidence_kind", "unknown"),
    }
    return state, summary


def _summarize_routing(routing: Mapping[str, Any] | None) -> tuple[dict[str, Mapping[str, Any]], dict[str, Any] | None]:
    if routing is None:
        return {}, None
    routes_by_site = {
        str(r["site_id"]): r
        for r in (routing.get("routes") or ())
        if isinstance(r, Mapping) and r.get("site_id")
    }
    prov = routing.get("graph_provenance") or {}
    summary = {
        "graph_status": routing.get("graph_status", "unavailable"),
        "unavailable_reasons": list(routing.get("unavailable_reasons") or ()),
        "straight_line_fallback_permitted": bool(routing.get("straight_line_fallback_permitted", False)),
        "evidence_mode": prov.get("evidence_mode", "unknown"),
        "attribution": prov.get("attribution"),
        "source_edition": prov.get("source_edition"),
        "manifest_sha256": prov.get("manifest_sha256"),
        "late_edges_excluded_count": len(routing.get("late_edges_excluded") or ()),
        "routed_sites": len(routes_by_site),
    }
    return routes_by_site, summary


def evaluate_live_decision(
    *,
    decision_cutoff_utc: str,
    common_window: Mapping[str, Any],
    options: Sequence[Mapping[str, Any]],
    home_policy_id: str = "home",
    as_of_utc: str | None = None,
    prices: Mapping[str, Any] | None = None,
    switch_hurdle: Fraction | float | int | str = Fraction(15, 100),
    numerical_error: Fraction | float | int | str = Fraction(0),
    path_models: Sequence[str] = DEFAULT_PATH_MODELS,
    require_all_path_models: bool = True,
    hypotheses: Mapping[str, Mapping[str, Any]] | None = None,
    event_success: Mapping[str, Any] | None = None,
    mode: str = "continuous_recording",
    routing: Mapping[str, Any] | None = None,
    routing_request: Mapping[str, Any] | None = None,
    weather_schedule: Mapping[str, Any] | None = None,
    schedule_request: Mapping[str, Any] | None = None,
    sampling: Mapping[str, Any] | None = None,
    evidence_kind: str = "unknown",
    plan_mode: str = "live_plan",
    dropped_worlds_detected: bool | int = False,
    strict_switch_hurdle: bool = False,
) -> dict[str, Any]:
    """Run the full V4 stay / wait / drive live decision engine."""
    cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc")
    as_of_dt = _parse_utc(as_of_utc, "as_of_utc") if as_of_utc is not None else cutoff_dt

    if not isinstance(common_window, Mapping):
        raise LiveDecisionError("invalid_window", "'common_window' must be a mapping with start_utc and end_utc.")
    _check_safe_payload(common_window, "common_window.")
    window_start_dt = _parse_utc(common_window.get("start_utc"), "common_window.start_utc")
    window_end_dt = _parse_utc(common_window.get("end_utc"), "common_window.end_utc")
    if window_end_dt <= window_start_dt:
        raise LiveDecisionError("invalid_window", "common_window.end_utc must be strictly after start_utc.")

    if plan_mode not in VALID_PLAN_MODES:
        raise LiveDecisionError("invalid_enum", f"plan_mode '{plan_mode}' must be one of {VALID_PLAN_MODES}.")
    if evidence_kind not in EVIDENCE_KINDS:
        raise LiveDecisionError("invalid_enum", f"evidence_kind '{evidence_kind}' must be one of {EVIDENCE_KINDS}.")

    prices_obj = _parse_prices(prices)
    hurdle = _nonneg_fraction(switch_hurdle, "switch_hurdle")
    num_err = _nonneg_fraction(numerical_error, "numerical_error")

    models_tuple = tuple(str(m) for m in path_models)
    if not models_tuple or len(set(models_tuple)) != len(models_tuple) or set(models_tuple) - MODEL_KINDS.keys():
        raise LiveDecisionError(
            "invalid_path_models",
            f"path_models must be distinct IDs from {sorted(MODEL_KINDS.keys())}.",
        )

    _check_safe_payload(options, "options.")
    if hypotheses is not None:
        _check_safe_payload(hypotheses, "hypotheses.")
    if event_success is not None:
        _check_safe_payload(event_success, "event_success.")
    if routing is not None:
        _check_safe_payload(routing, "routing.")
    if routing_request is not None:
        _check_safe_payload(routing_request, "routing_request.")
    if weather_schedule is not None:
        _check_safe_payload(weather_schedule, "weather_schedule.")
    if schedule_request is not None:
        _check_safe_payload(schedule_request, "schedule_request.")
    if sampling is not None:
        _check_safe_payload(sampling, "sampling.")

    # Optional inline execution of #838 weather scheduler (strictly offline, 0 downloads).
    if weather_schedule is None and schedule_request is not None:
        sched_payload = dict(schedule_request)
        sched_payload.setdefault("offline", True)
        try:
            weather_schedule = schedule_from_payload(sched_payload)
        except ScheduleValidationError as exc:
            raise LiveDecisionError(exc.code, exc.message) from exc

    # Optional inline execution of #839 local round-trip router (strictly offline, 0 straight-line fallback).
    if routing is None and routing_request is not None:
        try:
            routing = route_round_trip(dict(routing_request))
        except RoutingValidationError as exc:
            raise LiveDecisionError(exc.code, exc.message) from exc

    weather_state, weather_summary = _summarize_weather_schedule(weather_schedule)
    routes_by_site, routing_summary = _summarize_routing(routing)

    event_site_map: dict[str, Mapping[str, Any]] = {}
    if isinstance(event_success, Mapping) and isinstance(event_success.get("sites"), Mapping):
        event_site_map = event_success["sites"]

    # Collect evidence provenance kinds across all inputs (ADR 0002 separation).
    weather_ev_kind = str((weather_schedule or {}).get("evidence_kind", evidence_kind))
    event_ev_kind = str((event_success or {}).get("evidence_kind", evidence_kind))
    routing_ev_kind = str((routing_summary or {}).get("evidence_mode", "unknown"))
    ev_kinds_present = sorted(
        {
            k
            for k in (
                evidence_kind,
                weather_ev_kind if weather_schedule is not None else None,
                event_ev_kind if event_success is not None else None,
                routing_ev_kind if routing is not None else None,
                *(str(o.get("evidence_kind")) for o in options if o.get("evidence_kind")),
            )
            if k and k in EVIDENCE_KINDS
        }
    )
    evidence_separation = {
        "weather_evidence_kind": weather_ev_kind if weather_schedule is not None else "unknown",
        "event_evidence_kind": event_ev_kind if event_success is not None else "unknown",
        "routing_evidence_kind": routing_ev_kind if routing is not None else "unknown",
        "evidence_kinds_present": ev_kinds_present,
        "contains_provider": "provider" in ev_kinds_present,
        "contains_retained": "retained" in ev_kinds_present,
        "contains_simulation": "simulation" in ev_kinds_present,
        "contains_unknown": "unknown" in ev_kinds_present,
    }

    # Resolve option feasibility & hard exclusions BEFORE comparing any payoffs.
    feasible_opts, excluded_opts, unresolved_opts, opt_by_id = _resolve_option_constraints(
        options,
        home_policy_id=home_policy_id,
        window_start_dt=window_start_dt,
        window_end_dt=window_end_dt,
        cutoff_dt=cutoff_dt,
        as_of_dt=as_of_dt,
        routes_by_site=routes_by_site,
        event_site_map=event_site_map,
    )
    excluded_serialized = [_serialize_alternative_issue(e) for e in excluded_opts]
    unresolved_serialized = [_serialize_alternative_issue(u) for u in unresolved_opts]

    # Gate 1: ADR 0002 — simulation evidence cannot satisfy a non-simulation live plan.
    if plan_mode == "live_plan" and "simulation" in ev_kinds_present:
        return _empty_envelope(
            status="unavailable",
            cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
            window_start_dt=window_start_dt, window_end_dt=window_end_dt,
            prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
            reasons=["simulation_disallowed_for_non_simulation_plan"],
            pivotal_kind="stale_or_expired",
            pivotal_detail="Simulation data cannot satisfy a live provider/retained decision plan (ADR 0002).",
            excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
            weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
            routing_summary=routing_summary, evidence_separation=evidence_separation,
            plan_mode=plan_mode, numerical_allowance=num_err,
        )

    # Gate 2: #838 weather schedule distant / expired / stale / past_window gate.
    if weather_state == "distant":
        next_utc = (weather_summary or {}).get("next_useful_check_utc")
        reasons = ["event_beyond_provider_horizon", "zero_weather_downloads_permitted"]
        if next_utc:
            reasons.append(f"next_useful_check_utc:{next_utc}")
        return _empty_envelope(
            status="abstain",
            cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
            window_start_dt=window_start_dt, window_end_dt=window_end_dt,
            prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
            reasons=reasons,
            pivotal_kind="weather_schedule",
            pivotal_detail=(
                "Event is beyond applicable weather provider horizons; zero downloads executed "
                f"and no weather invented. Next useful check: {next_utc or 'unknown'}."
            ),
            excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
            weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
            routing_summary=routing_summary, evidence_separation=evidence_separation,
            plan_mode=plan_mode, numerical_allowance=num_err,
        )
    if weather_state in ("stale", "past_window"):
        return _empty_envelope(
            status="expired" if weather_state == "past_window" else "unavailable",
            cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
            window_start_dt=window_start_dt, window_end_dt=window_end_dt,
            prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
            reasons=[f"weather_schedule_{weather_state}"],
            pivotal_kind="stale_or_expired",
            pivotal_detail=f"Weather schedule is '{weather_state}'; no silent fallback permitted (ADR 0002).",
            excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
            weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
            routing_summary=routing_summary, evidence_separation=evidence_separation,
            plan_mode=plan_mode, numerical_allowance=num_err,
        )
    if weather_schedule is not None and (weather_summary or {}).get("expired_providers"):
        return _empty_envelope(
            status="expired",
            cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
            window_start_dt=window_start_dt, window_end_dt=window_end_dt,
            prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
            reasons=["weather_provider_expired"],
            pivotal_kind="stale_or_expired",
            pivotal_detail=(
                f"Expired provider evidence: {', '.join(weather_summary['expired_providers'])}; "
                "no silent fallback permitted."
            ),
            excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
            weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
            routing_summary=routing_summary, evidence_separation=evidence_separation,
            plan_mode=plan_mode, numerical_allowance=num_err,
        )

    # Gate 3: Home policy must be feasible (otherwise we cannot compute regret or stay baseline).
    if opt_by_id[home_policy_id]["status"] != "feasible":
        return _empty_envelope(
            status="unavailable",
            cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
            window_start_dt=window_start_dt, window_end_dt=window_end_dt,
            prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
            reasons=["home_policy_unavailable", *opt_by_id[home_policy_id]["reasons"]],
            pivotal_kind="access_constraint" if "access" in " ".join(opt_by_id[home_policy_id]["reasons"]) else "stale_or_expired",
            pivotal_detail="Home baseline policy is unavailable or excluded; cannot evaluate regret.",
            excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
            weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
            routing_summary=routing_summary, evidence_separation=evidence_separation,
            plan_mode=plan_mode, numerical_allowance=num_err,
        )

    # Gate 4: Must have either explicit hypotheses or event_success output (zero silent fixture fallback!).
    if hypotheses is None and event_success is None:
        return _empty_envelope(
            status="unavailable",
            cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
            window_start_dt=window_start_dt, window_end_dt=window_end_dt,
            prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
            reasons=["weather_and_event_scenarios_unavailable"],
            pivotal_kind="stale_or_expired",
            pivotal_detail="No qualified scenario hypotheses or event_success evaluation supplied; zero fixture fallback.",
            excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
            weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
            routing_summary=routing_summary, evidence_separation=evidence_separation,
            plan_mode=plan_mode, numerical_allowance=num_err,
        )

    # Gate 5: Validate event_success cutoff & status if supplied.
    if event_success is not None:
        es_status = str(event_success.get("status", "unavailable"))
        es_cutoff = _parse_optional_utc(event_success.get("decision_cutoff_utc"), "event_success.decision_cutoff_utc")
        if es_cutoff is not None and es_cutoff > cutoff_dt:
            return _empty_envelope(
                status="unavailable",
                cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
                window_start_dt=window_start_dt, window_end_dt=window_end_dt,
                prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
                reasons=["event_success_after_decision_cutoff"],
                pivotal_kind="stale_or_expired",
                pivotal_detail="Event-success evaluation cutoff is after decision_cutoff_utc (ADR 0001).",
                excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
                weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
                routing_summary=routing_summary, evidence_separation=evidence_separation,
                plan_mode=plan_mode, numerical_allowance=num_err,
            )
        if es_status in ("unavailable", "expired"):
            return _empty_envelope(
                status=es_status,
                cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
                window_start_dt=window_start_dt, window_end_dt=window_end_dt,
                prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
                reasons=[f"event_success_{es_status}"],
                pivotal_kind="event_visibility",
                pivotal_detail=f"Event-success evaluation is '{es_status}'; no silent fallback permitted.",
                excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
                weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
                routing_summary=routing_summary, evidence_separation=evidence_separation,
                plan_mode=plan_mode, numerical_allowance=num_err,
            )

    # Compute sampling / Hoeffding simultaneous error allowance.
    sim_allowance, sampling_summary = _evaluate_sampling_allowance(sampling, numerical_error=num_err)
    total_allowance = num_err + sim_allowance

    # Assemble per-hypothesis V4 Case tables.
    snapshot_id = f"v4live:{_format_utc(cutoff_dt)}:{_format_utc(window_start_dt)}"
    cases: dict[str, Case] = {}
    hyp_meta: dict[str, dict[str, Any]] = {}
    missing_models: list[str] = []

    if hypotheses is not None:
        for model_id in models_tuple:
            if model_id not in hypotheses:
                missing_models.append(model_id)
                continue
            try:
                case, meta = _build_case_from_hypothesis(
                    model_id,
                    hypotheses[model_id],
                    snapshot=snapshot_id,
                    feasible_options=feasible_opts,
                    cutoff_dt=cutoff_dt,
                    as_of_dt=as_of_dt,
                )
            except LiveDecisionError as exc:
                if exc.code in ("world_mass_not_conserved", "release_after_cutoff", "receipt_after_cutoff", "evidence_expired"):
                    return _empty_envelope(
                        status="expired" if exc.code == "evidence_expired" else "abstain",
                        cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
                        window_start_dt=window_start_dt, window_end_dt=window_end_dt,
                        prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
                        reasons=[exc.code, exc.message],
                        pivotal_kind="missing_mass" if exc.code == "world_mass_not_conserved" else "stale_or_expired",
                        pivotal_detail=exc.message,
                        excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
                        weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
                        routing_summary=routing_summary, evidence_separation=evidence_separation,
                        plan_mode=plan_mode, numerical_allowance=num_err,
                        sampling_allowance=sim_allowance, sampling_summary=sampling_summary,
                    )
                raise
            cases[model_id] = case
            hyp_meta[model_id] = meta
    else:
        case, meta = _build_case_from_event_success(
            event_success,  # type: ignore[arg-type]
            mode=mode,
            feasible_options=feasible_opts,
        )
        # Attach the same event_success world table to requested model ID (first only unless multiple supplied).
        model_id = models_tuple[0]
        cases[model_id] = case
        hyp_meta[model_id] = meta
        missing_models = list(models_tuple[1:])

    if not cases:
        return _empty_envelope(
            status="unavailable",
            cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
            window_start_dt=window_start_dt, window_end_dt=window_end_dt,
            prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
            reasons=["no_covered_path_models", *(f"missing_model:{m}" for m in missing_models)],
            pivotal_kind="hypothesis_spread",
            pivotal_detail="None of the requested physical hypotheses had qualified scenario data.",
            excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
            weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
            routing_summary=routing_summary, evidence_separation=evidence_separation,
            plan_mode=plan_mode, missing_models=missing_models,
            numerical_allowance=num_err, sampling_allowance=sim_allowance, sampling_summary=sampling_summary,
        )

    # Enforce MAX_COMPLETIONS only on genuinely coupled constraints
    # (``worlds._compatible`` or a single connected unknown component exceeding the
    # budget). Independent per-world/component unknowns on 64-member ensembles
    # are solved exactly in O(N) linear time without forcing abstention.
    over_budget_models: list[str] = []
    for model_id in list(cases.keys()):
        if _completion_count(cases[model_id].worlds) > MAX_COMPLETIONS:
            over_budget_models.append(model_id)
            cases.pop(model_id)
    if not cases:
        max_missing = max((m["missing_mass"] for m in hyp_meta.values()), default=0.0)
        return _empty_envelope(
            status="abstain",
            cutoff_dt=cutoff_dt, as_of_dt=as_of_dt,
            window_start_dt=window_start_dt, window_end_dt=window_end_dt,
            prices=prices_obj, switch_hurdle=hurdle, path_models=models_tuple,
            reasons=[
                "completion_budget_exceeded",
                *(f"completion_budget_exceeded:{m}" for m in over_budget_models),
            ],
            pivotal_kind="missing_mass",
            pivotal_detail=(
                f"Coupled unknown completion count exceeded MAX_COMPLETIONS={MAX_COMPLETIONS} "
                f"for {', '.join(over_budget_models)}; abstaining without dropping unknowns or renormalizing."
            ),
            excluded_alts=excluded_serialized, unresolved_alts=unresolved_serialized,
            weather_schedule_state=weather_state, weather_schedule_summary=weather_summary,
            routing_summary=routing_summary, evidence_separation=evidence_separation,
            plan_mode=plan_mode, missing_models=[*missing_models, *over_budget_models],
            numerical_allowance=num_err, sampling_allowance=sim_allowance, sampling_summary=sampling_summary,
            missing_mass=max_missing,
        )

    # Guard against hard worlds being dropped (either explicitly signaled or per-hypothesis).
    dropped_total = int(dropped_worlds_detected) if isinstance(dropped_worlds_detected, int) and not isinstance(dropped_worlds_detected, bool) else (1 if dropped_worlds_detected else 0)
    dropped_total += sum(m["dropped_worlds_count"] for m in hyp_meta.values())

    unresolved_policy_tokens = tuple(f"policy/{u['policy_id']}" for u in unresolved_opts)
    unresolved_reason_tokens = list(unresolved_policy_tokens)
    unresolved_reason_tokens.extend(f"completion-budget/{m}" for m in over_budget_models)
    if require_all_path_models:
        unresolved_reason_tokens.extend(f"uncovered_model/{m}" for m in missing_models)
    if dropped_total > 0:
        unresolved_reason_tokens.append("hard_worlds_dropped")

    # Run exact V4 paired margin comparison across ALL hypotheses, unknowns, and mass ranges.
    margins = _compare_margins_exact(
        cases,
        home=home_policy_id,
        prices=prices_obj,
        switch_hurdle=hurdle,
        error_allowance=total_allowance,
        unresolved=tuple(unresolved_reason_tokens),
    )

    # Also run without unresolved blockers to report diagnostic conditional leader & margins.
    diag_margins = _compare_margins_exact(
        cases,
        home=home_policy_id,
        prices=prices_obj,
        switch_hurdle=hurdle,
        error_allowance=total_allowance,
        unresolved=(),
    )
    raw_margins_no_err = _compare_margins_exact(
        cases,
        home=home_policy_id,
        prices=prices_obj,
        switch_hurdle=hurdle,
        error_allowance=Fraction(0),
        unresolved=(),
    )

    reversals = _compute_reversals(cases, hyp_meta, home=home_policy_id, prices=prices_obj)

    # Per-hypothesis sensitivity breakdown.
    sensitivity: dict[str, dict[str, Any]] = {}
    for model_id, case in cases.items():
        m_res = _compare_margins_exact(
            {model_id: case},
            home=home_policy_id,
            prices=prices_obj,
            switch_hurdle=hurdle,
            error_allowance=total_allowance,
        )
        vs_home: dict[str, Any] = {}
        for opt in feasible_opts:
            pid = opt["policy_id"]
            if pid == home_policy_id:
                continue
            comp = m_res.comparisons.get((pid, home_policy_id))
            if comp and comp.utility is not None:
                vs_home[pid] = {
                    "utility": _bounds_pair(comp.utility),
                    "utility_exact": _bounds_exact(comp.utility),
                    "adjusted_lower": float(comp.utility.low.value - total_allowance),
                    "clears_switch_hurdle": bool(
                        (comp.utility.low.value - total_allowance > hurdle)
                        if strict_switch_hurdle
                        else (comp.utility.low.value - total_allowance >= hurdle)
                    ),
                }
        sensitivity[model_id] = {
            "model_kind": MODEL_KINDS[model_id],
            "status": m_res.status,
            "winner": m_res.winner,
            "limiting_rival": m_res.limiting_rival,
            "adjusted_margin": float(m_res.adjusted_margin) if m_res.adjusted_margin is not None else None,
            "clears_switch_hurdle": m_res.clears_switch_hurdle,
            "missing_mass": hyp_meta[model_id]["missing_mass"],
            "missing_mass_exact": hyp_meta[model_id]["missing_mass_exact"],
            "vs_home": vs_home,
        }

    # Build paired_margins list.
    paired_margins: list[dict[str, Any]] = []
    for (left, right), comp in sorted(diag_margins.comparisons.items()):
        util_bounds = comp.utility
        adj_low = util_bounds.low.value - total_allowance if util_bounds is not None else None
        tie_match = next(
            (r for r in reversals if r["candidate"] == left and r["rival"] == right),
            None,
        )
        clears_h: bool | None = None
        if right == home_policy_id and adj_low is not None:
            clears_h = bool(adj_low > hurdle if strict_switch_hurdle else adj_low >= hurdle)
        paired_margins.append({
            "candidate": left,
            "rival": right,
            "utility": _bounds_pair(util_bounds),
            "utility_exact": _bounds_exact(util_bounds),
            "adjusted_lower": float(adj_low) if adj_low is not None else None,
            "adjusted_lower_exact": _frac_exact(adj_low) if adj_low is not None else None,
            "limiting_case": util_bounds.low.witness.case if util_bounds is not None else None,
            "components": {k: _bounds_pair(v) for k, v in comp.components.items()},
            "quality_gain": _bounds_pair(comp.quality_gain),
            "quality_loss": _bounds_pair(comp.quality_loss),
            "tie_weight": tie_match["mass_at_tie"] if tie_match else None,
            "clears_switch_hurdle": clears_h,
        })

    # Rank feasible alternatives strictly by worst adjusted lower margin vs rivals (deterministic tie-break).
    ranked: list[dict[str, Any]] = []
    for opt in feasible_opts:
        pid = opt["policy_id"]
        exp = diag_margins.expected.get(pid, {})
        rival_entries = [
            (right, comp.utility.low.value - total_allowance, comp.utility)
            for (left, right), comp in diag_margins.comparisons.items()
            if left == pid and comp.utility is not None
        ]
        if rival_entries:
            worst_rival, worst_adj, worst_bounds = min(rival_entries, key=lambda item: (item[1], item[0]))
        else:
            worst_rival, worst_adj, worst_bounds = None, None, None
        home_comp = diag_margins.comparisons.get((pid, home_policy_id)) if pid != home_policy_id else None
        vs_home_bounds = _bounds_pair(home_comp.utility) if home_comp else None
        vs_home_adj = (
            float(home_comp.utility.low.value - total_allowance)
            if home_comp and home_comp.utility is not None
            else None
        )
        clears_h = None
        if pid != home_policy_id and home_comp and home_comp.utility is not None:
            low_vs_home = home_comp.utility.low.value - total_allowance
            clears_h = bool(low_vs_home > hurdle if strict_switch_hurdle else low_vs_home >= hurdle)

        # Expected utility bounds computed directly from expected components.
        if all(k in exp for k in ("quality", "drive", "excess", "wait", "regret")):
            max_d = diag_margins.maximum_drive.get(pid)
            ranked_entry_max_d = float(max_d.value) if max_d else float(opt["drive_hours"])
        else:
            ranked_entry_max_d = float(opt["drive_hours"])

        ranked.append({
            "policy_id": pid,
            "site_id": opt["site_id"],
            "kind": opt["kind"],
            "status": opt["status"],
            "access_status": opt["access_status"],
            "route_status": opt["route_status"],
            "drive_hours": float(opt["drive_hours"]),
            "drive_hours_exact": _frac_exact(opt["drive_hours"]),
            "wait_hours": float(opt["wait_hours"]),
            "wait_hours_exact": _frac_exact(opt["wait_hours"]),
            "max_drive_hours": ranked_entry_max_d,
            "expected": {k: _bounds_pair(v) for k, v in exp.items()},
            "vs_home_utility": vs_home_bounds,
            "vs_home_adjusted_lower": vs_home_adj,
            "clears_switch_hurdle": clears_h,
            "worst_rival": worst_rival,
            "worst_adjusted_lower": float(worst_adj) if worst_adj is not None else None,
            "worst_margin_range": _bounds_pair(worst_bounds),
            "on_pareto_frontier": pid in diag_margins.frontier,
        })

    ranked.sort(
        key=lambda row: (
            -(row["worst_adjusted_lower"] if row["worst_adjusted_lower"] is not None else float("-inf")),
            0 if row["kind"] == "stay" else 1,
            row["policy_id"],
        )
    )

    # Determine final action, recommended_site_id, reasons, and pivotal uncertainty.
    reasons: list[str] = []
    max_missing_mass = max((m["missing_mass"] for m in hyp_meta.values()), default=0.0)
    conditional_leader = diag_margins.winner
    raw_leader = raw_margins_no_err.winner
    action = "abstain"
    status = "abstain"
    recommended_policy_id: str | None = None
    recommended_site_id: str | None = None
    clears_switch_hurdle: bool | None = None
    limiting_rival: str | None = diag_margins.limiting_rival
    margin_range: list[float] | None = None
    pivotal_kind = "none"
    pivotal_detail = ""
    pivotal_tie_weight: float | None = reversals[0]["mass_at_tie"] if reversals else None
    pivotal_hypothesis: str | None = None
    margin_gap_to_hurdle: float | None = None

    # Record limiting margin range for conditional leader or top rival pair.
    if conditional_leader is not None and limiting_rival is not None:
        lead_comp = diag_margins.comparisons.get((conditional_leader, limiting_rival))
        if lead_comp and lead_comp.utility is not None:
            margin_range = _bounds_pair(lead_comp.utility)
            pivotal_hypothesis = lead_comp.utility.low.witness.case
    elif len(feasible_opts) >= 2:
        # Surface primary drive/wait vs home comparison range when abstaining.
        first_away = next((o["policy_id"] for o in feasible_opts if o["policy_id"] != home_policy_id), None)
        if first_away is not None:
            c = diag_margins.comparisons.get((first_away, home_policy_id))
            if c and c.utility is not None:
                margin_range = _bounds_pair(c.utility)
                limiting_rival = home_policy_id
                pivotal_hypothesis = c.utility.low.witness.case

    if dropped_total > 0:
        reasons.append("hard_worlds_dropped_renormalization_forbidden")
        pivotal_kind = "missing_mass"
        pivotal_detail = f"{dropped_total} hard world(s) were reported dropped; refusing to certify a winner."
    elif unresolved_opts:
        reasons.append(
            "unresolved_alternatives:" + ",".join(u["policy_id"] for u in unresolved_opts)
        )
        for u in unresolved_opts:
            reasons.append(f"{u['policy_id']}:{','.join(u['reasons'])}")
        pivotal_kind = "unresolved_alternative"
        pivotal_detail = (
            "Unresolved alternative(s) remain ("
            + ", ".join(f"{u['policy_id']}={u['reasons']}" for u in unresolved_opts)
            + "); refusing to crown a winner over an unverified rival."
        )
    elif require_all_path_models and missing_models:
        reasons.append("missing_path_models:" + ",".join(missing_models))
        pivotal_kind = "hypothesis_spread"
        pivotal_detail = f"Declared physical hypothesis model(s) missing: {', '.join(missing_models)}."
    elif len(feasible_opts) == 1:
        # Only home survived hard exclusions — stay is the sole feasible option.
        # Note: if an alternative was excluded only by hard cap/access/deadline, staying home is valid.
        sole = feasible_opts[0]
        action = "stay"
        status = "decided"
        recommended_policy_id = sole["policy_id"]
        recommended_site_id = sole["site_id"]
        clears_switch_hurdle = None
        pivotal_kind = "none"
        pivotal_detail = "Only home remains feasible after enforcing hard constraints."
        reasons.append("sole_feasible_option_after_constraints")
        for ex in excluded_opts:
            reasons.append(f"excluded:{ex['policy_id']}:{','.join(ex['reasons'])}")
    elif margins.status == "conditional-winner" and margins.winner is not None:
        win_pid = margins.winner
        win_opt = opt_by_id[win_pid]
        limiting_rival = margins.limiting_rival
        win_comp = diag_margins.comparisons[(win_pid, limiting_rival)]
        margin_range = _bounds_pair(win_comp.utility)
        pivotal_hypothesis = win_comp.utility.low.witness.case

        if win_pid == home_policy_id:
            action = "stay"
            status = "decided"
            recommended_policy_id = win_pid
            recommended_site_id = win_opt["site_id"]
            clears_switch_hurdle = None
            pivotal_kind = "none"
            pivotal_detail = f"Home strictly dominates every rival across all hypotheses (adj lower={float(margins.adjusted_margin):.4f})."
            reasons.append(
                f"home_leads_all_rivals:adj_lower={float(margins.adjusted_margin):.4f}"
            )
        else:
            home_comp = diag_margins.comparisons[(win_pid, home_policy_id)]
            low_vs_home = home_comp.utility.low.value - total_allowance
            passes_hurdle = (low_vs_home > hurdle) if strict_switch_hurdle else (low_vs_home >= hurdle)
            clears_switch_hurdle = bool(passes_hurdle)
            margin_gap_to_hurdle = float(low_vs_home - hurdle)
            if passes_hurdle:
                action = win_opt["kind"]  # "drive" or "wait"
                status = "decided"
                recommended_policy_id = win_pid
                recommended_site_id = win_opt["site_id"]
                pivotal_kind = "none"
                pivotal_detail = (
                    f"{win_pid} clears all constraints, rivals, error allowance ({float(total_allowance):.4f}), "
                    f"and switch hurdle ({float(hurdle):.4f}) with adjusted lower vs home={float(low_vs_home):.4f}."
                )
                reasons.append(
                    f"{action}_cleared_constraints_and_hurdle:adj_lower={float(low_vs_home):.4f}>=hurdle={float(hurdle):.4f}"
                )
            else:
                action = "abstain"
                status = "abstain"
                pivotal_kind = "switch_hurdle"
                pivotal_detail = (
                    f"{win_pid} beats {limiting_rival} above zero (adj lower={float(low_vs_home):.4f}) "
                    f"but fails switch hurdle ({float(hurdle):.4f}); gap={float(low_vs_home - hurdle):.4f}."
                )
                reasons.append(
                    f"fails_switch_hurdle:{win_pid}:adj_lower={float(low_vs_home):.4f}<hurdle={float(hurdle):.4f}"
                )
    else:
        # No strict positive adjusted margin against every rival -> diagnose pivotal uncertainty.
        if raw_leader is not None and total_allowance > 0:
            pivotal_kind = "sampling_error"
            raw_comp = raw_margins_no_err.comparisons[(raw_leader, raw_margins_no_err.limiting_rival)]
            adj_after = raw_comp.utility.low.value - total_allowance
            pivotal_detail = (
                f"Sampling/numerical error allowance ({float(total_allowance):.4f}) removes "
                f"{raw_leader}'s lead over {raw_margins_no_err.limiting_rival} "
                f"(raw lower={float(raw_comp.utility.low.value):.4f}, adjusted={float(adj_after):.4f})."
            )
            reasons.append(
                f"error_allowance_removes_lead:{raw_leader}:allowance={float(total_allowance):.4f}"
            )
        elif max_missing_mass > 0:
            pivotal_kind = "missing_mass"
            pivotal_detail = (
                f"Missing/incompatible world mass (max={max_missing_mass:.4f}) spans zero "
                "without renormalization; fragile winner abstains."
            )
            reasons.append(f"missing_mass_prevents_winner:{max_missing_mass:.4f}")
        elif len(cases) > 1 and any(s["winner"] is not None for s in sensitivity.values()):
            pivotal_kind = "hypothesis_spread"
            winners_by_h = {m: s["winner"] for m, s in sensitivity.items()}
            pivotal_detail = f"Physical hypotheses disagree or do not jointly sustain a winner: {winners_by_h}."
            reasons.append("hypothesis_disagreement_abstention")
        elif reversals:
            pivotal_kind = "timing_weights"
            rev = reversals[0]
            pivotal_detail = (
                f"Margin range crosses zero at tie weight p={rev['mass_at_tie']:.4f} "
                f"for {rev['candidate']} vs {rev['rival']}."
            )
            reasons.append(f"margin_crosses_zero:tie_weight={rev['mass_at_tie']:.4f}")
        else:
            pivotal_kind = "timing_weights"
            pivotal_detail = margins.reason or "No option has a strict positive adjusted margin against every rival."
            reasons.append(margins.reason or "no_strict_positive_adjusted_margin")

    if weather_state == "overlapping":
        reasons.append("weather_schedule_overlapping_partial_horizon")
    if weather_state == "offline":
        reasons.append("weather_schedule_offline_cached_snapshot")

    has_sim = "simulation" in ev_kinds_present
    overall_kind = "simulation" if has_sim else (
        "provider" if "provider" in ev_kinds_present else ("retained" if "retained" in ev_kinds_present else "unknown")
    )
    start_s = _format_utc(window_start_dt)
    end_s = _format_utc(window_end_dt)
    cutoff_s = _format_utc(cutoff_dt)
    as_of_s = _format_utc(as_of_dt)

    digest = _sha256_hex(canonical_json({
        "schema_version": LIVE_DECISION_SCHEMA_VERSION,
        "status": status,
        "action": action,
        "recommended_policy_id": recommended_policy_id,
        "cutoff_utc": cutoff_s,
        "window": [start_s, end_s],
        "path_models": sorted(cases.keys()),
        "switch_hurdle": _frac_exact(hurdle),
        "total_allowance": _frac_exact(total_allowance),
    }))

    return {
        "schema_version": LIVE_DECISION_SCHEMA_VERSION,
        "decision_id": f"v4dec-{digest[:24]}",
        "status": status,
        "action": action,
        "recommended_site_id": recommended_site_id,
        "winner_site_id": recommended_site_id,
        "recommended_policy_id": recommended_policy_id,
        "conditional_leader": conditional_leader,
        "clears_switch_hurdle": clears_switch_hurdle,
        "switch_hurdle": float(hurdle),
        "switch_hurdle_exact": _frac_exact(hurdle),
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": cutoff_s,
        "decision_cutoff_local": _local_display(cutoff_s),
        "as_of_utc": as_of_s,
        "as_of_local": _local_display(as_of_s),
        "common_window": {
            "start_utc": start_s,
            "end_utc": end_s,
            "start_local": _local_display(start_s),
            "end_local": _local_display(end_s),
            "duration_seconds": (window_end_dt - window_start_dt).total_seconds(),
            "crosses_local_midnight": _crosses_local_midnight(start_s, end_s),
        },
        "utility_formula": UTILITY_FORMULA,
        "prices": _serialize_prices(prices_obj),
        "plan_mode": plan_mode,
        "path_models_evaluated": list(cases.keys()),
        "path_models_missing": missing_models,
        "ranked_alternatives": ranked,
        "paired_margins": paired_margins,
        "margin_range": margin_range,
        "limiting_rival": limiting_rival,
        "pivotal_uncertainty": {
            "kind": pivotal_kind,
            "detail": pivotal_detail,
            "limiting_hypothesis": pivotal_hypothesis,
            "tie_weight": pivotal_tie_weight,
            "missing_mass": max_missing_mass,
            "error_allowance": float(total_allowance),
            "switch_hurdle": float(hurdle),
            "margin_gap_to_hurdle": margin_gap_to_hurdle,
        },
        "reasons": reasons,
        "excluded_alternatives": excluded_serialized,
        "unresolved_alternatives": unresolved_serialized,
        "weather_schedule_state": weather_state,
        "weather_schedule": weather_summary,
        "routing_summary": routing_summary,
        "sampling_allowance": float(sim_allowance),
        "sampling_allowance_exact": _frac_exact(sim_allowance),
        "numerical_allowance": float(num_err),
        "numerical_allowance_exact": _frac_exact(num_err),
        "total_error_allowance": float(total_allowance),
        "total_error_allowance_exact": _frac_exact(total_allowance),
        "sampling_summary": sampling_summary,
        "sensitivity": sensitivity,
        "pareto_frontier": list(diag_margins.frontier),
        "reversals": reversals,
        "m5_comparison": _m5_comparison_summary(
            status=status,
            action=action,
            models_evaluated=list(cases.keys()),
        ),
        "evidence_kind": overall_kind,
        "evidence_separation": evidence_separation,
        "has_simulation": has_sim,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "demo_fallback_used": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "private_coordinates_redacted": True,
        "handoff_targets": ["M6.5.5/#846", "M6.6.2/#847"],
    }


def resolve_live_decision_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and execute a JSON envelope from `POST /avalon/v4/live-decision`."""
    if not isinstance(payload, Mapping):
        raise LiveDecisionError("invalid_type", "Request body must be a JSON object.")
    _check_safe_payload(payload, "")
    extra = sorted(set(payload.keys()) - _ENVELOPE_ALLOWED_KEYS)
    if extra:
        raise LiveDecisionError("unexpected_field", f"Unexpected field(s): {', '.join(extra)}.")
    for req_key in ("decision_cutoff_utc", "common_window", "options"):
        if req_key not in payload:
            raise LiveDecisionError("missing_field", f"'{req_key}' is required.")
    return evaluate_live_decision(
        decision_cutoff_utc=payload["decision_cutoff_utc"],
        as_of_utc=payload.get("as_of_utc") or payload.get("now_utc"),
        common_window=payload["common_window"],
        home_policy_id=str(payload.get("home_policy_id", "home")),
        options=payload["options"],
        prices=payload.get("prices"),
        switch_hurdle=payload.get("switch_hurdle", Fraction(15, 100)),
        numerical_error=payload.get("numerical_error", Fraction(0)),
        path_models=payload.get("path_models", DEFAULT_PATH_MODELS),
        require_all_path_models=bool(payload.get("require_all_path_models", True)),
        hypotheses=payload.get("hypotheses"),
        event_success=payload.get("event_success"),
        mode=str(payload.get("mode", "continuous_recording")),
        routing=payload.get("routing"),
        routing_request=payload.get("routing_request"),
        weather_schedule=payload.get("weather_schedule"),
        schedule_request=payload.get("schedule_request"),
        sampling=payload.get("sampling"),
        evidence_kind=str(payload.get("evidence_kind", "unknown")),
        plan_mode=str(payload.get("plan_mode", "live_plan")),
        dropped_worlds_detected=payload.get("dropped_worlds_detected", False),
        strict_switch_hurdle=bool(payload.get("strict_switch_hurdle", False)),
    )
