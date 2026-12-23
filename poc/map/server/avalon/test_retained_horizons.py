"""Offline unit tests for retained CGVD2013 terrain horizon builder (RC-4 / #889)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sqlite3
import tempfile
import unittest

from poc.map.server.avalon.retained_horizons import (
    DEFAULT_FAR_FIELD_MARGIN_DEG,
    DEFAULT_HRDEM_SOURCE,
    DEFAULT_MRDEM_SOURCE,
    DEFAULT_OVERTURE_SOURCE,
    REQUIRED_VERTICAL_DATUM,
    _wgs84_meters_per_degree,
    build_retained_site_viewing_input,
    build_retained_viewing_direction_payload,
    evaluate_retained_sites_viewing_direction,
)
from poc.map.server.avalon import site_viewing_direction as svd


CUTOFF_UTC = "2026-12-23T21:00:00Z"
FRESH_RECEIPT = "2026-12-22T18:36:00Z"
FRESH_EXPIRES = "2026-12-29T18:35:00Z"
LOCAL_CACHE = Path.home() / ".local" / "state" / "advancedWeather" / "m4-cache.sqlite"
FORBIDDEN_COORD_KEYS = {"lat", "lon", "latitude", "longitude", "coordinates", "bbox", "wgs84Vertices"}


def _make_flat_dem(
    *,
    site: str = "whitbourne",
    kind: str = "hrdem",
    size: int = 21,
    res_m: float = 10.0,
    datum: str = REQUIRED_VERTICAL_DATUM,
    base_elev_m: float = 50.0,
    receipt: str = FRESH_RECEIPT,
    expires: str = FRESH_EXPIRES,
    with_wgs84: bool = False,
    origin_lon: float = -53.500,
    origin_lat: float = 47.400,
    rotation_deg: float = 0.0,
    values: list[list[float | None]] | None = None,
    mask: list[list[int | None]] | None = None,
    nodata: float = -32767.0,
    surface_values: list[list[float | None]] | None = None,
) -> dict:
    half = (size * res_m) / 2.0
    if values is None:
        values = [[base_elev_m for _ in range(size)] for _ in range(size)]

    theta = math.radians(rotation_deg)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    dx = res_m * cos_t
    ry = res_m * sin_t
    rx = res_m * sin_t
    dy = -res_m * cos_t

    entry: dict = {
        "source_key": DEFAULT_HRDEM_SOURCE if kind == "hrdem" else DEFAULT_MRDEM_SOURCE,
        "valid_raw": "2026-12-22T00:00:00+00:00",
        "receipt_raw": receipt,
        "expires_raw": expires,
        "data": {
            "schemaVersion": 1,
            "site": site,
            "source": "NRCan HRDEM 1 m DTM" if kind == "hrdem" else "NRCan MRDEM 30 m DTM",
            "edition": f"synthetic-{kind}-v1",
            "crs": "EPSG:3979",
            "datum": datum,
            "resolutionMetres": res_m,
            "units": "m",
            "width": size,
            "height": size,
            "transform": {
                "x0": -half,
                "dx": dx,
                "rx": rx,
                "y0": half,
                "ry": ry,
                "dy": dy,
            },
            "values": values,
            "nodata": nodata,
            "mask": mask,
            "receipt": receipt,
        },
    }
    if surface_values is not None:
        entry["data"]["surfaceValues"] = surface_values

    if with_wgs84:
        m_lon, m_lat = _wgs84_meters_per_degree(origin_lat)
        vertices: list[list[list[float]]] = []
        # Rotate grid relative to true ENU so grid-north != true-north when rotation_deg != 0.
        for r in range(size + 1):
            row_v: list[list[float]] = []
            # Unrotated local coordinates around grid center.
            gy = (size / 2.0 - r) * res_m
            for c in range(size + 1):
                gx = (c - size / 2.0) * res_m
                # Clockwise rotation by rotation_deg in ENU.
                east = gx * cos_t + gy * sin_t
                north = -gx * sin_t + gy * cos_t
                row_v.append([origin_lon + east / m_lon, origin_lat + north / m_lat])
            vertices.append(row_v)
        entry["data"]["wgs84Vertices"] = vertices
    return entry


def _make_square_building(
    *,
    feature_id: str,
    east_m: float,
    north_m: float,
    half_size_m: float = 5.0,
    height_m: float | None | bool = 15.0,
    is_underground: bool = False,
    origin_lon: float = -53.500,
    origin_lat: float = 47.400,
) -> dict:
    m_lon, m_lat = _wgs84_meters_per_degree(origin_lat)
    corners = [
        (east_m - half_size_m, north_m - half_size_m),
        (east_m + half_size_m, north_m - half_size_m),
        (east_m + half_size_m, north_m + half_size_m),
        (east_m - half_size_m, north_m + half_size_m),
        (east_m - half_size_m, north_m - half_size_m),
    ]
    ring = [[origin_lon + e / m_lon, origin_lat + n / m_lat] for e, n in corners]
    return {
        "type": "Feature",
        "properties": {
            "id": feature_id,
            "height": height_m,
            "isUnderground": is_underground,
        },
        "geometry": {
            "type": "Polygon",
            "coordinates": [ring],
        },
    }


def _make_overture_entry(
    *,
    site: str = "whitbourne",
    features: list[dict],
    receipt: str = FRESH_RECEIPT,
    expires: str = FRESH_EXPIRES,
) -> dict:
    return {
        "source_key": DEFAULT_OVERTURE_SOURCE,
        "valid_raw": "2026-12-22T00:00:00+00:00",
        "receipt_raw": receipt,
        "expires_raw": expires,
        "data": {
            "site": site,
            "schemaVersion": 1,
            "source": "Overture Maps buildings",
            "release": "2026-12-16.0",
            "buildings": {
                "type": "FeatureCollection",
                "features": features,
            },
            "receipt": receipt,
        },
    }


def _write_temp_cache(db_path: Path, entries: list[dict]) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE objects (
                source TEXT,
                key TEXT,
                valid TEXT,
                receipt TEXT,
                expires REAL,
                payload BLOB
            )
            """
        )
        for entry in entries:
            data = entry["data"]
            key_json = json.dumps({
                "field": data["site"],
                "source": entry["source_key"],
            })
            expires_val = entry.get("expires_raw")
            if isinstance(expires_val, str):
                from datetime import datetime

                expires_num = datetime.fromisoformat(expires_val.replace("Z", "+00:00")).timestamp()
            else:
                expires_num = float(expires_val)
            conn.execute(
                "INSERT INTO objects (source, key, valid, receipt, expires, payload) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    entry["source_key"],
                    key_json,
                    entry.get("valid_raw"),
                    entry.get("receipt_raw"),
                    expires_num,
                    json.dumps(data).encode("utf-8"),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _assert_no_forbidden_keys(obj: object, testcase: unittest.TestCase) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            testcase.assertNotIn(k, FORBIDDEN_COORD_KEYS, f"Forbidden key leaked: {k}")
            _assert_no_forbidden_keys(v, testcase)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_forbidden_keys(item, testcase)


class RetainedHorizonsTests(unittest.TestCase):
    def test_flat_cgvd2013_terrain_produces_72_sectors_and_honest_margins(self) -> None:
        dem = _make_flat_dem(size=41, res_m=10.0, base_elev_m=100.0)
        site_payload, diag = build_retained_site_viewing_input(
            "whitbourne",
            hrdem_entry=dem,
            cache_path=False,
            track=[
                {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 43.0},
                {"utc": "2026-12-24T01:00:00Z", "azimuth_deg": 200.0, "altitude_deg": 56.0},
            ],
        )
        self.assertEqual(diag["status"], "available")
        self.assertEqual(diag["vertical_datum"], REQUIRED_VERTICAL_DATUM)
        self.assertEqual(diag["sector_count"], 72)
        self.assertEqual(diag["covered_sector_count"], 72)
        self.assertEqual(diag["masked_sector_count"], 0)
        self.assertEqual(site_payload["access_status"], "unknown")
        self.assertEqual(site_payload["access_disposition"], "unresolved")
        self.assertEqual(len(site_payload["terrain"]["sectors"]), 72)
        for sec in site_payload["terrain"]["sectors"]:
            self.assertTrue(sec["covered"])
            self.assertFalse(sec["masked"])
            self.assertGreaterEqual(sec["margin_deg"], DEFAULT_FAR_FIELD_MARGIN_DEG)
            self.assertLess(sec["elevation_deg"], 0.0)

        res = svd.evaluate_sites_viewing_direction({
            "decision_cutoff_utc": CUTOFF_UTC,
            "observer_datum": REQUIRED_VERTICAL_DATUM,
            "evidence_kind": "retained",
            "sites": [site_payload],
        })
        self.assertEqual(res["sites"][0]["overall_status"], "clear")
        self.assertEqual(res["sites"][0]["access_status"], "unknown")
        self.assertEqual(res["sites"][0]["access_disposition"], "unresolved")
        _assert_no_forbidden_keys({"site": site_payload, "diag": diag, "res": res}, self)

    def test_southern_ridge_blocks_low_target_and_clears_45_deg_target(self) -> None:
        size = 41
        res_m = 10.0
        center = size // 2  # row=20, col=20
        values = [[50.0 for _ in range(size)] for _ in range(size)]
        # Place a steep southern ridge (row 25 = 50 m south, height +30 m -> atan2(28.3, 50) ~ 29.5 deg).
        for c in range(center - 2, center + 3):
            values[center + 5][c] = 80.0
        dem = _make_flat_dem(size=size, res_m=res_m, base_elev_m=50.0, values=values)

        site_low, diag = build_retained_site_viewing_input(
            "whitbourne",
            hrdem_entry=dem,
            cache_path=False,
            track=[
                {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 10.0},
            ],
        )
        self.assertGreater(diag["horizon_max_deg"], 25.0)
        self.assertAlmostEqual(diag["horizon_peak_azimuth_deg"], 182.5, delta=5.0)

        res_low = svd.evaluate_sites_viewing_direction({
            "decision_cutoff_utc": CUTOFF_UTC,
            "observer_datum": REQUIRED_VERTICAL_DATUM,
            "evidence_kind": "retained",
            "sites": [site_low],
        })
        self.assertEqual(res_low["sites"][0]["overall_status"], "obstructed")
        self.assertEqual(res_low["sites"][0]["segments"][0]["cause"], "terrain_ridge")

        site_high, _ = build_retained_site_viewing_input(
            "whitbourne",
            hrdem_entry=dem,
            cache_path=False,
            track=[
                {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 45.0},
            ],
        )
        res_high = svd.evaluate_sites_viewing_direction({
            "decision_cutoff_utc": CUTOFF_UTC,
            "observer_datum": REQUIRED_VERTICAL_DATUM,
            "evidence_kind": "retained",
            "sites": [site_high],
        })
        self.assertEqual(res_high["sites"][0]["overall_status"], "clear")

    def test_wgs84_vertices_produce_true_north_azimuths_under_rotation(self) -> None:
        size = 21
        center = size // 2
        values = [[10.0 for _ in range(size)] for _ in range(size)]
        # Put a ridge at grid-north (row < center, col == center).
        values[center - 5][center] = 60.0
        # Rotate grid 37 deg clockwise (similar to EPSG:3979 over Avalon): grid-north points ~37 deg true.
        dem = _make_flat_dem(
            site="st-johns",
            size=size,
            res_m=10.0,
            values=values,
            with_wgs84=True,
            rotation_deg=37.0,
        )
        _, diag = build_retained_site_viewing_input(
            "st-johns",
            hrdem_entry=dem,
            cache_path=False,
        )
        self.assertIsNotNone(diag["horizon_peak_azimuth_deg"])
        # Peak should be near 37 deg true north clockwise, NOT 0 deg grid north.
        self.assertAlmostEqual(diag["horizon_peak_azimuth_deg"], 37.5, delta=5.0)

    def test_non_cgvd2013_datum_degrades_cleanly_to_unknown(self) -> None:
        bad_dem = _make_flat_dem(datum="CGVD28")
        site_payload, diag = build_retained_site_viewing_input(
            "whitbourne",
            hrdem_entry=bad_dem,
            cache_path=False,
            track=[
                {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 45.0},
            ],
        )
        self.assertEqual(diag["status"], "unavailable")
        self.assertEqual(diag["reason"], "datum_mismatch")
        self.assertIn("datum_mismatch", diag["gaps"])
        self.assertIsNone(site_payload["terrain"])

        res = svd.evaluate_sites_viewing_direction({
            "decision_cutoff_utc": CUTOFF_UTC,
            "observer_datum": REQUIRED_VERTICAL_DATUM,
            "evidence_kind": "retained",
            "sites": [site_payload],
        })
        self.assertEqual(res["sites"][0]["overall_status"], "unknown")
        self.assertEqual(res["sites"][0]["access_status"], "unknown")

    def test_nodata_and_mask_zero_never_treated_as_zero_meters(self) -> None:
        size = 11
        center = size // 2
        values = [[100.0 for _ in range(size)] for _ in range(size)]
        mask = [[1 for _ in range(size)] for _ in range(size)]
        # Mask the entire eastern half so east sectors have zero valid cells.
        for r in range(size):
            for c in range(center + 1, size):
                mask[r][c] = 0
        # Also set one cell directly north to nodata sentinel.
        values[center - 3][center] = -32767.0
        dem = _make_flat_dem(size=size, res_m=10.0, base_elev_m=100.0, values=values, mask=mask)

        site_payload, diag = build_retained_site_viewing_input(
            "whitbourne",
            hrdem_entry=dem,
            cache_path=False,
            track=[
                {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 90.0, "altitude_deg": 30.0},
            ],
        )
        self.assertEqual(diag["status"], "partial")
        self.assertGreater(diag["masked_sector_count"], 0)
        self.assertIn("masked_terrain_sector", diag["gaps"])
        east_sec = next(s for s in site_payload["terrain"]["sectors"] if s["azimuth_min_deg"] == 90.0)
        self.assertFalse(east_sec["covered"])
        self.assertTrue(east_sec["masked"])
        self.assertIsNone(east_sec["elevation_deg"])

        res = svd.evaluate_sites_viewing_direction({
            "decision_cutoff_utc": CUTOFF_UTC,
            "observer_datum": REQUIRED_VERTICAL_DATUM,
            "evidence_kind": "retained",
            "sites": [site_payload],
        })
        self.assertEqual(res["sites"][0]["overall_status"], "unknown")
        self.assertIn("masked_terrain_sector", res["sites"][0]["missing_reasons"])

    def test_masked_observer_cell_degrades_cleanly(self) -> None:
        size = 11
        center = size // 2
        mask = [[1 for _ in range(size)] for _ in range(size)]
        mask[center][center] = 0
        dem = _make_flat_dem(size=size, mask=mask)

        site_payload, diag = build_retained_site_viewing_input(
            "whitbourne",
            hrdem_entry=dem,
            cache_path=False,
        )
        self.assertEqual(diag["status"], "unavailable")
        self.assertEqual(diag["reason"], "observer_cell_masked")
        self.assertIsNone(site_payload["terrain"])

    def test_combined_dem_uses_conservative_adr0001_timestamps(self) -> None:
        hrdem = _make_flat_dem(
            site="st-johns",
            kind="hrdem",
            size=41,
            res_m=1.0,
            receipt="2026-12-22T18:00:00Z",
            expires="2026-12-29T12:00:00Z",
            with_wgs84=True,
        )
        mrdem = _make_flat_dem(
            site="st-johns",
            kind="mrdem",
            size=41,
            res_m=30.0,
            receipt="2026-12-22T19:00:00Z",
            expires="2026-12-28T12:00:00Z",
            with_wgs84=True,
        )
        site_payload, diag = build_retained_site_viewing_input(
            "st-johns",
            hrdem_entry=hrdem,
            mrdem_entry=mrdem,
            cache_path=False,
            track=[
                {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 35.0},
            ],
        )
        self.assertEqual(site_payload["terrain"]["received_utc"], "2026-12-22T19:00:00Z")
        self.assertEqual(site_payload["terrain"]["expires_utc"], "2026-12-28T12:00:00Z")
        self.assertEqual(site_payload["terrain"]["product"], "HRDEM+MRDEM")
        self.assertEqual(diag["sources_used"], [DEFAULT_HRDEM_SOURCE, DEFAULT_MRDEM_SOURCE])

        # Cutoff earlier than latest receipt excludes terrain (ADR 0001 anti-leakage).
        res_early = svd.evaluate_sites_viewing_direction({
            "decision_cutoff_utc": "2026-12-22T18:30:00Z",
            "observer_datum": REQUIRED_VERTICAL_DATUM,
            "evidence_kind": "retained",
            "sites": [site_payload],
        })
        self.assertEqual(res_early["sites"][0]["overall_status"], "unknown")
        self.assertIn("late_terrain_after_cutoff", res_early["sites"][0]["missing_reasons"])

    def test_buildings_skip_underground_and_never_invent_missing_heights(self) -> None:
        dem = _make_flat_dem(size=21, res_m=10.0, base_elev_m=50.0, with_wgs84=True)
        overture = _make_overture_entry(
            features=[
                _make_square_building(feature_id="raw-uuid-tall", east_m=0.0, north_m=30.0, height_m=20.0),
                _make_square_building(feature_id="raw-uuid-missing", east_m=20.0, north_m=0.0, height_m=None),
                _make_square_building(feature_id="raw-uuid-bool", east_m=-20.0, north_m=0.0, height_m=True),
                _make_square_building(feature_id="raw-uuid-zero", east_m=0.0, north_m=-20.0, height_m=0.0),
                _make_square_building(feature_id="raw-uuid-ug", east_m=30.0, north_m=30.0, height_m=40.0, is_underground=True),
                _make_square_building(feature_id="raw-uuid-far", east_m=500.0, north_m=0.0, height_m=25.0),
            ],
        )
        site_payload, diag = build_retained_site_viewing_input(
            "whitbourne",
            hrdem_entry=dem,
            overture_entry=overture,
            cache_path=False,
            track=[
                {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 0.0, "altitude_deg": 15.0},
            ],
        )
        bs = diag["buildings"]
        self.assertEqual(bs["total_footprints"], 5)
        self.assertEqual(bs["with_height_count"], 2)
        self.assertEqual(bs["missing_height_count"], 3)
        self.assertEqual(bs["underground_skipped"], 1)
        self.assertEqual(bs["outside_dem_count"], 1)
        self.assertEqual(bs["obstacles_kept"], 1)
        self.assertTrue(site_payload["buildings"]["covered"])
        obs = site_payload["buildings"]["obstacles"][0]
        self.assertTrue(obs["obstacle_id"].startswith("overture-"))
        self.assertNotIn("raw-uuid-tall", json.dumps(site_payload))

        # Tall north building blocks low northern target (~15 deg vs ~36 deg roof angle).
        res = svd.evaluate_sites_viewing_direction({
            "decision_cutoff_utc": CUTOFF_UTC,
            "observer_datum": REQUIRED_VERTICAL_DATUM,
            "evidence_kind": "retained",
            "sites": [site_payload],
        })
        self.assertEqual(res["sites"][0]["overall_status"], "obstructed")
        self.assertEqual(res["sites"][0]["segments"][0]["cause"], "building_obstacle")

    def test_buildings_all_missing_heights_marks_layer_uncovered(self) -> None:
        dem = _make_flat_dem(size=21, res_m=10.0, base_elev_m=50.0, with_wgs84=True)
        overture = _make_overture_entry(
            features=[
                _make_square_building(feature_id="no-h-1", east_m=0.0, north_m=30.0, height_m=None),
            ],
        )
        site_payload, diag = build_retained_site_viewing_input(
            "whitbourne",
            hrdem_entry=dem,
            overture_entry=overture,
            cache_path=False,
        )
        self.assertFalse(site_payload["buildings"]["covered"])
        self.assertEqual(site_payload["buildings"]["obstacles"], [])
        self.assertEqual(diag["buildings"]["with_height_count"], 0)
        self.assertEqual(diag["buildings"]["missing_height_count"], 1)

    def test_temp_sqlite_readonly_immutable_and_failure_degradation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "m4-cache.sqlite"
            dem = _make_flat_dem(site="whitbourne", size=41, res_m=10.0, with_wgs84=True)
            overture = _make_overture_entry(
                site="whitbourne",
                features=[_make_square_building(feature_id="b1", east_m=0.0, north_m=40.0, height_m=10.0)],
            )
            _write_temp_cache(db_path, [dem, overture])
            sha_before = hashlib.sha256(db_path.read_bytes()).hexdigest()

            result, diags = evaluate_retained_sites_viewing_direction(
                ["whitbourne", "missing-site"],
                decision_cutoff_utc=CUTOFF_UTC,
                cache_path=db_path,
                tracks_by_site={
                    "whitbourne": [
                        {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 43.0},
                    ],
                    "missing-site": [
                        {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 43.0},
                    ],
                },
            )
            sha_after = hashlib.sha256(db_path.read_bytes()).hexdigest()
            self.assertEqual(sha_before, sha_after)
            self.assertFalse((Path(tmp) / "m4-cache.sqlite-wal").exists())
            self.assertFalse((Path(tmp) / "m4-cache.sqlite-shm").exists())

            by_id = {s["site_id"]: s for s in result["sites"]}
            self.assertEqual(by_id["whitbourne"]["overall_status"], "clear")
            self.assertEqual(by_id["whitbourne"]["access_status"], "unknown")
            self.assertEqual(by_id["missing-site"]["overall_status"], "unknown")
            self.assertEqual(diags["missing-site"]["status"], "unavailable")

            # Ensure local temp filesystem path never leaks.
            blob = json.dumps({"result": result, "diags": diags})
            self.assertNotIn(str(db_path), blob)
            self.assertNotIn("m4-cache.sqlite", blob)

            # Missing DB degrades cleanly.
            missing_sp, missing_d = build_retained_site_viewing_input(
                "whitbourne",
                cache_path=Path(tmp) / "does-not-exist.sqlite",
            )
            self.assertIsNone(missing_sp["terrain"])
            self.assertEqual(missing_d["status"], "unavailable")

            # Corrupt JSON payload degrades cleanly.
            corrupt_db = Path(tmp) / "corrupt.sqlite"
            conn = sqlite3.connect(str(corrupt_db))
            conn.execute(
                "CREATE TABLE objects (source TEXT, key TEXT, valid TEXT, receipt TEXT, expires REAL, payload BLOB)"
            )
            conn.execute(
                "INSERT INTO objects VALUES (?, ?, ?, ?, ?, ?)",
                (DEFAULT_HRDEM_SOURCE, json.dumps({"field": "whitbourne"}), None, FRESH_RECEIPT, 1900000000.0, b"{bad json"),
            )
            conn.commit()
            conn.close()
            c_sp, c_d = build_retained_site_viewing_input("whitbourne", cache_path=corrupt_db)
            self.assertIsNone(c_sp["terrain"])
            self.assertEqual(c_d["excluded_layers"][DEFAULT_HRDEM_SOURCE], "corrupt_cache_payload")

    def test_lazy_wrappers_on_site_viewing_direction_and_validation(self) -> None:
        dem = _make_flat_dem(size=41, res_m=10.0)
        sp, diag = svd.build_retained_site_viewing_input("whitbourne", hrdem_entry=dem, cache_path=False)
        self.assertEqual(diag["status"], "available")
        self.assertEqual(sp["observer_datum"], REQUIRED_VERTICAL_DATUM)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "cache.sqlite"
            _write_temp_cache(db_path, [dem])
            payload, p_diags = svd.build_retained_viewing_direction_payload(
                ["whitbourne"],
                decision_cutoff_utc=CUTOFF_UTC,
                cache_path=db_path,
                tracks_by_site={"whitbourne": [{"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 40.0}]},
            )
            self.assertEqual(p_diags["whitbourne"]["status"], "available")
            self.assertEqual(payload["evidence_kind"], "retained")
            res, _ = svd.evaluate_retained_sites_viewing_direction(
                ["whitbourne"],
                decision_cutoff_utc=CUTOFF_UTC,
                cache_path=db_path,
                tracks_by_site={"whitbourne": [{"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 40.0}]},
            )
            self.assertEqual(res["sites"][0]["overall_status"], "clear")

        with self.assertRaises(ValueError):
            build_retained_site_viewing_input("whitbourne", hrdem_entry=dem, cache_path=False, far_field_margin_deg=-1.0)
        with self.assertRaises(ValueError):
            build_retained_site_viewing_input("whitbourne", hrdem_entry=dem, cache_path=False, sector_width_deg=7.0)
        with self.assertRaises(ValueError):
            build_retained_site_viewing_input("whitbourne", hrdem_entry=dem, cache_path=False, access_status="magic")
        with self.assertRaises(ValueError):
            build_retained_site_viewing_input("whitbourne", hrdem_entry=dem, cache_path=False, max_obstacles=-1)

    @unittest.skipUnless(LOCAL_CACHE.is_file(), "Optional local immutable m4-cache.sqlite smoke test")
    def test_local_retained_cache_clears_saturn_jupiter_without_mutation(self) -> None:
        stat_before = LOCAL_CACHE.stat()
        result, diags = evaluate_retained_sites_viewing_direction(
            ["st-johns", "whitbourne"],
            decision_cutoff_utc=CUTOFF_UTC,
            access_by_site={
                "st-johns": {"access_status": "verified_open", "access_disposition": "eligible"},
            },
            tracks_by_site={
                "st-johns": [
                    {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 43.0},
                    {"utc": "2026-12-24T01:00:00Z", "azimuth_deg": 200.0, "altitude_deg": 56.0},
                ],
                "whitbourne": [
                    {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 43.0},
                    {"utc": "2026-12-24T01:00:00Z", "azimuth_deg": 200.0, "altitude_deg": 56.0},
                ],
            },
            target="Saturn @ 43 deg / Jupiter @ 56 deg",
        )
        stat_after = LOCAL_CACHE.stat()
        self.assertEqual(stat_before.st_size, stat_after.st_size)
        self.assertEqual(stat_before.st_mtime_ns, stat_after.st_mtime_ns)

        by_id = {s["site_id"]: s for s in result["sites"]}
        self.assertEqual(by_id["st-johns"]["overall_status"], "clear")
        self.assertEqual(by_id["st-johns"]["access_status"], "verified_open")
        self.assertEqual(by_id["whitbourne"]["overall_status"], "clear")
        self.assertEqual(by_id["whitbourne"]["access_status"], "unknown")
        self.assertEqual(by_id["whitbourne"]["access_disposition"], "unresolved")

        for sid in ("st-johns", "whitbourne"):
            d = diags[sid]
            self.assertEqual(d["status"], "available")
            self.assertEqual(d["vertical_datum"], REQUIRED_VERTICAL_DATUM)
            self.assertEqual(d["sector_count"], 72)
            self.assertEqual(d["masked_sector_count"], 0)
            self.assertEqual(d["sources_used"], [DEFAULT_HRDEM_SOURCE, DEFAULT_MRDEM_SOURCE, DEFAULT_OVERTURE_SOURCE])

        blob = json.dumps({"result": result, "diags": diags})
        self.assertNotIn("m4-cache.sqlite", blob)
        self.assertNotIn(str(Path.home()), blob)
        _assert_no_forbidden_keys({"result": result, "diags": diags}, self)


if __name__ == "__main__":
    unittest.main()
