"""Single-command resumable Island of Newfoundland archive backfill CLI (M7.6.2 / #911).

Orchestrates all five M7 ingestors into the private append-only local archive
(default ``~/.local/state/advancedWeather/nl-archive/``) with:
- Resumable per-source and orchestrator checkpoints (zero destructive purge).
- Hard budget caps: **$0.00 spend by default**. Billable Google WeatherNext 3
  Requester Pays transfers require BOTH ``--include-billable`` AND an explicit
  ``--gcp-project <PROJECT>`` AND passing the pre-transfer ``--max-cost-usd``
  check (plus an explicit ``RangeTransport``). Never guesses active ``gcloud``
  accounts or projects.
- Strict ADR 0001 / ADR 0002 / ADR 0003 compliance: UTC joins, separate
  provenance clocks, ``America/St_Johns`` display metadata, explicit gaps
  (including the pre-``2026-07-09`` HRDPS gap), ``probability_claim_status =
  "uncalibrated-withheld"``, and ``silent_fallback_permitted = False``.
- Privacy-safe JSON and human-readable reports (zero forbidden coordinate keys
  or local filesystem paths).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys
from typing import Any

from .nl_archive import NLArchive, resolve_archive_dir
from .nl_context_ingest import (
    ALL_CONTEXT_SOURCES,
    HORIZONS_SOURCE,
    MRDEM_SOURCE,
    OVATION_SOURCE,
    sync_once as sync_context_once,
)
from .nl_gefs_ingest import (
    GEFS_DEFAULT_GRID,
    GEFS_SOURCE_ID,
    sync_once as sync_gefs_once,
)
from .nl_hrdps_ingest import (
    HRDPS_DYNAMICAL_START_UTC,
    HRDPS_SOURCE_ID,
    compute_coverage_gaps as compute_hrdps_coverage_gaps,
    enumerate_synoptic_runs as enumerate_hrdps_runs,
    parse_lead_hours as parse_hrdps_lead_hours,
    sync_once as sync_hrdps_once,
)
from .nl_truth_ingest import (
    ECCC_SOURCE_ID,
    GOES19_SOURCE_ID,
    NL_STATION_IDS,
    sync_once as sync_truth_once,
)
from .nl_wn3_ingest import (
    CHUNK_MODES as WN3_CHUNK_MODES,
    DEFAULT_CLOUD_FIELDS as WN3_DEFAULT_CLOUD_FIELDS,
    DEFAULT_DAYS_BACK as WN3_DEFAULT_DAYS_BACK,
    DEFAULT_MAX_COST_USD as WN3_DEFAULT_MAX_COST_USD,
    EXPERIMENTAL_DISCLAIMER as WN3_DISCLAIMER,
    GCSRangeTransport,
    SOURCE_ID as WN3_SOURCE_ID,
    RangeTransport,
    WN3IngestError,
    plan_nl_wn3_reads,
    sync_once as sync_wn3_once,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    PlanValidationError,
    _format_utc,
    parse_rfc3339_instant,
    to_st_johns_display,
)
from .provider_cache_policy import (
    FORBIDDEN_COORDINATE_KEYS,
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
)

BACKFILL_SCHEMA_VERSION = "avalon-nl-backfill-year/v1"
ORCHESTRATOR_SOURCE_ID = "backfill-nl-year"
ALL_BACKFILL_SOURCES: tuple[str, ...] = ("context", "truth", "hrdps", "gefs", "wn3")
FREE_BACKFILL_SOURCES: tuple[str, ...] = ("context", "truth", "hrdps", "gefs")

DEFAULT_BACKFILL_DAYS = 365
DEFAULT_WN3_DAYS = WN3_DEFAULT_DAYS_BACK
DEFAULT_MAX_COST_USD = Decimal(str(WN3_DEFAULT_MAX_COST_USD))
DEFAULT_GEFS_LEADS: tuple[int, ...] = (0, 6, 12, 24)
DEFAULT_GEFS_CYCLE_HOURS: tuple[int, ...] = (18,)
DEFAULT_GEFS_FIELDS: tuple[str, ...] = ("total_cloud_cover",)
DEFAULT_HRDPS_LEAD_HOURS: str = "0-24"
DEFAULT_CONTEXT_LIVE_SOURCES: tuple[str, ...] = (HORIZONS_SOURCE, OVATION_SOURCE)
DEFAULT_TRUTH_LIVE_SOURCES: tuple[str, ...] = (GOES19_SOURCE_ID, ECCC_SOURCE_ID)
DEFAULT_HORIZONS_DAYS_FUTURE = 15
DEFAULT_MAX_WORKERS = 8
MAX_WORKERS_LIMIT = 32

_SAFE_GCP_PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
_SQLITE_PATH_RE = re.compile(r"catalogs/[A-Za-z0-9._-]*|[A-Za-z0-9._-]*\.sqlite[A-Za-z0-9._-]*")
_ABS_PATH_RE = re.compile(r"(?:/Users/|/home/|/tmp/|/var/folders/|/private/|/opt/|[A-Za-z]:\\)[^\s'\"]+")
_RAW_COORD_PAIR_RE = re.compile(
    r"(?<![A-Za-z0-9_])[+-]?\d{1,3}\.\d{3,}\s*,\s*[+-]?\d{1,3}\.\d{3,}(?![A-Za-z0-9_])"
)
_TOKEN_RE = re.compile(r"(?i)(?:bearer\s+|token[=:]\s*|api[_-]?key[=:]\s*)[A-Za-z0-9._\-]{6,}")


class BackfillError(ValueError):
    """Structured error raised for invalid backfill configuration or privacy violations."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


SourceRunner = Callable[[NLArchive, Mapping[str, Any]], Mapping[str, Any]]


def _validate_max_workers(max_workers: int) -> int:
    if type(max_workers) is not int or not (1 <= max_workers <= MAX_WORKERS_LIMIT):
        raise BackfillError(
            "invalid_max_workers",
            f"'max_workers' must be an integer in [1, {MAX_WORKERS_LIMIT}]; got {max_workers!r}.",
        )
    return max_workers


def _validate_source_workers(source_workers: int | None) -> int | None:
    if source_workers is None:
        return None
    if type(source_workers) is not int or not (1 <= source_workers <= len(ALL_BACKFILL_SOURCES)):
        raise BackfillError(
            "invalid_source_workers",
            f"'source_workers' must be an integer in [1, {len(ALL_BACKFILL_SOURCES)}]; got {source_workers!r}.",
        )
    return source_workers


def _parse_utc(value: Any, label: str) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise BackfillError("invalid_timestamp", f"{label}: datetime must be timezone-aware UTC.")
        return value.astimezone(timezone.utc)
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise BackfillError("invalid_timestamp", f"{label}: {exc.message}") from exc


def _to_decimal(value: Decimal | int | float | str, label: str) -> Decimal:
    if isinstance(value, bool):
        raise BackfillError("invalid_budget", f"'{label}' must be numeric, not bool.")
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise BackfillError("invalid_budget", f"'{label}' is not a valid decimal number.") from exc
    if not dec.is_finite() or dec < 0:
        raise BackfillError("invalid_budget", f"'{label}' must be finite and >= 0.")
    return dec


def _sanitize_text(raw: Any, *, forbidden_paths: Sequence[str] = ()) -> str:
    text = str(raw).strip() if raw is not None else "unknown_error"
    if not text:
        return "unknown_error"
    for fp in forbidden_paths:
        if fp:
            text = text.replace(fp, "<local-path>")
    text = _SQLITE_PATH_RE.sub("<catalog>", text)
    text = _ABS_PATH_RE.sub("<local-path>", text)
    text = _RAW_COORD_PAIR_RE.sub("<redacted>", text)
    text = _TOKEN_RE.sub("<redacted>", text)
    return text[:280]


def _assert_privacy_safe(obj: Any, *, forbidden_paths: Sequence[str] = (), path: str = "") -> None:
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if type(k) is not str:
                raise BackfillError("invalid_type", f"Non-string key at '{path}'.")
            if k.lower() in FORBIDDEN_COORDINATE_KEYS:
                raise BackfillError(
                    "private_coordinates_forbidden",
                    f"Forbidden coordinate key '{path}{k}' blocked from backfill report.",
                )
            _assert_privacy_safe(v, forbidden_paths=forbidden_paths, path=f"{path}{k}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_privacy_safe(item, forbidden_paths=forbidden_paths, path=f"{path}[{idx}].")
    elif isinstance(obj, str):
        for fp in forbidden_paths:
            if fp and fp in obj:
                raise BackfillError(
                    "local_path_leaked",
                    f"Resolved local path leaked at '{path}'.",
                )
        for token in ("/Users/", "/home/", "catalog.sqlite", "m4-cache.sqlite", "m5-wn3.sqlite", ".sqlite", "catalogs/"):
            if token in obj:
                raise BackfillError(
                    "local_path_leaked",
                    f"Local filesystem path token '{token}' leaked at '{path}'.",
                )
        if _RAW_COORD_PAIR_RE.search(obj):
            raise BackfillError(
                "private_coordinates_forbidden",
                f"Raw coordinate pair leaked at '{path}'.",
            )


def _parse_sources(raw: str | Sequence[str] | None) -> tuple[str, ...]:
    if raw is None:
        return ALL_BACKFILL_SOURCES
    if isinstance(raw, str):
        tokens = [t.strip().lower() for t in raw.split(",") if t.strip()]
    else:
        tokens = [str(t).strip().lower() for t in raw if str(t).strip()]
    if not tokens:
        raise BackfillError("invalid_sources", "At least one backfill source must be selected.")
    if "all" in tokens:
        return ALL_BACKFILL_SOURCES
    out: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if tok not in ALL_BACKFILL_SOURCES:
            raise BackfillError(
                "unknown_source",
                f"Unknown backfill source '{tok}'. Valid: {', '.join(ALL_BACKFILL_SOURCES)}, all.",
            )
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return tuple(out)


def _parse_csv_ints(raw: str, label: str) -> tuple[int, ...]:
    tokens = [t.strip() for t in raw.split(",") if t.strip()]
    if not tokens:
        raise BackfillError("invalid_input", f"'{label}' must contain at least one integer.")
    try:
        return tuple(int(t) for t in tokens)
    except ValueError as exc:
        raise BackfillError("invalid_input", f"'{label}' must be comma-separated integers.") from exc


def _resolve_wn3_fields(raw: str | Sequence[str]) -> str | tuple[str, ...]:
    if isinstance(raw, str):
        cleaned = raw.strip()
        if cleaned in ("cloud4", "all8"):
            return cleaned
        return tuple(t.strip() for t in cleaned.split(",") if t.strip())
    return tuple(raw)


def _validate_gcp_project(gcp_project: str | None) -> str | None:
    if gcp_project is None:
        return None
    cleaned = gcp_project.strip()
    if not cleaned:
        return None
    if not _SAFE_GCP_PROJECT_RE.fullmatch(cleaned):
        raise BackfillError(
            "invalid_gcp_project",
            "GCP project ID must match lowercase letters, digits, and hyphens (6..30 chars).",
        )
    return cleaned


def _window_key(source: str, config: Mapping[str, Any]) -> str:
    return (
        f"{source}|{config['start_utc']}|{config['end_utc']}"
        f"|wn3d={config['wn3_days']}|cm={config['wn3_chunk_mode']}|wf={config['wn3_fields_label']}"
    )


def build_backfill_plan(
    *,
    now_utc: str | datetime | None = None,
    days: int = DEFAULT_BACKFILL_DAYS,
    wn3_days: int = DEFAULT_WN3_DAYS,
    sources: str | Sequence[str] | None = None,
    include_billable: bool = False,
    gcp_project: str | None = None,
    max_cost_usd: Decimal | int | float | str = DEFAULT_MAX_COST_USD,
    wn3_chunk_mode: str = "6-chunk",
    wn3_fields: str | Sequence[str] = "cloud4",
    horizons_days_future: int = DEFAULT_HORIZONS_DAYS_FUTURE,
    context_sources: Sequence[str] = DEFAULT_CONTEXT_LIVE_SOURCES,
    truth_sources: Sequence[str] = DEFAULT_TRUTH_LIVE_SOURCES,
    station_ids: Sequence[str] = NL_STATION_IDS,
    goes_max_hours: int | None = None,
    hrdps_lead_hours: str = DEFAULT_HRDPS_LEAD_HOURS,
    hrdps_max_runs: int | None = None,
    gefs_cycle_hours: Sequence[int] = DEFAULT_GEFS_CYCLE_HOURS,
    gefs_leads: Sequence[int] = DEFAULT_GEFS_LEADS,
    gefs_fields: Sequence[str] = DEFAULT_GEFS_FIELDS,
    gefs_grid: str = GEFS_DEFAULT_GRID,
    gefs_max_runs: int | None = None,
    caspar_dir: str | Path | None = None,
    max_workers: int = DEFAULT_MAX_WORKERS,
    goes_night_only: bool = False,
    parallel_sources: bool = True,
    source_workers: int | None = None,
) -> dict[str, Any]:
    """Compute a complete, privacy-safe, zero-network backfill plan & WN3 cost quote."""
    workers = _validate_max_workers(max_workers)
    validated_source_workers = _validate_source_workers(source_workers)
    if type(parallel_sources) is not bool:
        raise BackfillError("invalid_flag", "'parallel_sources' must be a boolean.")
    if type(goes_night_only) is not bool:
        raise BackfillError("invalid_flag", "'goes_night_only' must be a boolean.")
    if type(days) is not int or days < 0:
        raise BackfillError("invalid_window", "'days' must be a non-negative integer.")
    if type(wn3_days) is not int or wn3_days < 0:
        raise BackfillError("invalid_window", "'wn3_days' must be a non-negative integer.")
    if type(horizons_days_future) is not int or horizons_days_future < 0:
        raise BackfillError("invalid_window", "'horizons_days_future' must be a non-negative integer.")
    if wn3_chunk_mode not in WN3_CHUNK_MODES:
        raise BackfillError(
            "invalid_chunk_mode",
            f"Unsupported WN3 chunk_mode '{wn3_chunk_mode}'. Valid: {', '.join(sorted(WN3_CHUNK_MODES))}.",
        )
    if type(include_billable) is not bool:
        raise BackfillError("invalid_flag", "'include_billable' must be a boolean.")

    eff_now = _parse_utc(now_utc, "now_utc") if now_utc is not None else datetime.now(timezone.utc)
    now_s = _format_utc(eff_now)
    start_dt = eff_now - timedelta(days=days)
    start_s = _format_utc(start_dt)
    context_end_s = _format_utc(eff_now + timedelta(days=horizons_days_future))
    max_cost_dec = _to_decimal(max_cost_usd, "max_cost_usd")
    selected = _parse_sources(sources)
    validated_project = _validate_gcp_project(gcp_project)
    effective_source_workers = (
        max(1, min(len(selected), validated_source_workers if validated_source_workers is not None else len(selected)))
        if parallel_sources
        else 1
    )
    wn3_fields_arg = _resolve_wn3_fields(wn3_fields)
    wn3_fields_label = wn3_fields_arg if isinstance(wn3_fields_arg, str) else ",".join(wn3_fields_arg)
    parsed_hrdps_leads = parse_hrdps_lead_hours(hrdps_lead_hours)

    wn3_plan = plan_nl_wn3_reads(
        now_utc=now_s,
        days_back=wn3_days,
        include_latest_full=True,
        fields=wn3_fields_arg,
        chunk_mode=wn3_chunk_mode,
        max_cost_usd=max_cost_dec,
    )
    hrdps_gaps = [g.to_dict() for g in compute_hrdps_coverage_gaps(start_s, now_s)]
    hrdps_runs = enumerate_hrdps_runs(start_s, now_s)

    if include_billable and validated_project is None:
        wn3_gate = "blocked_missing_gcp_project"
    elif include_billable and not wn3_plan["within_budget"]:
        wn3_gate = "blocked_budget_exceeded"
    elif include_billable:
        wn3_gate = "authorized_ready"
    else:
        wn3_gate = "skipped_billable"

    source_plans: dict[str, Any] = {}
    if "context" in selected:
        source_plans["context"] = {
            "status": "planned",
            "billable": False,
            "estimated_cost_usd": "0.000000",
            "sources": list(context_sources),
            "window": {"start_utc": start_s, "end_utc": context_end_s},
            "note": "Public $0 NASA/JPL Horizons & NOAA SWPC OVATION; MRDEM/VIIRS/MODIS require local/Earthdata config.",
        }
    if "truth" in selected:
        source_plans["truth"] = {
            "status": "planned",
            "billable": False,
            "estimated_cost_usd": "0.000000",
            "sources": list(truth_sources),
            "stations": list(station_ids),
            "goes_max_hours": goes_max_hours,
            "goes_night_only": goes_night_only,
            "max_workers": workers,
            "window": {"start_utc": start_s, "end_utc": now_s},
            "note": "Public $0 NOAA GOES-19 ABI (requires netCDF4/h5py decoder) & ECCC Hourly Climate API.",
        }
    if "hrdps" in selected:
        source_plans["hrdps"] = {
            "status": "planned_with_known_gap" if hrdps_gaps else "planned",
            "billable": False,
            "estimated_cost_usd": "0.000000",
            "source_id": HRDPS_SOURCE_ID,
            "runs_in_window": len(hrdps_runs),
            "max_runs": hrdps_max_runs,
            "lead_hours": parsed_hrdps_leads,
            "caspar_dir_configured": caspar_dir is not None,
            "hrdps_dynamical_start_utc": HRDPS_DYNAMICAL_START_UTC,
            "coverage_gaps": hrdps_gaps,
            "window": {"start_utc": start_s, "end_utc": now_s},
        }
    if "gefs" in selected:
        source_plans["gefs"] = {
            "status": "planned",
            "billable": False,
            "estimated_cost_usd": "0.000000",
            "source_id": GEFS_SOURCE_ID,
            "grid": gefs_grid,
            "fields": list(gefs_fields),
            "cycle_hours": list(gefs_cycle_hours),
            "lead_hours": list(gefs_leads),
            "max_runs": gefs_max_runs,
            "full_file_downloaded": False,
            "window": {"start_utc": start_s, "end_utc": now_s},
        }
    if "wn3" in selected:
        source_plans["wn3"] = {
            "status": wn3_gate,
            "billable": True,
            "source_id": WN3_SOURCE_ID,
            "gcp_project_configured": validated_project is not None,
            "chunk_mode": wn3_chunk_mode,
            "fields": list(wn3_plan["fields"]),
            "run_count": wn3_plan["run_count"],
            "estimated_total_requests": wn3_plan["estimated_total_requests"],
            "estimated_total_gib": wn3_plan["estimated_total_gib"],
            "estimated_total_usd": wn3_plan["estimated_total_usd"],
            "max_cost_usd": wn3_plan["max_cost_usd"],
            "within_budget": wn3_plan["within_budget"],
            "disclaimer": WN3_DISCLAIMER,
        }

    plan = {
        "schema_version": BACKFILL_SCHEMA_VERSION,
        "mode": "dry_run",
        "now_utc": now_s,
        "now_local": to_st_johns_display(now_s),
        "start_utc": start_s,
        "end_utc": now_s,
        "context_end_utc": context_end_s,
        "days": days,
        "wn3_days": wn3_days,
        "wn3_chunk_mode": wn3_chunk_mode,
        "wn3_fields_label": wn3_fields_label,
        "max_workers": workers,
        "parallel_sources": parallel_sources,
        "source_workers": effective_source_workers,
        "goes_night_only": goes_night_only,
        "selected_sources": list(selected),
        "include_billable": include_billable,
        "gcp_project_configured": validated_project is not None,
        "max_cost_usd": f"{max_cost_dec:.6f}",
        "estimated_free_cost_usd": "0.000000",
        "estimated_wn3_cost_usd": wn3_plan["estimated_total_usd"],
        "estimated_spend_this_run_usd": (
            wn3_plan["estimated_total_usd"]
            if wn3_gate == "authorized_ready"
            else "0.000000"
        ),
        "dry_run_cost_usd": "0.000000",
        "wn3_plan": wn3_plan,
        "sources": source_plans,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _assert_privacy_safe(plan)
    return plan


def _default_run_source(
    source: str,
    archive: NLArchive,
    ctx: Mapping[str, Any],
) -> Mapping[str, Any]:
    now_s = str(ctx["now_utc"])
    start_s = str(ctx["start_utc"])
    end_s = str(ctx["end_utc"])
    resume = bool(ctx["resume"])
    workers = int(ctx["max_workers"])

    if source == "context":
        return sync_context_once(
            archive,
            now_utc=now_s,
            start_utc=start_s,
            end_utc=str(ctx["context_end_utc"]),
            sources=ctx["context_sources"],
            dry_run=False,
            offline=False,
        )
    if source == "truth":
        return sync_truth_once(
            archive,
            start_utc=start_s,
            end_utc=end_s,
            sources=ctx["truth_sources"],
            station_ids=ctx["station_ids"],
            now_utc=now_s,
            max_hours=ctx["goes_max_hours"],
            resume=resume,
            max_workers=workers,
            night_only=bool(ctx["goes_night_only"]),
        )
    if source == "hrdps":
        return sync_hrdps_once(
            archive,
            start_utc=start_s,
            end_utc=end_s,
            lead_hours=ctx["hrdps_leads"],
            now_utc=now_s,
            max_runs=ctx["hrdps_max_runs"],
            caspar_dir=ctx["caspar_dir"],
            resume=resume,
            max_workers=workers,
        )
    if source == "gefs":
        return sync_gefs_once(
            archive,
            start_utc=start_s,
            end_utc=end_s,
            cycle_hours=ctx["gefs_cycle_hours"],
            lead_hours=ctx["gefs_leads"],
            fields=ctx["gefs_fields"],
            grid=ctx["gefs_grid"],
            max_runs=ctx["gefs_max_runs"],
            now_utc=now_s,
            resume=resume,
            max_workers=workers,
        )
    if source == "wn3":
        return sync_wn3_once(
            archive,
            transport=ctx["wn3_transport"],
            now_utc=now_s,
            days_back=int(ctx["wn3_days"]),
            include_latest_full=True,
            fields=ctx["wn3_fields_arg"],
            chunk_mode=str(ctx["wn3_chunk_mode"]),
            max_cost_usd=ctx["max_cost_dec"],
            max_workers=workers,
            resume=resume,
        )
    raise BackfillError("unknown_source", f"No runner registered for '{source}'.")


def _extract_source_metrics(raw: Mapping[str, Any]) -> dict[str, Any]:
    status = str(raw.get("status") or "ok").lower()
    records = 0
    for key in (
        "slices_written",
        "total_written",
        "total_records_ingested",
        "records_added",
        "records_ingested",
    ):
        val = raw.get(key)
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            records = max(records, val)

    bytes_used = 0
    for key in ("bytes_written", "bytes_fetched", "total_bytes_ingested", "bytes_ingested", "bytes_used"):
        val = raw.get(key)
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            bytes_used = max(bytes_used, val)

    cost = Decimal("0")
    budget = raw.get("budget")
    if isinstance(budget, Mapping):
        raw_cost = budget.get("cost_usd_used")
        if raw_cost is not None:
            cost = _to_decimal(str(raw_cost), "cost_usd_used")
        b_bytes = budget.get("bytes_used")
        if isinstance(b_bytes, int) and not isinstance(b_bytes, bool) and b_bytes >= 0:
            bytes_used = max(bytes_used, b_bytes)

    return {
        "status": status,
        "records_written": records,
        "bytes_used": bytes_used,
        "cost_usd_used": cost,
        "reason": raw.get("reason") if isinstance(raw.get("reason"), str) else None,
        "message": raw.get("message") if isinstance(raw.get("message"), str) else None,
        "coverage_gaps": raw.get("coverage_gaps") if isinstance(raw.get("coverage_gaps"), list) else [],
        "sources": raw.get("sources") if isinstance(raw.get("sources"), Mapping) else None,
    }


def run_backfill(
    *,
    archive_dir: str | Path | None = None,
    now_utc: str | datetime | None = None,
    days: int = DEFAULT_BACKFILL_DAYS,
    wn3_days: int = DEFAULT_WN3_DAYS,
    sources: str | Sequence[str] | None = None,
    include_billable: bool = False,
    gcp_project: str | None = None,
    max_cost_usd: Decimal | int | float | str = DEFAULT_MAX_COST_USD,
    wn3_chunk_mode: str = "6-chunk",
    wn3_fields: str | Sequence[str] = "cloud4",
    wn3_transport: RangeTransport | None = None,
    horizons_days_future: int = DEFAULT_HORIZONS_DAYS_FUTURE,
    context_sources: Sequence[str] = DEFAULT_CONTEXT_LIVE_SOURCES,
    truth_sources: Sequence[str] = DEFAULT_TRUTH_LIVE_SOURCES,
    station_ids: Sequence[str] = NL_STATION_IDS,
    goes_max_hours: int | None = None,
    hrdps_lead_hours: str = DEFAULT_HRDPS_LEAD_HOURS,
    hrdps_max_runs: int | None = None,
    gefs_cycle_hours: Sequence[int] = DEFAULT_GEFS_CYCLE_HOURS,
    gefs_leads: Sequence[int] = DEFAULT_GEFS_LEADS,
    gefs_fields: Sequence[str] = DEFAULT_GEFS_FIELDS,
    gefs_grid: str = GEFS_DEFAULT_GRID,
    gefs_max_runs: int | None = None,
    caspar_dir: str | Path | None = None,
    dry_run: bool = False,
    resume: bool = True,
    max_workers: int = DEFAULT_MAX_WORKERS,
    goes_night_only: bool = False,
    parallel_sources: bool = True,
    source_workers: int | None = None,
    runners: Mapping[str, SourceRunner] | None = None,
) -> dict[str, Any]:
    """Execute a resumable Island of Newfoundland archive backfill pass.

    Zero network calls and zero archive creation occur when ``dry_run=True``.
    Paid WeatherNext 3 transfers are strictly gated behind both
    ``include_billable=True`` AND an explicit ``gcp_project`` AND remaining
    ``max_cost_usd`` budget headroom.
    """
    workers = _validate_max_workers(max_workers)
    plan = build_backfill_plan(
        now_utc=now_utc,
        days=days,
        wn3_days=wn3_days,
        sources=sources,
        include_billable=include_billable,
        gcp_project=gcp_project,
        max_cost_usd=max_cost_usd,
        wn3_chunk_mode=wn3_chunk_mode,
        wn3_fields=wn3_fields,
        horizons_days_future=horizons_days_future,
        context_sources=context_sources,
        truth_sources=truth_sources,
        station_ids=station_ids,
        goes_max_hours=goes_max_hours,
        hrdps_lead_hours=hrdps_lead_hours,
        hrdps_max_runs=hrdps_max_runs,
        gefs_cycle_hours=gefs_cycle_hours,
        gefs_leads=gefs_leads,
        gefs_fields=gefs_fields,
        gefs_grid=gefs_grid,
        gefs_max_runs=gefs_max_runs,
        caspar_dir=caspar_dir,
        max_workers=workers,
        goes_night_only=goes_night_only,
        parallel_sources=parallel_sources,
        source_workers=source_workers,
    )
    if dry_run:
        return plan

    resolved = resolve_archive_dir(archive_dir)
    forbidden_paths = (str(resolved), str(Path.home()))
    max_cost_dec = _to_decimal(max_cost_usd, "max_cost_usd")
    validated_project = _validate_gcp_project(gcp_project)
    wn3_fields_arg = _resolve_wn3_fields(wn3_fields)
    now_s = str(plan["now_utc"])

    ctx: dict[str, Any] = {
        "now_utc": now_s,
        "start_utc": plan["start_utc"],
        "end_utc": plan["end_utc"],
        "context_end_utc": plan["context_end_utc"],
        "wn3_days": wn3_days,
        "wn3_chunk_mode": wn3_chunk_mode,
        "wn3_fields_arg": wn3_fields_arg,
        "wn3_fields_label": plan["wn3_fields_label"],
        "wn3_transport": wn3_transport,
        "include_billable": include_billable,
        "gcp_project": validated_project,
        "max_cost_dec": max_cost_dec,
        "context_sources": tuple(context_sources),
        "truth_sources": tuple(truth_sources),
        "station_ids": tuple(station_ids),
        "goes_max_hours": goes_max_hours,
        "hrdps_leads": parse_hrdps_lead_hours(hrdps_lead_hours),
        "hrdps_max_runs": hrdps_max_runs,
        "caspar_dir": caspar_dir,
        "gefs_cycle_hours": tuple(gefs_cycle_hours),
        "gefs_leads": tuple(gefs_leads),
        "gefs_fields": tuple(gefs_fields),
        "gefs_grid": gefs_grid,
        "gefs_max_runs": gefs_max_runs,
        "resume": bool(resume),
        "max_workers": workers,
        "goes_night_only": bool(goes_night_only),
    }

    run_parallel = parallel_sources
    effective_source_workers = int(plan["source_workers"])
    selected_sources: list[str] = list(plan["selected_sources"])
    source_results: dict[str, dict[str, Any]] = {}
    total_records = 0
    total_bytes = 0
    total_cost = Decimal("0")
    billable_blocked = False

    with NLArchive(resolved, now_fn=lambda: now_s) as archive:
        prev_cp = archive.get_sync_checkpoint(ORCHESTRATOR_SOURCE_ID) if resume else None
        prev_completed: set[str] = set((prev_cp.cursor or {}).get("completed_keys", ())) if prev_cp else set()
        persisted_spent = _to_decimal((prev_cp.cursor or {}).get("total_cost_usd", "0"), "total_cost_usd") if prev_cp else Decimal("0")
        completed_keys = set(prev_completed)

        # A legacy archive keeps every source in one catalog, so concurrent sources
        # would contend for a single SQLite write lock. Run those sequentially.
        if archive.layout == "legacy":
            run_parallel = False
            effective_source_workers = 1

        # Phase 1 (main thread): apply resumability and strict billable WN3 gating
        # before dispatching any independent source workers.
        runnable: list[tuple[str, str, dict[str, Any], GCSRangeTransport | None]] = []
        for source in selected_sources:
            wkey = _window_key(source, plan)
            if resume and wkey in completed_keys and source != "wn3":
                source_results[source] = {
                    "status": "skipped_resumed",
                    "billable": (source == "wn3"),
                    "records_written": 0,
                    "bytes_used": 0,
                    "cost_usd_used": "0.000000",
                    "reason": "checkpoint_already_completed",
                }
                continue

            source_ctx = dict(ctx)
            managed_wn3_transport: GCSRangeTransport | None = None
            if source == "wn3":
                if not include_billable:
                    source_results["wn3"] = {
                        "status": "skipped_billable",
                        "billable": True,
                        "records_written": 0,
                        "bytes_used": 0,
                        "cost_usd_used": "0.000000",
                        "reason": "include_billable_flag_not_set",
                        "estimated_total_usd": plan["wn3_plan"]["estimated_total_usd"],
                    }
                    continue
                if validated_project is None:
                    billable_blocked = True
                    source_results["wn3"] = {
                        "status": "blocked_missing_gcp_project",
                        "billable": True,
                        "records_written": 0,
                        "bytes_used": 0,
                        "cost_usd_used": "0.000000",
                        "reason": "explicit_gcp_project_required",
                    }
                    continue
                remaining_budget = max_cost_dec - persisted_spent - total_cost
                est_usd = _to_decimal(plan["wn3_plan"]["estimated_total_usd"], "estimated_total_usd")
                if remaining_budget < est_usd:
                    billable_blocked = True
                    source_results["wn3"] = {
                        "status": "blocked_budget_exceeded",
                        "billable": True,
                        "records_written": 0,
                        "bytes_used": 0,
                        "cost_usd_used": "0.000000",
                        "reason": "estimated_cost_exceeds_remaining_budget",
                        "estimated_total_usd": plan["wn3_plan"]["estimated_total_usd"],
                        "remaining_budget_usd": f"{max(Decimal('0'), remaining_budget):.6f}",
                    }
                    continue
                if wn3_transport is None and not (runners and "wn3" in runners):
                    try:
                        managed_wn3_transport = GCSRangeTransport(gcp_project=validated_project)
                    except WN3IngestError as exc:
                        billable_blocked = True
                        source_results["wn3"] = {
                            "status": "blocked_auth_unavailable" if exc.code == "gcs_auth_unavailable" else "blocked",
                            "billable": True,
                            "records_written": 0,
                            "bytes_used": 0,
                            "cost_usd_used": "0.000000",
                            "reason": _sanitize_text(exc.code, forbidden_paths=forbidden_paths),
                            "message": _sanitize_text(exc.message, forbidden_paths=forbidden_paths),
                        }
                        continue
                    source_ctx["wn3_transport"] = managed_wn3_transport
                else:
                    source_ctx["wn3_transport"] = wn3_transport
                source_ctx["max_cost_dec"] = remaining_budget

            runnable.append((source, wkey, source_ctx, managed_wn3_transport))

        def _execute_source(
            source: str,
            wkey: str,
            source_ctx: dict[str, Any],
            managed_wn3_transport: GCSRangeTransport | None,
        ) -> tuple[str, str, Mapping[str, Any] | None, Exception | None]:
            # The archive handle is shared: it opens one connection per operation and
            # routes each source to its own catalog. A handle per worker would
            # checkpoint every sibling catalog on close, which can lock them mid-write.
            try:
                runner = runners.get(source) if runners else None
                if runner is not None:
                    raw_res = runner(archive, source_ctx)
                else:
                    raw_res = _default_run_source(source, archive, source_ctx)
                return source, wkey, raw_res, None
            except Exception as exc:  # noqa: BLE001 - isolate per-source failure
                return source, wkey, None, exc
            finally:
                if managed_wn3_transport is not None:
                    managed_wn3_transport.close()
                    source_ctx["wn3_transport"] = None

        def _ordered_source_map() -> dict[str, dict[str, Any]]:
            return {s: source_results[s] for s in selected_sources if s in source_results}

        def _record_outcome(
            source: str,
            wkey: str,
            raw_res: Mapping[str, Any] | None,
            exc: Exception | None,
        ) -> None:
            nonlocal total_records, total_bytes, total_cost, billable_blocked
            if exc is None:
                try:
                    metrics = _extract_source_metrics(raw_res)
                    total_records += metrics["records_written"]
                    total_bytes += metrics["bytes_used"]
                    total_cost += metrics["cost_usd_used"]

                    entry: dict[str, Any] = {
                        "status": metrics["status"],
                        "billable": (source == "wn3"),
                        "records_written": metrics["records_written"],
                        "bytes_used": metrics["bytes_used"],
                        "cost_usd_used": f"{metrics['cost_usd_used']:.6f}",
                    }
                    if metrics["reason"]:
                        entry["reason"] = _sanitize_text(metrics["reason"], forbidden_paths=forbidden_paths)
                    if metrics["message"]:
                        entry["message"] = _sanitize_text(metrics["message"], forbidden_paths=forbidden_paths)
                    if metrics["coverage_gaps"]:
                        entry["coverage_gap_count"] = len(metrics["coverage_gaps"])
                    if metrics["sources"] is not None:
                        entry["subsources"] = {
                            str(k): _sanitize_text(v.get("status", "unknown"))
                            if isinstance(v, Mapping) else "unknown"
                            for k, v in metrics["sources"].items()
                        }
                    source_results[source] = entry
                    if metrics["status"] == "ok":
                        completed_keys.add(wkey)
                except Exception as parse_exc:  # noqa: BLE001 - isolate malformed runner output
                    exc = parse_exc

            if exc is not None:
                if isinstance(exc, WN3IngestError):
                    sanitized = _sanitize_text(exc.message, forbidden_paths=forbidden_paths)
                    if source == "wn3" and exc.code in ("gcs_auth_unavailable", "gcs_auth_unauthorized", "gcp_project_required"):
                        billable_blocked = True
                        source_results[source] = {
                            "status": (
                                "blocked_auth_unavailable"
                                if exc.code in ("gcs_auth_unavailable", "gcs_auth_unauthorized")
                                else "blocked_missing_gcp_project"
                            ),
                            "billable": True,
                            "records_written": 0,
                            "bytes_used": 0,
                            "cost_usd_used": "0.000000",
                            "reason": _sanitize_text(exc.code, forbidden_paths=forbidden_paths),
                            "message": sanitized,
                        }
                    else:
                        source_results[source] = {
                            "status": "error",
                            "billable": (source == "wn3"),
                            "records_written": 0,
                            "bytes_used": 0,
                            "cost_usd_used": "0.000000",
                            "error": _sanitize_text(f"{type(exc).__name__}: {exc}", forbidden_paths=forbidden_paths),
                        }
                else:
                    sanitized = _sanitize_text(f"{type(exc).__name__}: {exc}", forbidden_paths=forbidden_paths)
                    source_results[source] = {
                        "status": "error",
                        "billable": (source == "wn3"),
                        "records_written": 0,
                        "bytes_used": 0,
                        "cost_usd_used": "0.000000",
                        "error": sanitized,
                    }

            # Checkpoint strictly on the main thread after every source completes.
            ordered_now = _ordered_source_map()
            archive.update_sync_checkpoint(
                ORCHESTRATOR_SOURCE_ID,
                last_run_utc=now_s,
                cursor={
                    "completed_keys": sorted(completed_keys)[-500:],
                    "last_window_start_utc": plan["start_utc"],
                    "last_window_end_utc": plan["end_utc"],
                    "total_cost_usd": f"{(persisted_spent + total_cost):.6f}",
                    "last_sources": {k: v["status"] for k, v in ordered_now.items()},
                },
                status="backfilling",
                records_ingested_delta=source_results[source]["records_written"],
                bytes_ingested_delta=source_results[source]["bytes_used"],
                updated_utc=now_s,
            )

        # Phase 2: execute runnable sources in parallel across per-source DBs (or sequentially).
        if run_parallel and len(runnable) > 1 and effective_source_workers > 1:
            with ThreadPoolExecutor(max_workers=effective_source_workers) as executor:
                futures = {executor.submit(_execute_source, *job): job for job in runnable}
                unrecorded = set(futures)
                try:
                    for fut in as_completed(futures):
                        _record_outcome(*fut.result())
                        unrecorded.discard(fut)
                except BaseException:
                    # Interrupted: never start queued sources, but let running ones finish
                    # and record them so WN3 spend still counts toward the cumulative cap.
                    started = []
                    for fut in unrecorded:
                        if fut.cancel():
                            transport = futures[fut][3]
                            if transport is not None:
                                transport.close()
                        else:
                            started.append(fut)
                    for fut in as_completed(started):
                        if fut.exception() is None:
                            _record_outcome(*fut.result())
                    raise
        else:
            for job in runnable:
                _record_outcome(*_execute_source(*job))

        source_results = _ordered_source_map()
        statuses = [v["status"] for v in source_results.values()]
        if billable_blocked and not any(s in ("ok", "partial", "skipped_resumed") for s in statuses):
            overall_status = "blocked"
        elif any(s == "error" for s in statuses) and not any(s in ("ok", "partial", "skipped_resumed") for s in statuses):
            overall_status = "error"
        elif any(s in ("error", "partial") for s in statuses) or billable_blocked:
            overall_status = "partial"
        else:
            overall_status = "ok"

        archive.update_sync_checkpoint(
            ORCHESTRATOR_SOURCE_ID,
            last_run_utc=now_s,
            last_success_utc=now_s if overall_status in ("ok", "partial") else None,
            cursor={
                "completed_keys": sorted(completed_keys)[-500:],
                "last_window_start_utc": plan["start_utc"],
                "last_window_end_utc": plan["end_utc"],
                "total_cost_usd": f"{(persisted_spent + total_cost):.6f}",
                "last_sources": {k: v["status"] for k, v in source_results.items()},
            },
            status=("ok" if overall_status == "ok" else ("error" if overall_status == "error" else "partial")),
            records_ingested_delta=0,
            bytes_ingested_delta=0,
            updated_utc=now_s,
        )

    result = {
        "schema_version": BACKFILL_SCHEMA_VERSION,
        "mode": "execute",
        "status": overall_status,
        "billable_blocked": billable_blocked,
        "now_utc": now_s,
        "now_local": to_st_johns_display(now_s),
        "start_utc": plan["start_utc"],
        "end_utc": plan["end_utc"],
        "days": days,
        "wn3_days": wn3_days,
        "max_workers": workers,
        "parallel_sources": run_parallel,
        "source_workers": effective_source_workers,
        "goes_night_only": bool(goes_night_only),
        "include_billable": include_billable,
        "gcp_project_configured": validated_project is not None,
        "max_cost_usd": f"{max_cost_dec:.6f}",
        "total_records_written": total_records,
        "total_bytes_used": total_bytes,
        "total_cost_usd_this_run": f"{total_cost:.6f}",
        "total_cost_usd_cumulative": f"{(persisted_spent + total_cost):.6f}",
        "wn3_plan_estimated_usd": plan["wn3_plan"]["estimated_total_usd"],
        "sources": source_results,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _assert_privacy_safe(result, forbidden_paths=forbidden_paths)
    return result


def _format_text(payload: Mapping[str, Any]) -> str:
    mode = payload.get("mode", "dry_run")
    lines = [
        f"Island of Newfoundland Archive Backfill ({mode})",
        f"  Window:          {payload['start_utc']} .. {payload['end_utc']} ({payload['days']}d)",
        f"  WN3 window:      -{payload['wn3_days']}d .. +15d daily 18Z",
        f"  Billable flag:   include_billable={payload['include_billable']} (gcp_project_configured={payload['gcp_project_configured']})",
        f"  Budget cap USD:  ${payload['max_cost_usd']}",
    ]
    if mode == "dry_run":
        lines.append(f"  WN3 quote USD:   ${payload['estimated_wn3_cost_usd']} (dry-run spend: $0.000000)")
    else:
        lines.append(f"  Status:          {payload['status']}")
        lines.append(f"  Records written: {payload['total_records_written']} | Bytes: {payload['total_bytes_used']}")
        lines.append(f"  Spend this run:  ${payload['total_cost_usd_this_run']} (cumulative: ${payload['total_cost_usd_cumulative']})")
    lines.append("  Sources:")
    for sid, info in payload["sources"].items():
        status = info.get("status", "unknown")
        extra = ""
        if "records_written" in info:
            extra = f" (records={info['records_written']}, bytes={info['bytes_used']}, cost=${info['cost_usd_used']})"
        elif "estimated_total_usd" in info:
            extra = f" (est=${info['estimated_total_usd']})"
        reason = f" [{info['reason']}]" if info.get("reason") else ""
        lines.append(f"    - {sid}: {status}{extra}{reason}")
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -B -m avalon.backfill_nl_year",
        description="Resumable Island of Newfoundland archive backfill orchestrator ($0 by default).",
    )
    parser.add_argument("--archive-dir", type=Path, default=None, help="Private local NLArchive directory.")
    parser.add_argument("--days", type=int, default=DEFAULT_BACKFILL_DAYS, help="Historical lookback days (default: 365).")
    parser.add_argument("--wn3-days", type=int, default=DEFAULT_WN3_DAYS, help="Past 18Z WN3 days (default: 14).")
    parser.add_argument("--sources", default="all", help="Comma-separated subset: context,truth,hrdps,gefs,wn3,all.")
    parser.add_argument("--include-billable", action="store_true", help="Allow billable WN3 Requester Pays step.")
    parser.add_argument("--gcp-project", default=None, help="Explicit GCP billing project ID for Requester Pays WN3.")
    parser.add_argument("--max-cost-usd", default=str(DEFAULT_MAX_COST_USD), help="Hard USD budget ceiling (default: 10.00).")
    parser.add_argument("--wn3-chunk-mode", choices=sorted(WN3_CHUNK_MODES.keys()), default="6-chunk")
    parser.add_argument("--wn3-fields", default="cloud4", help="WN3 fields preset ('cloud4', 'all8') or CSV.")
    parser.add_argument("--horizons-days-future", type=int, default=DEFAULT_HORIZONS_DAYS_FUTURE)
    parser.add_argument("--goes-max-hours", type=int, default=None)
    parser.add_argument("--hrdps-lead-hours", default=DEFAULT_HRDPS_LEAD_HOURS)
    parser.add_argument("--hrdps-max-runs", type=int, default=None)
    parser.add_argument("--gefs-cycle-hours", default="18")
    parser.add_argument("--gefs-leads", default="0,6,12,24")
    parser.add_argument("--gefs-fields", default="total_cloud_cover")
    parser.add_argument("--gefs-grid", default=GEFS_DEFAULT_GRID)
    parser.add_argument("--gefs-max-runs", type=int, default=None)
    parser.add_argument("--caspar-dir", type=Path, default=None)
    parser.add_argument("--now-utc", default=None, help="Optional deterministic RFC 3339 UTC timestamp.")
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_MAX_WORKERS,
        help=f"Bounded worker threads forwarded to grid ingestors (1..{MAX_WORKERS_LIMIT}, default: {DEFAULT_MAX_WORKERS}).",
    )
    parser.add_argument(
        "--sequential-sources",
        action="store_true",
        help="Run backfill sources one at a time. Legacy single-file archives always run this way.",
    )
    parser.add_argument(
        "--source-workers",
        type=int,
        default=None,
        help=f"Maximum concurrent source workers when parallel (1..{len(ALL_BACKFILL_SOURCES)}, default: auto).",
    )
    parser.add_argument(
        "--goes-night-only",
        action="store_true",
        help="Skip daytime GOES-19 hours (solar altitude > -6.0 deg at NL center).",
    )
    parser.add_argument("--no-resume", action="store_true", help="Ignore orchestrator and ingestor checkpoints.")
    parser.add_argument("--dry-run", action="store_true", help="Print plan & WN3 cost quote with zero network/writes.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        result = run_backfill(
            archive_dir=args.archive_dir,
            now_utc=args.now_utc,
            days=args.days,
            wn3_days=args.wn3_days,
            sources=args.sources,
            include_billable=args.include_billable,
            gcp_project=args.gcp_project,
            max_cost_usd=args.max_cost_usd,
            wn3_chunk_mode=args.wn3_chunk_mode,
            wn3_fields=args.wn3_fields,
            horizons_days_future=args.horizons_days_future,
            goes_max_hours=args.goes_max_hours,
            hrdps_lead_hours=args.hrdps_lead_hours,
            hrdps_max_runs=args.hrdps_max_runs,
            gefs_cycle_hours=_parse_csv_ints(args.gefs_cycle_hours, "gefs-cycle-hours"),
            gefs_leads=_parse_csv_ints(args.gefs_leads, "gefs-leads"),
            gefs_fields=tuple(t.strip() for t in args.gefs_fields.split(",") if t.strip()),
            gefs_grid=args.gefs_grid,
            gefs_max_runs=args.gefs_max_runs,
            caspar_dir=args.caspar_dir,
            dry_run=args.dry_run,
            resume=not args.no_resume,
            max_workers=args.workers,
            goes_night_only=bool(args.goes_night_only),
            parallel_sources=not args.sequential_sources,
            source_workers=args.source_workers,
        )
    except BackfillError as exc:
        err_payload = {"schema_version": BACKFILL_SCHEMA_VERSION, "status": "error", "code": exc.code, "message": exc.message}
        print(json.dumps(err_payload, indent=2) if args.json else f"ERROR [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2

    print(json.dumps(result, indent=2, sort_keys=True) if args.json else _format_text(result))
    if args.dry_run:
        return 0
    if result.get("billable_blocked"):
        return 2
    return 0 if result.get("status") in ("ok", "partial") else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
