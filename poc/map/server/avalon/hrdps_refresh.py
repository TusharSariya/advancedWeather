"""ECCC HRDPS cycle-manifest and layer refresh adapter over ProviderCachePolicy.

Covers cloud (total, low, mid, high), precipitation (accumulated APCP with
explicit accumulation bounds and derived step rates), wind (native U/V vector
components preserved alongside derived speed/direction, plus speed/direction
pair compatibility), temperature, and humidity (RH and dewpoint) across
available ECCC HRDPS deterministic leads.

Enforces:
- ADR 0001: Separate cycle init_utc, release_utc, received_utc, valid_utc,
  and expires_utc timestamps; UTC joins; America/St_Johns display; strict
  decision-cutoff filtering excluding manifests and receipts after cutoff.
- ADR 0002: Explicit provider provenance, ECCC attribution/licence, native
  units, member_id="deterministic", explicit unavailable/out-of-coverage
  reporting with no silent fixture fallback, and no uncalibrated trip-success
  probability claims.
- Cycle rollover: Tracks actual published lead availability per cycle per layer.
  Never fabricates unpublished leads in a partially published newer cycle;
  rolls over transparently to an older eligible cycle when available.
- Precipitation invariant: Missing, invalid, baseline-mismatched, or
  non-monotonic/reset accumulation yields explicit unavailable/unknown and
  NEVER a negative precipitation rate or silent zero.
- Privacy & cost: Routes all acquisitions through ProviderCachePolicy with
  pricing_model="free_public", zero USD cost, and strict rejection of private
  coordinate keys or raw lat/lon pairs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import math
from typing import Any, Callable, Mapping, Sequence

from .hr_precip import difference as _precip_difference
from .hr_surface import vector as _speed_dir_to_uv
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    _format_utc,
    canonical_json,
    to_st_johns_display,
)
from .provider_cache_policy import (
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
    CacheKey,
    FetchResult,
    PolicyError,
    PricingDeclaration,
    ProviderCachePolicy,
    TransferRejectedError,
    TransferRequest,
    TransferRights,
    _check_no_private_coords,
    _parse_utc,
    _parse_utc_str,
    _require_nonempty_str,
    _require_nonneg_int,
    _validate_footprint,
    next_useful_check,
)


HRDPS_SCHEMA_VERSION = "avalon-hrdps-refresh/v1"
HRDPS_RECORD_SCHEMA_VERSION = "avalon-hrdps-layer-record/v1"
HRDPS_PROVIDER_ID = "eccc-hrdps"
HRDPS_PRODUCT_ID = "hrdps-continental-2.5km"
HRDPS_MEMBER_ID = "deterministic"
HRDPS_GRID_NAME = "hrdps-continental-rotated-ll"
HRDPS_CYCLES_UTC: tuple[int, ...] = (0, 6, 12, 18)
HRDPS_CADENCE_HOURS = 6
HRDPS_MAX_PUBLISHED_LEAD_HOURS = 48
HRDPS_ESTIMATED_RELEASE_DELAY_HOURS = 3
HRDPS_DEFAULT_ESTIMATED_BYTES = 4 * 1024 * 1024
HRDPS_DEFAULT_TTL_HOURS = 24

HRDPS_LICENCE = "ECCC Data Server End-use Licence v2.1.1 (Open Government Licence - Canada)"
HRDPS_ATTRIBUTION = "Data Source: Environment and Climate Change Canada (ECCC MSC Open Data)"
HRDPS_PRICING_EVIDENCE = (
    "ECCC MSC Open Data anonymous HTTPS access policy (free public, $0 USD); "
    "https://eccc-msc.github.io/open-data/usage-policy/readme_en/"
)

DEFAULT_HRDPS_PRICING = PricingDeclaration(
    pricing_model="free_public",
    currency="USD",
    unit_rate_usd=0,
    unit="request",
    estimated_cost_usd=0,
    pricing_evidence=HRDPS_PRICING_EVIDENCE,
)

DEFAULT_HRDPS_RIGHTS = TransferRights(
    licence=HRDPS_LICENCE,
    store_allowed=True,
    share_allowed=False,
    attribution=HRDPS_ATTRIBUTION,
    revoked=False,
)


@dataclass(frozen=True)
class HRDPSLayerSpec:
    """Canonical definition of a native ECCC HRDPS deterministic layer."""

    layer_id: str
    group: str
    variable_code: str
    level: str
    native_units: str
    step_type: str  # "instant" or "accum"
    accepted_decoder_units: tuple[str, ...]
    grib2_triplet: tuple[int, int, int] | None = None
    description: str = ""
    derived_units: str | None = None


HRDPS_LAYERS: dict[str, HRDPSLayerSpec] = {
    "cloud_total": HRDPSLayerSpec(
        layer_id="cloud_total",
        group="cloud",
        variable_code="TCDC",
        level="Sfc",
        native_units="%",
        step_type="instant",
        accepted_decoder_units=("%", "unknown"),
        grib2_triplet=(0, 6, 1),
        description="Total cloud cover",
    ),
    "cloud_low": HRDPSLayerSpec(
        layer_id="cloud_low",
        group="cloud",
        variable_code="LCDC",
        level="Sfc",
        native_units="%",
        step_type="instant",
        accepted_decoder_units=("%", "unknown"),
        grib2_triplet=(0, 6, 3),
        description="Low cloud cover",
    ),
    "cloud_mid": HRDPSLayerSpec(
        layer_id="cloud_mid",
        group="cloud",
        variable_code="MCDC",
        level="Sfc",
        native_units="%",
        step_type="instant",
        accepted_decoder_units=("%", "unknown"),
        grib2_triplet=(0, 6, 4),
        description="Middle cloud cover",
    ),
    "cloud_high": HRDPSLayerSpec(
        layer_id="cloud_high",
        group="cloud",
        variable_code="HCDC",
        level="Sfc",
        native_units="%",
        step_type="instant",
        accepted_decoder_units=("%", "unknown"),
        grib2_triplet=(0, 6, 5),
        description="High cloud cover",
    ),
    "precipitation": HRDPSLayerSpec(
        layer_id="precipitation",
        group="precipitation",
        variable_code="APCP",
        level="Sfc",
        native_units="kg m**-2",
        step_type="accum",
        accepted_decoder_units=("kg m**-2", "unknown"),
        grib2_triplet=(0, 1, 8),
        description="Accumulated total precipitation (liquid-water equivalent)",
        derived_units="mm/h",
    ),
    "wind_u": HRDPSLayerSpec(
        layer_id="wind_u",
        group="wind",
        variable_code="UGRD",
        level="AGL-10m",
        native_units="m s**-1",
        step_type="instant",
        accepted_decoder_units=("m s**-1",),
        grib2_triplet=(0, 2, 2),
        description="10 m U-component (zonal) wind",
    ),
    "wind_v": HRDPSLayerSpec(
        layer_id="wind_v",
        group="wind",
        variable_code="VGRD",
        level="AGL-10m",
        native_units="m s**-1",
        step_type="instant",
        accepted_decoder_units=("m s**-1",),
        grib2_triplet=(0, 2, 3),
        description="10 m V-component (meridional) wind",
    ),
    "wind_speed": HRDPSLayerSpec(
        layer_id="wind_speed",
        group="wind",
        variable_code="WIND",
        level="AGL-10m",
        native_units="m s**-1",
        step_type="instant",
        accepted_decoder_units=("m s**-1",),
        grib2_triplet=(0, 2, 1),
        description="10 m wind speed",
    ),
    "wind_dir": HRDPSLayerSpec(
        layer_id="wind_dir",
        group="wind",
        variable_code="WDIR",
        level="AGL-10m",
        native_units="Degree true",
        step_type="instant",
        accepted_decoder_units=("Degree true", "degree", "degrees", "deg"),
        grib2_triplet=(0, 2, 0),
        description="10 m wind direction (meteorological from)",
    ),
    "temperature": HRDPSLayerSpec(
        layer_id="temperature",
        group="temperature",
        variable_code="TMP",
        level="AGL-2m",
        native_units="K",
        step_type="instant",
        accepted_decoder_units=("K",),
        grib2_triplet=(0, 0, 0),
        description="2 m air temperature",
        derived_units="degC",
    ),
    "humidity_rh": HRDPSLayerSpec(
        layer_id="humidity_rh",
        group="humidity",
        variable_code="RH",
        level="AGL-2m",
        native_units="%",
        step_type="instant",
        accepted_decoder_units=("%",),
        grib2_triplet=(0, 1, 1),
        description="2 m relative humidity",
    ),
    "humidity_dewpoint": HRDPSLayerSpec(
        layer_id="humidity_dewpoint",
        group="humidity",
        variable_code="DPT",
        level="AGL-2m",
        native_units="K",
        step_type="instant",
        accepted_decoder_units=("K",),
        grib2_triplet=(0, 0, 6),
        description="2 m dewpoint temperature",
        derived_units="degC",
    ),
}

LAYER_GROUP_ALIASES: dict[str, tuple[str, ...]] = {
    "cloud": ("cloud_total", "cloud_low", "cloud_mid", "cloud_high"),
    "precipitation": ("precipitation",),
    "wind": ("wind",),  # Resolved dynamically to uv or speed_direction pair
    "temperature": ("temperature",),
    "humidity": ("humidity_rh", "humidity_dewpoint"),
}

DEFAULT_REQUESTED_GROUPS: tuple[str, ...] = (
    "cloud",
    "precipitation",
    "wind",
    "temperature",
    "humidity",
)

_HARD_REJECTION_CODES = frozenset(
    {
        "rights_revoked",
        "cost_limit_exceeded",
        "byte_limit_exceeded",
        "request_limit_exceeded",
        "ledger_stopped",
        "unpriced_transfer",
        "invalid_pricing",
        "invalid_rights",
        "private_coordinates_forbidden",
    }
)


class HRDPSValidationError(PolicyError):
    """Raised when an HRDPS cycle manifest or refresh request is invalid."""


def _is_finite_number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value))


def _require_cycle_init_utc(value: Any, label: str = "init_utc") -> tuple[str, datetime]:
    dt = _parse_utc(value, label)
    if dt.hour not in HRDPS_CYCLES_UTC or dt.minute != 0 or dt.second != 0 or dt.microsecond != 0:
        raise HRDPSValidationError(
            "invalid_cycle_init",
            f"'{label}' must lie on an ECCC HRDPS cycle boundary (00, 06, 12, or 18 UTC).",
        )
    return _format_utc(dt), dt


def _validate_lead_list(
    raw_leads: Any,
    label: str,
    max_published_lead_hours: int,
) -> tuple[int, ...]:
    if not isinstance(raw_leads, (list, tuple)):
        raise HRDPSValidationError("invalid_manifest", f"'{label}' must be a list of integer lead hours.")
    seen: set[int] = set()
    validated: list[int] = []
    for item in raw_leads:
        if type(item) is not int:
            raise HRDPSValidationError("invalid_manifest", f"'{label}' entries must be exact integers.")
        if item < 0 or item > max_published_lead_hours:
            raise HRDPSValidationError(
                "invalid_lead",
                f"'{label}' lead {item} is outside published range [0, {max_published_lead_hours}].",
            )
        if item in seen:
            raise HRDPSValidationError("invalid_manifest", f"'{label}' contains duplicate lead {item}.")
        seen.add(item)
        validated.append(item)
    return tuple(sorted(validated))


def _ceil_to_hour(dt: datetime) -> datetime:
    if dt.minute == 0 and dt.second == 0 and dt.microsecond == 0:
        return dt
    return dt.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


def _floor_to_hour(dt: datetime) -> datetime:
    return dt.replace(minute=0, second=0, microsecond=0)


def intersecting_hourly_instants(window_start_utc: str, window_end_utc: str) -> tuple[str, ...]:
    """Return UTC top-of-hour instants intersecting [window_start_utc, window_end_utc].

    Exact whole-hour boundaries include both endpoints. Sub-hour windows return
    the enclosing hourly instants (floor(start) .. ceil(end)) so requested
    observing intervals are covered without fetching unrequested leads.
    """
    start_dt = _parse_utc(window_start_utc, "window_start_utc")
    end_dt = _parse_utc(window_end_utc, "window_end_utc")
    if end_dt < start_dt:
        raise HRDPSValidationError("invalid_window", "'window_end_utc' must be >= 'window_start_utc'.")
    first_dt = _floor_to_hour(start_dt)
    last_dt = _ceil_to_hour(end_dt)
    instants: list[str] = []
    cursor = first_dt
    while cursor <= last_dt:
        instants.append(_format_utc(cursor))
        cursor += timedelta(hours=1)
    return tuple(instants)


def hrdps_next_useful_check(
    target_valid_utc: str,
    now_utc: str,
    *,
    max_lead_hours: int = HRDPS_MAX_PUBLISHED_LEAD_HOURS,
    cadence_hours: int = HRDPS_CADENCE_HOURS,
    estimated_release_delay_hours: int = HRDPS_ESTIMATED_RELEASE_DELAY_HOURS,
) -> dict[str, Any]:
    """Compute next useful HRDPS check without inventing forecast conditions.

    Handles both:
    - Far-future events beyond the 48 h horizon (returns horizon entry instant).
    - Near-term events just beyond the current cycle's final published lead
      (returns the next 6-hourly cycle init whose 48 h lead reaches the target,
      plus an explicitly labelled estimated release time — NOT a verified SLA).
    """
    if type(max_lead_hours) is not int or max_lead_hours <= 0:
        raise HRDPSValidationError("invalid_input", "'max_lead_hours' must be a positive integer.")
    if type(cadence_hours) is not int or cadence_hours <= 0 or cadence_hours > 24:
        raise HRDPSValidationError("invalid_input", "'cadence_hours' must be an integer in 1..24.")
    if type(estimated_release_delay_hours) is not int or estimated_release_delay_hours < 0:
        raise HRDPSValidationError(
            "invalid_input", "'estimated_release_delay_hours' must be a non-negative integer."
        )

    target_dt = _parse_utc(target_valid_utc, "target_valid_utc")
    now_dt = _parse_utc(now_utc, "now_utc")
    base = next_useful_check(
        _format_utc(target_dt),
        _format_utc(now_dt),
        horizon_hours=max_lead_hours,
        cadence_hours=cadence_hours,
    )
    earliest_cycle_dt = target_dt - timedelta(hours=max_lead_hours)
    step_seconds = cadence_hours * 3600
    epoch_earliest = int(earliest_cycle_dt.timestamp())
    aligned_seconds = ((epoch_earliest + step_seconds - 1) // step_seconds) * step_seconds
    covering_init_dt = datetime.fromtimestamp(aligned_seconds, tz=timezone.utc)
    est_release_dt = covering_init_dt + timedelta(hours=estimated_release_delay_hours)

    if target_dt > now_dt:
        next_cycle_init_utc = _format_utc(covering_init_dt)
        next_cycle_release_utc = _format_utc(est_release_dt)
        if est_release_dt > now_dt:
            check_utc = base["next_check_utc"] or next_cycle_release_utc
            # When target is within 48h of now but beyond the currently published cycle,
            # advance next useful check to the estimated release of the covering cycle.
            if base["status"] == "within_horizon" and est_release_dt > _parse_utc(check_utc, "check_utc"):
                check_utc = next_cycle_release_utc
            reason = (
                "event_beyond_provider_horizon"
                if base["status"] == "beyond_horizon"
                else "beyond_final_published_lead_awaiting_next_cycle"
            )
            release_latency_status = "estimated_from_cycle_cadence_not_sla"
        else:
            check_utc = base["next_check_utc"] or _format_utc(target_dt)
            reason = "covering_cycle_expected_awaiting_manifest"
            release_latency_status = "estimated_release_elapsed_not_sla"
        return {
            **base,
            "reason": reason,
            "next_check_utc": check_utc,
            "next_check_local": to_st_johns_display(check_utc),
            "next_expected_cycle_init_utc": next_cycle_init_utc,
            "next_expected_cycle_release_utc": next_cycle_release_utc,
            "next_expected_cycle_release_local": to_st_johns_display(next_cycle_release_utc),
            "release_latency_status": release_latency_status,
        }
    return {
        **base,
        "next_expected_cycle_init_utc": None,
        "next_expected_cycle_release_utc": None,
        "next_expected_cycle_release_local": None,
        "release_latency_status": "not_applicable",
    }


@dataclass(frozen=True)
class HRDPSCycleManifest:
    """Parsed ECCC HRDPS cycle manifest tracking actual lead availability."""

    init_utc: str
    received_utc: str
    expires_utc: str
    revision: str
    layer_leads: dict[str, tuple[int, ...]]
    product_id: str = HRDPS_PRODUCT_ID
    release_utc: str | None = None
    max_published_lead_hours: int = HRDPS_MAX_PUBLISHED_LEAD_HOURS
    lead_metadata: dict[str, dict[int, dict[str, Any]]] = field(default_factory=dict)
    source: str = "manifest"

    @property
    def init_dt(self) -> datetime:
        return _parse_utc(self.init_utc, "init_utc")

    @property
    def received_dt(self) -> datetime:
        return _parse_utc(self.received_utc, "received_utc")

    @property
    def release_dt(self) -> datetime | None:
        return _parse_utc(self.release_utc, "release_utc") if self.release_utc is not None else None

    @property
    def expires_dt(self) -> datetime:
        return _parse_utc(self.expires_utc, "expires_utc")

    def available_leads(self, layer_id: str) -> tuple[int, ...]:
        return self.layer_leads.get(layer_id, ())

    def has_lead(self, layer_id: str, lead: int) -> bool:
        return lead in self.layer_leads.get(layer_id, ())

    def final_published_lead(self, layer_id: str | None = None) -> int | None:
        if layer_id is not None:
            leads = self.layer_leads.get(layer_id, ())
            return max(leads) if leads else None
        all_leads = [lead for leads in self.layer_leads.values() for lead in leads]
        return max(all_leads) if all_leads else None

    def metadata_for(self, layer_id: str, lead: int) -> dict[str, Any]:
        return dict(self.lead_metadata.get(layer_id, {}).get(lead, {}))

    def valid_utc_for_lead(self, lead: int) -> str:
        if type(lead) is not int or lead < 0 or lead > self.max_published_lead_hours:
            raise HRDPSValidationError("invalid_lead", f"Lead {lead} outside manifest range.")
        return _format_utc(self.init_dt + timedelta(hours=lead))

    def summary(self) -> dict[str, Any]:
        return {
            "product_id": self.product_id,
            "revision": self.revision,
            "init_utc": self.init_utc,
            "init_local": to_st_johns_display(self.init_utc),
            "release_utc": self.release_utc,
            "received_utc": self.received_utc,
            "expires_utc": self.expires_utc,
            "max_published_lead_hours": self.max_published_lead_hours,
            "final_published_lead_hours": self.final_published_lead(),
            "layer_availability": {
                layer_id: {
                    "count": len(leads),
                    "min_lead": leads[0] if leads else None,
                    "max_lead": leads[-1] if leads else None,
                    "leads": list(leads),
                }
                for layer_id, leads in sorted(self.layer_leads.items())
            },
        }


def parse_cycle_manifest(raw: Mapping[str, Any]) -> HRDPSCycleManifest:
    """Validate and parse an ECCC HRDPS cycle manifest dictionary.

    Tracks actual published lead hours per layer so partially published newer
    cycles never imply unpublished leads exist. Rejects invalid cycle hours,
    clock conflicts (release > received), unsupported layer IDs, duplicate or
    out-of-range leads, and private coordinate keys.
    """
    if not isinstance(raw, Mapping):
        raise HRDPSValidationError("invalid_manifest", "Cycle manifest must be a mapping.")
    _check_no_private_coords(dict(raw), "manifest.")

    init_str, init_dt = _require_cycle_init_utc(raw.get("init_utc"), "manifest.init_utc")
    received_str = _parse_utc_str(raw.get("received_utc"), "manifest.received_utc")
    received_dt = _parse_utc(received_str, "manifest.received_utc")
    expires_str = _parse_utc_str(raw.get("expires_utc"), "manifest.expires_utc")
    expires_dt = _parse_utc(expires_str, "manifest.expires_utc")

    release_raw = raw.get("release_utc")
    release_str = None
    if release_raw is not None:
        release_str = _parse_utc_str(release_raw, "manifest.release_utc")
        release_dt = _parse_utc(release_str, "manifest.release_utc")
        if release_dt > received_dt:
            raise HRDPSValidationError(
                "clock_conflict",
                "Manifest 'release_utc' cannot be after 'received_utc'.",
            )
    if expires_dt <= received_dt:
        raise HRDPSValidationError(
            "invalid_manifest",
            "Manifest 'expires_utc' must be after 'received_utc'.",
        )

    max_lead = raw.get("max_published_lead_hours", HRDPS_MAX_PUBLISHED_LEAD_HOURS)
    if type(max_lead) is not int or not (0 <= max_lead <= HRDPS_MAX_PUBLISHED_LEAD_HOURS):
        raise HRDPSValidationError(
            "invalid_manifest",
            f"'max_published_lead_hours' must be an integer in 0..{HRDPS_MAX_PUBLISHED_LEAD_HOURS}.",
        )

    default_revision = init_dt.strftime("%Y%m%dT%HZ")
    revision = _require_nonempty_str(raw.get("revision", default_revision), "manifest.revision")
    product_id = _require_nonempty_str(raw.get("product_id", HRDPS_PRODUCT_ID), "manifest.product_id")
    source = _require_nonempty_str(raw.get("source", "manifest"), "manifest.source")

    raw_layers = raw.get("layers")
    if not isinstance(raw_layers, Mapping):
        raise HRDPSValidationError("invalid_manifest", "Manifest 'layers' must be a mapping of layer_id -> leads.")

    layer_leads: dict[str, tuple[int, ...]] = {}
    for layer_id, leads in raw_layers.items():
        if layer_id not in HRDPS_LAYERS:
            raise HRDPSValidationError(
                "unsupported_layer",
                f"Unknown HRDPS layer_id '{layer_id}' in manifest.",
            )
        layer_leads[layer_id] = _validate_lead_list(leads, f"manifest.layers.{layer_id}", max_lead)

    raw_lead_meta = raw.get("lead_metadata", {})
    if raw_lead_meta is None:
        raw_lead_meta = {}
    if not isinstance(raw_lead_meta, Mapping):
        raise HRDPSValidationError("invalid_manifest", "Manifest 'lead_metadata' must be a mapping.")

    lead_metadata: dict[str, dict[int, dict[str, Any]]] = {}
    for layer_id, per_lead in raw_lead_meta.items():
        if layer_id not in HRDPS_LAYERS:
            raise HRDPSValidationError(
                "unsupported_layer",
                f"Unknown HRDPS layer_id '{layer_id}' in lead_metadata.",
            )
        if not isinstance(per_lead, Mapping):
            raise HRDPSValidationError(
                "invalid_manifest",
                f"lead_metadata['{layer_id}'] must map lead hour -> metadata dict.",
            )
        parsed_per_lead: dict[int, dict[str, Any]] = {}
        for k, meta in per_lead.items():
            if type(k) is int:
                lead_num = k
            elif type(k) is str and k.isdigit():
                lead_num = int(k)
            else:
                raise HRDPSValidationError(
                    "invalid_manifest",
                    f"Invalid lead key '{k}' in lead_metadata['{layer_id}'].",
                )
            if lead_num < 0 or lead_num > max_lead:
                raise HRDPSValidationError(
                    "invalid_lead",
                    f"lead_metadata['{layer_id}'] lead {lead_num} outside [0, {max_lead}].",
                )
            if not isinstance(meta, Mapping):
                raise HRDPSValidationError(
                    "invalid_manifest",
                    f"Metadata for {layer_id} lead {lead_num} must be a dict.",
                )
            meta_dict = dict(meta)
            _check_no_private_coords(meta_dict, f"lead_metadata.{layer_id}.{lead_num}.")
            parsed_per_lead[lead_num] = meta_dict
        lead_metadata[layer_id] = parsed_per_lead

    return HRDPSCycleManifest(
        init_utc=init_str,
        received_utc=received_str,
        expires_utc=expires_str,
        revision=revision,
        layer_leads=layer_leads,
        product_id=product_id,
        release_utc=release_str,
        max_published_lead_hours=max_lead,
        lead_metadata=lead_metadata,
        source=source,
    )


def compute_precip_step(
    current: Mapping[str, Any] | None,
    previous: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Compute non-negative hourly precipitation step and rate from APCP accumulations.

    Invariants enforced:
    - Missing prior or current accumulation -> unavailable (NEVER silent zero).
    - Non-finite or negative accumulation -> unavailable.
    - Mismatched accumulation baseline (accum_start_utc) or footprint/init/units -> unavailable.
    - Decreasing / reset accumulation (curr < prev) -> unavailable with explicit
      reason="non_monotonic_accumulation_reset" (NEVER a negative rate!).
    - Zero-duration interval -> unavailable (never divides by zero).
    """
    if current is None:
        return {
            "status": "unavailable",
            "reason": "missing_current_accumulation",
            "step_mm": None,
            "rate_mm_per_hour": None,
            "accum_start_utc": None,
            "accum_end_utc": None,
            "step_start_utc": None,
            "step_end_utc": None,
            "duration_hours": None,
            "native_units": "kg m**-2",
            "derived_units": "mm/h",
        }
    if previous is None:
        return {
            "status": "unavailable",
            "reason": "missing_prior_accumulation",
            "step_mm": None,
            "rate_mm_per_hour": None,
            "accum_start_utc": current.get("accum_start_utc"),
            "accum_end_utc": current.get("accum_end_utc"),
            "step_start_utc": None,
            "step_end_utc": current.get("accum_end_utc"),
            "duration_hours": None,
            "native_units": current.get("units", "kg m**-2"),
            "derived_units": "mm/h",
        }

    for label, rec in (("previous", previous), ("current", current)):
        if rec.get("units") != "kg m**-2":
            return {
                "status": "unavailable",
                "reason": "unsupported_units",
                "detail": f"{label} units must be 'kg m**-2'.",
                "step_mm": None,
                "rate_mm_per_hour": None,
                "native_units": rec.get("units"),
                "derived_units": "mm/h",
            }

    for key_name in ("init_utc", "accum_start_utc", "spatial_footprint"):
        if previous.get(key_name) != current.get(key_name):
            reason = (
                "accumulation_baseline_mismatch"
                if key_name == "accum_start_utc"
                else f"{key_name}_mismatch"
            )
            return {
                "status": "unavailable",
                "reason": reason,
                "step_mm": None,
                "rate_mm_per_hour": None,
                "accum_start_utc": current.get("accum_start_utc"),
                "accum_end_utc": current.get("accum_end_utc"),
                "step_start_utc": previous.get("accum_end_utc"),
                "step_end_utc": current.get("accum_end_utc"),
                "duration_hours": None,
                "native_units": "kg m**-2",
                "derived_units": "mm/h",
            }

    try:
        prev_end_dt = _parse_utc(previous.get("accum_end_utc"), "previous.accum_end_utc")
        curr_end_dt = _parse_utc(current.get("accum_end_utc"), "current.accum_end_utc")
    except PolicyError:
        return {
            "status": "unavailable",
            "reason": "invalid_accumulation_bounds",
            "step_mm": None,
            "rate_mm_per_hour": None,
            "native_units": "kg m**-2",
            "derived_units": "mm/h",
        }

    duration_seconds = (curr_end_dt - prev_end_dt).total_seconds()
    if duration_seconds <= 0:
        return {
            "status": "unavailable",
            "reason": "zero_or_reversed_interval",
            "step_mm": None,
            "rate_mm_per_hour": None,
            "accum_start_utc": current.get("accum_start_utc"),
            "accum_end_utc": current.get("accum_end_utc"),
            "step_start_utc": previous.get("accum_end_utc"),
            "step_end_utc": current.get("accum_end_utc"),
            "duration_hours": None,
            "native_units": "kg m**-2",
            "derived_units": "mm/h",
        }

    prev_val = previous.get("value")
    curr_val = current.get("value")
    if prev_val is None or curr_val is None:
        return {
            "status": "unavailable",
            "reason": "missing_accumulation_value",
            "step_mm": None,
            "rate_mm_per_hour": None,
            "accum_start_utc": current.get("accum_start_utc"),
            "accum_end_utc": current.get("accum_end_utc"),
            "step_start_utc": previous.get("accum_end_utc"),
            "step_end_utc": current.get("accum_end_utc"),
            "duration_hours": duration_seconds / 3600.0,
            "native_units": "kg m**-2",
            "derived_units": "mm/h",
        }

    if not (_is_finite_number(prev_val) and _is_finite_number(curr_val)):
        return {
            "status": "unavailable",
            "reason": "invalid_accumulation_value",
            "step_mm": None,
            "rate_mm_per_hour": None,
            "accum_start_utc": current.get("accum_start_utc"),
            "accum_end_utc": current.get("accum_end_utc"),
            "step_start_utc": previous.get("accum_end_utc"),
            "step_end_utc": current.get("accum_end_utc"),
            "duration_hours": duration_seconds / 3600.0,
            "native_units": "kg m**-2",
            "derived_units": "mm/h",
        }

    prev_f = float(prev_val)
    curr_f = float(curr_val)
    if prev_f < 0.0 or curr_f < 0.0:
        return {
            "status": "unavailable",
            "reason": "negative_accumulation_value",
            "step_mm": None,
            "rate_mm_per_hour": None,
            "accum_start_utc": current.get("accum_start_utc"),
            "accum_end_utc": current.get("accum_end_utc"),
            "step_start_utc": previous.get("accum_end_utc"),
            "step_end_utc": current.get("accum_end_utc"),
            "duration_hours": duration_seconds / 3600.0,
            "native_units": "kg m**-2",
            "derived_units": "mm/h",
        }

    step_mm = _precip_difference(prev_f, curr_f)
    if step_mm is None:
        return {
            "status": "unavailable",
            "reason": "non_monotonic_accumulation_reset",
            "step_mm": None,
            "rate_mm_per_hour": None,
            "accum_start_utc": current.get("accum_start_utc"),
            "accum_end_utc": current.get("accum_end_utc"),
            "step_start_utc": previous.get("accum_end_utc"),
            "step_end_utc": current.get("accum_end_utc"),
            "duration_hours": duration_seconds / 3600.0,
            "native_units": "kg m**-2",
            "derived_units": "mm/h",
        }

    duration_hours = duration_seconds / 3600.0
    rate = step_mm / duration_hours
    return {
        "status": "available",
        "reason": None,
        "step_mm": step_mm,
        "rate_mm_per_hour": rate,
        "cumulative_start_mm": prev_f,
        "cumulative_end_mm": curr_f,
        "accum_start_utc": current.get("accum_start_utc"),
        "accum_end_utc": current.get("accum_end_utc"),
        "step_start_utc": previous.get("accum_end_utc"),
        "step_end_utc": current.get("accum_end_utc"),
        "duration_hours": duration_hours,
        "native_units": "kg m**-2",
        "derived_units": "mm/h",
    }


def normalize_wind_sample(
    *,
    u_ms: float | None = None,
    v_ms: float | None = None,
    speed_ms: float | None = None,
    direction_deg: float | None = None,
) -> dict[str, Any]:
    """Preserve native U/V vector components alongside derived speed and direction.

    Supports either:
    - Native (u_ms, v_ms) components -> preserves u_ms, v_ms natively and derives
      speed_ms and meteorological wind-from direction_deg.
    - Native (speed_ms, direction_deg) -> preserves speed_ms, direction_deg and
      derives (u_ms, v_ms) using hr_surface.vector().
    """
    has_u = u_ms is not None
    has_v = v_ms is not None
    if has_u or has_v:
        if not (has_u and has_v and _is_finite_number(u_ms) and _is_finite_number(v_ms)):
            return {
                "status": "unavailable",
                "reason": "incomplete_or_invalid_wind_components",
                "u_ms": float(u_ms) if has_u and _is_finite_number(u_ms) else None,
                "v_ms": float(v_ms) if has_v and _is_finite_number(v_ms) else None,
                "speed_ms": None,
                "direction_deg": None,
                "units": "m s**-1",
                "direction_units": "Degree true",
                "component_source": "native_uv",
                "derived_fields": [],
            }
        u_f = float(u_ms)  # type: ignore[arg-type]
        v_f = float(v_ms)  # type: ignore[arg-type]
        spd = math.hypot(u_f, v_f)
        direction = 0.0 if spd == 0.0 else (math.degrees(math.atan2(-u_f, -v_f)) % 360.0)
        return {
            "status": "available",
            "reason": None,
            "u_ms": u_f,
            "v_ms": v_f,
            "speed_ms": spd,
            "direction_deg": direction,
            "units": "m s**-1",
            "direction_units": "Degree true",
            "component_source": "native_uv",
            "derived_fields": ["speed_ms", "direction_deg"],
        }

    if speed_ms is None:
        return {
            "status": "unavailable",
            "reason": "missing_wind_data",
            "u_ms": None,
            "v_ms": None,
            "speed_ms": None,
            "direction_deg": None,
            "units": "m s**-1",
            "direction_units": "Degree true",
            "component_source": "missing",
            "derived_fields": [],
        }

    if not _is_finite_number(speed_ms) or float(speed_ms) < 0.0:
        return {
            "status": "unavailable",
            "reason": "invalid_wind_speed",
            "u_ms": None,
            "v_ms": None,
            "speed_ms": None,
            "direction_deg": None,
            "units": "m s**-1",
            "direction_units": "Degree true",
            "component_source": "native_speed_direction",
            "derived_fields": [],
        }

    spd_f = float(speed_ms)
    if direction_deg is None:
        if spd_f == 0.0:
            return {
                "status": "available",
                "reason": None,
                "u_ms": 0.0,
                "v_ms": 0.0,
                "speed_ms": 0.0,
                "direction_deg": None,
                "units": "m s**-1",
                "direction_units": "Degree true",
                "component_source": "native_speed_direction",
                "derived_fields": ["u_ms", "v_ms"],
            }
        return {
            "status": "partial",
            "reason": "direction_missing_or_expired",
            "u_ms": None,
            "v_ms": None,
            "speed_ms": spd_f,
            "direction_deg": None,
            "units": "m s**-1",
            "direction_units": "Degree true",
            "component_source": "native_speed_direction",
            "derived_fields": [],
        }

    if not _is_finite_number(direction_deg) or not (0.0 <= float(direction_deg) <= 360.0):
        return {
            "status": "partial",
            "reason": "invalid_wind_direction",
            "u_ms": None,
            "v_ms": None,
            "speed_ms": spd_f,
            "direction_deg": None,
            "units": "m s**-1",
            "direction_units": "Degree true",
            "component_source": "native_speed_direction",
            "derived_fields": [],
        }

    dir_f = float(direction_deg)
    u_derived, v_derived = _speed_dir_to_uv(spd_f, dir_f)
    return {
        "status": "available",
        "reason": None,
        "u_ms": u_derived,
        "v_ms": v_derived,
        "speed_ms": spd_f,
        "direction_deg": dir_f,
        "units": "m s**-1",
        "direction_units": "Degree true",
        "component_source": "native_speed_direction",
        "derived_fields": ["u_ms", "v_ms"],
    }


def make_layer_record_bytes(
    *,
    layer_id: str,
    init_utc: str,
    valid_utc: str,
    spatial_footprint: str,
    value: float | None,
    units: str | None = None,
    accum_start_utc: str | None = None,
    accum_end_utc: str | None = None,
    evidence_kind: str = "provider",
    quality_flag: str = "valid",
    extra: Mapping[str, Any] | None = None,
) -> bytes:
    """Serialize a canonical HRDPS layer record payload for tests and adapters."""
    if layer_id not in HRDPS_LAYERS:
        raise HRDPSValidationError("unsupported_layer", f"Unknown layer_id '{layer_id}'.")
    spec = HRDPS_LAYERS[layer_id]
    footprint = _validate_footprint(spatial_footprint)
    init_str, _ = _require_cycle_init_utc(init_utc, "init_utc")
    valid_str = _parse_utc_str(valid_utc, "valid_utc")
    if evidence_kind not in EVIDENCE_KINDS:
        raise HRDPSValidationError("invalid_input", f"Invalid evidence_kind '{evidence_kind}'.")
    record: dict[str, Any] = {
        "schema_version": HRDPS_RECORD_SCHEMA_VERSION,
        "provider_id": HRDPS_PROVIDER_ID,
        "product_id": HRDPS_PRODUCT_ID,
        "member_id": HRDPS_MEMBER_ID,
        "layer_id": layer_id,
        "variable_code": spec.variable_code,
        "level": spec.level,
        "step_type": spec.step_type,
        "spatial_footprint": footprint,
        "init_utc": init_str,
        "valid_utc": valid_str,
        "value": value,
        "units": spec.native_units if units is None else units,
        "evidence_kind": evidence_kind,
        "quality_flag": quality_flag,
    }
    if spec.step_type == "accum":
        record["accum_start_utc"] = (
            _parse_utc_str(accum_start_utc, "accum_start_utc")
            if accum_start_utc is not None
            else init_str
        )
        record["accum_end_utc"] = (
            _parse_utc_str(accum_end_utc, "accum_end_utc")
            if accum_end_utc is not None
            else valid_str
        )
    if extra is not None:
        extra_dict = dict(extra)
        _check_no_private_coords(extra_dict, "extra.")
        record["extra"] = extra_dict
    return canonical_json(record).encode("utf-8")


def _validate_decoded_payload(
    payload: bytes,
    spec: HRDPSLayerSpec,
    *,
    expected_init_utc: str,
    expected_valid_utc: str,
    expected_footprint: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate a decoded HRDPS layer JSON payload strictly per ADR 0001/0002."""
    try:
        decoded = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, "malformed_payload"
    if type(decoded) is not dict:
        return None, "malformed_payload"
    try:
        _check_no_private_coords(decoded, "payload.")
    except PolicyError as exc:
        return None, exc.code

    if decoded.get("schema_version") != HRDPS_RECORD_SCHEMA_VERSION:
        return None, "unsupported_payload_schema"
    if decoded.get("member_id") != HRDPS_MEMBER_ID:
        return None, "member_identity_mismatch"
    if decoded.get("variable_code") != spec.variable_code:
        return None, "variable_code_mismatch"
    if decoded.get("spatial_footprint") != expected_footprint:
        return None, "footprint_mismatch"
    if decoded.get("units") != spec.native_units:
        return None, "unsupported_units"

    try:
        rec_init = _parse_utc_str(decoded.get("init_utc"), "payload.init_utc")
        rec_valid = _parse_utc_str(decoded.get("valid_utc"), "payload.valid_utc")
    except PolicyError:
        return None, "invalid_payload_timestamp"
    if rec_init != expected_init_utc or rec_valid != expected_valid_utc:
        return None, "time_identity_mismatch"

    if decoded.get("quality_flag") in ("missing", "invalid", "corrupt", "quarantined"):
        return None, f"quality_{decoded['quality_flag']}"

    if spec.step_type == "accum":
        try:
            a_start = _parse_utc(decoded.get("accum_start_utc"), "payload.accum_start_utc")
            a_end = _parse_utc(decoded.get("accum_end_utc"), "payload.accum_end_utc")
        except PolicyError:
            return None, "missing_accumulation_bounds"
        if a_end < a_start:
            return None, "invalid_accumulation_bounds"
        if _format_utc(a_end) != expected_valid_utc:
            return None, "accumulation_end_mismatch"
        decoded["accum_start_utc"] = _format_utc(a_start)
        decoded["accum_end_utc"] = _format_utc(a_end)

    value = decoded.get("value")
    if value is None:
        return None, (
            "missing_accumulation_value" if spec.step_type == "accum" else "missing_value"
        )
    if not _is_finite_number(value):
        return None, "invalid_numeric_value"
    val_f = float(value)
    if spec.native_units == "%" and not (0.0 <= val_f <= 100.0):
        return None, "out_of_range_percentage"
    if spec.layer_id == "wind_speed" and val_f < 0.0:
        return None, "negative_wind_speed"
    if spec.layer_id == "wind_dir" and not (0.0 <= val_f <= 360.0):
        return None, "out_of_range_wind_direction"
    if spec.layer_id in ("temperature", "humidity_dewpoint") and val_f < 0.0:
        return None, "negative_kelvin_temperature"
    if spec.step_type == "accum" and val_f < 0.0:
        return None, "negative_accumulation_value"

    decoded["value"] = val_f
    return decoded, None


def _build_cache_key(
    manifest: HRDPSCycleManifest,
    spec: HRDPSLayerSpec,
    *,
    spatial_footprint: str,
    lead: int,
    accum_start_utc: str | None = None,
    release_utc: str | None = None,
) -> CacheKey:
    valid_utc = manifest.valid_utc_for_lead(lead)
    valid_start_utc = (
        _parse_utc_str(accum_start_utc, "accum_start_utc")
        if spec.step_type == "accum" and accum_start_utc is not None
        else manifest.init_utc if spec.step_type == "accum" else valid_utc
    )
    return CacheKey(
        provider_id=HRDPS_PROVIDER_ID,
        product_id=manifest.product_id,
        spatial_footprint=spatial_footprint,
        field=spec.variable_code,
        member_id=HRDPS_MEMBER_ID,
        revision=manifest.revision,
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_utc,
        release_utc=release_utc,
    )


def _expand_requested_layers(
    layers: Sequence[str] | None,
    eligible_manifests: Sequence[HRDPSCycleManifest],
    *,
    wind_representation: str = "auto",
) -> tuple[list[str], str]:
    """Expand logical group aliases into concrete HRDPS layer IDs."""
    requested = list(DEFAULT_REQUESTED_GROUPS) if layers is None else list(layers)
    if not requested:
        raise HRDPSValidationError("invalid_input", "'layers' must not be empty.")
    if wind_representation not in ("auto", "uv", "speed_direction"):
        raise HRDPSValidationError(
            "invalid_input",
            "'wind_representation' must be 'auto', 'uv', or 'speed_direction'.",
        )

    effective_wind = wind_representation
    if effective_wind == "auto":
        has_uv = any(
            m.available_leads("wind_u") or m.available_leads("wind_v")
            for m in eligible_manifests
        )
        has_sd = any(
            m.available_leads("wind_speed") or m.available_leads("wind_dir")
            for m in eligible_manifests
        )
        effective_wind = "speed_direction" if (has_sd and not has_uv) else "uv"

    expanded: list[str] = []
    seen: set[str] = set()
    for name in requested:
        if name in LAYER_GROUP_ALIASES:
            if name == "wind":
                targets = (
                    ("wind_u", "wind_v")
                    if effective_wind == "uv"
                    else ("wind_speed", "wind_dir")
                )
            else:
                targets = LAYER_GROUP_ALIASES[name]
        elif name in HRDPS_LAYERS:
            targets = (name,)
        else:
            raise HRDPSValidationError("unsupported_layer", f"Unknown HRDPS layer or group '{name}'.")
        for t in targets:
            if t not in seen:
                seen.add(t)
                expanded.append(t)
    return expanded, effective_wind


def _filter_eligible_manifests(
    manifests: Sequence[HRDPSCycleManifest],
    *,
    now_dt: datetime,
    cutoff_dt: datetime | None,
) -> tuple[list[HRDPSCycleManifest], list[dict[str, Any]]]:
    eligible: list[HRDPSCycleManifest] = []
    excluded: list[dict[str, Any]] = []
    for manifest in manifests:
        if not isinstance(manifest, HRDPSCycleManifest):
            raise HRDPSValidationError("invalid_manifest", "Expected HRDPSCycleManifest instance.")
        reason: str | None = None
        if cutoff_dt is not None:
            if manifest.received_dt > cutoff_dt:
                reason = "receipt_after_cutoff"
            elif manifest.release_dt is not None and manifest.release_dt > cutoff_dt:
                reason = "release_after_cutoff"
        if reason is None and manifest.expires_dt <= now_dt:
            reason = "manifest_expired"
        if reason is not None:
            excluded.append(
                {
                    "revision": manifest.revision,
                    "init_utc": manifest.init_utc,
                    "release_utc": manifest.release_utc,
                    "received_utc": manifest.received_utc,
                    "expires_utc": manifest.expires_utc,
                    "reason": reason,
                }
            )
        else:
            eligible.append(manifest)
    eligible.sort(key=lambda m: (m.init_dt, m.received_dt, m.revision), reverse=True)
    return eligible, excluded


def _select_cycle_for_slot(
    eligible: Sequence[HRDPSCycleManifest],
    layer_id: str,
    valid_dt: datetime,
) -> tuple[HRDPSCycleManifest | None, int | None, bool, list[dict[str, Any]], str]:
    """Select the newest eligible cycle that actually published layer_id at valid_dt.

    Never fabricates unpublished leads in a newer cycle. Returns:
    (manifest, lead_hours, rollover_used, skipped_newer_cycles, miss_reason).
    """
    if not eligible:
        return None, None, False, [], "no_eligible_cycle"

    skipped: list[dict[str, Any]] = []
    newest = eligible[0]
    newest_lead_raw = (valid_dt - newest.init_dt).total_seconds() / 3600.0
    for idx, manifest in enumerate(eligible):
        lead_raw = (valid_dt - manifest.init_dt).total_seconds() / 3600.0
        if lead_raw != int(lead_raw):
            skipped.append(
                {"revision": manifest.revision, "init_utc": manifest.init_utc, "reason": "non_hourly_valid_time"}
            )
            continue
        lead = int(lead_raw)
        if lead < 0:
            skipped.append(
                {"revision": manifest.revision, "init_utc": manifest.init_utc, "reason": "valid_before_cycle_init"}
            )
            continue
        if lead > manifest.max_published_lead_hours:
            skipped.append(
                {
                    "revision": manifest.revision,
                    "init_utc": manifest.init_utc,
                    "lead_hours": lead,
                    "final_published_lead_hours": manifest.final_published_lead(layer_id),
                    "reason": "beyond_final_published_lead",
                }
            )
            continue
        if not manifest.has_lead(layer_id, lead):
            skipped.append(
                {
                    "revision": manifest.revision,
                    "init_utc": manifest.init_utc,
                    "lead_hours": lead,
                    "final_published_lead_hours": manifest.final_published_lead(layer_id),
                    "reason": "lead_not_published_in_cycle",
                }
            )
            continue
        return manifest, lead, idx > 0, skipped, ""

    if newest_lead_raw > newest.max_published_lead_hours:
        return None, None, False, skipped, "beyond_final_published_lead"
    final_layer_lead = newest.final_published_lead(layer_id)
    if final_layer_lead is not None and newest_lead_raw > final_layer_lead:
        return None, None, False, skipped, "beyond_final_published_lead"
    return None, None, False, skipped, "lead_not_published"


def _acquire_layer_lead(
    policy: ProviderCachePolicy,
    manifest: HRDPSCycleManifest,
    spec: HRDPSLayerSpec,
    *,
    spatial_footprint: str,
    lead: int,
    fetch_layer: Callable[[HRDPSLayerSpec, HRDPSCycleManifest, int], FetchResult | bytes],
    now_str: str,
    decision_cutoff_utc: str | None,
    evidence_kind: str,
    pricing: PricingDeclaration,
    rights: TransferRights,
) -> dict[str, Any]:
    valid_utc = manifest.valid_utc_for_lead(lead)
    lead_meta = manifest.metadata_for(spec.layer_id, lead)
    est_bytes = _require_nonneg_int(
        lead_meta.get("estimated_bytes", HRDPS_DEFAULT_ESTIMATED_BYTES),
        "estimated_bytes",
    )
    release_utc = lead_meta.get("release_utc", manifest.release_utc)
    if release_utc is not None:
        release_utc = _parse_utc_str(release_utc, "release_utc")
    expires_utc = _parse_utc_str(lead_meta.get("expires_utc", manifest.expires_utc), "expires_utc")
    accum_start_utc = (
        _parse_utc_str(lead_meta.get("accum_start_utc", manifest.init_utc), "accum_start_utc")
        if spec.step_type == "accum"
        else None
    )

    key = _build_cache_key(
        manifest,
        spec,
        spatial_footprint=spatial_footprint,
        lead=lead,
        accum_start_utc=accum_start_utc,
        release_utc=release_utc,
    )
    req_meta: dict[str, Any] = {
        "schema_version": HRDPS_SCHEMA_VERSION,
        "layer_id": spec.layer_id,
        "variable_code": spec.variable_code,
        "level": spec.level,
        "step_type": spec.step_type,
        "init_utc": manifest.init_utc,
        "lead_hours": lead,
        "grid": HRDPS_GRID_NAME,
    }
    if spec.step_type == "accum":
        req_meta["accum_start_utc"] = accum_start_utc
        req_meta["accum_end_utc"] = valid_utc

    request = TransferRequest(
        key=key,
        expires_utc=expires_utc,
        estimated_bytes=est_bytes,
        pricing=pricing,
        rights=rights,
        units=spec.native_units,
        evidence_kind=evidence_kind,
        metadata=req_meta,
        decision_cutoff_utc=decision_cutoff_utc,
    )

    try:
        lookup = policy.get_or_fetch(
            request,
            lambda: fetch_layer(spec, manifest, lead),
            now_utc=now_str,
        )
    except TransferRejectedError as exc:
        if exc.code in _HARD_REJECTION_CODES:
            raise
        return {
            "status": "unavailable",
            "freshness_status": "expired" if exc.code == "expired_request" else "unavailable",
            "reason": exc.code,
            "detail": exc.message,
            "layer_id": spec.layer_id,
            "variable_code": spec.variable_code,
            "level": spec.level,
            "init_utc": manifest.init_utc,
            "revision": manifest.revision,
            "lead_hours": lead,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "units": spec.native_units,
            "value": None,
            "from_cache": False,
            "network_fetches": 0,
            "evidence_kind": "unknown",
        }

    if lookup.status not in ("hit", "fetched") or lookup.payload is None or lookup.record is None:
        return {
            "status": "unavailable",
            "freshness_status": lookup.freshness_status,
            "reason": lookup.reason or "unavailable",
            "layer_id": spec.layer_id,
            "variable_code": spec.variable_code,
            "level": spec.level,
            "init_utc": manifest.init_utc,
            "revision": manifest.revision,
            "lead_hours": lead,
            "valid_utc": valid_utc,
            "valid_local": to_st_johns_display(valid_utc),
            "units": spec.native_units,
            "value": None,
            "from_cache": lookup.from_cache,
            "network_fetches": lookup.network_fetches,
            "evidence_kind": "unknown",
        }

    decoded, decode_err = _validate_decoded_payload(
        lookup.payload,
        spec,
        expected_init_utc=manifest.init_utc,
        expected_valid_utc=valid_utc,
        expected_footprint=spatial_footprint,
    )
    record = lookup.record
    base_entry: dict[str, Any] = {
        "layer_id": spec.layer_id,
        "variable_code": spec.variable_code,
        "level": spec.level,
        "step_type": spec.step_type,
        "member_id": record["member_id"],
        "spatial_footprint": spatial_footprint,
        "init_utc": manifest.init_utc,
        "init_local": to_st_johns_display(manifest.init_utc),
        "revision": record["revision"],
        "lead_hours": lead,
        "release_utc": record["release_utc"],
        "received_utc": record["received_utc"],
        "received_local": record["received_local"],
        "valid_utc": valid_utc,
        "valid_start_utc": record["valid_start_utc"],
        "valid_end_utc": record["valid_end_utc"],
        "valid_local": to_st_johns_display(valid_utc),
        "expires_utc": record["expires_utc"],
        "units": spec.native_units,
        "from_cache": lookup.from_cache,
        "network_fetches": lookup.network_fetches,
        "shared_inflight": lookup.shared_inflight,
        "rights": record["rights"],
        "pricing": record["pricing"],
        "payload_sha256": record["payload_sha256"],
    }
    if decode_err is not None or decoded is None:
        return {
            **base_entry,
            "status": "unavailable",
            "freshness_status": "unavailable",
            "reason": decode_err or "invalid_payload",
            "value": None,
            "evidence_kind": "unknown",
        }

    entry: dict[str, Any] = {
        **base_entry,
        "status": "available",
        "freshness_status": lookup.freshness_status,
        "reason": None,
        "value": decoded["value"],
        "evidence_kind": decoded.get("evidence_kind", record["evidence_kind"]),
    }
    if spec.step_type == "accum":
        entry["accum_start_utc"] = decoded["accum_start_utc"]
        entry["accum_end_utc"] = decoded["accum_end_utc"]
    if spec.layer_id in ("temperature", "humidity_dewpoint"):
        entry["derived_value_c"] = round(decoded["value"] - 273.15, 4)
        entry["derived_units"] = "degC"
    if "extra" in decoded:
        entry["extra"] = decoded["extra"]
    return entry


def refresh_hrdps_for_window(
    policy: ProviderCachePolicy,
    manifests: Sequence[HRDPSCycleManifest],
    *,
    spatial_footprint: str,
    window_start_utc: str,
    window_end_utc: str,
    fetch_layer: Callable[[HRDPSLayerSpec, HRDPSCycleManifest, int], FetchResult | bytes],
    layers: Sequence[str] | None = None,
    wind_representation: str = "auto",
    now_utc: str | None = None,
    decision_cutoff_utc: str | None = None,
    evidence_kind: str = "provider",
    pricing: PricingDeclaration = DEFAULT_HRDPS_PRICING,
    rights: TransferRights = DEFAULT_HRDPS_RIGHTS,
) -> dict[str, Any]:
    """Refresh only ECCC HRDPS leads intersecting an observing plan window.

    Routes every lead acquisition through ProviderCachePolicy, honors ADR 0001
    decision cutoffs, handles partial newer cycle rollovers without inventing
    leads, guards precipitation rates against negative/reset/missing values,
    preserves wind U/V vector components, and reports out-of-coverage slots
    with next_useful_check instead of clamping or fabricating weather.
    """
    footprint = _validate_footprint(spatial_footprint)
    if evidence_kind not in EVIDENCE_KINDS:
        raise HRDPSValidationError("invalid_input", f"Invalid evidence_kind '{evidence_kind}'.")
    now_str = _parse_utc_str(now_utc, "now_utc") if now_utc is not None else _format_utc(datetime.now(timezone.utc))
    now_dt = _parse_utc(now_str, "now_utc")
    cutoff_str = _parse_utc_str(decision_cutoff_utc, "decision_cutoff_utc") if decision_cutoff_utc is not None else None
    cutoff_dt = _parse_utc(cutoff_str, "decision_cutoff_utc") if cutoff_str is not None else None

    target_instants = intersecting_hourly_instants(window_start_utc, window_end_utc)
    eligible, excluded_cycles = _filter_eligible_manifests(manifests, now_dt=now_dt, cutoff_dt=cutoff_dt)
    expanded_layers, effective_wind = _expand_requested_layers(
        layers, eligible, wind_representation=wind_representation
    )

    layer_results: dict[str, list[dict[str, Any]]] = {lid: [] for lid in expanded_layers}
    cycles_used: dict[str, dict[str, Any]] = {}
    rollover_events: list[dict[str, Any]] = []
    out_of_coverage: list[dict[str, Any]] = []

    available_slots = 0
    unavailable_slots = 0
    cache_hits = 0
    network_fetches = 0
    rollover_slots = 0

    for valid_utc in target_instants:
        valid_dt = _parse_utc(valid_utc, "valid_utc")
        for layer_id in expanded_layers:
            spec = HRDPS_LAYERS[layer_id]
            manifest, lead, rolled_over, skipped, miss_reason = _select_cycle_for_slot(
                eligible, layer_id, valid_dt
            )
            if manifest is None or lead is None:
                unavailable_slots += 1
                next_check = hrdps_next_useful_check(valid_utc, now_str)
                entry: dict[str, Any] = {
                    "layer_id": layer_id,
                    "variable_code": spec.variable_code,
                    "level": spec.level,
                    "step_type": spec.step_type,
                    "member_id": HRDPS_MEMBER_ID,
                    "spatial_footprint": footprint,
                    "valid_utc": valid_utc,
                    "valid_local": to_st_johns_display(valid_utc),
                    "status": "unavailable",
                    "freshness_status": "unavailable",
                    "reason": miss_reason,
                    "value": None,
                    "units": spec.native_units,
                    "from_cache": False,
                    "network_fetches": 0,
                    "rollover_used": False,
                    "skipped_cycles": skipped,
                    "evidence_kind": "unknown",
                    "next_useful_check": next_check,
                }
                if miss_reason == "beyond_final_published_lead":
                    out_of_coverage.append(
                        {
                            "layer_id": layer_id,
                            "valid_utc": valid_utc,
                            "valid_local": to_st_johns_display(valid_utc),
                            "reason": miss_reason,
                            "next_useful_check": next_check,
                        }
                    )
                layer_results[layer_id].append(entry)
                continue

            cycles_used[manifest.revision] = manifest.summary()
            result = _acquire_layer_lead(
                policy,
                manifest,
                spec,
                spatial_footprint=footprint,
                lead=lead,
                fetch_layer=fetch_layer,
                now_str=now_str,
                decision_cutoff_utc=cutoff_str,
                evidence_kind=evidence_kind,
                pricing=pricing,
                rights=rights,
            )
            cache_hits += 1 if result["from_cache"] else 0
            network_fetches += result["network_fetches"]
            result["rollover_used"] = rolled_over
            if rolled_over:
                rollover_slots += 1
                result["skipped_newer_cycles"] = skipped
                rollover_events.append(
                    {
                        "layer_id": layer_id,
                        "valid_utc": valid_utc,
                        "selected_revision": manifest.revision,
                        "selected_init_utc": manifest.init_utc,
                        "selected_lead_hours": lead,
                        "skipped_newer_cycles": skipped,
                    }
                )

            if spec.step_type == "accum":
                if lead == 0:
                    result["step"] = {
                        "status": "unavailable",
                        "reason": "zero_duration_interval",
                        "step_mm": None,
                        "rate_mm_per_hour": None,
                        "accum_start_utc": result.get("accum_start_utc"),
                        "accum_end_utc": result.get("accum_end_utc"),
                        "native_units": "kg m**-2",
                        "derived_units": "mm/h",
                    }
                elif not manifest.has_lead(layer_id, lead - 1):
                    result["step"] = {
                        "status": "unavailable",
                        "reason": "missing_prior_accumulation",
                        "step_mm": None,
                        "rate_mm_per_hour": None,
                        "accum_start_utc": result.get("accum_start_utc"),
                        "accum_end_utc": result.get("accum_end_utc"),
                        "native_units": "kg m**-2",
                        "derived_units": "mm/h",
                    }
                    result["status"] = "unavailable"
                    result["freshness_status"] = "unavailable"
                    result["reason"] = "missing_prior_accumulation"
                else:
                    prev_result = _acquire_layer_lead(
                        policy,
                        manifest,
                        spec,
                        spatial_footprint=footprint,
                        lead=lead - 1,
                        fetch_layer=fetch_layer,
                        now_str=now_str,
                        decision_cutoff_utc=cutoff_str,
                        evidence_kind=evidence_kind,
                        pricing=pricing,
                        rights=rights,
                    )
                    cache_hits += 1 if prev_result["from_cache"] else 0
                    network_fetches += prev_result["network_fetches"]
                    curr_for_diff = (
                        result if result["status"] == "available" else None
                    )
                    prev_for_diff = (
                        prev_result if prev_result["status"] == "available" else None
                    )
                    step = compute_precip_step(curr_for_diff, prev_for_diff)
                    result["step"] = step
                    if prev_for_diff is not None and result["status"] == "available":
                        # Conservative ADR 0001 receipt & expiry over both interval endpoints
                        result["interval_received_utc"] = max(
                            result["received_utc"], prev_result["received_utc"]
                        )
                        result["interval_expires_utc"] = min(
                            result["expires_utc"], prev_result["expires_utc"]
                        )
                    if step["status"] != "available":
                        result["status"] = "unavailable"
                        result["freshness_status"] = "unavailable"
                        result["reason"] = step["reason"]

            if result["status"] == "available":
                available_slots += 1
            else:
                unavailable_slots += 1
            layer_results[layer_id].append(result)

    # Build paired wind vector view whenever wind components were requested
    wind_vectors: list[dict[str, Any]] = []
    want_uv = "wind_u" in layer_results and "wind_v" in layer_results
    want_sd = "wind_speed" in layer_results and "wind_dir" in layer_results
    if want_uv or want_sd:
        for idx, valid_utc in enumerate(target_instants):
            if want_uv:
                u_rec = layer_results["wind_u"][idx]
                v_rec = layer_results["wind_v"][idx]
                cycle_mismatch = (
                    u_rec["status"] == "available"
                    and v_rec["status"] == "available"
                    and (
                        u_rec.get("revision") != v_rec.get("revision")
                        or u_rec.get("init_utc") != v_rec.get("init_utc")
                    )
                )
                if cycle_mismatch:
                    vec = {
                        "status": "unavailable",
                        "reason": "wind_component_cycle_mismatch",
                        "u_ms": None,
                        "v_ms": None,
                        "speed_ms": None,
                        "direction_deg": None,
                        "units": "m s**-1",
                        "direction_units": "Degree true",
                        "component_source": "native_uv",
                        "derived_fields": [],
                    }
                else:
                    vec = normalize_wind_sample(
                        u_ms=u_rec["value"] if u_rec["status"] == "available" else None,
                        v_ms=v_rec["value"] if v_rec["status"] == "available" else None,
                    )
                wind_vectors.append(
                    {
                        "valid_utc": valid_utc,
                        "valid_local": to_st_johns_display(valid_utc),
                        "u_revision": u_rec.get("revision"),
                        "v_revision": v_rec.get("revision"),
                        "init_utc": u_rec.get("init_utc") or v_rec.get("init_utc"),
                        "rollover_used": bool(u_rec.get("rollover_used") or v_rec.get("rollover_used")),
                        **vec,
                    }
                )
            else:
                s_rec = layer_results["wind_speed"][idx]
                d_rec = layer_results["wind_dir"][idx]
                cycle_mismatch = (
                    s_rec["status"] == "available"
                    and d_rec["status"] == "available"
                    and (
                        s_rec.get("revision") != d_rec.get("revision")
                        or s_rec.get("init_utc") != d_rec.get("init_utc")
                    )
                )
                if cycle_mismatch:
                    vec = {
                        "status": "unavailable",
                        "reason": "wind_component_cycle_mismatch",
                        "u_ms": None,
                        "v_ms": None,
                        "speed_ms": None,
                        "direction_deg": None,
                        "units": "m s**-1",
                        "direction_units": "Degree true",
                        "component_source": "native_speed_direction",
                        "derived_fields": [],
                    }
                else:
                    vec = normalize_wind_sample(
                        speed_ms=s_rec["value"] if s_rec["status"] == "available" else None,
                        direction_deg=d_rec["value"] if d_rec["status"] == "available" else None,
                    )
                wind_vectors.append(
                    {
                        "valid_utc": valid_utc,
                        "valid_local": to_st_johns_display(valid_utc),
                        "speed_revision": s_rec.get("revision"),
                        "dir_revision": d_rec.get("revision"),
                        "init_utc": s_rec.get("init_utc") or d_rec.get("init_utc"),
                        "rollover_used": bool(s_rec.get("rollover_used") or d_rec.get("rollover_used")),
                        **vec,
                    }
                )

    window_start_str = _parse_utc_str(window_start_utc, "window_start_utc")
    window_end_str = _parse_utc_str(window_end_utc, "window_end_utc")
    return {
        "schema_version": HRDPS_SCHEMA_VERSION,
        "provider_id": HRDPS_PROVIDER_ID,
        "product_id": HRDPS_PRODUCT_ID,
        "member_id": HRDPS_MEMBER_ID,
        "grid": HRDPS_GRID_NAME,
        "spatial_footprint": footprint,
        "display_timezone": DISPLAY_TIMEZONE,
        "window_start_utc": window_start_str,
        "window_end_utc": window_end_str,
        "window_start_local": to_st_johns_display(window_start_str),
        "window_end_local": to_st_johns_display(window_end_str),
        "intersecting_valid_utc": list(target_instants),
        "now_utc": now_str,
        "decision_cutoff_utc": cutoff_str,
        "wind_representation": effective_wind,
        "evidence_kind": evidence_kind if available_slots > 0 else "unknown",
        "rights": {
            "licence": rights.licence,
            "attribution": rights.attribution,
            "store_allowed": rights.store_allowed,
            "share_allowed": rights.share_allowed,
        },
        "pricing": {
            "pricing_model": pricing.pricing_model,
            "currency": pricing.currency,
            "unit_rate_usd": str(pricing.unit_rate_usd),
            "pricing_evidence": pricing.pricing_evidence,
        },
        "cycles_considered": [m.summary() for m in manifests],
        "cycles_used": list(cycles_used.values()),
        "excluded_cycles": excluded_cycles,
        "rollover_events": rollover_events,
        "out_of_coverage_slots": out_of_coverage,
        "layers": layer_results,
        "wind_vectors": wind_vectors,
        "summary": {
            "requested_slots": len(target_instants) * len(expanded_layers),
            "available_slots": available_slots,
            "unavailable_slots": unavailable_slots,
            "cache_hits": cache_hits,
            "network_fetches": network_fetches,
            "rollover_slots": rollover_slots,
            "out_of_coverage_count": len(out_of_coverage),
        },
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


def hrdps_contract_summary() -> dict[str, Any]:
    """Return a JSON-safe static summary of the HRDPS refresh contract."""
    return {
        "schema_version": HRDPS_SCHEMA_VERSION,
        "record_schema_version": HRDPS_RECORD_SCHEMA_VERSION,
        "provider_id": HRDPS_PROVIDER_ID,
        "product_id": HRDPS_PRODUCT_ID,
        "member_id": HRDPS_MEMBER_ID,
        "grid": HRDPS_GRID_NAME,
        "cycles_utc": list(HRDPS_CYCLES_UTC),
        "cadence_hours": HRDPS_CADENCE_HOURS,
        "max_published_lead_hours": HRDPS_MAX_PUBLISHED_LEAD_HOURS,
        "display_timezone": DISPLAY_TIMEZONE,
        "pricing_model": DEFAULT_HRDPS_PRICING.pricing_model,
        "currency": DEFAULT_HRDPS_PRICING.currency,
        "pricing_evidence": HRDPS_PRICING_EVIDENCE,
        "licence": HRDPS_LICENCE,
        "attribution": HRDPS_ATTRIBUTION,
        "layer_groups": {k: list(v) for k, v in LAYER_GROUP_ALIASES.items()},
        "layers": {
            lid: {
                "group": spec.group,
                "variable_code": spec.variable_code,
                "level": spec.level,
                "native_units": spec.native_units,
                "derived_units": spec.derived_units,
                "step_type": spec.step_type,
                "grib2_triplet": list(spec.grib2_triplet) if spec.grib2_triplet else None,
                "description": spec.description,
            }
            for lid, spec in sorted(HRDPS_LAYERS.items())
        },
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }
