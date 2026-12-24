"""Causal 365-night Island of Newfoundland V4 backtest engine (M7.6.1 / #910).

Evaluates historical observing decisions strictly causally against an append-only
local :class:`avalon.nl_archive.NLArchive` opened read-only (``read_only=True``,
``?mode=ro&immutable=1`` — fully compatible with ``v4_replay.local_guard()``).

For every local night ``D`` in ``[start_date, end_date]``:
- Freezes ``decision_cutoff_utc = f"{D}T18:00:00Z"`` (``14:30 NST`` /
  ``15:30 NDT`` pre-departure) and never leaks post-``18Z`` runs or future truth.
- Prefers pinned ``departure_18z`` snapshots (falling back to causal
  ``latest_valid`` rows strictly satisfying ``release_utc <= cutoff`` and
  ``received_utc <= cutoff`` when no ``departure_18z`` snapshot exists).
- Evaluates every source in the registry that carries a ``BacktestSpec``
  (``source_registry``) over configured coastal-vs-inland pairs, within that
  spec's lead-day limits:
  * ensembles: the spec's scenario builder -> ``resolve_event_success_payload``
    -> ``resolve_live_decision_payload``. By default GEFS v12 (31 members) and
    WeatherNext 3 (64 members).
  * deterministic: the spec's point series. By default HRDPS 2.5 km, with
    pre-``2026-07-09`` gaps reported as ``hrdps_archive_starts_2026_07_09``.
  A night without usable records is ``forecast_unavailable`` with a reason.
  Forecast sources without a ``BacktestSpec`` are listed in ``skipped_sources``.
- Scores each night strictly against independent post-hoc ground truth:
  - GOES-19 ``ABI-L2-ACMF`` clear-sky mask via ``load_goes_point_truth``
  - Nearest ECCC/GHCNh station cross-check via ``load_station_truth``
  - Missing or DQF-masked truth stays ``truth_unavailable`` (NEVER coerced to
    clear or cloudy failure).

ADR compliance:
- **ADR 0001:** Separate UTC provenance clocks, strict causal ``18Z`` cutoff,
  UTC joins, ``America/St_Johns`` display metadata.
- **ADR 0002:** ``probability_claim_status = "uncalibrated-withheld"``,
  ``silent_fallback_permitted = False``, no uncalibrated trip-success claims;
  empirical Brier/reliability/hit rates are explicitly labeled retrospective
  backtest metrics conditional on site access and weather-only open-sky bounds.
- **ADR 0003:** Zero network access, zero archive writes, zero raw private
  coordinate keys or local filesystem paths in JSON or Markdown outputs.

``--reconstruction`` is a separate, opt-in **research reconstruction** (#947,
ADR 0004) for backfilled forecasts, which the strict mode above excludes. It
assumes each run was available at its initialisation time plus a documented
per-source delay, scores total cloud at 00 and 06 UTC against GOES-19, and
compares with persistence and trailing climatology. It is not a causal replay,
shares no aggregation or output shape with the strict mode and does not run the
V4 drive-or-stay decision.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

import numpy as np

from .live_outlook import (
    DEFAULT_PACKUP_S,
    DEFAULT_PRICES,
    DEFAULT_SETUP_S,
    DEFAULT_SWITCH_HURDLE,
    OSRM_WHITBOURNE_OUTBOUND_S,
    OSRM_WHITBOURNE_RETURN_S,
)
from .nl_archive import _GRID_SELECT_COLS, NLArchive, _find_nearest_cell, resolve_archive_dir
from .nl_context_ingest import NL_ANCHORS
from .nl_truth_ingest import (
    load_goes_point_truth,
    load_station_truth,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    PLAN_SCHEMA_VERSION,
    _format_utc,
    build_observing_plan,
    to_st_johns_display,
)
from .provider_cache_policy import (
    FORBIDDEN_COORDINATE_KEYS,
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
)
from .site_viewing_direction import evaluate_sites_viewing_direction
from .source_registry import DEFAULT_REGISTRY, FORECAST_KINDS, SourceDefinition, SourceRegistry
from .v4_event_success import (
    DEFAULT_CLEAR_MIN_FRACTION,
    DEFAULT_OVERCAST_MAX_FRACTION,
    OBSERVING_MODES,
    resolve_event_success_payload,
)
from .v4_live_adapter import build_live_v4_request
from .v4_live_decision import resolve_live_decision_payload
from .v4_live_scenarios import DEFAULT_CLOUD_RECONCILIATION, DEFAULT_MAX_UNION_RESIDUAL


BACKTEST_SCHEMA_VERSION = "avalon-nl-backtest-year/v1"
MODEL_GEFS = DEFAULT_REGISTRY.get("nl-gefs").backtest.model_id
MODEL_WN3 = DEFAULT_REGISTRY.get("nl-wn3").backtest.model_id
MODEL_HRDPS = DEFAULT_REGISTRY.get("nl-hrdps").backtest.model_id
ALL_MODELS: tuple[str, ...] = tuple(d.backtest.model_id for d in DEFAULT_REGISTRY.backtest_sources())
NO_BACKTEST_REASON = "no_backtest_function"

DEFAULT_NIGHT_START_HOUR_UTC = 1
DEFAULT_NIGHT_END_HOUR_UTC = 5
DEFAULT_LEAD_DAYS: tuple[int, ...] = (1, 3, 7, 14)
DEFAULT_MODE = "visual"

SEASONS: tuple[str, ...] = ("winter_djf", "spring_mam", "summer_jja", "fall_son")
SEASON_LABELS: dict[str, str] = {
    "winter_djf": "Winter (DJF)",
    "spring_mam": "Spring (MAM)",
    "summer_jja": "Summer (JJA)",
    "fall_son": "Fall (SON)",
}

# Sensitivity sweep defaults (#886 max_union_residual, #894 cloud thresholds, switch_hurdle)
SWEEP_MAX_UNION_RESIDUAL: tuple[str, ...] = ("0.05", "0.10", "0.15")
SWEEP_WEATHER_THRESHOLDS: tuple[tuple[str, str], ...] = (
    ("0.75", "0.05"),
    ("0.80", "0.10"),
    ("0.70", "0.05"),
)
SWEEP_SWITCH_HURDLE: tuple[str, ...] = ("0.10", "0.15", "0.20")

# Public nearest airport station IDs mapped internally (never emitting coordinates).
ANCHOR_NEAREST_STATION: dict[str, str] = {
    "st-johns": "CYYT",
    "whitbourne": "CYYT",
    "terra-nova": "CYQX",
    "gander": "CYQX",
    "grand-falls": "CYQX",
    "corner-brook": "CYDF",
    "st-anthony": "CYAY",
}

EMPIRICAL_DISCLAIMER = (
    "Empirical retrospective backtest hit rates, Brier scores, and payoff counts "
    "over archived nights conditional on open site access and weather-only sky "
    "bounds; NOT calibrated future trip-success probabilities."
)

_RAW_COORD_PAIR_RE = re.compile(
    r"(?<![A-Za-z0-9_])[+-]?\d{1,3}\.\d+\s*,\s*[+-]?\d{1,3}\.\d+(?![A-Za-z0-9_])"
)
_LOCAL_PATH_PATTERNS: tuple[str, ...] = (
    "/Users/",
    "/home/",
    "/tmp/",
    "/var/folders/",
    "/private/",
    "catalog.sqlite",
    "m5-wn3.sqlite",
)
_SQLITE_PATH_RE = re.compile(
    r"(?i)(?:catalogs[/\\])?[A-Za-z0-9._-]+\.sqlite(?:-(?:wal|shm|journal)|\.legacy-bak)?"
)
_HOUR = timedelta(hours=1)
_DAY = timedelta(days=1)
_GOES_CLEAR_CATEGORIES = frozenset({"clear", "probably_clear"})
_STATION_CLEAR_CATEGORIES = frozenset({"clear", "mainly_clear"})


@dataclass(frozen=True)
class CoastalInlandPair:
    """Public coastal-vs-inland Newfoundland comparison pair (no raw coords emitted)."""

    pair_id: str
    home_site_id: str
    inland_site_id: str
    label: str
    home_station_id: str
    inland_station_id: str
    outbound_seconds: int
    return_seconds: int
    drive_time_basis: str

    def to_summary(self) -> dict[str, Any]:
        return {
            "pair_id": self.pair_id,
            "home_site_id": self.home_site_id,
            "inland_site_id": self.inland_site_id,
            "label": self.label,
            "home_station_id": self.home_station_id,
            "inland_station_id": self.inland_station_id,
            "outbound_seconds": self.outbound_seconds,
            "return_seconds": self.return_seconds,
            "round_trip_seconds": self.outbound_seconds + self.return_seconds,
            "drive_time_basis": self.drive_time_basis,
        }


DEFAULT_PAIRS: tuple[CoastalInlandPair, ...] = (
    CoastalInlandPair(
        pair_id="st-johns-vs-whitbourne",
        home_site_id="st-johns",
        inland_site_id="whitbourne",
        label="St. John's vs Whitbourne (Avalon coast vs interior)",
        home_station_id="CYYT",
        inland_station_id="CYYT",
        outbound_seconds=OSRM_WHITBOURNE_OUTBOUND_S,
        return_seconds=OSRM_WHITBOURNE_RETURN_S,
        drive_time_basis="osrm_local_baseline_738",
    ),
    CoastalInlandPair(
        pair_id="st-johns-vs-terra-nova",
        home_site_id="st-johns",
        inland_site_id="terra-nova",
        label="St. John's vs Terra Nova (Avalon vs dark-sky preserve)",
        home_station_id="CYYT",
        inland_station_id="CYQX",
        outbound_seconds=8400,
        return_seconds=8400,
        drive_time_basis="estimated_public_highway",
    ),
    CoastalInlandPair(
        pair_id="corner-brook-vs-grand-falls",
        home_site_id="corner-brook",
        inland_site_id="grand-falls",
        label="Corner Brook vs Grand Falls (West coast vs central interior)",
        home_station_id="CYDF",
        inland_station_id="CYQX",
        outbound_seconds=7200,
        return_seconds=7200,
        drive_time_basis="estimated_public_highway",
    ),
)

_PAIRS_BY_ID: dict[str, CoastalInlandPair] = {p.pair_id: p for p in DEFAULT_PAIRS}


class BacktestError(ValueError):
    """Structured validation or privacy error raised by the backtest engine."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# Privacy, date, season, and pair helpers
# ---------------------------------------------------------------------------

def _assert_privacy_safe(obj: Any, *, forbidden_paths: Sequence[str] = (), path: str = "") -> None:
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if type(k) is not str:
                raise BacktestError("invalid_type", f"Non-string key at '{path}'.")
            if k.lower() in FORBIDDEN_COORDINATE_KEYS:
                raise BacktestError(
                    "private_coordinates_forbidden",
                    f"Forbidden coordinate key '{path}{k}' detected in backtest output.",
                )
            _assert_privacy_safe(v, forbidden_paths=forbidden_paths, path=f"{path}{k}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_privacy_safe(item, forbidden_paths=forbidden_paths, path=f"{path}[{idx}].")
    elif isinstance(obj, str):
        if _RAW_COORD_PAIR_RE.search(obj):
            raise BacktestError(
                "private_coordinates_forbidden",
                f"Raw coordinate pair detected in backtest output at '{path}'.",
            )
        for token in _LOCAL_PATH_PATTERNS:
            if token in obj:
                raise BacktestError(
                    "local_path_leaked",
                    f"Local filesystem path token '{token}' detected at '{path}'.",
                )
        if _SQLITE_PATH_RE.search(obj):
            raise BacktestError(
                "local_path_leaked",
                f"Archive database filename detected at '{path}'.",
            )
        for fp in forbidden_paths:
            if fp and fp in obj:
                raise BacktestError(
                    "local_path_leaked",
                    f"Resolved archive path leaked at '{path}'.",
                )


def _assert_text_privacy_safe(text: str, *, forbidden_paths: Sequence[str] = ()) -> None:
    if _RAW_COORD_PAIR_RE.search(text):
        raise BacktestError("private_coordinates_forbidden", "Raw coordinate pair detected in report text.")
    for token in _LOCAL_PATH_PATTERNS:
        if token in text:
            raise BacktestError("local_path_leaked", f"Local filesystem path token '{token}' detected in report text.")
    if _SQLITE_PATH_RE.search(text):
        raise BacktestError("local_path_leaked", "Archive database filename detected in report text.")
    for fp in forbidden_paths:
        if fp and fp in text:
            raise BacktestError("local_path_leaked", "Resolved archive path leaked in report text.")


def _parse_iso_date(raw: str | date, label: str = "date") -> date:
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if not isinstance(raw, str):
        raise BacktestError("invalid_date", f"'{label}' must be YYYY-MM-DD.")
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise BacktestError("invalid_date", f"'{label}' must be YYYY-MM-DD (got {raw!r}).") from exc


def season_for_date(d: date | str) -> str:
    """Return meteorological season key (``winter_djf``, ``spring_mam``, ``summer_jja``, ``fall_son``)."""
    dt = _parse_iso_date(d)
    if dt.month in (12, 1, 2):
        return "winter_djf"
    if dt.month in (3, 4, 5):
        return "spring_mam"
    if dt.month in (6, 7, 8):
        return "summer_jja"
    return "fall_son"


def lead_bucket_label(lead_day: int) -> str:
    if lead_day <= 1:
        return "day_1"
    if lead_day <= 3:
        return "day_3"
    if lead_day <= 7:
        return "day_7"
    return "day_14"


def _to_fraction(value: Fraction | int | float | str, label: str) -> Fraction:
    if isinstance(value, Fraction):
        return value
    if isinstance(value, bool):
        raise BacktestError("invalid_number", f"'{label}' must not be a bool.")
    try:
        return Fraction(str(value).strip())
    except (ValueError, ZeroDivisionError) as exc:
        raise BacktestError("invalid_number", f"'{label}' is not a valid fraction: {value!r}.") from exc


def _anchor_coords(site_id: str) -> tuple[float, float]:
    """Internal-only coordinate lookup from public NL_ANCHORS (never emitted)."""
    if site_id not in NL_ANCHORS:
        raise BacktestError("unknown_anchor", f"Unknown public NL anchor '{site_id}'.")
    site = NL_ANCHORS[site_id]
    return float(site.latitude_deg), float(site.longitude_deg)


def parse_pair_spec(raw: str | CoastalInlandPair) -> CoastalInlandPair:
    """Parse a known pair ID or ``home_site:inland_site`` specification."""
    if isinstance(raw, CoastalInlandPair):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        raise BacktestError("invalid_pair", "Pair spec must be a non-empty string.")
    spec = raw.strip()
    if spec in _PAIRS_BY_ID:
        return _PAIRS_BY_ID[spec]
    if ":" in spec:
        home_id, inland_id = (part.strip() for part in spec.split(":", 1))
    elif "-vs-" in spec:
        home_id, inland_id = (part.strip() for part in spec.split("-vs-", 1))
    else:
        raise BacktestError(
            "invalid_pair",
            f"Unknown pair '{spec}'. Use one of {sorted(_PAIRS_BY_ID)} or 'home:inland'.",
        )
    if home_id not in NL_ANCHORS or inland_id not in NL_ANCHORS:
        raise BacktestError(
            "unknown_anchor",
            f"Pair '{spec}' must reference known public NL anchors: {sorted(NL_ANCHORS)}.",
        )
    if home_id == inland_id:
        raise BacktestError("invalid_pair", f"Pair '{spec}' requires two distinct anchors.")
    pair_id = f"{home_id}-vs-{inland_id}"
    if pair_id in _PAIRS_BY_ID:
        return _PAIRS_BY_ID[pair_id]
    return CoastalInlandPair(
        pair_id=pair_id,
        home_site_id=home_id,
        inland_site_id=inland_id,
        label=f"{home_id} vs {inland_id}",
        home_station_id=ANCHOR_NEAREST_STATION.get(home_id, "CYYT"),
        inland_station_id=ANCHOR_NEAREST_STATION.get(inland_id, "CYQX"),
        outbound_seconds=5400,
        return_seconds=5400,
        drive_time_basis="default_custom_pair_estimate",
    )


def _night_window_utc(
    night_date: date,
    *,
    night_start_hour_utc: int,
    night_end_hour_utc: int,
) -> tuple[datetime, datetime, datetime]:
    """Return ``(valid_start_dt, valid_end_dt, session_end_dt)`` for local night ``D``.

    Local night ``D`` maps to early UTC hours of ``D + 1`` (e.g. ``01:00Z..05:00Z``,
    which is ``21:30..01:30 NST`` / ``22:30..02:30 NDT`` in ``America/St_Johns``).
    """
    if not (0 <= night_start_hour_utc <= night_end_hour_utc <= 23):
        raise BacktestError(
            "invalid_window",
            "night_start_hour_utc and night_end_hour_utc must satisfy 0 <= start <= end <= 23.",
        )
    next_day = night_date + _DAY
    start_dt = datetime(next_day.year, next_day.month, next_day.day, night_start_hour_utc, tzinfo=timezone.utc)
    end_dt = datetime(next_day.year, next_day.month, next_day.day, night_end_hour_utc, tzinfo=timezone.utc)
    session_end_dt = end_dt + _HOUR
    return start_dt, end_dt, session_end_dt


def _cutoff_utc_for_lead(night_date: date, lead_day: int) -> str:
    """Return strict causal ``18:00:00Z`` cutoff for ``night_date`` at ``lead_day``."""
    if lead_day < 1:
        raise BacktestError("invalid_lead_day", "lead_day must be >= 1.")
    cutoff_date = night_date - timedelta(days=lead_day - 1)
    dt = datetime(cutoff_date.year, cutoff_date.month, cutoff_date.day, 18, 0, 0, tzinfo=timezone.utc)
    return _format_utc(dt)


# ---------------------------------------------------------------------------
# Independent ground truth loaders (post-hoc scoring; NEVER passed to forecast)
# ---------------------------------------------------------------------------

def _classify_goes_site_truth(
    archive: NLArchive,
    site_id: str,
    start_utc: str,
    end_utc: str,
    *,
    clear_min_fraction: Fraction,
    overcast_max_fraction: Fraction,
) -> dict[str, Any]:
    """Load GOES-19 ACMF ground truth for one site-night without coercing missing/DQF."""
    lat, lon = _anchor_coords(site_id)
    try:
        goes = load_goes_point_truth(
            archive,
            lat,
            lon,
            start_utc,
            end_utc,
            product="ABI-L2-ACMF",
            decision_cutoff_utc=None,
        )
    except Exception as exc:
        return {
            "site_id": site_id,
            "truth_source": "goes19-acmf",
            "status": "truth_unavailable",
            "reason": f"goes_read_error:{type(exc).__name__}",
            "clear_fraction": None,
            "strict_clear_fraction": None,
            "is_overcast": None,
            "valid_count": 0,
            "masked_count": 0,
            "total_count": 0,
            "observed_hours_utc": [],
        }

    series = goes.get("series") or []
    valid_vals: list[dict[str, Any]] = []
    masked_count = 0
    for pt in series:
        if pt.get("status") == "value" and pt.get("value") is not None:
            valid_vals.append(pt)
        else:
            masked_count += 1

    if not valid_vals:
        reason = "no_goes_scans" if not series else "all_scans_dqf_masked"
        return {
            "site_id": site_id,
            "truth_source": "goes19-acmf",
            "status": "truth_unavailable",
            "reason": reason,
            "clear_fraction": None,
            "strict_clear_fraction": None,
            "is_overcast": None,
            "valid_count": 0,
            "masked_count": masked_count,
            "total_count": len(series),
            "observed_hours_utc": [],
        }

    n_valid = len(valid_vals)
    clear_hits = sum(
        1 for pt in valid_vals
        if pt.get("category") in _GOES_CLEAR_CATEGORIES or int(round(float(pt["value"]))) in (0, 1)
    )
    strict_clear_hits = sum(
        1 for pt in valid_vals
        if pt.get("category") == "clear" or int(round(float(pt["value"]))) == 0
    )
    clear_frac = Fraction(clear_hits, n_valid)
    strict_frac = Fraction(strict_clear_hits, n_valid)
    is_clear = clear_frac >= clear_min_fraction
    is_overcast = clear_frac <= overcast_max_fraction

    return {
        "site_id": site_id,
        "truth_source": "goes19-acmf",
        "status": "clear" if is_clear else "cloudy",
        "reason": None,
        "clear_fraction": float(clear_frac),
        "clear_fraction_exact": f"{clear_frac.numerator}/{clear_frac.denominator}",
        "strict_clear_fraction": float(strict_frac),
        "is_overcast": bool(is_overcast),
        "valid_count": n_valid,
        "masked_count": masked_count,
        "total_count": len(series),
        "observed_hours_utc": [str(pt["valid_utc"]) for pt in valid_vals],
    }


def _load_station_site_truth(
    archive: NLArchive,
    station_id: str,
    start_utc: str,
    end_utc: str,
) -> dict[str, Any]:
    """Load supplemental ECCC/GHCNh station cross-check (never coerces missing cloud)."""
    try:
        st = load_station_truth(
            archive,
            station_id,
            start_utc,
            end_utc,
            decision_cutoff_utc=None,
        )
    except Exception as exc:
        return {
            "station_id": station_id,
            "status": "unavailable",
            "reason": f"station_read_error:{type(exc).__name__}",
            "obs_count": 0,
            "cloud_obs_count": 0,
            "missing_cloud_count": 0,
            "clear_fraction": None,
        }

    obs = st.get("observations") or []
    if not obs:
        return {
            "station_id": station_id,
            "status": "unavailable",
            "reason": "no_station_obs",
            "obs_count": 0,
            "cloud_obs_count": 0,
            "missing_cloud_count": 0,
            "clear_fraction": None,
        }

    clear_hits = 0
    cloud_obs = 0
    missing_cloud = 0
    for row in obs:
        oktas = row.get("cloud_oktas")
        cat = row.get("cloud_category")
        if isinstance(oktas, int) and 0 <= oktas <= 8:
            cloud_obs += 1
            if oktas <= 2:
                clear_hits += 1
        elif isinstance(cat, str) and cat:
            cloud_obs += 1
            if cat in _STATION_CLEAR_CATEGORIES:
                clear_hits += 1
        else:
            missing_cloud += 1

    if cloud_obs == 0:
        return {
            "station_id": station_id,
            "status": "missing_cloud",
            "reason": "all_station_cloud_fields_missing",
            "obs_count": len(obs),
            "cloud_obs_count": 0,
            "missing_cloud_count": missing_cloud,
            "clear_fraction": None,
        }

    return {
        "station_id": station_id,
        "status": "available",
        "reason": None,
        "obs_count": len(obs),
        "cloud_obs_count": cloud_obs,
        "missing_cloud_count": missing_cloud,
        "clear_fraction": float(Fraction(clear_hits, cloud_obs)),
    }


# ---------------------------------------------------------------------------
# Causal forecast runners (registry-supplied ensemble and deterministic sources)
# ---------------------------------------------------------------------------

def _select_causal_role(
    archive: NLArchive,
    source: str,
    field: str,
    valid_start_utc: str,
    valid_end_utc: str,
    decision_cutoff_utc: str,
) -> tuple[str | None, str | None, list[Any]]:
    """Prefer pinned ``departure_18z``; fall back to causal ``latest_valid`` only if absent.

    Both queries pass ``decision_cutoff_utc`` so no post-cutoff receipt/release
    can ever leak into historical decisions (ADR 0001).
    """
    dep_rows = archive.query_grid_as_of(
        source,
        field,
        valid_start_utc,
        valid_end_utc,
        decision_cutoff_utc=decision_cutoff_utc,
        snapshot_role="departure_18z",
        mode="historical_replay",
        include_array=False,
    )
    if dep_rows:
        return "departure_18z", "departure_18z", dep_rows

    any_rows = archive.query_grid_as_of(
        source,
        field,
        valid_start_utc,
        valid_end_utc,
        decision_cutoff_utc=decision_cutoff_utc,
        snapshot_role=None,
        mode="historical_replay",
        include_array=False,
    )
    if any_rows:
        return None, "latest_valid_causal", any_rows

    return None, None, []


def _infer_evidence_kind(rows: Sequence[Any]) -> str:
    kinds = {str(r.evidence_kind) for r in rows}
    if "simulation" in kinds:
        return "simulation"
    if "provider" in kinds:
        return "provider"
    if "retained" in kinds:
        return "retained"
    return "unknown"


def _build_backtest_live_request(
    *,
    pair: CoastalInlandPair,
    night_date: date,
    lead_day: int,
    valid_start_utc: str,
    session_end_utc: str,
    cutoff_utc: str,
    mode: str,
    source_id: str,
    evidence_kind: str,
    receipt_utc: str,
    expires_utc: str,
    switch_hurdle: Fraction,
) -> dict[str, Any]:
    event_id = f"bt-{pair.pair_id}-{night_date.isoformat()}-d{lead_day}-{source_id}"
    sha = hashlib.sha256(event_id.encode("utf-8")).hexdigest()
    sess_end_dt = datetime.fromisoformat(session_end_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    return_deadline_utc = _format_utc(sess_end_dt + timedelta(hours=8))
    method = (
        "visual" if mode == "visual"
        else ("telescope" if mode == "telescope" else "camera")
    )
    timing_mode = "scheduled" if mode == "scheduled_exposure" else "continuous"
    max_out_s = max(5400, pair.outbound_seconds + 1800)
    plan_ev_kind = evidence_kind if evidence_kind in ("provider", "retained", "simulation", "unknown") else "unknown"
    raw_plan = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_id": f"bt-{night_date.isoformat()}-d{lead_day}"[:128],
        "plan_kind": "live",
        "replay_ref": None,
        "event": {
            "event_id": event_id,
            "event_class": "field",
            "target_id": "backtest_clear_sky",
            "evidence_kind": plan_ev_kind,
            "provider": {
                "source_id": source_id,
                "edition": "nl-archive-backtest",
                "release_utc": None,
                "receipt_utc": receipt_utc,
                "expires_utc": expires_utc,
                "content_sha256": sha,
            },
        },
        "observer": {
            "origin_ref": {
                "kind": "public-site",
                "id": pair.home_site_id,
                "label": pair.home_site_id,
                "private_coordinates_redacted": True,
            },
            "candidate_site_ids": [pair.home_site_id, pair.inland_site_id],
            "map_pin_ref": None,
            "display_timezone": DISPLAY_TIMEZONE,
        },
        "observing_mode": {
            "method": method,
            "timing_mode": timing_mode,
            "minimum_continuous_seconds": 600,
            "scheduled_exposure_seconds": 600 if timing_mode == "scheduled" else None,
            "band": "visible",
            "path_models": ["stationary"],
        },
        "interval": {
            "start_utc": valid_start_utc,
            "end_utc": session_end_utc,
            "display_timezone": DISPLAY_TIMEZONE,
        },
        "decision_cutoff": {"cutoff_utc": cutoff_utc},
        "constraints": {
            "setup_minutes": DEFAULT_SETUP_S // 60,
            "pack_up_minutes": DEFAULT_PACKUP_S // 60,
            "cooldown_minutes": 0,
            "max_outbound_drive_seconds": max_out_s,
            "preferred_round_trip_drive_hours": 1,
            "return_deadline_utc": return_deadline_utc,
            "darkness_preference": "astronomical",
            "min_horizon_clearance_deg": 0,
            "switch_hurdle": float(switch_hurdle),
            "prices": {"drive": float(DEFAULT_PRICES["drive"]), "excess": 0, "wait": 0, "regret": 0},
            "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
        },
        "evidence_state": {
            "silent_fallback_permitted": False,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        },
    }
    plan = build_observing_plan(raw_plan, now_utc=cutoff_utc)
    return build_live_v4_request(plan, now_utc=cutoff_utc)


def _build_weather_only_viewing_direction(
    *,
    pair: CoastalInlandPair,
    event_id: str,
    valid_start_utc: str,
    session_end_utc: str,
    cutoff_utc: str,
    expires_utc: str,
) -> dict[str, Any]:
    """Construct an explicit weather-only open-sky viewing envelope for backtest builders that ask for one.

    Clearly tagged ``evidence_kind="simulation"`` so unverified terrain horizons
    are never misrepresented as provider observations (ADR 0002).
    """
    site_inputs = []
    for sid in (pair.home_site_id, pair.inland_site_id):
        site_inputs.append({
            "site_id": sid,
            "label": sid,
            "access_status": "verified_open",
            "access_disposition": "eligible",
            "access_reasons": [],
            "track": [
                {"utc": valid_start_utc, "azimuth_deg": 180.0, "altitude_deg": 45.0},
                {"utc": session_end_utc, "azimuth_deg": 180.0, "altitude_deg": 45.0},
            ],
            "terrain": {
                "site_id": sid,
                "source": "weather-only-open-sky-assumption",
                "edition": "backtest-v1",
                "product": "synthetic-flat",
                "evidence_kind": "simulation",
                "release_utc": cutoff_utc,
                "received_utc": cutoff_utc,
                "expires_utc": expires_utc,
                "vertical_datum": "CGVD2013",
                "sector_width_deg": 360.0,
                "resolution_m": 30.0,
                "complete": True,
                "sectors": [{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0, "margin_deg": 0.0}],
            },
            "buildings": {
                "site_id": sid,
                "source": "weather-only-open-sky-assumption",
                "edition": "backtest-v1",
                "evidence_kind": "simulation",
                "release_utc": cutoff_utc,
                "received_utc": cutoff_utc,
                "expires_utc": expires_utc,
                "vertical_datum": "CGVD2013",
                "covered": True,
                "obstacles": [],
            },
            "lighting": {
                "site_id": sid,
                "source": "weather-only-open-sky-assumption",
                "edition": "backtest-v1",
                "product": "daily",
                "units": "nW cm^-2 sr^-1",
                "date": valid_start_utc[:10],
                "evidence_kind": "simulation",
                "release_utc": cutoff_utc,
                "received_utc": cutoff_utc,
                "expires_utc": expires_utc,
                "sectors": [{
                    "azimuth_min_deg": 0.0,
                    "azimuth_max_deg": 360.0,
                    "radiance": 1.0,
                    "local_glare": "none",
                    "snow_flag": "snow_free",
                    "lunar_flag": "none",
                }],
            },
        })
    return evaluate_sites_viewing_direction({
        "decision_cutoff_utc": cutoff_utc,
        "as_of_utc": cutoff_utc,
        "event_id": event_id,
        "target": "backtest_clear_sky",
        "event_interval": {"start_utc": valid_start_utc, "end_utc": session_end_utc},
        "evidence_kind": "simulation",
        "min_clearance_deg": 0.0,
        "sites": site_inputs,
    })


def _build_backtest_options(
    pair: CoastalInlandPair,
    *,
    cutoff_utc: str,
    win_start_utc: str,
    sess_end_utc: str,
    evidence_kind: str,
) -> list[dict[str, Any]]:
    cutoff_dt = datetime.fromisoformat(cutoff_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    win_start_dt = datetime.fromisoformat(win_start_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    sess_end_dt = datetime.fromisoformat(sess_end_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    home_depart_dt = max(cutoff_dt, win_start_dt - timedelta(seconds=DEFAULT_SETUP_S))
    away_depart_dt = max(cutoff_dt, win_start_dt - timedelta(seconds=pair.outbound_seconds + DEFAULT_SETUP_S))
    deadline_utc = _format_utc(sess_end_dt + timedelta(hours=8))
    max_out_s = max(5400, pair.outbound_seconds + 1800)
    return [
        {
            "policy_id": "home",
            "site_id": pair.home_site_id,
            "kind": "stay",
            "outbound_seconds": 0,
            "return_seconds": 0,
            "wait_seconds": 0,
            "setup_seconds": DEFAULT_SETUP_S,
            "packup_seconds": DEFAULT_PACKUP_S,
            "depart_utc": _format_utc(home_depart_dt),
            "return_deadline_utc": deadline_utc,
            "access_status": "verified_open",
            "site_disposition": "eligible",
            "evidence_kind": evidence_kind,
        },
        {
            "policy_id": f"drive-{pair.inland_site_id}",
            "site_id": pair.inland_site_id,
            "kind": "drive",
            "outbound_seconds": pair.outbound_seconds,
            "return_seconds": pair.return_seconds,
            "wait_seconds": 0,
            "setup_seconds": DEFAULT_SETUP_S,
            "packup_seconds": DEFAULT_PACKUP_S,
            "max_outbound_drive_seconds": max_out_s,
            "depart_utc": _format_utc(away_depart_dt),
            "return_deadline_utc": deadline_utc,
            "access_status": "verified_open",
            "site_disposition": "eligible",
            "evidence_kind": evidence_kind,
        },
    ]


def _extract_site_forecast_metrics(
    event_success: Mapping[str, Any],
    site_id: str,
    mode: str,
) -> dict[str, Any]:
    s_row = (event_success.get("sites") or {}).get(site_id) or {}
    m_row = (s_row.get("modes") or {}).get(mode) or {}
    mass = m_row.get("mass") or {}
    pass_val = (mass.get("pass") or {}).get("value")
    fail_val = (mass.get("fail") or {}).get("value")
    unk_val = (mass.get("unknown") or {}).get("value")
    pass_f = float(pass_val) if pass_val is not None else 0.0
    fail_f = float(fail_val) if fail_val is not None else 0.0
    unk_f = float(unk_val) if unk_val is not None else 1.0
    # When unknown mass is 0, p_clear is exact; otherwise keep bounds explicit.
    p_resolved = pass_f if unk_f == 0.0 else None
    p_mid = pass_f + 0.5 * unk_f
    return {
        "pass_mass": pass_f,
        "fail_mass": fail_f,
        "unknown_mass": unk_f,
        "p_clear_resolved": p_resolved,
        "p_clear_lower": pass_f,
        "p_clear_midpoint": p_mid,
        "p_clear_upper": pass_f + unk_f,
        "counts": dict(m_row.get("counts") or {}),
    }


def _unavailable(definition: SourceDefinition, reason: str) -> dict[str, Any]:
    return {
        "model": definition.backtest.model_id,
        "source": definition.archive_sources[0],
        "status": "forecast_unavailable",
        "reason": reason,
        "snapshot_role_used": None,
        "action": None,
        "decision_status": "unavailable",
        "run_utc": None,
        "sites": {},
    }


def _before_archive(definition: SourceDefinition, night_date: date) -> bool:
    return (
        definition.earliest_gap is not None
        and night_date.isoformat() < str(definition.earliest_utc)[:10]
    )


def _evaluate_v4_ensemble_night(
    *,
    definition: SourceDefinition,
    archive: NLArchive,
    pair: CoastalInlandPair,
    night_date: date,
    lead_day: int,
    valid_start_utc: str,
    valid_end_utc: str,
    session_end_utc: str,
    cutoff_utc: str,
    mode: str,
    cloud_reconciliation: str,
    max_union_residual: Fraction,
    clear_min_fraction: Fraction,
    overcast_max_fraction: Fraction,
    switch_hurdle: Fraction,
) -> dict[str, Any]:
    spec = definition.backtest
    model_id = spec.model_id
    source_id = definition.archive_sources[0]
    role_filter, role_used, rows = _select_causal_role(
        archive, source_id, definition.primary_field, valid_start_utc, valid_end_utc, cutoff_utc
    )
    if not rows:
        return _unavailable(
            definition,
            definition.earliest_gap if _before_archive(definition, night_date)
            else f"{source_id}_archive_unavailable",
        )

    ev_kind = _infer_evidence_kind(rows)
    latest_receipt = max(r.received_utc for r in rows)
    run_utcs = sorted({r.run_utc for r in rows})
    valid_times_avail = sorted({r.valid_utc for r in rows})
    eff_start_utc = valid_times_avail[0]
    eff_end_utc = valid_times_avail[-1]
    eff_end_dt = datetime.fromisoformat(eff_end_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    eff_session_end_utc = _format_utc(eff_end_dt + _HOUR)
    expires_utc = _format_utc(eff_end_dt + timedelta(hours=24))

    live_req = _build_backtest_live_request(
        pair=pair,
        night_date=night_date,
        lead_day=lead_day,
        valid_start_utc=eff_start_utc,
        session_end_utc=eff_session_end_utc,
        cutoff_utc=cutoff_utc,
        mode=mode,
        source_id=source_id,
        evidence_kind=ev_kind,
        receipt_utc=latest_receipt,
        expires_utc=expires_utc,
        switch_hurdle=switch_hurdle,
    )

    home_lat, home_lon = _anchor_coords(pair.home_site_id)
    inland_lat, inland_lon = _anchor_coords(pair.inland_site_id)
    event_id = live_req["plan"]["plan_id"] + f"-{source_id}"

    sites = (
        {"site_id": pair.home_site_id, "lat": home_lat, "lon": home_lon},
        {"site_id": pair.inland_site_id, "lat": inland_lat, "lon": inland_lon},
    )
    viewing_direction = None
    if spec.open_sky_direction:
        viewing_direction = _build_weather_only_viewing_direction(
            pair=pair,
            event_id=event_id,
            valid_start_utc=eff_start_utc,
            session_end_utc=eff_session_end_utc,
            cutoff_utc=cutoff_utc,
            expires_utc=expires_utc,
        )
    try:
        scenarios = spec.scenarios(
            archive,
            live_request=live_req,
            sites=sites,
            valid_start_utc=eff_start_utc,
            valid_end_utc=eff_end_utc,
            decision_cutoff_utc=cutoff_utc,
            viewing_direction=viewing_direction,
            source_id=source_id,
            snapshot_role=role_filter,
            mode="historical_replay",
            cloud_reconciliation=cloud_reconciliation,
            max_union_residual=max_union_residual,
            now_utc=cutoff_utc,
        )
    except ImportError as exc:
        return _unavailable(definition, f"missing_package:{exc.name}")
    members = scenarios.get("members") or ()
    if members and len(members) != definition.member_count:
        return _unavailable(definition, "member_count_mismatch")

    event_vis = {
        "event_class": "deep_sky",
        "event_id": event_id,
        "evidence_kind": ev_kind,
        "sites": {
            pair.home_site_id: {
                "status": "available",
                "intervals": [{"start_utc": eff_start_utc, "end_utc": eff_session_end_utc}],
            },
            pair.inland_site_id: {
                "status": "available",
                "intervals": [{"start_utc": eff_start_utc, "end_utc": eff_session_end_utc}],
            },
        },
    }
    session_cfg = {
        "window_start_utc": eff_start_utc,
        "window_end_utc": eff_session_end_utc,
        "setup_seconds": DEFAULT_SETUP_S,
        "pack_up_seconds": DEFAULT_PACKUP_S,
        "recording_duration_seconds": 600.0,
        "exposure_duration_seconds": 600.0,
        "visual_duration_seconds": 600.0,
        "telescope_duration_seconds": 600.0,
    }
    ev_success = resolve_event_success_payload({
        "scenarios": scenarios,
        "event_visibility": event_vis,
        "session": session_cfg,
        "modes": [mode],
        "weather_thresholds": {
            "clear_min_fraction": str(clear_min_fraction),
            "overcast_max_fraction": str(overcast_max_fraction),
        },
        "decision_cutoff_utc": cutoff_utc,
        "as_of_utc": cutoff_utc,
        "plan_mode": "replay",
    })
    decision = resolve_live_decision_payload({
        "decision_cutoff_utc": cutoff_utc,
        "as_of_utc": cutoff_utc,
        "common_window": {"start_utc": eff_start_utc, "end_utc": eff_session_end_utc},
        "home_policy_id": "home",
        "options": _build_backtest_options(
            pair,
            cutoff_utc=cutoff_utc,
            win_start_utc=eff_start_utc,
            sess_end_utc=eff_session_end_utc,
            evidence_kind=ev_kind,
        ),
        "prices": DEFAULT_PRICES,
        "switch_hurdle": str(switch_hurdle),
        "path_models": ["stationary"],
        "require_all_path_models": False,
        "event_success": ev_success,
        "mode": mode,
        "evidence_kind": ev_kind,
        "plan_mode": "replay",
    })

    cov = scenarios.get("coverage") or {}
    return {
        "model": model_id,
        "source": source_id,
        "status": "ok" if scenarios.get("status") != "unavailable" else "forecast_unavailable",
        "reason": None if scenarios.get("status") != "unavailable" else "scenario_unavailable",
        "snapshot_role_used": role_used,
        "run_utc": run_utcs[-1] if run_utcs else None,
        "valid_hours_count": len(valid_times_avail),
        "action": decision.get("action"),
        "decision_status": decision.get("status"),
        "winner_site_id": decision.get("winner_site_id"),
        "margin_range": decision.get("margin_range"),
        "pivotal_kind": (decision.get("pivotal_uncertainty") or {}).get("kind"),
        "reconciled_frames_count": cov.get("reconciled_frames_count", 0),
        "paired_missing_members": cov.get("paired_missing_members", 0),
        "weather_evidence_kind": ev_kind,
        "conditional_on_site_access": True,
        "weather_only_open_sky_assumption": True,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "sites": {
            pair.home_site_id: _extract_site_forecast_metrics(ev_success, pair.home_site_id, mode),
            pair.inland_site_id: _extract_site_forecast_metrics(ev_success, pair.inland_site_id, mode),
        },
    }


def _evaluate_deterministic_night(
    *,
    definition: SourceDefinition,
    archive: NLArchive,
    pair: CoastalInlandPair,
    night_date: date,
    valid_start_utc: str,
    valid_end_utc: str,
    cutoff_utc: str,
    clear_min_fraction: Fraction,
    overcast_max_fraction: Fraction,
    switch_hurdle: Fraction,
) -> dict[str, Any]:
    model_id = definition.backtest.model_id
    source_id = definition.archive_sources[0]
    reason_key = definition.backfill_id or definition.id
    role_filter, role_used, rows = _select_causal_role(
        archive, source_id, definition.primary_field, valid_start_utc, valid_end_utc, cutoff_utc
    )
    if not rows:
        return _unavailable(
            definition,
            definition.earliest_gap if _before_archive(definition, night_date)
            else f"{reason_key}_slice_missing",
        )

    site_metrics: dict[str, dict[str, Any]] = {}
    run_utcs: set[str] = set()
    ev_kind = _infer_evidence_kind(rows)

    for sid in (pair.home_site_id, pair.inland_site_id):
        lat, lon = _anchor_coords(sid)
        try:
            pts = definition.backtest.points(
                archive,
                lat=lat,
                lon=lon,
                valid_start_utc=valid_start_utc,
                valid_end_utc=valid_end_utc,
                decision_cutoff_utc=cutoff_utc,
                snapshot_role=role_filter,
                mode="historical_replay",
                now_utc=cutoff_utc,
            )
        except ImportError as exc:
            return _unavailable(definition, f"missing_package:{exc.name}")
        finite_clear: list[float] = []
        for pt in pts:
            val = pt.get("value")
            if val is not None and math.isfinite(float(val)):
                finite_clear.append(max(0.0, min(1.0, 1.0 - float(val) / 100.0)))
                if pt.get("run_utc"):
                    run_utcs.add(str(pt["run_utc"]))
        if not finite_clear:
            site_metrics[sid] = {
                "valid_count": 0,
                "mean_clear_fraction": None,
                "p_clear_resolved": None,
                "p_clear_lower": 0.0,
                "p_clear_midpoint": 0.5,
                "p_clear_upper": 1.0,
                "classification": "unknown",
            }
            continue
        mean_cf = sum(finite_clear) / len(finite_clear)
        if mean_cf >= float(clear_min_fraction):
            cls_name = "clear"
            p_res: float | None = 1.0
        elif mean_cf <= float(overcast_max_fraction):
            cls_name = "overcast"
            p_res = 0.0
        else:
            cls_name = "intermediate"
            p_res = 0.0
        site_metrics[sid] = {
            "valid_count": len(finite_clear),
            "mean_clear_fraction": mean_cf,
            "p_clear_resolved": p_res,
            "p_clear_lower": 1.0 if cls_name == "clear" else 0.0,
            "p_clear_midpoint": mean_cf,
            "p_clear_upper": 1.0 if cls_name != "overcast" else 0.0,
            "classification": cls_name,
        }

    hm = site_metrics[pair.home_site_id]
    inm = site_metrics[pair.inland_site_id]
    if hm["valid_count"] == 0 or inm["valid_count"] == 0:
        reason = (
            definition.earliest_gap if _before_archive(definition, night_date)
            else f"{reason_key}_cloud_all_missing"
        )
        return {
            "model": model_id,
            "source": source_id,
            "status": "forecast_unavailable",
            "reason": reason,
            "snapshot_role_used": role_used,
            "action": None,
            "decision_status": "unavailable",
            "run_utc": max(run_utcs) if run_utcs else None,
            "sites": site_metrics,
        }

    # Deterministic utility margin using identical drive price & switch hurdle.
    drive_hours = (pair.outbound_seconds + pair.return_seconds) / 3600.0
    drive_cost = float(DEFAULT_PRICES["drive"]) * drive_hours
    if hm["classification"] == "intermediate" or inm["classification"] == "intermediate":
        action = "abstain"
        decision_status = "abstain"
        winner_site = None
        margin_val = None
    else:
        q_home = 1.0 if hm["classification"] == "clear" else 0.0
        q_inland = 1.0 if inm["classification"] == "clear" else 0.0
        margin_val = (q_inland - q_home) - drive_cost
        if margin_val >= float(switch_hurdle):
            action = "drive"
            decision_status = "decided"
            winner_site = pair.inland_site_id
        else:
            action = "stay"
            decision_status = "decided"
            winner_site = pair.home_site_id

    return {
        "model": model_id,
        "source": source_id,
        "status": "ok",
        "reason": None,
        "snapshot_role_used": role_used,
        "run_utc": max(run_utcs) if run_utcs else None,
        "action": action,
        "decision_status": decision_status,
        "winner_site_id": winner_site,
        "margin_range": [margin_val, margin_val] if margin_val is not None else None,
        "weather_evidence_kind": ev_kind,
        "conditional_on_site_access": True,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "sites": site_metrics,
    }


# ---------------------------------------------------------------------------
# Skill, reliability, Brier, and payoff aggregations
# ---------------------------------------------------------------------------

def _classify_payoff(
    action: str | None,
    home_truth_status: str,
    inland_truth_status: str,
    forecast_status: str,
) -> str:
    if forecast_status != "ok" or action is None:
        return "forecast_unavailable"
    if home_truth_status == "truth_unavailable" or inland_truth_status == "truth_unavailable":
        return "truth_unavailable"
    home_clear = home_truth_status == "clear"
    inland_clear = inland_truth_status == "clear"
    inland_only_win = inland_clear and not home_clear

    if action == "drive":
        if inland_only_win:
            return "true_drive_win"
        if inland_clear and home_clear:
            return "unnecessary_drive"
        return "false_drive"
    if action == "stay":
        if inland_only_win:
            return "missed_inland_clear"
        return "good_stay_home"
    # action == "abstain"
    if inland_only_win:
        return "missed_inland_clear"
    return "abstain_non_win"


def _compute_reliability_and_brier(samples: Sequence[tuple[float, int]]) -> dict[str, Any]:
    """Compute exact Brier score, BSS vs base rate, and 10-bin reliability table."""
    n = len(samples)
    if n == 0:
        return {
            "n_samples": 0,
            "base_rate": None,
            "brier_score": None,
            "brier_ref_climatology": None,
            "brier_skill_score": None,
            "reliability_bins": [],
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "metric_note": EMPIRICAL_DISCLAIMER,
        }

    brier = sum((p - float(y)) ** 2 for p, y in samples) / n
    base_rate = sum(y for _, y in samples) / n
    brier_ref = base_rate * (1.0 - base_rate)
    bss = (1.0 - brier / brier_ref) if brier_ref > 0.0 else None

    bins_out: list[dict[str, Any]] = []
    for i in range(10):
        lo = i / 10.0
        hi = (i + 1) / 10.0
        if i < 9:
            bucket = [(p, y) for p, y in samples if lo <= p < hi]
            label = f"[{lo:.1f}..{hi:.1f})"
        else:
            bucket = [(p, y) for p, y in samples if lo <= p <= hi]
            label = f"[{lo:.1f}..{hi:.1f}]"
        if not bucket:
            continue
        mean_p = sum(p for p, _ in bucket) / len(bucket)
        obs_f = sum(y for _, y in bucket) / len(bucket)
        bins_out.append({
            "bin": label,
            "count": len(bucket),
            "mean_forecast": round(mean_p, 6),
            "observed_freq": round(obs_f, 6),
            "calibration_gap": round(mean_p - obs_f, 6),
        })

    return {
        "n_samples": n,
        "base_rate": round(base_rate, 6),
        "brier_score": round(brier, 6),
        "brier_ref_climatology": round(brier_ref, 6),
        "brier_skill_score": round(bss, 6) if bss is not None else None,
        "reliability_bins": bins_out,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "metric_note": EMPIRICAL_DISCLAIMER,
    }


def _summarize_payoff(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    abstain_count = 0
    abstain_with_truth_count = 0
    for r in rows:
        counts[str(r["payoff"])] += 1
        if r.get("action") == "abstain" and r.get("forecast_status") == "ok":
            abstain_count += 1
            if r["payoff"] != "truth_unavailable":
                abstain_with_truth_count += 1

    truth_avail_n = (
        counts["true_drive_win"]
        + counts["unnecessary_drive"]
        + counts["false_drive"]
        + counts["good_stay_home"]
        + counts["missed_inland_clear"]
        + counts["abstain_non_win"]
    )

    def _frac(val: int) -> float | None:
        return round(val / truth_avail_n, 6) if truth_avail_n > 0 else None

    drive_attempts = counts["true_drive_win"] + counts["unnecessary_drive"] + counts["false_drive"]
    return {
        "total_pair_nights": len(rows),
        "evaluated_with_truth_count": truth_avail_n,
        "true_drive_win": counts["true_drive_win"],
        "true_drive_win_fraction": _frac(counts["true_drive_win"]),
        "unnecessary_drive": counts["unnecessary_drive"],
        "unnecessary_drive_fraction": _frac(counts["unnecessary_drive"]),
        "false_drive": counts["false_drive"],
        "false_drive_fraction": _frac(counts["false_drive"]),
        "good_stay_home": counts["good_stay_home"],
        "good_stay_home_fraction": _frac(counts["good_stay_home"]),
        "missed_inland_clear": counts["missed_inland_clear"],
        "missed_inland_clear_fraction": _frac(counts["missed_inland_clear"]),
        "abstain_count": abstain_count,
        "abstain_with_truth_count": abstain_with_truth_count,
        "abstain_fraction": _frac(abstain_with_truth_count),
        "truth_unavailable_count": counts["truth_unavailable"],
        "forecast_unavailable_count": counts["forecast_unavailable"],
        "drive_attempts_with_truth": drive_attempts,
        "drive_precision": round(counts["true_drive_win"] / drive_attempts, 6) if drive_attempts > 0 else None,
        "empirical_metric_disclaimer": EMPIRICAL_DISCLAIMER,
    }


def _summarize_model_records(
    records: Sequence[Mapping[str, Any]],
    *,
    definition: SourceDefinition,
    pairs: Sequence[CoastalInlandPair],
    lead_days: Sequence[int],
) -> dict[str, Any]:
    # Day 1 records drive overall, seasonal, and payoff summaries.
    d1_rows = [r for r in records if r["lead_day"] == 1]

    def _collect_samples(subset: Sequence[Mapping[str, Any]]) -> tuple[list[tuple[float, int]], list[tuple[float, int]], int]:
        resolved: list[tuple[float, int]] = []
        midpoint_all: list[tuple[float, int]] = []
        excluded_unk = 0
        for r in subset:
            if r["forecast_status"] != "ok":
                continue
            for sr in r["site_scores"]:
                y = sr.get("truth_binary")
                if y is None:
                    continue
                p_res = sr.get("p_clear_resolved")
                p_mid = sr.get("p_clear_midpoint")
                if p_res is not None:
                    resolved.append((float(p_res), int(y)))
                else:
                    excluded_unk += 1
                if p_mid is not None:
                    midpoint_all.append((float(p_mid), int(y)))
        return resolved, midpoint_all, excluded_unk

    res_all, mid_all, unk_excl = _collect_samples(d1_rows)
    overall_skill = _compute_reliability_and_brier(res_all)
    overall_skill["brier_score_midpoint_including_unknown"] = (
        round(sum((p - float(y)) ** 2 for p, y in mid_all) / len(mid_all), 6) if mid_all else None
    )
    overall_skill["n_excluded_unknown_forecast"] = unk_excl

    by_season: dict[str, Any] = {}
    for season_key in SEASONS:
        sub = [r for r in d1_rows if r["season"] == season_key]
        s_res, s_mid, s_unk = _collect_samples(sub)
        entry = _compute_reliability_and_brier(s_res)
        entry["season_label"] = SEASON_LABELS[season_key]
        entry["n_pair_nights"] = len(sub)
        entry["n_excluded_unknown_forecast"] = s_unk
        entry["brier_score_midpoint_including_unknown"] = (
            round(sum((p - float(y)) ** 2 for p, y in s_mid) / len(s_mid), 6) if s_mid else None
        )
        by_season[season_key] = entry

    by_lead_bucket: dict[str, Any] = {}
    for ld in sorted(set(lead_days)):
        b_label = lead_bucket_label(ld)
        sub = [r for r in records if r["lead_day"] == ld]
        l_res, l_mid, l_unk = _collect_samples(sub)
        entry = _compute_reliability_and_brier(l_res)
        entry["lead_day"] = ld
        entry["n_pair_nights"] = len(sub)
        entry["n_forecast_available"] = sum(1 for r in sub if r["forecast_status"] == "ok")
        entry["status"] = "ok" if entry["n_forecast_available"] > 0 else "no_data"
        entry["n_excluded_unknown_forecast"] = l_unk
        entry["brier_score_midpoint_including_unknown"] = (
            round(sum((p - float(y)) ** 2 for p, y in l_mid) / len(l_mid), 6) if l_mid else None
        )
        by_lead_bucket[b_label] = entry

    per_pair_payoff = {
        p.pair_id: _summarize_payoff([r for r in d1_rows if r["pair_id"] == p.pair_id])
        for p in pairs
    }

    continuous_metrics: dict[str, Any] | None = None
    if definition.kind == "deterministic":
        diffs: list[float] = []
        abs_diffs: list[float] = []
        for r in d1_rows:
            if r["forecast_status"] != "ok":
                continue
            for sr in r["site_scores"]:
                fc = sr.get("mean_clear_fraction")
                obs = sr.get("truth_clear_fraction")
                if fc is not None and obs is not None:
                    d = float(fc) - float(obs)
                    diffs.append(d)
                    abs_diffs.append(abs(d))
        continuous_metrics = {
            "n_samples": len(diffs),
            "clear_fraction_mae": round(sum(abs_diffs) / len(abs_diffs), 6) if abs_diffs else None,
            "clear_fraction_bias": round(sum(diffs) / len(diffs), 6) if diffs else None,
        }

    return {
        "model": definition.backtest.model_id,
        "label": definition.backtest.label,
        "source_id": definition.archive_sources[0],
        "kind": definition.kind,
        "member_count": definition.member_count,
        "min_lead_day": definition.backtest.min_lead_day,
        "max_lead_day": definition.backtest.max_lead_day,
        "sample_counts": {
            "forecast_records": len(records),
            "forecast_available_records": sum(1 for r in records if r["forecast_status"] == "ok"),
            "day1_pair_nights": len(d1_rows),
            "day1_forecast_available": sum(1 for r in d1_rows if r["forecast_status"] == "ok"),
            "day1_scored_samples": overall_skill["n_samples"],
        },
        "overall": overall_skill,
        "by_season": by_season,
        "by_lead_bucket": by_lead_bucket,
        "payoff_matrix": _summarize_payoff(d1_rows),
        "payoff_by_pair": per_pair_payoff,
        "continuous_metrics": continuous_metrics,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


# ---------------------------------------------------------------------------
# Public backtest entry points
# ---------------------------------------------------------------------------

def run_backtest_with_archive(
    archive: NLArchive,
    *,
    start_date: str | date,
    end_date: str | date,
    pairs: Sequence[str | CoastalInlandPair] = DEFAULT_PAIRS,
    mode: str = DEFAULT_MODE,
    night_start_hour_utc: int = DEFAULT_NIGHT_START_HOUR_UTC,
    night_end_hour_utc: int = DEFAULT_NIGHT_END_HOUR_UTC,
    lead_days: Sequence[int] = DEFAULT_LEAD_DAYS,
    cloud_reconciliation: str = DEFAULT_CLOUD_RECONCILIATION,
    max_union_residual: Fraction | int | float | str = DEFAULT_MAX_UNION_RESIDUAL,
    clear_min_fraction: Fraction | int | float | str = DEFAULT_CLEAR_MIN_FRACTION,
    overcast_max_fraction: Fraction | int | float | str = DEFAULT_OVERCAST_MAX_FRACTION,
    switch_hurdle: Fraction | int | float | str = DEFAULT_SWITCH_HURDLE,
    include_nights: bool = False,
    forbidden_paths: Sequence[str] = (),
    registry: SourceRegistry = DEFAULT_REGISTRY,
) -> dict[str, Any]:
    """Execute a strict causal read-only backtest over an opened ``NLArchive``."""
    start_d = _parse_iso_date(start_date, "start_date")
    end_d = _parse_iso_date(end_date, "end_date")
    if end_d < start_d:
        raise BacktestError("invalid_window", "end_date must be >= start_date.")
    if mode not in OBSERVING_MODES:
        raise BacktestError("invalid_mode", f"mode must be one of {OBSERVING_MODES}.")
    norm_pairs = tuple(parse_pair_spec(p) for p in pairs)
    if not norm_pairs:
        raise BacktestError("invalid_pairs", "At least one coastal-vs-inland pair is required.")
    norm_leads = tuple(sorted({int(ld) for ld in lead_days}))
    if not norm_leads or any(ld < 1 for ld in norm_leads):
        raise BacktestError("invalid_lead_days", "lead_days must contain positive integers.")
    if 1 not in norm_leads:
        norm_leads = (1,) + norm_leads

    max_res_f = _to_fraction(max_union_residual, "max_union_residual")
    clear_min_f = _to_fraction(clear_min_fraction, "clear_min_fraction")
    overcast_max_f = _to_fraction(overcast_max_fraction, "overcast_max_fraction")
    hurdle_f = _to_fraction(switch_hurdle, "switch_hurdle")

    if not (Fraction(0) <= overcast_max_f < clear_min_f <= Fraction(1)):
        raise BacktestError(
            "invalid_thresholds",
            "Must satisfy 0 <= overcast_max_fraction < clear_min_fraction <= 1.",
        )

    dates: list[date] = []
    cur = start_d
    while cur <= end_d:
        dates.append(cur)
        cur += _DAY

    sources = registry.backtest_sources()
    model_records: dict[str, list[dict[str, Any]]] = {d.backtest.model_id: [] for d in sources}
    night_details: list[dict[str, Any]] = []
    truth_unavailable_site_nights = 0
    total_site_nights = 0

    for d in dates:
        season = season_for_date(d)
        v_start_dt, v_end_dt, sess_end_dt = _night_window_utc(
            d,
            night_start_hour_utc=night_start_hour_utc,
            night_end_hour_utc=night_end_hour_utc,
        )
        v_start_utc = _format_utc(v_start_dt)
        v_end_utc = _format_utc(v_end_dt)
        sess_end_utc = _format_utc(sess_end_dt)
        day1_cutoff_utc = _cutoff_utc_for_lead(d, 1)

        # Load independent post-hoc ground truth once per unique anchor/station per night.
        truth_by_site: dict[str, dict[str, Any]] = {}
        station_by_id: dict[str, dict[str, Any]] = {}
        for pair in norm_pairs:
            for sid in (pair.home_site_id, pair.inland_site_id):
                if sid not in truth_by_site:
                    truth_by_site[sid] = _classify_goes_site_truth(
                        archive,
                        sid,
                        v_start_utc,
                        v_end_utc,
                        clear_min_fraction=clear_min_f,
                        overcast_max_fraction=overcast_max_f,
                    )
                    total_site_nights += 1
                    if truth_by_site[sid]["status"] == "truth_unavailable":
                        truth_unavailable_site_nights += 1
            for st_id in (pair.home_station_id, pair.inland_station_id):
                if st_id not in station_by_id:
                    station_by_id[st_id] = _load_station_site_truth(archive, st_id, v_start_utc, v_end_utc)

        night_entry: dict[str, Any] = {
            "night_date": d.isoformat(),
            "season": season,
            "decision_cutoff_utc": day1_cutoff_utc,
            "decision_cutoff_local": to_st_johns_display(day1_cutoff_utc),
            "window_start_utc": v_start_utc,
            "window_end_utc": sess_end_utc,
            "window_start_local": to_st_johns_display(v_start_utc),
            "window_end_local": to_st_johns_display(sess_end_utc),
            "truth": {sid: truth_by_site[sid] for sid in sorted(truth_by_site)},
            "station_truth": {stid: station_by_id[stid] for stid in sorted(station_by_id)},
            "pairs": {},
        }

        for pair in norm_pairs:
            ht = truth_by_site[pair.home_site_id]
            it = truth_by_site[pair.inland_site_id]
            pair_night_models: dict[str, Any] = {}

            for ld in norm_leads:
                cutoff_utc = _cutoff_utc_for_lead(d, ld)

                evals_for_lead: list[dict[str, Any]] = []
                for definition in sources:
                    if not definition.backtest.covers(ld):
                        continue
                    common: dict[str, Any] = dict(
                        definition=definition,
                        archive=archive,
                        pair=pair,
                        night_date=d,
                        valid_start_utc=v_start_utc,
                        valid_end_utc=v_end_utc,
                        cutoff_utc=cutoff_utc,
                        clear_min_fraction=clear_min_f,
                        overcast_max_fraction=overcast_max_f,
                        switch_hurdle=hurdle_f,
                    )
                    if definition.kind == "ensemble":
                        evals_for_lead.append(_evaluate_v4_ensemble_night(
                            **common,
                            lead_day=ld,
                            session_end_utc=sess_end_utc,
                            mode=mode,
                            cloud_reconciliation=cloud_reconciliation,
                            max_union_residual=max_res_f,
                        ))
                    else:
                        evals_for_lead.append(_evaluate_deterministic_night(**common))

                for ev in evals_for_lead:
                    m_id = ev["model"]
                    payoff = _classify_payoff(
                        ev.get("action"),
                        ht["status"],
                        it["status"],
                        ev["status"],
                    )
                    site_scores: list[dict[str, Any]] = []
                    for sid, tr in ((pair.home_site_id, ht), (pair.inland_site_id, it)):
                        sm = (ev.get("sites") or {}).get(sid) or {}
                        y_bin: int | None = None
                        if tr["status"] == "clear":
                            y_bin = 1
                        elif tr["status"] == "cloudy":
                            y_bin = 0
                        site_scores.append({
                            "site_id": sid,
                            "truth_status": tr["status"],
                            "truth_binary": y_bin,
                            "truth_clear_fraction": tr.get("clear_fraction"),
                            "p_clear_resolved": sm.get("p_clear_resolved"),
                            "p_clear_midpoint": sm.get("p_clear_midpoint"),
                            "mean_clear_fraction": sm.get("mean_clear_fraction"),
                        })
                    model_records[m_id].append({
                        "night_date": d.isoformat(),
                        "season": season,
                        "pair_id": pair.pair_id,
                        "lead_day": ld,
                        "decision_cutoff_utc": cutoff_utc,
                        "forecast_status": ev["status"],
                        "forecast_reason": ev.get("reason"),
                        "snapshot_role_used": ev.get("snapshot_role_used"),
                        "run_utc": ev.get("run_utc"),
                        "action": ev.get("action"),
                        "payoff": payoff,
                        "site_scores": site_scores,
                    })
                    if ld == 1:
                        pair_night_models[m_id] = {**ev, "payoff": payoff}

            night_entry["pairs"][pair.pair_id] = pair_night_models

        if include_nights:
            night_details.append(night_entry)

    models_summary = {
        definition.backtest.model_id: _summarize_model_records(
            model_records[definition.backtest.model_id],
            definition=definition,
            pairs=norm_pairs,
            lead_days=norm_leads,
        )
        for definition in sources
    }

    summary: dict[str, Any] = {
        "schema_version": BACKTEST_SCHEMA_VERSION,
        "display_timezone": DISPLAY_TIMEZONE,
        "start_date": start_d.isoformat(),
        "end_date": end_d.isoformat(),
        "night_count": len(dates),
        "night_window_utc_hours": [night_start_hour_utc, night_end_hour_utc],
        "lead_days_evaluated": list(norm_leads),
        "mode": mode,
        "pairs": [p.to_summary() for p in norm_pairs],
        "parameters": {
            "cloud_reconciliation": cloud_reconciliation,
            "max_union_residual": float(max_res_f),
            "max_union_residual_exact": f"{max_res_f.numerator}/{max_res_f.denominator}",
            "clear_min_fraction": float(clear_min_f),
            "clear_min_fraction_exact": f"{clear_min_f.numerator}/{clear_min_f.denominator}",
            "overcast_max_fraction": float(overcast_max_f),
            "overcast_max_fraction_exact": f"{overcast_max_f.numerator}/{overcast_max_f.denominator}",
            "switch_hurdle": float(hurdle_f),
            "switch_hurdle_exact": f"{hurdle_f.numerator}/{hurdle_f.denominator}",
            "prices": dict(DEFAULT_PRICES),
        },
        "truth_coverage": {
            "primary_source": "goes19-acmf",
            "supplemental_source": "eccc/ghcnh-station",
            "total_site_nights": total_site_nights,
            "truth_unavailable_site_nights": truth_unavailable_site_nights,
            "truth_available_site_nights": total_site_nights - truth_unavailable_site_nights,
            "missing_truth_coerced": False,
        },
        "models": models_summary,
        "model_order": list(models_summary),
        "skipped_sources": [
            {"source_id": d.id, "label": d.label, "reason": NO_BACKTEST_REASON}
            for d in registry
            if d.kind in FORECAST_KINDS and d.backtest is None
        ],
        "causal_cutoff_rule": "D T18:00:00Z (14:30 NST / 15:30 NDT); departure_18z preferred; received_utc & release_utc <= cutoff",
        "conditional_on_site_access": True,
        "weather_only_open_sky_assumption": True,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "empirical_hit_rate_disclaimer": EMPIRICAL_DISCLAIMER,
    }
    if include_nights:
        summary["nights"] = night_details

    _assert_privacy_safe(summary, forbidden_paths=forbidden_paths)
    return summary


def run_backtest(
    *,
    archive_dir: str | Path | None = None,
    start_date: str | date,
    end_date: str | date,
    pairs: Sequence[str | CoastalInlandPair] = DEFAULT_PAIRS,
    mode: str = DEFAULT_MODE,
    night_start_hour_utc: int = DEFAULT_NIGHT_START_HOUR_UTC,
    night_end_hour_utc: int = DEFAULT_NIGHT_END_HOUR_UTC,
    lead_days: Sequence[int] = DEFAULT_LEAD_DAYS,
    cloud_reconciliation: str = DEFAULT_CLOUD_RECONCILIATION,
    max_union_residual: Fraction | int | float | str = DEFAULT_MAX_UNION_RESIDUAL,
    clear_min_fraction: Fraction | int | float | str = DEFAULT_CLEAR_MIN_FRACTION,
    overcast_max_fraction: Fraction | int | float | str = DEFAULT_OVERCAST_MAX_FRACTION,
    switch_hurdle: Fraction | int | float | str = DEFAULT_SWITCH_HURDLE,
    include_nights: bool = False,
    registry: SourceRegistry = DEFAULT_REGISTRY,
) -> dict[str, Any]:
    """Open ``NLArchive`` strictly read-only and run the causal backtest."""
    resolved = resolve_archive_dir(archive_dir)
    forbidden = (str(resolved), str(Path.home()))
    with NLArchive(resolved, read_only=True) as archive:
        return run_backtest_with_archive(
            archive,
            start_date=start_date,
            end_date=end_date,
            pairs=pairs,
            mode=mode,
            night_start_hour_utc=night_start_hour_utc,
            night_end_hour_utc=night_end_hour_utc,
            lead_days=lead_days,
            cloud_reconciliation=cloud_reconciliation,
            max_union_residual=max_union_residual,
            clear_min_fraction=clear_min_fraction,
            overcast_max_fraction=overcast_max_fraction,
            switch_hurdle=switch_hurdle,
            include_nights=include_nights,
            forbidden_paths=forbidden,
            registry=registry,
        )


def run_threshold_sensitivity(
    archive: NLArchive,
    *,
    start_date: str | date,
    end_date: str | date,
    pairs: Sequence[str | CoastalInlandPair] = DEFAULT_PAIRS,
    mode: str = DEFAULT_MODE,
    night_start_hour_utc: int = DEFAULT_NIGHT_START_HOUR_UTC,
    night_end_hour_utc: int = DEFAULT_NIGHT_END_HOUR_UTC,
    lead_days: Sequence[int] = (1,),
    cloud_reconciliation: str = DEFAULT_CLOUD_RECONCILIATION,
    residual_values: Sequence[str] = SWEEP_MAX_UNION_RESIDUAL,
    weather_threshold_pairs: Sequence[tuple[str, str]] = SWEEP_WEATHER_THRESHOLDS,
    switch_hurdle_values: Sequence[str] = SWEEP_SWITCH_HURDLE,
    forbidden_paths: Sequence[str] = (),
    registry: SourceRegistry = DEFAULT_REGISTRY,
) -> dict[str, Any]:
    """Sweep ``#886`` residual, ``#894`` cloud thresholds, and ``switch_hurdle``.

    Evaluates a one-at-a-time comparative grid around baseline
    ``(max_union_residual=0.10, clear_min=0.75, overcast_max=0.05, switch_hurdle=0.15)``
    plus concise per-model metric rows for exact side-by-side comparison.
    """
    base_res = "0.10"
    base_clear = "0.75"
    base_overcast = "0.05"
    base_hurdle = "0.15"

    configs: list[tuple[str, str, str, str, str]] = []
    for rv in residual_values:
        configs.append(("max_union_residual", rv, base_clear, base_overcast, base_hurdle))
    for cm, om in weather_threshold_pairs:
        configs.append(("weather_thresholds", base_res, cm, om, base_hurdle))
    for sh in switch_hurdle_values:
        configs.append(("switch_hurdle", base_res, base_clear, base_overcast, sh))

    cache: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    sweeps: dict[str, list[dict[str, Any]]] = {
        "max_union_residual": [],
        "weather_thresholds": [],
        "switch_hurdle": [],
    }

    for axis_name, rv, cm, om, sh in configs:
        key = (rv, cm, om, sh)
        if key not in cache:
            cache[key] = run_backtest_with_archive(
                archive,
                start_date=start_date,
                end_date=end_date,
                pairs=pairs,
                mode=mode,
                night_start_hour_utc=night_start_hour_utc,
                night_end_hour_utc=night_end_hour_utc,
                lead_days=lead_days,
                cloud_reconciliation=cloud_reconciliation,
                max_union_residual=rv,
                clear_min_fraction=cm,
                overcast_max_fraction=om,
                switch_hurdle=sh,
                include_nights=False,
                forbidden_paths=forbidden_paths,
                registry=registry,
            )
        bt = cache[key]
        compact_models: dict[str, Any] = {}
        for m_id in bt["model_order"]:
            m_data = bt["models"][m_id]
            pm = m_data["payoff_matrix"]
            ov = m_data["overall"]
            compact_models[m_id] = {
                "n_samples": ov["n_samples"],
                "brier_score": ov["brier_score"],
                "brier_skill_score": ov["brier_skill_score"],
                "true_drive_win": pm["true_drive_win"],
                "unnecessary_drive": pm["unnecessary_drive"],
                "false_drive": pm["false_drive"],
                "good_stay_home": pm["good_stay_home"],
                "missed_inland_clear": pm["missed_inland_clear"],
                "abstain_count": pm["abstain_count"],
                "truth_unavailable_count": pm["truth_unavailable_count"],
                "drive_precision": pm["drive_precision"],
            }
        sweeps[axis_name].append({
            "axis": axis_name,
            "max_union_residual": float(Fraction(rv)),
            "clear_min_fraction": float(Fraction(cm)),
            "overcast_max_fraction": float(Fraction(om)),
            "switch_hurdle": float(Fraction(sh)),
            "is_baseline": (rv == base_res and cm == base_clear and om == base_overcast and sh == base_hurdle),
            "models": compact_models,
        })

    out = {
        "schema_version": BACKTEST_SCHEMA_VERSION,
        "sweep_kind": "one_at_a_time",
        "baseline": {
            "max_union_residual": float(Fraction(base_res)),
            "clear_min_fraction": float(Fraction(base_clear)),
            "overcast_max_fraction": float(Fraction(base_overcast)),
            "switch_hurdle": float(Fraction(base_hurdle)),
        },
        "sweeps": sweeps,
        "unique_runs_executed": len(cache),
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "empirical_hit_rate_disclaimer": EMPIRICAL_DISCLAIMER,
    }
    _assert_privacy_safe(out, forbidden_paths=forbidden_paths)
    return out


# ---------------------------------------------------------------------------
# Markdown reporting (ready for #911 report)
# ---------------------------------------------------------------------------

def _fmt_num(val: float | None, digits: int = 3) -> str:
    return "n/a" if val is None else f"{val:.{digits}f}"


# ---------------------------------------------------------------------------
# Research reconstruction (#947, ADR 0004): opt-in, never mixed with the above
# ---------------------------------------------------------------------------

RECONSTRUCTION_LABEL = "research reconstruction"
RECONSTRUCTION_SCHEMA_VERSION = "avalon-nl-backtest-reconstruction/v1"
# Hours of the UTC day after local night D, just either side of the 01..05 UTC window.
RECONSTRUCTION_VALID_HOURS_UTC: tuple[int, ...] = (0, 6)
RECONSTRUCTION_MAX_RUN_AGE = timedelta(hours=48)
RECONSTRUCTION_CLIMATOLOGY_NIGHTS = 30
RECONSTRUCTION_CLIMATOLOGY_MIN_SAMPLES = 10
RECONSTRUCTION_BLOCK_NIGHTS = 7
RECONSTRUCTION_RESAMPLES = 1000
RECONSTRUCTION_SEED = 947
NO_DELAY_REASON = "no_documented_availability_delay"
# A GOES scan stands for an hour if it starts within this range of it.
_TRUTH_SCAN_BEFORE = timedelta(minutes=10)
_TRUTH_SCAN_AFTER = timedelta(minutes=15)
_RELEASE_FALLBACKS = frozenset({
    "received_utc_fallback", "run_utc_fallback_omitted_by_provider", "unknown_conservative_received",
})
_GOES_SOURCE_ID = "goes19-abi"
_ROW_COLUMNS = tuple(c.strip() for c in _GRID_SELECT_COLS.split(",") if c.strip())


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(timezone.utc)


def _archive_rows(archive: NLArchive, source: str, field: str) -> list[tuple[Any, ...]]:
    """Every stored row of one source and field, read once. Read-only."""
    with archive._read_conn(source) as db:  # noqa: SLF001 - same package reader
        return db.execute(
            f"SELECT {_GRID_SELECT_COLS} FROM grid_slices WHERE source = ? AND field = ?",  # noqa: S608
            (source, field),
        ).fetchall()


def _revision_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    return (str(row["revision"]), _utc(row["release_utc"]), _utc(row["received_utc"]), int(row["slice_id"]))


class _SiteCells:
    """Load verified slices and keep only the values at the public anchors."""

    def __init__(self, archive: NLArchive, sites: Sequence[str]) -> None:
        self.archive = archive
        self.sites = tuple(sites)
        self._values: dict[tuple[str, int], dict[str, np.ndarray]] = {}
        self._cells: dict[tuple[Any, ...], dict[str, tuple[int, int]]] = {}
        self._geometry: dict[str, Mapping[str, Any]] = {}
        self._units: dict[tuple[str, int], str] = {}

    def _grid_meta(self, record: Any, meta: Mapping[str, Any]) -> Mapping[str, Any]:
        geom_id = record.extra_meta.get("grid_geometry_entity_id")
        if "lat_axis" in meta or "lat_grid" in meta or not isinstance(geom_id, str):
            return meta
        if geom_id not in self._geometry:
            # Large HRDPS grids keep their geometry in a JSON record. It is fixed
            # grid shape, not forecast content, so it has no availability test.
            from .nl_hrdps_ingest import HRDPS_GEOMETRY_RECORD_TYPE

            found = self.archive.get_latest_json(
                record.source, HRDPS_GEOMETRY_RECORD_TYPE, geom_id, record.run_utc, mode="any"
            )
            if found is None:
                matches = self.archive.query_json_as_of(
                    record.source, HRDPS_GEOMETRY_RECORD_TYPE, geom_id,
                    "1970-01-01T00:00:00Z", "2100-01-01T00:00:00Z",
                    decision_cutoff_utc="9999-12-31T00:00:00Z", mode="any",
                    include_data=True, latest_per_valid=False,
                )
                found = matches[-1] if matches else None
            if found is None or not isinstance(found.data, dict):
                raise BacktestError("missing_grid_geometry", f"Archived grid geometry '{geom_id}' is missing.")
            self._geometry[geom_id] = found.data
        return self._geometry[geom_id]

    def values(self, row: Mapping[str, Any]) -> tuple[dict[str, np.ndarray], str]:
        """``({site_id: scalar or member vector}, units)`` for one stored row."""
        key = (str(row["source"]) + "/" + str(row["field"]), int(row["slice_id"]))
        if key not in self._values:
            record, meta = self.archive._row_to_grid_record(  # noqa: SLF001 - verifies digest and blob
                tuple(row[c] for c in _ROW_COLUMNS),
                now_dt=datetime(1970, 1, 1, tzinfo=timezone.utc),
                include_array=True,
            )
            axis = meta.get("lat_axis") or ()
            cell_key = (
                record.source, record.grid_id, record.shape, record.extra_meta.get("grid_geometry_entity_id"),
                str(meta.get("bbox")), tuple(axis[:2]),
            )
            if cell_key not in self._cells:
                grid = dict(self._grid_meta(record, meta))
                self._cells[cell_key] = {s: _find_nearest_cell(grid, *_anchor_coords(s)) for s in self.sites}
            assert record.array is not None
            self._values[key] = {
                site: np.array(record.array[..., r, c], dtype=np.float64)
                for site, (r, c) in self._cells[cell_key].items()
            }
            self._units[key] = record.units
        return self._values[key], self._units[key]


class _AssumedForecasts:
    """One source's runs at the scored hours, under an assumed availability delay.

    Stored receipt times are left untouched and ignored here: a row counts as
    available ``delay`` after its run time, or at the provider's own release time
    if that was recorded and is later. Archive snapshot roles are ignored too, so
    an older pinned run cannot hide a newer eligible one.
    """

    def __init__(self, archive: NLArchive, definition: SourceDefinition, delay: timedelta) -> None:
        self.delay = delay
        self.steps: dict[datetime, dict[datetime, list[dict[str, Any]]]] = {}
        self.first_available: dict[datetime, datetime] = {}
        self.delayed_by_release = 0
        for raw in _archive_rows(archive, definition.archive_sources[0], definition.primary_field):
            row = dict(zip(_ROW_COLUMNS, raw, strict=True))
            run, valid = _utc(row["run_utc"]), _utc(row["valid_utc"])
            available = run + delay
            extra = row["extra_meta_json"]
            release_text = row["release_utc"]
            if release_text not in (row["run_utc"], row["received_utc"]) and not any(
                name in extra for name in _RELEASE_FALLBACKS
            ):
                release = _utc(release_text)
                if release > available:
                    available = release
                    self.delayed_by_release += 1
            row["assumed_available"] = available
            self.first_available[run] = min(available, self.first_available.get(run, available))
            by_valid = self.steps.setdefault(run, {})
            if valid.hour in RECONSTRUCTION_VALID_HOURS_UTC and valid.minute == 0 and valid.second == 0:
                by_valid.setdefault(valid, []).append(row)
        self.runs = sorted(self.steps, reverse=True)

    def select(
        self, cutoff: datetime, valid_times: Sequence[datetime]
    ) -> tuple[datetime | None, list[dict[str, Any]], str | None]:
        """Newest run available by ``cutoff`` that has every scored hour."""
        if not self.runs:
            return None, [], "source_not_archived"
        oldest = cutoff - RECONSTRUCTION_MAX_RUN_AGE
        eligible_run_seen = late_run_seen = False
        for run in self.runs:
            if run < oldest or run > valid_times[0]:
                continue
            if self.first_available[run] > cutoff:
                late_run_seen = True
                continue
            chosen = []
            for valid in valid_times:
                rows = [r for r in self.steps[run].get(valid, ()) if r["assumed_available"] <= cutoff]
                if rows:
                    chosen.append(max(rows, key=_revision_key))
            if len(chosen) == len(valid_times):
                return run, chosen, None
            if all(self.steps[run].get(valid) for valid in valid_times):
                late_run_seen = True  # holds the hours, published later than assumed
            else:
                eligible_run_seen = True
        if eligible_run_seen:
            return None, [], "missing_step"
        return None, [], "run_not_available_by_cutoff" if late_run_seen else "no_archived_run"


class _Outcomes:
    """GOES-19 ACM clear/cloudy at the anchors: outcome labels and baseline history.

    Labels are read with no receipt cutoff, as in the strict mode. ``label`` is
    ``None`` for a missing scan, a non-zero DQF or an unknown code.
    """

    def __init__(self, archive: NLArchive, cells: _SiteCells) -> None:
        self.cells = cells
        self.rows: dict[str, dict[datetime, list[dict[str, Any]]]] = {}
        for field in ("acm", "acm_dqf"):
            by_hour: dict[datetime, list[dict[str, Any]]] = {}
            for raw in _archive_rows(archive, _GOES_SOURCE_ID, field):
                row = dict(zip(_ROW_COLUMNS, raw, strict=True))
                if row["snapshot_role"] not in ("latest_valid", "both"):
                    continue
                valid = _utc(row["valid_utc"])
                hour = (valid + _TRUTH_SCAN_BEFORE).replace(minute=0, second=0, microsecond=0)
                if hour.hour in RECONSTRUCTION_VALID_HOURS_UTC and -_TRUTH_SCAN_BEFORE <= valid - hour <= _TRUTH_SCAN_AFTER:
                    by_hour.setdefault(hour, []).append(row)
            self.rows[field] = by_hour

    def label(self, site: str, hour: datetime) -> int | None:
        scans = self.rows["acm"].get(hour)
        if not scans:
            return None
        scan = min(scans, key=lambda r: (abs(_utc(r["valid_utc"]) - hour), -int(r["slice_id"])))
        flags = [r for r in self.rows["acm_dqf"].get(hour, ()) if r["valid_utc"] == scan["valid_utc"]]
        if not flags:
            return None
        dqf = self.cells.values(max(flags, key=_revision_key))[0][site]
        code = self.cells.values(scan)[0][site]
        if not (np.isfinite(dqf) and np.isfinite(code)) or int(dqf) != 0 or int(round(float(code))) not in (0, 1, 2, 3):
            return None
        return 1 if int(round(float(code))) <= 1 else 0

    def persistence(self, site: str, hour: datetime, lead_day: int) -> int | None:
        """The same hour on the last night that had finished at the cutoff."""
        return self.label(site, hour - lead_day * _DAY)

    def climatology(self, site: str, hour: datetime, lead_day: int) -> float | None:
        """Trailing clear frequency at the same hour over the nights before the cutoff."""
        seen = [
            y for k in range(lead_day, lead_day + RECONSTRUCTION_CLIMATOLOGY_NIGHTS)
            if (y := self.label(site, hour - k * _DAY)) is not None
        ]
        if len(seen) < RECONSTRUCTION_CLIMATOLOGY_MIN_SAMPLES:
            return None
        return sum(seen) / len(seen)


def _clear_probability(
    definition: SourceDefinition, values: np.ndarray, units: str, clear_min: float
) -> float | None:
    """Fraction of members (0 or 1 if deterministic) with clear sky fraction >= ``clear_min``."""
    if units == "%":
        cloud = values / 100.0
    elif units in ("1", "(0 - 1)"):
        cloud = values
    else:
        raise BacktestError("incompatible_unit", f"Unsupported cloud units {units!r} for {definition.id}.")
    if cloud.shape != (() if definition.member_count is None else (definition.member_count,)):
        return None
    if not np.all(np.isfinite(cloud)):
        return None
    return float(np.mean((1.0 - cloud) >= clear_min - 1e-6))


def _block_intervals(
    night_index: Sequence[int], night_count: int, columns: Mapping[str, Sequence[float]]
) -> dict[str, np.ndarray] | None:
    """Resampled means of each column, drawing whole blocks of consecutive nights."""
    block = RECONSTRUCTION_BLOCK_NIGHTS
    if len(set(night_index)) < 2 * block:
        return None
    rng = np.random.default_rng(RECONSTRUCTION_SEED)
    blocks = math.ceil(night_count / block)
    starts = rng.integers(0, night_count, size=(RECONSTRUCTION_RESAMPLES, blocks))
    picks = ((starts[:, :, None] + np.arange(block)) % night_count).reshape(RECONSTRUCTION_RESAMPLES, -1)
    picks = picks[:, :night_count]
    idx = np.asarray(night_index)
    counts = np.bincount(idx, minlength=night_count)[picks].sum(axis=1)
    keep = counts > 0
    return {
        name: np.bincount(idx, weights=np.asarray(col, dtype=np.float64), minlength=night_count)[picks]
        .sum(axis=1)[keep] / counts[keep]
        for name, col in columns.items()
    }


def _interval(samples: np.ndarray | None) -> list[float] | None:
    if samples is None or samples.size == 0:
        return None
    return [round(float(v), 6) for v in np.percentile(samples, (2.5, 97.5))]


def _mean(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 6) if values else None


def _score_block(keys: Sequence[tuple[int, str, int]], data: Mapping[tuple[int, str, int], tuple[Any, ...]],
                 night_count: int) -> dict[str, Any]:
    """Brier scores of the model and both baselines on exactly the given samples."""
    errors = {
        name: [(data[k][col] - data[k][1]) ** 2 for k in keys]
        for name, col in (("model", 0), ("persistence", 2), ("climatology", 3))
    }
    nights = [k[0] for k in keys]
    boot = _block_intervals(nights, night_count, errors)
    brier = {name: _mean(vals) for name, vals in errors.items()}
    skill = None
    if errors["climatology"] and sum(errors["climatology"]) > 0:
        skill = round(1.0 - sum(errors["model"]) / sum(errors["climatology"]), 6)
    skill_boot = diff_boot = None
    if boot is not None:
        ok = boot["climatology"] > 0
        skill_boot = 1.0 - boot["model"][ok] / boot["climatology"][ok]
        diff_boot = boot["model"] - boot["persistence"]
    return {
        "n_nights": len(set(nights)),
        "n_samples": len(keys),
        "observed_clear_frequency": _mean([float(data[k][1]) for k in keys]),
        "brier_model": brier["model"],
        "brier_model_ci95": _interval(boot["model"] if boot else None),
        "brier_persistence": brier["persistence"],
        "brier_climatology": brier["climatology"],
        "skill_vs_climatology": skill,
        "skill_vs_climatology_ci95": _interval(skill_boot),
        "brier_model_minus_persistence": (
            round(brier["model"] - brier["persistence"], 6) if keys else None
        ),
        "brier_model_minus_persistence_ci95": _interval(diff_boot),
    }


def _reconstruct(
    archive: NLArchive,
    sources: Sequence[SourceDefinition],
    delays: Mapping[str, int],
    outcomes: _Outcomes,
    cells: _SiteCells,
    dates: Sequence[date],
    sites: Sequence[str],
    lead_days: Sequence[int],
    clear_min: float,
) -> dict[str, dict[int, dict[str, Any]]]:
    """``{model: {lead: {samples, reasons, runs, ...}}}`` for one set of delays.

    A sample is ``(night index, site, hour) -> (p, y, persistence, climatology)``;
    a missing part stays ``None``.
    """
    out: dict[str, dict[int, dict[str, Any]]] = {}
    for definition in sources:
        model = definition.backtest.model_id
        forecasts = _AssumedForecasts(archive, definition, timedelta(hours=delays[model]))
        out[model] = {}
        for lead in lead_days:
            if not definition.backtest.covers(lead):
                continue
            samples: dict[tuple[int, str, int], tuple[Any, ...]] = {}
            reasons: Counter[str] = Counter()
            runs: dict[int, datetime] = {}
            ages: list[float] = []
            missing_truth = 0
            for index, night in enumerate(dates):
                cutoff = _utc(_cutoff_utc_for_lead(night, lead))
                following = night + _DAY
                hours = [
                    datetime(following.year, following.month, following.day, h, tzinfo=timezone.utc)
                    for h in RECONSTRUCTION_VALID_HOURS_UTC
                ]
                run, rows, reason = forecasts.select(cutoff, hours)
                if run is None:
                    if _before_archive(definition, night):
                        reason = definition.earliest_gap or reason
                    reasons[str(reason)] += 1
                    continue
                night_samples: dict[tuple[int, str, int], tuple[Any, ...]] = {}
                has_forecast = False
                for hour, row in zip(hours, rows, strict=True):
                    values, units = cells.values(row)
                    for site in sites:
                        p = _clear_probability(definition, values[site], units, clear_min)
                        if p is None:
                            continue
                        has_forecast = True
                        y = outcomes.label(site, hour)
                        if y is None:
                            missing_truth += 1
                            continue
                        night_samples[(index, site, hour.hour)] = (
                            p, y, outcomes.persistence(site, hour, lead), outcomes.climatology(site, hour, lead),
                        )
                if not night_samples:
                    reasons["truth_unavailable" if has_forecast else "cloud_values_missing"] += 1
                    continue
                samples.update(night_samples)
                runs[index] = run
                ages.append((cutoff - run).total_seconds() / 3600.0)
            out[model][lead] = {
                "samples": samples,
                "reasons": reasons,
                "runs": runs,
                "mean_run_age_hours": _mean(ages),
                "truth_missing_site_hours": missing_truth,
                "rows_delayed_by_provider_release": forecasts.delayed_by_release,
            }
    return out


def _matched(samples: Mapping[tuple[int, str, int], tuple[Any, ...]]) -> list[tuple[int, str, int]]:
    """Samples that also have both baselines."""
    return sorted(k for k, v in samples.items() if v[2] is not None and v[3] is not None)


def run_reconstruction_with_archive(
    archive: NLArchive,
    *,
    start_date: str | date,
    end_date: str | date,
    pairs: Sequence[str | CoastalInlandPair] = DEFAULT_PAIRS,
    lead_days: Sequence[int] = DEFAULT_LEAD_DAYS,
    clear_min_fraction: Fraction | int | float | str = DEFAULT_CLEAR_MIN_FRACTION,
    forbidden_paths: Sequence[str] = (),
    registry: SourceRegistry = DEFAULT_REGISTRY,
) -> dict[str, Any]:
    """Research reconstruction of cloud skill for backfilled runs (ADR 0004).

    Not a causal backtest: availability is assumed, never observed. The archive is
    only read, and no estimated time is written anywhere but in the returned dict.
    """
    start_d = _parse_iso_date(start_date, "start_date")
    end_d = _parse_iso_date(end_date, "end_date")
    if end_d < start_d:
        raise BacktestError("invalid_window", "end_date must be >= start_date.")
    norm_pairs = tuple(parse_pair_spec(p) for p in pairs)
    if not norm_pairs:
        raise BacktestError("invalid_pairs", "At least one coastal-vs-inland pair is required.")
    leads = tuple(sorted({int(ld) for ld in lead_days}))
    if not leads or any(ld < 1 for ld in leads):
        raise BacktestError("invalid_lead_days", "lead_days must contain positive integers.")
    clear_min = _to_fraction(clear_min_fraction, "clear_min_fraction")
    if not Fraction(0) < clear_min <= Fraction(1):
        raise BacktestError("invalid_thresholds", "Must satisfy 0 < clear_min_fraction <= 1.")

    dates = [start_d + timedelta(days=i) for i in range((end_d - start_d).days + 1)]
    sites = sorted({s for p in norm_pairs for s in (p.home_site_id, p.inland_site_id)})
    backtestable = registry.backtest_sources()
    sources = tuple(d for d in backtestable if d.backtest.availability is not None)
    skipped = [
        {"source_id": d.id, "label": d.label, "reason": NO_BACKTEST_REASON}
        for d in registry if d.kind in FORECAST_KINDS and d.backtest is None
    ] + [
        {"source_id": d.id, "label": d.label, "reason": NO_DELAY_REASON}
        for d in backtestable if d.backtest.availability is None
    ]

    cells = _SiteCells(archive, sites)
    outcomes = _Outcomes(archive, cells)
    args = (outcomes, cells, dates, sites, leads, float(clear_min))
    main_delays = {d.backtest.model_id: d.backtest.availability.delay_hours for d in sources}
    later_delays = {d.backtest.model_id: d.backtest.availability.later_delay_hours for d in sources}
    primary = _reconstruct(archive, sources, main_delays, *args)
    later = _reconstruct(archive, sources, later_delays, *args)

    models: dict[str, Any] = {}
    sensitivity: dict[str, Any] = {}
    for definition in sources:
        model = definition.backtest.model_id
        by_lead: dict[str, Any] = {}
        later_by_lead: dict[str, Any] = {}
        for lead, got in primary[model].items():
            samples = got["samples"]
            scored = len({k[0] for k in samples})
            entry = {
                "lead_day": lead,
                "nights_total": len(dates),
                "nights_scored": scored,
                "nights_missing": len(dates) - scored,
                "missing_night_reasons": dict(sorted(got["reasons"].items())),
                "n_samples_with_truth": len(samples),
                "truth_missing_site_hours": got["truth_missing_site_hours"],
                "brier_model_all_samples": _mean([(v[0] - v[1]) ** 2 for v in samples.values()]),
                "against_baselines": _score_block(_matched(samples), samples, len(dates)),
                "mean_run_age_hours_at_cutoff": got["mean_run_age_hours"],
                "rows_delayed_by_provider_release": got["rows_delayed_by_provider_release"],
            }
            entry["by_season"] = {}
            for season in SEASONS:
                keys = [k for k in samples if season_for_date(dates[k[0]]) == season]
                entry["by_season"][season] = {
                    "n_samples": len(keys),
                    "brier_model": _mean([(samples[k][0] - samples[k][1]) ** 2 for k in keys]),
                }
            by_lead[f"day_{lead}"] = entry

            alt = later[model][lead]
            later_by_lead[f"day_{lead}"] = {
                "nights_scored": len({k[0] for k in alt["samples"]}),
                "nights_with_a_different_run": sum(
                    1 for i in set(got["runs"]) | set(alt["runs"]) if got["runs"].get(i) != alt["runs"].get(i)
                ),
                "against_baselines": _score_block(_matched(alt["samples"]), alt["samples"], len(dates)),
            }
        delay = definition.backtest.availability
        models[model] = {
            "model": model,
            "result_kind": RECONSTRUCTION_LABEL,
            "label": definition.backtest.label,
            "source_id": definition.archive_sources[0],
            "member_count": definition.member_count,
            "attribution": definition.attribution,
            "licence": definition.licence,
            "assumed_delay_hours": delay.delay_hours,
            "by_lead": by_lead,
        }
        sensitivity[model] = {"assumed_delay_hours": delay.later_delay_hours, "by_lead": later_by_lead}

    shared: dict[str, Any] = {}
    for lead in leads:
        covering = [m for m in models if lead in primary[m]]
        compared = [m for m in covering if _matched(primary[m][lead]["samples"])]
        common = set.intersection(*(set(_matched(primary[m][lead]["samples"])) for m in compared)) if compared else set()
        keys = sorted(common)
        shared[f"day_{lead}"] = {
            "compared_models": compared,
            "excluded_models_with_no_scored_night": [m for m in covering if m not in compared],
            "n_nights": len({k[0] for k in keys}),
            "n_samples": len(keys),
            "models": {m: _score_block(keys, primary[m][lead]["samples"], len(dates)) for m in compared},
        }

    out: dict[str, Any] = {
        "schema_version": RECONSTRUCTION_SCHEMA_VERSION,
        "result_kind": RECONSTRUCTION_LABEL,
        "warning": (
            "Research reconstruction: run availability is ASSUMED from documented delays, not observed. "
            "Not a strictly causal replay, not comparable with strict results and not a trip-success probability."
        ),
        "start_date": start_d.isoformat(),
        "end_date": end_d.isoformat(),
        "night_count": len(dates),
        "display_timezone": DISPLAY_TIMEZONE,
        "cutoff_rule": "18:00 UTC on day D-(lead-1); a run counts only if initialisation + assumed delay <= cutoff",
        "scored_valid_hours_utc": list(RECONSTRUCTION_VALID_HOURS_UTC),
        "night_window_note": (
            "Scored at 00 and 06 UTC of the following day (20:30 and 02:30 NST; 21:30 and 03:30 NDT), one hour "
            "either side of the strict 01..05 UTC window. Forecast and truth use the same two hours. "
            "No value is interpolated."
        ),
        "scored_quantity": (
            "Fraction of members (0 or 1 if deterministic) with total-cloud clear fraction >= threshold at a site "
            "and hour, against GOES-19 ACM clear or probably clear (DQF 0) there and then. Brier score."
        ),
        "clear_min_fraction": float(clear_min),
        "sites": sites,
        "run_selection": (
            f"Newest eligible run with both hours, at most {int(RECONSTRUCTION_MAX_RUN_AGE.total_seconds() // 3600)} h "
            "old at the cutoff; archive snapshot roles ignored"
        ),
        "baselines": {
            "persistence": "Observed clear/cloudy at the same site and hour on the last night finished at the cutoff.",
            "climatology": (
                f"Trailing: observed clear frequency at the same site and hour over the "
                f"{RECONSTRUCTION_CLIMATOLOGY_NIGHTS} nights before the cutoff, at least "
                f"{RECONSTRUCTION_CLIMATOLOGY_MIN_SAMPLES} observed. Not leave-one-out."
            ),
            "truth_availability_assumption": (
                "GOES-19 labels are read with no receipt cutoff. Baselines use only scans at least 12 h older "
                "than the cutoff, assumed to have been obtainable by then."
            ),
        },
        "uncertainty": {
            "method": "moving-block bootstrap over nights, circular, 95 % percentile interval",
            "block_nights": RECONSTRUCTION_BLOCK_NIGHTS,
            "resamples": RECONSTRUCTION_RESAMPLES,
            "seed": RECONSTRUCTION_SEED,
            "minimum_scored_nights": 2 * RECONSTRUCTION_BLOCK_NIGHTS,
            "note": "No model is ranked. Overlapping or separate intervals are not a test of one model against another.",
        },
        "assumed_delays": [
            {
                "model": d.backtest.model_id,
                "source_id": d.archive_sources[0],
                "delay_hours": d.backtest.availability.delay_hours,
                "later_delay_hours": d.backtest.availability.later_delay_hours,
                "basis": d.backtest.availability.basis,
                "references": list(d.backtest.availability.references),
                "checked": d.backtest.availability.checked,
            }
            for d in sources
        ],
        "models": models,
        "model_order": list(models),
        "shared_nights": shared,
        "later_delay_sensitivity": sensitivity,
        "skipped_sources": skipped,
        "v4_decision_evaluated": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _assert_privacy_safe(out, forbidden_paths=forbidden_paths)
    return out


def format_reconstruction_markdown(result: Mapping[str, Any], *, forbidden_paths: Sequence[str] = ()) -> str:
    """Markdown for a reconstruction result only; every table says what it is."""
    if result.get("result_kind") != RECONSTRUCTION_LABEL:
        raise BacktestError("mixed_modes", "Only a research reconstruction result can be rendered here.")
    tag = "(research reconstruction)"

    def ci(value: float | None, interval: Sequence[float] | None) -> str:
        text = _fmt_num(value)
        return text if interval is None else f"{text} [{interval[0]:.3f} to {interval[1]:.3f}]"

    def row(cells: Sequence[Any]) -> str:
        return "| " + " | ".join(str(c) for c in cells) + " |"

    def table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
        return [row(headers), "|" + "---|" * len(headers), *(row(r) for r in rows), ""]

    def scores(block: Mapping[str, Any]) -> list[Any]:
        return [
            block["n_nights"], block["n_samples"], ci(block["brier_model"], block["brier_model_ci95"]),
            _fmt_num(block["brier_persistence"]), _fmt_num(block["brier_climatology"]),
            ci(block["skill_vs_climatology"], block["skill_vs_climatology_ci95"]),
            ci(block["brier_model_minus_persistence"], block["brier_model_minus_persistence_ci95"]),
        ]

    score_headers = ("Nights", "Samples", "Brier [95%]", "Persistence", "Climatology",
                     "Skill vs climatology [95%]", "Model minus persistence [95%]")
    lines = [
        "# Research reconstruction - NOT a strictly causal backtest",
        "",
        f"> {result['warning']}",
        "",
        f"- **Window:** `{result['start_date']}` to `{result['end_date']}` ({result['night_count']} local nights)",
        f"- **Cutoff:** {result['cutoff_rule']}",
        f"- **Scored hours:** {result['night_window_note']}",
        f"- **Scored quantity:** {result['scored_quantity']} Threshold {result['clear_min_fraction']:.2f}.",
        f"- **Sites:** {', '.join(result['sites'])}",
        f"- **Persistence:** {result['baselines']['persistence']}",
        f"- **Climatology:** {result['baselines']['climatology']}",
        f"- **Truth:** {result['baselines']['truth_availability_assumption']}",
        f"- **Uncertainty:** {result['uncertainty']['method']}, {result['uncertainty']['block_nights']}-night blocks, "
        f"seed {result['uncertainty']['seed']}. {result['uncertainty']['note']}",
        "- **Not evaluated:** the V4 drive-or-stay decision and its payoff table.",
        "",
        f"## Assumed delays {tag}",
        "",
        *table(("Model", "Delay h", "Later h", "Checked", "Basis"), [
            (f"`{d['model']}`", d["delay_hours"], d["later_delay_hours"], d["checked"], d["basis"])
            for d in result["assumed_delays"]
        ]),
    ]
    lines += [f"- `{d['model']}` references: {' '.join(d['references'])}" for d in result["assumed_delays"]]
    models = result["model_order"]
    lines += ["", f"## Coverage and missing nights {tag}", ""]
    lines += table(("Model", "Lead day", "Scored / total nights", "Mean run age h", "Why nights are missing"), [
        (f"`{m}`", e["lead_day"], f"{e['nights_scored']}/{e['nights_total']}",
         _fmt_num(e["mean_run_age_hours_at_cutoff"], 1),
         ", ".join(f"{k}: {v}" for k, v in e["missing_night_reasons"].items()) or "none")
        for m in models for e in result["models"][m]["by_lead"].values()
    ])
    lines += [f"## Each model on its own nights, against baselines on the same samples {tag}", ""]
    lines += table(("Model", "Lead day", *score_headers), [
        (f"`{m}`", e["lead_day"], *scores(e["against_baselines"]))
        for m in models for e in result["models"][m]["by_lead"].values()
    ])
    lines += [f"## Nights shared by all compared models {tag}", ""]
    for key, block in result["shared_nights"].items():
        excluded = ", ".join(f"`{m}`" for m in block["excluded_models_with_no_scored_night"]) or "none"
        lines += [f"### {key} {tag}: {block['n_nights']} shared nights; excluded with no scored night: {excluded}", ""]
        if block["compared_models"]:
            lines += table(("Model", *score_headers), [
                (f"`{m}`", *scores(block["models"][m])) for m in block["compared_models"]
            ])
    lines += [f"## Later-delay sensitivity {tag}", ""]
    lines += table(("Model", "Lead", "Delay h", "Runs changed (nights)", *score_headers), [
        (f"`{m}`", lead, result["later_delay_sensitivity"][m]["assumed_delay_hours"],
         e["nights_with_a_different_run"], *scores(e["against_baselines"]))
        for m in models for lead, e in result["later_delay_sensitivity"][m]["by_lead"].items()
    ])
    lines += [f"## Models, attribution and licences {tag}", ""]
    lines += [
        f"- `{m}` {result['models'][m]['label']}: {result['models'][m]['attribution']} Licence: "
        f"{result['models'][m]['licence']}" for m in models
    ]
    lines += [f"- Skipped `{s['source_id']}` ({s['label']}): `{s['reason']}`" for s in result["skipped_sources"]]

    text = "\n".join(lines).rstrip() + "\n"
    _assert_text_privacy_safe(text, forbidden_paths=forbidden_paths)
    return text


def format_backtest_markdown(
    result: Mapping[str, Any],
    *,
    sensitivity: Mapping[str, Any] | None = None,
    forbidden_paths: Sequence[str] = (),
) -> str:
    """Render a privacy-safe Markdown summary table suitable for `#911`."""
    if result.get("result_kind") == RECONSTRUCTION_LABEL:
        raise BacktestError("mixed_modes", "A research reconstruction cannot be rendered as a strict report.")
    model_ids = list(result.get("model_order") or result["models"])
    lines: list[str] = [
        "# Island of Newfoundland Causal V4 Backtest Summary",
        "",
        f"- **Window:** `{result['start_date']}` to `{result['end_date']}` ({result['night_count']} local nights)",
        f"- **Causal cutoff:** `{result['causal_cutoff_rule']}`",
        f"- **Observing mode:** `{result['mode']}` | **Night UTC hours:** `{result['night_window_utc_hours'][0]:02d}Z..{result['night_window_utc_hours'][1]:02d}Z`",
        f"- **Display timezone:** `{result['display_timezone']}`",
        f"- **Probability claim status:** `{result['probability_claim_status']}`",
        f"- **Truth coverage (GOES-19 ACMF):** {result['truth_coverage']['truth_available_site_nights']}/{result['truth_coverage']['total_site_nights']} site-nights available ({result['truth_coverage']['truth_unavailable_site_nights']} `truth_unavailable`, never coerced)",
        "",
        f"> {result['empirical_hit_rate_disclaimer']}",
        "",
        "## Overall Skill & Coastal-vs-Inland Payoff (Day 1 Causal 18Z)",
        "",
        "| Model | Samples | Brier | BSS | True Drive Win | Unnec. Drive | False Drive | Good Stay | Missed Inland | Abstain | Truth Unavail | Fcst Unavail |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m_id in model_ids:
        m = result["models"][m_id]
        ov = m["overall"]
        pm = m["payoff_matrix"]
        lines.append(
            f"| `{m_id}` | {ov['n_samples']} | {_fmt_num(ov['brier_score'])} | {_fmt_num(ov['brier_skill_score'])} "
            f"| {pm['true_drive_win']} | {pm['unnecessary_drive']} | {pm['false_drive']} "
            f"| {pm['good_stay_home']} | {pm['missed_inland_clear']} | {pm['abstain_count']} "
            f"| {pm['truth_unavailable_count']} | {pm['forecast_unavailable_count']} |"
        )

    lines.extend(["", "## Seasonal Brier Breakdown", ""])
    lines.append("| Model | Winter (DJF) | Spring (MAM) | Summer (JJA) | Fall (SON) |")
    lines.append("|---|---:|---:|---:|---:|")
    for m_id in model_ids:
        bs = result["models"][m_id]["by_season"]
        cells = [
            f"{_fmt_num(bs[sk]['brier_score'])} (n={bs[sk]['n_samples']})"
            for sk in SEASONS
        ]
        lines.append(f"| `{m_id}` | " + " | ".join(cells) + " |")

    lines.extend(["", "## Lead-Time Brier Breakdown", ""])
    lead_keys = sorted(
        {k for m_id in model_ids for k in result["models"][m_id]["by_lead_bucket"].keys()},
        key=lambda s: int(s.split("_")[1]),
    )
    lines.append("| Model | " + " | ".join(lead_keys) + " |")
    lines.append("|---|" + "|".join(["---:"] * len(lead_keys)) + "|")
    for m_id in model_ids:
        lb = result["models"][m_id]["by_lead_bucket"]
        row_cells = []
        for lk in lead_keys:
            if lk not in lb:
                row_cells.append("n/a")
            elif lb[lk]["status"] == "no_data":
                row_cells.append("no data")
            else:
                row_cells.append(f"{_fmt_num(lb[lk]['brier_score'])} (n={lb[lk]['n_samples']})")
        lines.append(f"| `{m_id}` | " + " | ".join(row_cells) + " |")

    if sensitivity is not None:
        lines.extend(["", "## Threshold Sensitivity Sweep (One-at-a-Time)", ""])
        for axis_name in ("max_union_residual", "weather_thresholds", "switch_hurdle"):
            axis_rows = sensitivity["sweeps"].get(axis_name) or []
            if not axis_rows:
                continue
            lines.append(f"### Sweep: `{axis_name}`")
            lines.append("")
            lines.append("| Residual | Clear/Overcast | Hurdle | Model | Brier | True Drive | False Drive | Abstain | Missed Inland |")
            lines.append("|---:|---:|---:|---|---:|---:|---:|---:|---:|")
            for row in axis_rows:
                co = f"{row['clear_min_fraction']:.2f}/{row['overcast_max_fraction']:.2f}"
                tag = " *" if row["is_baseline"] else ""
                for m_id in model_ids:
                    mm = row["models"][m_id]
                    lines.append(
                        f"| {row['max_union_residual']:.2f}{tag} | {co} | {row['switch_hurdle']:.2f} "
                        f"| `{m_id}` | {_fmt_num(mm['brier_score'])} | {mm['true_drive_win']} "
                        f"| {mm['false_drive']} | {mm['abstain_count']} | {mm['missed_inland_clear']} |"
                    )
            lines.append("")

    while lines[-1] == "":
        lines.pop()
    lines.extend(["", "## Models and Sample Counts", ""])
    lines.append("| Model | Name | Members | Lead Days | Day-1 Pair-Nights With Forecast | Day-1 Scored Samples |")
    lines.append("|---|---|---:|---|---:|---:|")
    for m_id in model_ids:
        m = result["models"][m_id]
        counts = m["sample_counts"]
        upper = "any" if m["max_lead_day"] is None else m["max_lead_day"]
        lines.append(
            f"| `{m_id}` | {m['label']} | {m['member_count'] or 'deterministic'} | {m['min_lead_day']}..{upper} "
            f"| {counts['day1_forecast_available']}/{counts['day1_pair_nights']} | {counts['day1_scored_samples']} |"
        )
    for skipped in result.get("skipped_sources") or ():
        lines.append(f"- Skipped `{skipped['source_id']}` ({skipped['label']}): `{skipped['reason']}`")

    text = "\n".join(lines).rstrip() + "\n"
    _assert_text_privacy_safe(text, forbidden_paths=forbidden_paths)
    return text


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -B -m avalon.backtest_year",
        description="Causal 365-night Island of Newfoundland V4 backtest engine (read-only NLArchive).",
    )
    parser.add_argument("--archive-dir", type=Path, default=None, help="Private local NLArchive directory.")
    parser.add_argument("--start-date", required=True, help="Start local night date (YYYY-MM-DD).")
    parser.add_argument("--end-date", required=True, help="End local night date (YYYY-MM-DD).")
    parser.add_argument(
        "--pairs",
        default=",".join(p.pair_id for p in DEFAULT_PAIRS),
        help="Comma-separated pair IDs or 'home:inland' specs.",
    )
    parser.add_argument("--mode", choices=OBSERVING_MODES, default=DEFAULT_MODE)
    parser.add_argument("--night-start-hour-utc", type=int, default=DEFAULT_NIGHT_START_HOUR_UTC)
    parser.add_argument("--night-end-hour-utc", type=int, default=DEFAULT_NIGHT_END_HOUR_UTC)
    parser.add_argument("--lead-days", default=",".join(str(x) for x in DEFAULT_LEAD_DAYS))
    parser.add_argument("--cloud-reconciliation", choices=("exact", "envelope"), default=DEFAULT_CLOUD_RECONCILIATION)
    parser.add_argument("--max-union-residual", default="0.10")
    parser.add_argument("--clear-min-fraction", default="0.75")
    parser.add_argument("--overcast-max-fraction", default="0.05")
    parser.add_argument("--switch-hurdle", default="0.15")
    parser.add_argument("--include-nights", action="store_true", help="Include per-night rows in JSON output.")
    parser.add_argument("--sensitivity", action="store_true", help="Run #886/#894/switch_hurdle sensitivity sweep.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output instead of Markdown.")
    parser.add_argument(
        "--reconstruction",
        action="store_true",
        help="Run the opt-in research reconstruction (ADR 0004) instead of the strict causal backtest.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    pairs = [tok.strip() for tok in args.pairs.split(",") if tok.strip()]
    lead_days = [int(tok.strip()) for tok in args.lead_days.split(",") if tok.strip()]
    resolved = resolve_archive_dir(args.archive_dir)
    forbidden = (str(resolved), str(Path.home()))

    if args.reconstruction:
        strict_only = (
            "sensitivity", "include_nights", "mode", "night_start_hour_utc", "night_end_hour_utc",
            "cloud_reconciliation", "max_union_residual", "overcast_max_fraction", "switch_hurdle",
        )
        used = [n for n in strict_only if getattr(args, n) != parser.get_default(n)]
        if used:
            parser.error(
                "research reconstruction does not accept strict-only options: "
                + ", ".join("--" + n.replace("_", "-") for n in used)
            )
        print("research reconstruction: run availability is assumed, not observed (ADR 0004).", file=sys.stderr)
        with NLArchive(resolved, read_only=True) as archive:
            result = run_reconstruction_with_archive(
                archive,
                start_date=args.start_date,
                end_date=args.end_date,
                pairs=pairs,
                lead_days=lead_days,
                clear_min_fraction=args.clear_min_fraction,
                forbidden_paths=forbidden,
            )
        if args.json:
            print(json.dumps(result, indent=2, sort_keys=True))
        else:
            print(format_reconstruction_markdown(result, forbidden_paths=forbidden), end="")
        return 0

    with NLArchive(resolved, read_only=True) as archive:
        result = run_backtest_with_archive(
            archive,
            start_date=args.start_date,
            end_date=args.end_date,
            pairs=pairs,
            mode=args.mode,
            night_start_hour_utc=args.night_start_hour_utc,
            night_end_hour_utc=args.night_end_hour_utc,
            lead_days=lead_days,
            cloud_reconciliation=args.cloud_reconciliation,
            max_union_residual=args.max_union_residual,
            clear_min_fraction=args.clear_min_fraction,
            overcast_max_fraction=args.overcast_max_fraction,
            switch_hurdle=args.switch_hurdle,
            include_nights=args.include_nights,
            forbidden_paths=forbidden,
        )
        sensitivity = None
        if args.sensitivity:
            sensitivity = run_threshold_sensitivity(
                archive,
                start_date=args.start_date,
                end_date=args.end_date,
                pairs=pairs,
                mode=args.mode,
                night_start_hour_utc=args.night_start_hour_utc,
                night_end_hour_utc=args.night_end_hour_utc,
                lead_days=(1,),
                cloud_reconciliation=args.cloud_reconciliation,
                forbidden_paths=forbidden,
            )

    if args.json:
        out: dict[str, Any] = dict(result)
        if sensitivity is not None:
            out["sensitivity"] = sensitivity
        _assert_privacy_safe(out, forbidden_paths=forbidden)
        print(json.dumps(out, indent=2, sort_keys=True))
    else:
        print(format_backtest_markdown(result, sensitivity=sensitivity, forbidden_paths=forbidden), end="")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
