"""100% offline unit tests for avalon.nl_wn3_ingest (M7.4.1 / #907).

Uses synthetic Zarr v3 sharded stores (real Zstd axes, CRC32C suffix indexes,
and Blosc-compressed ``(1, 64, 3, 45, 45)`` float32 inner chunks) with a
``sys.addaudithook`` zero-network guard. Zero live GCS calls; $0.00 spend.
"""

from __future__ import annotations

from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import google_crc32c
import httpx
from numcodecs import Blosc, Zstd
import numpy as np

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

from avalon.nl_archive import NLArchive
from avalon.nl_wn3_ingest import (
    ARCHIVE_GRID_ID,
    BudgetEnforcer,
    BudgetExceededError,
    DEFAULT_CLOUD_FIELDS,
    DEFAULT_WN3_BUCKET,
    FULL_BBOX_CHUNKS,
    GCSRangeTransport,
    INNER_LAT_SIZE,
    INNER_LON_SIZE,
    INNER_PER_OUTER_LAT,
    INNER_PER_OUTER_LON,
    INNER_PER_OUTER_TIME,
    LAND_TIGHT_CHUNKS,
    LAT_MAX_IDX,
    LAT_MIN_IDX,
    LICENCE_HISTORICAL_CC_BY,
    LICENCE_LIVE_EXPERIMENTAL,
    LON_MAX_IDX,
    LON_MIN_IDX,
    NL_GRID_HEIGHT,
    NL_GRID_LAT_AXIS,
    NL_GRID_LON_AXIS,
    NL_GRID_WIDTH,
    NLSitePoint,
    OUTER_SPATIAL_SHARD,
    ObjectMeta,
    ObjectResponse,
    RangeResponse,
    RunReadinessError,
    SHARD_INDEX_BYTES,
    SHARD_INDEX_SHAPE,
    SOURCE_ID,
    WN3IngestError,
    _read_and_check_run_controls,
    build_v4_scenarios_from_nl_wn3,
    chunk_for_lat_lon,
    classify_adr0003_tier,
    extract_nl_wn3_result,
    global_cell_for_lat_lon,
    main as ingest_main,
    nl_grid_indices_for_lat_lon,
    plan_nl_wn3_reads,
    sync_once,
    validate_gcp_project,
)
from avalon.observing_plan import PLAN_SCHEMA_VERSION, build_observing_plan
from avalon.provider_cache_policy import FORBIDDEN_COORDINATE_KEYS, PROBABILITY_CLAIM_STATUS
from avalon.site_viewing_direction import evaluate_sites_viewing_direction
from avalon.v4_event_success import evaluate_event_success
from avalon.v4_live_adapter import build_live_v4_request
from avalon.v4_live_decision import evaluate_live_decision
from avalon.wn3_refresh import MEMBER_COUNT, MEMBER_LABELS, MEMBERS, PUBLIC_TOWN_CELLS


# Public Island of Newfoundland reference towns
PORT_AUX_BASQUES = (47.57, -59.14)
ST_JOHNS = (47.56, -52.71)
ST_ANTHONY = (51.37, -55.59)
CORNER_BROOK = (48.95, -57.95)
TERRA_NOVA = (48.55, -53.95)
# Exact 0.1° grid-center point inside Terra Nova region for unambiguous nearest-cell matching
TERRA_NOVA_CELL = (48.6, -53.9)


def _assert_no_forbidden_keys(obj: object, path: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k.lower() not in FORBIDDEN_COORDINATE_KEYS, f"Forbidden key leaked at {path}{k}"
            _assert_no_forbidden_keys(v, f"{path}{k}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_no_forbidden_keys(item, f"{path}[{idx}].")


def _encode_axis(name: str, values: np.ndarray) -> bytes:
    dtype_str, _, _ = WN3_AXES[name]
    raw = np.asarray(values, dtype=dtype_str).tobytes(order="C")
    return bytes(Zstd().encode(raw))


def _encode_inner_chunk(arr_64_3_45_45: np.ndarray) -> bytes:
    arr = np.asarray(arr_64_3_45_45, dtype="<f4")
    assert arr.shape == WN3_INNER_SHAPE[1:]
    raw = arr.tobytes(order="C")
    return bytes(Blosc(cname="zstd", clevel=5, shuffle=Blosc.SHUFFLE).encode(raw))


def _build_zarr_metadata(init_len: int, lead_len: int, fields: tuple[str, ...]) -> bytes:
    meta: dict[str, object] = {}
    axis_lengths = {
        "init_time": init_len,
        "lead_time": lead_len,
        "sample": 64,
        "lat": 1801,
        "lon": 3600,
        "is_processed": init_len,
        "max_lead_hours": init_len,
    }
    for name, (_, declared, units) in WN3_AXES.items():
        byte_codec = {"name": "bytes"} if name == "is_processed" else WN3_BYTE_CODEC
        dim = "init_time" if name in ("is_processed", "max_lead_hours") else name
        length = axis_lengths[name]
        meta[f"res_0p1/{name}"] = {
            "shape": [length],
            "data_type": declared,
            "dimension_names": [dim],
            "chunk_grid": {"configuration": {"chunk_shape": [length]}},
            "codecs": [byte_codec, {"name": "zstd"}],
            "attributes": {"units": units},
        }
    profile = {
        "chunk_shape": list(WN3_INNER_SHAPE),
        "index_location": "end",
        "codecs": [WN3_BYTE_CODEC, WN3_BLOSC_CODEC],
        "index_codecs": WN3_INDEX_CODECS,
    }
    for field in fields:
        meta[f"res_0p1/{field}"] = {
            "shape": [init_len, 64, lead_len, 1801, 3600],
            "data_type": "float32",
            "fill_value": "NaN",
            "dimension_names": ["init_time", "sample", "lead_time", "lat", "lon"],
            "chunk_grid": {"configuration": {"chunk_shape": list(WN3_OUTER_SHAPE)}},
            "codecs": [{"name": "sharding_indexed", "configuration": profile}],
            "attributes": {"units": "1" if field.endswith("cloud_cover") else "K"},
        }
    return json.dumps({"consolidated_metadata": {"metadata": meta}}).encode("utf-8")


def _build_sharded_object(
    chunks_by_coord: dict[tuple[int, int, int], bytes],
    *,
    corrupt_crc: bool = False,
) -> bytes:
    """Assemble a Zarr v3 sharded object (inner chunks + 9,220B CRC32C suffix index)."""
    body = bytearray()
    index = np.full((*SHARD_INDEX_SHAPE, 2), np.uint64(2 ** 64 - 1), dtype="<u8")
    for coord in sorted(chunks_by_coord.keys()):
        payload = chunks_by_coord[coord]
        offset = len(body)
        body.extend(payload)
        index[coord] = (np.uint64(offset), np.uint64(len(payload)))
    idx_raw = index.tobytes(order="C")
    crc = google_crc32c.value(idx_raw)
    if corrupt_crc:
        crc ^= 0xDEADBEEF
    suffix = idx_raw + int(crc).to_bytes(4, "little")
    assert len(suffix) == SHARD_INDEX_BYTES
    body.extend(suffix)
    return bytes(body)


class SyntheticShardTransport:
    """In-memory RangeTransport serving synthetic Zarr v3 shards (zero network)."""

    def __init__(
        self,
        *,
        run_utcs: list[str],
        is_processed_flags: list[int],
        max_lead_hours: list[float],
        fields: tuple[str, ...] = DEFAULT_CLOUD_FIELDS,
        lead_len: int = 360,
        chunk_data_fn=None,
        received_utc: str = "2026-12-23T22:00:00Z",
        generation: str = "1700000001",
        corrupt_crc: bool = False,
        omit_chunks: set[tuple[int, int]] | None = None,
        flip_generation_on_chunk: bool = False,
    ) -> None:
        self.received_utc = received_utc
        self.generation = generation
        self.flip_generation_on_chunk = flip_generation_on_chunk
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.call_log: list[tuple[str, str]] = []

        init_hours = [
            int((datetime.fromisoformat(r.replace("Z", "+00:00")) - WN3_EPOCH).total_seconds() // 3600)
            for r in run_utcs
        ]
        # Sentinels
        for r_utc in run_utcs:
            dt = datetime.fromisoformat(r_utc.replace("Z", "+00:00"))
            sent_path = dt.strftime("zarr/sentinels/%Y-%m-%dT%H/res_0p1/success")
            sent_payload = json.dumps({"name": sent_path, "generation": generation}).encode("utf-8")
            self.objects[sent_path] = (sent_payload, generation)

        # Consolidated zarr.json
        self.objects[f"{WN3_ZARR_PREFIX}zarr.json"] = (
            _build_zarr_metadata(len(run_utcs), lead_len, fields),
            generation,
        )

        # Axes
        axis_arrays = {
            "init_time": np.array(init_hours, dtype="<i8"),
            "lead_time": np.arange(1, lead_len + 1, dtype="<i8"),
            "sample": np.arange(64, dtype="<i4"),
            "lat": (np.arange(1801, dtype=np.float64) / 10.0 - 90.0).astype("<f4"),
            "lon": (np.arange(3600, dtype=np.float64) / 10.0).astype("<f4"),
            "is_processed": np.array(is_processed_flags, dtype="i1"),
            "max_lead_hours": np.array(max_lead_hours, dtype="<f4"),
        }
        for name, arr in axis_arrays.items():
            self.objects[f"{WN3_RES_PREFIX}{name}/c/0"] = (_encode_axis(name, arr), generation)

        self._chunk_data_fn = chunk_data_fn
        self._corrupt_crc = corrupt_crc
        self._omit_chunks = omit_chunks or set()
        self._fields = fields
        self._run_utcs = run_utcs
        self._lead_len = lead_len

    def register_shard(
        self,
        *,
        init_index: int,
        field: str,
        t_outer: int,
        inner_time_indices: tuple[int, ...] = (0,),
        spatial_chunks: tuple[tuple[int, int], ...] = FULL_BBOX_CHUNKS,
    ) -> str:
        y_outer, x_outer = OUTER_SPATIAL_SHARD
        chunks_by_coord: dict[tuple[int, int, int], bytes] = {}
        for t_inner in inner_time_indices:
            for y_chunk, x_chunk in spatial_chunks:
                if (y_chunk, x_chunk) in self._omit_chunks:
                    continue
                rel_y = y_chunk - y_outer * INNER_PER_OUTER_LAT
                rel_x = x_chunk - x_outer * INNER_PER_OUTER_LON
                if self._chunk_data_fn is not None:
                    arr = self._chunk_data_fn(init_index, field, t_outer, t_inner, y_chunk, x_chunk)
                else:
                    arr = np.full(WN3_INNER_SHAPE[1:], 0.25, dtype="<f4")
                chunks_by_coord[(t_inner, rel_y, rel_x)] = _encode_inner_chunk(arr)
        blob = _build_sharded_object(chunks_by_coord, corrupt_crc=self._corrupt_crc)
        obj_path = f"{WN3_RES_PREFIX}{field}/c/{init_index}/0/{t_outer}/{y_outer}/{x_outer}"
        self.objects[obj_path] = (blob, self.generation)
        return obj_path

    def count_chunk_reads(self) -> int:
        return sum(1 for kind, path in self.call_log if kind == "range" and "/c/" in path)

    def head_object(self, name: str) -> ObjectMeta:
        self.call_log.append(("head", name))
        data, gen = self.objects[name]
        return ObjectMeta(name=name, size=len(data), generation=gen)

    def read_object(self, name: str, *, expected_generation: str | None = None) -> ObjectResponse:
        self.call_log.append(("get", name))
        data, gen = self.objects[name]
        if expected_generation is not None and gen != expected_generation:
            raise ValueError("generation mismatch")
        return ObjectResponse(
            name=name,
            payload=data,
            size=len(data),
            generation=gen,
            received_utc=self.received_utc,
            release_utc=None,
        )

    def read_range(
        self,
        name: str,
        start: int,
        end: int,
        *,
        expected_generation: str | None = None,
    ) -> RangeResponse:
        self.call_log.append(("range", name))
        data, gen = self.objects[name]
        is_suffix = (end == len(data) - 1 and (end - start + 1) == SHARD_INDEX_BYTES)
        out_gen = ("9999999999" if (self.flip_generation_on_chunk and not is_suffix) else gen)
        chunk = data[start : end + 1]
        return RangeResponse(
            name=name,
            payload=chunk,
            start=start,
            end=end,
            object_size=len(data),
            generation=out_gen,
            content_range=f"bytes {start}-{end}/{len(data)}",
            received_utc=self.received_utc,
            release_utc=None,
        )


def _make_site_vd_input(site_id: str, start_utc: str, end_utc: str, run_utc: str, receipt_utc: str, expires_utc: str) -> dict:
    return {
        "site_id": site_id,
        "label": site_id,
        "access_status": "verified_open",
        "access_disposition": "eligible",
        "access_reasons": [],
        "track": [
            {"utc": start_utc, "azimuth_deg": 180.0, "altitude_deg": 40.0},
            {"utc": end_utc, "azimuth_deg": 180.0, "altitude_deg": 40.0},
        ],
        "terrain": {
            "site_id": site_id,
            "source": "mrdem-sim",
            "edition": "sim-1",
            "product": "dem-horizon",
            "evidence_kind": "simulation",
            "release_utc": run_utc,
            "received_utc": receipt_utc,
            "expires_utc": expires_utc,
            "vertical_datum": "CGVD2013",
            "sector_width_deg": 360.0,
            "resolution_m": 30.0,
            "complete": True,
            "sectors": [{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 2.0, "margin_deg": 0.5}],
        },
        "buildings": {
            "site_id": site_id,
            "source": "bld-sim",
            "edition": "sim-1",
            "evidence_kind": "simulation",
            "release_utc": run_utc,
            "received_utc": receipt_utc,
            "expires_utc": expires_utc,
            "vertical_datum": "CGVD2013",
            "covered": True,
            "obstacles": [],
        },
        "lighting": {
            "site_id": site_id,
            "source": "light-sim",
            "edition": "sim-1",
            "product": "daily",
            "units": "nW cm^-2 sr^-1",
            "date": "2026-12-23",
            "evidence_kind": "simulation",
            "release_utc": run_utc,
            "received_utc": receipt_utc,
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
    }


class TestNLWN3Ingest(unittest.TestCase):
    def setUp(self) -> None:
        self._blocked_net: list[tuple[str, object]] = []
        self._audit_active = True

        def _no_network(event: str, args: tuple[object, ...]) -> None:
            if not self._audit_active:
                return
            if event in ("socket.getaddrinfo", "socket.connect", "socket.sendto"):
                self._blocked_net.append((event, args))
                raise RuntimeError(f"Outbound network forbidden during offline test: {event}")

        sys.addaudithook(_no_network)
        self.tmp = tempfile.TemporaryDirectory()
        self.archive_dir = Path(self.tmp.name) / "nl-archive"

    def tearDown(self) -> None:
        self._audit_active = False
        self.assertEqual(self._blocked_net, [], f"Network attempts detected: {self._blocked_net}")
        self.tmp.cleanup()

    def test_spatial_chunk_mapping_ascending_lat_and_nl_landmarks(self) -> None:
        # Ascending lat axis: -90.0..+90.0 step +0.1°
        self.assertEqual((NL_GRID_HEIGHT, NL_GRID_WIDTH), (53, 71))
        self.assertAlmostEqual(float(NL_GRID_LAT_AXIS[0]), 46.5)
        self.assertAlmostEqual(float(NL_GRID_LAT_AXIS[-1]), 51.7)
        self.assertAlmostEqual(float(NL_GRID_LON_AXIS[0]), 300.5)
        self.assertAlmostEqual(float(NL_GRID_LON_AXIS[-1]), 307.5)
        self.assertTrue(np.all(np.diff(NL_GRID_LAT_AXIS) > 0))
        self.assertTrue(np.all(np.diff(NL_GRID_LON_AXIS) > 0))

        # Exact 6-chunk full bbox / 5-chunk land-tight sets, all inside outer shard (3, 8)
        self.assertEqual(len(FULL_BBOX_CHUNKS), 6)
        self.assertEqual(len(LAND_TIGHT_CHUNKS), 5)
        self.assertNotIn((31, 66), LAND_TIGHT_CHUNKS)
        self.assertEqual(OUTER_SPATIAL_SHARD, (3, 8))

        # Verify global cell parity with wn3_refresh.PUBLIC_TOWN_CELLS["st-johns"]
        _, _, stj_cell_id = global_cell_for_lat_lon(*ST_JOHNS)
        self.assertEqual(stj_cell_id, PUBLIC_TOWN_CELLS["st-johns"])

        landmarks = {
            "port-aux-basques": (PORT_AUX_BASQUES, (30, 66)),
            "corner-brook": (CORNER_BROOK, (30, 67)),
            "terra-nova": (TERRA_NOVA, (30, 68)),
            "st-johns": (ST_JOHNS, (30, 68)),
            "st-anthony": (ST_ANTHONY, (31, 67)),
        }
        for name, ((lat, lon), expected_chunk) in landmarks.items():
            inner_yx, outer_yx = chunk_for_lat_lon(lat, lon)
            self.assertEqual(inner_yx, expected_chunk, f"Wrong inner chunk for {name}")
            self.assertEqual(outer_yx, OUTER_SPATIAL_SHARD, f"Wrong outer shard for {name}")
            self.assertIn(inner_yx, FULL_BBOX_CHUNKS)
            self.assertIn(inner_yx, LAND_TIGHT_CHUNKS)
            row, col = nl_grid_indices_for_lat_lon(lat, lon)
            self.assertTrue(0 <= row < NL_GRID_HEIGHT, f"{name} row {row} out of bounds")
            self.assertTrue(0 <= col < NL_GRID_WIDTH, f"{name} col {col} out of bounds")

    def test_planner_matches_m712_audit_and_dry_run_zero_network(self) -> None:
        now_utc = "2026-12-24T00:00:00Z"
        plan_8_6 = plan_nl_wn3_reads(now_utc=now_utc, days_back=14, fields="all8", chunk_mode="6-chunk")
        self.assertEqual(plan_8_6["run_count"], 15)
        self.assertEqual(plan_8_6["outer_time_blocks"], 29)
        self.assertEqual(plan_8_6["inner_time_blocks"], 232)
        self.assertEqual(plan_8_6["estimated_total_requests"], 11780)
        self.assertEqual(plan_8_6["estimated_total_gib"], "10.1791")
        self.assertEqual(round(Decimal(plan_8_6["estimated_total_usd"]), 2), Decimal("1.23"))
        self.assertTrue(plan_8_6["within_budget"])

        plan_4_6 = plan_nl_wn3_reads(now_utc=now_utc, days_back=14, fields="cloud4", chunk_mode="6-chunk")
        self.assertEqual(plan_4_6["estimated_total_requests"], 5980)
        self.assertEqual(round(Decimal(plan_4_6["estimated_total_usd"]), 2), Decimal("0.61"))
        self.assertTrue(plan_4_6["within_budget"])

        plan_8_5 = plan_nl_wn3_reads(now_utc=now_utc, days_back=14, fields="all8", chunk_mode="5-chunk")
        self.assertEqual(plan_8_5["estimated_total_requests"], 9924)
        self.assertTrue(plan_8_5["within_budget"])

        # CLI --dry-run prints plan at $0 with zero network and zero filesystem creation
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = ingest_main([
                "--dry-run",
                "--now-utc", now_utc,
                "--days-back", "14",
                "--max-cost-usd", "10.0",
                "--json",
            ])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["dry_run_cost_usd"], "0.000000")
        self.assertEqual(parsed["estimated_total_requests"], 5980)
        self.assertFalse(self.archive_dir.exists())

        # Over-budget --dry-run returns exit code 2
        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = ingest_main([
                "--dry-run",
                "--now-utc", now_utc,
                "--max-cost-usd", "0.10",
                "--json",
            ])
        self.assertEqual(rc2, 2)
        self.assertFalse(json.loads(buf2.getvalue())["within_budget"])

        # Without --dry-run and without transport, sync_once fails closed cleanly
        with NLArchive(self.archive_dir) as arc:
            blocked = sync_once(arc, transport=None, now_utc=now_utc, days_back=0)
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["reason"], "transport_required")

    def test_synthetic_shard_ingest_exact_member_preservation_and_adr0003_tiers(self) -> None:
        run_utc = "2026-12-23T18:00:00Z"
        # Set now_utc = 2026-12-23T20:30:00Z so:
        #   lead 1 (19:00Z) < now - 1h (19:30Z) -> historical_archive / CC BY 4.0 / expires=None
        #   lead 2 (20:00Z) >= now - 1h (19:30Z) -> live / experimental / expires set
        #   lead 3 (21:00Z) >= now - 1h (19:30Z) -> live / experimental / expires set
        now_utc = "2026-12-23T20:30:00Z"
        received_utc = "2026-12-23T20:15:00Z"

        # Encode unique reproducible values per (member, lead, global_y, global_x)
        def _chunk_val(init_idx: int, field: str, t_outer: int, t_inner: int, y_chunk: int, x_chunk: int) -> np.ndarray:
            arr = np.empty(WN3_INNER_SHAPE[1:], dtype="<f4")
            y0 = y_chunk * INNER_LAT_SIZE
            x0 = x_chunk * INNER_LON_SIZE
            for m in range(64):
                for k in range(3):
                    for dy in range(INNER_LAT_SIZE):
                        for dx in range(INNER_LON_SIZE):
                            val = ((m * 37 + (k + 1) * 13 + (y0 + dy) * 3 + (x0 + dx) * 7) % 97) / 100.0
                            arr[m, k, dy, dx] = np.float32(val)
            # Inject an honest NaN mask on member 63 at St. John's lead 2
            stj_y, stj_x, _ = global_cell_for_lat_lon(*ST_JOHNS)
            if y0 <= stj_y < y0 + INNER_LAT_SIZE and x0 <= stj_x < x0 + INNER_LON_SIZE:
                arr[63, 1, stj_y - y0, stj_x - x0] = np.nan
            return arr

        transport = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
            chunk_data_fn=_chunk_val,
            received_utc=received_utc,
        )
        transport.register_shard(init_index=0, field="total_cloud_cover", t_outer=0, inner_time_indices=(0,))

        with NLArchive(self.archive_dir) as arc:
            res = sync_once(
                arc,
                transport=transport,
                now_utc=now_utc,
                run_specs=[(run_utc, 3)],
                fields=("total_cloud_cover",),
                chunk_mode="6-chunk",
                max_cost_usd="5.00",
                evidence_kind="retained",
            )
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["slices_written"], 3)
            self.assertEqual(res["slices_deduplicated"], 0)

            # Verify ADR 0003 1-hour boundary on lead 1 vs lead 2
            s1 = arc.get_departure_18z(SOURCE_ID, "total_cloud_cover", "2026-12-23T19:00:00Z", now_utc=now_utc)
            s2 = arc.get_latest_valid(SOURCE_ID, "total_cloud_cover", "2026-12-23T20:00:00Z", now_utc=now_utc)
            self.assertIsNotNone(s1)
            self.assertIsNotNone(s2)
            assert s1 is not None and s2 is not None
            self.assertEqual(s1.tier, "historical_archive")
            self.assertEqual(s1.licence, LICENCE_HISTORICAL_CC_BY)
            self.assertIsNone(s1.expires_utc)
            self.assertEqual(s2.tier, "live")
            self.assertEqual(s2.licence, LICENCE_LIVE_EXPERIMENTAL)
            self.assertIsNotNone(s2.expires_utc)
            self.assertEqual(s1.shape, (64, 53, 71))
            self.assertEqual(s1.member_ids, tuple(range(64)))

            # Verify exact member values at Port aux Basques, St. John's, and St. Anthony
            for site_id, (lat, lon) in (
                ("port-aux-basques", PORT_AUX_BASQUES),
                ("st-johns", ST_JOHNS),
                ("st-anthony", ST_ANTHONY),
            ):
                ps = arc.extract_point_series(
                    SOURCE_ID,
                    "total_cloud_cover",
                    lat,
                    lon,
                    "2026-12-23T19:00:00Z",
                    "2026-12-23T21:00:00Z",
                    decision_cutoff_utc=now_utc,
                    mode="historical_replay",
                    now_utc=now_utc,
                )
                _assert_no_forbidden_keys(ps)
                self.assertEqual(ps["count"], 3)
                gy, gx, _ = global_cell_for_lat_lon(lat, lon)
                for k, entry in enumerate(ps["series"]):
                    for m in range(64):
                        if site_id == "st-johns" and k == 1 and m == 63:
                            self.assertIsNone(entry["values"][m])
                        else:
                            expected = float(np.float32(((m * 37 + (k + 1) * 13 + gy * 3 + gx * 7) % 97) / 100.0))
                            self.assertAlmostEqual(entry["values"][m], expected, places=6)

            # Resumability: second run skips already completed block with zero new chunk reads
            reads_before = transport.count_chunk_reads()
            res2 = sync_once(
                arc,
                transport=transport,
                now_utc=now_utc,
                run_specs=[(run_utc, 3)],
                fields=("total_cloud_cover",),
                chunk_mode="6-chunk",
                max_cost_usd="5.00",
                evidence_kind="retained",
            )
            self.assertEqual(res2["status"], "ok")
            self.assertEqual(res2["slices_written"], 0)
            self.assertEqual(res2["runs_skipped"], [{"run_utc": run_utc, "reason": "already_completed"}])
            self.assertEqual(transport.count_chunk_reads(), reads_before)

    def test_five_chunk_mode_leaves_ocean_chunk_nan_not_zero(self) -> None:
        run_utc = "2026-12-23T18:00:00Z"
        now_utc = "2026-12-23T21:00:00Z"
        transport = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
            received_utc=now_utc,
        )
        transport.register_shard(
            init_index=0,
            field="total_cloud_cover",
            t_outer=0,
            inner_time_indices=(0,),
            spatial_chunks=LAND_TIGHT_CHUNKS,
        )
        with NLArchive(self.archive_dir) as arc:
            res = sync_once(
                arc,
                transport=transport,
                now_utc=now_utc,
                run_specs=[(run_utc, 3)],
                fields=("total_cloud_cover",),
                chunk_mode="5-chunk",
                evidence_kind="retained",
            )
            self.assertEqual(res["status"], "ok")
            rec = arc.get_latest_valid(SOURCE_ID, "total_cloud_cover", "2026-12-23T19:00:00Z", now_utc=now_utc)
            assert rec is not None and rec.array is not None
            # Chunk (31, 66) covers lat >= 49.5 (row >= 30) and lon <= -58.6 (col <= 9)
            ocean_corner = rec.array[:, 30:, :10]
            self.assertTrue(np.all(np.isnan(ocean_corner)), "Omitted (31,66) cells must be NaN, never 0.0")
            # Port aux Basques (row=11, col=4) and St. John's (row=11, col=68) are populated
            pab_r, pab_c = nl_grid_indices_for_lat_lon(*PORT_AUX_BASQUES)
            stj_r, stj_c = nl_grid_indices_for_lat_lon(*ST_JOHNS)
            self.assertTrue(np.allclose(rec.array[:, pab_r, pab_c], 0.25))
            self.assertTrue(np.allclose(rec.array[:, stj_r, stj_c], 0.25))

    def test_unprocessed_run_skipped_and_missing_chunk_stays_nan(self) -> None:
        run_utc = "2026-12-23T18:00:00Z"
        transport = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[0],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
        )
        with NLArchive(self.archive_dir) as arc:
            res = sync_once(
                arc,
                transport=transport,
                now_utc="2026-12-23T21:00:00Z",
                run_specs=[(run_utc, 3)],
                fields=("total_cloud_cover",),
                evidence_kind="retained",
            )
            self.assertEqual(res["slices_written"], 0)
            self.assertEqual(res["runs_skipped"], [{"run_utc": run_utc, "reason": "run_not_processed"}])
            self.assertEqual(transport.count_chunk_reads(), 0)

        # Missing inner chunk (2^64-1 fill sentinel) stays NaN, never 0.0
        transport_miss = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
            omit_chunks={(30, 66)},
        )
        transport_miss.register_shard(init_index=0, field="total_cloud_cover", t_outer=0, inner_time_indices=(0,))
        with NLArchive(self.archive_dir) as arc:
            res_m = sync_once(
                arc,
                transport=transport_miss,
                now_utc="2026-12-23T21:00:00Z",
                run_specs=[(run_utc, 3)],
                fields=("total_cloud_cover",),
                chunk_mode="6-chunk",
                evidence_kind="retained",
            )
            self.assertEqual(res_m["status"], "ok")
            rec = arc.get_latest_valid(SOURCE_ID, "total_cloud_cover", "2026-12-23T19:00:00Z", now_utc="2026-12-23T21:00:00Z")
            assert rec is not None and rec.array is not None
            pab_r, pab_c = nl_grid_indices_for_lat_lon(*PORT_AUX_BASQUES)
            self.assertTrue(np.all(np.isnan(rec.array[:, pab_r, pab_c])))

    def test_budget_enforcer_halts_before_exceeding_cap(self) -> None:
        guard = BudgetEnforcer(max_requests=2, max_bytes=1000, max_cost_usd="0.01")
        guard.check(est_requests=1, est_bytes=400)
        guard.record(requests=1, actual_bytes=400)
        with self.assertRaises(BudgetExceededError):
            guard.check(est_requests=1, est_bytes=700)
        guard.record(requests=1, actual_bytes=400)
        with self.assertRaises(BudgetExceededError):
            guard.check(est_requests=1, est_bytes=10)

        # End-to-end halt before chunk read inside sync_once when max_bytes is tiny
        run_utc = "2026-12-23T18:00:00Z"
        transport = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
        )
        transport.register_shard(init_index=0, field="total_cloud_cover", t_outer=0, inner_time_indices=(0,))
        with NLArchive(self.archive_dir) as arc:
            res = sync_once(
                arc,
                transport=transport,
                now_utc="2026-12-23T21:00:00Z",
                run_specs=[(run_utc, 3)],
                fields=("total_cloud_cover",),
                max_bytes=50_000,  # allows controls + suffix? barely, halts before chunk!
                evidence_kind="retained",
            )
            self.assertEqual(res["status"], "partial")
            self.assertEqual(res["reason"], "max_bytes_exceeded")
            self.assertEqual(res["slices_written"], 0)
            self.assertLessEqual(res["budget"]["bytes_used"], 50_000)

        # Corrupt CRC32C index and generation flip rejected cleanly
        bad_crc = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
            corrupt_crc=True,
        )
        bad_crc.register_shard(init_index=0, field="total_cloud_cover", t_outer=0, inner_time_indices=(0,))
        with NLArchive(self.archive_dir) as arc:
            with self.assertRaises(ValueError):
                sync_once(
                    arc,
                    transport=bad_crc,
                    now_utc="2026-12-23T21:00:00Z",
                    run_specs=[(run_utc, 3)],
                    fields=("total_cloud_cover",),
                    evidence_kind="retained",
                )

        bad_gen = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
            flip_generation_on_chunk=True,
        )
        bad_gen.register_shard(init_index=0, field="total_cloud_cover", t_outer=0, inner_time_indices=(0,))
        with NLArchive(self.archive_dir) as arc:
            with self.assertRaises(ValueError):
                sync_once(
                    arc,
                    transport=bad_gen,
                    now_utc="2026-12-23T21:00:00Z",
                    run_specs=[(run_utc, 3)],
                    fields=("total_cloud_cover",),
                    evidence_kind="retained",
                )

    def test_end_to_end_island_wn3_to_v4_event_success_and_live_decision(self) -> None:
        run_utc = "2026-12-23T18:00:00Z"
        t1_utc = "2026-12-24T01:00:00Z"  # Lead 7 (21:30 NST)
        t2_utc = "2026-12-24T02:00:00Z"  # Lead 8 (22:30 NST)
        receipt_utc = "2026-12-23T22:00:00Z"
        cutoff_utc = "2026-12-23T22:30:00Z"
        expires_utc = "2027-01-07T22:00:00Z"

        # Construct clear skies over Terra Nova and cloudy skies over St. John's (consistent union!)
        stj_y, stj_x, _ = global_cell_for_lat_lon(*ST_JOHNS)
        tn_y, tn_x, _ = global_cell_for_lat_lon(*TERRA_NOVA_CELL)

        def _cloud_fn(init_idx: int, field: str, t_outer: int, t_inner: int, y_chunk: int, x_chunk: int) -> np.ndarray:
            arr = np.full(WN3_INNER_SHAPE[1:], 0.05 if field != "total_cloud_cover" else 0.10, dtype="<f4")
            y0 = y_chunk * INNER_LAT_SIZE
            x0 = x_chunk * INNER_LON_SIZE
            if y0 <= stj_y < y0 + INNER_LAT_SIZE and x0 <= stj_x < x0 + INNER_LON_SIZE:
                # Overcast St. John's (clear fraction 0.02 <= overcast_max_fraction 0.05)
                val = 0.98 if field == "total_cloud_cover" else (0.80 if field == "low_cloud_cover" else 0.20)
                arr[:, :, stj_y - y0, stj_x - x0] = np.float32(val)
            if y0 <= tn_y < y0 + INNER_LAT_SIZE and x0 <= tn_x < x0 + INNER_LON_SIZE:
                # Clear Terra Nova
                val = 0.05 if field == "total_cloud_cover" else (0.03 if field == "low_cloud_cover" else 0.01)
                arr[:, :, tn_y - y0, tn_x - x0] = np.float32(val)
            return arr

        transport = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=DEFAULT_CLOUD_FIELDS,
            lead_len=24,
            chunk_data_fn=_cloud_fn,
            received_utc=receipt_utc,
        )
        # Register inner blocks 0, 1, 2 for clean ingest of leads 1..9
        for field in DEFAULT_CLOUD_FIELDS:
            transport.register_shard(init_index=0, field=field, t_outer=0, inner_time_indices=(0, 1, 2))

        with NLArchive(self.archive_dir) as arc:
            sync_res = sync_once(
                arc,
                transport=transport,
                now_utc=cutoff_utc,
                run_specs=[(run_utc, 9)],
                fields=DEFAULT_CLOUD_FIELDS,
                chunk_mode="6-chunk",
                evidence_kind="retained",
            )
            self.assertEqual(sync_res["status"], "ok")
            self.assertEqual(sync_res["slices_written"], 4 * 9)

            raw_plan = {
                "schema_version": PLAN_SCHEMA_VERSION,
                "plan_id": "nl-wn3-stj-vs-terra-nova",
                "plan_kind": "live",
                "replay_ref": None,
                "event": {
                    "event_id": "evt-nl-907",
                    "event_class": "planet",
                    "target_id": "jupiter",
                    "evidence_kind": "retained",
                    "provider": {
                        "source_id": "horizons",
                        "edition": "fixture-1",
                        "release_utc": run_utc,
                        "receipt_utc": receipt_utc,
                        "expires_utc": expires_utc,
                        "content_sha256": "b" * 64,
                    },
                },
                "observer": {
                    "origin_ref": {
                        "kind": "public-site",
                        "id": "st-johns",
                        "label": "St. John's",
                        "private_coordinates_redacted": True,
                    },
                    "candidate_site_ids": ["st-johns", "terra-nova"],
                    "map_pin_ref": None,
                    "display_timezone": "America/St_Johns",
                },
                "observing_mode": {
                    "method": "visual",
                    "timing_mode": "continuous",
                    "minimum_continuous_seconds": 600,
                    "scheduled_exposure_seconds": None,
                    "band": "visible",
                    "path_models": ["stationary"],
                },
                "interval": {
                    "start_utc": t1_utc,
                    "end_utc": t2_utc,
                    "display_timezone": "America/St_Johns",
                },
                "decision_cutoff": {"cutoff_utc": cutoff_utc},
                "constraints": {
                    "setup_minutes": 10,
                    "pack_up_minutes": 10,
                    "cooldown_minutes": 0,
                    "max_outbound_drive_seconds": 10800,
                    "preferred_round_trip_drive_hours": 5,
                    "return_deadline_utc": "2026-12-25T06:00:00Z",
                    "darkness_preference": "astronomical",
                    "min_horizon_clearance_deg": 0,
                    "switch_hurdle": 0.10,
                    "prices": {"drive": 0.05, "excess": 0, "wait": 0, "regret": 0},
                    "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
                },
                "evidence_state": {
                    "silent_fallback_permitted": False,
                    "probability_claim_status": PROBABILITY_CLAIM_STATUS,
                },
            }
            live_request = build_live_v4_request(build_observing_plan(raw_plan, now_utc=cutoff_utc), now_utc=cutoff_utc)
            viewing_dir = evaluate_sites_viewing_direction({
                "decision_cutoff_utc": cutoff_utc,
                "as_of_utc": cutoff_utc,
                "event_id": "evt-nl-907",
                "target": "jupiter",
                "event_interval": {"start_utc": t1_utc, "end_utc": t2_utc},
                "evidence_kind": "simulation",
                "min_clearance_deg": 0.0,
                "sites": [
                    _make_site_vd_input("st-johns", t1_utc, t2_utc, run_utc, receipt_utc, expires_utc),
                    _make_site_vd_input("terra-nova", t1_utc, t2_utc, run_utc, receipt_utc, expires_utc),
                ],
            })

            # Feed NLArchive WN3 -> V4 live scenarios (envelope reconciliation)
            scenarios = build_v4_scenarios_from_nl_wn3(
                arc,
                live_request,
                [
                    NLSitePoint("st-johns", *ST_JOHNS),
                    NLSitePoint("terra-nova", *TERRA_NOVA_CELL),
                ],
                t1_utc,
                t2_utc,
                cutoff_utc,
                viewing_direction=viewing_dir,
                cloud_reconciliation="envelope",
                now_utc=cutoff_utc,
            )
            _assert_no_forbidden_keys(scenarios)
            self.assertEqual(scenarios["cloud_reconciliation_policy"], "envelope")
            self.assertEqual(scenarios["coverage"]["member_count"], 64)
            self.assertEqual(scenarios["coverage"]["paired_complete_members"], 64)
            self.assertEqual(scenarios["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
            self.assertFalse(scenarios["silent_fallback_permitted"])

            # Feed V4 scenarios -> V4 event success -> V4 live decision
            ev_success = evaluate_event_success(
                scenarios=scenarios,
                event_visibility={
                    "event_class": "planets",
                    "event_id": "evt-nl-907",
                    "evidence_kind": "simulation",
                    "sites": {
                        "st-johns": {"intervals": [{"start_utc": t1_utc, "end_utc": t2_utc}]},
                        "terra-nova": {"intervals": [{"start_utc": t1_utc, "end_utc": t2_utc}]},
                    },
                },
                session={
                    "window_start_utc": t1_utc,
                    "window_end_utc": t2_utc,
                    "recording_duration_seconds": 300,
                },
                modes=("continuous_recording",),
                decision_cutoff_utc=cutoff_utc,
                as_of_utc=cutoff_utc,
                plan_mode="simulation",
            )
            decision = evaluate_live_decision(
                decision_cutoff_utc=cutoff_utc,
                common_window={"start_utc": t1_utc, "end_utc": t2_utc},
                event_success=ev_success,
                mode="continuous_recording",
                path_models=["stationary"],
                evidence_kind="simulation",
                plan_mode="simulation",
                switch_hurdle="0.10",
                prices={"preferred_drive_hours": "5", "drive": "0.05", "excess": "0", "wait": "0", "regret": "0"},
                options=[
                    {
                        "policy_id": "home",
                        "site_id": "st-johns",
                        "kind": "stay",
                        "access_status": "verified_open",
                        "evidence_kind": "simulation",
                    },
                    {
                        "policy_id": "drive",
                        "site_id": "terra-nova",
                        "kind": "drive",
                        "outbound_seconds": 8400,
                        "return_seconds": 8400,
                        "max_outbound_drive_seconds": 10800,
                        "return_deadline_utc": "2026-12-25T06:00:00Z",
                        "access_status": "verified_open",
                        "evidence_kind": "simulation",
                    },
                ],
            )
            _assert_no_forbidden_keys(decision)
            self.assertEqual(decision["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
            self.assertIn(decision["action"], ("drive", "stay", "abstain"))
            # Terra Nova has dramatically clearer skies than St. John's in our synthetic fixture
            self.assertEqual(decision["winner_site_id"], "terra-nova")

    def test_gcs_range_transport_url_headers_generation_and_range(self) -> None:
        seen_requests: list[httpx.Request] = []
        token_calls = 0
        secret_tok = "ya29.super-secret-mock-token-value-12345"
        obj_name = "zarr/predictions.zarr/res_0p1/total_cloud_cover/c/10/0/0/3/8"
        raw_bytes = b"0123456789abcdef"

        def _token_fn() -> str:
            nonlocal token_calls
            token_calls += 1
            return secret_tok

        def _handler(req: httpx.Request) -> httpx.Response:
            seen_requests.append(req)
            self.assertEqual(req.url.scheme, "https")
            self.assertEqual(req.url.host, "storage.googleapis.com")
            self.assertEqual(req.headers.get("authorization"), f"Bearer {secret_tok}")
            self.assertEqual(req.headers.get("x-goog-user-project"), "my-billing-proj-01")
            self.assertEqual(req.url.params.get("userProject"), "my-billing-proj-01")
            self.assertIn(
                f"/storage/v1/b/{DEFAULT_WN3_BUCKET}/o/zarr%2Fpredictions.zarr%2Fres_0p1%2Ftotal_cloud_cover%2Fc%2F10%2F0%2F0%2F3%2F8",
                str(req.url.raw_path, "ascii"),
            )
            if req.url.params.get("fields") == "name,size,generation":
                return httpx.Response(
                    200,
                    json={"name": obj_name, "size": str(len(raw_bytes)), "generation": "1735000000123456"},
                )
            range_hdr = req.headers.get("range")
            if range_hdr:
                self.assertEqual(req.url.params.get("alt"), "media")
                self.assertEqual(req.url.params.get("ifGenerationMatch"), "1735000000123456")
                self.assertEqual(range_hdr, "bytes=4-9")
                return httpx.Response(
                    206,
                    content=raw_bytes[4:10],
                    headers={
                        "x-goog-generation": "1735000000123456",
                        "content-range": f"bytes 4-9/{len(raw_bytes)}",
                        "last-modified": "Thu, 24 Dec 2026 00:15:00 GMT",
                    },
                )
            return httpx.Response(
                200,
                content=raw_bytes,
                headers={
                    "x-goog-generation": "1735000000123456",
                    "last-modified": "Thu, 24 Dec 2026 00:15:00 GMT",
                },
            )

        with httpx.Client(transport=httpx.MockTransport(_handler)) as http_client:
            with GCSRangeTransport(
                "my-billing-proj-01",
                token_provider=_token_fn,
                client=http_client,
                now_fn=lambda: datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc),
            ) as tx:
                self.assertNotIn(secret_tok, repr(tx))
                meta = tx.head_object(obj_name)
                self.assertEqual(meta, ObjectMeta(name=obj_name, size=16, generation="1735000000123456"))

                full = tx.read_object(obj_name)
                self.assertEqual(full.payload, raw_bytes)
                self.assertEqual(full.generation, "1735000000123456")
                self.assertEqual(full.received_utc, "2026-12-24T01:00:00Z")
                self.assertEqual(full.release_utc, "2026-12-24T00:15:00Z")

                part = tx.read_range(obj_name, 4, 9, expected_generation=meta.generation)
                self.assertEqual(part.payload, b"456789")
                self.assertEqual(part.start, 4)
                self.assertEqual(part.end, 9)
                self.assertEqual(part.object_size, 16)
                self.assertEqual(part.content_range, "bytes 4-9/16")
                self.assertEqual(part.generation, "1735000000123456")
                self.assertEqual(token_calls, 1)  # Cached across all 3 requests!

            with self.assertRaises(WN3IngestError) as ctx_closed:
                tx.head_object(obj_name)
            self.assertEqual(ctx_closed.exception.code, "transport_closed")
        self.assertEqual(len(seen_requests), 3)

    def test_gcs_range_transport_401_refresh_and_transient_retries(self) -> None:
        tokens = iter(["ya29.expired-token-aaa", "ya29.fresh-token-bbb"])
        auth_seen: list[str] = []
        sleeps: list[float] = []
        step = [0]

        def _handler(req: httpx.Request) -> httpx.Response:
            auth_seen.append(req.headers.get("authorization", ""))
            step[0] += 1
            if step[0] == 1:
                return httpx.Response(401, json={"error": {"message": "Invalid Credentials ya29.expired-token-aaa"}})
            if step[0] == 2:
                return httpx.Response(429, headers={"retry-after": "0.5"})
            if step[0] == 3:
                return httpx.Response(503)
            return httpx.Response(
                200,
                content=b"ok",
                headers={"x-goog-generation": "42"},
            )

        with httpx.Client(transport=httpx.MockTransport(_handler)) as http_client:
            tx = GCSRangeTransport(
                "retry-proj-123",
                token_provider=lambda: next(tokens),
                client=http_client,
                max_retries=3,
                backoff_base_s=0.1,
                backoff_max_s=1.0,
                sleep_fn=sleeps.append,
            )
            resp = tx.read_object("zarr/sentinels/ok")
            self.assertEqual(resp.payload, b"ok")
            self.assertEqual(auth_seen[0], "Bearer ya29.expired-token-aaa")
            self.assertEqual(auth_seen[1:], ["Bearer ya29.fresh-token-bbb"] * 3)
            self.assertEqual(sleeps, [0.5, 0.2])

        # Persistent 401 after refresh fails closed without leaking token
        stuck_tok = "ya29.stuck-secret-token-999"
        with httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(401, json={"error": {"message": f"denied {stuck_tok}"}})
            )
        ) as http_client:
            tx_401 = GCSRangeTransport("retry-proj-123", token_provider=lambda: stuck_tok, client=http_client)
            with self.assertRaises(WN3IngestError) as ctx:
                tx_401.read_object("obj")
            self.assertEqual(ctx.exception.code, "gcs_auth_unauthorized")
            self.assertNotIn(stuck_tok, str(ctx.exception))

        # 412 precondition failed maps to generation_mismatch
        with httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(412))
        ) as http_client:
            tx_412 = GCSRangeTransport("retry-proj-123", token_provider=lambda: "ya29.ok", client=http_client)
            with self.assertRaises(WN3IngestError) as ctx:
                tx_412.read_range("obj", 0, 3, expected_generation="123")
            self.assertEqual(ctx.exception.code, "generation_mismatch")

    def test_gcs_range_transport_rejects_redirects_leaks_and_missing_auth(self) -> None:
        secret = "ya29.must-never-leak-token-xyz"

        # Cross-host redirect refused
        with httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(302, headers={"location": "https://evil.example/steal"})
            )
        ) as http_client:
            tx = GCSRangeTransport("safe-proj-001", token_provider=lambda: secret, client=http_client)
            with self.assertRaises(WN3IngestError) as ctx:
                tx.read_object("obj")
            self.assertEqual(ctx.exception.code, "gcs_redirect_rejected")
            self.assertNotIn(secret, str(ctx.exception))

        # Same-host redirect also refused so Bearer token is never forwarded unexpectedly
        with httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(307, headers={"location": "https://storage.googleapis.com/other"})
            )
        ) as http_client:
            tx = GCSRangeTransport("safe-proj-001", token_provider=lambda: secret, client=http_client)
            with self.assertRaises(WN3IngestError) as ctx:
                tx.read_object("obj")
            self.assertEqual(ctx.exception.code, "gcs_redirect_rejected")

        # HTTP 403 error echoing token is sanitized
        with httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(403, json={"error": {"message": f"Forbidden for Bearer {secret}"}})
            )
        ) as http_client:
            tx = GCSRangeTransport("safe-proj-001", token_provider=lambda: secret, client=http_client)
            with self.assertRaises(WN3IngestError) as ctx:
                tx.read_object("obj")
            self.assertEqual(ctx.exception.code, "gcs_http_error")
            self.assertNotIn(secret, str(ctx.exception))
            self.assertIn("<redacted>", str(ctx.exception))

        # Non-206 on range request rejected
        with httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, content=b"abcd", headers={"x-goog-generation": "1"})
            )
        ) as http_client:
            tx = GCSRangeTransport("safe-proj-001", token_provider=lambda: secret, client=http_client)
            with self.assertRaises(WN3IngestError) as ctx:
                tx.read_range("obj", 0, 1)
            self.assertEqual(ctx.exception.code, "range_mismatch")

        # Missing or invalid gcp_project fails closed
        for bad_proj in (None, "", "UPPER", "bad project!", "a"):
            with self.assertRaises(WN3IngestError) as ctx:
                validate_gcp_project(bad_proj)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.code, "gcp_project_required")

        # Missing env token & unavailable gcloud fails closed with gcs_auth_unavailable
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOOGLE_OAUTH_ACCESS_TOKEN", None)
            with patch("avalon.nl_wn3_ingest.subprocess.run", side_effect=FileNotFoundError("gcloud")):
                with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200))) as http_client:
                    tx = GCSRangeTransport("safe-proj-001", client=http_client)
                    with self.assertRaises(WN3IngestError) as ctx:
                        tx.head_object("obj")
                    self.assertEqual(ctx.exception.code, "gcs_auth_unavailable")

        # GOOGLE_OAUTH_ACCESS_TOKEN env var works via default provider
        with patch.dict(os.environ, {"GOOGLE_OAUTH_ACCESS_TOKEN": "ya29.env-tok-12345"}):
            captured: list[str] = []

            def _env_handler(req: httpx.Request) -> httpx.Response:
                captured.append(req.headers.get("authorization", ""))
                return httpx.Response(200, json={"name": "obj", "size": "5", "generation": "99"})

            with httpx.Client(transport=httpx.MockTransport(_env_handler)) as http_client:
                tx = GCSRangeTransport("safe-proj-001", client=http_client)
                meta = tx.head_object("obj")
                self.assertEqual(meta.size, 5)
                self.assertEqual(captured, ["Bearer ya29.env-tok-12345"])

    def test_gcs_range_transport_end_to_end_sync_once_and_cli_execute(self) -> None:
        run_utc = "2026-12-23T18:00:00Z"
        now_utc = "2026-12-23T21:00:00Z"
        syn = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
            received_utc=now_utc,
        )
        syn.register_shard(init_index=0, field="total_cloud_cover", t_outer=0, inner_time_indices=(0,))

        from urllib.parse import unquote

        def _gcs_mock(req: httpx.Request) -> httpx.Response:
            self.assertEqual(req.headers.get("x-goog-user-project"), "e2e-proj-001")
            self.assertEqual(req.url.params.get("userProject"), "e2e-proj-001")
            prefix = f"/storage/v1/b/{DEFAULT_WN3_BUCKET}/o/"
            obj_name = unquote(req.url.path[len(prefix):])
            if obj_name not in syn.objects:
                return httpx.Response(404)
            data, gen = syn.objects[obj_name]
            if req.url.params.get("fields") == "name,size,generation":
                return httpx.Response(200, json={"name": obj_name, "size": str(len(data)), "generation": gen})
            range_hdr = req.headers.get("range")
            if range_hdr:
                assert range_hdr.startswith("bytes=")
                s_str, e_str = range_hdr[len("bytes="):].split("-")
                s, e = int(s_str), int(e_str)
                return httpx.Response(
                    206,
                    content=data[s : e + 1],
                    headers={"x-goog-generation": gen, "content-range": f"bytes {s}-{e}/{len(data)}"},
                )
            return httpx.Response(200, content=data, headers={"x-goog-generation": gen})

        with httpx.Client(transport=httpx.MockTransport(_gcs_mock)) as http_client:
            with GCSRangeTransport(
                "e2e-proj-001",
                token_provider=lambda: "ya29.e2e-mock-token",
                client=http_client,
                now_fn=lambda: datetime(2026, 12, 23, 21, 0, tzinfo=timezone.utc),
            ) as tx:
                with NLArchive(self.archive_dir) as arc:
                    res = sync_once(
                        arc,
                        transport=tx,
                        now_utc=now_utc,
                        run_specs=[(run_utc, 3)],
                        fields=("total_cloud_cover",),
                        chunk_mode="6-chunk",
                        max_cost_usd="5.00",
                        evidence_kind="retained",
                    )
                    self.assertEqual(res["status"], "ok")
                    self.assertEqual(res["slices_written"], 3)

        # Reports carry no archive path, catalog filename or private coordinate.
        _assert_no_forbidden_keys(res)
        serialized = json.dumps(res, default=str)
        for forbidden in (str(self.archive_dir), ".sqlite", "catalogs/", "/Users/", "/home/", "47.5615", "52.7126"):
            self.assertNotIn(forbidden, serialized)

        # CLI --execute without --gcp-project fails closed with exit code 2
        from contextlib import redirect_stderr

        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            rc = ingest_main(["--execute", "--now-utc", now_utc, "--json"])
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(err_buf.getvalue())["code"], "gcp_project_required")

        # CLI without --execute defaults safely to dry-run ($0)
        out_buf = io.StringIO()
        with redirect_stdout(out_buf):
            rc2 = ingest_main(["--now-utc", now_utc, "--json"])
        self.assertEqual(rc2, 0)
        self.assertEqual(json.loads(out_buf.getvalue())["dry_run_cost_usd"], "0.000000")

        # CLI --execute with --gcp-project constructs GCSRangeTransport and calls sync_once
        fake_res = {"status": "ok", "slices_written": 0, "message": "mocked"}
        with patch("avalon.nl_wn3_ingest.GCSRangeTransport") as mock_cls:
            mock_tx = mock_cls.return_value.__enter__.return_value
            with patch("avalon.nl_wn3_ingest.sync_once", return_value=fake_res) as mock_sync:
                buf3 = io.StringIO()
                with redirect_stdout(buf3):
                    rc3 = ingest_main([
                        "--execute",
                        "--gcp-project", "cli-proj-001",
                        "--archive-dir", str(self.archive_dir),
                        "--now-utc", now_utc,
                        "--max-cost-usd", "10.0",
                        "--json",
                    ])
                self.assertEqual(rc3, 0)
                mock_cls.assert_called_once_with(gcp_project="cli-proj-001", bucket=DEFAULT_WN3_BUCKET)
                self.assertIs(mock_sync.call_args.kwargs["transport"], mock_tx)

    def test_zero_byte_live_sentinel_and_malformed_sentinel_handling(self) -> None:
        from urllib.parse import unquote

        run_utc = "2026-12-23T18:00:00Z"
        now_utc = "2026-12-23T21:00:00Z"
        sentinel_path = "zarr/sentinels/2026-12-23T18/res_0p1/success"
        sentinel_gen = "1735000000999888"

        syn = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
            received_utc=now_utc,
            generation=sentinel_gen,
        )
        # Live GCS sentinel is a 0-byte empty object with generation in x-goog-generation.
        syn.objects[sentinel_path] = (b"", sentinel_gen)
        syn.register_shard(init_index=0, field="total_cloud_cover", t_outer=0, inner_time_indices=(0,))

        def _gcs_mock(req: httpx.Request) -> httpx.Response:
            prefix = f"/storage/v1/b/{DEFAULT_WN3_BUCKET}/o/"
            obj_name = unquote(req.url.path[len(prefix):])
            if obj_name not in syn.objects:
                return httpx.Response(404)
            data, gen = syn.objects[obj_name]
            if req.url.params.get("fields") == "name,size,generation":
                return httpx.Response(200, json={"name": obj_name, "size": str(len(data)), "generation": gen})
            range_hdr = req.headers.get("range")
            if range_hdr:
                s_str, e_str = range_hdr[len("bytes="):].split("-")
                s, e = int(s_str), int(e_str)
                return httpx.Response(
                    206,
                    content=data[s : e + 1],
                    headers={"x-goog-generation": gen, "content-range": f"bytes {s}-{e}/{len(data)}"},
                )
            return httpx.Response(200, content=data, headers={"x-goog-generation": gen})

        with httpx.Client(transport=httpx.MockTransport(_gcs_mock)) as http_client:
            with GCSRangeTransport(
                "sentinel-proj-01",
                token_provider=lambda: "ya29.sentinel-mock-token",
                client=http_client,
                now_fn=lambda: datetime(2026, 12, 23, 21, 0, tzinfo=timezone.utc),
            ) as tx:
                sent_meta = tx.head_object(sentinel_path)
                self.assertEqual(sent_meta, ObjectMeta(name=sentinel_path, size=0, generation=sentinel_gen))
                sent_obj = tx.read_object(sentinel_path)
                self.assertEqual(sent_obj.payload, b"")
                self.assertEqual(sent_obj.size, 0)
                self.assertEqual(sent_obj.generation, sentinel_gen)

                with NLArchive(self.archive_dir) as arc:
                    res = sync_once(
                        arc,
                        transport=tx,
                        now_utc=now_utc,
                        run_specs=[(run_utc, 3)],
                        fields=("total_cloud_cover",),
                        chunk_mode="6-chunk",
                        max_cost_usd="5.00",
                        evidence_kind="retained",
                    )
                    self.assertEqual(res["status"], "ok")
                    self.assertEqual(res["slices_written"], 3)
                    rec = arc.get_latest_valid(
                        SOURCE_ID,
                        "total_cloud_cover",
                        "2026-12-23T19:00:00Z",
                        now_utc=now_utc,
                    )
                    self.assertIsNotNone(rec)
                    assert rec is not None
                    self.assertEqual(rec.extra_meta["sentinel_generation"], sentinel_gen)

        # Malformed non-empty sentinel payloads raise RunReadinessError("invalid_sentinel")
        bad_payloads = (
            b"{not-valid-json",
            b"\xff\xfe",
            b"[]",
            b'"ok"',
            json.dumps({"name": "wrong/path", "generation": sentinel_gen}).encode("utf-8"),
            json.dumps({"name": sentinel_path, "generation": "not-decimal"}).encode("utf-8"),
            json.dumps({"name": sentinel_path, "generation": True}).encode("utf-8"),
        )
        for bad_payload in bad_payloads:
            with self.subTest(bad_payload=bad_payload):
                syn.objects[sentinel_path] = (bad_payload, sentinel_gen)
                budget = BudgetEnforcer(max_requests=100, max_bytes=1_000_000, max_cost_usd="1.00")
                with self.assertRaises(RunReadinessError) as ctx:
                    _read_and_check_run_controls(syn, budget, run_utc)
                self.assertEqual(ctx.exception.code, "invalid_sentinel")

        # sync_once records malformed sentinel as skipped instead of raising JSONDecodeError
        syn.objects[sentinel_path] = (b"{corrupt", sentinel_gen)
        with tempfile.TemporaryDirectory() as skip_dir:
            with NLArchive(Path(skip_dir) / "arc") as arc:
                res_bad = sync_once(
                    arc,
                    transport=syn,
                    now_utc=now_utc,
                    run_specs=[(run_utc, 3)],
                    fields=("total_cloud_cover",),
                    chunk_mode="6-chunk",
                    evidence_kind="retained",
                )
        self.assertEqual(res_bad["slices_written"], 0)
        self.assertEqual(res_bad["runs_skipped"], [{"run_utc": run_utc, "reason": "invalid_sentinel"}])

        # Empty sentinel with mismatched name or non-decimal generation also raises invalid_sentinel
        class _BadEmptySentinelTransport:
            def __init__(self, name: str, gen: str) -> None:
                self._name = name
                self._gen = gen

            def head_object(self, name: str) -> ObjectMeta:
                return ObjectMeta(name=name, size=0, generation=self._gen)

            def read_object(self, name: str, *, expected_generation: str | None = None) -> ObjectResponse:
                return ObjectResponse(
                    name=self._name,
                    payload=b"",
                    size=0,
                    generation=self._gen,
                    received_utc=now_utc,
                )

            def read_range(self, name: str, start: int, end: int, *, expected_generation: str | None = None) -> RangeResponse:
                raise AssertionError("Should not read ranges on invalid sentinel")

        for bad_name, bad_gen in (("wrong/sentinel", sentinel_gen), (sentinel_path, "abc"), (sentinel_path, "")):
            with self.subTest(bad_name=bad_name, bad_gen=bad_gen):
                budget = BudgetEnforcer(max_requests=100, max_bytes=1_000_000, max_cost_usd="1.00")
                with self.assertRaises(RunReadinessError) as ctx:
                    _read_and_check_run_controls(_BadEmptySentinelTransport(bad_name, bad_gen), budget, run_utc)
                self.assertEqual(ctx.exception.code, "invalid_sentinel")


    def test_parallel_chunks_match_serial_and_resume_skips_with_zero_gcs_reads(self) -> None:
        import threading

        run_utc = "2026-12-23T18:00:00Z"
        now_utc = "2026-12-23T22:30:00Z"

        def _chunk_fn(init_index: int, field: str, t_outer: int, t_inner: int, yc: int, xc: int) -> np.ndarray:
            base = ((yc - 30) * 3 + (xc - 66)) * 0.1
            return np.full(WN3_INNER_SHAPE[1:], base, dtype="<f4")

        def _make_transport() -> tuple[SyntheticShardTransport, dict[str, int]]:
            syn = SyntheticShardTransport(
                run_utcs=[run_utc],
                is_processed_flags=[1],
                max_lead_hours=[24.0],
                fields=("total_cloud_cover",),
                lead_len=24,
                chunk_data_fn=_chunk_fn,
                received_utc="2026-12-23T22:00:00Z",
            )
            syn.register_shard(init_index=0, field="total_cloud_cover", t_outer=0, inner_time_indices=(0,))
            lock = threading.Lock()
            counts = {"head": 0, "get": 0, "range": 0}
            orig_head = syn.head_object
            orig_get = syn.read_object
            orig_range = syn.read_range

            def _locked_head(name: str):
                with lock:
                    counts["head"] += 1
                    return orig_head(name)

            def _locked_get(name: str, *, expected_generation: str | None = None):
                with lock:
                    counts["get"] += 1
                    return orig_get(name, expected_generation=expected_generation)

            def _locked_range(name: str, start: int, end: int, *, expected_generation: str | None = None):
                with lock:
                    counts["range"] += 1
                    return orig_range(name, start, end, expected_generation=expected_generation)

            syn.head_object = _locked_head  # type: ignore[method-assign]
            syn.read_object = _locked_get  # type: ignore[method-assign]
            syn.read_range = _locked_range  # type: ignore[method-assign]
            return syn, counts

        with tempfile.TemporaryDirectory() as tmp:
            arc1_dir = Path(tmp) / "wn3-serial"
            arc4_dir = Path(tmp) / "wn3-par"
            syn1, c1 = _make_transport()
            syn4, c4 = _make_transport()
            with NLArchive(arc1_dir) as arc1, NLArchive(arc4_dir) as arc4:
                r1 = sync_once(
                    arc1,
                    transport=syn1,
                    now_utc=now_utc,
                    run_specs=[(run_utc, 3)],
                    fields=("total_cloud_cover",),
                    chunk_mode="6-chunk",
                    evidence_kind="retained",
                    max_workers=1,
                )
                r4 = sync_once(
                    arc4,
                    transport=syn4,
                    now_utc=now_utc,
                    run_specs=[(run_utc, 3)],
                    fields=("total_cloud_cover",),
                    chunk_mode="6-chunk",
                    evidence_kind="retained",
                    max_workers=4,
                )
                self.assertEqual(r1["status"], "ok")
                self.assertEqual(r4["status"], "ok")
                self.assertEqual(r1["slices_written"], 3)
                self.assertEqual(r4["slices_written"], 3)
                self.assertEqual(c1, c4)

                for lh in (1, 2, 3):
                    valid_utc = (datetime.fromisoformat(run_utc.replace("Z", "+00:00")) + timedelta(hours=lh)).strftime("%Y-%m-%dT%H:%M:%SZ")
                    s1 = arc1.get_latest_valid(SOURCE_ID, "total_cloud_cover", valid_utc, now_utc=now_utc)
                    s4 = arc4.get_latest_valid(SOURCE_ID, "total_cloud_cover", valid_utc, now_utc=now_utc)
                    assert s1 is not None and s4 is not None and s1.array is not None and s4.array is not None
                    np.testing.assert_array_equal(s1.array, s4.array)

                # Clear checkpoint cursor: already-archived slices must skip with 0 GCS requests!
                arc4.update_sync_checkpoint(SOURCE_ID, cursor={"completed_blocks": []}, status="partial")
                c4["head"] = c4["get"] = c4["range"] = 0
                r_resume = sync_once(
                    arc4,
                    transport=syn4,
                    now_utc=now_utc,
                    run_specs=[(run_utc, 3)],
                    fields=("total_cloud_cover",),
                    chunk_mode="6-chunk",
                    evidence_kind="retained",
                    max_workers=4,
                )
                self.assertEqual(r_resume["status"], "ok")
                self.assertEqual(c4, {"head": 0, "get": 0, "range": 0})
                self.assertEqual(r_resume["runs_skipped"], [{"run_utc": run_utc, "reason": "already_completed"}])

                for bad_w in (0, -1, 33, True):
                    with self.assertRaises(WN3IngestError) as ctx:
                        sync_once(
                            arc4,
                            transport=syn4,
                            now_utc=now_utc,
                            run_specs=[(run_utc, 3)],
                            fields=("total_cloud_cover",),
                            max_workers=bad_w,  # type: ignore[arg-type]
                        )
                    self.assertEqual(ctx.exception.code, "invalid_max_workers")

    def test_budget_enforcer_thread_safe_under_parallel_workers(self) -> None:
        from concurrent.futures import ThreadPoolExecutor
        import threading

        # 1. Direct concurrent stress test: cap=5 requests, 20 threads racing.
        budget = BudgetEnforcer(max_requests=5, max_bytes=5000, max_cost_usd="1.00")
        results_ok: list[bool] = []
        lock = threading.Lock()

        def _worker(_: int) -> None:
            try:
                r, b = budget.reserve(est_requests=1, est_bytes=1000, label="stress")
            except BudgetExceededError:
                return
            budget.commit(reserved_requests=r, reserved_bytes=b, actual_requests=1, actual_bytes=1000)
            with lock:
                results_ok.append(True)

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(_worker, range(20)))
        self.assertEqual(len(results_ok), 5)
        self.assertEqual(budget.requests_used, 5)
        self.assertEqual(budget.bytes_used, 5000)

        # 2. End-to-end sync_once with max_workers=4 strictly caps requests (no overshoot).
        run_utc = "2026-12-23T18:00:00Z"
        now_utc = "2026-12-23T22:30:00Z"
        syn = SyntheticShardTransport(
            run_utcs=[run_utc],
            is_processed_flags=[1],
            max_lead_hours=[24.0],
            fields=("total_cloud_cover",),
            lead_len=24,
            received_utc="2026-12-23T22:00:00Z",
        )
        syn.register_shard(init_index=0, field="total_cloud_cover", t_outer=0, inner_time_indices=(0,))
        # Controls take 9 GETs + 1 HEAD + 1 suffix = 11 requests; cap=13 allows AT MOST 2 of 6 chunks.
        cap_reqs = 13
        req_lock = threading.Lock()
        actual_calls = {"n": 0}
        orig_head = syn.head_object
        orig_get = syn.read_object
        orig_range = syn.read_range

        def _count_head(name: str):
            with req_lock:
                actual_calls["n"] += 1
                return orig_head(name)

        def _count_get(name: str, *, expected_generation: str | None = None):
            with req_lock:
                actual_calls["n"] += 1
                return orig_get(name, expected_generation=expected_generation)

        def _count_range(name: str, start: int, end: int, *, expected_generation: str | None = None):
            with req_lock:
                actual_calls["n"] += 1
                return orig_range(name, start, end, expected_generation=expected_generation)

        syn.head_object = _count_head  # type: ignore[method-assign]
        syn.read_object = _count_get  # type: ignore[method-assign]
        syn.read_range = _count_range  # type: ignore[method-assign]

        with tempfile.TemporaryDirectory() as tmp:
            with NLArchive(Path(tmp) / "arc") as arc:
                res = sync_once(
                    arc,
                    transport=syn,
                    now_utc=now_utc,
                    run_specs=[(run_utc, 3)],
                    fields=("total_cloud_cover",),
                    chunk_mode="6-chunk",
                    evidence_kind="retained",
                    max_requests=cap_reqs,
                    max_workers=4,
                )
        self.assertEqual(res["status"], "partial")
        self.assertEqual(res["reason"], "max_requests_exceeded")
        self.assertLessEqual(res["budget"]["requests_used"], cap_reqs)
        self.assertLessEqual(actual_calls["n"], cap_reqs)

    def test_existing_grid_keys_uses_public_api_only(self) -> None:
        import inspect
        from types import SimpleNamespace
        from avalon import nl_wn3_ingest
        from avalon.nl_wn3_ingest import _existing_grid_keys

        self.assertNotIn("_read_conn", inspect.getsource(nl_wn3_ingest))

        ts = "2026-12-23T18:00:00Z"
        with tempfile.TemporaryDirectory() as tmp:
            with NLArchive(Path(tmp) / "wn3_pub") as arc:
                arc.put_grid_slice(
                    source=SOURCE_ID,
                    field="total_cloud_cover",
                    array=np.full((2, 2), 10.0, dtype=np.float32),
                    run_utc=ts,
                    release_utc=ts,
                    received_utc=ts,
                    valid_utc=ts,
                    revision="v1",
                    units="%",
                )
                # Exposes the public lookup and nothing else, so any private access fails.
                public_only = SimpleNamespace(existing_grid_slices=arc.existing_grid_slices)
                keys = _existing_grid_keys(
                    public_only, SOURCE_ID, fields=("total_cloud_cover",), run_utc=ts
                )
                self.assertEqual(keys, {("total_cloud_cover", ts, ts)})
        self.assertEqual(_existing_grid_keys(object(), SOURCE_ID), set())  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
