"""Island of Newfoundland WeatherNext 3 ingestor & V4 adapter (M7.4.1 / #907).

Ingests the verified WeatherNext 3 ``res_0p1`` Zarr v3 sharded store
(``gs://weathernext_3_0_0_ensembles/zarr/predictions.zarr/res_0p1/``) cropped to
the full Island of Newfoundland bounding box (``46.5°–51.7°N, -59.5° to -52.5°W`` /
``300.5°–307.5°E``, grid shape ``53×71``) into the append-only local
``NLArchive`` store with Blosc2 compression and exact 64-member identity
(``0..63``).

Enforces the M7.1.2 audit findings (``docs/experiments/m7/audit/README.md``) and
ADR 0001 / ADR 0002 / ADR 0003:
- ``lat`` axis is **ascending** (``-90.0 .. +90.0``, step ``+0.1°``); ``lon`` is
  ``0.0 .. 359.9°E`` (step ``+0.1°``).
- ``OUTER = (1, 64, 24, 405, 360)``, ``INNER = (1, 64, 3, 45, 45)``.
- Full bbox overlaps **6 inner chunks** ``(30,66), (30,67), (30,68), (31,66),
  (31,67), (31,68)`` — all inside **1 single outer spatial shard** ``(3, 8)``.
  Configurable to ``5-chunk`` land-tight mode (omitting offshore/Labrador
  ``(31, 66)``, leaving those cells as ``NaN``, never ``0.0``).
- Readiness check (sentinel + ``is_processed == 1`` + ``max_lead_hours``) runs
  BEFORE reading any inner chunk. Unprocessed runs are skipped cleanly.
- Hard pre-transfer budget enforcement (``max_bytes``, ``max_requests``,
  ``max_cost_usd``; default cap ``$10.00`` USD) halts BEFORE any read that
  would exceed a ceiling.
- ADR 0003 1-hour licensing boundary: ``valid_utc < now - 1h`` transitions to
  ``tier="historical_archive"`` under ``CC BY 4.0`` (no purge);
  ``valid_utc >= now - 1h`` carries ``tier="live"`` with explicit
  ``expires_utc`` freshness metadata and experimental disclaimer.
- Zero live GCS calls in ``--dry-run`` or unit tests; live GCS Requester Pays
  execution uses ``GCSRangeTransport`` behind explicit ``--execute`` and
  ``--gcp-project <PROJECT>`` flags.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
import hashlib
import json
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
from typing import Any, Mapping, Protocol, Sequence
from urllib.parse import quote, urlparse

import numpy as np

from m4.wn3 import FIELDS as ALL_WN3_FIELDS, chunk_range, decode_index
from m4.wn3.native import (
    AXES as WN3_AXES,
    BLOSC as WN3_BLOSC_CODEC,
    BYTE_CODEC as WN3_BYTE_CODEC,
    EPOCH as WN3_EPOCH,
    INDEX_CODECS as WN3_INDEX_CODECS,
    INNER as WN3_INNER_SHAPE,
    OUTER as WN3_OUTER_SHAPE,
    P as WN3_ZARR_PREFIX,
    R as WN3_RES_PREFIX,
)

from .nl_archive import (
    NL_ISLAND_BBOX,
    NLArchive,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    _format_utc,
    parse_rfc3339_instant,
    to_st_johns_display,
)
from .provider_cache_policy import (
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
)
from .v4_cloud_inputs import CLOUD_FIELDS
from .v4_live_scenarios import (
    DEFAULT_CLOUD_RECONCILIATION,
    DEFAULT_MAX_UNION_RESIDUAL,
    build_matched_directional_scenarios,
)
from .wn3_refresh import (
    ALLOWED_FIELD_UNITS,
    CANONICAL_FIELD_UNITS,
    GRID_HEIGHT,
    GRID_WIDTH,
    MAX_LEAD_HOURS,
    MEMBER_COUNT,
    MEMBER_LABELS,
    MEMBERS,
    MIN_LEAD_HOURS,
    WN3_REFRESH_SCHEMA_VERSION,
)

try:
    import httpx as _httpx  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - surfaced explicitly when creating GCSRangeTransport
    _httpx = None

try:
    from numcodecs import Blosc as _NumBlosc  # type: ignore[import-untyped]
    from numcodecs import Zstd as _NumZstd  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - surfaced explicitly when decoding
    _NumBlosc = None
    _NumZstd = None


SOURCE_ID = "weathernext-3"
ARCHIVE_GRID_ID = "nl-island-wn3-0p1"
BUCKET_NAME = "weathernext_3_0_0_ensembles"
DEFAULT_WN3_BUCKET = BUCKET_NAME
GCS_REGION = "us-east1"
GCS_JSON_API_BASE = "https://storage.googleapis.com"
GCS_ALLOWED_HOSTS: frozenset[str] = frozenset({"storage.googleapis.com"})
GCS_TRANSIENT_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
DEFAULT_GCS_TIMEOUT_S = 30.0
DEFAULT_GCS_MAX_RETRIES = 3
DEFAULT_GCS_BACKOFF_BASE_S = 0.25
DEFAULT_GCS_BACKOFF_MAX_S = 4.0
STORE_URI = f"gs://{BUCKET_NAME}/zarr/predictions.zarr/res_0p1/"
INGEST_SCHEMA_VERSION = "avalon-nl-wn3-ingest/v1"

_SAFE_GCP_PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
_SAFE_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]$")
_CONTENT_RANGE_RE = re.compile(r"^bytes (\d+)-(\d+)/(\d+)$")
_TOKEN_SANITIZE_RE = re.compile(
    r"(?i)(?:bearer\s+|access[_-]?token[=:]\s*|ya29\.)[A-Za-z0-9._\-+/=]{4,}"
)

# Verified M7.1.2 spatial geometry (ascending lat: -90.0..+90.0, lon: 0.0..359.9E)
LAT_MIN_IDX = 1365  # 46.5°N
LAT_MAX_IDX = 1417  # 51.7°N (inclusive)
LON_MIN_IDX = 3005  # 300.5°E (-59.5°W)
LON_MAX_IDX = 3075  # 307.5°E (-52.5°W, inclusive)

NL_GRID_HEIGHT = LAT_MAX_IDX - LAT_MIN_IDX + 1  # 53
NL_GRID_WIDTH = LON_MAX_IDX - LON_MIN_IDX + 1   # 71

OUTER_TIME_SIZE = WN3_OUTER_SHAPE[2]  # 24
OUTER_LAT_SIZE = WN3_OUTER_SHAPE[3]   # 405
OUTER_LON_SIZE = WN3_OUTER_SHAPE[4]   # 360

INNER_TIME_SIZE = WN3_INNER_SHAPE[2]  # 3
INNER_LAT_SIZE = WN3_INNER_SHAPE[3]   # 45
INNER_LON_SIZE = WN3_INNER_SHAPE[4]   # 45

INNER_PER_OUTER_TIME = OUTER_TIME_SIZE // INNER_TIME_SIZE  # 8
INNER_PER_OUTER_LAT = OUTER_LAT_SIZE // INNER_LAT_SIZE     # 9
INNER_PER_OUTER_LON = OUTER_LON_SIZE // INNER_LON_SIZE     # 8
SHARD_INDEX_SHAPE: tuple[int, int, int] = (
    INNER_PER_OUTER_TIME,
    INNER_PER_OUTER_LAT,
    INNER_PER_OUTER_LON,
)
SHARD_INDEX_BYTES = math.prod(SHARD_INDEX_SHAPE) * 16 + 4  # 9,220 bytes
INNER_CHUNK_UNCOMPRESSED_BYTES = math.prod(WN3_INNER_SHAPE) * 4  # 1,555,200 bytes

# Exact outer spatial shard covering the entire Island of Newfoundland bbox
OUTER_SPATIAL_SHARD: tuple[int, int] = (3, 8)

# Inner (y_chunk, x_chunk) coordinates overlapping the NL island bbox
FULL_BBOX_CHUNKS: tuple[tuple[int, int], ...] = (
    (30, 66),
    (30, 67),
    (30, 68),
    (31, 66),
    (31, 67),
    (31, 68),
)
LAND_TIGHT_CHUNKS: tuple[tuple[int, int], ...] = (
    (30, 66),
    (30, 67),
    (30, 68),
    (31, 67),
    (31, 68),
)
CHUNK_MODES: dict[str, tuple[tuple[int, int], ...]] = {
    "6-chunk": FULL_BBOX_CHUNKS,
    "5-chunk": LAND_TIGHT_CHUNKS,
}

# Field presets (default: 4 cloud fields per M7.1.2 cost audit)
DEFAULT_CLOUD_FIELDS: tuple[str, ...] = tuple(CLOUD_FIELDS)
ALL_EIGHT_FIELDS: tuple[str, ...] = tuple(ALL_WN3_FIELDS)

# M7.1.2 Requester Pays GCS pricing & empirical chunk sizes (audited 2026-12-24)
CLASS_B_USD_PER_1000_OPS = Decimal("0.0004")
EGRESS_USD_PER_GIB = Decimal("0.12")
BYTES_PER_GIB = Decimal(1024 ** 3)
EMPIRICAL_CHUNK_MEAN_BYTES = 981_154
EMPIRICAL_CHUNK_MAX_BYTES = 1_220_200
CONTROL_GETS_PER_RUN = 12
CONTROL_BYTES_PER_RUN = 100_000
SUFFIX_DESCRIPTOR_GETS_PER_SHARD = 2  # 1 metadata/descriptor + 1 suffix range GET

DEFAULT_DAYS_BACK = 14
DEFAULT_MAX_COST_USD = Decimal("10.00")
DEFAULT_LIVE_TTL_HOURS = 15 * 24  # 360h private retention horizon (ADR 0003)
DEFAULT_MAX_CHUNK_READ_BYTES = 8 * 1024 ** 2
MAX_COORDINATE_BYTES = 8 * 1024 ** 2
DEFAULT_MAX_WORKERS = 8
MAX_WORKERS_LIMIT = 32

# ADR 0003 licensing & attribution constants
PROVIDER_ATTRIBUTION = "Google WeatherNext 3 (Google LLC)"
LICENCE_HISTORICAL_CC_BY = "CC BY 4.0 (Google LLC; valid_utc >= 1h old)"
LICENCE_LIVE_EXPERIMENTAL = (
    "owner-personal-experiment-private-no-redistribution "
    "(GDM Real-Time Weather Forecasting Experimental Data Terms of Use)"
)
EXPERIMENTAL_DISCLAIMER = (
    "Experimental AI weather prediction; not an official Environment and Climate "
    "Change Canada forecast, watch, or warning."
)

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)

# Canonical 1D axes for the cropped 53×71 Island of Newfoundland grid
NL_GRID_LAT_AXIS: np.ndarray = np.round(
    np.arange(LAT_MIN_IDX, LAT_MAX_IDX + 1, dtype=np.float64) * 0.1 - 90.0, 1
)
NL_GRID_LON_AXIS: np.ndarray = np.round(
    np.arange(LON_MIN_IDX, LON_MAX_IDX + 1, dtype=np.float64) * 0.1, 1
)


class WN3IngestError(ValueError):
    """Base error for Island of Newfoundland WeatherNext 3 ingestion."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class BudgetExceededError(WN3IngestError):
    """Raised BEFORE any transfer that would exceed max_requests, max_bytes, or max_cost_usd."""


class RunReadinessError(WN3IngestError):
    """Raised when a run fails readiness checks (e.g. is_processed != 1)."""


@dataclass(frozen=True)
class ObjectMeta:
    """Metadata returned by a HEAD/descriptor check on a GCS object."""

    name: str
    size: int
    generation: str


@dataclass(frozen=True)
class ObjectResponse:
    """Full object read response pinned to a GCS generation."""

    name: str
    payload: bytes
    size: int
    generation: str
    received_utc: str
    release_utc: str | None = None


@dataclass(frozen=True)
class RangeResponse:
    """Byte-range response pinned to a GCS generation."""

    name: str
    payload: bytes
    start: int
    end: int
    object_size: int
    generation: str
    content_range: str
    received_utc: str
    release_utc: str | None = None


class RangeTransport(Protocol):
    """Minimal byte-range object store transport (injected in tests; GCSRangeTransport live)."""

    def head_object(self, name: str) -> ObjectMeta:
        ...

    def read_object(self, name: str, *, expected_generation: str | None = None) -> ObjectResponse:
        ...

    def read_range(
        self,
        name: str,
        start: int,
        end: int,
        *,
        expected_generation: str | None = None,
    ) -> RangeResponse:
        ...


def validate_gcp_project(gcp_project: str | None) -> str:
    """Validate an explicit GCP billing project ID for Requester Pays GCS access."""
    if type(gcp_project) is not str:
        raise WN3IngestError(
            "gcp_project_required",
            "Explicit GCP billing project ID is required for GCS Requester Pays access.",
        )
    cleaned = gcp_project.strip()
    if not cleaned:
        raise WN3IngestError(
            "gcp_project_required",
            "Explicit GCP billing project ID is required for GCS Requester Pays access.",
        )
    if not _SAFE_GCP_PROJECT_RE.fullmatch(cleaned):
        raise WN3IngestError(
            "gcp_project_required",
            "GCP project ID must be 6..30 lowercase letters, digits, or hyphens starting with a letter and ending with a letter or digit.",
        )
    return cleaned


def _sanitize_gcs_error(message: str, token: str | None = None) -> str:
    text = str(message)
    if token:
        text = text.replace(token, "<redacted>")
    text = _TOKEN_SANITIZE_RE.sub("<redacted>", text)
    return " ".join(text.split())[:300]


def _default_gcs_token_provider() -> str:
    """Resolve an OAuth Bearer token from env or ``gcloud auth print-access-token``.

    Never logs, prints, or embeds token material in exception messages.
    """
    env_tok = os.environ.get("GOOGLE_OAUTH_ACCESS_TOKEN")
    if env_tok is not None and env_tok.strip():
        cleaned = env_tok.strip()
        if any(ch.isspace() for ch in cleaned):
            raise WN3IngestError(
                "gcs_auth_unavailable",
                "GOOGLE_OAUTH_ACCESS_TOKEN contains whitespace and cannot be used.",
            )
        return cleaned
    try:
        proc = subprocess.run(
            ["gcloud", "auth", "print-access-token"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        raise WN3IngestError(
            "gcs_auth_unavailable",
            "No GCS OAuth access token available (set GOOGLE_OAUTH_ACCESS_TOKEN or authenticate with gcloud).",
        ) from None
    if proc.returncode != 0:
        raise WN3IngestError(
            "gcs_auth_unavailable",
            "gcloud auth print-access-token failed; run gcloud auth login or set GOOGLE_OAUTH_ACCESS_TOKEN.",
        )
    cleaned = proc.stdout.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise WN3IngestError(
            "gcs_auth_unavailable",
            "GCS OAuth token provider returned an empty or malformed token.",
        )
    return cleaned


def _parse_release_utc_from_headers(headers: Mapping[str, str]) -> str | None:
    raw = headers.get("last-modified")
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw.strip())
    except (TypeError, ValueError, IndexError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return _format_utc(dt)


def _extract_generation(
    headers: Mapping[str, str],
    *,
    object_name: str,
    expected_generation: str | None = None,
) -> str:
    gen = headers.get("x-goog-generation", "").strip()
    if not gen or not gen.isdecimal():
        raise WN3IngestError(
            "missing_generation",
            f"Missing or invalid x-goog-generation header for {object_name}.",
        )
    if expected_generation is not None and gen != expected_generation:
        raise WN3IngestError(
            "generation_mismatch",
            f"Generation mismatch for {object_name}: expected {expected_generation}, got {gen}.",
        )
    return gen


def _parse_content_range(header_value: str, expected_start: int, expected_end: int) -> int:
    match = _CONTENT_RANGE_RE.fullmatch(header_value)
    if match is None:
        raise WN3IngestError(
            "range_mismatch",
            f"Invalid or missing Content-Range header: {header_value!r}.",
        )
    got_start, got_end, total = (int(g) for g in match.groups())
    if got_start != expected_start or got_end != expected_end or got_start > got_end or got_end >= total:
        raise WN3IngestError(
            "range_mismatch",
            f"Content-Range {header_value!r} does not match requested bytes {expected_start}-{expected_end}.",
        )
    return total


def _extract_safe_gcs_error_detail(response: Any, *, token: str | None) -> str:
    try:
        body = response.json()
        if isinstance(body, Mapping):
            err = body.get("error")
            if isinstance(err, Mapping) and isinstance(err.get("message"), str):
                return _sanitize_gcs_error(err["message"], token=token)
    except Exception:  # noqa: BLE001 - fall back to sanitized text snippet
        pass
    try:
        raw_text = response.text
        if isinstance(raw_text, str) and raw_text.strip():
            return _sanitize_gcs_error(raw_text[:240], token=token)
    except Exception:  # noqa: BLE001 - never fail while formatting error
        pass
    return ""


class GCSRangeTransport:
    """GCS JSON API Requester Pays ``RangeTransport`` with generation pinning.

    - Enforces explicit GCP billing project (``userProject`` query parameter and
      ``x-goog-user-project`` header).
    - Uses ``Authorization: Bearer <token>`` cached in memory with a single
      automatic refresh on HTTP 401. Never prints, logs, or leaks tokens.
    - Retries transient HTTP ``429/500/502/503/504`` and transport errors with
      bounded exponential backoff.
    - Disables redirects and rejects any redirect response (especially
      cross-host redirects) so Bearer tokens never leave ``storage.googleapis.com``.
    """

    def __init__(
        self,
        gcp_project: str,
        bucket: str = DEFAULT_WN3_BUCKET,
        *,
        token_provider: Callable[[], str] | None = None,
        client: Any | None = None,
        timeout_s: float = DEFAULT_GCS_TIMEOUT_S,
        max_retries: int = DEFAULT_GCS_MAX_RETRIES,
        backoff_base_s: float = DEFAULT_GCS_BACKOFF_BASE_S,
        backoff_max_s: float = DEFAULT_GCS_BACKOFF_MAX_S,
        now_fn: Callable[[], datetime] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.gcp_project = validate_gcp_project(gcp_project)
        if type(bucket) is not str or not _SAFE_BUCKET_RE.fullmatch(bucket.strip()):
            raise WN3IngestError("invalid_bucket", "Invalid GCS bucket name.")
        self.bucket = bucket.strip()
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or not math.isfinite(timeout_s) or timeout_s <= 0:
            raise WN3IngestError("invalid_config", "'timeout_s' must be a positive finite number.")
        if type(max_retries) is not int or max_retries < 0:
            raise WN3IngestError("invalid_config", "'max_retries' must be a non-negative integer.")
        if backoff_base_s < 0 or backoff_max_s < backoff_base_s:
            raise WN3IngestError("invalid_config", "Invalid retry backoff bounds.")

        self.timeout_s = float(timeout_s)
        self.max_retries = max_retries
        self.backoff_base_s = float(backoff_base_s)
        self.backoff_max_s = float(backoff_max_s)
        self._token_provider = token_provider or _default_gcs_token_provider
        self._token_lock = threading.Lock()
        self._cached_token: str | None = None
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self._sleep_fn = sleep_fn or time.sleep
        self._closed = False

        if client is None:
            if _httpx is None:
                raise WN3IngestError(
                    "httpx_unavailable",
                    "httpx is required for live GCS Requester Pays access.",
                )
            self._client = _httpx.Client(
                timeout=self.timeout_s,
                follow_redirects=False,
            )
            self._owns_client = True
        else:
            self._client = client
            self._owns_client = False

    def __repr__(self) -> str:
        return f"GCSRangeTransport(bucket={self.bucket!r}, gcp_project={self.gcp_project!r})"

    def __enter__(self) -> GCSRangeTransport:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            with self._token_lock:
                self._cached_token = None
            if self._owns_client:
                self._client.close()

    def _utc_now(self) -> datetime:
        dt = self._now_fn()
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    def _get_token(self, *, force_refresh: bool = False, failed_token: str | None = None) -> str:
        with self._token_lock:
            if not force_refresh and self._cached_token:
                return self._cached_token
            if (
                force_refresh
                and self._cached_token
                and failed_token is not None
                and self._cached_token != failed_token
            ):
                return self._cached_token
            self._cached_token = None
            try:
                raw = self._token_provider()
            except WN3IngestError:
                raise
            except Exception as exc:  # noqa: BLE001 - sanitize without chaining secret text
                raise WN3IngestError(
                    "gcs_auth_unavailable",
                    f"GCS OAuth token provider failed ({type(exc).__name__}).",
                ) from None
            if type(raw) is not str:
                raise WN3IngestError(
                    "gcs_auth_unavailable",
                    "GCS OAuth token provider returned a non-string token.",
                )
            cleaned = raw.strip()
            if not cleaned or any(ch.isspace() for ch in cleaned):
                raise WN3IngestError(
                    "gcs_auth_unavailable",
                    "GCS OAuth token provider returned an empty or malformed token.",
                )
            self._cached_token = cleaned
            return cleaned

    def _object_url(self, object_name: str) -> str:
        if type(object_name) is not str or not object_name or "\x00" in object_name:
            raise WN3IngestError(
                "invalid_object_name",
                "GCS object name must be a non-empty string without null bytes.",
            )
        encoded = quote(object_name, safe="")
        return f"{GCS_JSON_API_BASE}/storage/v1/b/{self.bucket}/o/{encoded}"

    def _retry_delay(self, attempt: int, retry_after_header: str | None) -> float:
        base_delay = min(self.backoff_max_s, self.backoff_base_s * (2 ** attempt))
        if retry_after_header:
            raw = retry_after_header.strip()
            try:
                parsed = float(raw)
                if math.isfinite(parsed) and parsed >= 0:
                    return min(self.backoff_max_s, max(base_delay, parsed))
            except ValueError:
                pass
        return base_delay

    def _request(
        self,
        object_name: str,
        *,
        params: Mapping[str, str],
        expected_statuses: tuple[int, ...],
        range_header: str | None = None,
    ) -> Any:
        if self._closed:
            raise WN3IngestError("transport_closed", "GCSRangeTransport is closed.")
        url = self._object_url(object_name)
        refreshed_auth = False
        retry_attempt = 0

        while True:
            token = self._get_token()
            headers: dict[str, str] = {
                "Authorization": f"Bearer {token}",
                "x-goog-user-project": self.gcp_project,
            }
            if range_header is not None:
                headers["Range"] = range_header

            try:
                response = self._client.get(
                    url,
                    params=params,
                    headers=headers,
                    follow_redirects=False,
                )
            except Exception as exc:
                is_transport_err = (
                    (_httpx is not None and isinstance(exc, _httpx.TransportError))
                    or isinstance(exc, OSError)
                )
                if not is_transport_err:
                    safe_msg = _sanitize_gcs_error(str(exc), token=token)
                    raise WN3IngestError(
                        "gcs_transport_error",
                        f"GCS request error for {object_name}: {safe_msg}",
                    ) from None
                if retry_attempt < self.max_retries:
                    delay = self._retry_delay(retry_attempt, None)
                    self._sleep_fn(delay)
                    retry_attempt += 1
                    continue
                safe_msg = _sanitize_gcs_error(str(exc), token=token)
                raise WN3IngestError(
                    "gcs_transport_error",
                    f"GCS request failed after {self.max_retries} retries for {object_name}: {safe_msg}",
                ) from None

            status = int(response.status_code)
            if status in (301, 302, 303, 307, 308):
                location = response.headers.get("location", "")
                parsed = urlparse(location)
                if parsed.scheme != "https" or parsed.hostname not in GCS_ALLOWED_HOSTS:
                    raise WN3IngestError(
                        "gcs_redirect_rejected",
                        f"Refusing cross-host or insecure GCS redirect (HTTP {status}) for {object_name}.",
                    )
                raise WN3IngestError(
                    "gcs_redirect_rejected",
                    f"Refusing unexpected GCS redirect (HTTP {status}) for {object_name}.",
                )

            if status == 401:
                if not refreshed_auth:
                    refreshed_auth = True
                    self._get_token(force_refresh=True, failed_token=token)
                    continue
                raise WN3IngestError(
                    "gcs_auth_unauthorized",
                    f"GCS returned HTTP 401 after token refresh for {object_name}.",
                )

            if status in GCS_TRANSIENT_STATUS_CODES:
                if retry_attempt < self.max_retries:
                    delay = self._retry_delay(retry_attempt, response.headers.get("retry-after"))
                    self._sleep_fn(delay)
                    retry_attempt += 1
                    continue
                raise WN3IngestError(
                    "gcs_http_error",
                    f"GCS returned transient HTTP {status} after {self.max_retries} retries for {object_name}.",
                )

            if status == 412 and "ifGenerationMatch" in params:
                raise WN3IngestError(
                    "generation_mismatch",
                    f"GCS generation precondition failed (HTTP 412) for {object_name}.",
                )

            if status in expected_statuses:
                return response

            if range_header is not None and status == 200:
                raise WN3IngestError(
                    "range_mismatch",
                    f"GCS returned HTTP 200 instead of 206 Partial Content for range request {range_header} on {object_name}.",
                )

            detail = _extract_safe_gcs_error_detail(response, token=token)
            suffix = f": {detail}" if detail else ""
            raise WN3IngestError(
                "gcs_http_error",
                f"GCS returned HTTP {status} for {object_name}{suffix}.",
            )

    def _validate_expected_generation(self, expected_generation: str | None) -> str | None:
        if expected_generation is None:
            return None
        gen = str(expected_generation).strip()
        if not gen or not gen.isdecimal():
            raise WN3IngestError(
                "invalid_generation",
                "expected_generation must be a decimal generation string.",
            )
        return gen

    def head_object(self, name: str) -> ObjectMeta:
        """Fetch object size and generation via GCS JSON metadata endpoint."""
        resp = self._request(
            name,
            params={"fields": "name,size,generation", "userProject": self.gcp_project},
            expected_statuses=(200,),
        )
        try:
            data = resp.json()
        except Exception:
            raise WN3IngestError(
                "invalid_metadata",
                f"GCS metadata response for {name} is not valid JSON.",
            ) from None
        if not isinstance(data, Mapping):
            raise WN3IngestError("invalid_metadata", f"GCS metadata for {name} must be a JSON object.")
        resp_name = data.get("name")
        if resp_name is not None and resp_name != name:
            raise WN3IngestError("invalid_metadata", f"GCS metadata name mismatch for {name}.")
        raw_size = data.get("size")
        raw_gen = data.get("generation")
        if isinstance(raw_size, bool) or not str(raw_size).isdecimal():
            raise WN3IngestError("invalid_metadata", f"GCS metadata missing valid size for {name}.")
        if isinstance(raw_gen, bool) or not str(raw_gen).isdecimal():
            raise WN3IngestError("missing_generation", f"GCS metadata missing valid generation for {name}.")
        return ObjectMeta(name=name, size=int(raw_size), generation=str(raw_gen))

    def read_object(self, name: str, *, expected_generation: str | None = None) -> ObjectResponse:
        """Read a full GCS object via ``alt=media`` pinned to optional generation."""
        pinned = self._validate_expected_generation(expected_generation)
        params: dict[str, str] = {"alt": "media", "userProject": self.gcp_project}
        if pinned is not None:
            params["ifGenerationMatch"] = pinned
        resp = self._request(name, params=params, expected_statuses=(200,))
        gen = _extract_generation(resp.headers, object_name=name, expected_generation=pinned)
        payload = bytes(resp.content)
        received_utc = _format_utc(self._utc_now())
        release_utc = _parse_release_utc_from_headers(resp.headers)
        return ObjectResponse(
            name=name,
            payload=payload,
            size=len(payload),
            generation=gen,
            received_utc=received_utc,
            release_utc=release_utc,
        )

    def read_range(
        self,
        name: str,
        start: int,
        end: int,
        *,
        expected_generation: str | None = None,
    ) -> RangeResponse:
        """Read inclusive byte range ``[start, end]`` via GCS ``alt=media``."""
        if type(start) is not int or type(end) is not int or start < 0 or end < start:
            raise WN3IngestError(
                "invalid_range",
                f"Invalid byte range [{start!r}, {end!r}] for {name}.",
            )
        pinned = self._validate_expected_generation(expected_generation)
        params: dict[str, str] = {"alt": "media", "userProject": self.gcp_project}
        if pinned is not None:
            params["ifGenerationMatch"] = pinned
        resp = self._request(
            name,
            params=params,
            range_header=f"bytes={start}-{end}",
            expected_statuses=(206,),
        )
        gen = _extract_generation(resp.headers, object_name=name, expected_generation=pinned)
        content_range = resp.headers.get("content-range", "").strip()
        object_size = _parse_content_range(content_range, expected_start=start, expected_end=end)
        payload = bytes(resp.content)
        expected_len = end - start + 1
        if len(payload) != expected_len:
            raise WN3IngestError(
                "range_mismatch",
                f"Received {len(payload)} bytes for {name} range {start}-{end} (expected {expected_len}).",
            )
        received_utc = _format_utc(self._utc_now())
        release_utc = _parse_release_utc_from_headers(resp.headers)
        return RangeResponse(
            name=name,
            payload=payload,
            start=start,
            end=end,
            object_size=object_size,
            generation=gen,
            content_range=content_range,
            received_utc=received_utc,
            release_utc=release_utc,
        )


@dataclass(frozen=True)
class NLSitePoint:
    """Named Island of Newfoundland site point for archive extraction."""

    site_id: str
    lat: float
    lon: float


@dataclass(frozen=True)
class PlannedRead:
    """One planned GCS shard-suffix or inner-chunk byte-range read."""

    kind: str  # "control" | "shard_suffix" | "inner_chunk"
    run_utc: str
    field: str | None
    outer_time_idx: int | None
    inner_time_idx: int | None
    lead_hours: tuple[int, ...]
    chunk_yx: tuple[int, int] | None
    outer_shard_yx: tuple[int, int] | None
    object_path: str
    estimated_requests: int
    estimated_bytes: int
    estimated_cost_usd: Decimal


def estimate_cost_usd(
    *,
    requests: int,
    compressed_bytes: int,
    class_b_per_1000: Decimal = CLASS_B_USD_PER_1000_OPS,
    egress_per_gib: Decimal = EGRESS_USD_PER_GIB,
) -> Decimal:
    """Compute conservative GCS Requester Pays USD cost (Class B ops + NA egress)."""
    req_cost = (Decimal(requests) / Decimal(1000)) * class_b_per_1000
    egress_cost = (Decimal(compressed_bytes) / BYTES_PER_GIB) * egress_per_gib
    return req_cost + egress_cost


def _to_decimal(value: Decimal | int | float | str, label: str) -> Decimal:
    if isinstance(value, bool):
        raise WN3IngestError("invalid_budget", f"'{label}' must be numeric, not bool.")
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise WN3IngestError("invalid_budget", f"'{label}' is not a valid decimal number.") from exc
    if not dec.is_finite() or dec < 0:
        raise WN3IngestError("invalid_budget", f"'{label}' must be finite and >= 0.")
    return dec


def _parse_utc(value: Any, label: str) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise WN3IngestError("invalid_timestamp", f"{label}: datetime must be UTC-aware.")
        return value
    try:
        return parse_rfc3339_instant(value, label)
    except ValueError as exc:
        raise WN3IngestError("invalid_timestamp", f"{label}: {exc}") from exc


def _resolve_chunks(chunk_mode: str) -> tuple[tuple[int, int], ...]:
    if chunk_mode not in CHUNK_MODES:
        raise WN3IngestError(
            "invalid_chunk_mode",
            f"Unsupported chunk_mode '{chunk_mode}'; expected one of: {', '.join(sorted(CHUNK_MODES))}.",
        )
    return CHUNK_MODES[chunk_mode]


def _resolve_fields(fields: str | Sequence[str]) -> tuple[str, ...]:
    if isinstance(fields, str):
        if fields == "cloud4":
            return DEFAULT_CLOUD_FIELDS
        if fields == "all8":
            return ALL_EIGHT_FIELDS
        raise WN3IngestError("invalid_field", f"Unknown field preset '{fields}'; use 'cloud4' or 'all8'.")
    if not fields:
        raise WN3IngestError("invalid_field", "At least one WeatherNext 3 field is required.")
    seen: set[str] = set()
    out: list[str] = []
    for f in fields:
        if type(f) is not str or f not in ALLOWED_FIELD_UNITS:
            raise WN3IngestError("invalid_field", f"Unsupported WeatherNext 3 field '{f}'.")
        if f in seen:
            raise WN3IngestError("invalid_field", f"Duplicate field '{f}'.")
        seen.add(f)
        out.append(f)
    return tuple(out)


def global_cell_for_lat_lon(lat: float, lon: float) -> tuple[int, int, int]:
    """Return ``(lat_idx, lon_idx, global_cell_id)`` on the ascending ``res_0p1`` grid."""
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise WN3IngestError("invalid_coordinate", "lat/lon must be finite numbers.")
    if not (-90.0 <= lat <= 90.0):
        raise WN3IngestError("invalid_coordinate", "lat must lie within [-90, 90].")
    lon_e = lon % 360.0
    lat_idx = int(round((lat + 90.0) * 10.0))
    lon_idx = int(round(lon_e * 10.0)) % GRID_WIDTH
    if not (0 <= lat_idx < GRID_HEIGHT):
        raise WN3IngestError("invalid_coordinate", "lat index out of range.")
    return lat_idx, lon_idx, lat_idx * GRID_WIDTH + lon_idx


def chunk_for_lat_lon(lat: float, lon: float) -> tuple[tuple[int, int], tuple[int, int]]:
    """Return ``(inner_chunk_yx, outer_shard_yx)`` for a ``(lat, lon)`` coordinate."""
    lat_idx, lon_idx, _ = global_cell_for_lat_lon(lat, lon)
    return (
        (lat_idx // INNER_LAT_SIZE, lon_idx // INNER_LON_SIZE),
        (lat_idx // OUTER_LAT_SIZE, lon_idx // OUTER_LON_SIZE),
    )


def nl_grid_indices_for_lat_lon(lat: float, lon: float) -> tuple[int, int]:
    """Return ``(row, col)`` within the ``53×71`` Island of Newfoundland grid."""
    lat_idx, lon_idx, _ = global_cell_for_lat_lon(lat, lon)
    if not (LAT_MIN_IDX <= lat_idx <= LAT_MAX_IDX and LON_MIN_IDX <= lon_idx <= LON_MAX_IDX):
        raise WN3IngestError("out_of_bounds", "Coordinate is outside the Island of Newfoundland bbox.")
    return lat_idx - LAT_MIN_IDX, lon_idx - LON_MIN_IDX


def nl_grid_meta(*, chunk_mode: str = "6-chunk") -> dict[str, Any]:
    """Build canonical ``NLArchive`` ``grid_meta`` for the cropped ``53×71`` grid."""
    chunks = _resolve_chunks(chunk_mode)
    return {
        "crs": "EPSG:4326",
        "bbox": dict(NL_ISLAND_BBOX),
        "lat_axis": NL_GRID_LAT_AXIS.tolist(),
        "lon_axis": NL_GRID_LON_AXIS.tolist(),
        "lat_order": "ascending",
        "lon_convention": "0_to_360_east",
        "resolution_deg": 0.1,
        "chunk_mode": chunk_mode,
        "outer_spatial_shard": list(OUTER_SPATIAL_SHARD),
        "inner_chunks": [list(c) for c in chunks],
        "global_lat_index_span": [LAT_MIN_IDX, LAT_MAX_IDX],
        "global_lon_index_span": [LON_MIN_IDX, LON_MAX_IDX],
    }


def classify_adr0003_tier(
    *,
    valid_utc: str | datetime,
    now_utc: str | datetime,
    received_utc: str | datetime,
    live_ttl_hours: int = DEFAULT_LIVE_TTL_HOURS,
) -> tuple[str, str, str | None, bool]:
    """Classify ADR 0003 licensing & tier using the 1-hour time-based boundary.

    Returns ``(tier, licence, expires_utc, real_time_terms_apply)``.
    """
    valid_dt = _parse_utc(valid_utc, "valid_utc") if not isinstance(valid_utc, datetime) else valid_utc
    now_dt = _parse_utc(now_utc, "now_utc") if not isinstance(now_utc, datetime) else now_utc
    recv_dt = _parse_utc(received_utc, "received_utc") if not isinstance(received_utc, datetime) else received_utc
    if valid_dt < now_dt - HOUR:
        return "historical_archive", LICENCE_HISTORICAL_CC_BY, None, False
    expires_dt = recv_dt + timedelta(hours=int(live_ttl_hours))
    return "live", LICENCE_LIVE_EXPERIMENTAL, _format_utc(expires_dt), True


def default_18z_runs(
    *,
    now_utc: str | datetime,
    days_back: int = DEFAULT_DAYS_BACK,
    include_latest_full: bool = True,
) -> list[tuple[str, int]]:
    """Build daily ``18Z`` ``(run_utc, max_lead_hour)`` targets for ``-days_back .. latest``."""
    if type(days_back) is not int or days_back < 0:
        raise WN3IngestError("invalid_window", "'days_back' must be a non-negative integer.")
    now_dt = _parse_utc(now_utc, "now_utc") if not isinstance(now_utc, datetime) else now_utc
    latest_18z = now_dt.replace(hour=18, minute=0, second=0, microsecond=0)
    if latest_18z > now_dt:
        latest_18z -= DAY

    targets: list[tuple[str, int]] = []
    for d in range(days_back, 0, -1):
        run_dt = latest_18z - d * DAY
        targets.append((_format_utc(run_dt), OUTER_TIME_SIZE))  # +1..+24h
    if include_latest_full:
        targets.append((_format_utc(latest_18z), MAX_LEAD_HOURS))  # +1..+360h
    elif days_back == 0:
        targets.append((_format_utc(latest_18z), OUTER_TIME_SIZE))
    return targets


def _init_index_for_run(run_utc: str) -> int:
    run_dt = _parse_utc(run_utc, "run_utc")
    delta_s = (run_dt - WN3_EPOCH).total_seconds()
    if delta_s % 3600 != 0:
        raise WN3IngestError("invalid_timestamp", "run_utc must fall on a whole UTC hour.")
    return int(delta_s // 3600)


def _sentinel_path(run_utc: str) -> str:
    return _parse_utc(run_utc, "run_utc").strftime("zarr/sentinels/%Y-%m-%dT%H/res_0p1/success")


def _outer_object_path(field: str, init_index: int, t_outer: int, y_outer: int, x_outer: int) -> str:
    return f"{WN3_RES_PREFIX}{field}/c/{init_index}/0/{t_outer}/{y_outer}/{x_outer}"


def _validate_max_workers(max_workers: int) -> int:
    if type(max_workers) is not int or not (1 <= max_workers <= MAX_WORKERS_LIMIT):
        raise WN3IngestError(
            "invalid_max_workers",
            f"'max_workers' must be an integer in [1, {MAX_WORKERS_LIMIT}]; got {max_workers!r}.",
        )
    return max_workers


def _existing_grid_keys(
    archive: NLArchive,
    source: str,
    *,
    fields: Sequence[str] | None = None,
    run_utc: str | None = None,
) -> set[tuple[str, str, str]]:
    """Return archived ``(field, run_utc, valid_utc)`` tuples via read-only lookup."""
    existing_fn = getattr(archive, "existing_grid_slices", None)
    if callable(existing_fn):
        try:
            raw = existing_fn(source, fields=tuple(fields) if fields else None, run_utc=run_utc)
            if isinstance(raw, (set, list, tuple)):
                return {
                    (str(item[0]), str(item[1]), str(item[2]))
                    for item in raw
                    if isinstance(item, tuple) and len(item) >= 3
                }
        except TypeError:
            pass

    clauses = ["source = ?"]
    params: list[Any] = [source]
    if fields:
        placeholders = ",".join("?" for _ in fields)
        clauses.append(f"field IN ({placeholders})")
        params.extend(fields)
    if run_utc is not None:
        clauses.append("run_utc = ?")
        params.append(run_utc)
    sql = f"SELECT field, run_utc, valid_utc FROM grid_slices WHERE {' AND '.join(clauses)}"

    read_conn_ctx = getattr(archive, "_read_conn", None)
    if callable(read_conn_ctx):
        with read_conn_ctx() as db:
            rows = db.execute(sql, tuple(params)).fetchall()
    else:
        conn = getattr(archive, "_conn", None)
        if conn is None:
            return set()
        rows = conn.execute(sql, tuple(params)).fetchall()
    return {(str(r[0]), str(r[1]), str(r[2])) for r in rows}


class BudgetEnforcer:
    """Thread-safe hard pre-transfer budget guard enforcing requests, bytes, and USD caps."""

    def __init__(
        self,
        *,
        max_requests: int | None = None,
        max_bytes: int | None = None,
        max_cost_usd: Decimal | int | float | str = DEFAULT_MAX_COST_USD,
    ) -> None:
        if max_requests is not None and (type(max_requests) is not int or max_requests < 0):
            raise WN3IngestError("invalid_budget", "'max_requests' must be a non-negative integer or None.")
        if max_bytes is not None and (type(max_bytes) is not int or max_bytes < 0):
            raise WN3IngestError("invalid_budget", "'max_bytes' must be a non-negative integer or None.")
        self._lock = threading.Lock()
        self.max_requests = max_requests
        self.max_bytes = max_bytes
        self.max_cost_usd = _to_decimal(max_cost_usd, "max_cost_usd")
        self.requests_used = 0
        self.bytes_used = 0
        self.cost_usd_used = Decimal("0")
        self._reserved_requests = 0
        self._reserved_bytes = 0

    def _check_unlocked(self, *, est_requests: int, est_bytes: int, label: str = "read") -> None:
        proj_reqs = self.requests_used + self._reserved_requests + est_requests
        proj_bytes = self.bytes_used + self._reserved_bytes + est_bytes
        proj_cost = estimate_cost_usd(requests=proj_reqs, compressed_bytes=proj_bytes)
        if self.max_requests is not None and proj_reqs > self.max_requests:
            raise BudgetExceededError(
                "max_requests_exceeded",
                f"Halted before {label}: projected {proj_reqs} requests > max_requests {self.max_requests}.",
            )
        if self.max_bytes is not None and proj_bytes > self.max_bytes:
            raise BudgetExceededError(
                "max_bytes_exceeded",
                f"Halted before {label}: projected {proj_bytes} bytes > max_bytes {self.max_bytes}.",
            )
        if proj_cost > self.max_cost_usd:
            raise BudgetExceededError(
                "max_cost_exceeded",
                f"Halted before {label}: projected ${proj_cost:.6f} > max_cost_usd ${self.max_cost_usd:.6f}.",
            )

    def check(self, *, est_requests: int, est_bytes: int, label: str = "read") -> None:
        """Raise ``BudgetExceededError`` BEFORE transfer if caps would be exceeded."""
        with self._lock:
            self._check_unlocked(est_requests=est_requests, est_bytes=est_bytes, label=label)

    def reserve(self, *, est_requests: int, est_bytes: int, label: str = "read") -> tuple[int, int]:
        """Atomically check and reserve budget headroom before a concurrent transfer."""
        with self._lock:
            self._check_unlocked(est_requests=est_requests, est_bytes=est_bytes, label=label)
            self._reserved_requests += est_requests
            self._reserved_bytes += est_bytes
            return est_requests, est_bytes

    def release(self, *, reserved_requests: int, reserved_bytes: int) -> None:
        """Release an unused reservation if a transfer fails before committing."""
        with self._lock:
            self._reserved_requests = max(0, self._reserved_requests - reserved_requests)
            self._reserved_bytes = max(0, self._reserved_bytes - reserved_bytes)

    def commit(
        self,
        *,
        reserved_requests: int,
        reserved_bytes: int,
        actual_requests: int,
        actual_bytes: int,
    ) -> None:
        """Atomically convert a reservation into actual recorded usage."""
        with self._lock:
            self._reserved_requests = max(0, self._reserved_requests - reserved_requests)
            self._reserved_bytes = max(0, self._reserved_bytes - reserved_bytes)
            self.requests_used += actual_requests
            self.bytes_used += actual_bytes
            self.cost_usd_used = estimate_cost_usd(
                requests=self.requests_used,
                compressed_bytes=self.bytes_used,
            )

    def record(self, *, requests: int, actual_bytes: int) -> None:
        with self._lock:
            self.requests_used += requests
            self.bytes_used += actual_bytes
            self.cost_usd_used = estimate_cost_usd(
                requests=self.requests_used,
                compressed_bytes=self.bytes_used,
            )

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "requests_used": self.requests_used,
                "bytes_used": self.bytes_used,
                "cost_usd_used": f"{self.cost_usd_used:.6f}",
                "max_requests": self.max_requests,
                "max_bytes": self.max_bytes,
                "max_cost_usd": f"{self.max_cost_usd:.6f}",
            }


def plan_nl_wn3_reads(
    *,
    now_utc: str | datetime | None = None,
    days_back: int = DEFAULT_DAYS_BACK,
    include_latest_full: bool = True,
    run_specs: Sequence[tuple[str, int]] | None = None,
    fields: str | Sequence[str] = DEFAULT_CLOUD_FIELDS,
    chunk_mode: str = "6-chunk",
    estimated_chunk_bytes: int = EMPIRICAL_CHUNK_MEAN_BYTES,
    max_cost_usd: Decimal | int | float | str = DEFAULT_MAX_COST_USD,
    max_bytes: int | None = None,
    max_requests: int | None = None,
) -> dict[str, Any]:
    """Compute exact GCS byte-range read plan, chunk count, bytes, and USD cost ($0 spend)."""
    eff_now = _parse_utc(now_utc, "now_utc") if now_utc is not None else datetime.now(timezone.utc)
    field_list = _resolve_fields(fields)
    chunks = _resolve_chunks(chunk_mode)
    if type(estimated_chunk_bytes) is not int or estimated_chunk_bytes <= 0:
        raise WN3IngestError("invalid_budget", "'estimated_chunk_bytes' must be a positive integer.")

    if run_specs is not None:
        targets = [(_format_utc(_parse_utc(r, "run_utc")), int(h)) for r, h in run_specs]
    else:
        targets = default_18z_runs(
            now_utc=eff_now,
            days_back=days_back,
            include_latest_full=include_latest_full,
        )

    for r_utc, max_lead in targets:
        if not (MIN_LEAD_HOURS <= max_lead <= MAX_LEAD_HOURS):
            raise WN3IngestError(
                "invalid_window",
                f"Run {r_utc} max_lead {max_lead} outside [{MIN_LEAD_HOURS}, {MAX_LEAD_HOURS}].",
            )

    y_outer, x_outer = OUTER_SPATIAL_SHARD
    reads: list[PlannedRead] = []
    outer_blocks_total = 0
    inner_time_blocks_total = 0
    run_summaries: list[dict[str, Any]] = []

    for r_utc, max_lead in targets:
        init_idx_est = max(0, _init_index_for_run(r_utc))
        ctrl_cost = estimate_cost_usd(
            requests=CONTROL_GETS_PER_RUN,
            compressed_bytes=CONTROL_BYTES_PER_RUN,
        )
        reads.append(PlannedRead(
            kind="control",
            run_utc=r_utc,
            field=None,
            outer_time_idx=None,
            inner_time_idx=None,
            lead_hours=(),
            chunk_yx=None,
            outer_shard_yx=None,
            object_path=_sentinel_path(r_utc),
            estimated_requests=CONTROL_GETS_PER_RUN,
            estimated_bytes=CONTROL_BYTES_PER_RUN,
            estimated_cost_usd=ctrl_cost,
        ))
        n_outer = math.ceil(max_lead / OUTER_TIME_SIZE)
        n_inner_t = math.ceil(max_lead / INNER_TIME_SIZE)
        outer_blocks_total += n_outer
        inner_time_blocks_total += n_inner_t
        run_summaries.append({
            "run_utc": r_utc,
            "run_local": to_st_johns_display(r_utc),
            "max_lead_hours": max_lead,
            "outer_time_blocks": n_outer,
            "inner_time_blocks": n_inner_t,
            "snapshot_role_rule": "both(<=24h)+latest_valid(>24h)" if max_lead > 24 else "both(<=24h)",
        })

        for field in field_list:
            for t_outer in range(n_outer):
                obj_path = _outer_object_path(field, init_idx_est, t_outer, y_outer, x_outer)
                suf_cost = estimate_cost_usd(
                    requests=SUFFIX_DESCRIPTOR_GETS_PER_SHARD,
                    compressed_bytes=SHARD_INDEX_BYTES,
                )
                reads.append(PlannedRead(
                    kind="shard_suffix",
                    run_utc=r_utc,
                    field=field,
                    outer_time_idx=t_outer,
                    inner_time_idx=None,
                    lead_hours=(),
                    chunk_yx=None,
                    outer_shard_yx=OUTER_SPATIAL_SHARD,
                    object_path=obj_path,
                    estimated_requests=SUFFIX_DESCRIPTOR_GETS_PER_SHARD,
                    estimated_bytes=SHARD_INDEX_BYTES,
                    estimated_cost_usd=suf_cost,
                ))
                block_start_lead = t_outer * OUTER_TIME_SIZE + 1
                block_end_lead = min(max_lead, (t_outer + 1) * OUTER_TIME_SIZE)
                for t_inner in range(INNER_PER_OUTER_TIME):
                    lead_lo = block_start_lead + t_inner * INNER_TIME_SIZE
                    if lead_lo > block_end_lead:
                        break
                    lead_hi = min(block_end_lead, lead_lo + INNER_TIME_SIZE - 1)
                    leads = tuple(range(lead_lo, lead_hi + 1))
                    for y_chunk, x_chunk in chunks:
                        in_cost = estimate_cost_usd(
                            requests=1,
                            compressed_bytes=estimated_chunk_bytes,
                        )
                        reads.append(PlannedRead(
                            kind="inner_chunk",
                            run_utc=r_utc,
                            field=field,
                            outer_time_idx=t_outer,
                            inner_time_idx=t_inner,
                            lead_hours=leads,
                            chunk_yx=(y_chunk, x_chunk),
                            outer_shard_yx=OUTER_SPATIAL_SHARD,
                            object_path=obj_path,
                            estimated_requests=1,
                            estimated_bytes=estimated_chunk_bytes,
                            estimated_cost_usd=in_cost,
                        ))

    total_reqs = sum(r.estimated_requests for r in reads)
    total_bytes = sum(r.estimated_bytes for r in reads)
    total_cost = estimate_cost_usd(requests=total_reqs, compressed_bytes=total_bytes)
    class_b_cost = (Decimal(total_reqs) / Decimal(1000)) * CLASS_B_USD_PER_1000_OPS
    egress_cost = (Decimal(total_bytes) / BYTES_PER_GIB) * EGRESS_USD_PER_GIB
    max_cost_dec = _to_decimal(max_cost_usd, "max_cost_usd")
    within_budget = (
        total_cost <= max_cost_dec
        and (max_bytes is None or total_bytes <= max_bytes)
        and (max_requests is None or total_reqs <= max_requests)
    )

    inner_chunk_count = sum(1 for r in reads if r.kind == "inner_chunk")
    suffix_count = sum(1 for r in reads if r.kind == "shard_suffix")

    return {
        "schema_version": INGEST_SCHEMA_VERSION,
        "source": SOURCE_ID,
        "store_uri": STORE_URI,
        "region": GCS_REGION,
        "requester_pays": True,
        "dry_run_cost_usd": "0.000000",
        "chunk_mode": chunk_mode,
        "spatial_chunks": [list(c) for c in chunks],
        "outer_spatial_shard": list(OUTER_SPATIAL_SHARD),
        "target_grid_shape": [NL_GRID_HEIGHT, NL_GRID_WIDTH],
        "fields": list(field_list),
        "runs": run_summaries,
        "run_count": len(targets),
        "outer_time_blocks": outer_blocks_total,
        "inner_time_blocks": inner_time_blocks_total,
        "shard_suffix_reads": suffix_count,
        "inner_chunk_reads": inner_chunk_count,
        "estimated_chunk_bytes": estimated_chunk_bytes,
        "estimated_total_requests": total_reqs,
        "estimated_total_bytes": total_bytes,
        "estimated_total_gib": f"{(Decimal(total_bytes) / BYTES_PER_GIB):.4f}",
        "estimated_class_b_usd": f"{class_b_cost:.6f}",
        "estimated_egress_usd": f"{egress_cost:.6f}",
        "estimated_total_usd": f"{total_cost:.6f}",
        "max_cost_usd": f"{max_cost_dec:.6f}",
        "max_bytes": max_bytes,
        "max_requests": max_requests,
        "within_budget": within_budget,
        "disclaimer": EXPERIMENTAL_DISCLAIMER,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }


def _decode_axis_payload(name: str, info: Mapping[str, Any], payload: bytes) -> np.ndarray:
    if _NumZstd is None:
        raise WN3IngestError("codec_unavailable", "numcodecs Zstd is required to decode WN3 axes.")
    dtype_str, declared, units = WN3_AXES[name]
    meta = info[f"res_0p1/{name}"]
    codecs = meta["codecs"]
    byte_codec = {"name": "bytes"} if name == "is_processed" else WN3_BYTE_CODEC
    dim_name = "init_time" if name in ("is_processed", "max_lead_hours") else name
    if (
        len(codecs) != 2
        or codecs[0] != byte_codec
        or codecs[1]["name"] != "zstd"
        or meta["data_type"] != declared
        or meta["dimension_names"] != [dim_name]
        or meta["attributes"].get("units") != units
    ):
        raise WN3IngestError("invalid_metadata", f"Unexpected axis metadata for '{name}'.")
    if len(payload) > MAX_COORDINATE_BYTES:
        raise WN3IngestError("oversized_object", f"Coordinate '{name}' exceeds byte cap.")
    length, = meta["shape"]
    bound, = meta["chunk_grid"]["configuration"]["chunk_shape"]
    values = np.frombuffer(_NumZstd().decode(payload), dtype=dtype_str)
    if len(values) != bound or (name not in ("init_time", "max_lead_hours") and bound != length):
        raise WN3IngestError("invalid_metadata", f"Axis '{name}' decoded length mismatch.")
    return values


def _validate_field_metadata(name: str, info: Mapping[str, Any]) -> str:
    meta = info[f"res_0p1/{name}"]
    units = meta["attributes"]["units"]
    expected_units = ALLOWED_FIELD_UNITS[name]
    dims = ("init_time", "sample", "lead_time", "lat", "lon")
    if (
        units not in expected_units
        or meta["dimension_names"] != list(dims)
        or meta["shape"] != [info[f"res_0p1/{ax}"]["shape"][0] for ax in dims]
        or meta["data_type"] != "float32"
        or meta["fill_value"] != "NaN"
    ):
        raise WN3IngestError("invalid_metadata", f"Unexpected field metadata for '{name}'.")
    codec, = meta["codecs"]
    profile = {
        "chunk_shape": list(WN3_INNER_SHAPE),
        "index_location": "end",
        "codecs": [WN3_BYTE_CODEC, WN3_BLOSC_CODEC],
        "index_codecs": WN3_INDEX_CODECS,
    }
    if (
        meta["chunk_grid"]["configuration"]["chunk_shape"] != list(WN3_OUTER_SHAPE)
        or codec != {"name": "sharding_indexed", "configuration": profile}
    ):
        raise WN3IngestError("invalid_metadata", f"Unexpected shard layout or codecs for '{name}'.")
    return str(units)


def _decode_inner_chunk(field: str, encoded: bytes) -> np.ndarray:
    if _NumBlosc is None:
        raise WN3IngestError("codec_unavailable", "numcodecs Blosc is required to decode WN3 inner chunks.")
    if len(encoded) < 16 or struct.unpack_from("<I", encoded, 4)[0] != INNER_CHUNK_UNCOMPRESSED_BYTES:
        raise WN3IngestError("corrupt_chunk", f"Inner chunk header decoded size mismatch for '{field}'.")
    raw = _NumBlosc().decode(encoded)
    if len(raw) != INNER_CHUNK_UNCOMPRESSED_BYTES:
        raise WN3IngestError("corrupt_chunk", f"Inner chunk decoded byte length mismatch for '{field}'.")
    arr = np.frombuffer(raw, dtype="<f4").reshape(WN3_INNER_SHAPE[1:]).copy()
    if np.isinf(arr).any():
        raise WN3IngestError("invalid_value", f"Infinite value detected in '{field}' inner chunk.")
    if field.endswith("cloud_cover"):
        finite = arr[np.isfinite(arr)]
        if finite.size and ((finite < 0.0).any() or (finite > 1.0).any()):
            raise WN3IngestError("invalid_value", f"Out-of-range cloud cover in '{field}' inner chunk.")
    return arr


def _read_and_check_run_controls(
    transport: RangeTransport,
    budget: BudgetEnforcer,
    run_utc: str,
) -> dict[str, Any]:
    """Read sentinel, Zarr metadata, and axes; verify readiness before any chunk read."""
    run_dt = _parse_utc(run_utc, "run_utc")
    # 1. Sentinel check
    sentinel = _sentinel_path(run_utc)
    budget.check(est_requests=1, est_bytes=1024, label=f"sentinel:{run_utc}")
    sent_resp = transport.read_object(sentinel)
    budget.record(requests=1, actual_bytes=len(sent_resp.payload))
    if not sent_resp.payload.strip():
        if sent_resp.name != sentinel or not str(sent_resp.generation).isdecimal():
            raise RunReadinessError("invalid_sentinel", f"Sentinel identity mismatch for {run_utc}.")
        sentinel_generation = str(sent_resp.generation)
    else:
        try:
            marker = json.loads(sent_resp.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RunReadinessError(
                "invalid_sentinel",
                f"Sentinel payload is not valid JSON for {run_utc}.",
            ) from exc
        if (
            not isinstance(marker, Mapping)
            or marker.get("name") != sentinel
            or isinstance(marker.get("generation"), bool)
            or not str(marker.get("generation", "")).isdecimal()
        ):
            raise RunReadinessError("invalid_sentinel", f"Sentinel identity mismatch for {run_utc}.")
        sentinel_generation = str(marker["generation"])

    # 2. Consolidated Zarr metadata
    meta_path = f"{WN3_ZARR_PREFIX}zarr.json"
    budget.check(est_requests=1, est_bytes=64 * 1024, label=f"zarr_meta:{run_utc}")
    meta_resp = transport.read_object(meta_path)
    budget.record(requests=1, actual_bytes=len(meta_resp.payload))
    info = json.loads(meta_resp.payload.decode("utf-8"))["consolidated_metadata"]["metadata"]

    # 3. Axes
    axes: dict[str, np.ndarray] = {}
    receipts: list[datetime] = [_parse_utc(sent_resp.received_utc, "received_utc"),
                                 _parse_utc(meta_resp.received_utc, "received_utc")]
    releases: list[datetime] = []
    for resp in (sent_resp, meta_resp):
        if resp.release_utc is not None:
            releases.append(_parse_utc(resp.release_utc, "release_utc"))

    for axis_name in WN3_AXES:
        ax_path = f"{WN3_RES_PREFIX}{axis_name}/c/0"
        budget.check(est_requests=1, est_bytes=16 * 1024, label=f"axis:{axis_name}")
        ax_resp = transport.read_object(ax_path)
        budget.record(requests=1, actual_bytes=len(ax_resp.payload))
        axes[axis_name] = _decode_axis_payload(axis_name, info, ax_resp.payload)
        receipts.append(_parse_utc(ax_resp.received_utc, "received_utc"))
        if ax_resp.release_utc is not None:
            releases.append(_parse_utc(ax_resp.release_utc, "release_utc"))

    if not np.all(np.diff(axes["init_time"]) > 0):
        raise RunReadinessError("invalid_axis", "init_time axis is not strictly ascending.")
    hours_since_epoch = (run_dt - WN3_EPOCH).total_seconds() / 3600.0
    matches = np.flatnonzero(axes["init_time"] == hours_since_epoch)
    if len(matches) != 1:
        raise RunReadinessError("run_absent", f"Run {run_utc} absent from init_time axis.")
    init_index = int(matches[0])

    if init_index >= min(len(axes["is_processed"]), len(axes["max_lead_hours"])):
        raise RunReadinessError("readiness_out_of_bounds", f"Readiness flags missing for {run_utc}.")
    if not np.array_equal(axes["sample"], np.arange(MEMBER_COUNT)):
        raise RunReadinessError("invalid_members", "Member identity/order mismatch (expected 0..63).")
    if axes["lead_time"][0] < 0 or not np.all(np.diff(axes["lead_time"]) == 1):
        raise RunReadinessError("invalid_axis", "lead_time axis is not contiguous hourly.")
    if (
        axes["lat"].shape != (GRID_HEIGHT,)
        or axes["lon"].shape != (GRID_WIDTH,)
        or not np.allclose(axes["lat"], np.arange(GRID_HEIGHT) / 10.0 - 90.0, rtol=0, atol=4e-6)
        or not np.allclose(axes["lon"], np.arange(GRID_WIDTH) / 10.0, rtol=0, atol=2e-5)
    ):
        raise RunReadinessError("invalid_axis", "lat/lon axes do not match verified ascending res_0p1 grid.")

    is_processed = int(axes["is_processed"][init_index])
    max_lead_hours = float(axes["max_lead_hours"][init_index])
    if is_processed != 1:
        raise RunReadinessError("run_not_processed", f"Run {run_utc} has is_processed={is_processed}; refusing read.")
    if (
        not math.isfinite(max_lead_hours)
        or max_lead_hours < float(axes["lead_time"][0])
        or max_lead_hours > float(axes["lead_time"][-1])
        or not max_lead_hours.is_integer()
    ):
        raise RunReadinessError("invalid_max_lead_hours", f"Run {run_utc} has invalid max_lead_hours={max_lead_hours}.")

    return {
        "init_index": init_index,
        "info": info,
        "axes": axes,
        "max_lead_hours": int(max_lead_hours),
        "sentinel_generation": sentinel_generation,
        "readiness_utc": _format_utc(max(receipts)),
        "release_utc": _format_utc(max(releases)) if releases else None,
        "control_received_utc": _format_utc(max(receipts)),
    }


def _crop_chunk_into_grid(
    target: np.ndarray,
    chunk_arr: np.ndarray,
    y_chunk: int,
    x_chunk: int,
) -> None:
    """Place overlapping portion of a ``(64, 3, 45, 45)`` chunk into ``(64, 3, 53, 71)``."""
    y0 = y_chunk * INNER_LAT_SIZE
    y1 = y0 + INNER_LAT_SIZE
    x0 = x_chunk * INNER_LON_SIZE
    x1 = x0 + INNER_LON_SIZE

    gy_start = max(y0, LAT_MIN_IDX)
    gy_end = min(y1, LAT_MAX_IDX + 1)
    gx_start = max(x0, LON_MIN_IDX)
    gx_end = min(x1, LON_MAX_IDX + 1)
    if gy_start >= gy_end or gx_start >= gx_end:
        return

    cy = slice(gy_start - y0, gy_end - y0)
    cx = slice(gx_start - x0, gx_end - x0)
    ny = slice(gy_start - LAT_MIN_IDX, gy_end - LAT_MIN_IDX)
    nx = slice(gx_start - LON_MIN_IDX, gx_end - LON_MIN_IDX)
    target[:, :, ny, nx] = chunk_arr[:, :, cy, cx]


def _make_revision_id(
    run_utc: str,
    field: str,
    generation: str,
    chunk_mode: str,
) -> str:
    digest = hashlib.sha256(
        f"{SOURCE_ID}|{run_utc}|{field}|{generation}|{chunk_mode}".encode("utf-8")
    ).hexdigest()
    return f"wn3-{digest[:24]}"


def sync_once(
    archive: NLArchive,
    *,
    transport: RangeTransport | None = None,
    now_utc: str | datetime | None = None,
    days_back: int = DEFAULT_DAYS_BACK,
    include_latest_full: bool = True,
    run_specs: Sequence[tuple[str, int]] | None = None,
    fields: str | Sequence[str] = DEFAULT_CLOUD_FIELDS,
    chunk_mode: str = "6-chunk",
    max_cost_usd: Decimal | int | float | str = DEFAULT_MAX_COST_USD,
    max_bytes: int | None = None,
    max_requests: int | None = None,
    estimated_chunk_bytes: int = EMPIRICAL_CHUNK_MEAN_BYTES,
    evidence_kind: str = "provider",
    live_ttl_hours: int = DEFAULT_LIVE_TTL_HOURS,
    dry_run: bool = False,
    max_workers: int = DEFAULT_MAX_WORKERS,
    resume: bool = True,
) -> dict[str, Any]:
    """Run one resumable Island of Newfoundland WeatherNext 3 sync pass.

    Suitable for Wave 3's ``SyncManager`` hook. Performs zero network calls when
    ``dry_run=True`` or when ``transport is None``.
    """
    workers = _validate_max_workers(max_workers)
    eff_now = _parse_utc(now_utc, "now_utc") if now_utc is not None else datetime.now(timezone.utc)
    eff_now_str = _format_utc(eff_now)
    field_list = _resolve_fields(fields)
    chunks = _resolve_chunks(chunk_mode)
    if evidence_kind not in EVIDENCE_KINDS:
        raise WN3IngestError("invalid_input", f"Unsupported evidence_kind '{evidence_kind}'.")

    if run_specs is not None:
        targets = [(_format_utc(_parse_utc(r, "run_utc")), int(h)) for r, h in run_specs]
    else:
        targets = default_18z_runs(
            now_utc=eff_now,
            days_back=days_back,
            include_latest_full=include_latest_full,
        )

    plan = plan_nl_wn3_reads(
        now_utc=eff_now,
        run_specs=targets,
        fields=field_list,
        chunk_mode=chunk_mode,
        estimated_chunk_bytes=estimated_chunk_bytes,
        max_cost_usd=max_cost_usd,
        max_bytes=max_bytes,
        max_requests=max_requests,
    )
    if dry_run:
        return {
            "schema_version": INGEST_SCHEMA_VERSION,
            "status": "dry_run",
            "source": SOURCE_ID,
            "slices_written": 0,
            "slices_deduplicated": 0,
            "runs_skipped": [],
            "budget": {
                "requests_used": 0,
                "bytes_used": 0,
                "cost_usd_used": "0.000000",
                "max_requests": max_requests,
                "max_bytes": max_bytes,
                "max_cost_usd": plan["max_cost_usd"],
            },
            "plan": plan,
            "disclaimer": EXPERIMENTAL_DISCLAIMER,
        }

    if transport is None:
        return {
            "schema_version": INGEST_SCHEMA_VERSION,
            "status": "blocked",
            "reason": "transport_required",
            "message": (
                "No RangeTransport supplied. Live GCS Requester Pays execution requires "
                "explicit owner authorization (Wave 4 #911)."
            ),
            "source": SOURCE_ID,
            "slices_written": 0,
            "slices_deduplicated": 0,
            "runs_skipped": [],
            "plan": plan,
            "disclaimer": EXPERIMENTAL_DISCLAIMER,
        }

    budget = BudgetEnforcer(
        max_requests=max_requests,
        max_bytes=max_bytes,
        max_cost_usd=max_cost_usd,
    )

    prev_cp = archive.get_sync_checkpoint(SOURCE_ID) if resume else None
    completed_keys: set[str] = set()
    if prev_cp is not None and isinstance(prev_cp.cursor.get("completed_blocks"), list):
        completed_keys = set(str(k) for k in prev_cp.cursor["completed_blocks"])
    existing_keys = _existing_grid_keys(archive, SOURCE_ID, fields=field_list) if resume else set()

    y_outer, x_outer = OUTER_SPATIAL_SHARD
    gmeta = nl_grid_meta(chunk_mode=chunk_mode)

    slices_written = 0
    slices_deduplicated = 0
    bytes_archived_delta = 0
    runs_ingested: list[str] = []
    runs_skipped: list[dict[str, str]] = []
    halted_reason: str | None = None
    halted_message: str | None = None
    last_run_utc: str | None = None
    last_valid_utc: str | None = None

    def _persist_checkpoint(cp_status: str, written_delta: int, bytes_delta: int) -> None:
        archive.update_sync_checkpoint(
            SOURCE_ID,
            last_run_utc=last_run_utc,
            last_valid_utc=last_valid_utc,
            last_success_utc=eff_now_str if cp_status == "ok" else None,
            cursor={
                "chunk_mode": chunk_mode,
                "fields": list(field_list),
                "completed_blocks": sorted(completed_keys),
            },
            status=cp_status,
            error_code=halted_reason,
            error_message=halted_message,
            records_ingested_delta=written_delta,
            bytes_ingested_delta=bytes_delta,
            updated_utc=eff_now_str,
        )

    for run_utc, req_max_lead in targets:
        run_dt = _parse_utc(run_utc, "run_utc")
        # Check if all blocks for this run are already complete in the checkpoint or archive.
        run_needed_blocks = [
            f"{run_utc}|{f}|{t_outer}|{chunk_mode}"
            for f in field_list
            for t_outer in range(math.ceil(req_max_lead / OUTER_TIME_SIZE))
        ]
        all_run_slices_exist = resume and all(
            (f, run_utc, _format_utc(run_dt + lead_h * HOUR)) in existing_keys
            for f in field_list
            for lead_h in range(1, req_max_lead + 1)
        )
        if run_needed_blocks and (all(k in completed_keys for k in run_needed_blocks) or all_run_slices_exist):
            runs_skipped.append({"run_utc": run_utc, "reason": "already_completed"})
            continue

        try:
            ctrl = _read_and_check_run_controls(transport, budget, run_utc)
        except BudgetExceededError as exc:
            halted_reason = exc.code
            halted_message = exc.message
            break
        except RunReadinessError as exc:
            runs_skipped.append({"run_utc": run_utc, "reason": exc.code})
            continue

        init_index = int(ctrl["init_index"])
        info = ctrl["info"]
        lead_axis = ctrl["axes"]["lead_time"]
        effective_max_lead = min(req_max_lead, int(ctrl["max_lead_hours"]))
        units_by_field = {f: _validate_field_metadata(f, info) for f in field_list}

        n_outer = math.ceil(effective_max_lead / OUTER_TIME_SIZE)
        run_wrote_any = False

        for field in field_list:
            if halted_reason is not None:
                break
            for t_outer in range(n_outer):
                if halted_reason is not None:
                    break
                block_key = f"{run_utc}|{field}|{t_outer}|{chunk_mode}"
                if block_key in completed_keys:
                    continue

                lead_start = t_outer * OUTER_TIME_SIZE + 1
                lead_end = min(effective_max_lead, (t_outer + 1) * OUTER_TIME_SIZE)
                if lead_start > lead_end:
                    continue
                if resume and all(
                    (field, run_utc, _format_utc(run_dt + lh * HOUR)) in existing_keys
                    for lh in range(lead_start, lead_end + 1)
                ):
                    completed_keys.add(block_key)
                    continue

                obj_path = _outer_object_path(field, init_index, t_outer, y_outer, x_outer)
                try:
                    budget.check(est_requests=1, est_bytes=0, label=f"head:{obj_path}")
                    head = transport.head_object(obj_path)
                    budget.record(requests=1, actual_bytes=0)

                    idx_start = head.size - SHARD_INDEX_BYTES
                    if idx_start < 0:
                        raise WN3IngestError("corrupt_shard", f"Shard object {obj_path} smaller than suffix index.")
                    budget.check(est_requests=1, est_bytes=SHARD_INDEX_BYTES, label=f"suffix:{obj_path}")
                    suf_resp = transport.read_range(
                        obj_path,
                        idx_start,
                        head.size - 1,
                        expected_generation=head.generation,
                    )
                    budget.record(requests=1, actual_bytes=len(suf_resp.payload))
                    if suf_resp.generation != head.generation:
                        raise WN3IngestError("generation_mismatch", f"Generation changed for {obj_path}.")
                    if suf_resp.content_range != f"bytes {idx_start}-{head.size - 1}/{head.size}":
                        raise WN3IngestError("range_mismatch", f"Unexpected suffix Content-Range for {obj_path}.")
                except BudgetExceededError as exc:
                    halted_reason = exc.code
                    halted_message = exc.message
                    break

                shard_grid = decode_index(suf_resp.payload, SHARD_INDEX_SHAPE)
                revision = _make_revision_id(run_utc, field, head.generation, chunk_mode)

                # Determine which inner time indices intersect [lead_start, lead_end].
                outer_lead_base = t_outer * OUTER_TIME_SIZE + 1
                block_complete = True
                block_written = 0
                block_bytes = 0
                for t_inner in range(INNER_PER_OUTER_TIME):
                    if halted_reason is not None:
                        block_complete = False
                        break
                    slot_leads = [
                        outer_lead_base + t_inner * INNER_TIME_SIZE + k
                        for k in range(INNER_TIME_SIZE)
                    ]
                    if slot_leads[0] > lead_end:
                        break
                    if resume and all(
                        (field, run_utc, _format_utc(run_dt + lv * HOUR)) in existing_keys
                        for lv in slot_leads
                        if lv <= lead_end
                    ):
                        continue
                    # Check that all requested leads exist in lead_axis.
                    if any(int(np.flatnonzero(lead_axis == lv).size) != 1 for lv in slot_leads if lv <= lead_end):
                        raise WN3IngestError("missing_lead", f"Lead absent from lead_time axis for {run_utc}.")

                    grid_buf = np.full(
                        (MEMBER_COUNT, INNER_TIME_SIZE, NL_GRID_HEIGHT, NL_GRID_WIDTH),
                        np.nan,
                        dtype=np.float32,
                    )
                    chunk_receipts: list[datetime] = [_parse_utc(suf_resp.received_utc, "received_utc")]
                    chunk_releases: list[datetime] = []
                    if suf_resp.release_utc is not None:
                        chunk_releases.append(_parse_utc(suf_resp.release_utc, "release_utc"))
                    if ctrl["release_utc"] is not None:
                        chunk_releases.append(_parse_utc(ctrl["release_utc"], "release_utc"))
                    missing_chunks: list[list[int]] = []
                    chunk_specs: list[tuple[int, int, tuple[int, int], int]] = []

                    for y_chunk, x_chunk in chunks:
                        rel_y = y_chunk - y_outer * INNER_PER_OUTER_LAT
                        rel_x = x_chunk - x_outer * INNER_PER_OUTER_LON
                        coord = (t_inner, rel_y, rel_x)
                        offset, length = map(int, shard_grid[coord])
                        if offset == length == (2 ** 64 - 1):
                            missing_chunks.append([y_chunk, x_chunk])
                            continue
                        span = chunk_range(
                            offset,
                            length,
                            object_size=head.size,
                            index_start=idx_start,
                            index_end=head.size - 1,
                            cap=DEFAULT_MAX_CHUNK_READ_BYTES,
                        )
                        # Verify no overlapping entries in shard index.
                        for other in np.ndindex(shard_grid.shape[:-1]):
                            if other != coord:
                                o_start, o_len = map(int, shard_grid[other])
                                if o_start < head.size and o_len > 0 and o_start <= span[1] and o_start + o_len > span[0]:
                                    raise WN3IngestError("overlapping_shard", f"Overlapping ranges in {obj_path}.")
                        chunk_specs.append((y_chunk, x_chunk, span, length))

                    def _fetch_decode_chunk(
                        spec: tuple[int, int, tuple[int, int], int],
                    ) -> tuple[int, int, np.ndarray, str, str | None]:
                        yc, xc, sp, ln = spec
                        req_r, byte_r = budget.reserve(
                            est_requests=1,
                            est_bytes=ln,
                            label=f"chunk:{field}:t{t_inner}:y{yc}:x{xc}",
                        )
                        committed = False
                        try:
                            c_resp = transport.read_range(
                                obj_path,
                                sp[0],
                                sp[1],
                                expected_generation=head.generation,
                            )
                            budget.commit(
                                reserved_requests=req_r,
                                reserved_bytes=byte_r,
                                actual_requests=1,
                                actual_bytes=len(c_resp.payload),
                            )
                            committed = True
                        finally:
                            if not committed:
                                budget.release(reserved_requests=req_r, reserved_bytes=byte_r)
                        if c_resp.generation != head.generation or len(c_resp.payload) != ln:
                            raise WN3IngestError("corrupt_chunk", f"Generation or length mismatch for {obj_path}.")
                        if c_resp.content_range != f"bytes {sp[0]}-{sp[1]}/{head.size}":
                            raise WN3IngestError("range_mismatch", f"Unexpected chunk Content-Range for {obj_path}.")
                        decoded = _decode_inner_chunk(field, c_resp.payload)
                        return yc, xc, decoded, c_resp.received_utc, c_resp.release_utc

                    # Workers ONLY perform budget-reserved GCS range read + decode in memory.
                    chunk_outcomes: list[tuple[tuple[int, int, np.ndarray, str, str | None] | None, BaseException | None]] = []
                    if workers == 1 or len(chunk_specs) <= 1:
                        for spec in chunk_specs:
                            try:
                                chunk_outcomes.append((_fetch_decode_chunk(spec), None))
                            except BudgetExceededError as exc:
                                chunk_outcomes.append((None, exc))
                                break
                    else:
                        with ThreadPoolExecutor(max_workers=min(workers, len(chunk_specs))) as pool:
                            futures = [pool.submit(_fetch_decode_chunk, spec) for spec in chunk_specs]
                            for fut in futures:
                                try:
                                    chunk_outcomes.append((fut.result(), None))
                                except BudgetExceededError as exc:
                                    chunk_outcomes.append((None, exc))

                    first_budget_err: BudgetExceededError | None = None
                    for payload_tuple, err in chunk_outcomes:
                        if isinstance(err, BudgetExceededError):
                            if first_budget_err is None:
                                first_budget_err = err
                            continue
                        if err is not None:
                            raise err
                        assert payload_tuple is not None
                        yc, xc, decoded, rec_u, rel_u = payload_tuple
                        _crop_chunk_into_grid(grid_buf, decoded, yc, xc)
                        chunk_receipts.append(_parse_utc(rec_u, "received_utc"))
                        if rel_u is not None:
                            chunk_releases.append(_parse_utc(rel_u, "release_utc"))

                    if first_budget_err is not None:
                        halted_reason = first_budget_err.code
                        halted_message = first_budget_err.message
                        block_complete = False
                        break

                    received_dt = max(chunk_receipts)
                    # ADR 0001 clock invariant: run_utc <= release_utc <= received_utc.
                    release_dt = max(chunk_releases) if chunk_releases else run_dt
                    if release_dt < run_dt:
                        release_dt = run_dt
                    if release_dt > received_dt:
                        received_dt = release_dt
                    received_s = _format_utc(received_dt)
                    release_s = _format_utc(release_dt)

                    for k, lead_h in enumerate(slot_leads):
                        if lead_h > lead_end:
                            break
                        valid_dt = run_dt + lead_h * HOUR
                        valid_s = _format_utc(valid_dt)
                        tier, licence, expires_s, rt_terms = classify_adr0003_tier(
                            valid_utc=valid_dt,
                            now_utc=eff_now,
                            received_utc=received_dt,
                            live_ttl_hours=live_ttl_hours,
                        )
                        role = "both" if lead_h <= OUTER_TIME_SIZE else "latest_valid"
                        extra_meta: dict[str, Any] = {
                            "lead_hour": lead_h,
                            "init_index": init_index,
                            "generation": head.generation,
                            "readiness_utc": ctrl["readiness_utc"],
                            "sentinel_generation": ctrl["sentinel_generation"],
                            "chunk_mode": chunk_mode,
                            "missing_chunks": missing_chunks,
                            "real_time_terms_apply": rt_terms,
                            "disclaimer": EXPERIMENTAL_DISCLAIMER,
                        }
                        if ctrl["release_utc"] is None and not chunk_releases:
                            extra_meta["release_utc_source"] = "run_utc_fallback_omitted_by_provider"

                        write_res = archive.put_grid_slice(
                            source=SOURCE_ID,
                            field=field,
                            array=grid_buf[:, k, :, :],
                            run_utc=run_utc,
                            release_utc=release_s,
                            received_utc=received_s,
                            valid_utc=valid_s,
                            expires_utc=expires_s,
                            revision=revision,
                            snapshot_role=role,
                            evidence_kind=evidence_kind,
                            tier=tier,
                            grid_id=ARCHIVE_GRID_ID,
                            units=units_by_field[field],
                            provider_attribution=PROVIDER_ATTRIBUTION,
                            licence=licence,
                            grid_meta=gmeta,
                            extra_meta=extra_meta,
                            member_ids=list(MEMBERS),
                        )
                        existing_keys.add((field, run_utc, valid_s))
                        if write_res["deduplicated"]:
                            slices_deduplicated += 1
                        else:
                            slices_written += 1
                            block_written += 1
                            b_delta = int(write_res["blob_bytes"])
                            bytes_archived_delta += b_delta
                            block_bytes += b_delta
                        run_wrote_any = True
                        last_run_utc = run_utc
                        if last_valid_utc is None or _parse_utc(valid_s, "valid_utc") > _parse_utc(last_valid_utc, "valid_utc"):
                            last_valid_utc = valid_s

                if block_complete and halted_reason is None:
                    completed_keys.add(block_key)
                _persist_checkpoint("partial" if halted_reason is not None else "ok", block_written, block_bytes)

        if run_wrote_any:
            runs_ingested.append(run_utc)

        if halted_reason is not None:
            break

    status = "partial" if halted_reason is not None else "ok"
    _persist_checkpoint(status, 0, 0)

    return {
        "schema_version": INGEST_SCHEMA_VERSION,
        "status": status,
        "reason": halted_reason,
        "message": halted_message,
        "source": SOURCE_ID,
        "chunk_mode": chunk_mode,
        "fields": list(field_list),
        "runs_ingested": runs_ingested,
        "runs_skipped": runs_skipped,
        "slices_written": slices_written,
        "slices_deduplicated": slices_deduplicated,
        "archived_bytes_delta": bytes_archived_delta,
        "budget": budget.summary(),
        "disclaimer": EXPERIMENTAL_DISCLAIMER,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }


def _normalize_sites(
    sites: Sequence[NLSitePoint | Mapping[str, Any] | tuple[str, float, float]] | Mapping[str, tuple[float, float]],
) -> tuple[NLSitePoint, ...]:
    out: list[NLSitePoint] = []
    if isinstance(sites, Mapping):
        for sid, coords in sites.items():
            lat, lon = coords
            out.append(NLSitePoint(str(sid), float(lat), float(lon)))
    else:
        for item in sites:
            if isinstance(item, NLSitePoint):
                out.append(item)
            elif isinstance(item, Mapping):
                out.append(NLSitePoint(str(item["site_id"]), float(item["lat"]), float(item["lon"])))
            elif isinstance(item, tuple) and len(item) == 3:
                out.append(NLSitePoint(str(item[0]), float(item[1]), float(item[2])))
            else:
                raise WN3IngestError("invalid_site", "Unsupported site specification format.")
    if not out:
        raise WN3IngestError("invalid_site", "At least one Island of Newfoundland site is required.")
    if len({s.site_id for s in out}) != len(out):
        raise WN3IngestError("invalid_site", "Site IDs must be unique.")
    return tuple(out)


def extract_nl_wn3_result(
    archive: NLArchive,
    *,
    sites: Sequence[NLSitePoint | Mapping[str, Any] | tuple[str, float, float]] | Mapping[str, tuple[float, float]],
    valid_start_utc: str,
    valid_end_utc: str,
    decision_cutoff_utc: str,
    fields: Sequence[str] = CLOUD_FIELDS,
    snapshot_role: str | None = None,
    mode: str = "historical_replay",
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Extract a privacy-safe canonical ``wn3_result`` dict from ``NLArchive``."""
    norm_sites = _normalize_sites(sites)
    norm_fields = _resolve_fields(fields)
    start_dt = _parse_utc(valid_start_utc, "valid_start_utc")
    end_dt = _parse_utc(valid_end_utc, "valid_end_utc")
    cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc")
    if end_dt < start_dt or (end_dt - start_dt) % HOUR != timedelta(0):
        raise WN3IngestError("invalid_window", "valid_start_utc..valid_end_utc must be an hourly range.")
    hour_count = (end_dt - start_dt) // HOUR + 1
    if hour_count > MAX_LEAD_HOURS:
        raise WN3IngestError("window_too_large", f"Window ({hour_count}h) exceeds {MAX_LEAD_HOURS}h.")
    valid_times_utc = tuple(_format_utc(start_dt + i * HOUR) for i in range(hour_count))

    trajectories: dict[str, dict[str, dict[str, dict[str, float | None]]]] = {
        MEMBER_LABELS[m]: {s.site_id: {f: {t: None for t in valid_times_utc} for f in norm_fields} for s in norm_sites}
        for m in MEMBERS
    }
    member_gaps: list[dict[str, Any]] = []
    units_by_field: dict[str, str | None] = {f: None for f in norm_fields}
    evidence_kinds: set[str] = set()
    runs: list[str] = []
    releases: list[str] = []
    receipts: list[str] = []
    expiries: list[str] = []
    revisions: list[str] = []
    any_data = False
    site_cell_refs: dict[str, dict[str, int] | None] = {}

    for site in norm_sites:
        for field in norm_fields:
            ps = archive.extract_point_series(
                SOURCE_ID,
                field,
                site.lat,
                site.lon,
                valid_times_utc[0],
                valid_times_utc[-1],
                decision_cutoff_utc=_format_utc(cutoff_dt),
                snapshot_role=snapshot_role,
                mode=mode,
                now_utc=now_utc,
            )
            if ps["cell_index"] is not None:
                site_cell_refs[site.site_id] = ps["cell_index"]
            if ps["units"] is not None:
                units_by_field[field] = ps["units"]
            by_time = {row["valid_utc"]: row for row in ps["series"]}
            for t in valid_times_utc:
                row = by_time.get(t)
                if row is None:
                    for m in MEMBERS:
                        member_gaps.append({
                            "member_id": m,
                            "member_label": MEMBER_LABELS[m],
                            "site_id": site.site_id,
                            "field": field,
                            "valid_utc": t,
                            "reason": "slice_unavailable",
                        })
                    continue
                evidence_kinds.add(str(row["evidence_kind"]))
                runs.append(str(row["run_utc"]))
                releases.append(str(row["release_utc"]))
                receipts.append(str(row["received_utc"]))
                if row["expires_utc"] is not None:
                    expiries.append(str(row["expires_utc"]))
                revisions.append(str(row["revision"]))
                vals = row["values"]
                mids = row["member_ids"]
                if not isinstance(vals, list) or mids != list(MEMBERS):
                    for m in MEMBERS:
                        member_gaps.append({
                            "member_id": m,
                            "member_label": MEMBER_LABELS[m],
                            "site_id": site.site_id,
                            "field": field,
                            "valid_utc": t,
                            "reason": "invalid_member_identity",
                        })
                    continue
                for m, v in zip(MEMBERS, vals, strict=True):
                    if v is None:
                        member_gaps.append({
                            "member_id": m,
                            "member_label": MEMBER_LABELS[m],
                            "site_id": site.site_id,
                            "field": field,
                            "valid_utc": t,
                            "reason": "native_mask",
                        })
                    else:
                        trajectories[MEMBER_LABELS[m]][site.site_id][field][t] = float(v)
                        any_data = True

    if len(evidence_kinds) == 1:
        ev_kind = next(iter(evidence_kinds))
    elif not evidence_kinds:
        ev_kind = "unknown"
    elif "simulation" in evidence_kinds:
        ev_kind = "simulation"
    else:
        ev_kind = "unknown"

    paired_complete: list[int] = []
    paired_missing: list[int] = []
    for m in MEMBERS:
        label = MEMBER_LABELS[m]
        complete = all(
            trajectories[label][s.site_id][f][t] is not None
            for s in norm_sites
            for f in norm_fields
            for t in valid_times_utc
        )
        (paired_complete if complete else paired_missing).append(m)

    if not any_data:
        status = "unavailable"
        reason: str | None = "archive_empty_for_window"
    elif paired_missing:
        status = "partial"
        reason = "missing_members"
    else:
        status = "available"
        reason = None

    latest_run = max(runs) if runs else None
    latest_release = max(releases) if releases else None
    latest_receipt = max(receipts) if receipts else None
    earliest_expiry = min(expiries) if expiries else None
    rev_id = sorted(set(revisions))[0] if len(set(revisions)) == 1 else (
        f"multi-{hashlib.sha256('|'.join(sorted(set(revisions))).encode()).hexdigest()[:16]}"
        if revisions
        else None
    )

    return {
        "schema_version": WN3_REFRESH_SCHEMA_VERSION,
        "status": status,
        "reason": reason,
        "provider_id": SOURCE_ID,
        "product_id": "res_0p1",
        "evidence_kind": ev_kind,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "ensemble_mean_substituted": False,
        "display_timezone": DISPLAY_TIMEZONE,
        "window": {
            "run_utc": latest_run,
            "valid_start_utc": valid_times_utc[0],
            "valid_end_utc": valid_times_utc[-1],
            "valid_times_utc": list(valid_times_utc),
            "decision_cutoff_utc": _format_utc(cutoff_dt),
        },
        "sites": [
            {"site_id": s.site_id, "cell_index": site_cell_refs.get(s.site_id)}
            for s in norm_sites
        ],
        "fields": list(norm_fields),
        "units": {f: units_by_field.get(f) or CANONICAL_FIELD_UNITS.get(f) for f in norm_fields},
        "member_identity": {
            "expected_member_count": MEMBER_COUNT,
            "expected_member_ids": list(MEMBERS),
            "expected_member_labels": list(MEMBER_LABELS),
            "paired_complete_members": len(paired_complete),
            "missing_member_count": len(paired_missing),
            "member_gaps": member_gaps,
        },
        "trajectories": trajectories,
        "provenance": {
            "source": STORE_URI,
            "attribution": PROVIDER_ATTRIBUTION,
            "revision": rev_id,
            "release_utc": latest_release,
            "readiness_utc": latest_receipt,
            "received_utc": latest_receipt,
            "expires_utc": earliest_expiry,
            "decision_cutoff_utc": _format_utc(cutoff_dt),
            "disclaimer": EXPERIMENTAL_DISCLAIMER,
        },
    }


def build_v4_scenarios_from_nl_wn3(
    archive: NLArchive,
    live_request: Mapping[str, Any],
    sites: Sequence[NLSitePoint | Mapping[str, Any] | tuple[str, float, float]] | Mapping[str, tuple[float, float]],
    valid_start_utc: str,
    valid_end_utc: str,
    decision_cutoff_utc: str,
    *,
    viewing_direction: Mapping[str, Any] | None = None,
    snapshot_role: str | None = None,
    mode: str = "historical_replay",
    cloud_reconciliation: str = DEFAULT_CLOUD_RECONCILIATION,
    max_union_residual: Any = DEFAULT_MAX_UNION_RESIDUAL,
    now_utc: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Feed Island of Newfoundland WeatherNext 3 archive slices into V4 scenarios."""
    wn3_result = extract_nl_wn3_result(
        archive,
        sites=sites,
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_end_utc,
        decision_cutoff_utc=decision_cutoff_utc,
        fields=CLOUD_FIELDS,
        snapshot_role=snapshot_role,
        mode=mode,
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


def _format_plan_text(plan: Mapping[str, Any]) -> str:
    lines = [
        f"Island of Newfoundland WeatherNext 3 Plan ({plan['store_uri']})",
        f"  Chunk mode:     {plan['chunk_mode']} -> {plan['spatial_chunks']} (outer shard {plan['outer_spatial_shard']})",
        f"  Grid shape:     {plan['target_grid_shape'][0]}x{plan['target_grid_shape'][1]} (46.5..51.7N, -59.5..-52.5W)",
        f"  Fields ({len(plan['fields'])}):     {', '.join(plan['fields'])}",
        f"  Runs:           {plan['run_count']} ({plan['outer_time_blocks']} outer, {plan['inner_time_blocks']} inner time blocks)",
        f"  Shard suffixes: {plan['shard_suffix_reads']} | Inner chunks: {plan['inner_chunk_reads']}",
        f"  Est. requests:  {plan['estimated_total_requests']:,}",
        f"  Est. transfer:  {plan['estimated_total_gib']} GiB ({plan['estimated_total_bytes']:,} B)",
        f"  Est. cost USD:  ${plan['estimated_total_usd']} (Class B ${plan['estimated_class_b_usd']} + egress ${plan['estimated_egress_usd']})",
        f"  Budget cap USD: ${plan['max_cost_usd']} (within_budget={plan['within_budget']})",
        f"  Dry-run spend:  $0.000000 (zero network requests)",
        f"  Disclaimer:     {plan['disclaimer']}",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Resumable Island of Newfoundland WeatherNext 3 (-2w to +15d, daily 18Z) ingestor."
    )
    parser.add_argument("--dry-run", action="store_true", help="Print shard/byte/cost plan with zero network calls.")
    parser.add_argument("--execute", action="store_true", help="Execute live GCS Requester Pays sync using GCSRangeTransport.")
    parser.add_argument("--gcp-project", default=None, help="Explicit GCP billing project ID for Requester Pays GCS access.")
    parser.add_argument("--bucket", default=DEFAULT_WN3_BUCKET, help="GCS bucket name (default: weathernext_3_0_0_ensembles).")
    parser.add_argument("--days-back", type=int, default=DEFAULT_DAYS_BACK, help="Past daily 18Z runs (+1..+24h).")
    parser.add_argument("--no-latest-full", action="store_true", help="Do not include +1..+360h on latest 18Z run.")
    parser.add_argument("--chunk-mode", choices=sorted(CHUNK_MODES.keys()), default="6-chunk")
    parser.add_argument("--fields", default="cloud4", help="Field preset ('cloud4', 'all8') or comma-separated list.")
    parser.add_argument("--max-cost-usd", default=str(DEFAULT_MAX_COST_USD))
    parser.add_argument("--max-bytes", type=int, default=None)
    parser.add_argument("--max-requests", type=int, default=None)
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_MAX_WORKERS,
        help=f"Bounded worker threads for inner-chunk range reads (1..{MAX_WORKERS_LIMIT}, default: {DEFAULT_MAX_WORKERS}).",
    )
    parser.add_argument("--estimated-chunk-bytes", type=int, default=EMPIRICAL_CHUNK_MEAN_BYTES)
    parser.add_argument("--now-utc", default=None, help="Explicit RFC 3339 UTC timestamp for planning.")
    parser.add_argument("--archive-dir", default=None, help="Local NLArchive directory (unused during --dry-run).")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    fields_arg: str | list[str]
    if args.fields in ("cloud4", "all8"):
        fields_arg = args.fields
    else:
        fields_arg = [s.strip() for s in args.fields.split(",") if s.strip()]

    if args.dry_run or not args.execute:
        plan = plan_nl_wn3_reads(
            now_utc=args.now_utc,
            days_back=args.days_back,
            include_latest_full=not args.no_latest_full,
            fields=fields_arg,
            chunk_mode=args.chunk_mode,
            estimated_chunk_bytes=args.estimated_chunk_bytes,
            max_cost_usd=args.max_cost_usd,
            max_bytes=args.max_bytes,
            max_requests=args.max_requests,
        )
        print(json.dumps(plan, indent=2) if args.json else _format_plan_text(plan))
        return 0 if plan["within_budget"] else 2

    try:
        project = validate_gcp_project(args.gcp_project)
        with GCSRangeTransport(gcp_project=project, bucket=args.bucket) as transport:
            with NLArchive(args.archive_dir) as archive:
                res = sync_once(
                    archive,
                    transport=transport,
                    now_utc=args.now_utc,
                    days_back=args.days_back,
                    include_latest_full=not args.no_latest_full,
                    fields=fields_arg,
                    chunk_mode=args.chunk_mode,
                    max_cost_usd=args.max_cost_usd,
                    max_bytes=args.max_bytes,
                    max_requests=args.max_requests,
                    estimated_chunk_bytes=args.estimated_chunk_bytes,
                    max_workers=_validate_max_workers(args.workers),
                )
    except WN3IngestError as exc:
        err_payload = {
            "schema_version": INGEST_SCHEMA_VERSION,
            "status": "error",
            "code": exc.code,
            "message": _sanitize_gcs_error(exc.message),
        }
        print(
            json.dumps(err_payload, indent=2) if args.json else f"ERROR [{exc.code}]: {err_payload['message']}",
            file=sys.stderr,
        )
        return 2

    print(json.dumps(res, indent=2) if args.json else res.get("message", json.dumps(res)))
    return 0 if res["status"] in ("ok", "dry_run") else 1


if __name__ == "__main__":
    raise SystemExit(main())
