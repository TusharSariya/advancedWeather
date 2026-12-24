"""ECMWF IFS ENS and AIFS ENS (51-member) ingestor and V4 adapter from dynamical.org (#942).

One module serves both 0.25 degree datasets through ``ECMWF_DATASETS``. The store
address is resolved from the dynamical.org STAC catalog on every open and read
anonymously ($0). Only the Island of Newfoundland window is loaded.

- ADR 0001: ``received_utc`` is the actual receipt time. dynamical.org supplies no
  per-run release time, so ``release_utc`` falls back to ``received_utc`` and the
  slice records ``release_utc_source = "received_utc_fallback"``.
- ADR 0002: member ids ``0..50`` are stored at their exact index. Missing members
  and cells stay ``NaN``; nothing is dropped, renormalized or averaged.
- ADR 0003: append-only. ``18Z`` runs are stored as ``"both"`` and every other run,
  including the 00 UTC IFS run, as ``"latest_valid"``.

The optional packages (``icechunk>=2``, ``xarray``, ``zarr``; Python 3.12+) are
imported only by the default reader, so offline tests inject their own.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import hashlib
import json
import sys
from typing import Any, Protocol
import urllib.request
from urllib.parse import urljoin

import numpy as np

from .nl_archive import (
    ArchiveValidationError,
    NLArchive,
    NL_ISLAND_BBOX,
    resolve_archive_dir,
)
from .nl_gefs_ingest import (
    GEFSSiteCoord,
    _coerce_sites,
    _evaluate_gefs_cloud_frame,
    _snapshot_role_for_run,
)
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    PlanValidationError,
    _format_utc,
    canonical_json,
    parse_rfc3339_instant,
    to_st_johns_display,
)
from .v4_cloud_inputs import CLOUD_FIELDS
from .v4_live_scenarios import (
    DEFAULT_CLOUD_RECONCILIATION,
    DEFAULT_MAX_UNION_RESIDUAL,
    SCENARIOS_SCHEMA_VERSION,
    _bound_record,
    _check_safe_payload,
    _directional_slice_for_hour,
    _fraction_record,
    _nominal_site_footprints,
    _parse_viewing_direction,
    _resolve_path_models,
    _sha256_hex,
    _validate_cloud_reconciliation,
    _validate_live_request,
    _validate_mask_scores,
)
from .v4_overlap import Number
from .wn3_refresh import MEMBER_LABELS


ECMWF_SCHEMA_VERSION = "avalon-nl-ecmwf-ingest/v1"
ECMWF_IFS_SOURCE_ID = "ecmwf-ifs-ens"
ECMWF_AIFS_SOURCE_ID = "ecmwf-aifs-ens"
ECMWF_STAC_CATALOG_URL = "https://stac.dynamical.org/catalog.json"
ECMWF_USER_AGENT = "avalon-nl-archive/1"
ECMWF_LICENCE = (
    "CC-BY-4.0 https://creativecommons.org/licenses/by/4.0/; "
    "ECMWF Terms of Use (additional terms) https://apps.ecmwf.int/datasets/licences/general/"
)
ECMWF_GRID_ID = "nl-ecmwf-0p25"
PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"
SILENT_FALLBACK_PERMITTED = False
ECMWF_MEMBER_COUNT = 51
ECMWF_MEMBER_IDS: tuple[int, ...] = tuple(range(ECMWF_MEMBER_COUNT))
ECMWF_DEFAULT_EXPIRY_HOURS = 6
ECMWF_RECENT_RUN_HOURS = 48  # Younger runs may still be publishing; re-read their gaps.
ECMWF_PUBLICATION_LAG_HOURS = 9  # Only picks the default run when the caller names none.
DEFAULT_MAX_WORKERS = 4
MAX_WORKERS_LIMIT = 32
SCORE_ROLE_TOTAL_CLOUD_ONLY = "ecmwf_total_cloud_only"
SCORE_ROLE_CLEAR_SKY_ONLY = "clear_sky_only"
_BBOX_EPS = 1e-6

ECMWFSiteCoord = GEFSSiteCoord


@dataclass(frozen=True)
class ECMWFDatasetSpec:
    source_id: str
    dataset_id: str
    run_hours: tuple[int, ...]
    lead_hours: tuple[int, ...]
    attribution: str


ECMWF_DATASETS: dict[str, ECMWFDatasetSpec] = {
    spec.source_id: spec
    for spec in (
        ECMWFDatasetSpec(
            ECMWF_IFS_SOURCE_ID,
            "ecmwf-ifs-ens-forecast-15-day-0-25-degree",
            (0,),
            tuple(range(0, 145, 3)) + tuple(range(150, 361, 6)),
            "ECMWF IFS ENS forecast data processed by dynamical.org from ECMWF Open Data.",
        ),
        ECMWFDatasetSpec(
            ECMWF_AIFS_SOURCE_ID,
            "ecmwf-aifs-ens-forecast",
            (0, 6, 12, 18),
            tuple(range(0, 361, 6)),
            "ECMWF AIFS ENS forecast data processed by dynamical.org from ECMWF Open Data.",
        ),
    )
}


@dataclass(frozen=True)
class ECMWFFieldSpec:
    field: str
    source_var: str
    source_units: str
    units: str  # Archive convention, shared with nl_gefs_ingest.
    add_offset: float = 0.0


ECMWF_FIELD_SPECS: dict[str, ECMWFFieldSpec] = {
    spec.field: spec
    for spec in (
        ECMWFFieldSpec("total_cloud_cover", "total_cloud_cover_atmosphere", "percent", "%"),
        ECMWFFieldSpec("temperature_2m", "temperature_2m", "degree_Celsius", "K", 273.15),
        ECMWFFieldSpec("dew_point_temperature_2m", "dew_point_temperature_2m", "degree_Celsius", "K", 273.15),
        ECMWFFieldSpec("u_wind_10m", "wind_u_10m", "m s-1", "m/s"),
        ECMWFFieldSpec("v_wind_10m", "wind_v_10m", "m s-1", "m/s"),
    )
}
ECMWF_DEFAULT_FIELDS: tuple[str, ...] = ("total_cloud_cover",)


class ECMWFIngestError(ValueError):
    """Structured validation, dependency or read error in ECMWF ingest."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class FieldRead:
    """One run and variable, subset to the window: ``values[lead, member, lat, lon]``."""

    values: np.ndarray
    lead_hours: Sequence[int]
    member_ids: Sequence[int]
    lat_axis: np.ndarray
    lon_axis: np.ndarray
    units: str


class ECMWFReader(Protocol):
    """Injectable dataset reader. Optional ``attribution``/``licence``/``store_version`` strings."""

    def has_run(self, run_dt: datetime) -> bool: ...

    def planned_bytes(self, run_dt: datetime, source_var: str, bbox: Mapping[str, float]) -> int: ...

    def read_field(
        self, run_dt: datetime, source_var: str, lead_hours: Sequence[int], bbox: Mapping[str, float]
    ) -> FieldRead: ...


def _get_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": ECMWF_USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed https catalog
        return json.load(resp)


def resolve_stac_dataset(dataset_id: str, *, get_json: Any = _get_json) -> dict[str, str]:
    """Return ``href``, ``attribution`` and ``licence`` for one dataset from the STAC catalog."""
    catalog = get_json(ECMWF_STAC_CATALOG_URL)
    for link in catalog.get("links", ()):
        if link.get("rel") != "child":
            continue
        url = urljoin(ECMWF_STAC_CATALOG_URL, link.get("href", ""))
        if url.rstrip("/").split("/")[-2] != dataset_id:
            continue
        collection = get_json(url)
        licences = "; ".join(
            f"{item.get('title', '')} {item['href']}".strip()
            for item in collection.get("links", ())
            if item.get("rel") == "license"
        )
        href = collection.get("assets", {}).get("icechunk-https", {}).get("href")
        attribution = collection.get("attribution")
        if not href or not attribution or not licences:
            raise ECMWFIngestError("invalid_catalog", f"STAC collection {dataset_id} is incomplete.")
        return {"href": href, "attribution": attribution, "licence": licences}
    raise ECMWFIngestError("dataset_not_in_catalog", f"{dataset_id} is not in the STAC catalog.")


class DynamicalECMWFReader:
    """Anonymous reader for one dynamical.org ECMWF Icechunk dataset."""

    def __init__(self, dataset_id: str) -> None:
        try:
            import icechunk  # type: ignore[import-untyped]
            import xarray  # type: ignore[import-untyped]
            import zarr  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ECMWFIngestError(
                "packages_unavailable",
                "ECMWF ingest needs Python 3.12+ with icechunk>=2, xarray and zarr "
                f"(missing: {exc.name}).",
            ) from exc
        if int(str(icechunk.__version__).split(".")[0]) < 2:
            raise ECMWFIngestError(
                "packages_unavailable", f"ECMWF ingest needs icechunk>=2, found {icechunk.__version__}."
            )
        self._icechunk, self._xarray, self._zarr = icechunk, xarray, zarr
        self.dataset_id = dataset_id
        self._ds: Any = None
        self._store: Any = None
        self.attribution = self.licence = self.store_version = None

    def open(self) -> None:
        if self._ds is not None:
            return
        meta = resolve_stac_dataset(self.dataset_id)
        repo = self._icechunk.Repository.open(self._icechunk.http_storage(meta["href"]))
        session = repo.readonly_session("main")
        self._store = session.store
        self._ds = self._xarray.open_zarr(self._store, chunks=None)
        self.attribution, self.licence = meta["attribution"], meta["licence"]
        self.store_version = f"{self._ds.attrs.get('dataset_version', '?')}@{session.snapshot_id}"

    def _run_index(self, run_dt: datetime) -> int | None:
        self.open()
        target = np.datetime64(run_dt.astimezone(timezone.utc).replace(tzinfo=None), "ns")
        hits = np.nonzero(self._ds["init_time"].values.astype("datetime64[ns]") == target)[0]
        return int(hits[0]) if hits.size else None

    def has_run(self, run_dt: datetime) -> bool:
        return self._run_index(run_dt) is not None

    def _window(self, bbox: Mapping[str, float]) -> tuple[np.ndarray, np.ndarray]:
        lats, lons = self._ds["latitude"].values, self._ds["longitude"].values
        return (
            np.nonzero((lats >= bbox["lat_min"] - _BBOX_EPS) & (lats <= bbox["lat_max"] + _BBOX_EPS))[0],
            np.nonzero((lons >= bbox["lon_min"] - _BBOX_EPS) & (lons <= bbox["lon_max"] + _BBOX_EPS))[0],
        )

    def planned_bytes(self, run_dt: datetime, source_var: str, bbox: Mapping[str, float]) -> int:
        """Compressed bytes of the shard indexes and inner chunks this run's window needs.

        Read from the Zarr v3 shard index (one extra small request per shard).
        Excludes catalog and Icechunk repository metadata.
        """
        from zarr.abc.store import SuffixByteRequest  # type: ignore[import-untyped]
        from zarr.core.buffer import default_buffer_prototype  # type: ignore[import-untyped]
        from zarr.core.sync import sync  # type: ignore[import-untyped]

        run_idx = self._run_index(run_dt)
        rows, cols = self._window(bbox)
        arr = self._zarr.open_array(self._store, path=source_var, mode="r")
        inner, shard = arr.chunks, arr.shards
        if run_idx is None or shard is None or not rows.size or not cols.size:
            raise ECMWFIngestError("unexpected_layout", f"Cannot size {source_var} for this run.")
        if shard[0] != 1 or shard[1:3] != inner[1:3]:
            raise ECMWFIngestError("unexpected_layout", f"Unexpected shard shape {shard} for {source_var}.")
        per_lat, per_lon = shard[3] // inner[3], shard[4] // inner[4]
        index_bytes = per_lat * per_lon * 16 + 4  # (offset, nbytes) uint64 pairs + crc32c
        wanted: dict[tuple[int, int], list[int]] = {}
        for i in sorted({int(r) // inner[3] for r in rows}):
            for j in sorted({int(c) // inner[4] for c in cols}):
                wanted.setdefault((i // per_lat, j // per_lon), []).append((i % per_lat) * per_lon + j % per_lon)
        total = 0
        for (si, sj), slots in wanted.items():
            buf = sync(
                self._store.get(
                    f"{source_var}/c/{run_idx}/0/0/{si}/{sj}",
                    prototype=default_buffer_prototype(),
                    byte_range=SuffixByteRequest(index_bytes),
                )
            )
            if buf is None:
                continue  # Shard never written: every value reads as the NaN fill.
            table = np.frombuffer(buf.to_bytes()[:-4], dtype="<u8").reshape(-1, 2)
            total += index_bytes + sum(int(table[s, 1]) for s in slots if table[s, 1] != 2**64 - 1)
        return total

    def read_field(
        self, run_dt: datetime, source_var: str, lead_hours: Sequence[int], bbox: Mapping[str, float]
    ) -> FieldRead:
        run_idx = self._run_index(run_dt)
        rows, cols = self._window(bbox)
        axis = (self._ds["lead_time"].values / np.timedelta64(1, "h")).astype(int)
        lead_idx = [i for i, h in enumerate(axis) if int(h) in set(lead_hours)]
        # Slices only: integer-array indexing loads far more than the window. A chunk
        # holds every lead, so take them all and pick the requested ones in memory.
        var = self._ds[source_var]
        window = var.isel(
            init_time=run_idx,
            latitude=slice(int(rows[0]), int(rows[-1]) + 1),
            longitude=slice(int(cols[0]), int(cols[-1]) + 1),
        ).load()
        values = window.transpose("lead_time", "ensemble_member", "latitude", "longitude").values[lead_idx]
        return FieldRead(
            values=values,
            lead_hours=[int(axis[i]) for i in lead_idx],
            member_ids=[int(m) for m in self._ds["ensemble_member"].values],
            lat_axis=self._ds["latitude"].values[rows],
            lon_axis=self._ds["longitude"].values[cols],
            units=str(var.attrs.get("units", "")),
        )


def _parse_utc(value: Any, label: str) -> datetime:
    try:
        return parse_rfc3339_instant(value, label)
    except PlanValidationError as exc:
        raise ECMWFIngestError("invalid_timestamp", f"{label}: {exc.message}") from exc


def _dataset_spec(source_id: str) -> ECMWFDatasetSpec:
    if source_id not in ECMWF_DATASETS:
        raise ECMWFIngestError(
            "unsupported_source", f"source_id must be one of {', '.join(ECMWF_DATASETS)}; got {source_id!r}."
        )
    return ECMWF_DATASETS[source_id]


def _validate_fields(fields: Sequence[str] | None) -> tuple[str, ...]:
    selected = ECMWF_DEFAULT_FIELDS if fields is None else tuple(fields)
    if not selected or len(set(selected)) != len(selected) or any(f not in ECMWF_FIELD_SPECS for f in selected):
        raise ECMWFIngestError(
            "unsupported_field", f"fields must be unique names from: {', '.join(ECMWF_FIELD_SPECS)}."
        )
    return selected


def _validate_leads(spec: ECMWFDatasetSpec, lead_hours: Sequence[int] | None) -> tuple[int, ...]:
    if lead_hours is None:
        return spec.lead_hours
    leads = tuple(lead_hours)
    if not leads or len(set(leads)) != len(leads) or any(
        type(h) is not int or h not in spec.lead_hours for h in leads
    ):
        raise ECMWFIngestError(
            "invalid_leads", f"lead_hours must be unique published {spec.source_id} steps; got {leads!r}."
        )
    return tuple(sorted(leads))


def _validate_max_workers(max_workers: int) -> int:
    if type(max_workers) is not int or not (1 <= max_workers <= MAX_WORKERS_LIMIT):
        raise ECMWFIngestError(
            "invalid_max_workers", f"max_workers must be an integer in [1, {MAX_WORKERS_LIMIT}]."
        )
    return max_workers


def _enumerate_run_dts(
    spec: ECMWFDatasetSpec,
    *,
    run_utcs: Sequence[str] | None,
    start_utc: str | None,
    end_utc: str | None,
    cycle_hours: Sequence[int] | None,
    now_dt: datetime,
) -> list[datetime]:
    hours = sorted(set(spec.run_hours if cycle_hours is None else cycle_hours))
    if not hours or any(h not in spec.run_hours for h in hours):
        raise ECMWFIngestError("invalid_cycle", f"{spec.source_id} runs at {spec.run_hours} UTC only.")
    if run_utcs is not None:
        runs = sorted({_parse_utc(r, "run_utcs") for r in run_utcs})
        if any(r.hour not in spec.run_hours or r.minute or r.second for r in runs):
            raise ECMWFIngestError("invalid_cycle", f"{spec.source_id} runs at {spec.run_hours} UTC only.")
        return runs
    if start_utc is not None and end_utc is not None:
        start, end = _parse_utc(start_utc, "start_utc"), _parse_utc(end_utc, "end_utc")
        if end < start:
            raise ECMWFIngestError("invalid_window", "end_utc must be >= start_utc.")
        day = start.replace(hour=0, minute=0, second=0, microsecond=0)
        out: list[datetime] = []
        while day <= end:
            out.extend(c for c in (day.replace(hour=h) for h in hours) if start <= c <= end)
            day += timedelta(days=1)
        return out
    ref = now_dt - timedelta(hours=ECMWF_PUBLICATION_LAG_HOURS)
    day = ref.replace(hour=0, minute=0, second=0, microsecond=0)
    candidates = [(day - timedelta(days=d)).replace(hour=h) for d in (0, 1) for h in hours]
    return [max(c for c in candidates if c <= ref)]


def _revision_number(revision: str) -> int:
    return int(revision[1:]) if revision[1:].isdigit() else 0


def _run_slices(archive: NLArchive, source_id: str, field: str, run_dt: datetime) -> dict[str, Any]:
    """This run's newest revision per valid time (metadata only).

    One archive query per run and field: the shared archive filters by valid time
    after reading every row of the field, so per-lead lookups would not scale.
    """
    run_s = _format_utc(run_dt)
    rows = archive.query_grid_as_of(
        source_id,
        field,
        run_s,
        _format_utc(run_dt + timedelta(hours=360)),
        decision_cutoff_utc="9999-12-31T00:00:00Z",
        include_array=False,
        latest_per_valid=False,
    )
    out: dict[str, Any] = {}
    for rec in sorted(rows, key=lambda r: (_revision_number(r.revision), r.slice_id)):
        if rec.run_utc == run_s:
            out[rec.valid_utc] = rec
    return out


def _stored_array(archive: NLArchive, source_id: str, rec: Any) -> np.ndarray:
    return next(
        r.array
        for r in archive.list_grid_history(source_id, rec.field, rec.valid_utc, include_array=True)
        if r.slice_id == rec.slice_id
    )


def _orient_and_crop(read: FieldRead, bbox: Mapping[str, float]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return ``values[lead, 51, lat, lon]`` with ascending axes and members at their ids."""
    values = np.asarray(read.values, dtype=np.float32)
    lats = np.asarray(read.lat_axis, dtype=np.float64)
    lons = ((np.asarray(read.lon_axis, dtype=np.float64) + 180.0) % 360.0) - 180.0
    ids = [int(m) for m in read.member_ids]
    if values.shape != (len(read.lead_hours), len(ids), lats.size, lons.size):
        raise ECMWFIngestError("invalid_grid", f"Array shape {values.shape} does not match its axes.")
    if len(set(ids)) != len(ids) or any(m not in ECMWF_MEMBER_IDS for m in ids):
        raise ECMWFIngestError("invalid_member", "Member ids must be unique integers in 0..50.")
    lat_keep = [i for i in np.argsort(lats) if bbox["lat_min"] - _BBOX_EPS <= lats[i] <= bbox["lat_max"] + _BBOX_EPS]
    lon_keep = [i for i in np.argsort(lons) if bbox["lon_min"] - _BBOX_EPS <= lons[i] <= bbox["lon_max"] + _BBOX_EPS]
    if not lat_keep or not lon_keep:
        raise ECMWFIngestError("empty_crop", "Island window contains zero grid cells.")
    out = np.full((values.shape[0], ECMWF_MEMBER_COUNT, len(lat_keep), len(lon_keep)), np.nan, dtype=np.float32)
    out[:, ids] = values[:, :, lat_keep][:, :, :, lon_keep]
    out[~np.isfinite(out)] = np.nan
    return out, lats[lat_keep], lons[lon_keep]


def ingest_ecmwf_run(
    archive: NLArchive,
    run_utc: str,
    *,
    reader: ECMWFReader,
    source_id: str = ECMWF_IFS_SOURCE_ID,
    lead_hours: Sequence[int] | None = None,
    fields: Sequence[str] | None = None,
    bbox: Mapping[str, float] | None = None,
    revision: str = "r1",
    snapshot_role: str | None = None,
    evidence_kind: str = "provider",
    expiry_hours: int = ECMWF_DEFAULT_EXPIRY_HOURS,
    max_bytes: int | None = None,
    now_utc: str | None = None,
    received_utc: str | None = None,
    max_workers: int = DEFAULT_MAX_WORKERS,
    resume: bool = True,
) -> dict[str, Any]:
    """Ingest one run: one read per field, one ``(51, H, W)`` slice per lead.

    With ``resume`` a stored slice is skipped, except on a run younger than
    ``ECMWF_RECENT_RUN_HOURS`` whose slice still has missing members. A re-read
    that only fills previously missing values is appended as the next revision.
    Any other difference goes to the archive's append-only conflict check.
    """
    spec = _dataset_spec(source_id)
    workers = _validate_max_workers(max_workers)
    selected_fields = _validate_fields(fields)
    leads = _validate_leads(spec, lead_hours)
    if evidence_kind not in EVIDENCE_KINDS:
        raise ECMWFIngestError("invalid_enum", f"Unsupported evidence_kind {evidence_kind!r}.")
    window = dict(NL_ISLAND_BBOX if bbox is None else bbox)
    run_dt = _enumerate_run_dts(
        spec, run_utcs=[run_utc], start_utc=None, end_utc=None, cycle_hours=None,
        now_dt=datetime.now(timezone.utc),
    )[0]
    run_s = _format_utc(run_dt)
    now_dt = _parse_utc(now_utc, "now_utc") if now_utc is not None else datetime.now(timezone.utc)
    recent = now_dt - run_dt <= timedelta(hours=ECMWF_RECENT_RUN_HOURS)
    role = _snapshot_role_for_run(run_dt, snapshot_role)
    valid_of = {h: _format_utc(run_dt + timedelta(hours=h)) for h in leads}
    stored = archive.existing_grid_slices(source_id, fields=selected_fields, run_utc=run_s)

    result: dict[str, Any] = {
        "source": source_id,
        "run_utc": run_s,
        "run_local": to_st_johns_display(run_s),
        "snapshot_role": role,
        "slices_written": 0,
        "slices_deduplicated": 0,
        "slices_skipped_cached": 0,
        "missing_member_slices": 0,
        "bytes_fetched": 0,
        "budget_hit": False,
        "run_absent": False,
        "unavailable": [],
        "pending_member_slices": 0,
        "errors": [],
    }
    # Stored metadata is only needed to revisit a young run or to compare a re-read.
    previous: dict[str, dict[str, Any]] = (
        {f: _run_slices(archive, source_id, f, run_dt) for f in selected_fields}
        if stored and (recent or not resume)
        else {}
    )
    needed: dict[str, list[int]] = {}
    for field in selected_fields:
        for lead in leads:
            if resume and (field, run_s, valid_of[lead]) in stored:
                rec = previous.get(field, {}).get(valid_of[lead])
                if rec is None or not rec.extra_meta.get("missing_member_count"):
                    result["slices_skipped_cached"] += 1
                    continue
            needed.setdefault(field, []).append(lead)

    def _error(stage: str, code: str, field: str | None = None, lead: int | None = None) -> None:
        item: dict[str, Any] = {"run_utc": run_s, "stage": stage, "code": code}
        if field is not None:
            item["field"] = field
        if lead is not None:
            item["lead_hour"] = lead
        result["errors"].append(item)

    if not needed:
        return result
    try:
        if not reader.has_run(run_dt):
            result["run_absent"] = True
            return result
        planned: dict[str, int] = {}
        for field in list(needed):
            size = int(reader.planned_bytes(run_dt, ECMWF_FIELD_SPECS[field].source_var, window))
            if max_bytes is not None and sum(planned.values()) + size > max_bytes:
                result["budget_hit"] = True
                del needed[field]
                continue
            planned[field] = size
    except ECMWFIngestError:
        raise
    except Exception as exc:
        _error("open", type(exc).__name__)
        return result

    def _read(field: str) -> tuple[str, FieldRead | None, datetime, str | None]:
        try:
            read = reader.read_field(run_dt, ECMWF_FIELD_SPECS[field].source_var, needed[field], window)
        except Exception as exc:
            return field, None, datetime.now(timezone.utc), type(exc).__name__
        return field, read, datetime.now(timezone.utc), None

    attribution = getattr(reader, "attribution", None) or spec.attribution
    licence = getattr(reader, "licence", None) or ECMWF_LICENCE
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(needed)))) as pool:
        # Workers only read; every archive call stays on this thread.
        for field, read, received_dt, failure in pool.map(_read, list(needed)):
            fspec = ECMWF_FIELD_SPECS[field]
            if read is None:
                _error("read", str(failure), field)
                continue
            result["bytes_fetched"] += planned[field]
            if read.units != fspec.source_units:
                _error("units", "incompatible_unit", field)
                continue
            try:
                cube, lats, lons = _orient_and_crop(read, window)
            except ECMWFIngestError as exc:
                _error("grid", exc.code, field)
                continue
            if fspec.add_offset:
                cube = (cube + np.float32(fspec.add_offset)).astype(np.float32)
            rec_dt = _parse_utc(received_utc, "received_utc") if received_utc is not None else received_dt
            rec_s = _format_utc(rec_dt)
            position = {int(h): i for i, h in enumerate(read.lead_hours)}
            for lead in needed[field]:
                valid_s = valid_of[lead]
                if lead not in position:
                    result["unavailable"].append({"field": field, "lead_hour": lead, "reason": "lead_absent"})
                    continue
                arr = np.ascontiguousarray(cube[position[lead]])
                present = [m for m in ECMWF_MEMBER_IDS if np.isfinite(arr[m]).any()]
                if not present:
                    result["unavailable"].append({"field": field, "lead_hour": lead, "reason": "lead_unpublished"})
                    continue
                missing = [m for m in ECMWF_MEMBER_IDS if m not in present]
                result["missing_member_slices"] += len(missing)
                if missing and recent:
                    result["pending_member_slices"] += 1
                slice_revision = revision
                prior = previous.get(field, {}).get(valid_s)
                if prior is not None:
                    if prior.raw_sha256 == hashlib.sha256(arr.tobytes()).hexdigest():
                        result["slices_deduplicated"] += 1
                        continue
                    number = _revision_number(prior.revision)
                    old = _stored_array(archive, source_id, prior)
                    slice_revision = prior.revision
                    if number and _revision_number(revision) > number:
                        slice_revision = revision  # Caller bumped it on purpose.
                    elif (
                        number
                        and old.shape == arr.shape
                        and np.array_equal(old[np.isfinite(old)], arr[np.isfinite(old)])
                    ):
                        slice_revision = f"r{number + 1}"
                valid_dt = run_dt + timedelta(hours=lead)
                try:
                    put = archive.put_grid_slice(
                        source=source_id,
                        field=field,
                        array=arr,
                        run_utc=run_s,
                        release_utc=rec_s,
                        received_utc=rec_s,
                        valid_utc=valid_s,
                        expires_utc=_format_utc(valid_dt + timedelta(hours=expiry_hours)),
                        revision=slice_revision,
                        snapshot_role=role,
                        evidence_kind=evidence_kind,
                        tier="historical_archive" if valid_dt < now_dt else "live",
                        grid_id=ECMWF_GRID_ID,
                        units=fspec.units,
                        provider_attribution=attribution,
                        licence=licence,
                        grid_meta={
                            "bbox": window,
                            "crs": "EPSG:4326",
                            "lat_axis": lats.tolist(),
                            "lon_axis": lons.tolist(),
                        },
                        extra_meta={
                            "schema_version": ECMWF_SCHEMA_VERSION,
                            "dataset_id": spec.dataset_id,
                            "store_version": getattr(reader, "store_version", None),
                            "source_variable": fspec.source_var,
                            "source_units": fspec.source_units,
                            "unit_offset_added": fspec.add_offset,
                            "lead_hour": lead,
                            "release_utc_source": "received_utc_fallback",
                            "present_member_count": len(present),
                            "present_member_ids": present,
                            "missing_member_count": len(missing),
                            "missing_member_ids": missing,
                            "missing_value_count": int(np.count_nonzero(~np.isfinite(arr))),
                            "member_index_convention": "0..50=ensemble_member",
                            "ensemble_mean_substituted": False,
                            "renormalization_applied": False,
                            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                        },
                        dtype="float32",
                        member_ids=list(ECMWF_MEMBER_IDS),
                    )
                except ArchiveValidationError as exc:
                    if exc.code != "immutable_conflict":
                        raise
                    _error("archive", exc.code, field, lead)
                    continue
                result["slices_deduplicated" if put["deduplicated"] else "slices_written"] += 1
    return result


def sync_once(
    archive: NLArchive,
    *,
    source_id: str = ECMWF_IFS_SOURCE_ID,
    run_utcs: Sequence[str] | None = None,
    start_utc: str | None = None,
    end_utc: str | None = None,
    cycle_hours: Sequence[int] | None = None,
    lead_hours: Sequence[int] | None = None,
    fields: Sequence[str] | None = None,
    reader: ECMWFReader | None = None,
    bbox: Mapping[str, float] | None = None,
    revision: str = "r1",
    evidence_kind: str = "provider",
    expiry_hours: int = ECMWF_DEFAULT_EXPIRY_HOURS,
    max_runs: int | None = None,
    max_bytes: int | None = None,
    now_utc: str | None = None,
    received_utc: str | None = None,
    resume: bool = True,
    max_workers: int = DEFAULT_MAX_WORKERS,
) -> dict[str, Any]:
    """Resumable single-pass sync for one ECMWF dataset, selected by ``source_id``.

    Resume is decided by the slices already in the archive, so interrupted,
    absent or partly published runs are retried. ``max_bytes`` bounds the
    compressed chunk bytes (see ``DynamicalECMWFReader.planned_bytes``).
    """
    spec = _dataset_spec(source_id)
    workers = _validate_max_workers(max_workers)
    selected_fields = _validate_fields(fields)
    leads = _validate_leads(spec, lead_hours)
    now_dt = _parse_utc(now_utc, "now_utc") if now_utc is not None else datetime.now(timezone.utc)
    now_s = _format_utc(now_dt)
    runs = _enumerate_run_dts(
        spec, run_utcs=run_utcs, start_utc=start_utc, end_utc=end_utc,
        cycle_hours=cycle_hours, now_dt=now_dt,
    )
    if max_runs is not None:
        if type(max_runs) is not int or max_runs < 0:
            raise ECMWFIngestError("invalid_input", "max_runs must be a non-negative integer.")
        runs = runs[:max_runs]
    # Built before any run so a missing package fails once.
    active = reader if reader is not None else DynamicalECMWFReader(spec.dataset_id)

    totals: Counter[str] = Counter()
    errors: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    incomplete: list[str] = []
    budget_hit = False
    previous = archive.get_sync_checkpoint(source_id)
    last_run_s = previous.last_run_utc if previous else None
    last_valid_s = previous.last_valid_utc if previous else None
    runs_processed = 0

    def _checkpoint(status: str, written: int, size: int) -> None:
        archive.update_sync_checkpoint(
            source_id,
            last_run_utc=last_run_s,
            last_valid_utc=last_valid_s,
            last_success_utc=now_s if status == "ok" else None,
            cursor={"fields": list(selected_fields), "incomplete_runs": incomplete[-2048:]},
            status=status,
            error_code=errors[-1]["code"] if errors else (gaps[-1]["reason"] if gaps else None),
            records_ingested_delta=written,
            bytes_ingested_delta=size,
            updated_utc=now_s,
        )

    for run_dt in runs:
        res = ingest_ecmwf_run(
            archive,
            _format_utc(run_dt),
            reader=active,
            source_id=source_id,
            lead_hours=leads,
            fields=selected_fields,
            bbox=bbox,
            revision=revision,
            evidence_kind=evidence_kind,
            expiry_hours=expiry_hours,
            max_bytes=None if max_bytes is None else max_bytes - totals["bytes_fetched"],
            now_utc=now_s,
            received_utc=received_utc,
            max_workers=workers,
            resume=resume,
        )
        runs_processed += 1
        for key in (
            "slices_written", "slices_deduplicated", "slices_skipped_cached",
            "missing_member_slices", "bytes_fetched",
        ):
            totals[key] += res[key]
        errors.extend(res["errors"])
        if res["run_absent"]:
            gaps.append({"run_utc": res["run_utc"], "reason": "run_absent"})
        gaps.extend({"run_utc": res["run_utc"], **item} for item in res["unavailable"])
        budget_hit = budget_hit or res["budget_hit"]
        if (
            res["run_absent"] or res["unavailable"] or res["errors"]
            or res["budget_hit"] or res["pending_member_slices"]
        ):
            incomplete.append(res["run_utc"])
        if res["slices_written"] or res["slices_deduplicated"] or res["slices_skipped_cached"]:
            run_s = res["run_utc"]
            stored = archive.existing_grid_slices(source_id, fields=selected_fields, run_utc=run_s)
            if stored:
                last_run_s = max(run_s, last_run_s or run_s)
                last_valid_s = max([v for _, _, v in stored] + ([last_valid_s] if last_valid_s else []))
        _checkpoint(
            "partial" if res["run_utc"] in incomplete else "ok",
            res["slices_written"],
            res["bytes_fetched"],
        )
        if budget_hit:
            break

    kept = totals["slices_written"] + totals["slices_deduplicated"] + totals["slices_skipped_cached"]
    status = "ok" if not incomplete else ("partial" if kept else "error")
    if runs:
        _checkpoint(status, 0, 0)
    result = {
        "schema_version": ECMWF_SCHEMA_VERSION,
        "source": source_id,
        "dataset_id": spec.dataset_id,
        "status": status,
        "runs_processed": runs_processed,
        "slices_written": totals["slices_written"],
        "slices_deduplicated": totals["slices_deduplicated"],
        "slices_skipped_cached": totals["slices_skipped_cached"],
        "missing_member_slices": totals["missing_member_slices"],
        "bytes_fetched": totals["bytes_fetched"],
        "bytes_basis": "compressed_shard_index_and_chunks",
        "budget_hit": budget_hit,
        "incomplete_runs": incomplete,
        "gaps": gaps,
        "errors": errors,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _check_safe_payload(result, "sync_once.")
    return result


def sync_backfill(
    archive: NLArchive,
    *,
    source_id: str,
    start_utc: str,
    end_utc: str,
    now_utc: str,
    cycle_hours: Sequence[int] | None = None,
    reader: ECMWFReader | None = None,
    resume: bool = True,
    max_workers: int = DEFAULT_MAX_WORKERS,
) -> dict[str, Any]:
    """``sync_once`` over the window, then the newest complete run of any cycle.

    ``cycle_hours`` limits the window only. Runs of the last
    ``ECMWF_RECENT_RUN_HOURS`` are then tried newest first until one is
    complete, so AIFS reaches 15 days from its latest run even when the past is
    filled with 18 UTC alone.
    """
    spec = _dataset_spec(source_id)
    active = reader if reader is not None else DynamicalECMWFReader(spec.dataset_id)
    common: dict[str, Any] = {
        "source_id": source_id, "now_utc": now_utc, "reader": active,
        "resume": resume, "max_workers": max_workers,
    }
    result = sync_once(archive, start_utc=start_utc, end_utc=end_utc, cycle_hours=cycle_hours, **common)
    now_dt = _parse_utc(now_utc, "now_utc")
    recent = _enumerate_run_dts(
        spec, run_utcs=None, start_utc=_format_utc(now_dt - timedelta(hours=ECMWF_RECENT_RUN_HOURS)),
        end_utc=now_utc, cycle_hours=None, now_dt=now_dt,
    )
    result["newest_complete_run_utc"] = None
    for run_dt in reversed(recent):
        newest = sync_once(archive, run_utcs=[_format_utc(run_dt)], **common)
        for key in ("slices_written", "bytes_fetched"):
            result[key] += newest[key]
        result["errors"].extend(e for e in newest["errors"] if e not in result["errors"])
        if newest["status"] == "ok":
            result["newest_complete_run_utc"] = _format_utc(run_dt)
            break
        if newest["errors"]:
            break
    if result["status"] == "ok" and result["newest_complete_run_utc"] is None:
        result["status"] = "partial"
    result["coverage_gaps"] = [*result["gaps"], *result["errors"]]
    return result


def read_ecmwf_point_series(
    archive: NLArchive,
    lat: float,
    lon: float,
    *,
    valid_start_utc: str,
    valid_end_utc: str,
    decision_cutoff_utc: str,
    source_id: str = ECMWF_IFS_SOURCE_ID,
    fields: Sequence[str] | None = None,
    snapshot_role: str | None = None,
    mode: str = "historical_replay",
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Nearest-cell 51-member series per field, causal, without echoing coordinates.

    A field with nothing eligible has ``count == 0``; missing values are ``None``.
    """
    spec = _dataset_spec(source_id)
    series = {
        field: archive.extract_point_series(
            source_id, field, lat, lon, valid_start_utc, valid_end_utc,
            decision_cutoff_utc=decision_cutoff_utc, snapshot_role=snapshot_role,
            mode=mode, now_utc=now_utc,
        )
        for field in _validate_fields(fields)
    }
    rows = [row for out in series.values() for row in out["series"]]
    result = {
        "schema_version": ECMWF_SCHEMA_VERSION,
        "source": source_id,
        "status": "unavailable" if not rows else "ready",
        "provider_attribution": rows[0]["provider_attribution"] if rows else spec.attribution,
        "licence": rows[0]["licence"] if rows else ECMWF_LICENCE,
        "fields": series,
        "display_timezone": DISPLAY_TIMEZONE,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
    }
    _check_safe_payload(result, "point_series.")
    return result


def _evaluate_ecmwf_cloud_frame(*, member_id: int, **kwargs: Any) -> dict[str, Any]:
    """Shared GEFS frame rules with ECMWF identity (the rules do not depend on the member)."""
    frame = _evaluate_gefs_cloud_frame(member_id=0, **kwargs)
    frame.pop("gefs_member")
    frame.update(member_id=member_id, member_label=MEMBER_LABELS[member_id], ensemble_member=member_id)
    if frame.get("score_role") == "gefs_total_cloud_only":
        frame["score_role"] = SCORE_ROLE_TOTAL_CLOUD_ONLY
    return frame


# ---------------------------------------------------------------------------
# V4 51-member ensemble adapter (same contract as build_v4_scenarios_from_gefs_archive)
# ---------------------------------------------------------------------------

def build_v4_scenarios_from_ecmwf_archive(
    archive: NLArchive,
    *,
    live_request: Mapping[str, Any],
    sites: Sequence[GEFSSiteCoord | Mapping[str, Any]],
    valid_start_utc: str,
    valid_end_utc: str,
    decision_cutoff_utc: str,
    viewing_direction: Mapping[str, Any] | None = None,
    source_id: str = ECMWF_IFS_SOURCE_ID,
    snapshot_role: str | None = None,
    mode: str = "historical_replay",
    assume_cell_union: bool = True,
    cloud_reconciliation: str = DEFAULT_CLOUD_RECONCILIATION,
    max_union_residual: Number = DEFAULT_MAX_UNION_RESIDUAL,
    allow_total_cloud_only: bool = True,
    mask_scores: Sequence[Number] | None = None,
    now_utc: str | None = None,
    max_verbose_frames: int = 2048,
) -> dict[str, Any]:
    """Read 51-member ECMWF slices causally from ``NLArchive`` into a V4 scenario payload.

    Only total cloud is archived from these datasets, so eligible frames are
    ``[1 - TCC, 1 - TCC]`` (``ecmwf_total_cloud_only``). Members keep ids ``0..50``
    and weight ``1/51``; missing members are never dropped or renormalized.
    """
    req = _validate_live_request(live_request)
    reconciliation_policy, residual_limit = _validate_cloud_reconciliation(
        cloud_reconciliation, max_union_residual
    )
    parsed_scores = _validate_mask_scores(mask_scores, "mask_scores")
    _resolve_path_models(req["path_models"], None)

    site_specs = _coerce_sites(sites)
    site_ids_from_specs = tuple(s[0] for s in site_specs)
    candidate_sites = req["candidate_sites"]
    missing_sites = [s for s in candidate_sites if s not in site_ids_from_specs]
    if missing_sites:
        raise ECMWFIngestError("invalid_sites", f"Missing site coordinates for: {', '.join(missing_sites)}.")
    site_coord_map = {sid: (lat, lon) for sid, lat, lon in site_specs}

    cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc")
    start_dt = _parse_utc(valid_start_utc, "valid_start_utc")
    end_dt = _parse_utc(valid_end_utc, "valid_end_utc")
    if end_dt < start_dt:
        raise ECMWFIngestError("invalid_window", "valid_end_utc must be >= valid_start_utc.")
    as_of_dt = _parse_utc(now_utc, "now_utc") if now_utc is not None else req["as_of_dt"]
    now_s = _format_utc(as_of_dt)

    # Extract nearest-cell 51-member time series causally via NLArchive (privacy-safe & hash-verified).
    extracted: dict[tuple[str, str], dict[str, Any]] = {}
    all_valid_times: set[str] = set()
    units_by_field: dict[str, str | None] = {f: None for f in CLOUD_FIELDS}
    meta_by_valid: dict[str, dict[str, Any]] = {}
    ev_kinds_seen: set[str] = set()
    revisions_seen: set[str] = set()

    for site_id in candidate_sites:
        lat, lon = site_coord_map[site_id]
        for field_name in CLOUD_FIELDS:
            try:
                series_out = archive.extract_point_series(
                    source_id,
                    field_name,
                    lat,
                    lon,
                    _format_utc(start_dt),
                    _format_utc(end_dt),
                    decision_cutoff_utc=_format_utc(cutoff_dt),
                    snapshot_role=snapshot_role,
                    mode=mode,
                    now_utc=now_s,
                )
            except ArchiveValidationError as exc:
                raise ECMWFIngestError(exc.code, exc.message) from exc
            extracted[(site_id, field_name)] = {}
            for row in series_out["series"]:
                v_utc = row["valid_utc"]
                all_valid_times.add(v_utc)
                extracted[(site_id, field_name)][v_utc] = row
                units_by_field[field_name] = row.get("units")
                ev_kinds_seen.add(str(row.get("evidence_kind", "unknown")))
                revisions_seen.add(str(row.get("revision", "")))
                if v_utc not in meta_by_valid:
                    meta_by_valid[v_utc] = row

    valid_times_utc = tuple(sorted(all_valid_times, key=lambda t: _parse_utc(t, "valid_utc")))
    valid_dts = tuple(_parse_utc(t, "valid_utc") for t in valid_times_utc)
    vd_by_site, vd_meta = _parse_viewing_direction(viewing_direction, candidate_sites, cutoff_dt)

    weather_ev_kind = (
        "simulation" if "simulation" in ev_kinds_seen
        else ("provider" if "provider" in ev_kinds_seen
              else ("retained" if "retained" in ev_kinds_seen else "unknown"))
    )
    parent_reason: str | None = None
    if not valid_times_utc:
        parent_reason = "ecmwf_archive_unavailable"
    elif (
        req["mode"] == "live_plan"
        and req["event_kind"] in ("provider", "retained")
        and weather_ev_kind == "simulation"
    ):
        parent_reason = "simulation_disallowed_for_non_simulation_plan"

    # Pre-compute per-(site, hour) directional slice.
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
    score_roles_seen: set[str] = set()
    reconciled_frames_count = 0
    total_cloud_only_frames_count = 0

    member_weather_bounds: dict[str, dict[int, tuple[Fraction, Fraction]]] = {s: {} for s in candidate_sites}
    member_combined_bounds: dict[str, dict[int, tuple[Fraction, Fraction]]] = {s: {} for s in candidate_sites}
    member_weather_complete: dict[str, dict[int, bool]] = {s: {} for s in candidate_sites}
    member_combined_complete: dict[str, dict[int, bool]] = {s: {} for s in candidate_sites}

    paired_complete_members: list[int] = []
    paired_missing_members: list[int] = []
    paired_combined_complete_members: list[int] = []
    paired_combined_missing_members: list[int] = []
    verbose_frames: list[dict[str, Any]] = []
    member_records: list[dict[str, Any]] = []

    for m in ECMWF_MEMBER_IDS:
        m_all_weather_ok = bool(valid_times_utc)
        m_all_combined_ok = bool(valid_times_utc)
        m_site_summary: dict[str, Any] = {}

        for site_id in candidate_sites:
            s_w_ok = bool(valid_times_utc)
            s_c_ok = bool(valid_times_utc)
            w_hour_lowers: list[Fraction] = []
            w_hour_uppers: list[Fraction] = []
            c_hour_lowers: list[Fraction] = []
            c_hour_uppers: list[Fraction] = []
            site_reasons: set[str] = set()

            for t_utc in valid_times_utc:
                vals_f: dict[str, Any] = {}
                units_f: dict[str, str | None] = {}
                present_f: dict[str, bool] = {}
                for fn in CLOUD_FIELDS:
                    row = extracted[(site_id, fn)].get(t_utc)
                    present_f[fn] = row is not None
                    if row is None:
                        vals_f[fn] = None
                        units_f[fn] = units_by_field.get(fn)
                        continue
                    units_f[fn] = row.get("units")
                    row_mids = row.get("member_ids")
                    row_vals = row.get("values")
                    if isinstance(row_mids, list) and isinstance(row_vals, list) and m in row_mids:
                        vals_f[fn] = row_vals[row_mids.index(m)]
                    else:
                        vals_f[fn] = None

                fmeta = _evaluate_ecmwf_cloud_frame(
                    member_id=m,
                    site_id=site_id,
                    valid_utc=t_utc,
                    values_by_field=vals_f,
                    units_by_field=units_f,
                    field_present_at_hour=present_f,
                    assume_cell_union=assume_cell_union,
                    cloud_reconciliation=reconciliation_policy,
                    max_union_residual=residual_limit,
                    allow_total_cloud_only=allow_total_cloud_only,
                    parent_unavailable_reason=parent_reason,
                    mask_scores=parsed_scores,
                )
                w_status = fmeta["weather_status"]
                frame_counts_total[w_status] += 1
                frame_counts_by_site[site_id][w_status] += 1
                if fmeta.get("score_role"):
                    score_roles_seen.add(str(fmeta["score_role"]))
                if w_status == "eligible" and fmeta.get("reconciliation_mode") == "envelope":
                    reconciled_frames_count += 1
                if w_status == "eligible" and fmeta.get("reconciliation_mode") == "total_cloud_only":
                    total_cloud_only_frames_count += 1

                w_lo = Fraction(fmeta["weather_bounds"]["lower_exact"])
                w_hi = Fraction(fmeta["weather_bounds"]["upper_exact"])
                w_hour_lowers.append(w_lo)
                w_hour_uppers.append(w_hi)

                if w_status != "eligible":
                    s_w_ok = False
                    s_c_ok = False
                    if fmeta["reason"]:
                        site_reasons.add(fmeta["reason"])

                dsl = dir_slices[site_id][t_utc]
                d_lo: Fraction = dsl["lower_factor"]
                d_hi: Fraction = dsl["upper_factor"]
                if dsl["directional_status"] == "obstructed":
                    c_lo, c_hi = Fraction(0), Fraction(0)
                    c_status = "obstructed"
                elif w_status != "eligible":
                    c_lo, c_hi = Fraction(0), d_hi
                    c_status = "unresolved_weather"
                elif dsl["has_terrain_gap"]:
                    if vd_meta["provided"]:
                        c_lo, c_hi = Fraction(0), d_hi
                        c_status = "unresolved_terrain"
                        s_c_ok = False
                        site_reasons.update(dsl["terrain_gaps"])
                    else:
                        # Weather-only mode when caller explicitly omits viewing_direction.
                        c_lo, c_hi = w_lo, w_hi
                        c_status = "eligible_weather_only"
                        site_reasons.add("viewing_direction_unavailable")
                else:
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

            if valid_times_utc:
                h_count = Fraction(len(valid_times_utc))
                m_w_lo = sum(w_hour_lowers, Fraction(0)) / h_count
                m_w_hi = sum(w_hour_uppers, Fraction(0)) / h_count
                m_c_lo = sum(c_hour_lowers, Fraction(0)) / h_count
                m_c_hi = sum(c_hour_uppers, Fraction(0)) / h_count
            else:
                m_w_lo, m_w_hi = Fraction(0), Fraction(1)
                m_c_lo, m_c_hi = Fraction(0), Fraction(1)

            member_weather_bounds[site_id][m] = (m_w_lo, m_w_hi)
            member_combined_bounds[site_id][m] = (m_c_lo, m_c_hi)
            member_weather_complete[site_id][m] = s_w_ok
            member_combined_complete[site_id][m] = s_c_ok
            if not s_w_ok:
                m_all_weather_ok = False
            if not s_c_ok:
                m_all_combined_ok = False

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

        member_records.append({
            "member_id": m,
            "member_label": MEMBER_LABELS[m],
            "ensemble_member": m,
            "weight": _fraction_record(Fraction(1, ECMWF_MEMBER_COUNT)),
            "paired_weather_complete": m_all_weather_ok,
            "paired_combined_complete": m_all_combined_ok,
            "sites": m_site_summary,
        })

    mass_ok = (
        len(paired_complete_members) + len(paired_missing_members) == ECMWF_MEMBER_COUNT
        and len(paired_combined_complete_members) + len(paired_combined_missing_members) == ECMWF_MEMBER_COUNT
    )
    if not mass_ok:
        raise ECMWFIngestError("mass_conservation_failed", "ECMWF 51-member mass failed to sum to 1.")

    n_frac = Fraction(ECMWF_MEMBER_COUNT)
    sites_summary: dict[str, Any] = {}
    for site_id in candidate_sites:
        w_comp = sum(1 for ok in member_weather_complete[site_id].values() if ok)
        w_unres = ECMWF_MEMBER_COUNT - w_comp
        c_comp = sum(1 for ok in member_combined_complete[site_id].values() if ok)
        c_unres = ECMWF_MEMBER_COUNT - c_comp
        w_lo = sum((b[0] for b in member_weather_bounds[site_id].values()), Fraction(0)) / n_frac
        w_hi = sum((b[1] for b in member_weather_bounds[site_id].values()), Fraction(0)) / n_frac
        c_lo = sum((b[0] for b in member_combined_bounds[site_id].values()), Fraction(0)) / n_frac
        c_hi = sum((b[1] for b in member_combined_bounds[site_id].values()), Fraction(0)) / n_frac
        svd = vd_by_site[site_id]
        sites_summary[site_id] = {
            "site_id": site_id,
            "access_status": svd["access_status"],
            "access_disposition": svd["access_disposition"],
            "access_reasons": list(svd["access_reasons"]),
            "darkness_cannot_prove_access": True,
            "viewing_overall_status": svd["overall_status"],
            "viewing_available": bool(svd["available"]),
            "viewing_missing_reasons": list(svd["missing_reasons"]),
            "frame_counts": {
                "total": len(valid_times_utc) * ECMWF_MEMBER_COUNT,
                "eligible": frame_counts_by_site[site_id]["eligible"],
                "impossible": frame_counts_by_site[site_id]["impossible"],
                "missing": frame_counts_by_site[site_id]["missing"],
                "unsupported": frame_counts_by_site[site_id]["unsupported"],
            },
            "weather_coverage": {
                "complete_members": w_comp,
                "unresolved_members": w_unres,
                "present_mass": _fraction_record(Fraction(w_comp, ECMWF_MEMBER_COUNT)),
                "missing_mass": _fraction_record(Fraction(w_unres, ECMWF_MEMBER_COUNT)),
                "score_bounds": _bound_record(w_lo, w_hi),
                "renormalization_applied": False,
            },
            "combined_directional": {
                "complete_members": c_comp,
                "unresolved_members": c_unres,
                "present_mass": _fraction_record(Fraction(c_comp, ECMWF_MEMBER_COUNT)),
                "missing_mass": _fraction_record(Fraction(c_unres, ECMWF_MEMBER_COUNT)),
                "score_bounds": _bound_record(c_lo, c_hi),
                "renormalization_applied": False,
                "directional_hours": dir_summary_by_site[site_id],
            },
        }

    paired_comparisons: list[dict[str, Any]] = []
    for i, site_a in enumerate(candidate_sites):
        for site_b in candidate_sites[i + 1:]:
            w_lo = sum(
                (member_weather_bounds[site_a][m][0] - member_weather_bounds[site_b][m][1] for m in ECMWF_MEMBER_IDS),
                Fraction(0),
            ) / n_frac
            w_hi = sum(
                (member_weather_bounds[site_a][m][1] - member_weather_bounds[site_b][m][0] for m in ECMWF_MEMBER_IDS),
                Fraction(0),
            ) / n_frac
            c_lo = sum(
                (member_combined_bounds[site_a][m][0] - member_combined_bounds[site_b][m][1] for m in ECMWF_MEMBER_IDS),
                Fraction(0),
            ) / n_frac
            c_hi = sum(
                (member_combined_bounds[site_a][m][1] - member_combined_bounds[site_b][m][0] for m in ECMWF_MEMBER_IDS),
                Fraction(0),
            ) / n_frac
            paired_comparisons.append({
                "site_a": site_a,
                "site_b": site_b,
                "weather_difference_bounds": _bound_record(w_lo, w_hi),
                "combined_difference_bounds": _bound_record(c_lo, c_hi),
                "member_identity_preserved": True,
                "renormalization_applied": False,
            })

    first_meta = meta_by_valid[valid_times_utc[0]] if valid_times_utc else None
    last_meta = meta_by_valid[valid_times_utc[-1]] if valid_times_utc else None
    paired_input_mass = Fraction(len(paired_complete_members), ECMWF_MEMBER_COUNT)
    paired_missing_mass = Fraction(len(paired_missing_members), ECMWF_MEMBER_COUNT)
    combined_input_mass = Fraction(len(paired_combined_complete_members), ECMWF_MEMBER_COUNT)
    combined_missing_mass = Fraction(len(paired_combined_missing_members), ECMWF_MEMBER_COUNT)

    if total_cloud_only_frames_count > 0 and len(score_roles_seen) == 1:
        primary_score_role = SCORE_ROLE_TOTAL_CLOUD_ONLY
    elif score_roles_seen == {SCORE_ROLE_CLEAR_SKY_ONLY}:
        primary_score_role = SCORE_ROLE_CLEAR_SKY_ONLY
    elif len(score_roles_seen) > 1:
        primary_score_role = "mixed"
    else:
        primary_score_role = next(iter(score_roles_seen), None)

    gaps: list[dict[str, str]] = list(req["gaps"])
    if parent_reason is not None:
        gaps.append({"stage": "weather", "code": parent_reason, "message": f"ECMWF archive unavailable ({parent_reason})."})
    if primary_score_role == SCORE_ROLE_TOTAL_CLOUD_ONLY:
        gaps.append({
            "stage": "cloud_layers",
            "code": SCORE_ROLE_TOTAL_CLOUD_ONLY,
            "message": "Only total_cloud_cover archived; using [1 - TCC, 1 - TCC] clear-fraction bounds without fabricating cloud layers.",
        })
    if not vd_meta["provided"] or vd_meta["status"] != "available":
        gaps.append({
            "stage": "viewing_direction",
            "code": str(vd_meta["reason"] or "viewing_direction_unavailable"),
            "message": "Directional viewing path is unavailable or excluded at decision cutoff.",
        })

    if parent_reason is not None or not valid_times_utc:
        status = "unavailable"
    elif paired_missing_members or (vd_meta["provided"] and paired_combined_missing_members) or not vd_meta["provided"]:
        status = "partial"
    else:
        status = "ready"

    evidence_kinds = sorted({k for k in (req["event_kind"], weather_ev_kind, vd_meta["evidence_kind"]) if k})
    has_simulation = "simulation" in evidence_kinds or bool(vd_meta["has_simulation"])
    overall_ev_kind = "simulation" if has_simulation else weather_ev_kind

    digest = _sha256_hex(canonical_json({
        "schema_version": SCENARIOS_SCHEMA_VERSION,
        "source": source_id,
        "request_id": req["request_id"],
        "cutoff_utc": _format_utc(cutoff_dt),
        "valid_times_utc": list(valid_times_utc),
        "candidate_sites": list(candidate_sites),
        "member_count": ECMWF_MEMBER_COUNT,
        "score_role": primary_score_role,
        "paired_complete": len(paired_complete_members),
        "paired_missing": len(paired_missing_members),
    }))

    result = {
        "schema_version": SCENARIOS_SCHEMA_VERSION,
        "scenario_id": f"v4ecmwf-{digest[:24]}",
        "status": status,
        "mode": req["mode"],
        "request_id": req["request_id"],
        "trace_id": req["trace_id"],
        "plan_id": req["plan_id"],
        "plan_revision": req["plan_revision"],
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": _format_utc(cutoff_dt),
        "decision_cutoff_local": to_st_johns_display(_format_utc(cutoff_dt)),
        "as_of_utc": now_s,
        "as_of_local": to_st_johns_display(now_s),
        "score_role": primary_score_role,
        "weather_provenance": {
            "source": source_id,
            "provider_attribution": first_meta["provider_attribution"] if first_meta else None,
            "licence": first_meta["licence"] if first_meta else None,
            "revision": ",".join(sorted(r for r in revisions_seen if r)) or None,
            "run_utc": first_meta["run_utc"] if first_meta else None,
            "run_local": to_st_johns_display(first_meta["run_utc"]) if first_meta else None,
            "release_utc": last_meta["release_utc"] if last_meta else None,
            "received_utc": last_meta["received_utc"] if last_meta else None,
            "received_local": to_st_johns_display(last_meta["received_utc"]) if last_meta else None,
            "expires_utc": first_meta["expires_utc"] if first_meta else None,
            "expires_local": to_st_johns_display(first_meta["expires_utc"]) if first_meta and first_meta["expires_utc"] else None,
            "valid_times_utc": list(valid_times_utc),
            "valid_times_local": [to_st_johns_display(t) for t in valid_times_utc],
            "units": dict(units_by_field),
            "evidence_kind": weather_ev_kind,
            "member_index_convention": "0..50=ensemble_member",
        },
        "viewing_direction_provenance": vd_meta,
        "candidate_sites": list(candidate_sites),
        "nominal_footprints_km": {
            sid: [float(v) for v in bounds]
            for sid, bounds in _nominal_site_footprints(candidate_sites, None).items()
        },
        "assume_cell_union": assume_cell_union,
        "cloud_reconciliation_policy": reconciliation_policy,
        "max_union_residual": _fraction_record(residual_limit),
        "reconciled_frames_count": reconciled_frames_count,
        "total_cloud_only_frames_count": total_cloud_only_frames_count,
        "coverage": {
            "member_count": ECMWF_MEMBER_COUNT,
            "cloud_reconciliation_policy": reconciliation_policy,
            "max_union_residual": _fraction_record(residual_limit),
            "reconciled_frames_count": reconciled_frames_count,
            "total_cloud_only_frames_count": total_cloud_only_frames_count,
            "frames": {
                "total": sum(frame_counts_total.values()),
                "eligible": frame_counts_total["eligible"],
                "reconciled": reconciled_frames_count,
                "impossible": frame_counts_total["impossible"],
                "missing": frame_counts_total["missing"],
                "unsupported": frame_counts_total["unsupported"],
            },
            "eligible_by_site": {
                sid: frame_counts_by_site[sid]["eligible"] for sid in candidate_sites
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
            "mass_conservation_ok": mass_ok,
            "renormalization_applied": False,
        },
        "sites": sites_summary,
        "paired_comparisons": paired_comparisons,
        "path_hypotheses": {},
        "members": member_records,
        "frames": verbose_frames,
        "frames_truncated": sum(frame_counts_total.values()) > len(verbose_frames),
        "gaps": gaps,
        "evidence_kind": overall_ev_kind,
        "evidence_separation": {
            "event_evidence_kind": req["event_kind"],
            "weather_evidence_kind": weather_ev_kind,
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
    _check_safe_payload(result, "")
    return result


# ---------------------------------------------------------------------------
# CLI entrypoint: python -B -m avalon.nl_ecmwf_ingest
# ---------------------------------------------------------------------------

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -B -m avalon.nl_ecmwf_ingest",
        description="Resumable ECMWF IFS/AIFS ensemble ingestor (dynamical.org) for the local NL archive.",
    )
    parser.add_argument("--source", default=ECMWF_IFS_SOURCE_ID, choices=sorted(ECMWF_DATASETS))
    parser.add_argument("--archive-dir", default=None, help="Override local NL archive directory.")
    parser.add_argument("--fields", default=",".join(ECMWF_DEFAULT_FIELDS))
    parser.add_argument("--run-utc", action="append", default=None, help="Explicit run UTC (repeatable).")
    parser.add_argument("--start-utc", default=None)
    parser.add_argument("--end-utc", default=None)
    parser.add_argument("--cycle-hours", default=None, help="Comma-separated run hours.")
    parser.add_argument("--leads", default=None, help="Comma-separated lead hours (default: all).")
    parser.add_argument("--max-runs", type=int, default=None)
    parser.add_argument("--max-bytes", type=int, default=None)
    parser.add_argument("--workers", type=int, default=DEFAULT_MAX_WORKERS)
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args(argv)

    def _ints(raw: str | None) -> tuple[int, ...] | None:
        return None if raw is None else tuple(int(t) for t in raw.split(",") if t.strip())

    with NLArchive(resolve_archive_dir(args.archive_dir)) as archive:
        summary = sync_once(
            archive,
            source_id=args.source,
            run_utcs=args.run_utc,
            start_utc=args.start_utc,
            end_utc=args.end_utc,
            cycle_hours=_ints(args.cycle_hours),
            lead_hours=_ints(args.leads),
            fields=tuple(t.strip() for t in args.fields.split(",") if t.strip()),
            max_runs=args.max_runs,
            max_bytes=args.max_bytes,
            resume=not args.no_resume,
            max_workers=args.workers,
        )
    print(json.dumps(summary, indent=2))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
