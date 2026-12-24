"""Non-blocking app-open SyncManager & Island of Newfoundland inspect helpers (M7.5.1 / #908).

Coordinates debounced, resumable, append-only refreshes across the M7 provider
suite backed by ``NLArchive``:
- ``noaa-ovation`` (15 min)
- ``nl-context`` (Horizons / MRDEM 30 m / STJ / VIIRS / MODIS, 24 h)
- ``nl-truth`` (GOES-19 ABI & ECCC/GHCNh stations, 30 min)
- ``nl-hrdps`` (ECCC HRDPS 2.5 km, 6 h)
- ``nl-gefs`` (NOAA GEFS 31-member, 6 h)
- ``nl-wn3`` (Google WeatherNext 3 64-member, daily 18Z / 24 h, billable,
  strictly capped by default ``$10.00`` USD budget and skipped unless
  ``include_billable=True`` with remaining headroom)

Strict guarantees (ADR 0001 / ADR 0002 / ADR 0003):
- Never performs outbound network calls when ``offline_mode=True`` (default
  when ``ADVANCED_WEATHER_OFFLINE=1`` or ``auto_sync=False``).
- Read-only ``status()`` and ``inspect_island_point()`` never create files,
  directories, WAL sidecars, or SQLite mutations when the archive is absent.
- Per-provider exception isolation: one failing source marks only itself
  ``"error"`` while all other sources proceed and prior archive data stays
  intact (append-only, never purges past runs).
- Independent free source refresh adapters execute concurrently via a bounded
  ``ThreadPoolExecutor`` on per-source ``catalogs/<source>.sqlite`` archives
  (sequentially on single-file legacy ``catalog.sqlite`` archives) while
  coalescing concurrent refresh triggers and serializing billable WN3 runs.
- Privacy: ``status()``, ``trigger_refresh()``, and ``inspect_island_point()``
  never emit forbidden coordinate keys or local filesystem paths.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, time as dt_time, timedelta, timezone
from decimal import Decimal, InvalidOperation
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

from .nl_archive import (
    ARCHIVE_SCHEMA_VERSION,
    CATALOGS_DIRNAME,
    LEGACY_CATALOG_NAME,
    ArchiveIntegrityError,
    ArchiveValidationError,
    NLArchive,
    NL_ISLAND_BBOX,
    archive_exists,
    resolve_archive_dir,
)
from .nl_context_ingest import (
    HORIZONS_SOURCE,
    HRDEM_SOURCE,
    MODIS_SNOW_SOURCE,
    MRDEM_SOURCE,
    NL_ANCHORS,
    OVATION_SOURCE,
    STJ_SOURCE,
    VIIRS_SOURCE,
    ContextIngestError,
    compute_island_horizon,
    load_anchor_ephemeris,
    nearest_nl_anchor,
)
from .nl_gefs_ingest import GEFS_SOURCE_ID
from .nl_hrdps_ingest import (
    HRDPS_DYNAMICAL_START_DT,
    HRDPS_GAP_REASON_PRE_DYNAMICAL,
    HRDPS_SOURCE_ID,
)
from .nl_truth_ingest import (
    ECCC_SOURCE_ID,
    GHCNH_SOURCE_ID,
    GOES19_SOURCE_ID,
    STATION_RECORD_TYPE,
)
from .nl_wn3_ingest import (
    DEFAULT_MAX_COST_USD,
    EXPERIMENTAL_DISCLAIMER,
    SOURCE_ID as WN3_SOURCE_ID,
    classify_adr0003_tier,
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

SYNC_STATUS_SCHEMA_VERSION = "avalon-sync-status/v1"
INSPECT_SCHEMA_VERSION = "avalon-nl-inspect/v1"
ST_JOHNS_TZ = ZoneInfo(DISPLAY_TIMEZONE)

DEFAULT_INSPECT_PAST_DAYS = 366
DEFAULT_INSPECT_FUTURE_DAYS = 16
DEFAULT_WN3_BUDGET_CAP_USD = Decimal(str(DEFAULT_MAX_COST_USD))

MAX_CONCURRENT_FREE_SOURCES = 4

_DATE_LOCAL_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ABS_PATH_RE = re.compile(r"(?:/Users/|/home/|/tmp/|/var/|/private/|/opt/|[A-Za-z]:\\)[^\s'\"]+")
_SQLITE_PATH_RE = re.compile(
    r"(?i)(?:catalogs[/\\])?[A-Za-z0-9._-]+\.sqlite(?:-(?:wal|shm|journal)|\.legacy-bak)?"
)
_RAW_COORD_RE = re.compile(r"[+-]?\d{1,3}\.\d{3,}\s*,\s*[+-]?\d{1,3}\.\d{3,}")
_TOKEN_RE = re.compile(r"(?i)(?:bearer\s+|token[=:]\s*|api[_-]?key[=:]\s*|ya29\.)[A-Za-z0-9._\-+/=]{6,}")

# Public airport coordinates (Canada) used solely for ephemeral nearest-station
# lookup inside inspect_island_point(). Never returned in API responses.
_PUBLIC_STATION_COORDS: dict[str, tuple[float, float]] = {
    "CYYT": (47.6186, -52.7519),
    "CYQX": (48.9369, -54.5681),
    "CYDF": (49.2108, -57.3914),
    "CYJT": (48.5442, -58.5500),
    "CYAY": (51.3919, -56.0831),
}

_HORIZONS_INSPECT_TARGETS: tuple[str, ...] = ("sun", "moon", "jupiter", "saturn", "mars", "venus")


class SyncValidationError(ValueError):
    """Structured error raised for invalid sync/inspect inputs."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class SyncSourceSpec:
    """Registered provider source group managed by ``SyncManager``."""

    source_id: str
    archive_sources: tuple[str, ...]
    cadence_seconds: int
    billable: bool = False
    aliases: tuple[str, ...] = ()
    description: str = ""


DEFAULT_SOURCE_SPECS: tuple[SyncSourceSpec, ...] = (
    SyncSourceSpec(
        source_id="noaa-ovation",
        archive_sources=(OVATION_SOURCE,),
        cadence_seconds=15 * 60,
        billable=False,
        aliases=(OVATION_SOURCE,),
        description="NOAA SWPC OVATION aurora oval (15 min cadence)",
    ),
    SyncSourceSpec(
        source_id="nl-context",
        archive_sources=(
            HORIZONS_SOURCE,
            MRDEM_SOURCE,
            STJ_SOURCE,
            VIIRS_SOURCE,
            MODIS_SNOW_SOURCE,
        ),
        cadence_seconds=24 * 60 * 60,
        billable=False,
        aliases=(HORIZONS_SOURCE, MRDEM_SOURCE, STJ_SOURCE, VIIRS_SOURCE, MODIS_SNOW_SOURCE),
        description="NL context layers: Horizons, MRDEM 30m, STJ, VIIRS, MODIS (24 h cadence)",
    ),
    SyncSourceSpec(
        source_id="nl-truth",
        archive_sources=(GOES19_SOURCE_ID, ECCC_SOURCE_ID, GHCNH_SOURCE_ID),
        cadence_seconds=30 * 60,
        billable=False,
        aliases=(GOES19_SOURCE_ID, ECCC_SOURCE_ID, "eccc-stations", GHCNH_SOURCE_ID),
        description="GOES-19 ABI cloud truth and ECCC/GHCNh station obs (30 min cadence)",
    ),
    SyncSourceSpec(
        source_id="nl-hrdps",
        archive_sources=(HRDPS_SOURCE_ID,),
        cadence_seconds=6 * 60 * 60,
        billable=False,
        aliases=(HRDPS_SOURCE_ID,),
        description="ECCC HRDPS 2.5 km deterministic forecast (6 h cadence)",
    ),
    SyncSourceSpec(
        source_id="nl-gefs",
        archive_sources=(GEFS_SOURCE_ID,),
        cadence_seconds=6 * 60 * 60,
        billable=False,
        aliases=(GEFS_SOURCE_ID, "noaa-gefs"),
        description="NOAA GEFS v12 31-member ensemble (6 h cadence)",
    ),
    SyncSourceSpec(
        source_id="nl-wn3",
        archive_sources=(WN3_SOURCE_ID,),
        cadence_seconds=24 * 60 * 60,
        billable=True,
        aliases=(WN3_SOURCE_ID,),
        description="Google WeatherNext 3 64-member daily 18Z (24 h cadence, billable Requester Pays)",
    ),
)

_SOURCE_ORDER: tuple[str, ...] = tuple(spec.source_id for spec in DEFAULT_SOURCE_SPECS)
_SPEC_BY_ID: dict[str, SyncSourceSpec] = {spec.source_id: spec for spec in DEFAULT_SOURCE_SPECS}
_ALIAS_TO_ID: dict[str, str] = {}
for _spec in DEFAULT_SOURCE_SPECS:
    _ALIAS_TO_ID[_spec.source_id] = _spec.source_id
    for _alias in _spec.aliases:
        _ALIAS_TO_ID[_alias] = _spec.source_id

SyncAdapterFn = Callable[[NLArchive, str, bool, Decimal], Mapping[str, Any]]


@dataclass
class _SourceRuntimeState:
    state: str = "idle"
    last_checked_utc: str | None = None
    last_success_utc: str | None = None
    latest_run_utc: str | None = None
    valid_min_utc: str | None = None
    valid_max_utc: str | None = None
    records_added: int = 0
    bytes_used: int = 0
    error: str | None = None


@dataclass
class _PendingRequest:
    force: bool = False
    include_billable: bool = False


def _to_decimal(value: Any, fallback: Decimal = Decimal("0")) -> Decimal:
    if value is None or isinstance(value, bool):
        return fallback
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return fallback
    if not dec.is_finite() or dec < 0:
        return fallback
    return dec


def _sanitize_error_text(raw: Any, archive_dir: Path | None = None) -> str:
    text = str(raw).strip() if raw is not None else "unknown_error"
    if not text:
        return "unknown_error"
    if archive_dir is not None:
        text = text.replace(str(archive_dir), "<archive>")
    home = str(Path.home())
    if home:
        text = text.replace(home, "<home>")
    text = _SQLITE_PATH_RE.sub("<catalog>", text)
    text = _ABS_PATH_RE.sub("<path>", text)
    text = _RAW_COORD_RE.sub("<redacted>", text)
    text = _TOKEN_RE.sub("<redacted>", text)
    return text[:240]


def _assert_privacy_safe(obj: Any, forbidden_paths: Sequence[str], path: str = "") -> None:
    if type(obj) is dict:
        for k, v in obj.items():
            if isinstance(k, str) and k.lower() in FORBIDDEN_COORDINATE_KEYS:
                raise SyncValidationError(
                    "privacy_violation",
                    f"Forbidden coordinate key '{path}{k}' blocked from API response.",
                )
            _assert_privacy_safe(v, forbidden_paths, f"{path}{k}.")
    elif type(obj) in (list, tuple):
        for idx, item in enumerate(obj):
            _assert_privacy_safe(item, forbidden_paths, f"{path}[{idx}].")
    elif isinstance(obj, str):
        for fp in forbidden_paths:
            if fp and fp in obj:
                raise SyncValidationError(
                    "privacy_violation",
                    f"Local filesystem path leaked at '{path}'.",
                )
        if _SQLITE_PATH_RE.search(obj):
            raise SyncValidationError(
                "privacy_violation",
                f"Archive database filename leaked at '{path}'.",
            )


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _nearest_station_id(lat: float, lon: float) -> tuple[str, float]:
    best_id = "CYYT"
    best_dist = math.inf
    for stn_id in sorted(_PUBLIC_STATION_COORDS):
        slat, slon = _PUBLIC_STATION_COORDS[stn_id]
        d = _haversine_km(lat, lon, slat, slon)
        if d < best_dist:
            best_dist = d
            best_id = stn_id
    return best_id, round(best_dist, 2)


def _parse_optional_utc(value: Any, label: str) -> datetime | None:
    if value is None:
        return None
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise SyncValidationError("invalid_timestamp", f"{label}: {exc.message}") from exc


def _resolve_requested_sources(sources: Sequence[str] | None) -> list[str]:
    if sources is None:
        return list(_SOURCE_ORDER)
    if isinstance(sources, (str, bytes)) or not isinstance(sources, Sequence):
        raise SyncValidationError("invalid_sources", "'sources' must be a list of registered source IDs.")
    resolved: list[str] = []
    seen: set[str] = set()
    for raw in sources:
        if type(raw) is not str or raw not in _ALIAS_TO_ID:
            raise SyncValidationError(
                "unknown_source",
                f"Unknown sync source '{raw}'. Valid: {', '.join(_SOURCE_ORDER)}.",
            )
        canonical = _ALIAS_TO_ID[raw]
        if canonical not in seen:
            seen.add(canonical)
            resolved.append(canonical)
    return resolved


def _extract_adapter_metrics(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {
            "status": "ok",
            "records_added": 0,
            "bytes_used": 0,
            "latest_run_utc": None,
            "valid_min_utc": None,
            "valid_max_utc": None,
            "cost_usd_used": Decimal("0"),
            "error": None,
        }
    records = 0
    for key in ("records_added", "slices_written", "total_written", "total_records_ingested", "records_ingested"):
        val = raw.get(key)
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            records = max(records, val)

    bytes_used = 0
    for key in ("bytes_used", "bytes_written", "bytes_fetched", "total_bytes_ingested", "bytes_ingested"):
        val = raw.get(key)
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            bytes_used = max(bytes_used, val)

    budget_block = raw.get("budget")
    cost_used = _to_decimal(raw.get("cost_usd_used"))
    if isinstance(budget_block, Mapping):
        b_bytes = budget_block.get("bytes_used")
        if isinstance(b_bytes, int) and not isinstance(b_bytes, bool) and b_bytes >= 0:
            bytes_used = max(bytes_used, b_bytes)
        cost_used = max(cost_used, _to_decimal(budget_block.get("cost_usd_used")))

    raw_status = str(raw.get("status") or "ok").lower()
    err_val = raw.get("error")
    if err_val is None and raw_status in ("error", "failed", "blocked"):
        err_val = raw.get("reason") or raw.get("message") or ("blocked" if raw_status == "blocked" else "adapter_error")
    return {
        "status": raw_status,
        "records_added": records,
        "bytes_used": bytes_used,
        "latest_run_utc": raw.get("latest_run_utc") if isinstance(raw.get("latest_run_utc"), str) else None,
        "valid_min_utc": raw.get("valid_min_utc") if isinstance(raw.get("valid_min_utc"), str) else None,
        "valid_max_utc": raw.get("valid_max_utc") if isinstance(raw.get("valid_max_utc"), str) else None,
        "cost_usd_used": cost_used,
        "error": str(err_val) if err_val is not None else None,
    }


def _summarize_ensemble_values(values: list[float | None]) -> dict[str, Any]:
    finite = sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    missing = len(values) - len(finite)
    if not finite:
        return {
            "min": None,
            "p10": None,
            "median": None,
            "p90": None,
            "max": None,
            "mean": None,
            "available_count": 0,
            "missing_count": missing,
        }

    def _pct(p: float) -> float:
        idx = (len(finite) - 1) * p
        lo = int(math.floor(idx))
        hi = int(math.ceil(idx))
        if lo == hi:
            return round(finite[lo], 4)
        frac = idx - lo
        return round(finite[lo] * (1.0 - frac) + finite[hi] * frac, 4)

    return {
        "min": round(finite[0], 4),
        "p10": _pct(0.10),
        "median": _pct(0.50),
        "p90": _pct(0.90),
        "max": round(finite[-1], 4),
        "mean": round(sum(finite) / len(finite), 4),
        "available_count": len(finite),
        "missing_count": missing,
    }


class _SyncWriteArchive(NLArchive):
    """Write handle whose close only checkpoints the source DBs it wrote.

    ``NLArchive.close()`` checkpoints every per-source DB, so it would wait on
    the write lock of an unrelated source that a backfill is writing.
    """

    def checkpoint(self, source: str | None = None) -> None:
        if source is not None or self.layout == "legacy":
            super().checkpoint(source)
            return
        for written in sorted(self._initialized_sources):
            super().checkpoint(written)


class SyncManager:
    """Thread-safe, non-blocking refresh coordinator backed by ``NLArchive``."""

    def __init__(
        self,
        archive_dir: str | Path | None = None,
        *,
        auto_sync: bool = False,
        offline_mode: bool | None = None,
        adapters: Mapping[str, SyncAdapterFn] | None = None,
        cadences: Mapping[str, int] | None = None,
        wn3_budget_usd: Decimal | float | str = DEFAULT_WN3_BUDGET_CAP_USD,
        wn3_transport: Any | None = None,
        gcp_project: str | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.archive_dir = resolve_archive_dir(archive_dir)
        env_offline = os.environ.get("ADVANCED_WEATHER_OFFLINE") == "1"
        self.auto_sync_enabled = bool(auto_sync) and not env_offline
        if offline_mode is None:
            self.offline_mode = env_offline or not self.auto_sync_enabled
        else:
            self.offline_mode = bool(offline_mode) or env_offline

        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self._wn3_budget_cap = _to_decimal(wn3_budget_usd, DEFAULT_WN3_BUDGET_CAP_USD)
        self._wn3_transport = wn3_transport
        raw_gcp_project = gcp_project if gcp_project is not None else os.environ.get("ADVANCED_WEATHER_GCP_PROJECT")
        self._gcp_project: str | None = (
            raw_gcp_project.strip() or None
            if isinstance(raw_gcp_project, str)
            else None
        )

        self._cadences: dict[str, int] = {spec.source_id: spec.cadence_seconds for spec in DEFAULT_SOURCE_SPECS}
        if cadences:
            for key, val in cadences.items():
                canonical = _ALIAS_TO_ID.get(key)
                if canonical is None:
                    raise SyncValidationError("unknown_source", f"Unknown cadence source '{key}'.")
                if type(val) is not int or val < 0:
                    raise SyncValidationError("invalid_cadence", f"Cadence for '{key}' must be a non-negative int.")
                self._cadences[canonical] = val

        self._custom_adapters: dict[str, SyncAdapterFn] = {}
        if adapters:
            for key, fn in adapters.items():
                canonical = _ALIAS_TO_ID.get(key)
                if canonical is None:
                    raise SyncValidationError("unknown_source", f"Unknown adapter source '{key}'.")
                self._custom_adapters[canonical] = fn

        self._lock = threading.Lock()
        self._states: dict[str, _SourceRuntimeState] = {
            spec.source_id: _SourceRuntimeState(state="offline" if self.offline_mode else "idle")
            for spec in DEFAULT_SOURCE_SPECS
        }
        self._pending: dict[str, _PendingRequest] = {}
        self._worker: threading.Thread | None = None
        self._worker_running = False
        self._stop_event = threading.Event()
        self._last_checked_utc: str | None = None
        self._wn3_spent_usd = Decimal("0")
        self._hydrated_budget = False

    def _forbidden_paths(self) -> list[str]:
        return [str(self.archive_dir), str(Path.home())]

    def _now_dt(self) -> datetime:
        dt = self._now_fn()
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    def _db_exists(self) -> bool:
        return archive_exists(self.archive_dir)

    def _read_archive_snapshot(self, now_s: str) -> tuple[bool, dict[str, Any] | None]:
        if not self._db_exists():
            return False, None
        try:
            with NLArchive(self.archive_dir, read_only=True) as arc:
                summary = arc.coverage_summary(now_utc=now_s)
                cp_wn3 = arc.get_sync_checkpoint(WN3_SOURCE_ID)
                if cp_wn3 is not None and not self._hydrated_budget:
                    spent = _to_decimal((cp_wn3.cursor or {}).get("wn3_spent_usd"))
                    with self._lock:
                        if not self._hydrated_budget:
                            self._wn3_spent_usd = max(self._wn3_spent_usd, spent)
                            self._hydrated_budget = True
                return True, summary
        except (OSError, sqlite3.Error, ArchiveIntegrityError, ArchiveValidationError):
            return False, None

    def _default_adapter(
        self,
        archive: NLArchive,
        source_id: str,
        now_s: str,
        include_billable: bool,
        remaining_budget_usd: Decimal,
    ) -> Mapping[str, Any]:
        now_dt = parse_rfc3339_instant(now_s, "now_utc")
        if source_id == "noaa-ovation":
            from . import nl_context_ingest

            return nl_context_ingest.sync_once(
                archive,
                sources=(OVATION_SOURCE,),
                offline=False,
                now_utc=now_s,
            )
        if source_id == "nl-context":
            from . import nl_context_ingest

            return nl_context_ingest.sync_once(
                archive,
                sources=(
                    HORIZONS_SOURCE,
                    MRDEM_SOURCE,
                    STJ_SOURCE,
                    VIIRS_SOURCE,
                    MODIS_SNOW_SOURCE,
                ),
                offline=False,
                now_utc=now_s,
            )
        if source_id == "nl-truth":
            from . import nl_truth_ingest

            start_s = _format_utc(now_dt - timedelta(hours=6))
            return nl_truth_ingest.sync_once(
                archive,
                start_utc=start_s,
                end_utc=now_s,
                # Station obs first: slow GOES-19 granules must not delay them.
                sources=(ECCC_SOURCE_ID, GOES19_SOURCE_ID),
                now_utc=now_s,
            )
        if source_id == "nl-hrdps":
            from . import nl_hrdps_ingest

            start_s = _format_utc(now_dt - timedelta(hours=24))
            return nl_hrdps_ingest.sync_once(
                archive,
                start_utc=start_s,
                end_utc=now_s,
                now_utc=now_s,
            )
        if source_id == "nl-gefs":
            from . import nl_gefs_ingest

            start_s = _format_utc(now_dt - timedelta(hours=24))
            return nl_gefs_ingest.sync_once(
                archive,
                start_utc=start_s,
                end_utc=now_s,
                now_utc=now_s,
            )
        if source_id == "nl-wn3":
            if not include_billable:
                return {"status": "skipped_billable", "slices_written": 0, "bytes_used": 0}
            if remaining_budget_usd <= Decimal("0"):
                return {"status": "skipped_budget", "slices_written": 0, "bytes_used": 0}
            if self.offline_mode:
                return {"status": "offline", "slices_written": 0, "bytes_used": 0}
            from . import nl_wn3_ingest

            if self._wn3_transport is not None:
                return nl_wn3_ingest.sync_once(
                    archive,
                    transport=self._wn3_transport,
                    now_utc=now_s,
                    max_cost_usd=remaining_budget_usd,
                    dry_run=False,
                )
            if not self._gcp_project:
                return {
                    "status": "blocked",
                    "reason": "gcp_project_required",
                    "message": "Set gcp_project or ADVANCED_WEATHER_GCP_PROJECT for live WeatherNext 3 sync.",
                    "slices_written": 0,
                    "bytes_used": 0,
                }
            try:
                project = nl_wn3_ingest.validate_gcp_project(self._gcp_project)
                with nl_wn3_ingest.GCSRangeTransport(gcp_project=project) as transport:
                    return nl_wn3_ingest.sync_once(
                        archive,
                        transport=transport,
                        now_utc=now_s,
                        max_cost_usd=remaining_budget_usd,
                        dry_run=False,
                    )
            except nl_wn3_ingest.WN3IngestError as exc:
                return {
                    "status": "blocked",
                    "reason": exc.code,
                    "message": _sanitize_error_text(exc.message, self.archive_dir),
                    "slices_written": 0,
                    "bytes_used": 0,
                }
        raise SyncValidationError("unknown_source", f"No adapter registered for '{source_id}'.")

    def _run_source_once(self, source_id: str, req: _PendingRequest) -> None:
        spec = _SPEC_BY_ID[source_id]
        now_dt = self._now_dt()
        now_s = _format_utc(now_dt)
        cadence_s = self._cadences[source_id]

        with self._lock:
            rt = self._states[source_id]
            rt.last_checked_utc = now_s
            self._last_checked_utc = now_s

            # Per-provider debounce check (skipped when force=True).
            if not req.force and rt.last_success_utc is not None:
                prev_dt = parse_rfc3339_instant(rt.last_success_utc, "last_success_utc")
                if (now_dt - prev_dt).total_seconds() < cadence_s:
                    rt.state = "up_to_date"
                    return

            # Billable gating & strict budget ceiling for WeatherNext 3.
            if spec.billable:
                if not req.include_billable:
                    rt.state = "skipped_billable"
                    rt.error = None
                    return
                remaining = self._wn3_budget_cap - self._wn3_spent_usd
                if remaining <= Decimal("0"):
                    rt.state = "skipped_budget"
                    rt.error = "wn3_budget_exhausted"
                    return
            else:
                remaining = Decimal("0")

            rt.state = "syncing"
            rt.error = None

        try:
            with _SyncWriteArchive(self.archive_dir, now_fn=lambda: now_s) as archive:
                # Hydrate persisted WN3 budget spend before executing billable adapter.
                if spec.billable:
                    cp_wn3 = archive.get_sync_checkpoint(WN3_SOURCE_ID)
                    if cp_wn3 is not None:
                        persisted = _to_decimal((cp_wn3.cursor or {}).get("wn3_spent_usd"))
                        with self._lock:
                            self._wn3_spent_usd = max(self._wn3_spent_usd, persisted)
                            self._hydrated_budget = True
                            remaining = self._wn3_budget_cap - self._wn3_spent_usd
                            if remaining <= Decimal("0"):
                                self._states[source_id].state = "skipped_budget"
                                self._states[source_id].error = "wn3_budget_exhausted"
                                return

                adapter = self._custom_adapters.get(source_id)
                if adapter is not None:
                    raw_result = adapter(archive, now_s, req.include_billable, remaining)
                else:
                    raw_result = self._default_adapter(archive, source_id, now_s, req.include_billable, remaining)

                metrics = _extract_adapter_metrics(raw_result)
                if spec.billable and metrics["cost_usd_used"] > Decimal("0"):
                    with self._lock:
                        self._wn3_spent_usd += metrics["cost_usd_used"]
                        new_spent = self._wn3_spent_usd
                    archive.update_sync_checkpoint(
                        WN3_SOURCE_ID,
                        last_run_utc=metrics["latest_run_utc"] or now_s,
                        last_success_utc=(now_s if metrics["status"] in ("ok", "partial") else None),
                        cursor={"wn3_spent_usd": f"{new_spent:.6f}"},
                        status=("ok" if metrics["status"] in ("ok", "dry_run") else "partial" if metrics["status"] == "partial" else "error"),
                        records_ingested_delta=metrics["records_added"],
                        bytes_ingested_delta=metrics["bytes_used"],
                        updated_utc=now_s,
                    )

            with self._lock:
                rt = self._states[source_id]
                rt.records_added += metrics["records_added"]
                rt.bytes_used += metrics["bytes_used"]
                if metrics["latest_run_utc"]:
                    rt.latest_run_utc = metrics["latest_run_utc"]
                if metrics["valid_min_utc"]:
                    rt.valid_min_utc = (
                        min(rt.valid_min_utc, metrics["valid_min_utc"])
                        if rt.valid_min_utc
                        else metrics["valid_min_utc"]
                    )
                if metrics["valid_max_utc"]:
                    rt.valid_max_utc = (
                        max(rt.valid_max_utc, metrics["valid_max_utc"])
                        if rt.valid_max_utc
                        else metrics["valid_max_utc"]
                    )
                if metrics["status"] == "skipped_billable":
                    rt.state = "skipped_billable"
                    rt.error = None
                elif metrics["status"] == "skipped_budget":
                    rt.state = "skipped_budget"
                    rt.error = "wn3_budget_exhausted"
                elif metrics["status"] == "blocked":
                    rt.state = "skipped_billable" if spec.billable else "idle"
                    rt.error = _sanitize_error_text(metrics["error"] or "blocked", self.archive_dir)
                elif metrics["status"] in ("error", "failed"):
                    rt.state = "error"
                    rt.error = _sanitize_error_text(metrics["error"] or "adapter_error", self.archive_dir)
                else:
                    rt.state = "up_to_date"
                    rt.last_success_utc = now_s
                    rt.error = None
        except Exception as exc:  # noqa: BLE001 - isolate per-provider failure
            sanitized = _sanitize_error_text(f"{type(exc).__name__}: {exc}", self.archive_dir)
            with self._lock:
                rt = self._states[source_id]
                rt.state = "error"
                rt.error = sanitized
            try:
                if self._db_exists():
                    with _SyncWriteArchive(self.archive_dir, now_fn=lambda: now_s) as archive:
                        archive.update_sync_checkpoint(
                            spec.archive_sources[0],
                            status="error",
                            error_code=type(exc).__name__[:64],
                            error_message=sanitized,
                            updated_utc=now_s,
                        )
            except Exception:  # noqa: BLE001 - never mask original failure isolation
                pass

    def _is_legacy_layout(self) -> bool:
        if not (self.archive_dir / LEGACY_CATALOG_NAME).is_file():
            return False
        catalogs_dir = self.archive_dir / CATALOGS_DIRNAME
        if not catalogs_dir.is_dir():
            return True
        for entry in catalogs_dir.iterdir():
            if not entry.name.startswith(".") and entry.is_file() and entry.suffix == ".sqlite":
                return False
        return True

    def _run_source_isolated(self, source_id: str, req: _PendingRequest) -> None:
        """Run one dequeued source; skip it after ``stop()`` and never raise."""
        if self._stop_event.is_set():
            return
        try:
            self._run_source_once(source_id, req)
        except Exception as exc:  # noqa: BLE001 - surface unexpected faults per source
            with self._lock:
                rt = self._states[source_id]
                rt.state = "error"
                rt.error = _sanitize_error_text(f"{type(exc).__name__}: {exc}", self.archive_dir)

    def _drain_pending(self) -> None:
        released = False
        try:
            while not self._stop_event.is_set():
                free_batch: list[tuple[str, _PendingRequest]] = []
                billable_item: tuple[str, _PendingRequest] | None = None
                with self._lock:
                    for sid in _SOURCE_ORDER:
                        if sid not in self._pending:
                            continue
                        if not _SPEC_BY_ID[sid].billable:
                            free_batch.append((sid, self._pending.pop(sid)))
                    if not free_batch:
                        for sid in _SOURCE_ORDER:
                            if sid in self._pending:
                                billable_item = (sid, self._pending.pop(sid))
                                break
                    if not free_batch and billable_item is None:
                        self._worker_running = False
                        released = True
                        return

                if free_batch:
                    if len(free_batch) == 1 or self._is_legacy_layout():
                        for sid, req in free_batch:
                            self._run_source_isolated(sid, req)
                    else:
                        with ThreadPoolExecutor(
                            max_workers=min(MAX_CONCURRENT_FREE_SOURCES, len(free_batch)),
                            thread_name_prefix="avalon-sync-src",
                        ) as pool:
                            for sid, req in free_batch:
                                pool.submit(self._run_source_isolated, sid, req)
                elif billable_item is not None:
                    self._run_source_isolated(billable_item[0], billable_item[1])
        finally:
            # After a normal release a new worker may already own the flag, so
            # clearing it again would allow two workers (and two WN3 runs).
            if not released:
                with self._lock:
                    self._worker_running = False

    def trigger_refresh(
        self,
        *,
        sources: Sequence[str] | None = None,
        force: bool = False,
        include_billable: bool = False,
        background: bool = True,
    ) -> dict[str, Any]:
        """Trigger a debounced, non-blocking refresh across selected sources.

        Returns immediately with ``status="offline"`` and zero network calls
        when ``offline_mode=True``. Concurrent triggers coalesce into a single
        worker thread.
        """
        if type(force) is not bool:
            raise SyncValidationError("invalid_flag", "'force' must be a boolean.")
        if type(include_billable) is not bool:
            raise SyncValidationError("invalid_flag", "'include_billable' must be a boolean.")
        target_ids = _resolve_requested_sources(sources)

        if self.offline_mode:
            payload = {
                "schema_version": SYNC_STATUS_SCHEMA_VERSION,
                "status": "offline",
                "started": False,
                "offline_mode": True,
                "queued_sources": [],
                "reason": "offline_mode",
                "overall_state": "offline",
                "display_timezone": DISPLAY_TIMEZONE,
                "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
            }
            _assert_privacy_safe(payload, self._forbidden_paths())
            return payload

        if not background:
            with self._lock:
                for sid in target_ids:
                    prev = self._pending.get(sid)
                    if prev is None:
                        self._pending[sid] = _PendingRequest(force=force, include_billable=include_billable)
                    else:
                        prev.force = prev.force or force
                        prev.include_billable = prev.include_billable or include_billable
                already = self._worker_running
                if not already:
                    self._worker_running = True
            if already:
                self.wait_idle(timeout=10.0)
            else:
                self._drain_pending()
            snap = self.status()
            payload = {
                "schema_version": SYNC_STATUS_SCHEMA_VERSION,
                "status": "completed",
                "started": not already,
                "offline_mode": False,
                "queued_sources": target_ids,
                "overall_state": snap["overall_state"],
                "sync_status": snap,
                "display_timezone": DISPLAY_TIMEZONE,
                "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
            }
            _assert_privacy_safe(payload, self._forbidden_paths())
            return payload

        with self._lock:
            for sid in target_ids:
                prev = self._pending.get(sid)
                if prev is None:
                    self._pending[sid] = _PendingRequest(force=force, include_billable=include_billable)
                else:
                    prev.force = prev.force or force
                    prev.include_billable = prev.include_billable or include_billable
            if self._worker_running:
                return {
                    "schema_version": SYNC_STATUS_SCHEMA_VERSION,
                    "status": "already_syncing",
                    "started": False,
                    "offline_mode": False,
                    "queued_sources": sorted(self._pending.keys()),
                    "overall_state": "syncing",
                    "display_timezone": DISPLAY_TIMEZONE,
                    "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                    "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
                }
            self._worker_running = True
            thread = threading.Thread(target=self._drain_pending, name="avalon-sync-worker", daemon=True)
            self._worker = thread
            thread.start()

        payload = {
            "schema_version": SYNC_STATUS_SCHEMA_VERSION,
            "status": "started",
            "started": True,
            "offline_mode": False,
            "queued_sources": target_ids,
            "overall_state": "syncing",
            "display_timezone": DISPLAY_TIMEZONE,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
        _assert_privacy_safe(payload, self._forbidden_paths())
        return payload

    def start_auto_sync(self) -> None:
        """Start a non-blocking app-open refresh only when explicitly enabled."""
        if self.auto_sync_enabled and not self.offline_mode:
            self.trigger_refresh(force=False, include_billable=False, background=True)

    def wait_idle(self, timeout: float = 5.0) -> bool:
        """Wait for the active background worker (if any) to become idle."""
        with self._lock:
            thread = self._worker
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        with self._lock:
            return not self._worker_running

    def stop(self, timeout: float = 2.0) -> None:
        """Signal the worker to stop cleanly and join within ``timeout``."""
        self._stop_event.set()
        self.wait_idle(timeout=timeout)

    def status(self, *, now_utc: str | None = None) -> dict[str, Any]:
        """Return a strictly read-only, privacy-safe freshness and sync status dict."""
        now_dt = _parse_optional_utc(now_utc, "now_utc") or self._now_dt()
        now_s = _format_utc(now_dt)
        archive_available, coverage_summary = self._read_archive_snapshot(now_s)
        cov_sources = (coverage_summary or {}).get("sources") or {}

        with self._lock:
            worker_running = self._worker_running
            last_checked = self._last_checked_utc
            spent = self._wn3_spent_usd
            remaining = max(Decimal("0"), self._wn3_budget_cap - spent)
            sources_out: list[dict[str, Any]] = []
            any_error = False
            any_success = False

            for spec in DEFAULT_SOURCE_SPECS:
                rt = self._states[spec.source_id]
                agg_min_valid: str | None = rt.valid_min_utc
                agg_max_valid: str | None = rt.valid_max_utc
                agg_latest_run: str | None = rt.latest_run_utc
                for arc_src in spec.archive_sources:
                    c = cov_sources.get(arc_src)
                    if not isinstance(c, Mapping):
                        continue
                    c_min = c.get("min_valid_utc")
                    c_max = c.get("max_valid_utc")
                    c_run = c.get("latest_run_utc")
                    if isinstance(c_min, str):
                        agg_min_valid = min(agg_min_valid, c_min) if agg_min_valid else c_min
                    if isinstance(c_max, str):
                        agg_max_valid = max(agg_max_valid, c_max) if agg_max_valid else c_max
                    if isinstance(c_run, str):
                        agg_latest_run = max(agg_latest_run, c_run) if agg_latest_run else c_run

                eff_state = rt.state
                if self.offline_mode and eff_state == "idle":
                    eff_state = "offline"
                if eff_state == "error":
                    any_error = True
                if eff_state == "up_to_date":
                    any_success = True

                sources_out.append({
                    "source_id": spec.source_id,
                    "archive_sources": list(spec.archive_sources),
                    "cadence_seconds": self._cadences[spec.source_id],
                    "state": eff_state,
                    "last_checked_utc": rt.last_checked_utc,
                    "last_checked_local": to_st_johns_display(rt.last_checked_utc) if rt.last_checked_utc else None,
                    "last_success_utc": rt.last_success_utc,
                    "last_success_local": to_st_johns_display(rt.last_success_utc) if rt.last_success_utc else None,
                    "latest_run_utc": agg_latest_run,
                    "latest_run_local": to_st_johns_display(agg_latest_run) if agg_latest_run else None,
                    "valid_span": {
                        "min_valid_utc": agg_min_valid,
                        "min_valid_local": to_st_johns_display(agg_min_valid) if agg_min_valid else None,
                        "max_valid_utc": agg_max_valid,
                        "max_valid_local": to_st_johns_display(agg_max_valid) if agg_max_valid else None,
                    },
                    "records_added": rt.records_added,
                    "bytes_used": rt.bytes_used,
                    "error": rt.error,
                    "billable": spec.billable,
                })

        if self.offline_mode:
            overall_state = "offline"
        elif worker_running:
            overall_state = "syncing"
        elif any_error:
            overall_state = "degraded"
        elif any_success:
            overall_state = "up_to_date"
        else:
            overall_state = "idle"

        catalog_layout = (coverage_summary or {}).get("catalog_layout")
        payload: dict[str, Any] = {
            "schema_version": SYNC_STATUS_SCHEMA_VERSION,
            "auto_sync_enabled": self.auto_sync_enabled,
            "offline_mode": self.offline_mode,
            "archive_available": archive_available,
            "catalog_layout": catalog_layout,
            "overall_state": overall_state,
            "last_checked_utc": last_checked,
            "last_checked_local": to_st_johns_display(last_checked) if last_checked else None,
            "display_timezone": DISPLAY_TIMEZONE,
            "sources": sources_out,
            "budget": {
                "wn3_cap_usd": f"{self._wn3_budget_cap:.2f}",
                "wn3_spent_usd": f"{spent:.6f}",
                "wn3_remaining_usd": f"{remaining:.6f}",
                "wn3_headroom": remaining > Decimal("0"),
            },
            "coverage_summary": coverage_summary,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
        _assert_privacy_safe(payload, self._forbidden_paths())
        return payload

    # ------------------------------------------------------------------
    # Read-only Island of Newfoundland point & date-scrubbing query (#909)
    # ------------------------------------------------------------------

    def inspect_island_point(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Read-only nearest-cell archive query for an Island of Newfoundland point.

        Accepts ephemeral ``lat``/``lon`` (or public ``anchor_id``) solely for
        nearest-cell lookup and NEVER echoes raw coordinates or local paths back.
        """
        if type(payload) is not dict:
            raise SyncValidationError("invalid_type", "Inspect request body must be a JSON object.")

        allowed_keys = {
            "lat",
            "lon",
            "anchor_id",
            "valid_utc",
            "date_local",
            "decision_cutoff_utc",
            "now_utc",
        }
        extra = sorted(set(payload.keys()) - allowed_keys)
        if extra:
            raise SyncValidationError("unexpected_field", f"Unexpected field(s): {', '.join(extra)}.")

        now_dt = _parse_optional_utc(payload.get("now_utc"), "now_utc") or self._now_dt()
        now_s = _format_utc(now_dt)

        has_lat_lon = "lat" in payload or "lon" in payload
        anchor_id_in = payload.get("anchor_id")
        if has_lat_lon:
            lat_raw = payload.get("lat")
            lon_raw = payload.get("lon")
            if (
                type(lat_raw) is bool
                or not isinstance(lat_raw, (int, float))
                or not math.isfinite(lat_raw)
                or not (-90.0 <= float(lat_raw) <= 90.0)
            ):
                raise SyncValidationError("invalid_coordinate", "'lat' must be a finite number in [-90, 90].")
            if (
                type(lon_raw) is bool
                or not isinstance(lon_raw, (int, float))
                or not math.isfinite(lon_raw)
                or not (-180.0 <= float(lon_raw) <= 180.0)
            ):
                raise SyncValidationError("invalid_coordinate", "'lon' must be a finite number in [-180, 180].")
            lat_f, lon_f = float(lat_raw), float(lon_raw)
        elif anchor_id_in is not None:
            if type(anchor_id_in) is not str or anchor_id_in not in NL_ANCHORS:
                raise SyncValidationError(
                    "invalid_anchor",
                    f"Unknown anchor_id '{anchor_id_in}'. Valid: {', '.join(sorted(NL_ANCHORS))}.",
                )
            site = NL_ANCHORS[anchor_id_in]
            lat_f, lon_f = site.latitude_deg, site.longitude_deg
        else:
            raise SyncValidationError("missing_location", "Provide either 'lat' and 'lon', or a public 'anchor_id'.")

        valid_utc_raw = payload.get("valid_utc")
        date_local_raw = payload.get("date_local")
        if valid_utc_raw is not None and date_local_raw is not None:
            raise SyncValidationError("ambiguous_time", "Provide either 'valid_utc' or 'date_local', not both.")

        if valid_utc_raw is not None:
            valid_dt = _parse_optional_utc(valid_utc_raw, "valid_utc")
            assert valid_dt is not None
        elif date_local_raw is not None:
            if type(date_local_raw) is not str or not _DATE_LOCAL_RE.fullmatch(date_local_raw):
                raise SyncValidationError("invalid_date", "'date_local' must match YYYY-MM-DD (America/St_Johns).")
            try:
                y, m, d = (int(p) for p in date_local_raw.split("-"))
                local_mid = datetime.combine(datetime(y, m, d).date(), dt_time(21, 0), tzinfo=ST_JOHNS_TZ)
            except ValueError as exc:
                raise SyncValidationError("invalid_date", f"Invalid 'date_local': {exc}") from exc
            valid_dt = local_mid.astimezone(timezone.utc)
        else:
            valid_dt = now_dt.replace(minute=0, second=0, microsecond=0)

        min_allowed = now_dt - timedelta(days=DEFAULT_INSPECT_PAST_DAYS)
        max_allowed = now_dt + timedelta(days=DEFAULT_INSPECT_FUTURE_DAYS)
        if valid_dt < min_allowed or valid_dt > max_allowed:
            raise SyncValidationError(
                "date_out_of_range",
                "Requested time falls outside the supported -1y to +15d archive window.",
            )

        valid_s = _format_utc(valid_dt)
        valid_local_dt = valid_dt.astimezone(ST_JOHNS_TZ)
        date_local_str = valid_local_dt.strftime("%Y-%m-%d")

        cutoff_dt = _parse_optional_utc(payload.get("decision_cutoff_utc"), "decision_cutoff_utc") or now_dt
        cutoff_s = _format_utc(cutoff_dt)

        tier = "live" if valid_dt >= now_dt else "historical_archive"
        anchor_ref = nearest_nl_anchor(lat_f, lon_f)
        nearest_stn_id, nearest_stn_km = _nearest_station_id(lat_f, lon_f)
        within_bbox = bool(
            NL_ISLAND_BBOX["lat_min"] <= lat_f <= NL_ISLAND_BBOX["lat_max"]
            and NL_ISLAND_BBOX["lon_min"] <= lon_f <= NL_ISLAND_BBOX["lon_max"]
        )

        coverage_gaps: list[str] = []
        if not within_bbox:
            coverage_gaps.append("outside_nl_island_bbox")
        if valid_dt < HRDPS_DYNAMICAL_START_DT:
            coverage_gaps.append(HRDPS_GAP_REASON_PRE_DYNAMICAL)

        if not self._db_exists():
            coverage_gaps.extend([
                "archive_not_initialized",
                "hrdps_missing",
                "gefs_missing",
                "wn3_missing",
                "goes19_missing",
                "station_obs_missing",
                "horizons_missing",
                "mrdem_missing",
            ])
            result = {
                "schema_version": INSPECT_SCHEMA_VERSION,
                "archive_schema_version": ARCHIVE_SCHEMA_VERSION,
                "archive_available": False,
                "tier": tier,
                "display_timezone": DISPLAY_TIMEZONE,
                "valid_utc": valid_s,
                "valid_local": to_st_johns_display(valid_s),
                "date_local": date_local_str,
                "decision_cutoff_utc": cutoff_s,
                "decision_cutoff_local": to_st_johns_display(cutoff_s),
                "anchor": anchor_ref,
                "nearest_station": {"station_id": nearest_stn_id, "distance_km": nearest_stn_km},
                "readings": {
                    "hrdps": {"status": "unavailable", "source_id": HRDPS_SOURCE_ID, "reason": "archive_not_initialized"},
                    "gefs": {"status": "unavailable", "source_id": GEFS_SOURCE_ID, "reason": "archive_not_initialized"},
                    "weathernext_3": {
                        "status": "unavailable",
                        "source_id": WN3_SOURCE_ID,
                        "reason": "archive_not_initialized",
                        "disclaimer": EXPERIMENTAL_DISCLAIMER,
                    },
                    "goes19_truth": {"status": "unavailable", "source_id": GOES19_SOURCE_ID, "reason": "archive_not_initialized"},
                    "station_obs": {
                        "status": "unavailable",
                        "source_id": ECCC_SOURCE_ID,
                        "station_id": nearest_stn_id,
                        "reason": "archive_not_initialized",
                    },
                    "horizons": {
                        "status": "unavailable",
                        "source_id": HORIZONS_SOURCE,
                        "anchor_id": anchor_ref["anchor_id"],
                        "reason": "archive_not_initialized",
                    },
                },
                "horizon_profile": {
                    "status": "unavailable",
                    "resolution": "unavailable",
                    "terrain_tier": "unavailable",
                    "hrdem_upgraded": False,
                    "overture_attached": False,
                    "access_status": "unknown",
                    "near_field_uncertainty_note": "Local NL archive has not been initialized yet.",
                    "gaps": ["archive_not_initialized"],
                },
                "coverage_gaps": sorted(set(coverage_gaps)),
                "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
            }
            _assert_privacy_safe(result, self._forbidden_paths())
            return result

        window_start_s = _format_utc(valid_dt - timedelta(minutes=30))
        window_end_s = _format_utc(valid_dt + timedelta(minutes=30))

        with NLArchive(self.archive_dir, read_only=True) as arc:
            hrdps_reading = self._inspect_hrdps(arc, lat_f, lon_f, window_start_s, window_end_s, cutoff_s, now_s, valid_dt)
            if hrdps_reading["status"] != "available":
                coverage_gaps.append("hrdps_missing")

            gefs_reading = self._inspect_ensemble(
                arc,
                GEFS_SOURCE_ID,
                "total_cloud_cover",
                lat_f,
                lon_f,
                window_start_s,
                window_end_s,
                cutoff_s,
                now_s,
                expected_members=31,
            )
            if gefs_reading["status"] != "available":
                coverage_gaps.append("gefs_missing")

            wn3_reading = self._inspect_ensemble(
                arc,
                WN3_SOURCE_ID,
                "total_cloud_cover",
                lat_f,
                lon_f,
                window_start_s,
                window_end_s,
                cutoff_s,
                now_s,
                expected_members=64,
            )
            wn3_reading["disclaimer"] = EXPERIMENTAL_DISCLAIMER
            wn3_tier, wn3_licence, wn3_expires, wn3_rt = classify_adr0003_tier(
                valid_utc=valid_s,
                now_utc=now_s,
                received_utc=wn3_reading.get("received_utc") or now_s,
            )
            wn3_reading["adr0003_licence_tier"] = {
                "tier": wn3_tier,
                "licence": wn3_licence,
                "expires_utc": wn3_expires,
                "real_time_terms_apply": wn3_rt,
            }
            if wn3_reading["status"] != "available":
                coverage_gaps.append("wn3_missing")

            goes_reading = self._inspect_goes(arc, lat_f, lon_f, window_start_s, window_end_s, cutoff_s, now_s)
            if goes_reading["status"] != "available":
                coverage_gaps.append("goes19_missing")

            station_reading = self._inspect_station(arc, nearest_stn_id, window_start_s, window_end_s, cutoff_s, now_s)
            if station_reading["status"] != "available":
                coverage_gaps.append("station_obs_missing")

            horizons_reading = self._inspect_horizons(
                arc, anchor_ref["anchor_id"], window_start_s, window_end_s, cutoff_s, now_s
            )
            if horizons_reading["status"] != "available":
                coverage_gaps.append("horizons_missing")

            horizon_profile = self._inspect_horizon_profile(arc, lat_f, lon_f, cutoff_s, now_s)
            if horizon_profile["status"] != "available":
                coverage_gaps.append("mrdem_missing")

        result = {
            "schema_version": INSPECT_SCHEMA_VERSION,
            "archive_schema_version": ARCHIVE_SCHEMA_VERSION,
            "archive_available": True,
            "tier": tier,
            "display_timezone": DISPLAY_TIMEZONE,
            "valid_utc": valid_s,
            "valid_local": to_st_johns_display(valid_s),
            "date_local": date_local_str,
            "decision_cutoff_utc": cutoff_s,
            "decision_cutoff_local": to_st_johns_display(cutoff_s),
            "anchor": anchor_ref,
            "nearest_station": {"station_id": nearest_stn_id, "distance_km": nearest_stn_km},
            "readings": {
                "hrdps": hrdps_reading,
                "gefs": gefs_reading,
                "weathernext_3": wn3_reading,
                "goes19_truth": goes_reading,
                "station_obs": station_reading,
                "horizons": horizons_reading,
            },
            "horizon_profile": horizon_profile,
            "coverage_gaps": sorted(set(coverage_gaps)),
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
        _assert_privacy_safe(result, self._forbidden_paths())
        return result

    def _inspect_hrdps(
        self,
        arc: NLArchive,
        lat: float,
        lon: float,
        start_s: str,
        end_s: str,
        cutoff_s: str,
        now_s: str,
        valid_dt: datetime,
    ) -> dict[str, Any]:
        try:
            ps = arc.extract_point_series(
                HRDPS_SOURCE_ID,
                "total_cloud_cover",
                lat,
                lon,
                start_s,
                end_s,
                decision_cutoff_utc=cutoff_s,
                mode="any",
                now_utc=now_s,
            )
            if not ps["series"]:
                reason = HRDPS_GAP_REASON_PRE_DYNAMICAL if valid_dt < HRDPS_DYNAMICAL_START_DT else "no_archived_slice"
                return {"status": "unavailable", "source_id": HRDPS_SOURCE_ID, "reason": reason}
            pt = ps["series"][-1]
            return {
                "status": "available",
                "source_id": HRDPS_SOURCE_ID,
                "field": "total_cloud_cover",
                "value": pt["values"],
                "units": pt["units"],
                "valid_utc": pt["valid_utc"],
                "valid_local": pt["valid_local"],
                "run_utc": pt["run_utc"],
                "release_utc": pt["release_utc"],
                "received_utc": pt["received_utc"],
                "effective_tier": pt["effective_tier"],
                "freshness_status": pt["freshness_status"],
                "provider_attribution": pt["provider_attribution"],
                "licence": pt["licence"],
                "cell_index": pt["cell_index"],
            }
        except (ArchiveValidationError, ArchiveIntegrityError):
            return {"status": "unavailable", "source_id": HRDPS_SOURCE_ID, "reason": "hrdps_lookup_unavailable"}

    def _inspect_ensemble(
        self,
        arc: NLArchive,
        source_id: str,
        field: str,
        lat: float,
        lon: float,
        start_s: str,
        end_s: str,
        cutoff_s: str,
        now_s: str,
        *,
        expected_members: int,
    ) -> dict[str, Any]:
        try:
            ps = arc.extract_point_series(
                source_id,
                field,
                lat,
                lon,
                start_s,
                end_s,
                decision_cutoff_utc=cutoff_s,
                mode="any",
                now_utc=now_s,
            )
            if not ps["series"]:
                return {"status": "unavailable", "source_id": source_id, "reason": "no_archived_slice"}
            pt = ps["series"][-1]
            raw_vals = pt["values"]
            if isinstance(raw_vals, list):
                summary = _summarize_ensemble_values(raw_vals)
                m_count = pt["member_count"]
            else:
                summary = _summarize_ensemble_values([raw_vals])
                m_count = 1
            return {
                "status": "available",
                "source_id": source_id,
                "field": field,
                "member_count": m_count,
                "expected_member_count": expected_members,
                "summary": summary,
                "units": pt["units"],
                "valid_utc": pt["valid_utc"],
                "valid_local": pt["valid_local"],
                "run_utc": pt["run_utc"],
                "release_utc": pt["release_utc"],
                "received_utc": pt["received_utc"],
                "effective_tier": pt["effective_tier"],
                "freshness_status": pt["freshness_status"],
                "provider_attribution": pt["provider_attribution"],
                "licence": pt["licence"],
                "cell_index": pt["cell_index"],
            }
        except (ArchiveValidationError, ArchiveIntegrityError):
            return {"status": "unavailable", "source_id": source_id, "reason": "ensemble_lookup_unavailable"}

    def _inspect_goes(
        self,
        arc: NLArchive,
        lat: float,
        lon: float,
        start_s: str,
        end_s: str,
        cutoff_s: str,
        now_s: str,
    ) -> dict[str, Any]:
        acm_pt: dict[str, Any] | None = None
        cod_pt: dict[str, Any] | None = None
        try:
            ps_acm = arc.extract_point_series(
                GOES19_SOURCE_ID,
                "acm",
                lat,
                lon,
                start_s,
                end_s,
                decision_cutoff_utc=cutoff_s,
                mode="any",
                now_utc=now_s,
            )
            if ps_acm["series"]:
                acm_pt = ps_acm["series"][-1]
        except (ArchiveValidationError, ArchiveIntegrityError):
            pass
        try:
            ps_cod = arc.extract_point_series(
                GOES19_SOURCE_ID,
                "cod",
                lat,
                lon,
                start_s,
                end_s,
                decision_cutoff_utc=cutoff_s,
                mode="any",
                now_utc=now_s,
            )
            if ps_cod["series"]:
                cod_pt = ps_cod["series"][-1]
        except (ArchiveValidationError, ArchiveIntegrityError):
            pass

        if acm_pt is None and cod_pt is None:
            return {"status": "unavailable", "source_id": GOES19_SOURCE_ID, "reason": "no_archived_scene"}
        ref = acm_pt or cod_pt
        assert ref is not None
        acm_labels = {0: "clear", 1: "probably_clear", 2: "probably_cloudy", 3: "cloudy"}
        acm_code: int | None = None
        acm_cat: str | None = None
        if acm_pt is not None and isinstance(acm_pt["values"], (int, float)) and math.isfinite(acm_pt["values"]):
            acm_code = int(round(acm_pt["values"]))
            acm_cat = acm_labels.get(acm_code)
        return {
            "status": "available",
            "source_id": GOES19_SOURCE_ID,
            "acm_code": acm_code,
            "acm_category": acm_cat,
            "cod_value": cod_pt["values"] if cod_pt is not None else None,
            "valid_utc": ref["valid_utc"],
            "valid_local": ref["valid_local"],
            "effective_tier": ref["effective_tier"],
            "freshness_status": ref["freshness_status"],
            "provider_attribution": ref["provider_attribution"],
            "licence": ref["licence"],
            "cell_index": ref["cell_index"],
        }

    def _inspect_station(
        self,
        arc: NLArchive,
        station_id: str,
        start_s: str,
        end_s: str,
        cutoff_s: str,
        now_s: str,
    ) -> dict[str, Any]:
        for src in (ECCC_SOURCE_ID, GHCNH_SOURCE_ID):
            try:
                recs = arc.query_json_as_of(
                    src,
                    STATION_RECORD_TYPE,
                    station_id,
                    start_s,
                    end_s,
                    decision_cutoff_utc=cutoff_s,
                    mode="any",
                    now_utc=now_s,
                    include_data=True,
                    latest_per_valid=True,
                )
            except (ArchiveValidationError, ArchiveIntegrityError):
                continue
            if not recs:
                continue
            rec = recs[-1]
            data = rec.data if isinstance(rec.data, Mapping) else {}
            return {
                "status": "available",
                "source_id": src,
                "station_id": station_id,
                "valid_utc": rec.valid_utc,
                "valid_local": to_st_johns_display(rec.valid_utc),
                "temperature_c": data.get("temperature_c"),
                "dew_point_c": data.get("dew_point_c"),
                "relative_humidity_pct": data.get("relative_humidity_pct"),
                "wind_speed_kmh": data.get("wind_speed_kmh"),
                "wind_direction_deg": data.get("wind_direction_deg"),
                "visibility_km": data.get("visibility_km"),
                "ceiling_m": data.get("ceiling_m"),
                "cloud_category": data.get("cloud_category"),
                "cloud_oktas": data.get("cloud_oktas"),
                "weather_text": data.get("weather_text"),
                "effective_tier": rec.effective_tier,
                "freshness_status": rec.freshness_status,
                "provider_attribution": rec.provider_attribution,
                "licence": rec.licence,
            }
        return {
            "status": "unavailable",
            "source_id": ECCC_SOURCE_ID,
            "station_id": station_id,
            "reason": "no_archived_station_obs",
        }

    def _inspect_horizons(
        self,
        arc: NLArchive,
        anchor_id: str,
        start_s: str,
        end_s: str,
        cutoff_s: str,
        now_s: str,
    ) -> dict[str, Any]:
        targets_out: dict[str, Any] = {}
        for tgt in _HORIZONS_INSPECT_TARGETS:
            try:
                ephem = load_anchor_ephemeris(
                    arc,
                    anchor_id,
                    tgt,
                    start_s,
                    end_s,
                    decision_cutoff_utc=cutoff_s,
                    now_utc=now_s,
                )
            except (ContextIngestError, ArchiveValidationError, ArchiveIntegrityError):
                continue
            if ephem["status"] == "available" and ephem["rows"]:
                targets_out[tgt] = ephem["rows"][-1]
        if not targets_out:
            return {
                "status": "unavailable",
                "source_id": HORIZONS_SOURCE,
                "anchor_id": anchor_id,
                "reason": "no_archived_ephemeris",
            }
        return {
            "status": "available",
            "source_id": HORIZONS_SOURCE,
            "anchor_id": anchor_id,
            "target_count": len(targets_out),
            "targets": targets_out,
        }

    def _inspect_horizon_profile(
        self,
        arc: NLArchive,
        lat: float,
        lon: float,
        cutoff_s: str,
        now_s: str,
    ) -> dict[str, Any]:
        try:
            site_payload, diag = compute_island_horizon(
                arc,
                lat,
                lon,
                access_status="unknown",
                decision_cutoff_utc=cutoff_s,
                now_utc=now_s,
            )
        except (ContextIngestError, ArchiveValidationError, ArchiveIntegrityError):
            return {
                "status": "unavailable",
                "resolution": "unavailable",
                "terrain_tier": "unavailable",
                "hrdem_upgraded": False,
                "overture_attached": False,
                "access_status": "unknown",
                "near_field_uncertainty_note": "No CGVD2013 MRDEM/HRDEM tile covers this location in the local archive.",
                "gaps": ["mrdem_missing"],
            }

        terrain = site_payload.get("terrain") if isinstance(site_payload.get("terrain"), Mapping) else {}
        sectors = terrain.get("sectors") if isinstance(terrain.get("sectors"), list) else []
        angles = [
            float(s["elevation_deg"])
            for s in sectors
            if isinstance(s, Mapping)
            and isinstance(s.get("elevation_deg"), (int, float))
            and math.isfinite(s["elevation_deg"])
        ]
        available = diag.get("resolution") != "unavailable"
        return {
            "status": "available" if available else "unavailable",
            "resolution": diag.get("resolution", "unavailable"),
            "terrain_tier": diag.get("terrain_tier", "unavailable"),
            "hrdem_upgraded": bool(diag.get("hrdem_upgraded", False)),
            "overture_attached": bool(diag.get("overture_attached", False)),
            "access_status": "unknown",
            "vertical_datum": terrain.get("vertical_datum"),
            "sector_count": len(sectors),
            "min_horizon_deg": round(min(angles), 2) if angles else None,
            "max_horizon_deg": round(max(angles), 2) if angles else None,
            "mean_horizon_deg": round(sum(angles) / len(angles), 2) if angles else None,
            "sources_used": list(diag.get("sources_used") or []),
            "gaps": list(diag.get("gaps") or []),
            "near_field_uncertainty_note": diag.get("near_field_uncertainty_note"),
            "nearest_anchor_id": diag.get("nearest_anchor_id"),
            "within_nl_island_bbox": diag.get("within_nl_island_bbox"),
        }
