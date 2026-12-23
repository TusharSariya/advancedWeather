"""Private SQLite provider coverage index, budget ledger, and single-flight cache policy.

Governs on-demand weather refreshes in Avalon for WeatherNext 3 (#834), HRDPS (#835),
and the live V4 observing plan adapter (#837).

Enforces:
- ADR 0001: Separate release, actual complete receipt, valid window, and expiry
  timestamps; UTC joins; America/St_Johns display; strict decision-cutoff replay
  excluding records with received_utc > decision_cutoff_utc or release_utc > decision_cutoff_utc.
- ADR 0002: Explicit provider provenance, rights/licence, units, and evidence_kind;
  no silent fixture fallback; explicit unavailable/stale/expired reporting; no
  uncalibrated trip-success probability claims.
- Pre-network admission gate: Rejects unpriced/unknown-cost transfers, expired
  requests, cutoff-incompatible requests, revoked providers, and over-budget
  (request, byte, USD cost) transfers before invoking any network callback.
- Single-flight concurrency deduplication: Identical concurrent reads for the same
  canonical cache key share exactly one underlying fetch call.
- Privacy: Rejects raw private coordinate keys and bare lat/lon pairs from cache
  keys, footprints, and metadata. Never logs or exposes real DB paths or raw payloads.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Callable, Iterator
import uuid

from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PlanValidationError,
    _format_utc,
    canonical_json,
    parse_rfc3339_instant,
    to_st_johns_display,
)


POLICY_SCHEMA_VERSION = "avalon-provider-cache-policy/v1"
PRICING_MODELS = ("free_public", "priced", "unpriced")
TRANSFER_STATES = ("reserved", "complete", "failed", "rejected")
FRESHNESS_STATUSES = ("current", "stale", "expired", "unavailable", "unverified")
PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"
SILENT_FALLBACK_PERMITTED = False

DEFAULT_MAX_REQUESTS = 32
DEFAULT_MAX_BYTES = 256 * 1024 * 1024
DEFAULT_MAX_COST_USD = Decimal("0")
MICROUSD_SCALE = Decimal("1000000")

FORBIDDEN_COORDINATE_KEYS = frozenset(
    {"lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps"}
)

INDEXED_FIELDS = (
    "provider_id",
    "product_id",
    "spatial_footprint",
    "field",
    "member_id",
    "revision",
    "release_utc",
    "received_utc",
    "valid_start_utc",
    "valid_end_utc",
    "expires_utc",
    "licence",
    "units",
    "evidence_kind",
)

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_RAW_COORD_PAIR_RE = re.compile(
    r"^\s*[+-]?(?:\d+(?:\.\d+)?)\s*,\s*[+-]?(?:\d+(?:\.\d+)?)\s*$"
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_POLICY_SCHEMA_USER_VERSION = 82801


class PolicyError(ValueError):
    """Base error for invalid cache policy inputs or state."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class TransferRejectedError(PolicyError):
    """Raised when a transfer is rejected by pre-network admission or integrity checks."""


def _utc_now_str(now_utc: str | None = None) -> str:
    if now_utc is None:
        return _format_utc(datetime.now(timezone.utc))
    return _parse_utc_str(now_utc, "now_utc")


def _parse_utc(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise PolicyError("invalid_timestamp", f"{label}: {exc.message}") from exc


def _parse_utc_str(value: Any, label: str) -> str:
    return _format_utc(_parse_utc(value, label))


def _require_nonempty_str(value: Any, label: str, *, max_len: int = 128,
                          pattern: re.Pattern[str] | None = None) -> str:
    if type(value) is not str or not value or len(value) > max_len:
        raise PolicyError("invalid_input", f"'{label}' must be a non-empty string (max {max_len} chars).")
    if pattern is not None and not pattern.fullmatch(value):
        raise PolicyError("invalid_input", f"'{label}' contains disallowed characters or format.")
    return value


def _require_nonneg_int(value: Any, label: str) -> int:
    if type(value) is not int or value < 0:
        raise PolicyError("invalid_input", f"'{label}' must be a non-negative integer.")
    return value


def _to_microusd(value: Any, label: str) -> int:
    if type(value) is bool or value is None:
        raise PolicyError("invalid_pricing", f"'{label}' must be an explicit non-negative finite USD amount.")
    if isinstance(value, float) and not math.isfinite(value):
        raise PolicyError("invalid_pricing", f"'{label}' must be finite.")
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise PolicyError("invalid_pricing", f"'{label}' is not a valid decimal USD amount.") from exc
    if not dec.is_finite() or dec < 0:
        raise PolicyError("invalid_pricing", f"'{label}' must be a finite non-negative USD amount.")
    scaled = (dec * MICROUSD_SCALE).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(scaled)


def _format_microusd(microusd: int) -> str:
    dec = (Decimal(microusd) / MICROUSD_SCALE).quantize(Decimal("0.000001"))
    text = format(dec, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _check_no_private_coords(obj: Any, path: str = "") -> None:
    if type(obj) is dict:
        for k, v in obj.items():
            if not isinstance(k, str):
                raise PolicyError("invalid_input", f"Non-string metadata key at '{path}'.")
            if k.lower() in FORBIDDEN_COORDINATE_KEYS:
                raise PolicyError(
                    "private_coordinates_forbidden",
                    f"Private coordinate key '{path}{k}' is forbidden in cache keys and metadata.",
                )
            _check_no_private_coords(v, f"{path}{k}.")
    elif type(obj) is list or type(obj) is tuple:
        for idx, item in enumerate(obj):
            _check_no_private_coords(item, f"{path}[{idx}].")
    elif type(obj) is float and not math.isfinite(obj):
        raise PolicyError("invalid_input", f"Non-finite float at '{path}' is forbidden.")


def _validate_footprint(footprint: Any) -> str:
    value = _require_nonempty_str(footprint, "spatial_footprint", max_len=128)
    if _RAW_COORD_PAIR_RE.fullmatch(value):
        raise PolicyError(
            "private_coordinates_forbidden",
            "Raw coordinate pairs are forbidden in 'spatial_footprint'; use a named region, bbox ID, or cell ID.",
        )
    lowered = value.lower()
    if any(token in lowered for token in ("lat=", "lon=", "lng=", "latitude=", "longitude=", "gps=")):
        raise PolicyError(
            "private_coordinates_forbidden",
            "Raw coordinate labels are forbidden in 'spatial_footprint'; use a named region, bbox ID, or cell ID.",
        )
    if not _ID_RE.fullmatch(value):
        raise PolicyError(
            "invalid_input",
            "'spatial_footprint' must match safe identifier characters (alphanumeric, . _ : / -).",
        )
    return value


def _metadata_digest(
    canonical_key: str,
    received_utc: str,
    expires_utc: str,
    licence: str,
    attribution: str,
    store_allowed: bool,
    share_allowed: bool,
    units: str,
    evidence_kind: str,
    pricing_model: str,
    currency: str,
    unit_rate_microusd: int,
    cost_microusd: int,
    byte_size: int,
    payload_sha256: str,
    metadata_json: str,
) -> str:
    material = [
        canonical_key,
        received_utc,
        expires_utc,
        licence,
        attribution,
        bool(store_allowed),
        bool(share_allowed),
        units,
        evidence_kind,
        pricing_model,
        currency,
        int(unit_rate_microusd),
        int(cost_microusd),
        int(byte_size),
        payload_sha256,
        metadata_json,
    ]
    return hashlib.sha256(
        json.dumps(material, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class CacheKey:
    """Canonical provider coverage key without raw private user coordinates."""

    provider_id: str
    product_id: str
    spatial_footprint: str
    field: str
    member_id: str
    revision: str
    valid_start_utc: str
    valid_end_utc: str
    release_utc: str | None = None

    def normalized(self) -> dict[str, Any]:
        provider_id = _require_nonempty_str(self.provider_id, "provider_id", pattern=_ID_RE)
        product_id = _require_nonempty_str(self.product_id, "product_id", pattern=_ID_RE)
        spatial_footprint = _validate_footprint(self.spatial_footprint)
        field = _require_nonempty_str(self.field, "field", pattern=_ID_RE)
        member_id = _require_nonempty_str(self.member_id, "member_id", pattern=_ID_RE)
        revision = _require_nonempty_str(self.revision, "revision", pattern=_ID_RE)

        valid_start_dt = _parse_utc(self.valid_start_utc, "valid_start_utc")
        valid_end_dt = _parse_utc(self.valid_end_utc, "valid_end_utc")
        if valid_end_dt < valid_start_dt:
            raise PolicyError("invalid_window", "'valid_end_utc' must be >= 'valid_start_utc'.")

        release_str = _parse_utc_str(self.release_utc, "release_utc") if self.release_utc is not None else None
        return {
            "provider_id": provider_id,
            "product_id": product_id,
            "spatial_footprint": spatial_footprint,
            "field": field,
            "member_id": member_id,
            "revision": revision,
            "release_utc": release_str,
            "valid_start_utc": _format_utc(valid_start_dt),
            "valid_end_utc": _format_utc(valid_end_dt),
        }

    def canonical_key(self) -> str:
        return canonical_json(self.normalized())

    def key_id(self) -> str:
        return hashlib.sha256(self.canonical_key().encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PricingDeclaration:
    """Explicit pricing declaration checked before any network access."""

    pricing_model: str
    currency: str = "USD"
    unit_rate_usd: Decimal | float | int | str | None = 0
    unit: str = "request"
    estimated_cost_usd: Decimal | float | int | str | None = 0
    pricing_evidence: str = ""

    def validate(self) -> tuple[str, str, int, int, str, str]:
        if type(self.pricing_model) is not str or self.pricing_model not in PRICING_MODELS:
            raise TransferRejectedError(
                "unpriced_transfer",
                f"Unknown or missing pricing_model; must be one of: {', '.join(PRICING_MODELS)}.",
            )
        if self.pricing_model == "unpriced":
            raise TransferRejectedError(
                "unpriced_transfer",
                "Unpriced / unknown-cost transfer rejected before network access.",
            )
        if self.currency != "USD":
            raise TransferRejectedError(
                "invalid_pricing",
                f"Unsupported currency '{self.currency}'; only explicit 'USD' pricing is permitted.",
            )
        unit = _require_nonempty_str(self.unit, "pricing.unit", max_len=64, pattern=_ID_RE)
        if type(self.pricing_evidence) is not str or len(self.pricing_evidence) > 512:
            raise TransferRejectedError("invalid_pricing", "'pricing_evidence' must be a bounded string.")
        unit_rate_micro = _to_microusd(self.unit_rate_usd, "pricing.unit_rate_usd")
        est_cost_micro = _to_microusd(self.estimated_cost_usd, "pricing.estimated_cost_usd")
        if self.pricing_model == "free_public" and (unit_rate_micro != 0 or est_cost_micro != 0):
            raise TransferRejectedError(
                "invalid_pricing",
                "free_public transfer must declare zero unit_rate_usd and zero estimated_cost_usd.",
            )
        return self.pricing_model, self.currency, unit_rate_micro, est_cost_micro, unit, self.pricing_evidence


@dataclass(frozen=True)
class TransferRights:
    """Explicit licence and storage permission for a cached provider record."""

    licence: str
    store_allowed: bool = True
    share_allowed: bool = False
    attribution: str = ""
    revoked: bool = False

    def validate(self) -> dict[str, Any]:
        licence = _require_nonempty_str(self.licence, "rights.licence", max_len=128)
        if type(self.store_allowed) is not bool or type(self.share_allowed) is not bool or type(self.revoked) is not bool:
            raise TransferRejectedError("invalid_rights", "Rights flags must be booleans.")
        if type(self.attribution) is not str or len(self.attribution) > 256:
            raise TransferRejectedError("invalid_rights", "'rights.attribution' must be a bounded string.")
        if self.revoked:
            raise TransferRejectedError("rights_revoked", "Provider rights are revoked; transfer blocked.")
        if not self.store_allowed:
            raise TransferRejectedError("invalid_rights", "Storage permission (store_allowed=True) is required.")
        return {
            "licence": licence,
            "store_allowed": True,
            "share_allowed": self.share_allowed,
            "attribution": self.attribution,
            "revoked": False,
        }


@dataclass(frozen=True)
class BudgetCeilings:
    """Ledger-backed request, byte, and USD cost ceilings."""

    max_requests: int = DEFAULT_MAX_REQUESTS
    max_bytes: int = DEFAULT_MAX_BYTES
    max_cost_usd: Decimal | float | int | str = DEFAULT_MAX_COST_USD

    def __post_init__(self) -> None:
        _require_nonneg_int(self.max_requests, "max_requests")
        _require_nonneg_int(self.max_bytes, "max_bytes")
        _to_microusd(self.max_cost_usd, "max_cost_usd")

    @property
    def max_cost_microusd(self) -> int:
        return _to_microusd(self.max_cost_usd, "max_cost_usd")

    def as_dict(self) -> dict[str, Any]:
        micro = self.max_cost_microusd
        return {
            "max_requests": self.max_requests,
            "max_bytes": self.max_bytes,
            "max_cost_usd": _format_microusd(micro),
            "max_cost_microusd": micro,
            "currency": "USD",
        }


@dataclass(frozen=True)
class TransferRequest:
    """Complete pre-network request specification for a provider cache entry."""

    key: CacheKey
    expires_utc: str
    estimated_bytes: int
    pricing: PricingDeclaration
    rights: TransferRights
    units: str
    evidence_kind: str = "provider"
    metadata: dict[str, Any] | None = None
    decision_cutoff_utc: str | None = None


@dataclass(frozen=True)
class FetchResult:
    """Complete response returned by a provider adapter callback."""

    payload: bytes
    received_utc: str | None = None
    release_utc: str | None = None
    expires_utc: str | None = None
    actual_bytes: int | None = None
    actual_cost_usd: Decimal | float | int | str | None = None
    units: str | None = None
    metadata: dict[str, Any] | None = None


@dataclass(frozen=True)
class CacheLookupResult:
    """Structured result of a cache lookup or guarded acquisition."""

    status: str  # "hit", "fetched", "unavailable"
    freshness_status: str  # FRESHNESS_STATUSES
    reason: str | None
    record: dict[str, Any] | None
    payload: bytes | None
    from_cache: bool
    network_fetches: int
    shared_inflight: bool = False
    silent_fallback_permitted: bool = SILENT_FALLBACK_PERMITTED
    probability_claim_status: str = PROBABILITY_CLAIM_STATUS
    next_check_utc: str | None = None
    next_check_local: dict[str, Any] | None = None

    def as_metadata_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "freshness_status": self.freshness_status,
            "reason": self.reason,
            "record": self.record,
            "from_cache": self.from_cache,
            "network_fetches": self.network_fetches,
            "shared_inflight": self.shared_inflight,
            "silent_fallback_permitted": self.silent_fallback_permitted,
            "probability_claim_status": self.probability_claim_status,
            "next_check_utc": self.next_check_utc,
            "next_check_local": self.next_check_local,
        }


class _InFlight:
    __slots__ = ("event", "result", "error")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: CacheLookupResult | None = None
        self.error: BaseException | None = None


def next_useful_check(
    event_start_utc: str,
    now_utc: str | None = None,
    *,
    horizon_hours: int = 360,
    cadence_hours: int = 6,
) -> dict[str, Any]:
    """Compute the next useful forecast check instant without inventing weather data.

    For distant events beyond a provider's forecast horizon, points to when the
    event enters the horizon (UTC and America/St_Johns). For events within the
    horizon, advances to the next nominal cycle boundary.
    """
    if type(horizon_hours) is not int or horizon_hours <= 0:
        raise PolicyError("invalid_input", "'horizon_hours' must be a positive integer.")
    if type(cadence_hours) is not int or cadence_hours <= 0 or cadence_hours > 24:
        raise PolicyError("invalid_input", "'cadence_hours' must be an integer in 1..24.")
    event_dt = _parse_utc(event_start_utc, "event_start_utc")
    now_dt = _parse_utc(_utc_now_str(now_utc), "now_utc")
    horizon_entry_dt = event_dt - timedelta(hours=horizon_hours)
    if now_dt < horizon_entry_dt:
        check_utc = _format_utc(horizon_entry_dt)
        return {
            "status": "beyond_horizon",
            "reason": "event_beyond_provider_horizon",
            "next_check_utc": check_utc,
            "next_check_local": to_st_johns_display(check_utc),
            "display_timezone": DISPLAY_TIMEZONE,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
    if now_dt >= event_dt:
        return {
            "status": "window_started",
            "reason": "event_window_started_or_passed",
            "next_check_utc": None,
            "next_check_local": None,
            "display_timezone": DISPLAY_TIMEZONE,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        }
    epoch_seconds = int(now_dt.timestamp())
    step_seconds = cadence_hours * 3600
    next_seconds = ((epoch_seconds // step_seconds) + 1) * step_seconds
    next_dt = datetime.fromtimestamp(next_seconds, tz=timezone.utc)
    if next_dt > event_dt:
        next_dt = event_dt
    check_utc = _format_utc(next_dt)
    return {
        "status": "within_horizon",
        "reason": "awaiting_next_cycle",
        "next_check_utc": check_utc,
        "next_check_local": to_st_johns_display(check_utc),
        "display_timezone": DISPLAY_TIMEZONE,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }


def policy_summary(ceilings: BudgetCeilings | None = None) -> dict[str, Any]:
    """Return a JSON-safe, privacy-clean summary of the provider cache policy."""
    effective = ceilings if ceilings is not None else BudgetCeilings()
    return {
        "schema_version": POLICY_SCHEMA_VERSION,
        "display_timezone": DISPLAY_TIMEZONE,
        "pricing_models": list(PRICING_MODELS),
        "rejected_pricing_models": ["unpriced"],
        "evidence_kinds": list(EVIDENCE_KINDS),
        "default_ceilings": effective.as_dict(),
        "single_flight_deduplication": True,
        "decision_cutoff_enforced": True,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "forbidden_coordinate_keys": sorted(FORBIDDEN_COORDINATE_KEYS),
        "indexed_fields": list(INDEXED_FIELDS),
        "adapter_targets": [
            "#834 (WeatherNext 3)",
            "#835 (HRDPS)",
            "#837 (Live V4 plan adapter)",
        ],
    }


class ProviderCachePolicy:
    """Private SQLite-backed coverage index, budget ledger, and single-flight gate.

    Explicitly receives the private DB path so tests use isolated temporary
    directories and production callers point at private local state outside Git.
    """

    def __init__(
        self,
        db_path: str | Path,
        *,
        ceilings: BudgetCeilings | None = None,
        now_fn: Callable[[], str] | None = None,
    ) -> None:
        self.db_path = Path(db_path).expanduser().absolute()
        self.ceilings = ceilings if ceilings is not None else BudgetCeilings()
        self._now_fn = now_fn or (lambda: _format_utc(datetime.now(timezone.utc)))
        self._inflight_lock = threading.Lock()
        self._inflight: dict[str, _InFlight] = {}
        self._init_db()

    def _current_utc(self, now_utc: str | None) -> str:
        return _parse_utc_str(now_utc, "now_utc") if now_utc is not None else _parse_utc_str(self._now_fn(), "now_utc")

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        now_str = self._current_utc(None)
        wal_db = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        try:
            wal_db.execute("PRAGMA busy_timeout=30000")
            wal_db.execute("PRAGMA journal_mode=WAL")
        finally:
            wal_db.close()
        with self._transaction() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS coverage_index (
                    key_id TEXT PRIMARY KEY,
                    canonical_key TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    spatial_footprint TEXT NOT NULL,
                    field TEXT NOT NULL,
                    member_id TEXT NOT NULL,
                    revision TEXT NOT NULL,
                    release_utc TEXT,
                    received_utc TEXT NOT NULL,
                    valid_start_utc TEXT NOT NULL,
                    valid_end_utc TEXT NOT NULL,
                    expires_utc TEXT NOT NULL,
                    licence TEXT NOT NULL,
                    attribution TEXT NOT NULL,
                    store_allowed INTEGER NOT NULL,
                    share_allowed INTEGER NOT NULL,
                    units TEXT NOT NULL,
                    evidence_kind TEXT NOT NULL,
                    pricing_model TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    unit_rate_microusd INTEGER NOT NULL,
                    cost_microusd INTEGER NOT NULL,
                    byte_size INTEGER NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    metadata_sha256 TEXT NOT NULL,
                    payload BLOB NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_coverage_lookup
                ON coverage_index(
                    provider_id, product_id, spatial_footprint, field, member_id,
                    valid_start_utc, valid_end_utc
                )
                """
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_coverage_receipt ON coverage_index(received_utc)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_coverage_expires ON coverage_index(expires_utc)"
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS transfer_ledger (
                    transfer_id TEXT PRIMARY KEY,
                    key_id TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    pricing_model TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    reserved_bytes INTEGER NOT NULL,
                    actual_bytes INTEGER,
                    reserved_cost_microusd INTEGER NOT NULL,
                    actual_cost_microusd INTEGER,
                    state TEXT NOT NULL,
                    reason TEXT,
                    created_utc TEXT NOT NULL,
                    updated_utc TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS admission_audit (
                    audit_id TEXT PRIMARY KEY,
                    key_id TEXT,
                    provider_id TEXT,
                    product_id TEXT,
                    decision TEXT NOT NULL,
                    code TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_utc TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS revoked_providers (
                    provider_id TEXT PRIMARY KEY,
                    revoked_utc TEXT NOT NULL,
                    reason TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS policy_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    schema_version TEXT NOT NULL,
                    max_requests INTEGER NOT NULL,
                    max_bytes INTEGER NOT NULL,
                    max_cost_microusd INTEGER NOT NULL,
                    stopped INTEGER NOT NULL,
                    stop_reason TEXT,
                    created_utc TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                INSERT OR IGNORE INTO policy_state
                (id, schema_version, max_requests, max_bytes, max_cost_microusd, stopped, stop_reason, created_utc)
                VALUES (1, ?, ?, ?, ?, 0, NULL, ?)
                """,
                (
                    POLICY_SCHEMA_VERSION,
                    self.ceilings.max_requests,
                    self.ceilings.max_bytes,
                    self.ceilings.max_cost_microusd,
                    now_str,
                ),
            )
            db.execute(
                """
                UPDATE policy_state
                SET max_requests=?, max_bytes=?, max_cost_microusd=?
                WHERE id=1
                """,
                (
                    self.ceilings.max_requests,
                    self.ceilings.max_bytes,
                    self.ceilings.max_cost_microusd,
                ),
            )
            db.execute(f"PRAGMA user_version={_POLICY_SCHEMA_USER_VERSION}")
        try:
            os.chmod(self.db_path, 0o600)
        except OSError:
            pass

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA busy_timeout=30000")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    @contextmanager
    def _read_conn(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(str(self.db_path), timeout=30.0)
        try:
            db.execute("PRAGMA busy_timeout=30000")
            db.execute("PRAGMA query_only=ON")
            yield db
        finally:
            db.close()

    def _record_rejection(
        self,
        *,
        key_id: str | None,
        provider_id: str | None,
        product_id: str | None,
        code: str,
        message: str,
        now_str: str,
    ) -> None:
        with self._transaction() as db:
            db.execute(
                """
                INSERT INTO admission_audit
                (audit_id, key_id, provider_id, product_id, decision, code, message, created_utc)
                VALUES (?, ?, ?, ?, 'rejected', ?, ?, ?)
                """,
                (str(uuid.uuid4()), key_id, provider_id, product_id, code, message[:256], now_str),
            )

    def _row_to_record(self, row: tuple[Any, ...], *, include_payload: bool) -> tuple[dict[str, Any], bytes | None]:
        (
            key_id, canonical_key, provider_id, product_id, spatial_footprint, field,
            member_id, revision, release_utc, received_utc, valid_start_utc, valid_end_utc,
            expires_utc, licence, attribution, store_allowed, share_allowed, units,
            evidence_kind, pricing_model, currency, unit_rate_microusd, cost_microusd,
            byte_size, payload_sha256, metadata_json, metadata_sha256, payload,
        ) = row
        expected_meta_digest = _metadata_digest(
            canonical_key, received_utc, expires_utc, licence, attribution,
            bool(store_allowed), bool(share_allowed), units, evidence_kind,
            pricing_model, currency, unit_rate_microusd, cost_microusd,
            byte_size, payload_sha256, metadata_json,
        )
        if metadata_sha256 != expected_meta_digest:
            raise PolicyError("integrity_failed", "Coverage index metadata integrity check failed.")
        if include_payload:
            if not isinstance(payload, (bytes, bytearray, memoryview)):
                raise PolicyError("integrity_failed", "Coverage index payload missing or corrupt.")
            raw_bytes = bytes(payload)
            if len(raw_bytes) != byte_size or hashlib.sha256(raw_bytes).hexdigest() != payload_sha256:
                raise PolicyError("integrity_failed", "Coverage index payload integrity check failed.")
        else:
            raw_bytes = None
        metadata = json.loads(metadata_json)
        _check_no_private_coords(metadata, "metadata.")
        record = {
            "key_id": key_id,
            "provider_id": provider_id,
            "product_id": product_id,
            "spatial_footprint": spatial_footprint,
            "field": field,
            "member_id": member_id,
            "revision": revision,
            "release_utc": release_utc,
            "received_utc": received_utc,
            "valid_start_utc": valid_start_utc,
            "valid_end_utc": valid_end_utc,
            "expires_utc": expires_utc,
            "display_timezone": DISPLAY_TIMEZONE,
            "valid_start_local": to_st_johns_display(valid_start_utc),
            "valid_end_local": to_st_johns_display(valid_end_utc),
            "received_local": to_st_johns_display(received_utc),
            "rights": {
                "licence": licence,
                "attribution": attribution,
                "store_allowed": bool(store_allowed),
                "share_allowed": bool(share_allowed),
            },
            "units": units,
            "evidence_kind": evidence_kind,
            "pricing": {
                "pricing_model": pricing_model,
                "currency": currency,
                "unit_rate_usd": _format_microusd(unit_rate_microusd),
                "cost_usd": _format_microusd(cost_microusd),
                "cost_microusd": cost_microusd,
            },
            "byte_size": byte_size,
            "payload_sha256": payload_sha256,
            "metadata": metadata,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }
        return record, raw_bytes

    def _evaluate_row_eligibility(
        self,
        record: dict[str, Any],
        *,
        now_dt: datetime,
        cutoff_dt: datetime | None,
        revoked: set[str],
    ) -> tuple[str, str | None]:
        """Return (freshness_status, reason_or_none) strictly per ADR 0001/0002."""
        if record["provider_id"] in revoked:
            return "unavailable", "rights_revoked"
        received_dt = _parse_utc(record["received_utc"], "received_utc")
        expires_dt = _parse_utc(record["expires_utc"], "expires_utc")
        release_dt = _parse_utc(record["release_utc"], "release_utc") if record["release_utc"] is not None else None
        if cutoff_dt is not None:
            if received_dt > cutoff_dt:
                return "unavailable", "receipt_after_cutoff"
            if release_dt is not None and release_dt > cutoff_dt:
                return "unavailable", "release_after_cutoff"
        if release_dt is not None and release_dt > received_dt:
            return "unverified", "clock_conflict"
        if expires_dt <= now_dt:
            return "expired", "snapshot_expired"
        return "current", None

    def _lookup_unlocked(
        self,
        key: CacheKey,
        *,
        now_str: str,
        decision_cutoff_utc: str | None = None,
    ) -> CacheLookupResult:
        norm = key.normalized()
        key_id = hashlib.sha256(canonical_json(norm).encode("utf-8")).hexdigest()
        now_dt = _parse_utc(now_str, "now_utc")
        cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc") if decision_cutoff_utc is not None else None
        with self._read_conn() as db:
            revoked = {r[0] for r in db.execute("SELECT provider_id FROM revoked_providers").fetchall()}
            if norm["provider_id"] in revoked:
                return CacheLookupResult(
                    status="unavailable",
                    freshness_status="unavailable",
                    reason="rights_revoked",
                    record=None,
                    payload=None,
                    from_cache=False,
                    network_fetches=0,
                )
            row = db.execute(
                """
                SELECT key_id, canonical_key, provider_id, product_id, spatial_footprint, field,
                       member_id, revision, release_utc, received_utc, valid_start_utc, valid_end_utc,
                       expires_utc, licence, attribution, store_allowed, share_allowed, units,
                       evidence_kind, pricing_model, currency, unit_rate_microusd, cost_microusd,
                       byte_size, payload_sha256, metadata_json, metadata_sha256, payload
                FROM coverage_index
                WHERE key_id = ?
                """,
                (key_id,),
            ).fetchone()
        if row is None:
            return CacheLookupResult(
                status="unavailable",
                freshness_status="unavailable",
                reason="missing",
                record=None,
                payload=None,
                from_cache=False,
                network_fetches=0,
            )
        try:
            record, payload = self._row_to_record(row, include_payload=True)
        except PolicyError as exc:
            return CacheLookupResult(
                status="unavailable",
                freshness_status="unavailable",
                reason=exc.code,
                record=None,
                payload=None,
                from_cache=False,
                network_fetches=0,
            )
        freshness, reason = self._evaluate_row_eligibility(
            record, now_dt=now_dt, cutoff_dt=cutoff_dt, revoked=revoked
        )
        if reason is not None:
            return CacheLookupResult(
                status="unavailable",
                freshness_status=freshness,
                reason=reason,
                record=None,
                payload=None,
                from_cache=False,
                network_fetches=0,
            )
        return CacheLookupResult(
            status="hit",
            freshness_status="current",
            reason=None,
            record=record,
            payload=payload,
            from_cache=True,
            network_fetches=0,
        )

    def get(
        self,
        key: CacheKey,
        *,
        now_utc: str | None = None,
        decision_cutoff_utc: str | None = None,
    ) -> CacheLookupResult:
        """Read-only private DB lookup; never invokes any network callback or fallback."""
        now_str = self._current_utc(now_utc)
        return self._lookup_unlocked(key, now_str=now_str, decision_cutoff_utc=decision_cutoff_utc)

    def _validate_request(
        self,
        request: TransferRequest,
        *,
        now_str: str,
    ) -> tuple[dict[str, Any], str, str, dict[str, Any]]:
        """Validate transfer request completely before acquiring lock or network."""
        if not isinstance(request, TransferRequest):
            raise TransferRejectedError("invalid_input", "Expected TransferRequest.")
        norm = request.key.normalized()
        c_key = canonical_json(norm)
        key_id = hashlib.sha256(c_key.encode("utf-8")).hexdigest()
        now_dt = _parse_utc(now_str, "now_utc")
        expires_dt = _parse_utc(request.expires_utc, "expires_utc")
        expires_str = _format_utc(expires_dt)

        try:
            pricing_model, currency, unit_rate_micro, est_cost_micro, pricing_unit, pricing_evidence = (
                request.pricing.validate()
            )
            rights_dict = request.rights.validate()
            est_bytes = _require_nonneg_int(request.estimated_bytes, "estimated_bytes")
            units = _require_nonempty_str(request.units, "units", max_len=64)
            if type(request.evidence_kind) is not str or request.evidence_kind not in EVIDENCE_KINDS:
                raise TransferRejectedError(
                    "invalid_input",
                    f"'evidence_kind' must be one of: {', '.join(EVIDENCE_KINDS)}.",
                )
            metadata = {} if request.metadata is None else request.metadata
            if type(metadata) is not dict:
                raise TransferRejectedError("invalid_input", "'metadata' must be a dict or None.")
            _check_no_private_coords(metadata, "metadata.")
            metadata_json = canonical_json(metadata)

            if expires_dt <= now_dt:
                raise TransferRejectedError(
                    "expired_request",
                    f"Transfer window expired before network access (expires_utc={expires_str} <= now_utc={now_str}).",
                )

            cutoff_str = None
            if request.decision_cutoff_utc is not None:
                cutoff_dt = _parse_utc(request.decision_cutoff_utc, "decision_cutoff_utc")
                cutoff_str = _format_utc(cutoff_dt)
                if norm["release_utc"] is not None:
                    release_dt = _parse_utc(norm["release_utc"], "release_utc")
                    if release_dt > cutoff_dt:
                        raise TransferRejectedError(
                            "cutoff_incompatible",
                            "Requested release_utc is after decision_cutoff_utc; transfer rejected pre-network.",
                        )
        except TransferRejectedError as exc:
            self._record_rejection(
                key_id=key_id,
                provider_id=norm["provider_id"],
                product_id=norm["product_id"],
                code=exc.code,
                message=exc.message,
                now_str=now_str,
            )
            raise
        except PolicyError as exc:
            self._record_rejection(
                key_id=key_id,
                provider_id=norm["provider_id"],
                product_id=norm["product_id"],
                code=exc.code,
                message=exc.message,
                now_str=now_str,
            )
            raise TransferRejectedError(exc.code, exc.message) from exc

        validated = {
            "expires_utc": expires_str,
            "estimated_bytes": est_bytes,
            "units": units,
            "evidence_kind": request.evidence_kind,
            "metadata": metadata,
            "metadata_json": metadata_json,
            "pricing_model": pricing_model,
            "currency": currency,
            "unit_rate_microusd": unit_rate_micro,
            "estimated_cost_microusd": est_cost_micro,
            "pricing_unit": pricing_unit,
            "pricing_evidence": pricing_evidence,
            "rights": rights_dict,
            "decision_cutoff_utc": cutoff_str,
        }
        return norm, c_key, key_id, validated

    def _reserve_transfer(
        self,
        *,
        key_id: str,
        norm: dict[str, Any],
        validated: dict[str, Any],
        now_str: str,
    ) -> str:
        """Atomically check revocation, stopped state, and budget ceilings, then reserve."""
        transfer_id = str(uuid.uuid4())
        rejection: tuple[str, str] | None = None
        with self._transaction() as db:
            revoked = db.execute(
                "SELECT 1 FROM revoked_providers WHERE provider_id = ?",
                (norm["provider_id"],),
            ).fetchone()
            if revoked is not None:
                rejection = ("rights_revoked", "Provider rights revoked; transfer blocked pre-network.")
            else:
                state_row = db.execute(
                    "SELECT stopped, stop_reason FROM policy_state WHERE id = 1"
                ).fetchone()
                if state_row is not None and state_row[0]:
                    reason = state_row[1] or "ledger stopped after prior overrun"
                    rejection = ("ledger_stopped", f"Admission ledger stopped: {reason}")
                else:
                    used_reqs, used_bytes, used_cost = db.execute(
                        """
                        SELECT
                            COUNT(*),
                            COALESCE(SUM(CASE WHEN actual_bytes IS NOT NULL THEN actual_bytes ELSE reserved_bytes END), 0),
                            COALESCE(SUM(CASE WHEN actual_cost_microusd IS NOT NULL THEN actual_cost_microusd ELSE reserved_cost_microusd END), 0)
                        FROM transfer_ledger
                        WHERE state IN ('reserved', 'complete', 'failed')
                        """
                    ).fetchone()
                    est_bytes = validated["estimated_bytes"]
                    est_cost = validated["estimated_cost_microusd"]
                    if used_reqs + 1 > self.ceilings.max_requests:
                        rejection = (
                            "request_limit_exceeded",
                            f"Request ceiling exceeded ({used_reqs} + 1 > {self.ceilings.max_requests}).",
                        )
                    elif used_bytes + est_bytes > self.ceilings.max_bytes:
                        rejection = (
                            "byte_limit_exceeded",
                            f"Byte ceiling exceeded ({used_bytes} + {est_bytes} > {self.ceilings.max_bytes}).",
                        )
                    elif used_cost + est_cost > self.ceilings.max_cost_microusd:
                        rejection = (
                            "cost_limit_exceeded",
                            (
                                f"Cost ceiling exceeded ({_format_microusd(used_cost)} + "
                                f"{_format_microusd(est_cost)} > "
                                f"{_format_microusd(self.ceilings.max_cost_microusd)} USD)."
                            ),
                        )
                    else:
                        db.execute(
                            """
                            INSERT INTO transfer_ledger
                            (transfer_id, key_id, provider_id, product_id, pricing_model, currency,
                             reserved_bytes, actual_bytes, reserved_cost_microusd, actual_cost_microusd,
                             state, reason, created_utc, updated_utc)
                            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, NULL, 'reserved', NULL, ?, ?)
                            """,
                            (
                                transfer_id, key_id, norm["provider_id"], norm["product_id"],
                                validated["pricing_model"], validated["currency"],
                                est_bytes, est_cost, now_str, now_str,
                            ),
                        )
            if rejection is not None:
                self._insert_rejection_in_tx(
                    db, key_id, norm["provider_id"], norm["product_id"],
                    rejection[0], rejection[1], now_str,
                )
        if rejection is not None:
            raise TransferRejectedError(rejection[0], rejection[1])
        return transfer_id

    @staticmethod
    def _insert_rejection_in_tx(
        db: sqlite3.Connection,
        key_id: str | None,
        provider_id: str | None,
        product_id: str | None,
        code: str,
        message: str,
        now_str: str,
    ) -> None:
        db.execute(
            """
            INSERT INTO admission_audit
            (audit_id, key_id, provider_id, product_id, decision, code, message, created_utc)
            VALUES (?, ?, ?, ?, 'rejected', ?, ?, ?)
            """,
            (str(uuid.uuid4()), key_id, provider_id, product_id, code, message[:256], now_str),
        )

    def _fail_reservation(
        self,
        transfer_id: str,
        reason: str,
        *,
        now_str: str,
        stop_ledger: bool = False,
        actual_bytes: int | None = None,
        actual_cost_microusd: int | None = None,
    ) -> None:
        with self._transaction() as db:
            db.execute(
                """
                UPDATE transfer_ledger
                SET state='failed', reason=?, actual_bytes=COALESCE(?, actual_bytes),
                    actual_cost_microusd=COALESCE(?, actual_cost_microusd), updated_utc=?
                WHERE transfer_id=?
                """,
                (reason[:256], actual_bytes, actual_cost_microusd, now_str, transfer_id),
            )
            if stop_ledger:
                db.execute(
                    "UPDATE policy_state SET stopped=1, stop_reason=? WHERE id=1",
                    (reason[:256],),
                )

    def get_or_fetch(
        self,
        request: TransferRequest,
        fetch: Callable[[], FetchResult | bytes],
        *,
        now_utc: str | None = None,
    ) -> CacheLookupResult:
        """Return a valid cached record or perform one single-flight admitted fetch.

        Pre-network validation rejects unpriced, expired, cutoff-incompatible,
        revoked, private-coordinate, and over-budget requests before calling fetch.
        Concurrent callers for the identical canonical key share exactly one fetch.
        """
        now_str = self._current_utc(now_utc)
        norm, c_key, key_id, validated = self._validate_request(request, now_str=now_str)

        # Fast-path cache check before taking the single-flight lock.
        fast_hit = self._lookup_unlocked(
            request.key, now_str=now_str, decision_cutoff_utc=validated["decision_cutoff_utc"]
        )
        if fast_hit.status == "hit":
            return fast_hit
        if fast_hit.reason == "rights_revoked":
            self._record_rejection(
                key_id=key_id,
                provider_id=norm["provider_id"],
                product_id=norm["product_id"],
                code="rights_revoked",
                message="Provider rights revoked; transfer blocked pre-network.",
                now_str=now_str,
            )
            raise TransferRejectedError("rights_revoked", "Provider rights revoked; transfer blocked pre-network.")

        leader = False
        with self._inflight_lock:
            # Double-check after acquiring lock to avoid redundant fetches at flight boundary.
            warm_hit = self._lookup_unlocked(
                request.key, now_str=now_str, decision_cutoff_utc=validated["decision_cutoff_utc"]
            )
            if warm_hit.status == "hit":
                return warm_hit
            flight = self._inflight.get(key_id)
            if flight is None:
                flight = _InFlight()
                self._inflight[key_id] = flight
                leader = True

        if not leader:
            flight.event.wait()
            if flight.error is not None:
                raise flight.error
            assert flight.result is not None
            if flight.result.status == "fetched":
                return CacheLookupResult(
                    status="hit",
                    freshness_status=flight.result.freshness_status,
                    reason=flight.result.reason,
                    record=flight.result.record,
                    payload=flight.result.payload,
                    from_cache=True,
                    network_fetches=0,
                    shared_inflight=True,
                )
            return CacheLookupResult(
                status=flight.result.status,
                freshness_status=flight.result.freshness_status,
                reason=flight.result.reason,
                record=flight.result.record,
                payload=flight.result.payload,
                from_cache=False,
                network_fetches=0,
                shared_inflight=True,
            )

        transfer_id: str | None = None
        reservation_settled = False
        try:
            transfer_id = self._reserve_transfer(
                key_id=key_id, norm=norm, validated=validated, now_str=now_str
            )
            raw_result = fetch()
            if isinstance(raw_result, bytes):
                fetched = FetchResult(payload=raw_result)
            elif isinstance(raw_result, FetchResult):
                fetched = raw_result
            else:
                raise TransferRejectedError("fetch_failed", "Fetch callback must return FetchResult or bytes.")
            if not isinstance(fetched.payload, bytes):
                raise TransferRejectedError("fetch_failed", "Fetched payload must be bytes.")

            payload = fetched.payload
            actual_bytes = len(payload) if fetched.actual_bytes is None else _require_nonneg_int(
                fetched.actual_bytes, "actual_bytes"
            )
            if actual_bytes != len(payload):
                self._fail_reservation(
                    transfer_id, "payload_length_mismatch", now_str=now_str,
                    stop_ledger=True, actual_bytes=actual_bytes,
                )
                reservation_settled = True
                raise TransferRejectedError("fetch_failed", "actual_bytes does not match payload length.")
            if actual_bytes > validated["estimated_bytes"]:
                msg = f"Actual bytes ({actual_bytes}) exceeded reserved bytes ({validated['estimated_bytes']})."
                self._fail_reservation(
                    transfer_id, msg, now_str=now_str, stop_ledger=True, actual_bytes=actual_bytes
                )
                reservation_settled = True
                raise TransferRejectedError("byte_limit_exceeded", msg)

            if fetched.actual_cost_usd is None:
                actual_cost_micro = validated["estimated_cost_microusd"]
            else:
                actual_cost_micro = _to_microusd(fetched.actual_cost_usd, "actual_cost_usd")
            if actual_cost_micro > validated["estimated_cost_microusd"]:
                msg = (
                    f"Actual cost ({_format_microusd(actual_cost_micro)}) exceeded "
                    f"reserved cost ({_format_microusd(validated['estimated_cost_microusd'])} USD)."
                )
                self._fail_reservation(
                    transfer_id, msg, now_str=now_str, stop_ledger=True,
                    actual_bytes=actual_bytes, actual_cost_microusd=actual_cost_micro,
                )
                reservation_settled = True
                raise TransferRejectedError("cost_limit_exceeded", msg)

            if fetched.units is not None and fetched.units != validated["units"]:
                msg = f"Returned units '{fetched.units}' do not match expected '{validated['units']}'."
                self._fail_reservation(
                    transfer_id, msg, now_str=now_str,
                    actual_bytes=actual_bytes, actual_cost_microusd=actual_cost_micro,
                )
                reservation_settled = True
                raise TransferRejectedError("fetch_failed", msg)

            received_str = (
                _parse_utc_str(fetched.received_utc, "received_utc")
                if fetched.received_utc is not None
                else self._current_utc(now_utc)
            )
            received_dt = _parse_utc(received_str, "received_utc")

            # Use the earliest expiry declared by request or provider.
            expires_dt = _parse_utc(validated["expires_utc"], "expires_utc")
            if fetched.expires_utc is not None:
                prov_exp_dt = _parse_utc(fetched.expires_utc, "expires_utc")
                if prov_exp_dt < expires_dt:
                    expires_dt = prov_exp_dt
            expires_str = _format_utc(expires_dt)
            if expires_dt <= received_dt:
                msg = "Record expired before complete receipt was stored."
                self._fail_reservation(
                    transfer_id, msg, now_str=received_str,
                    actual_bytes=actual_bytes, actual_cost_microusd=actual_cost_micro,
                )
                reservation_settled = True
                raise TransferRejectedError("expired_request", msg)

            release_str = norm["release_utc"]
            if fetched.release_utc is not None:
                release_str = _parse_utc_str(fetched.release_utc, "release_utc")

            merged_meta = dict(validated["metadata"])
            if fetched.metadata is not None:
                if type(fetched.metadata) is not dict:
                    raise TransferRejectedError("fetch_failed", "Fetched metadata must be a dict.")
                _check_no_private_coords(fetched.metadata, "fetched.metadata.")
                merged_meta.update(fetched.metadata)
            metadata_json = canonical_json(merged_meta)

            rights = validated["rights"]
            payload_sha256 = hashlib.sha256(payload).hexdigest()
            meta_sha256 = _metadata_digest(
                c_key, received_str, expires_str, rights["licence"], rights["attribution"],
                rights["store_allowed"], rights["share_allowed"], validated["units"],
                validated["evidence_kind"], validated["pricing_model"], validated["currency"],
                validated["unit_rate_microusd"], actual_cost_micro, actual_bytes,
                payload_sha256, metadata_json,
            )

            with self._transaction() as db:
                revoked_now = db.execute(
                    "SELECT 1 FROM revoked_providers WHERE provider_id = ?",
                    (norm["provider_id"],),
                ).fetchone()
                if revoked_now is not None:
                    db.execute(
                        """
                        UPDATE transfer_ledger
                        SET state='failed', reason=?, actual_bytes=?, actual_cost_microusd=?, updated_utc=?
                        WHERE transfer_id=?
                        """,
                        ("rights_revoked_during_fetch", actual_bytes, actual_cost_micro, received_str, transfer_id),
                    )
                    self._insert_rejection_in_tx(
                        db, key_id, norm["provider_id"], norm["product_id"],
                        "rights_revoked", "Provider rights revoked during fetch; payload discarded.", received_str,
                    )
                    reservation_settled = True
                else:
                    db.execute(
                        """
                        INSERT OR REPLACE INTO coverage_index (
                            key_id, canonical_key, provider_id, product_id, spatial_footprint, field,
                            member_id, revision, release_utc, received_utc, valid_start_utc, valid_end_utc,
                            expires_utc, licence, attribution, store_allowed, share_allowed, units,
                            evidence_kind, pricing_model, currency, unit_rate_microusd, cost_microusd,
                            byte_size, payload_sha256, metadata_json, metadata_sha256, payload
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            key_id, c_key, norm["provider_id"], norm["product_id"],
                            norm["spatial_footprint"], norm["field"], norm["member_id"],
                            norm["revision"], release_str, received_str,
                            norm["valid_start_utc"], norm["valid_end_utc"], expires_str,
                            rights["licence"], rights["attribution"],
                            1 if rights["store_allowed"] else 0,
                            1 if rights["share_allowed"] else 0,
                            validated["units"], validated["evidence_kind"],
                            validated["pricing_model"], validated["currency"],
                            validated["unit_rate_microusd"], actual_cost_micro,
                            actual_bytes, payload_sha256, metadata_json, meta_sha256, payload,
                        ),
                    )
                    db.execute(
                        """
                        UPDATE transfer_ledger
                        SET state='complete', actual_bytes=?, actual_cost_microusd=?, updated_utc=?
                        WHERE transfer_id=?
                        """,
                        (actual_bytes, actual_cost_micro, received_str, transfer_id),
                    )
                    reservation_settled = True
            if revoked_now is not None:
                raise TransferRejectedError(
                    "rights_revoked", "Provider rights revoked during fetch; payload discarded."
                )

            # Enforce ADR 0001 strictly: even if stored with true received_utc for later cutoffs,
            # a late receipt MUST NOT be returned as usable for the earlier cutoff.
            cutoff_dt = (
                _parse_utc(validated["decision_cutoff_utc"], "decision_cutoff_utc")
                if validated["decision_cutoff_utc"] is not None
                else None
            )
            if cutoff_dt is not None and received_dt > cutoff_dt:
                outcome = CacheLookupResult(
                    status="unavailable",
                    freshness_status="unavailable",
                    reason="receipt_after_cutoff",
                    record=None,
                    payload=None,
                    from_cache=False,
                    network_fetches=1,
                )
            elif cutoff_dt is not None and release_str is not None and _parse_utc(release_str, "release_utc") > cutoff_dt:
                outcome = CacheLookupResult(
                    status="unavailable",
                    freshness_status="unavailable",
                    reason="release_after_cutoff",
                    record=None,
                    payload=None,
                    from_cache=False,
                    network_fetches=1,
                )
            else:
                stored = self._lookup_unlocked(
                    request.key, now_str=received_str, decision_cutoff_utc=validated["decision_cutoff_utc"]
                )
                outcome = CacheLookupResult(
                    status="fetched" if stored.status == "hit" else stored.status,
                    freshness_status=stored.freshness_status,
                    reason=stored.reason,
                    record=stored.record,
                    payload=stored.payload,
                    from_cache=False,
                    network_fetches=1,
                )
            flight.result = outcome
            return outcome
        except BaseException as exc:
            if transfer_id is not None and not reservation_settled:
                self._fail_reservation(
                    transfer_id,
                    f"{type(exc).__name__}: {exc}",
                    now_str=self._current_utc(now_utc),
                )
            flight.error = exc
            raise
        finally:
            with self._inflight_lock:
                self._inflight.pop(key_id, None)
            flight.event.set()

    def query_coverage(
        self,
        *,
        provider_id: str | None = None,
        product_id: str | None = None,
        spatial_footprint: str | None = None,
        field: str | None = None,
        member_id: str | None = None,
        now_utc: str | None = None,
        decision_cutoff_utc: str | None = None,
        include_unavailable: bool = False,
    ) -> list[dict[str, Any]]:
        """Query coverage index metadata (never blobs) with strict ADR 0001 filtering."""
        now_str = self._current_utc(now_utc)
        now_dt = _parse_utc(now_str, "now_utc")
        cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc") if decision_cutoff_utc is not None else None
        clauses: list[str] = []
        params: list[Any] = []
        for col, val in (
            ("provider_id", provider_id),
            ("product_id", product_id),
            ("spatial_footprint", spatial_footprint),
            ("field", field),
            ("member_id", member_id),
        ):
            if val is not None:
                clauses.append(f"{col} = ?")
                params.append(val)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT key_id, canonical_key, provider_id, product_id, spatial_footprint, field,
                   member_id, revision, release_utc, received_utc, valid_start_utc, valid_end_utc,
                   expires_utc, licence, attribution, store_allowed, share_allowed, units,
                   evidence_kind, pricing_model, currency, unit_rate_microusd, cost_microusd,
                   byte_size, payload_sha256, metadata_json, metadata_sha256, NULL
            FROM coverage_index
            {where}
            ORDER BY received_utc DESC, key_id ASC
        """
        results: list[dict[str, Any]] = []
        with self._read_conn() as db:
            revoked = {r[0] for r in db.execute("SELECT provider_id FROM revoked_providers").fetchall()}
            rows = db.execute(sql, params).fetchall()
        for row in rows:
            record, _ = self._row_to_record(row, include_payload=False)
            freshness, reason = self._evaluate_row_eligibility(
                record, now_dt=now_dt, cutoff_dt=cutoff_dt, revoked=revoked
            )
            if reason is None:
                results.append(dict(record, availability_status="available", freshness_status=freshness, reason=None))
            elif include_unavailable:
                results.append(dict(record, availability_status="unavailable", freshness_status=freshness, reason=reason))
        return results

    def revoke_provider(self, provider_id: str, reason: str, *, now_utc: str | None = None) -> int:
        """Revoke storage rights for a provider and purge its cached payloads."""
        pid = _require_nonempty_str(provider_id, "provider_id", pattern=_ID_RE)
        why = _require_nonempty_str(reason, "reason", max_len=256)
        now_str = self._current_utc(now_utc)
        with self._transaction() as db:
            db.execute(
                "INSERT OR REPLACE INTO revoked_providers (provider_id, revoked_utc, reason) VALUES (?, ?, ?)",
                (pid, now_str, why),
            )
            cursor = db.execute("DELETE FROM coverage_index WHERE provider_id = ?", (pid,))
            return cursor.rowcount

    def purge_expired(self, *, now_utc: str | None = None) -> int:
        """Evict expired cache payloads while preserving durable ledger totals."""
        now_str = self._current_utc(now_utc)
        now_dt = _parse_utc(now_str, "now_utc")
        with self._transaction() as db:
            rows = db.execute("SELECT key_id, expires_utc FROM coverage_index").fetchall()
            expired_ids = [
                kid for kid, exp in rows if _parse_utc(exp, "expires_utc") <= now_dt
            ]
            for kid in expired_ids:
                db.execute("DELETE FROM coverage_index WHERE key_id = ?", (kid,))
            return len(expired_ids)

    def ledger_summary(self) -> dict[str, Any]:
        """Return durable cost/byte/request ledger totals without exposing DB paths or payloads."""
        with self._read_conn() as db:
            used_reqs, used_bytes, used_cost = db.execute(
                """
                SELECT
                    COUNT(*),
                    COALESCE(SUM(CASE WHEN actual_bytes IS NOT NULL THEN actual_bytes ELSE reserved_bytes END), 0),
                    COALESCE(SUM(CASE WHEN actual_cost_microusd IS NOT NULL THEN actual_cost_microusd ELSE reserved_cost_microusd END), 0)
                FROM transfer_ledger
                WHERE state IN ('reserved', 'complete', 'failed')
                """
            ).fetchone()
            rejections = db.execute("SELECT COUNT(*) FROM admission_audit WHERE decision='rejected'").fetchone()[0]
            indexed = db.execute("SELECT COUNT(*) FROM coverage_index").fetchone()[0]
            stopped, stop_reason = db.execute("SELECT stopped, stop_reason FROM policy_state WHERE id=1").fetchone()
            revoked = [r[0] for r in db.execute("SELECT provider_id FROM revoked_providers ORDER BY provider_id").fetchall()]
        max_cost = self.ceilings.max_cost_microusd
        return {
            "schema_version": POLICY_SCHEMA_VERSION,
            "ceilings": self.ceilings.as_dict(),
            "used": {
                "requests": used_reqs,
                "bytes": used_bytes,
                "cost_usd": _format_microusd(used_cost),
                "cost_microusd": used_cost,
                "currency": "USD",
            },
            "remaining": {
                "requests": max(0, self.ceilings.max_requests - used_reqs),
                "bytes": max(0, self.ceilings.max_bytes - used_bytes),
                "cost_usd": _format_microusd(max(0, max_cost - used_cost)),
                "cost_microusd": max(0, max_cost - used_cost),
                "currency": "USD",
            },
            "stopped": bool(stopped),
            "stop_reason": stop_reason,
            "rejections_count": rejections,
            "indexed_count": indexed,
            "revoked_providers": revoked,
            "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }

    def rejection_audit(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """Return recent pre-network rejection audit records (opaque key_ids only)."""
        if type(limit) is not int or not (1 <= limit <= 1000):
            raise PolicyError("invalid_input", "'limit' must be an integer in 1..1000.")
        with self._read_conn() as db:
            rows = db.execute(
                """
                SELECT key_id, provider_id, product_id, decision, code, message, created_utc
                FROM admission_audit
                ORDER BY rowid DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "key_id": r[0],
                "provider_id": r[1],
                "product_id": r[2],
                "decision": r[3],
                "code": r[4],
                "message": r[5],
                "created_utc": r[6],
            }
            for r in rows
        ]
