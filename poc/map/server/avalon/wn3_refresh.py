"""Bounded native WeatherNext 3 candidate-site refresh adapter (M6.3.2 / #834).

Extends WeatherNext 3 acquisition to bounded event windows and named regional
candidate-site cells through ``ProviderCachePolicy`` (#828).

Enforces:
- ADR 0001: UTC joins, ``America/St_Johns`` display, separate release/receipt/
  valid/expiry timestamps, and strict ``decision_cutoff_utc`` filtering so late
  receipts or releases never leak into an earlier decision.
- ADR 0002: Explicit provider provenance, rights/licence, units, and
  ``evidence_kind`` (``provider`` / ``retained`` / ``simulation`` / ``unknown``);
  no silent fixture fallback; no uncalibrated trip-success probability claims.
- Native 64-member identity & missing-mass invariant: Preserves all 64 member IDs
  (``0..63`` / ``member-00..member-63``) across sites, fields, and leads. If a
  member is missing at any site, field, or lead, its missing mass (``k/64``) is
  preserved verbatim and NEVER filled with an ensemble mean or renormalized away.
- Strict separation of native trajectories from descriptive summary statistics:
  ``trajectories`` contain only un-imputed native per-member values (``None``
  when missing); ``statistics`` are explicitly marked descriptive-only and carry
  present/missing member counts and missing mass.
- Privacy & spend guard: No raw private coordinates in cache keys, footprints,
  metadata, or logs. Default spend ceiling is ``$0`` USD; configurable up to
  the M6 cap (``$20`` USD). Unpriced, expired, revoked, cutoff-incompatible, and
  over-budget refreshes are rejected pre-network by ``ProviderCachePolicy``.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import struct
from typing import Any, Callable, Sequence

from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    _format_utc,
    canonical_json,
    to_st_johns_display,
)
from .provider_cache_policy import (
    BudgetCeilings,
    CacheKey,
    DEFAULT_MAX_BYTES,
    DEFAULT_MAX_REQUESTS,
    FORBIDDEN_COORDINATE_KEYS,
    FetchResult,
    PROBABILITY_CLAIM_STATUS,
    PolicyError,
    PricingDeclaration,
    ProviderCachePolicy,
    SILENT_FALLBACK_PERMITTED,
    TransferRejectedError,
    TransferRequest,
    TransferRights,
    _check_no_private_coords,
    _parse_utc,
    _parse_utc_str,
    _to_microusd,
    next_useful_check,
)


WN3_REFRESH_SCHEMA_VERSION = "avalon-wn3-refresh/v1"
SLICE_PAYLOAD_SCHEMA_VERSION = "avalon-wn3-slice-64/v1"
PROVIDER_ID = "weathernext-3"
PRODUCT_ID = "res_0p1"
SLICE_MEMBER_KEY = "members-00-63"

MEMBER_COUNT = 64
MEMBERS: tuple[int, ...] = tuple(range(MEMBER_COUNT))
MEMBER_LABELS: tuple[str, ...] = tuple(f"member-{m:02d}" for m in MEMBERS)

FIELDS: tuple[str, ...] = (
    "total_cloud_cover",
    "low_cloud_cover",
    "medium_cloud_cover",
    "high_cloud_cover",
    "temperature_2m",
    "dewpoint_temperature_2m",
    "u_component_of_wind_10m",
    "v_component_of_wind_10m",
)

ALLOWED_FIELD_UNITS: dict[str, frozenset[str]] = {
    "total_cloud_cover": frozenset({"1"}),
    "low_cloud_cover": frozenset({"1"}),
    "medium_cloud_cover": frozenset({"1"}),
    "high_cloud_cover": frozenset({"1"}),
    "temperature_2m": frozenset({"K"}),
    "dewpoint_temperature_2m": frozenset({"K"}),
    "u_component_of_wind_10m": frozenset({"m/s", "m s-1", "m s**-1"}),
    "v_component_of_wind_10m": frozenset({"m/s", "m s-1", "m s**-1"}),
}

CANONICAL_FIELD_UNITS: dict[str, str] = {
    "total_cloud_cover": "1",
    "low_cloud_cover": "1",
    "medium_cloud_cover": "1",
    "high_cloud_cover": "1",
    "temperature_2m": "K",
    "dewpoint_temperature_2m": "K",
    "u_component_of_wind_10m": "m s**-1",
    "v_component_of_wind_10m": "m s**-1",
}

MAX_LEAD_HOURS = 360
MIN_LEAD_HOURS = 1
GRID_HEIGHT = 1801
GRID_WIDTH = 3600
GRID_CELL_COUNT = GRID_HEIGHT * GRID_WIDTH
HOUR = timedelta(hours=1)

PUBLIC_TOWN_CELLS: dict[str, int] = {
    "st-johns": 4956673,
    "whitbourne": 4949464,
}

RETAINED_SCHEMA_USER_VERSION = 1
RETAINED_RIGHTS = "owner-personal-experiment-private-no-redistribution"
RETAINED_ATTRIBUTION = "Google WeatherNext 3"
RETAINED_SOURCE = "gs://weathernext_3_0_0_ensembles/zarr/predictions.zarr/res_0p1/"
RETAINED_ALIASES = ("st-johns", "whitbourne")
RETAINED_PAYLOAD_BYTES = MEMBER_COUNT * len(RETAINED_ALIASES) * 4

DEFAULT_MAX_COST_USD = Decimal("0")
M6_MAX_COST_USD = Decimal("20")
DEFAULT_WN3_MAX_REQUESTS = DEFAULT_MAX_REQUESTS
DEFAULT_WN3_MAX_BYTES = DEFAULT_MAX_BYTES
DEFAULT_ESTIMATED_SLICE_BYTES = 16 * 1024

_SITE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_REVISION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_RAW_COORD_PAIR_RE = re.compile(
    r"^\s*[+-]?(?:\d+(?:\.\d+)?)\s*,\s*[+-]?(?:\d+(?:\.\d+)?)\s*$"
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

_TEMPERATURE_MIN_K = 150.0
_TEMPERATURE_MAX_K = 350.0
_WIND_MAX_ABS_MS = 150.0


class WN3RefreshError(PolicyError):
    """Error raised for invalid WeatherNext 3 refresh parameters or payloads."""


def _local_display(utc_str: str | None) -> dict[str, Any] | None:
    return to_st_johns_display(utc_str) if utc_str is not None else None


def _fraction_dict(count: int, total: int = MEMBER_COUNT) -> dict[str, Any]:
    frac = Fraction(count, total)
    return {
        "numerator": count,
        "denominator": total,
        "reduced_numerator": frac.numerator,
        "reduced_denominator": frac.denominator,
        "value": float(frac),
        "exact": f"{frac.numerator}/{frac.denominator}",
    }


def _check_site_id(site_id: Any) -> str:
    if type(site_id) is not str or not site_id:
        raise WN3RefreshError("invalid_site", "'site_id' must be a non-empty string.")
    if _RAW_COORD_PAIR_RE.fullmatch(site_id):
        raise WN3RefreshError(
            "private_coordinates_forbidden",
            "Raw coordinate pairs are forbidden in 'site_id'; use a named site label.",
        )
    lowered = site_id.lower()
    if any(tok in lowered for tok in ("lat=", "lon=", "lng=", "latitude=", "longitude=", "gps=")):
        raise WN3RefreshError(
            "private_coordinates_forbidden",
            "Raw coordinate labels are forbidden in 'site_id'; use a named site label.",
        )
    if not _SITE_ID_RE.fullmatch(site_id):
        raise WN3RefreshError(
            "invalid_site",
            "'site_id' must match lowercase safe identifier characters (a-z, 0-9, . _ -).",
        )
    return site_id


def _validate_value(field: str, value: Any) -> tuple[float | None, str | None]:
    """Validate a single native member value; return (float_or_None, error_reason_or_None)."""
    if value is None:
        return None, "member_missing"
    if type(value) is bool or not isinstance(value, (int, float)):
        return None, "invalid_value"
    fval = float(value)
    if math.isnan(fval):
        return None, "native_mask"
    if math.isinf(fval):
        return None, "non_finite"
    if field.endswith("cloud_cover"):
        if not (0.0 <= fval <= 1.0):
            return None, "invalid_value"
    elif "temperature" in field:
        if not (_TEMPERATURE_MIN_K <= fval <= _TEMPERATURE_MAX_K):
            return None, "invalid_value"
    elif "wind" in field:
        if abs(fval) > _WIND_MAX_ABS_MS:
            return None, "invalid_value"
    return fval, None


def _quantile(sorted_vals: Sequence[float], q: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def _describe_values(values: Sequence[float | None]) -> dict[str, Any]:
    """Compute strictly descriptive summary statistics without substituting missing members."""
    if len(values) != MEMBER_COUNT:
        raise WN3RefreshError("invalid_member_identity", "Statistics require exactly 64 member slots.")
    present = sorted(v for v in values if v is not None)
    avail = len(present)
    missing = MEMBER_COUNT - avail
    mean_present = (sum(present) / avail) if avail > 0 else None
    p10 = _quantile(present, 0.10)
    p50 = _quantile(present, 0.50)
    p90 = _quantile(present, 0.90)
    spread = (p90 - p10) if (p90 is not None and p10 is not None) else None
    return {
        "is_native_trajectory": False,
        "role": "descriptive_summary_only",
        "never_substitute_for_missing_members": True,
        "expected_member_count": MEMBER_COUNT,
        "available_member_count": avail,
        "missing_member_count": missing,
        "present_mass": _fraction_dict(avail, MEMBER_COUNT),
        "missing_mass": _fraction_dict(missing, MEMBER_COUNT),
        "partial_sample_warning": missing > 0,
        "complete_ensemble_mean": mean_present if missing == 0 else None,
        "mean_over_present_members_only": mean_present,
        "p10": p10,
        "p50": p50,
        "p90": p90,
        "spread_p90_p10": spread,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


def _validate_sites(sites: Sequence[CandidateSite]) -> tuple[CandidateSite, ...]:
    if not sites:
        raise WN3RefreshError("invalid_site", "At least one CandidateSite is required.")
    seen_ids: set[str] = set()
    seen_cells: set[int] = set()
    result: list[CandidateSite] = []
    for site in sites:
        if not isinstance(site, CandidateSite):
            raise WN3RefreshError("invalid_site", "Expected CandidateSite instances.")
        if site.site_id in seen_ids or site.cell_id in seen_cells:
            raise WN3RefreshError("invalid_site", "Candidate sites must have unique site_id and cell_id.")
        seen_ids.add(site.site_id)
        seen_cells.add(site.cell_id)
        result.append(site)
    return tuple(result)


def _validate_fields(fields: Sequence[str]) -> tuple[str, ...]:
    if not fields:
        raise WN3RefreshError("invalid_field", "At least one WeatherNext 3 field is required.")
    seen: set[str] = set()
    result: list[str] = []
    for field in fields:
        if type(field) is not str or field not in ALLOWED_FIELD_UNITS:
            raise WN3RefreshError("invalid_field", f"Unsupported WeatherNext 3 field '{field}'.")
        if field in seen:
            raise WN3RefreshError("invalid_field", f"Duplicate field '{field}'.")
        seen.add(field)
        result.append(field)
    return tuple(result)


def _validate_evidence_kind(evidence_kind: str) -> str:
    if type(evidence_kind) is not str or evidence_kind not in EVIDENCE_KINDS:
        raise WN3RefreshError(
            "invalid_input",
            f"'evidence_kind' must be one of: {', '.join(EVIDENCE_KINDS)}.",
        )
    return evidence_kind


def _validate_units_for_field(field: str, units: Any) -> str:
    allowed = ALLOWED_FIELD_UNITS[field]
    if type(units) is not str or units not in allowed:
        raise WN3RefreshError(
            "invalid_units",
            f"Field '{field}' units '{units}' not in verified native units {sorted(allowed)}.",
        )
    return units


@dataclass(frozen=True)
class CandidateSite:
    """Named regional candidate site mapped to a canonical res_0p1 grid cell index.

    Contains no raw private latitude/longitude coordinates.
    """

    site_id: str
    cell_id: int

    def __post_init__(self) -> None:
        _check_site_id(self.site_id)
        if type(self.cell_id) is not int or not (0 <= self.cell_id < GRID_CELL_COUNT):
            raise WN3RefreshError(
                "invalid_cell_id",
                f"'cell_id' must be an integer in 0..{GRID_CELL_COUNT - 1}.",
            )

    @property
    def footprint_key(self) -> str:
        """Coordinate-free spatial footprint identifier safe for cache keys and logs."""
        return f"wn3-cell-{self.cell_id}-{self.site_id}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "site_id": self.site_id,
            "cell_id": self.cell_id,
            "footprint_key": self.footprint_key,
        }


@dataclass(frozen=True)
class WN3EventWindow:
    """Bounded hourly UTC event window anchored to a WeatherNext 3 initialization run."""

    run_utc: str
    valid_start_utc: str
    valid_end_utc: str
    decision_cutoff_utc: str

    def __post_init__(self) -> None:
        run_dt = _parse_utc(self.run_utc, "run_utc")
        start_dt = _parse_utc(self.valid_start_utc, "valid_start_utc")
        end_dt = _parse_utc(self.valid_end_utc, "valid_end_utc")
        cutoff_dt = _parse_utc(self.decision_cutoff_utc, "decision_cutoff_utc")
        for label, dt in (
            ("run_utc", run_dt),
            ("valid_start_utc", start_dt),
            ("valid_end_utc", end_dt),
        ):
            if dt != dt.replace(minute=0, second=0, microsecond=0):
                raise WN3RefreshError("invalid_window", f"'{label}' must fall on a whole UTC hour.")
        if end_dt < start_dt:
            raise WN3RefreshError("invalid_window", "'valid_end_utc' must be >= 'valid_start_utc'.")
        hours = (end_dt - start_dt) // HOUR + 1
        if hours > MAX_LEAD_HOURS:
            raise WN3RefreshError(
                "window_too_large",
                f"Requested window ({hours}h) exceeds maximum bounded WeatherNext 3 horizon ({MAX_LEAD_HOURS}h).",
            )
        object.__setattr__(self, "run_utc", _format_utc(run_dt))
        object.__setattr__(self, "valid_start_utc", _format_utc(start_dt))
        object.__setattr__(self, "valid_end_utc", _format_utc(end_dt))
        object.__setattr__(self, "decision_cutoff_utc", _format_utc(cutoff_dt))

    @property
    def run_dt(self) -> datetime:
        return _parse_utc(self.run_utc, "run_utc")

    @property
    def start_dt(self) -> datetime:
        return _parse_utc(self.valid_start_utc, "valid_start_utc")

    @property
    def end_dt(self) -> datetime:
        return _parse_utc(self.valid_end_utc, "valid_end_utc")

    @property
    def cutoff_dt(self) -> datetime:
        return _parse_utc(self.decision_cutoff_utc, "decision_cutoff_utc")

    @property
    def valid_times_utc(self) -> tuple[str, ...]:
        count = (self.end_dt - self.start_dt) // HOUR + 1
        return tuple(_format_utc(self.start_dt + i * HOUR) for i in range(count))

    @property
    def leads(self) -> tuple[int, ...]:
        run_dt = self.run_dt
        return tuple((self.start_dt + i * HOUR - run_dt) // HOUR for i in range(len(self.valid_times_utc)))

    @property
    def in_horizon_leads(self) -> tuple[int, ...]:
        return tuple(lead for lead in self.leads if MIN_LEAD_HOURS <= lead <= MAX_LEAD_HOURS)

    @property
    def out_of_horizon_leads(self) -> tuple[int, ...]:
        return tuple(lead for lead in self.leads if not (MIN_LEAD_HOURS <= lead <= MAX_LEAD_HOURS))

    @property
    def lead_range_boundary(self) -> str:
        leads = self.leads
        if all(MIN_LEAD_HOURS <= l <= MAX_LEAD_HOURS for l in leads):
            return "within_horizon"
        if all(l > MAX_LEAD_HOURS for l in leads):
            return "beyond_horizon"
        if all(l < MIN_LEAD_HOURS for l in leads):
            return "before_first_lead"
        return "partial_boundary_overlap"

    @property
    def completely_out_of_horizon(self) -> bool:
        return len(self.in_horizon_leads) == 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_utc": self.run_utc,
            "run_local": _local_display(self.run_utc),
            "valid_start_utc": self.valid_start_utc,
            "valid_start_local": _local_display(self.valid_start_utc),
            "valid_end_utc": self.valid_end_utc,
            "valid_end_local": _local_display(self.valid_end_utc),
            "decision_cutoff_utc": self.decision_cutoff_utc,
            "decision_cutoff_local": _local_display(self.decision_cutoff_utc),
            "display_timezone": DISPLAY_TIMEZONE,
            "hour_count": len(self.valid_times_utc),
            "lead_min": min(self.leads),
            "lead_max": max(self.leads),
            "in_horizon_leads": list(self.in_horizon_leads),
            "out_of_horizon_leads": list(self.out_of_horizon_leads),
            "lead_range_boundary": self.lead_range_boundary,
            "max_lead_hours": MAX_LEAD_HOURS,
        }


def bounded_wn3_ceilings(
    *,
    max_requests: int = DEFAULT_WN3_MAX_REQUESTS,
    max_bytes: int = DEFAULT_WN3_MAX_BYTES,
    max_cost_usd: Decimal | float | int | str = DEFAULT_MAX_COST_USD,
) -> BudgetCeilings:
    """Construct budget ceilings bounded by the M6 WeatherNext 3 cap ($0 default, $20 max)."""
    cost_micro = _to_microusd(max_cost_usd, "max_cost_usd")
    cap_micro = _to_microusd(M6_MAX_COST_USD, "M6_MAX_COST_USD")
    if cost_micro > cap_micro:
        raise WN3RefreshError(
            "cost_ceiling_exceeds_m6_cap",
            f"Requested max_cost_usd exceeds M6 cap of ${M6_MAX_COST_USD} USD.",
        )
    return BudgetCeilings(max_requests=max_requests, max_bytes=max_bytes, max_cost_usd=max_cost_usd)


def slice_cache_key(
    site: CandidateSite,
    field: str,
    window: WN3EventWindow,
    *,
    revision: str,
) -> CacheKey:
    """Build the canonical ProviderCachePolicy key for one 64-member site×field×window slice."""
    _validate_sites((site,))
    _validate_fields((field,))
    if not isinstance(revision, str) or not _REVISION_RE.fullmatch(revision):
        raise WN3RefreshError("invalid_revision", "'revision' must be a safe non-empty identifier.")
    return CacheKey(
        provider_id=PROVIDER_ID,
        product_id=PRODUCT_ID,
        spatial_footprint=site.footprint_key,
        field=field,
        member_id=SLICE_MEMBER_KEY,
        revision=revision,
        release_utc=None,
        valid_start_utc=window.valid_start_utc,
        valid_end_utc=window.valid_end_utc,
    )


def encode_slice_payload(
    *,
    site: CandidateSite,
    field: str,
    units: str,
    run_utc: str,
    revision: str,
    valid_times_utc: Sequence[str],
    member_values: dict[int, Sequence[float | None]] | dict[str, Sequence[float | None]],
    evidence_kind: str,
    release_utc: str | None = None,
    readiness_utc: str | None = None,
    gap_reasons: dict[int, Sequence[str | None]] | dict[str, Sequence[str | None]] | None = None,
) -> bytes:
    """Serialize a 64-member WeatherNext 3 slice preserving explicit member IDs and gaps.

    Accepts member keys ``0..63`` (int) or ``member-00..member-63`` (str). Missing
    members are encoded as ``None`` arrays with explicit gap reasons; never filled
    with ensemble means.
    """
    _validate_sites((site,))
    _validate_fields((field,))
    _validate_units_for_field(field, units)
    _validate_evidence_kind(evidence_kind)
    run_str = _parse_utc_str(run_utc, "run_utc")
    valid_strs = [_parse_utc_str(t, "valid_times_utc") for t in valid_times_utc]
    if not valid_strs:
        raise WN3RefreshError("invalid_window", "'valid_times_utc' must be non-empty.")
    if not isinstance(revision, str) or not _REVISION_RE.fullmatch(revision):
        raise WN3RefreshError("invalid_revision", "'revision' must be a safe non-empty identifier.")

    normalized_values: dict[str, list[float | None]] = {}
    normalized_gaps: dict[str, list[str | None]] = {}
    for m in MEMBERS:
        label = MEMBER_LABELS[m]
        if m in member_values:
            raw_seq = member_values[m]  # type: ignore[index]
        elif label in member_values:
            raw_seq = member_values[label]  # type: ignore[index]
        else:
            raw_seq = [None] * len(valid_strs)
        if len(raw_seq) != len(valid_strs):
            raise WN3RefreshError(
                "invalid_payload",
                f"Member '{label}' length ({len(raw_seq)}) != valid_times length ({len(valid_strs)}).",
            )
        explicit_gaps = None
        if gap_reasons is not None:
            if m in gap_reasons:
                explicit_gaps = gap_reasons[m]  # type: ignore[index]
            elif label in gap_reasons:
                explicit_gaps = gap_reasons[label]  # type: ignore[index]
        vals_out: list[float | None] = []
        gaps_out: list[str | None] = []
        for idx, raw in enumerate(raw_seq):
            if raw is None:
                reason = "member_missing"
                if explicit_gaps is not None and idx < len(explicit_gaps) and explicit_gaps[idx]:
                    reason = str(explicit_gaps[idx])
                vals_out.append(None)
                gaps_out.append(reason)
            elif type(raw) is bool or not isinstance(raw, (int, float)):
                raise WN3RefreshError("invalid_value", f"Non-numeric value for '{label}' at index {idx}.")
            else:
                fval = float(raw)
                if not math.isfinite(fval):
                    vals_out.append(None)
                    gaps_out.append("native_mask" if math.isnan(fval) else "non_finite")
                else:
                    clean, err = _validate_value(field, fval)
                    if err is not None:
                        raise WN3RefreshError(
                            "invalid_value",
                            f"Value out of native domain for field '{field}' ({label}[{idx}]): {err}.",
                        )
                    vals_out.append(clean)
                    gaps_out.append(None)
        normalized_values[label] = vals_out
        normalized_gaps[label] = gaps_out

    doc: dict[str, Any] = {
        "schema_version": SLICE_PAYLOAD_SCHEMA_VERSION,
        "provider_id": PROVIDER_ID,
        "product_id": PRODUCT_ID,
        "site_id": site.site_id,
        "cell_id": site.cell_id,
        "field": field,
        "units": units,
        "run_utc": run_str,
        "revision": revision,
        "release_utc": _parse_utc_str(release_utc, "release_utc") if release_utc is not None else None,
        "readiness_utc": _parse_utc_str(readiness_utc, "readiness_utc") if readiness_utc is not None else None,
        "evidence_kind": evidence_kind,
        "member_ids": list(MEMBERS),
        "member_labels": list(MEMBER_LABELS),
        "valid_times_utc": valid_strs,
        "values": normalized_values,
        "gap_reasons": normalized_gaps,
        "ensemble_mean_substituted": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }
    _check_no_private_coords(doc, "slice.")
    return canonical_json(doc).encode("utf-8")


def decode_and_validate_slice_payload(
    raw: bytes,
    *,
    expected_site: CandidateSite,
    expected_field: str,
    expected_run_utc: str,
    expected_valid_times_utc: Sequence[str],
    expected_revision: str | None = None,
) -> dict[str, Any]:
    """Strictly decode and validate a cached 64-member slice payload.

    Rejects malformed JSON, forbidden coordinate keys, wrong site/field/units/run/
    member identity, non-finite values, or out-of-domain values without falling back.
    """
    if not isinstance(raw, bytes) or not raw:
        raise WN3RefreshError("corrupt_payload", "Empty or non-bytes slice payload.")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise WN3RefreshError("corrupt_payload", f"Slice payload is not valid UTF-8 JSON: {exc}") from exc
    if type(doc) is not dict:
        raise WN3RefreshError("corrupt_payload", "Slice payload must be a JSON object.")
    _check_no_private_coords(doc, "slice.")

    if doc.get("schema_version") != SLICE_PAYLOAD_SCHEMA_VERSION:
        raise WN3RefreshError("corrupt_payload", "Unsupported slice payload schema_version.")
    if doc.get("provider_id") != PROVIDER_ID or doc.get("product_id") != PRODUCT_ID:
        raise WN3RefreshError("corrupt_payload", "Slice payload provider/product mismatch.")
    if doc.get("site_id") != expected_site.site_id or doc.get("cell_id") != expected_site.cell_id:
        raise WN3RefreshError("corrupt_payload", "Slice payload site_id/cell_id mismatch.")
    if doc.get("field") != expected_field:
        raise WN3RefreshError("corrupt_payload", "Slice payload field mismatch.")
    if expected_revision is not None and doc.get("revision") != expected_revision:
        raise WN3RefreshError("corrupt_payload", "Slice payload revision mismatch.")
    if doc.get("ensemble_mean_substituted") is not False:
        raise WN3RefreshError("ensemble_mean_forbidden", "Slice payload must not substitute ensemble means.")

    units = _validate_units_for_field(expected_field, doc.get("units"))
    evidence_kind = _validate_evidence_kind(doc.get("evidence_kind"))

    try:
        run_str = _parse_utc_str(doc.get("run_utc"), "run_utc")
    except PolicyError as exc:
        raise WN3RefreshError("corrupt_payload", f"Invalid run_utc in slice: {exc.message}") from exc
    if run_str != _parse_utc_str(expected_run_utc, "expected_run_utc"):
        raise WN3RefreshError("corrupt_payload", "Slice payload run_utc mismatch.")

    member_ids = doc.get("member_ids")
    member_labels = doc.get("member_labels")
    if member_ids != list(MEMBERS) or member_labels != list(MEMBER_LABELS):
        raise WN3RefreshError(
            "invalid_member_identity",
            "Slice payload must preserve canonical ordered 64 member IDs (0..63 / member-00..member-63).",
        )

    valid_raw = doc.get("valid_times_utc")
    if type(valid_raw) is not list:
        raise WN3RefreshError("corrupt_payload", "Slice payload missing valid_times_utc list.")
    try:
        valid_strs = [_parse_utc_str(t, "valid_times_utc") for t in valid_raw]
    except PolicyError as exc:
        raise WN3RefreshError("corrupt_payload", f"Invalid valid_times_utc in slice: {exc.message}") from exc

    expected_strs = [_parse_utc_str(t, "expected_valid_times_utc") for t in expected_valid_times_utc]
    valid_index = {t: i for i, t in enumerate(valid_strs)}
    if len(valid_index) != len(valid_strs):
        raise WN3RefreshError("corrupt_payload", "Duplicate valid_times_utc in slice payload.")

    raw_values = doc.get("values")
    raw_gaps = doc.get("gap_reasons")
    if type(raw_values) is not dict or set(raw_values.keys()) != set(MEMBER_LABELS):
        raise WN3RefreshError(
            "invalid_member_identity",
            "Slice payload 'values' must contain exactly member-00..member-63 keys.",
        )
    if raw_gaps is not None and (type(raw_gaps) is not dict or not set(raw_gaps.keys()).issubset(set(MEMBER_LABELS))):
        raise WN3RefreshError("corrupt_payload", "Slice payload 'gap_reasons' has invalid member keys.")

    # Extract only the requested valid_times_utc; reject corrupt values strictly.
    values_by_member: dict[int, dict[str, float | None]] = {}
    gaps_by_member: dict[int, dict[str, str | None]] = {}
    for m in MEMBERS:
        label = MEMBER_LABELS[m]
        seq = raw_values[label]
        if type(seq) is not list or len(seq) != len(valid_strs):
            raise WN3RefreshError("corrupt_payload", f"Member '{label}' values length mismatch.")
        gap_seq = raw_gaps.get(label) if isinstance(raw_gaps, dict) else None
        if gap_seq is not None and (type(gap_seq) is not list or len(gap_seq) != len(valid_strs)):
            raise WN3RefreshError("corrupt_payload", f"Member '{label}' gap_reasons length mismatch.")
        m_vals: dict[str, float | None] = {}
        m_gaps: dict[str, str | None] = {}
        for t in expected_strs:
            if t not in valid_index:
                m_vals[t] = None
                m_gaps[t] = "lead_not_retained"
                continue
            idx = valid_index[t]
            raw_v = seq[idx]
            if raw_v is None:
                reason = "member_missing"
                if gap_seq is not None and gap_seq[idx]:
                    reason = str(gap_seq[idx])
                m_vals[t] = None
                m_gaps[t] = reason
            else:
                clean, err = _validate_value(expected_field, raw_v)
                if err is not None:
                    raise WN3RefreshError(
                        "invalid_value",
                        f"Corrupt native value for {expected_field} ({label} at {t}): {err}.",
                    )
                m_vals[t] = clean
                m_gaps[t] = None
        values_by_member[m] = m_vals
        gaps_by_member[m] = m_gaps

    return {
        "units": units,
        "evidence_kind": evidence_kind,
        "revision": doc.get("revision"),
        "release_utc": doc.get("release_utc"),
        "readiness_utc": doc.get("readiness_utc"),
        "values_by_member": values_by_member,
        "gaps_by_member": gaps_by_member,
    }


def _assemble_result(
    *,
    status: str,
    reason: str | None,
    window: WN3EventWindow,
    sites: tuple[CandidateSite, ...],
    fields: tuple[str, ...],
    evidence_kind: str,
    trajectories: dict[int, dict[str, dict[str, dict[str, float | None]]]],
    gaps_by_member: dict[int, dict[str, dict[str, dict[str, str | None]]]],
    slice_statuses: list[dict[str, Any]],
    units_by_field: dict[str, str | None],
    missing_fields: list[str],
    cache_hits: int,
    network_fetches: int,
    shared_inflight: int,
    rejected_count: int,
    next_check: dict[str, Any] | None,
    provenance: dict[str, Any],
    now_utc: str,
) -> dict[str, Any]:
    """Assemble the canonical WN3 refresh result with verified missing-mass conservation."""
    paired_complete: list[int] = []
    missing_ids: list[int] = []
    member_gaps_detail: list[dict[str, Any]] = []
    valid_times = window.valid_times_utc

    for m in MEMBERS:
        m_missing = False
        for site in sites:
            for field in fields:
                for t in valid_times:
                    val = trajectories[m][site.site_id][field][t]
                    if val is None:
                        m_missing = True
                        gap_reason = gaps_by_member[m][site.site_id][field][t] or "missing"
                        member_gaps_detail.append({
                            "member_id": m,
                            "member_label": MEMBER_LABELS[m],
                            "site_id": site.site_id,
                            "field": field,
                            "valid_utc": t,
                            "reason": gap_reason,
                        })
        if m_missing:
            missing_ids.append(m)
        else:
            paired_complete.append(m)

    # Strict conservation invariant: present + missing == 64 (no renormalization).
    assert len(paired_complete) + len(missing_ids) == MEMBER_COUNT
    present_mass = _fraction_dict(len(paired_complete), MEMBER_COUNT)
    missing_mass = _fraction_dict(len(missing_ids), MEMBER_COUNT)

    # Build strictly separated descriptive statistics per (site, field, valid_utc).
    statistics: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for site in sites:
        s_stats: dict[str, dict[str, dict[str, Any]]] = {}
        for field in fields:
            f_stats: dict[str, dict[str, Any]] = {}
            for t in valid_times:
                col = [trajectories[m][site.site_id][field][t] for m in MEMBERS]
                f_stats[t] = _describe_values(col)
            s_stats[field] = f_stats
        statistics[site.site_id] = s_stats

    # Serialize trajectories keyed by canonical member-XX labels.
    traj_out: dict[str, dict[str, dict[str, dict[str, float | None]]]] = {
        MEMBER_LABELS[m]: trajectories[m] for m in MEMBERS
    }

    return {
        "schema_version": WN3_REFRESH_SCHEMA_VERSION,
        "status": status,
        "reason": reason,
        "provider_id": PROVIDER_ID,
        "product_id": PRODUCT_ID,
        "evidence_kind": evidence_kind,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "ensemble_mean_substituted": False,
        "display_timezone": DISPLAY_TIMEZONE,
        "evaluated_utc": now_utc,
        "evaluated_local": _local_display(now_utc),
        "window": window.as_dict(),
        "sites": [s.as_dict() for s in sites],
        "fields": list(fields),
        "units": dict(units_by_field),
        "missing_fields": sorted(missing_fields),
        "member_identity": {
            "expected_member_count": MEMBER_COUNT,
            "expected_member_ids": list(MEMBERS),
            "expected_member_labels": list(MEMBER_LABELS),
            "paired_complete_members": len(paired_complete),
            "paired_complete_member_ids": paired_complete,
            "paired_complete_member_labels": [MEMBER_LABELS[m] for m in paired_complete],
            "missing_member_count": len(missing_ids),
            "missing_member_ids": missing_ids,
            "missing_member_labels": [MEMBER_LABELS[m] for m in missing_ids],
            "present_mass": present_mass,
            "missing_mass": missing_mass,
            "mass_conservation_ok": (len(paired_complete) + len(missing_ids) == MEMBER_COUNT),
            "member_gaps": member_gaps_detail,
        },
        "trajectories": traj_out,
        "statistics": {
            "is_native_trajectory": False,
            "role": "descriptive_summary_only",
            "never_substitute_for_missing_members": True,
            "by_site": statistics,
        },
        "cache": {
            "cache_hits": cache_hits,
            "network_fetches": network_fetches,
            "shared_inflight": shared_inflight,
            "rejected_count": rejected_count,
            "slices": slice_statuses,
        },
        "next_check": next_check,
        "provenance": provenance,
    }


def _empty_grid(
    sites: tuple[CandidateSite, ...],
    fields: tuple[str, ...],
    valid_times: tuple[str, ...],
    default_reason: str,
) -> tuple[
    dict[int, dict[str, dict[str, dict[str, float | None]]]],
    dict[int, dict[str, dict[str, dict[str, str | None]]]],
]:
    trajectories = {
        m: {s.site_id: {f: {t: None for t in valid_times} for f in fields} for s in sites}
        for m in MEMBERS
    }
    gaps = {
        m: {s.site_id: {f: {t: default_reason for t in valid_times} for f in fields} for s in sites}
        for m in MEMBERS
    }
    return trajectories, gaps


def refresh_wn3_candidates(
    policy: ProviderCachePolicy,
    *,
    window: WN3EventWindow,
    sites: Sequence[CandidateSite],
    fields: Sequence[str],
    revision: str,
    fetch_slice: Callable[[CandidateSite, str, WN3EventWindow], FetchResult | bytes] | None = None,
    expires_utc: str | None = None,
    pricing: PricingDeclaration | None = None,
    rights: TransferRights | None = None,
    evidence_kind: str = "provider",
    estimated_bytes_per_slice: int = DEFAULT_ESTIMATED_SLICE_BYTES,
    now_utc: str | None = None,
    cache_only: bool = False,
) -> dict[str, Any]:
    """Refresh or read cached 64-member WeatherNext 3 slices through ``ProviderCachePolicy``.

    All cache hits, single-flight deduplication, pre-network budget/pricing/expiry/
    revocation checks, and ADR 0001 ``decision_cutoff_utc`` filtering are delegated
    to ``policy``.
    """
    if not isinstance(policy, ProviderCachePolicy):
        raise WN3RefreshError("invalid_policy", "Expected ProviderCachePolicy instance.")
    if not isinstance(window, WN3EventWindow):
        raise WN3RefreshError("invalid_window", "Expected WN3EventWindow instance.")
    norm_sites = _validate_sites(sites)
    norm_fields = _validate_fields(fields)
    _validate_evidence_kind(evidence_kind)
    if not isinstance(revision, str) or not _REVISION_RE.fullmatch(revision):
        raise WN3RefreshError("invalid_revision", "'revision' must be a safe non-empty identifier.")
    now_str = _parse_utc_str(now_utc, "now_utc") if now_utc is not None else policy._current_utc(None)

    valid_times = window.valid_times_utc
    lead_by_time = dict(zip(valid_times, window.leads))

    # Out-of-horizon short-circuit: never issue network calls or invent conditions.
    if window.completely_out_of_horizon:
        trajectories, gaps = _empty_grid(norm_sites, norm_fields, valid_times, "out_of_horizon")
        check = next_useful_check(
            window.valid_start_utc, now_str, horizon_hours=MAX_LEAD_HOURS, cadence_hours=6
        )
        return _assemble_result(
            status="unavailable",
            reason="out_of_horizon",
            window=window,
            sites=norm_sites,
            fields=norm_fields,
            evidence_kind=evidence_kind,
            trajectories=trajectories,
            gaps_by_member=gaps,
            slice_statuses=[],
            units_by_field={f: None for f in norm_fields},
            missing_fields=list(norm_fields),
            cache_hits=0,
            network_fetches=0,
            shared_inflight=0,
            rejected_count=0,
            next_check=check,
            provenance={
                "source": f"{PROVIDER_ID}/{PRODUCT_ID}",
                "revision": revision,
                "release_utc": None,
                "received_utc": None,
                "expires_utc": None,
                "decision_cutoff_utc": window.decision_cutoff_utc,
                "rights": None,
            },
            now_utc=now_str,
        )

    trajectories, gaps = _empty_grid(norm_sites, norm_fields, valid_times, "missing")
    # Mark out-of-horizon boundary hours explicitly before reading slices.
    for t in valid_times:
        lead = lead_by_time[t]
        if not (MIN_LEAD_HOURS <= lead <= MAX_LEAD_HOURS):
            boundary_reason = "before_first_lead" if lead < MIN_LEAD_HOURS else "out_of_horizon"
            for m in MEMBERS:
                for s in norm_sites:
                    for f in norm_fields:
                        gaps[m][s.site_id][f][t] = boundary_reason

    slice_statuses: list[dict[str, Any]] = []
    units_by_field: dict[str, str | None] = {f: None for f in norm_fields}
    fields_with_any_data: set[str] = set()
    cache_hits = 0
    network_fetches = 0
    shared_inflight = 0
    rejected_count = 0
    receipts: list[str] = []
    releases: list[str] = []
    expiries: list[str] = []
    observed_evidence_kinds: set[str] = set()
    rights_summary: dict[str, Any] | None = None

    for site in norm_sites:
        for field in norm_fields:
            key = slice_cache_key(site, field, window, revision=revision)
            slice_info: dict[str, Any] = {
                "site_id": site.site_id,
                "cell_id": site.cell_id,
                "footprint_key": key.spatial_footprint,
                "field": field,
                "key_id": key.key_id(),
                "status": "unavailable",
                "freshness_status": "unavailable",
                "reason": None,
                "from_cache": False,
                "network_fetches": 0,
                "shared_inflight": False,
            }
            if cache_only or fetch_slice is None:
                lookup = policy.get(key, now_utc=now_str, decision_cutoff_utc=window.decision_cutoff_utc)
            else:
                if expires_utc is None or pricing is None or rights is None:
                    raise WN3RefreshError(
                        "invalid_request",
                        "Live/guarded refresh requires explicit expires_utc, pricing, and rights.",
                    )
                req = TransferRequest(
                    key=key,
                    expires_utc=expires_utc,
                    estimated_bytes=estimated_bytes_per_slice,
                    pricing=pricing,
                    rights=rights,
                    units=CANONICAL_FIELD_UNITS[field],
                    evidence_kind=evidence_kind,
                    metadata={
                        "schema_version": SLICE_PAYLOAD_SCHEMA_VERSION,
                        "site_id": site.site_id,
                        "cell_id": site.cell_id,
                        "run_utc": window.run_utc,
                    },
                    decision_cutoff_utc=window.decision_cutoff_utc,
                )
                try:
                    lookup = policy.get_or_fetch(
                        req,
                        lambda s=site, f=field, w=window: fetch_slice(s, f, w),
                        now_utc=now_str,
                    )
                except TransferRejectedError as exc:
                    rejected_count += 1
                    slice_info["status"] = "unavailable"
                    slice_info["freshness_status"] = "expired" if exc.code == "expired_request" else "unavailable"
                    slice_info["reason"] = exc.code
                    slice_statuses.append(slice_info)
                    for m in MEMBERS:
                        for t in valid_times:
                            if MIN_LEAD_HOURS <= lead_by_time[t] <= MAX_LEAD_HOURS:
                                gaps[m][site.site_id][field][t] = exc.code
                    continue

            slice_info["from_cache"] = lookup.from_cache
            slice_info["network_fetches"] = lookup.network_fetches
            slice_info["shared_inflight"] = lookup.shared_inflight
            network_fetches += lookup.network_fetches
            if lookup.from_cache:
                cache_hits += 1
            if lookup.shared_inflight:
                shared_inflight += 1

            if lookup.status not in ("hit", "fetched") or lookup.payload is None or lookup.record is None:
                reason = lookup.reason or "unavailable"
                slice_info["status"] = "unavailable"
                slice_info["freshness_status"] = lookup.freshness_status
                slice_info["reason"] = reason
                slice_statuses.append(slice_info)
                for m in MEMBERS:
                    for t in valid_times:
                        if MIN_LEAD_HOURS <= lead_by_time[t] <= MAX_LEAD_HOURS:
                            gaps[m][site.site_id][field][t] = reason
                continue

            try:
                _validate_units_for_field(field, lookup.record.get("units"))
                decoded = decode_and_validate_slice_payload(
                    lookup.payload,
                    expected_site=site,
                    expected_field=field,
                    expected_run_utc=window.run_utc,
                    expected_valid_times_utc=valid_times,
                    expected_revision=revision,
                )
            except WN3RefreshError as exc:
                slice_info["status"] = "unavailable"
                slice_info["freshness_status"] = "unverified"
                slice_info["reason"] = exc.code
                slice_statuses.append(slice_info)
                for m in MEMBERS:
                    for t in valid_times:
                        if MIN_LEAD_HOURS <= lead_by_time[t] <= MAX_LEAD_HOURS:
                            gaps[m][site.site_id][field][t] = exc.code
                continue

            # Populate only in-horizon valid hours; preserve boundary reasons untouched.
            units_by_field[field] = decoded["units"]
            observed_evidence_kinds.add(decoded["evidence_kind"])
            receipts.append(lookup.record["received_utc"])
            if lookup.record.get("release_utc") is not None:
                releases.append(lookup.record["release_utc"])
            expiries.append(lookup.record["expires_utc"])
            rights_summary = lookup.record.get("rights")

            any_present = False
            for m in MEMBERS:
                for t in valid_times:
                    if not (MIN_LEAD_HOURS <= lead_by_time[t] <= MAX_LEAD_HOURS):
                        continue
                    val = decoded["values_by_member"][m][t]
                    gap = decoded["gaps_by_member"][m][t]
                    trajectories[m][site.site_id][field][t] = val
                    gaps[m][site.site_id][field][t] = gap
                    if val is not None:
                        any_present = True
            if any_present:
                fields_with_any_data.add(field)
            slice_info["status"] = "available"
            slice_info["freshness_status"] = lookup.freshness_status
            slice_info["reason"] = None
            slice_statuses.append(slice_info)

    missing_fields = [f for f in norm_fields if f not in fields_with_any_data]
    avail_slices = sum(1 for s in slice_statuses if s["status"] == "available")

    if avail_slices == 0:
        overall_status = "unavailable"
        reasons = {s["reason"] for s in slice_statuses if s["reason"]}
        overall_reason = sorted(reasons)[0] if len(reasons) == 1 else ("multiple_unavailable" if reasons else "missing")
        check = next_useful_check(window.valid_start_utc, now_str, horizon_hours=MAX_LEAD_HOURS, cadence_hours=6)
    elif missing_fields or avail_slices < len(slice_statuses) or window.out_of_horizon_leads:
        overall_status = "partial"
        overall_reason = "missing_field" if missing_fields else (
            "partial_boundary_overlap" if window.out_of_horizon_leads else "partial_coverage"
        )
        check = next_useful_check(window.valid_start_utc, now_str, horizon_hours=MAX_LEAD_HOURS, cadence_hours=6)
    else:
        # Check whether any single member is missing anywhere.
        any_member_missing = any(
            trajectories[m][s.site_id][f][t] is None
            for m in MEMBERS for s in norm_sites for f in norm_fields for t in valid_times
        )
        overall_status = "partial" if any_member_missing else "available"
        overall_reason = "missing_members" if any_member_missing else None
        check = None

    effective_evidence = (
        next(iter(observed_evidence_kinds))
        if len(observed_evidence_kinds) == 1
        else (evidence_kind if not observed_evidence_kinds else "unknown")
    )

    return _assemble_result(
        status=overall_status,
        reason=overall_reason,
        window=window,
        sites=norm_sites,
        fields=norm_fields,
        evidence_kind=effective_evidence,
        trajectories=trajectories,
        gaps_by_member=gaps,
        slice_statuses=slice_statuses,
        units_by_field=units_by_field,
        missing_fields=missing_fields,
        cache_hits=cache_hits,
        network_fetches=network_fetches,
        shared_inflight=shared_inflight,
        rejected_count=rejected_count,
        next_check=check,
        provenance={
            "source": f"{PROVIDER_ID}/{PRODUCT_ID}",
            "revision": revision,
            "release_utc": max(releases) if releases else None,
            "received_utc": max(receipts) if receipts else None,
            "expires_utc": min(expiries) if expiries else None,
            "decision_cutoff_utc": window.decision_cutoff_utc,
            "rights": rights_summary,
        },
        now_utc=now_str,
    )


def _check_private_ro_db(path: Path) -> Path:
    expanded = path.expanduser()
    resolved = expanded.resolve()
    if not expanded.is_absolute() or resolved != expanded.absolute():
        raise WN3RefreshError("invalid_db_path", "Retained DB path must be an absolute non-symlink path.")
    info = resolved.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or (info.st_mode & 0o077):
        raise WN3RefreshError("invalid_db_permissions", "Retained DB must be owner-only regular file (0600).")
    return resolved


def read_retained_wn3_slice(
    db_path: str | Path,
    *,
    run_utc: str,
    revision: str,
    sites: Sequence[CandidateSite],
    fields: Sequence[str],
    valid_start_utc: str,
    valid_end_utc: str,
    decision_cutoff_utc: str,
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Read-only immutable replay of a retained M5 WeatherNext 3 SQLite archive.

    Uses only the Python standard library (``struct.unpack('<128f', ...)``), never
    modifies the database, never exposes the database path in its returned dict,
    and preserves all 64 native member IDs and missing mass under ADR 0001/0002.
    """
    norm_sites = _validate_sites(sites)
    norm_fields = _validate_fields(fields)
    window = WN3EventWindow(
        run_utc=run_utc,
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_end_utc,
        decision_cutoff_utc=decision_cutoff_utc,
    )
    if not isinstance(revision, str) or not _SHA256_RE.fullmatch(revision):
        raise WN3RefreshError("invalid_revision", "Retained replay requires a 64-char hex revision digest.")
    now_str = _parse_utc_str(now_utc, "now_utc") if now_utc is not None else _format_utc(datetime.now(timezone.utc))
    now_dt = _parse_utc(now_str, "now_utc")
    cutoff_dt = window.cutoff_dt
    valid_times = window.valid_times_utc
    lead_by_time = dict(zip(valid_times, window.leads))

    try:
        safe_path = _check_private_ro_db(Path(db_path))
    except FileNotFoundError:
        trajectories, gaps = _empty_grid(norm_sites, norm_fields, valid_times, "retained_db_missing")
        return _assemble_result(
            status="unavailable",
            reason="retained_db_missing",
            window=window,
            sites=norm_sites,
            fields=norm_fields,
            evidence_kind="retained",
            trajectories=trajectories,
            gaps_by_member=gaps,
            slice_statuses=[],
            units_by_field={f: None for f in norm_fields},
            missing_fields=list(norm_fields),
            cache_hits=0,
            network_fetches=0,
            shared_inflight=0,
            rejected_count=0,
            next_check=next_useful_check(window.valid_start_utc, now_str, horizon_hours=MAX_LEAD_HOURS),
            provenance={"source": RETAINED_SOURCE, "revision": revision, "decision_cutoff_utc": window.decision_cutoff_utc},
            now_utc=now_str,
        )

    uri = f"{safe_path.as_uri()}?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        uv = db.execute("PRAGMA user_version").fetchone()
        if uv != (RETAINED_SCHEMA_USER_VERSION,):
            raise WN3RefreshError("invalid_db_schema", "Unsupported retained WN3 SQLite user_version.")

        run_iso_matches = (window.run_utc, window.run_dt.isoformat())
        row = db.execute(
            "SELECT metadata FROM snapshots WHERE revision=? AND (run=? OR run=?)",
            (revision, run_iso_matches[0], run_iso_matches[1]),
        ).fetchone()
        if row is None:
            trajectories, gaps = _empty_grid(norm_sites, norm_fields, valid_times, "revision_not_indexed")
            return _assemble_result(
                status="unavailable",
                reason="revision_not_indexed",
                window=window,
                sites=norm_sites,
                fields=norm_fields,
                evidence_kind="retained",
                trajectories=trajectories,
                gaps_by_member=gaps,
                slice_statuses=[],
                units_by_field={f: None for f in norm_fields},
                missing_fields=list(norm_fields),
                cache_hits=0,
                network_fetches=0,
                shared_inflight=0,
                rejected_count=0,
                next_check=next_useful_check(window.valid_start_utc, now_str, horizon_hours=MAX_LEAD_HOURS),
                provenance={"source": RETAINED_SOURCE, "revision": revision, "decision_cutoff_utc": window.decision_cutoff_utc},
                now_utc=now_str,
            )

        meta = json.loads(row[0])
        if meta.get("rights") != RETAINED_RIGHTS:
            default_reason = "rights_invalid"
        elif _parse_utc(meta["expires"], "expires") <= max(now_dt, cutoff_dt):
            default_reason = "snapshot_expired"
        elif cutoff_dt < window.run_dt:
            default_reason = "run_after_cutoff"
        elif _parse_utc(meta["readiness"], "readiness") > cutoff_dt:
            default_reason = "readiness_after_cutoff"
        else:
            default_reason = "band_not_retained"

        units_meta = meta.get("units", {})
        units_by_field: dict[str, str | None] = {}
        invalid_unit_fields: set[str] = set()
        for f in norm_fields:
            u = units_meta.get(f)
            if u in ALLOWED_FIELD_UNITS[f]:
                units_by_field[f] = u
            else:
                units_by_field[f] = None
                invalid_unit_fields.add(f)

        native_cells = {c["id"]: (idx, c) for idx, c in enumerate(meta.get("cells", []))}
        trajectories, gaps = _empty_grid(norm_sites, norm_fields, valid_times, default_reason)
        receipts: list[str] = []
        fields_with_data: set[str] = set()

        if default_reason == "band_not_retained":
            for t in valid_times:
                lead = lead_by_time[t]
                if not (MIN_LEAD_HOURS <= lead <= MAX_LEAD_HOURS):
                    reason = "before_first_lead" if lead < MIN_LEAD_HOURS else "out_of_horizon"
                    for m in MEMBERS:
                        for s in norm_sites:
                            for f in norm_fields:
                                gaps[m][s.site_id][f][t] = reason
            for s in norm_sites:
                if s.cell_id not in native_cells:
                    for m in MEMBERS:
                        for f in norm_fields:
                            for t in valid_times:
                                if MIN_LEAD_HOURS <= lead_by_time[t] <= MAX_LEAD_HOURS:
                                    gaps[m][s.site_id][f][t] = "cell_not_indexed"
            for f in invalid_unit_fields:
                for m in MEMBERS:
                    for s in norm_sites:
                        for t in valid_times:
                            if MIN_LEAD_HOURS <= lead_by_time[t] <= MAX_LEAD_HOURS:
                                gaps[m][s.site_id][f][t] = "invalid_units"

            in_leads = window.in_horizon_leads
            if in_leads:
                time_by_lead = {lead: t for t, lead in lead_by_time.items()}
                valid_fields = [f for f in norm_fields if f not in invalid_unit_fields]
                if valid_fields:
                    placeholders = ",".join("?" for _ in valid_fields)
                    sample_rows = db.execute(
                        f"""
                        SELECT samples.lead, samples.field, samples.payload, bands.receipt
                        FROM snapshot_bands
                        JOIN bands ON bands.id = snapshot_bands.band
                        JOIN samples ON samples.band = bands.id
                        WHERE snapshot_bands.revision = ?
                          AND samples.lead BETWEEN ? AND ?
                          AND samples.field IN ({placeholders})
                        """,
                        (revision, min(in_leads), max(in_leads), *valid_fields),
                    ).fetchall()
                    for lead, field, payload, band_receipt in sample_rows:
                        if lead not in time_by_lead:
                            continue
                        t = time_by_lead[lead]
                        rec_dt = _parse_utc(band_receipt, "band.receipt")
                        if rec_dt > cutoff_dt:
                            for m in MEMBERS:
                                for s in norm_sites:
                                    if s.cell_id in native_cells:
                                        gaps[m][s.site_id][field][t] = "receipt_after_cutoff"
                            continue
                        if not isinstance(payload, (bytes, bytearray, memoryview)) or len(payload) != RETAINED_PAYLOAD_BYTES:
                            for m in MEMBERS:
                                for s in norm_sites:
                                    if s.cell_id in native_cells:
                                        gaps[m][s.site_id][field][t] = "corrupt_payload"
                            continue
                        floats = struct.unpack(f"<{MEMBER_COUNT * len(RETAINED_ALIASES)}f", bytes(payload))
                        receipts.append(_format_utc(rec_dt))
                        for s in norm_sites:
                            if s.cell_id not in native_cells:
                                continue
                            col_idx = native_cells[s.cell_id][0]
                            for m in MEMBERS:
                                raw_v = floats[m * len(RETAINED_ALIASES) + col_idx]
                                clean, err = _validate_value(field, raw_v)
                                trajectories[m][s.site_id][field][t] = clean
                                gaps[m][s.site_id][field][t] = err
                                if clean is not None:
                                    fields_with_data.add(field)

    missing_fields = [f for f in norm_fields if f not in fields_with_data]
    if default_reason != "band_not_retained":
        status = "unavailable"
        reason = default_reason
        check = next_useful_check(window.valid_start_utc, now_str, horizon_hours=MAX_LEAD_HOURS)
    elif not fields_with_data:
        status = "unavailable"
        reasons = {
            gaps[m][s.site_id][f][t]
            for m in MEMBERS for s in norm_sites for f in norm_fields for t in valid_times
            if gaps[m][s.site_id][f][t]
        }
        reason = sorted(reasons)[0] if len(reasons) == 1 else "missing"
        check = next_useful_check(window.valid_start_utc, now_str, horizon_hours=MAX_LEAD_HOURS)
    else:
        any_missing = any(
            trajectories[m][s.site_id][f][t] is None
            for m in MEMBERS for s in norm_sites for f in norm_fields for t in valid_times
        )
        status = "partial" if (any_missing or missing_fields or window.out_of_horizon_leads) else "available"
        reason = "missing_field" if missing_fields else ("missing_members" if any_missing else None)
        check = None if status == "available" else next_useful_check(window.valid_start_utc, now_str, horizon_hours=MAX_LEAD_HOURS)

    return _assemble_result(
        status=status,
        reason=reason,
        window=window,
        sites=norm_sites,
        fields=norm_fields,
        evidence_kind="retained",
        trajectories=trajectories,
        gaps_by_member=gaps,
        slice_statuses=[],
        units_by_field=units_by_field,
        missing_fields=missing_fields,
        cache_hits=1 if fields_with_data else 0,
        network_fetches=0,
        shared_inflight=0,
        rejected_count=0,
        next_check=check,
        provenance={
            "source": meta.get("source", RETAINED_SOURCE),
            "attribution": meta.get("attribution", RETAINED_ATTRIBUTION),
            "revision": revision,
            "release_utc": None,
            "readiness_utc": _format_utc(_parse_utc(meta["readiness"], "readiness")) if meta.get("readiness") else None,
            "received_utc": max(receipts) if receipts else None,
            "expires_utc": _format_utc(_parse_utc(meta["expires"], "expires")) if meta.get("expires") else None,
            "decision_cutoff_utc": window.decision_cutoff_utc,
            "rights": {
                "licence": meta.get("rights"),
                "store_allowed": True,
                "share_allowed": False,
            },
        },
        now_utc=now_str,
    )


def compare_with_pinned_baseline(candidate: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    """Compare a refresh result against a pinned M5 replay without exposing raw weather values."""
    cand_id = candidate["member_identity"]
    base_id = baseline["member_identity"]
    cand_complete = cand_id["paired_complete_members"]
    base_complete = base_id["paired_complete_members"]
    cand_miss = Fraction(cand_id["missing_mass"]["numerator"], cand_id["missing_mass"]["denominator"])
    base_miss = Fraction(base_id["missing_mass"]["numerator"], base_id["missing_mass"]["denominator"])
    delta_miss = cand_miss - base_miss
    return {
        "schema_version": WN3_REFRESH_SCHEMA_VERSION,
        "candidate_status": candidate["status"],
        "baseline_status": baseline["status"],
        "candidate_evidence_kind": candidate["evidence_kind"],
        "baseline_evidence_kind": baseline["evidence_kind"],
        "candidate_revision": candidate["provenance"].get("revision"),
        "baseline_revision": baseline["provenance"].get("revision"),
        "candidate_receipt_utc": candidate["provenance"].get("received_utc"),
        "baseline_receipt_utc": baseline["provenance"].get("received_utc"),
        "paired_complete_members_delta": cand_complete - base_complete,
        "candidate_paired_complete_members": cand_complete,
        "baseline_paired_complete_members": base_complete,
        "missing_mass_delta_exact": f"{delta_miss.numerator}/{delta_miss.denominator}",
        "missing_mass_delta_value": float(delta_miss),
        "missing_fields_added": sorted(set(candidate["missing_fields"]) - set(baseline["missing_fields"])),
        "missing_fields_resolved": sorted(set(baseline["missing_fields"]) - set(candidate["missing_fields"])),
        "ensemble_mean_substituted": (
            candidate.get("ensemble_mean_substituted", False)
            or baseline.get("ensemble_mean_substituted", False)
        ),
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }


def wn3_refresh_summary(ceilings: BudgetCeilings | None = None) -> dict[str, Any]:
    """Return a JSON-safe, privacy-clean summary of the WeatherNext 3 refresh contract."""
    effective = ceilings if ceilings is not None else bounded_wn3_ceilings()
    return {
        "schema_version": WN3_REFRESH_SCHEMA_VERSION,
        "slice_payload_schema_version": SLICE_PAYLOAD_SCHEMA_VERSION,
        "provider_id": PROVIDER_ID,
        "product_id": PRODUCT_ID,
        "display_timezone": DISPLAY_TIMEZONE,
        "member_count": MEMBER_COUNT,
        "member_labels": [MEMBER_LABELS[0], MEMBER_LABELS[-1]],
        "slice_member_key": SLICE_MEMBER_KEY,
        "fields": list(FIELDS),
        "canonical_units": dict(CANONICAL_FIELD_UNITS),
        "max_lead_hours": MAX_LEAD_HOURS,
        "public_candidate_sites": [
            {"site_id": sid, "cell_id": cid} for sid, cid in sorted(PUBLIC_TOWN_CELLS.items())
        ],
        "default_ceilings": effective.as_dict(),
        "m6_max_cost_usd": str(M6_MAX_COST_USD),
        "preserves_missing_mass": True,
        "separates_statistics_from_trajectories": True,
        "ensemble_mean_substituted": False,
        "decision_cutoff_enforced": True,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "forbidden_coordinate_keys": sorted(FORBIDDEN_COORDINATE_KEYS),
    }
