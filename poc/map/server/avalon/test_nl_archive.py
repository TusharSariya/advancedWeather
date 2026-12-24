"""Offline unit tests for avalon.nl_archive (M7.1.1 / #901)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import numpy as np

from avalon.nl_archive import (
    ARCHIVE_SCHEMA_VERSION,
    ArchiveIntegrityError,
    ArchiveReadOnlyError,
    ArchiveValidationError,
    CATALOGS_DIRNAME,
    CODEC_BLOSC2_ZSTD,
    CODEC_ZLIB,
    DEFAULT_ARCHIVE_DIR_ENV,
    DEFAULT_LEGACY_BACKUP_NAME,
    GRID_META_DEDUP_THRESHOLD_BYTES,
    GRID_META_REF_KEY,
    LEGACY_CATALOG_NAME,
    NLArchive,
    NL_ISLAND_BBOX,
    _cli_main,
    archive_exists,
    resolve_archive_dir,
    split_legacy_catalog,
)
from avalon.provider_cache_policy import FORBIDDEN_COORDINATE_KEYS, PROBABILITY_CLAIM_STATUS
from avalon.v4_replay import local_guard


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _assert_no_forbidden_keys_or_paths(obj: object, forbidden_paths: list[str], path: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k.lower() not in FORBIDDEN_COORDINATE_KEYS, f"Forbidden key leaked at {path}{k}"
            _assert_no_forbidden_keys_or_paths(v, forbidden_paths, f"{path}{k}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_no_forbidden_keys_or_paths(item, forbidden_paths, f"{path}[{idx}].")
    elif isinstance(obj, str):
        for fp in forbidden_paths:
            if fp:
                assert fp not in obj, f"Local filesystem path leaked at {path}: {fp}"
        assert "catalog.sqlite" not in obj, f"Database filename leaked at {path}"
        assert ".sqlite" not in obj, f"SQLite filename leaked at {path}: {obj}"


class TestNLArchive(unittest.TestCase):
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
        self.lat_axis = np.linspace(NL_ISLAND_BBOX["lat_min"], NL_ISLAND_BBOX["lat_max"], 53)
        self.lon_axis = np.linspace(NL_ISLAND_BBOX["lon_min"], NL_ISLAND_BBOX["lon_max"], 71)
        self.grid_meta = {
            "crs": "EPSG:4326",
            "bbox": dict(NL_ISLAND_BBOX),
            "lat_axis": self.lat_axis.tolist(),
            "lon_axis": self.lon_axis.tolist(),
        }

    def tearDown(self) -> None:
        self._audit_active = False
        self.assertEqual(self._blocked_net, [], f"Network attempts detected: {self._blocked_net}")
        self.tmp.cleanup()

    def test_permissions_and_env_resolution(self) -> None:
        with patch.dict(os.environ, {DEFAULT_ARCHIVE_DIR_ENV: str(self.archive_dir)}):
            self.assertEqual(resolve_archive_dir(), self.archive_dir.resolve())

        # Read-only open on missing dir must not create anything.
        with self.assertRaises(FileNotFoundError):
            NLArchive(self.archive_dir, read_only=True)
        self.assertFalse(self.archive_dir.exists())

        with NLArchive(self.archive_dir) as arc:
            arr = np.full((10, 12), 0.25, dtype=np.float32)
            arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=arr,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:15:00Z",
                received_utc="2026-12-24T13:20:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                units="1",
                provider_attribution="ECCC HRDPS",
                licence="Open Government Licence - Canada",
            )

        self.assertEqual(stat.S_IMODE(self.archive_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.archive_dir / "blobs").stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.archive_dir / CATALOGS_DIRNAME).stat().st_mode), 0o700)
        self.assertFalse((self.archive_dir / LEGACY_CATALOG_NAME).exists())
        hrdps_db = self.archive_dir / CATALOGS_DIRNAME / "hrdps.sqlite"
        self.assertTrue(hrdps_db.is_file())
        self.assertEqual(stat.S_IMODE(hrdps_db.stat().st_mode), 0o600)
        self.assertEqual(list((self.archive_dir / CATALOGS_DIRNAME).glob("*.sqlite")), [hrdps_db])
        blob_files = list((self.archive_dir / "blobs").rglob("*.bin"))
        self.assertEqual(len(blob_files), 1)
        self.assertEqual(stat.S_IMODE(blob_files[0].stat().st_mode), 0o600)

    def test_latest_valid_upsert_preserves_superseded_history(self) -> None:
        valid_utc = "2026-12-25T03:00:00Z"
        a1 = np.full((8, 10), 0.80, dtype=np.float32)
        a2 = np.full((8, 10), 0.40, dtype=np.float32)
        a3 = np.full((8, 10), 0.15, dtype=np.float32)

        with NLArchive(self.archive_dir) as arc:
            r1 = arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=a1,
                run_utc="2026-12-24T06:00:00Z",
                release_utc="2026-12-24T07:00:00Z",
                received_utc="2026-12-24T07:05:00Z",
                valid_utc=valid_utc,
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                snapshot_role="latest_valid",
                units="1",
            )
            self.assertFalse(r1["deduplicated"])
            self.assertTrue(r1["is_latest_for_valid"])
            self.assertEqual(r1["superseded_count"], 0)

            # Idempotent duplicate write deduplicates cleanly.
            r1_dup = arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=a1,
                run_utc="2026-12-24T06:00:00Z",
                release_utc="2026-12-24T07:00:00Z",
                received_utc="2026-12-24T07:05:00Z",
                valid_utc=valid_utc,
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                snapshot_role="latest_valid",
                units="1",
            )
            self.assertTrue(r1_dup["deduplicated"])
            self.assertEqual(r1_dup["slice_id"], r1["slice_id"])

            # Conflicting write with identical version key is rejected.
            with self.assertRaises(ArchiveValidationError) as ctx:
                arc.put_grid_slice(
                    source="hrdps",
                    field="total_cloud_cover",
                    array=a2,
                    run_utc="2026-12-24T06:00:00Z",
                    release_utc="2026-12-24T07:00:00Z",
                    received_utc="2026-12-24T07:05:00Z",
                    valid_utc=valid_utc,
                    expires_utc="2026-12-26T00:00:00Z",
                    revision="r001",
                    snapshot_role="latest_valid",
                    units="1",
                )
            self.assertEqual(ctx.exception.code, "immutable_conflict")

            # Newer run supersedes r1 without deleting r1.
            r2 = arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=a2,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc=valid_utc,
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                snapshot_role="latest_valid",
                units="1",
            )
            self.assertTrue(r2["is_latest_for_valid"])
            self.assertEqual(r2["superseded_count"], 1)

            # Out-of-order backfill of an older run stays superseded and never displaces r2.
            r0 = arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=a3,
                run_utc="2026-12-24T00:00:00Z",
                release_utc="2026-12-24T01:00:00Z",
                received_utc="2026-12-24T14:00:00Z",
                valid_utc=valid_utc,
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                snapshot_role="latest_valid",
                units="1",
            )
            self.assertFalse(r0["is_latest_for_valid"])
            self.assertEqual(r0["superseded_count"], 2)

            latest = arc.get_latest_valid("hrdps", "total_cloud_cover", valid_utc)
            self.assertIsNotNone(latest)
            assert latest is not None and latest.array is not None
            self.assertEqual(latest.run_utc, "2026-12-24T12:00:00Z")
            self.assertTrue(latest.is_latest_for_valid)
            self.assertFalse(latest.superseded)
            np.testing.assert_allclose(latest.array, a2)

            history = arc.list_grid_history("hrdps", "total_cloud_cover", valid_utc, include_array=True)
            self.assertEqual(len(history), 3)
            self.assertEqual(
                [h.run_utc for h in history],
                ["2026-12-24T00:00:00Z", "2026-12-24T06:00:00Z", "2026-12-24T12:00:00Z"],
            )
            self.assertEqual([h.superseded for h in history], [True, True, False])
            self.assertEqual([h.is_latest_for_valid for h in history], [False, False, True])
            np.testing.assert_allclose(history[0].array, a3)
            np.testing.assert_allclose(history[1].array, a1)
            np.testing.assert_allclose(history[2].array, a2)

    def test_departure_18z_causal_cutoff_isolation(self) -> None:
        valid_utc = "2026-12-25T02:00:00Z"
        early_18z = np.full((6, 8), 0.30, dtype=np.float32)
        late_received = np.full((6, 8), 0.90, dtype=np.float32)
        fractional_late = np.full((6, 8), 0.55, dtype=np.float32)
        late_released = np.full((6, 8), 0.77, dtype=np.float32)

        with NLArchive(self.archive_dir) as arc:
            arc.put_grid_slice(
                source="weathernext-3",
                field="total_cloud_cover",
                array=early_18z,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T17:30:00Z",
                received_utc="2026-12-24T17:45:00Z",
                valid_utc=valid_utc,
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                snapshot_role="both",
                units="1",
            )
            # Arrives 0.5s after 18:00:00Z cutoff (tests datetime vs ASCII string comparison).
            arc.put_grid_slice(
                source="weathernext-3",
                field="total_cloud_cover",
                array=fractional_late,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T17:55:00Z",
                received_utc="2026-12-24T18:00:00.5Z",
                valid_utc=valid_utc,
                expires_utc="2026-12-26T00:00:00Z",
                revision="r002",
                snapshot_role="departure_18z",
                units="1",
            )
            # Released after cutoff, received after cutoff.
            arc.put_grid_slice(
                source="weathernext-3",
                field="total_cloud_cover",
                array=late_received,
                run_utc="2026-12-24T18:00:00Z",
                release_utc="2026-12-24T20:00:00Z",
                received_utc="2026-12-24T20:10:00Z",
                valid_utc=valid_utc,
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                snapshot_role="latest_valid",
                units="1",
            )
            # Edge case: release_utc > cutoff even if queried with permissive logic.
            arc.put_grid_slice(
                source="weathernext-3",
                field="total_cloud_cover",
                array=late_released,
                run_utc="2026-12-24T18:00:00Z",
                release_utc="2026-12-24T18:01:00Z",
                received_utc="2026-12-24T18:02:00Z",
                valid_utc=valid_utc,
                expires_utc="2026-12-26T00:00:00Z",
                revision="r002",
                snapshot_role="departure_18z",
                units="1",
            )

            # Causal query at 18:00:00Z MUST return only the 17:45Z receipt.
            causal = arc.query_grid_as_of(
                "weathernext-3",
                "total_cloud_cover",
                valid_utc,
                valid_utc,
                decision_cutoff_utc="2026-12-24T18:00:00Z",
                snapshot_role="departure_18z",
            )
            self.assertEqual(len(causal), 1)
            assert causal[0].array is not None
            np.testing.assert_allclose(causal[0].array, early_18z)

            # Same check via helper get_departure_18z.
            dep = arc.get_departure_18z(
                "weathernext-3",
                "total_cloud_cover",
                valid_utc,
                decision_cutoff_utc="2026-12-24T18:00:00Z",
            )
            self.assertIsNotNone(dep)
            assert dep is not None and dep.array is not None
            np.testing.assert_allclose(dep.array, early_18z)

            # Query with all roles at 18:00:00Z also excludes all later records.
            all_causal = arc.query_grid_as_of(
                "weathernext-3",
                "total_cloud_cover",
                valid_utc,
                valid_utc,
                decision_cutoff_utc="2026-12-24T18:00:00Z",
                include_superseded=True,
            )
            self.assertEqual(len(all_causal), 1)

            # Latest valid (un-cutoff live view) sees the 18Z run (0.90).
            latest = arc.get_latest_valid("weathernext-3", "total_cloud_cover", valid_utc)
            self.assertIsNotNone(latest)
            assert latest is not None and latest.array is not None
            np.testing.assert_allclose(latest.array, late_received)

            # Cutoff before any receipt returns empty list.
            empty = arc.query_grid_as_of(
                "weathernext-3",
                "total_cloud_cover",
                valid_utc,
                valid_utc,
                decision_cutoff_utc="2026-12-24T17:00:00Z",
            )
            self.assertEqual(empty, [])

    def test_3d_ensemble_blosc2_and_zlib_roundtrip_with_quantization_and_nodata(self) -> None:
        rng = np.random.default_rng(42)
        wn3 = rng.uniform(0.0, 1.0, size=(64, 53, 71)).astype(np.float32)
        wn3[0, 0, 0] = np.nan
        wn3[63, 52, 70] = np.nan

        gefs = rng.uniform(-20.0, 25.0, size=(31, 20, 25)).astype(np.float32)
        gefs[5, 3, 4] = np.nan
        gefs[30, 19, 24] = np.nan

        with NLArchive(self.archive_dir, prefer_blosc2=True) as arc:
            # 1) WN3 float32 Blosc2-Zstd roundtrip (exact bits + NaN preserved).
            m1 = arc.put_grid_slice(
                source="weathernext-3",
                field="total_cloud_cover",
                array=wn3,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T14:00:00Z",
                received_utc="2026-12-24T14:10:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                units="1",
                grid_meta=self.grid_meta,
                dtype="float32",
            )
            self.assertEqual(m1["codec"], CODEC_BLOSC2_ZSTD)
            self.assertLess(m1["blob_bytes"], m1["raw_bytes"])
            rec1 = arc.get_latest_valid("weathernext-3", "total_cloud_cover", "2026-12-25T00:00:00Z")
            assert rec1 is not None and rec1.array is not None
            self.assertEqual(rec1.shape, (64, 53, 71))
            self.assertEqual(rec1.member_count, 64)
            np.testing.assert_array_equal(np.isnan(rec1.array), np.isnan(wn3))
            np.testing.assert_allclose(rec1.array, wn3, equal_nan=True)

            # 2) WN3 uint8 quantized roundtrip (0..200 scale=0.005, nodata=255).
            arc.put_grid_slice(
                source="weathernext-3",
                field="low_cloud_cover",
                array=wn3,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T14:00:00Z",
                received_utc="2026-12-24T14:10:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                units="1",
                dtype="uint8",
                scale=0.005,
                offset=0.0,
                nodata=255,
            )
            rec2 = arc.get_latest_valid("weathernext-3", "low_cloud_cover", "2026-12-25T00:00:00Z")
            assert rec2 is not None and rec2.array is not None
            self.assertEqual(rec2.stored_dtype, "uint8")
            self.assertEqual(rec2.logical_dtype, "float32")
            np.testing.assert_array_equal(np.isnan(rec2.array), np.isnan(wn3))
            np.testing.assert_allclose(rec2.array, wn3, atol=0.0026, equal_nan=True)

            # 3) GEFS int16 quantized roundtrip (scale=0.01, offset=0.0, nodata=-32768).
            arc.put_grid_slice(
                source="gefs",
                field="temperature_2m",
                array=gefs,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T15:00:00Z",
                received_utc="2026-12-24T15:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                units="degC",
                dtype="int16",
                scale=0.01,
                offset=0.0,
                nodata=-32768,
            )
            rec3 = arc.get_latest_valid("gefs", "temperature_2m", "2026-12-25T00:00:00Z")
            assert rec3 is not None and rec3.array is not None
            self.assertEqual(rec3.shape, (31, 20, 25))
            self.assertEqual(rec3.member_count, 31)
            np.testing.assert_array_equal(np.isnan(rec3.array), np.isnan(gefs))
            np.testing.assert_allclose(rec3.array, gefs, atol=0.0051, equal_nan=True)

            # Quantization overflow & nodata collision rejected explicitly.
            with self.assertRaises(ArchiveValidationError) as ctx_ov:
                arc.put_grid_slice(
                    source="hrdps",
                    field="overflow_test",
                    array=np.full((2, 2), 5.0, dtype=np.float32),
                    run_utc="2026-12-24T12:00:00Z",
                    release_utc="2026-12-24T12:00:00Z",
                    received_utc="2026-12-24T12:00:00Z",
                    valid_utc="2026-12-25T00:00:00Z",
                    revision="r001",
                    dtype="uint8",
                    scale=0.01,
                    nodata=255,
                )
            self.assertEqual(ctx_ov.exception.code, "quantization_overflow")

            with self.assertRaises(ArchiveValidationError) as ctx_nd:
                arc.put_grid_slice(
                    source="hrdps",
                    field="collision_test",
                    array=np.full((2, 2), 2.55, dtype=np.float32),
                    run_utc="2026-12-24T12:00:00Z",
                    release_utc="2026-12-24T12:00:00Z",
                    received_utc="2026-12-24T12:00:00Z",
                    valid_utc="2026-12-25T00:00:00Z",
                    revision="r001",
                    dtype="uint8",
                    scale=0.01,
                    nodata=255,
                )
            self.assertEqual(ctx_nd.exception.code, "nodata_collision")

        # 4) Explicit zlib fallback roundtrip.
        zlib_dir = Path(self.tmp.name) / "nl-archive-zlib"
        with NLArchive(zlib_dir, prefer_blosc2=False) as arc_z:
            mz = arc_z.put_grid_slice(
                source="gefs",
                field="temperature_2m",
                array=gefs,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T15:00:00Z",
                received_utc="2026-12-24T15:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="degC",
            )
            self.assertEqual(mz["codec"], CODEC_ZLIB)
            rz = arc_z.get_latest_valid("gefs", "temperature_2m", "2026-12-25T00:00:00Z")
            assert rz is not None and rz.array is not None
            np.testing.assert_allclose(rz.array, gefs, equal_nan=True)

    def test_extract_point_series_preserves_member_axis_and_privacy(self) -> None:
        wn3 = np.zeros((64, 53, 71), dtype=np.float32)
        for m in range(64):
            wn3[m, :, :] = m / 100.0
        wn3[7, 11, 68] = np.nan

        # Also test 0..360 lon axis compatibility.
        gmeta_360 = {
            "crs": "EPSG:4326",
            "lat_axis": self.lat_axis.tolist(),
            "lon_axis": (self.lon_axis + 360.0).tolist(),
        }
        target_lat = float(self.lat_axis[11])
        target_lon = float(self.lon_axis[68])

        with NLArchive(self.archive_dir) as arc:
            arc.put_grid_slice(
                source="weathernext-3",
                field="total_cloud_cover",
                array=wn3,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T14:00:00Z",
                received_utc="2026-12-24T14:10:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                units="1",
                grid_meta=gmeta_360,
            )
            ps = arc.extract_point_series(
                "weathernext-3",
                "total_cloud_cover",
                target_lat,
                target_lon,
                "2026-12-25T00:00:00Z",
                "2026-12-25T00:00:00Z",
                decision_cutoff_utc="2026-12-24T18:00:00Z",
            )
            self.assertEqual(ps["count"], 1)
            self.assertEqual(ps["cell_index"], {"row": 11, "col": 68})
            row = ps["series"][0]
            self.assertEqual(row["member_count"], 64)
            self.assertEqual(row["missing_member_count"], 1)
            self.assertIsNone(row["values"][7])
            self.assertAlmostEqual(row["values"][0], 0.0, places=5)
            self.assertAlmostEqual(row["values"][63], 0.63, places=5)
            self.assertEqual(row["valid_local"]["zone"], "NST")
            self.assertEqual(ps["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
            _assert_no_forbidden_keys_or_paths(ps, [str(self.archive_dir), str(Path.home())])

            with self.assertRaises(ArchiveValidationError) as ctx_oob:
                arc.extract_point_series(
                    "weathernext-3",
                    "total_cloud_cover",
                    10.0,
                    target_lon,
                    "2026-12-25T00:00:00Z",
                    "2026-12-25T00:00:00Z",
                    decision_cutoff_utc="2026-12-24T18:00:00Z",
                )
            self.assertEqual(ctx_oob.exception.code, "out_of_bounds")

    def test_corrupt_truncated_and_missing_blob_raise_integrity_error(self) -> None:
        arr = np.arange(100, dtype=np.float32).reshape(10, 10)
        with NLArchive(self.archive_dir) as arc:
            meta = arc.put_grid_slice(
                source="hrdps",
                field="temperature_2m",
                array=arr,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="K",
            )
            jmeta = arc.put_json_record(
                source="eccc-swob",
                record_type="station_obs",
                entity_id="CYYT",
                payload={"temp_c": -2.5, "cloud_tenths": 3},
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T12:05:00Z",
                received_utc="2026-12-24T12:06:00Z",
                valid_utc="2026-12-24T12:00:00Z",
                revision="r001",
                units="degC",
            )
            self.assertTrue(arc.verify_integrity()["ok"])

        grid_blob = self.archive_dir / "blobs" / "hrdps" / meta["blob_sha256"][:2] / f"{meta['blob_sha256']}.bin"
        orig_grid_blob = grid_blob.read_bytes()

        # Corrupt one byte (same length).
        tampered = bytearray(orig_grid_blob)
        tampered[0] ^= 0xFF
        grid_blob.write_bytes(bytes(tampered))
        with NLArchive(self.archive_dir, read_only=True) as ro:
            with self.assertRaises(ArchiveIntegrityError):
                ro.get_latest_valid("hrdps", "temperature_2m", "2026-12-25T00:00:00Z")

        # Truncate blob.
        grid_blob.write_bytes(orig_grid_blob[:-3])
        with NLArchive(self.archive_dir, read_only=True) as ro:
            with self.assertRaises(ArchiveIntegrityError):
                ro.verify_integrity()

        # Missing JSON blob.
        grid_blob.write_bytes(orig_grid_blob)
        json_blob = self.archive_dir / "blobs" / "eccc-swob" / jmeta["blob_sha256"][:2] / f"{jmeta['blob_sha256']}.bin"
        json_blob.unlink()
        with NLArchive(self.archive_dir, read_only=True) as ro:
            with self.assertRaises(ArchiveIntegrityError):
                ro.get_latest_json("eccc-swob", "station_obs", "CYYT", "2026-12-24T12:00:00Z")

    def test_tampered_catalog_digest_raises_integrity_error(self) -> None:
        with NLArchive(self.archive_dir) as arc:
            arc.put_grid_slice(
                source="hrdps",
                field="wind_speed",
                array=np.full((4, 4), 5.0, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="m s**-1",
            )
        conn = sqlite3.connect(str(self.archive_dir / CATALOGS_DIRNAME / "hrdps.sqlite"))
        conn.execute("UPDATE grid_slices SET units = 'knots'")
        conn.commit()
        conn.close()
        with NLArchive(self.archive_dir, read_only=True) as ro:
            with self.assertRaises(ArchiveIntegrityError):
                ro.get_latest_valid("hrdps", "wind_speed", "2026-12-25T00:00:00Z")

    def test_read_only_immutable_mode_and_local_guard(self) -> None:
        with NLArchive(self.archive_dir) as arc:
            arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=np.full((5, 5), 0.2, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                units="1",
            )

        db_path = self.archive_dir / CATALOGS_DIRNAME / "hrdps.sqlite"
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse(db_path.with_name(db_path.name + suffix).exists(), f"Unexpected sidecar {suffix}")

        sha_before = _sha256_file(db_path)
        mtime_before = db_path.stat().st_mtime_ns

        with local_guard() as (opened, blocked):
            with NLArchive(self.archive_dir, read_only=True) as ro:
                self.assertEqual(ro.layout, "per_source")
                rec = ro.get_latest_valid("hrdps", "total_cloud_cover", "2026-12-25T00:00:00Z")
                self.assertIsNotNone(rec)
                # Missing source query must return cleanly with zero file creation.
                self.assertIsNone(ro.get_latest_valid("gefs", "total_cloud_cover", "2026-12-25T00:00:00Z"))
                self.assertEqual(ro.existing_grid_slices("gefs"), set())
                self.assertEqual(ro.existing_json_keys("eccc-swob"), set())
                self.assertEqual(ro.list_json_records("eccc-swob"), [])
                self.assertIsNone(ro.get_sync_checkpoint("gefs"))
                summary = ro.coverage_summary(now_utc="2026-12-24T15:00:00Z")
                self.assertEqual(summary["catalog_layout"], "per_source")
                self.assertEqual(summary["total_grid_slices"], 1)
                with self.assertRaises(ArchiveReadOnlyError):
                    ro.put_json_record(
                        source="eccc-swob",
                        record_type="station_obs",
                        entity_id="CYYT",
                        payload={"x": 1},
                        run_utc="2026-12-24T12:00:00Z",
                        release_utc="2026-12-24T12:00:00Z",
                        received_utc="2026-12-24T12:00:00Z",
                        valid_utc="2026-12-24T12:00:00Z",
                        revision="r001",
                    )
            self.assertIn(db_path.resolve(), opened)
            self.assertEqual(len(blocked), 0)

        self.assertFalse((self.archive_dir / CATALOGS_DIRNAME / "gefs.sqlite").exists())
        self.assertEqual(_sha256_file(db_path), sha_before)
        self.assertEqual(db_path.stat().st_mtime_ns, mtime_before)
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse(db_path.with_name(db_path.name + suffix).exists())

    def test_live_vs_historical_tier_separation(self) -> None:
        with NLArchive(self.archive_dir) as arc:
            arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=np.full((4, 4), 0.1, dtype=np.float32),
                run_utc="2026-12-20T12:00:00Z",
                release_utc="2026-12-20T13:00:00Z",
                received_utc="2026-12-20T13:05:00Z",
                valid_utc="2026-12-21T00:00:00Z",
                expires_utc="2026-12-21T06:00:00Z",
                revision="r001",
                tier="live",
                units="1",
            )
            # Refused in live mode once expired.
            self.assertIsNone(
                arc.get_latest_valid(
                    "hrdps",
                    "total_cloud_cover",
                    "2026-12-21T00:00:00Z",
                    mode="live",
                    now_utc="2026-12-24T00:00:00Z",
                )
            )
            # Still eligible in live mode before expiry.
            fresh = arc.get_latest_valid(
                "hrdps",
                "total_cloud_cover",
                "2026-12-21T00:00:00Z",
                mode="live",
                now_utc="2026-12-20T18:00:00Z",
            )
            self.assertIsNotNone(fresh)
            assert fresh is not None
            self.assertEqual(fresh.effective_tier, "live")
            self.assertFalse(fresh.is_expired)

            # Allowed in historical_replay mode even after expiry, honestly downgraded.
            hist = arc.query_grid_as_of(
                "hrdps",
                "total_cloud_cover",
                "2026-12-21T00:00:00Z",
                "2026-12-21T00:00:00Z",
                decision_cutoff_utc="2026-12-20T18:00:00Z",
                mode="historical_replay",
                now_utc="2026-12-24T00:00:00Z",
            )
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0].effective_tier, "historical_archive")
            self.assertEqual(hist[0].freshness_status, "expired")
            self.assertTrue(hist[0].is_expired)

    def test_json_records_dual_retention_and_causal_query(self) -> None:
        with NLArchive(self.archive_dir) as arc:
            arc.put_json_record(
                source="eccc-swob",
                record_type="station_obs",
                entity_id="CYYT",
                payload={"temp_c": -1.0, "vis_km": 16.0},
                run_utc="2026-12-24T17:00:00Z",
                release_utc="2026-12-24T17:05:00Z",
                received_utc="2026-12-24T17:10:00Z",
                valid_utc="2026-12-24T17:00:00Z",
                expires_utc="2026-12-25T17:00:00Z",
                revision="r001",
                snapshot_role="both",
                units="degC",
            )
            arc.put_json_record(
                source="eccc-swob",
                record_type="station_obs",
                entity_id="CYYT",
                payload={"temp_c": -1.5, "vis_km": 12.0},
                run_utc="2026-12-24T17:00:00Z",
                release_utc="2026-12-24T18:10:00Z",
                received_utc="2026-12-24T18:15:00Z",
                valid_utc="2026-12-24T17:00:00Z",
                expires_utc="2026-12-25T17:00:00Z",
                revision="r002",
                snapshot_role="latest_valid",
                units="degC",
            )

            dep = arc.get_departure_18z_json(
                "eccc-swob",
                "station_obs",
                "CYYT",
                "2026-12-24T17:00:00Z",
                decision_cutoff_utc="2026-12-24T18:00:00Z",
            )
            assert dep is not None
            self.assertEqual(dep.data["temp_c"], -1.0)

            causal = arc.query_json_as_of(
                "eccc-swob",
                "station_obs",
                "CYYT",
                "2026-12-24T17:00:00Z",
                "2026-12-24T17:00:00Z",
                decision_cutoff_utc="2026-12-24T18:00:00Z",
            )
            self.assertEqual(len(causal), 1)
            self.assertEqual(causal[0].data["temp_c"], -1.0)

            latest = arc.get_latest_json("eccc-swob", "station_obs", "CYYT", "2026-12-24T17:00:00Z")
            assert latest is not None
            self.assertEqual(latest.data["temp_c"], -1.5)

    def test_sync_checkpoints_clock_checks_and_coverage_summary_privacy(self) -> None:
        with NLArchive(self.archive_dir) as arc:
            with self.assertRaises(ArchiveValidationError) as ctx_clk:
                arc.put_grid_slice(
                    source="hrdps",
                    field="bad_clock",
                    array=np.zeros((2, 2), dtype=np.float32),
                    run_utc="2026-12-24T12:00:00Z",
                    release_utc="2026-12-24T14:00:00Z",
                    received_utc="2026-12-24T13:00:00Z",
                    valid_utc="2026-12-25T00:00:00Z",
                    revision="r001",
                )
            self.assertEqual(ctx_clk.exception.code, "clock_conflict")

            arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=np.full((4, 4), 0.3, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                units="1",
                grid_meta=self.grid_meta,
            )
            cp1 = arc.update_sync_checkpoint(
                "hrdps",
                last_run_utc="2026-12-24T12:00:00Z",
                last_valid_utc="2026-12-25T00:00:00Z",
                last_success_utc="2026-12-24T13:05:00Z",
                cursor={"next_hour": 12},
                status="ok",
                records_ingested_delta=5,
                bytes_ingested_delta=1024,
            )
            cp2 = arc.update_sync_checkpoint(
                "hrdps",
                status="partial",
                records_ingested_delta=2,
                bytes_ingested_delta=512,
                error_code="timeout",
                error_message="transient upstream timeout",
            )
            self.assertEqual(cp1.records_ingested, 5)
            self.assertEqual(cp2.records_ingested, 7)
            self.assertEqual(cp2.bytes_ingested, 1536)
            self.assertEqual(cp2.cursor, {"next_hour": 12})
            loaded_cp = arc.get_sync_checkpoint("hrdps")
            assert loaded_cp is not None
            self.assertEqual(loaded_cp.to_dict()["status"], "partial")

            summary = arc.coverage_summary(now_utc="2026-12-24T15:00:00Z")
            self.assertEqual(summary["schema_version"], ARCHIVE_SCHEMA_VERSION)
            self.assertEqual(summary["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
            self.assertEqual(summary["sources"]["hrdps"]["live_eligible_count"], 1)
            self.assertEqual(summary["sources"]["hrdps"]["min_valid_local"]["zone"], "NST")
            self.assertIn("hrdps", summary["sync_checkpoints"])
            _assert_no_forbidden_keys_or_paths(
                summary,
                [str(self.archive_dir), str(Path.home()), "/Users/", "/home/"],
            )
            # Round-trip JSON serializability check.
            self.assertIsInstance(json.dumps(summary), str)

    def _make_large_2d_grid_meta(self, ny: int = 80, nx: int = 100) -> tuple[dict[str, object], np.ndarray, np.ndarray]:
        lats_1d = np.linspace(NL_ISLAND_BBOX["lat_min"], NL_ISLAND_BBOX["lat_max"], ny)
        lons_1d = np.linspace(NL_ISLAND_BBOX["lon_min"], NL_ISLAND_BBOX["lon_max"], nx)
        lon_grid, lat_grid = np.meshgrid(lons_1d, lats_1d)
        grid_meta: dict[str, object] = {
            "crs": "EPSG:4326",
            "bbox": dict(NL_ISLAND_BBOX),
            "lat_grid": lat_grid.tolist(),
            "lon_grid": lon_grid.tolist(),
        }
        return grid_meta, lat_grid, lon_grid

    def test_grid_meta_dedup_large_2d_and_cache_and_tamper_detection(self) -> None:
        ny, nx = 80, 100
        grid_meta, lat_grid, lon_grid = self._make_large_2d_grid_meta(ny=ny, nx=nx)
        inline_size = len(json.dumps(grid_meta, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        self.assertGreater(inline_size, 150_000)

        target_row, target_col = 23, 47
        target_lat = float(lat_grid[target_row, target_col])
        target_lon = float(lon_grid[target_row, target_col])
        base_valid = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)

        with NLArchive(self.archive_dir) as arc:
            for i in range(50):
                valid_utc = (base_valid + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
                arr = np.full((ny, nx), float(i) / 100.0, dtype=np.float32)
                arr[target_row, target_col] = float(i) + 0.25
                arc.put_grid_slice(
                    source="goes19-abi",
                    field="cmi_ch13",
                    array=arr,
                    run_utc="2026-12-01T00:00:00Z",
                    release_utc="2026-12-01T00:05:00Z",
                    received_utc="2026-12-01T00:06:00Z",
                    valid_utc=valid_utc,
                    expires_utc="2027-01-01T00:00:00Z",
                    revision="r001",
                    snapshot_role="both",
                    grid_id="goes19-nl-2km",
                    units="K",
                    grid_meta=grid_meta,
                )

            # Second slice with a different grid_id sharing identical geometry must also work.
            arc.put_grid_slice(
                source="goes19-abi",
                field="cmi_ch02",
                array=np.full((ny, nx), 0.5, dtype=np.float32),
                run_utc="2026-12-01T00:00:00Z",
                release_utc="2026-12-01T00:05:00Z",
                received_utc="2026-12-01T00:06:00Z",
                valid_utc="2026-12-01T00:00:00Z",
                expires_utc="2027-01-01T00:00:00Z",
                revision="r001",
                grid_id="goes19-nl-alt-id",
                units="1",
                grid_meta=grid_meta,
            )

            # Verify only 1 geometry row exists and every grid_slices row holds a compact stub.
            goes_db = self.archive_dir / CATALOGS_DIRNAME / "goes19-abi.sqlite"
            conn = sqlite3.connect(str(goes_db))
            try:
                geom_count = conn.execute("SELECT COUNT(*) FROM grid_geometries").fetchone()[0]
                self.assertEqual(geom_count, 1)
                stored_metas = [r[0] for r in conn.execute("SELECT grid_meta_json FROM grid_slices").fetchall()]
                self.assertEqual(len(stored_metas), 51)
                for sm in stored_metas:
                    parsed = json.loads(sm)
                    self.assertIn(GRID_META_REF_KEY, parsed)
                    self.assertLess(len(sm), 256)
            finally:
                conn.close()

            # Read paths resolve transparently and parse the large geometry JSON only once.
            real_loads = json.loads
            large_parse_count = 0

            def _counting_loads(s: str | bytes | bytearray, *args: object, **kwargs: object) -> object:
                nonlocal large_parse_count
                if isinstance(s, (str, bytes, bytearray)) and len(s) > GRID_META_DEDUP_THRESHOLD_BYTES:
                    large_parse_count += 1
                return real_loads(s, *args, **kwargs)

            with patch("avalon.nl_archive.json.loads", side_effect=_counting_loads):
                latest = arc.get_latest_valid("goes19-abi", "cmi_ch13", "2026-12-01T05:00:00Z")
                self.assertIsNotNone(latest)
                assert latest is not None and latest.array is not None
                self.assertAlmostEqual(float(latest.array[target_row, target_col]), 5.25, places=5)

                dep = arc.get_departure_18z("goes19-abi", "cmi_ch13", "2026-12-01T06:00:00Z")
                self.assertIsNotNone(dep)
                assert dep is not None and dep.array is not None
                self.assertAlmostEqual(float(dep.array[target_row, target_col]), 6.25, places=5)

                queried = arc.query_grid_as_of(
                    "goes19-abi",
                    "cmi_ch13",
                    "2026-12-01T00:00:00Z",
                    "2026-12-03T01:00:00Z",
                    decision_cutoff_utc="2026-12-01T01:00:00Z",
                )
                self.assertEqual(len(queried), 50)

                ps = arc.extract_point_series(
                    "goes19-abi",
                    "cmi_ch13",
                    target_lat,
                    target_lon,
                    "2026-12-01T00:00:00Z",
                    "2026-12-03T01:00:00Z",
                    decision_cutoff_utc="2026-12-01T01:00:00Z",
                )
                self.assertEqual(ps["count"], 50)
                self.assertEqual(ps["cell_index"], {"row": target_row, "col": target_col})
                self.assertAlmostEqual(ps["series"][0]["values"], 0.25, places=5)
                self.assertAlmostEqual(ps["series"][49]["values"], 49.25, places=5)

            self.assertEqual(large_parse_count, 1)

            # Integrity check passes.
            vi = arc.verify_integrity()
            self.assertTrue(vi["ok"])
            self.assertEqual(vi["grid_slices_verified"], 51)

        # Catalog size must be tiny compared to 50 inline copies.
        goes_db = self.archive_dir / CATALOGS_DIRNAME / "goes19-abi.sqlite"
        db_size = goes_db.stat().st_size
        self.assertLess(db_size, inline_size * 5)

        # Read-only immutable replay check passes with zero sidecars.
        with local_guard() as (opened, blocked):
            with NLArchive(self.archive_dir, read_only=True) as ro:
                self.assertTrue(ro.verify_integrity()["ok"])
                rec_alt = ro.get_latest_valid("goes19-abi", "cmi_ch02", "2026-12-01T00:00:00Z")
                self.assertIsNotNone(rec_alt)
                assert rec_alt is not None
                self.assertEqual(rec_alt.grid_id, "goes19-nl-alt-id")
            self.assertIn(goes_db.resolve(), opened)
            self.assertEqual(len(blocked), 0)

        # Tampering with grid_geometries must fail verify_integrity even on a warm cache.
        with NLArchive(self.archive_dir) as arc:
            self.assertIsNotNone(arc.get_latest_valid("goes19-abi", "cmi_ch13", "2026-12-01T00:00:00Z"))
            conn = sqlite3.connect(str(goes_db))
            try:
                orig_geo = conn.execute("SELECT grid_meta_json FROM grid_geometries").fetchone()[0]
                conn.execute("UPDATE grid_geometries SET grid_meta_json = ?", (orig_geo + " ",))
                conn.commit()
            finally:
                conn.close()
            with self.assertRaises(ArchiveIntegrityError):
                arc.verify_integrity()

        # Deleting the referenced grid_geometries row must raise ArchiveIntegrityError.
        conn = sqlite3.connect(str(goes_db))
        try:
            conn.execute("DELETE FROM grid_geometries")
            conn.commit()
        finally:
            conn.close()
        with NLArchive(self.archive_dir, read_only=True) as ro:
            with self.assertRaises(ArchiveIntegrityError):
                ro.verify_integrity()

    def test_legacy_inline_db_read_and_compact_grid_geometries(self) -> None:
        ny, nx = 60, 70
        grid_meta, lat_grid, lon_grid = self._make_large_2d_grid_meta(ny=ny, nx=nx)
        target_row, target_col = 15, 22
        target_lat = float(lat_grid[target_row, target_col])
        target_lon = float(lon_grid[target_row, target_col])
        base_valid = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)

        # First write 30 slices normally in legacy layout (deduplicated), then convert catalog
        # back to legacy inline schema (no grid_geometries table, full inline grid_meta_json,
        # identical record_sha256) to verify full legacy backward compatibility.
        with NLArchive(self.archive_dir, layout="legacy") as arc:
            self.assertEqual(arc.layout, "legacy")
            for i in range(30):
                valid_utc = (base_valid + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
                arr = np.full((ny, nx), float(i) + 0.5, dtype=np.float32)
                arc.put_grid_slice(
                    source="goes19-abi",
                    field="cmi_ch13",
                    array=arr,
                    run_utc="2026-12-10T00:00:00Z",
                    release_utc="2026-12-10T00:05:00Z",
                    received_utc="2026-12-10T00:06:00Z",
                    valid_utc=valid_utc,
                    expires_utc="2027-01-10T00:00:00Z",
                    revision="r001",
                    grid_id="goes19-legacy",
                    units="K",
                    grid_meta=grid_meta,
                )

        conn = sqlite3.connect(str(self.archive_dir / "catalog.sqlite"))
        try:
            full_geo = conn.execute("SELECT grid_meta_json FROM grid_geometries").fetchone()[0]
            digests_before = dict(
                conn.execute("SELECT slice_id, record_sha256 FROM grid_slices ORDER BY slice_id").fetchall()
            )
            conn.execute("UPDATE grid_slices SET grid_meta_json = ?", (full_geo,))
            conn.execute("DROP TABLE grid_geometries")
            conn.commit()
            conn.execute("VACUUM")
        finally:
            conn.close()

        # Legacy read-only DB without grid_geometries table reads cleanly with zero sidecars.
        with local_guard() as (_, blocked):
            with NLArchive(self.archive_dir, read_only=True) as ro:
                self.assertTrue(ro.verify_integrity()["ok"])
                ps_legacy = ro.extract_point_series(
                    "goes19-abi",
                    "cmi_ch13",
                    target_lat,
                    target_lon,
                    "2026-12-10T00:00:00Z",
                    "2026-12-11T05:00:00Z",
                    decision_cutoff_utc="2026-12-10T01:00:00Z",
                )
                self.assertEqual(ps_legacy["count"], 30)
                with self.assertRaises(ArchiveReadOnlyError):
                    ro.compact_grid_geometries()
            self.assertEqual(len(blocked), 0)

        # Compact inline DB in write mode and verify dramatic shrinkage & exact digest preservation.
        with NLArchive(self.archive_dir) as arc:
            stats = arc.compact_grid_geometries(vacuum=True)
            self.assertEqual(stats["rows_compacted"], 30)
            self.assertEqual(stats["unique_geometries"], 1)
            self.assertLess(stats["bytes_after"], stats["bytes_before"] // 5)

            # Second run is idempotent.
            stats2 = arc.compact_grid_geometries(vacuum=False)
            self.assertEqual(stats2["rows_compacted"], 0)
            self.assertEqual(stats2["unique_geometries"], 1)

            self.assertTrue(arc.verify_integrity()["ok"])
            ps_after = arc.extract_point_series(
                "goes19-abi",
                "cmi_ch13",
                target_lat,
                target_lon,
                "2026-12-10T00:00:00Z",
                "2026-12-11T05:00:00Z",
                decision_cutoff_utc="2026-12-10T01:00:00Z",
            )
            self.assertEqual(ps_after["series"], ps_legacy["series"])

        conn = sqlite3.connect(str(self.archive_dir / "catalog.sqlite"))
        try:
            digests_after = dict(
                conn.execute("SELECT slice_id, record_sha256 FROM grid_slices ORDER BY slice_id").fetchall()
            )
            self.assertEqual(digests_after, digests_before)
            # If grid_geometries is dropped while stubs exist, read raises ArchiveIntegrityError.
            conn.execute("DROP TABLE grid_geometries")
            conn.commit()
        finally:
            conn.close()

        with NLArchive(self.archive_dir, read_only=True) as ro:
            with self.assertRaises(ArchiveIntegrityError):
                ro.verify_integrity()

    def test_existing_grid_slices_filters_and_read_only(self) -> None:
        arr = np.full((4, 4), 0.2, dtype=np.float32)
        with NLArchive(self.archive_dir) as arc:
            arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=arr,
                run_utc="2026-12-24T00:00:00Z",
                release_utc="2026-12-24T01:00:00Z",
                received_utc="2026-12-24T01:05:00Z",
                valid_utc="2026-12-24T06:00:00Z",
                revision="r001",
                units="1",
            )
            arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=arr,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-24T18:00:00.5Z",
                revision="r001",
                units="1",
            )
            arc.put_grid_slice(
                source="hrdps",
                field="temperature_2m",
                array=arr,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="K",
            )
            arc.put_grid_slice(
                source="gefs",
                field="total_cloud_cover",
                array=arr,
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-24T18:00:00Z",
                revision="r001",
                units="1",
            )

            all_hrdps = arc.existing_grid_slices("hrdps")
            self.assertEqual(
                all_hrdps,
                {
                    ("total_cloud_cover", "2026-12-24T00:00:00Z", "2026-12-24T06:00:00Z"),
                    ("total_cloud_cover", "2026-12-24T12:00:00Z", "2026-12-24T18:00:00.5Z"),
                    ("temperature_2m", "2026-12-24T12:00:00Z", "2026-12-25T00:00:00Z"),
                },
            )
            only_cloud = arc.existing_grid_slices("hrdps", field="total_cloud_cover")
            self.assertEqual(
                only_cloud,
                {
                    ("total_cloud_cover", "2026-12-24T00:00:00Z", "2026-12-24T06:00:00Z"),
                    ("total_cloud_cover", "2026-12-24T12:00:00Z", "2026-12-24T18:00:00.5Z"),
                },
            )
            # Fractional-second timestamp is handled accurately (not ASCII string compare).
            windowed = arc.existing_grid_slices(
                "hrdps",
                start_valid_utc="2026-12-24T18:00:00Z",
                end_valid_utc="2026-12-24T20:00:00Z",
            )
            self.assertEqual(
                windowed,
                {("total_cloud_cover", "2026-12-24T12:00:00Z", "2026-12-24T18:00:00.5Z")},
            )
            self.assertEqual(arc.existing_grid_slices("missing-source"), set())
            with self.assertRaises(ArchiveValidationError) as ctx:
                arc.existing_grid_slices(
                    "hrdps",
                    start_valid_utc="2026-12-25T00:00:00Z",
                    end_valid_utc="2026-12-24T00:00:00Z",
                )
            self.assertEqual(ctx.exception.code, "invalid_window")

        with local_guard() as (_, blocked):
            with NLArchive(self.archive_dir, read_only=True) as ro:
                self.assertEqual(len(ro.existing_grid_slices("hrdps")), 3)
            self.assertEqual(len(blocked), 0)

    def test_archive_exists_and_lazy_per_source_layout(self) -> None:
        self.assertFalse(archive_exists(self.archive_dir))
        self.assertFalse(NLArchive.archive_exists(self.archive_dir))

        # Empty catalogs/ directory alone does NOT count as an existing archive.
        with NLArchive(self.archive_dir) as arc:
            self.assertEqual(arc.layout, "per_source")
            self.assertFalse(archive_exists(self.archive_dir))
            self.assertEqual(list((self.archive_dir / CATALOGS_DIRNAME).glob("*.sqlite")), [])
            self.assertEqual(arc.coverage_summary()["total_grid_slices"], 0)
            self.assertEqual(arc.coverage_summary()["catalog_layout"], "per_source")

        # Read-only open on an initialized archive with empty catalogs/ opens cleanly with zero writes/sidecars.
        with local_guard() as (_, blocked):
            with NLArchive(self.archive_dir, read_only=True) as ro_empty:
                self.assertEqual(ro_empty.layout, "per_source")
                self.assertEqual(ro_empty.coverage_summary()["total_grid_slices"], 0)
                self.assertEqual(ro_empty.existing_grid_slices("hrdps"), set())
                self.assertEqual(ro_empty.existing_json_keys("eccc-swob"), set())
                self.assertEqual(ro_empty.list_json_records("eccc-swob"), [])
                self.assertEqual(ro_empty.list_sync_checkpoints(), [])
                self.assertTrue(ro_empty.verify_integrity()["ok"])
            self.assertEqual(len(blocked), 0)

        # Read-only open on a directory with neither catalogs/ nor catalog.sqlite raises FileNotFoundError.
        empty_uninit = Path(self.tmp.name) / "empty-uninit"
        empty_uninit.mkdir()
        with self.assertRaises(FileNotFoundError):
            NLArchive(empty_uninit, read_only=True)

        # Writing one source creates ONLY that source's SQLite file.
        with NLArchive(self.archive_dir) as arc:
            arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=np.full((4, 4), 0.25, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="1",
            )
            self.assertTrue(archive_exists(self.archive_dir))
            self.assertEqual(
                [p.name for p in (self.archive_dir / CATALOGS_DIRNAME).glob("*.sqlite")],
                ["hrdps.sqlite"],
            )
            # Querying absent sources never creates empty DBs.
            self.assertIsNone(arc.get_latest_valid("gefs", "total_cloud_cover", "2026-12-25T00:00:00Z"))
            self.assertIsNone(arc.get_departure_18z("gefs", "total_cloud_cover", "2026-12-25T00:00:00Z"))
            self.assertEqual(
                arc.query_grid_as_of(
                    "gefs",
                    "total_cloud_cover",
                    "2026-12-25T00:00:00Z",
                    "2026-12-25T00:00:00Z",
                    decision_cutoff_utc="2026-12-24T18:00:00Z",
                ),
                [],
            )
            ps_empty = arc.extract_point_series(
                "gefs",
                "total_cloud_cover",
                47.5,
                -53.0,
                "2026-12-25T00:00:00Z",
                "2026-12-25T00:00:00Z",
                decision_cutoff_utc="2026-12-24T18:00:00Z",
            )
            self.assertEqual(ps_empty["count"], 0)
            self.assertEqual(ps_empty["series"], [])
            self.assertIsNone(arc.get_latest_json("eccc-swob", "station_obs", "CYYT", "2026-12-24T12:00:00Z"))
            self.assertEqual(arc.existing_json_keys("eccc-swob"), set())
            self.assertEqual(arc.list_json_records("eccc-swob"), [])
            self.assertIsNone(arc.get_sync_checkpoint("eccc-swob"))
            self.assertEqual(
                [p.name for p in (self.archive_dir / CATALOGS_DIRNAME).glob("*.sqlite")],
                ["hrdps.sqlite"],
            )

        # Invalid layout raises ArchiveValidationError.
        with self.assertRaises(ArchiveValidationError) as ctx:
            NLArchive(self.archive_dir, layout="bogus")
        self.assertEqual(ctx.exception.code, "invalid_layout")

        # Legacy catalog.sqlite alone also makes archive_exists return True.
        legacy_dir = Path(self.tmp.name) / "legacy-only"
        with NLArchive(legacy_dir, layout="legacy") as larc:
            self.assertEqual(larc.layout, "legacy")
        self.assertTrue(archive_exists(legacy_dir))
        self.assertTrue((legacy_dir / LEGACY_CATALOG_NAME).is_file())
        self.assertFalse((legacy_dir / CATALOGS_DIRNAME).exists())

    def test_concurrent_four_thread_multi_source_writes(self) -> None:
        sources = ("hrdps", "gefs", "weathernext-3", "goes19-abi")
        slices_per_source = 15
        errors: list[BaseException] = []
        base_valid = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)
        barrier = threading.Barrier(len(sources))

        def _worker(shared_arc: NLArchive, src: str, idx: int) -> None:
            try:
                barrier.wait(timeout=10.0)
                for i in range(slices_per_source):
                    valid_utc = (base_valid + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
                    arr = np.full((6, 8), float(idx * 100 + i), dtype=np.float32)
                    shared_arc.put_grid_slice(
                        source=src,
                        field="total_cloud_cover",
                        array=arr,
                        run_utc="2026-12-20T00:00:00Z",
                        release_utc="2026-12-20T01:00:00Z",
                        received_utc="2026-12-20T01:05:00Z",
                        valid_utc=valid_utc,
                        expires_utc="2026-12-27T00:00:00Z",
                        revision="r001",
                        units="1",
                    )
                shared_arc.update_sync_checkpoint(
                    src,
                    last_run_utc="2026-12-20T00:00:00Z",
                    status="ok",
                    records_ingested_delta=slices_per_source,
                )
            except BaseException as exc:  # pragma: no cover - asserted empty below
                errors.append(exc)

        with NLArchive(self.archive_dir) as arc:
            threads = [
                threading.Thread(target=_worker, args=(arc, src, i))
                for i, src in enumerate(sources)
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=30.0)
                self.assertFalse(t.is_alive())

            self.assertEqual(errors, [])
            vi = arc.verify_integrity(check_blobs=True)
            self.assertTrue(vi["ok"])
            self.assertEqual(vi["sources_verified"], 4)
            self.assertEqual(vi["grid_slices_verified"], len(sources) * slices_per_source)
            self.assertEqual([cp.source for cp in arc.list_sync_checkpoints()], sorted(sources))
            summary = arc.coverage_summary(now_utc="2026-12-20T02:00:00Z")
            self.assertEqual(summary["total_grid_slices"], len(sources) * slices_per_source)
            self.assertEqual(sorted(summary["sources"].keys()), sorted(sources))
            _assert_no_forbidden_keys_or_paths(
                summary,
                [str(self.archive_dir), str(Path.home())],
            )

        for src in sources:
            db_file = self.archive_dir / CATALOGS_DIRNAME / f"{src}.sqlite"
            self.assertTrue(db_file.is_file())
            self.assertEqual(stat.S_IMODE(db_file.stat().st_mode), 0o600)

    def test_existing_grid_slices_extended_filters_and_json_helpers(self) -> None:
        arr = np.full((3, 3), 0.1, dtype=np.float32)
        with NLArchive(self.archive_dir) as arc:
            for field, run_utc, valid_utc in (
                ("total_cloud_cover", "2026-12-24T00:00:00Z", "2026-12-24T06:00:00Z"),
                ("total_cloud_cover", "2026-12-24T12:00:00Z", "2026-12-24T18:00:00Z"),
                ("low_cloud_cover", "2026-12-24T12:00:00Z", "2026-12-24T18:00:00Z"),
                ("temperature_2m", "2026-12-24T12:00:00Z", "2026-12-25T00:00:00Z"),
            ):
                arc.put_grid_slice(
                    source="hrdps",
                    field=field,
                    array=arr,
                    run_utc=run_utc,
                    release_utc=run_utc,
                    received_utc=run_utc,
                    valid_utc=valid_utc,
                    revision="r001",
                    units="1",
                )

            # Filter by fields sequence + run_utc with timezone offset normalization.
            matched = arc.existing_grid_slices(
                "hrdps",
                fields=("total_cloud_cover", "low_cloud_cover"),
                run_utc="2026-12-24T12:00:00+00:00",
            )
            self.assertEqual(
                matched,
                {
                    ("total_cloud_cover", "2026-12-24T12:00:00Z", "2026-12-24T18:00:00Z"),
                    ("low_cloud_cover", "2026-12-24T12:00:00Z", "2026-12-24T18:00:00Z"),
                },
            )
            self.assertEqual(arc.existing_grid_slices("hrdps", fields=()), set())
            with self.assertRaises(ArchiveValidationError) as ctx_both:
                arc.existing_grid_slices("hrdps", field="low_cloud_cover", fields=("low_cloud_cover",))
            self.assertEqual(ctx_both.exception.code, "invalid_input")

            # JSON helpers: existing_json_keys + list_json_records.
            arc.put_json_record(
                source="eccc-swob",
                record_type="station_obs",
                entity_id="CYYT",
                payload={"temp_c": -2.0},
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T12:05:00Z",
                received_utc="2026-12-24T12:06:00Z",
                valid_utc="2026-12-24T12:00:00Z",
                revision="r001",
                units="degC",
            )
            arc.put_json_record(
                source="eccc-swob",
                record_type="metar",
                entity_id="CYQX",
                payload={"vis_km": 16.0},
                run_utc="2026-12-24T13:00:00Z",
                release_utc="2026-12-24T13:05:00Z",
                received_utc="2026-12-24T13:06:00Z",
                valid_utc="2026-12-24T13:00:00Z",
                revision="r001",
                units="km",
            )
            self.assertEqual(
                arc.existing_json_keys("eccc-swob", record_type="station_obs"),
                {("station_obs", "CYYT", "2026-12-24T12:00:00Z", "2026-12-24T12:00:00Z")},
            )
            self.assertEqual(
                arc.existing_json_keys("eccc-swob", entity_id="CYQX"),
                {("metar", "CYQX", "2026-12-24T13:00:00Z", "2026-12-24T13:00:00Z")},
            )
            meta_only = arc.list_json_records("eccc-swob", include_data=False)
            self.assertEqual(len(meta_only), 2)
            self.assertTrue(all(r.data is None for r in meta_only))
            with_data = arc.list_json_records("eccc-swob", record_type="station_obs", entity_id="CYYT", include_data=True)
            self.assertEqual(len(with_data), 1)
            self.assertEqual(with_data[0].data, {"temp_c": -2.0})

            # Backward-compatible _read_conn() proxy across 2+ sources.
            with arc._read_conn() as db:
                ro_rows = db.execute("SELECT field, run_utc, valid_utc FROM grid_slices WHERE source = ?", ("hrdps",)).fetchall()
                self.assertEqual(len(ro_rows), 4)
                all_cp = db.execute("SELECT source FROM sync_checkpoints").fetchall()
                self.assertEqual(all_cp, [])

    def test_split_legacy_catalog_dry_run_live_and_rollback(self) -> None:
        ny, nx = 40, 50
        grid_meta_a, _, _ = self._make_large_2d_grid_meta(ny=ny, nx=nx)
        grid_meta_b = {
            "crs": "EPSG:4326",
            "bbox": dict(NL_ISLAND_BBOX),
            "lat_grid": (np.asarray(grid_meta_a["lat_grid"]) + 0.01).tolist(),
            "lon_grid": (np.asarray(grid_meta_a["lon_grid"]) + 0.01).tolist(),
        }

        with NLArchive(self.archive_dir, layout="legacy") as larc:
            # Two runs for hrdps (one superseded, one latest).
            larc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=np.full((ny, nx), 0.7, dtype=np.float32),
                run_utc="2026-12-24T00:00:00Z",
                release_utc="2026-12-24T01:00:00Z",
                received_utc="2026-12-24T01:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="1",
                grid_meta=grid_meta_a,
            )
            larc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=np.full((ny, nx), 0.2, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="1",
                grid_meta=grid_meta_a,
            )
            larc.put_grid_slice(
                source="goes19-abi",
                field="cmi_ch13",
                array=np.full((ny, nx), 260.0, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T12:05:00Z",
                received_utc="2026-12-24T12:06:00Z",
                valid_utc="2026-12-24T12:00:00Z",
                revision="r001",
                units="K",
                grid_meta=grid_meta_b,
            )
            larc.put_json_record(
                source="eccc-swob",
                record_type="station_obs",
                entity_id="CYYT",
                payload={"temp_c": -3.5},
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T12:05:00Z",
                received_utc="2026-12-24T12:06:00Z",
                valid_utc="2026-12-24T12:00:00Z",
                revision="r001",
                units="degC",
            )
            larc.update_sync_checkpoint("hrdps", last_run_utc="2026-12-24T12:00:00Z", status="ok", records_ingested_delta=2)
            larc.update_sync_checkpoint("eccc-swob", status="ok", records_ingested_delta=1)
            # Checkpoint-only source with zero data rows.
            larc.update_sync_checkpoint("aurora", status="idle", cursor={"page": 1})

        legacy_db = self.archive_dir / LEGACY_CATALOG_NAME
        conn = sqlite3.connect(str(legacy_db))
        try:
            orig_grid = {
                (r[0], r[1], r[2], r[3], r[4]): (r[5], r[6], r[7])
                for r in conn.execute(
                    "SELECT source, field, run_utc, valid_utc, revision, record_sha256, superseded, is_latest_for_valid FROM grid_slices"
                ).fetchall()
            }
            orig_json = {
                (r[0], r[1], r[2], r[3]): r[4]
                for r in conn.execute(
                    "SELECT source, record_type, entity_id, valid_utc, record_sha256 FROM json_records"
                ).fetchall()
            }
        finally:
            conn.close()

        blob_digests_before = {
            p.relative_to(self.archive_dir): (p.stat().st_ino, _sha256_file(p))
            for p in (self.archive_dir / "blobs").rglob("*.bin")
        }

        # 1) Dry-run CLI performs zero writes and leaks no paths or filenames.
        out_buf = io.StringIO()
        with local_guard() as (_, blocked):
            with redirect_stdout(out_buf):
                rc = _cli_main(["migrate-per-source", "--archive-dir", str(self.archive_dir), "--dry-run", "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(blocked), 0)
        dry_res = json.loads(out_buf.getvalue())
        self.assertEqual(dry_res["status"], "dry_run")
        self.assertEqual(dry_res["total_grid_slices"], 3)
        self.assertEqual(dry_res["total_json_records"], 1)
        self.assertEqual(dry_res["total_checkpoints"], 3)
        self.assertEqual(dry_res["sources"]["hrdps"]["grid_slices"], 2)
        self.assertEqual(dry_res["sources"]["aurora"]["sync_checkpoints"], 1)
        _assert_no_forbidden_keys_or_paths(dry_res, [str(self.archive_dir), str(Path.home())])
        self.assertTrue(legacy_db.is_file())
        self.assertFalse((self.archive_dir / CATALOGS_DIRNAME).exists())

        # 2) Live migration via CLI splits cleanly, preserves digests & blobs, backs up legacy DB.
        out_buf = io.StringIO()
        with redirect_stdout(out_buf):
            rc = _cli_main(["migrate-per-source", "--archive-dir", str(self.archive_dir), "--json"])
        self.assertEqual(rc, 0)
        mig_res = json.loads(out_buf.getvalue())
        self.assertEqual(mig_res["status"], "migrated")
        self.assertTrue(mig_res["verified"])
        self.assertTrue(mig_res["legacy_backup_created"])
        self.assertEqual(mig_res["total_geometries_copied"], 2)
        _assert_no_forbidden_keys_or_paths(mig_res, [str(self.archive_dir), str(Path.home())])

        self.assertFalse(legacy_db.exists())
        backup_db = self.archive_dir / DEFAULT_LEGACY_BACKUP_NAME
        self.assertTrue(backup_db.is_file())
        self.assertEqual(stat.S_IMODE(backup_db.stat().st_mode), 0o600)

        # Blobs must be untouched (same inode & sha256).
        blob_digests_after = {
            p.relative_to(self.archive_dir): (p.stat().st_ino, _sha256_file(p))
            for p in (self.archive_dir / "blobs").rglob("*.bin")
        }
        self.assertEqual(blob_digests_after, blob_digests_before)

        # Each source DB contains ONLY its own referenced geometry and exact original record_sha256.
        for src in ("hrdps", "goes19-abi"):
            sdb = self.archive_dir / CATALOGS_DIRNAME / f"{src}.sqlite"
            self.assertTrue(sdb.is_file())
            self.assertEqual(stat.S_IMODE(sdb.stat().st_mode), 0o600)
            c = sqlite3.connect(str(sdb))
            try:
                self.assertEqual(c.execute("SELECT COUNT(*) FROM grid_geometries").fetchone()[0], 1)
                for r in c.execute(
                    "SELECT source, field, run_utc, valid_utc, revision, record_sha256, superseded, is_latest_for_valid FROM grid_slices"
                ).fetchall():
                    self.assertEqual((r[5], r[6], r[7]), orig_grid[(r[0], r[1], r[2], r[3], r[4])])
            finally:
                c.close()

        c_swob = sqlite3.connect(str(self.archive_dir / CATALOGS_DIRNAME / "eccc-swob.sqlite"))
        try:
            for r in c_swob.execute(
                "SELECT source, record_type, entity_id, valid_utc, record_sha256 FROM json_records"
            ).fetchall():
                self.assertEqual(r[4], orig_json[(r[0], r[1], r[2], r[3])])
        finally:
            c_swob.close()

        # Verify CLI passes with --check-blobs under immutable read-only mode.
        ver_buf = io.StringIO()
        with local_guard() as (_, blocked):
            with redirect_stdout(ver_buf):
                rc = _cli_main(["verify", "--archive-dir", str(self.archive_dir), "--check-blobs", "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(blocked), 0)
        ver_res = json.loads(ver_buf.getvalue())
        self.assertTrue(ver_res["ok"])
        self.assertEqual(ver_res["catalog_layout"], "per_source")
        self.assertEqual(ver_res["grid_slices_verified"], 3)
        self.assertEqual(ver_res["json_records_verified"], 1)
        _assert_no_forbidden_keys_or_paths(ver_res, [str(self.archive_dir), str(Path.home())])

        # Re-running migration fails cleanly with already_migrated.
        with self.assertRaises(ArchiveValidationError) as ctx_dup:
            split_legacy_catalog(self.archive_dir)
        self.assertEqual(ctx_dup.exception.code, "already_migrated")

        # 3) Tampered legacy catalog rolls back completely, leaving catalog.sqlite untouched.
        tamper_dir = Path(self.tmp.name) / "tamper-legacy"
        with NLArchive(tamper_dir, layout="legacy") as tarc:
            tarc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=np.full((4, 4), 0.3, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="1",
            )
        t_conn = sqlite3.connect(str(tamper_dir / LEGACY_CATALOG_NAME))
        t_conn.execute("UPDATE grid_slices SET units = 'corrupt'")
        t_conn.commit()
        t_conn.close()
        with self.assertRaises(ArchiveIntegrityError):
            split_legacy_catalog(tamper_dir, verify=True)
        self.assertTrue((tamper_dir / LEGACY_CATALOG_NAME).is_file())
        self.assertFalse((tamper_dir / DEFAULT_LEGACY_BACKUP_NAME).exists())
        self.assertFalse((tamper_dir / CATALOGS_DIRNAME).exists())

    def test_verify_integrity_detects_cross_source_row_and_single_db_tamper(self) -> None:
        with NLArchive(self.archive_dir) as arc:
            arc.put_grid_slice(
                source="hrdps",
                field="total_cloud_cover",
                array=np.full((4, 4), 0.1, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="1",
            )
            arc.put_grid_slice(
                source="gefs",
                field="total_cloud_cover",
                array=np.full((4, 4), 0.2, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                revision="r001",
                units="1",
            )
            self.assertTrue(arc.verify_integrity()["ok"])

        # Plant a wrong source inside hrdps.sqlite.
        hrdps_db = self.archive_dir / CATALOGS_DIRNAME / "hrdps.sqlite"
        conn = sqlite3.connect(str(hrdps_db))
        conn.execute("UPDATE grid_slices SET source = 'gefs'")
        conn.commit()
        conn.close()
        with NLArchive(self.archive_dir, read_only=True) as ro:
            with self.assertRaises(ArchiveIntegrityError) as ctx:
                ro.verify_integrity()
            self.assertEqual(ctx.exception.code, "source_mismatch")


if __name__ == "__main__":
    unittest.main()
