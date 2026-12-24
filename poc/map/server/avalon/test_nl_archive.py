"""Offline unit tests for avalon.nl_archive (M7.1.1 / #901)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from avalon.nl_archive import (
    ARCHIVE_SCHEMA_VERSION,
    ArchiveIntegrityError,
    ArchiveReadOnlyError,
    ArchiveValidationError,
    CODEC_BLOSC2_ZSTD,
    CODEC_ZLIB,
    DEFAULT_ARCHIVE_DIR_ENV,
    NLArchive,
    NL_ISLAND_BBOX,
    resolve_archive_dir,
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
        self.assertEqual(stat.S_IMODE((self.archive_dir / "catalog.sqlite").stat().st_mode), 0o600)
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
        conn = sqlite3.connect(str(self.archive_dir / "catalog.sqlite"))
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

        db_path = self.archive_dir / "catalog.sqlite"
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse(db_path.with_name(db_path.name + suffix).exists(), f"Unexpected sidecar {suffix}")

        sha_before = _sha256_file(db_path)
        mtime_before = db_path.stat().st_mtime_ns

        with local_guard() as (opened, blocked):
            with NLArchive(self.archive_dir, read_only=True) as ro:
                rec = ro.get_latest_valid("hrdps", "total_cloud_cover", "2026-12-25T00:00:00Z")
                self.assertIsNotNone(rec)
                summary = ro.coverage_summary(now_utc="2026-12-24T15:00:00Z")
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


if __name__ == "__main__":
    unittest.main()
