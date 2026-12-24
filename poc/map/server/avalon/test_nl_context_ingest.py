"""100% offline unit tests for avalon.nl_context_ingest (M7.2.2 / #904)."""

from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from avalon.nl_archive import NLArchive
from avalon.nl_context_ingest import (
    CONTEXT_INGEST_VERSION,
    EARTHDATA_TOKEN_ENV,
    HORIZONS_SOURCE,
    HRDEM_SOURCE,
    MODIS_SNOW_SOURCE,
    MRDEM_SOURCE,
    NL_ANCHORS,
    OVATION_SOURCE,
    OVERTURE_SOURCE,
    PRIVATE_NO_REDIST_RIGHTS_TAG,
    STJ_SOURCE,
    VIIRS_SOURCE,
    build_nl_horizons_url,
    cache_on_demand_hrdem_site,
    cache_on_demand_overture_site,
    compute_island_horizon,
    ContextIngestError,
    ingest_horizons_table,
    ingest_modis_snow_metadata,
    ingest_mrdem_tile,
    ingest_ovation_snapshot,
    ingest_stj_records,
    ingest_viirs_metadata,
    load_anchor_ephemeris,
    load_latest_ovation,
    load_stj_series,
    main as cli_main,
    nearest_nl_anchor,
    parse_stj_hourly_records,
    sync_once,
)
from avalon.provider_cache_policy import FORBIDDEN_COORDINATE_KEYS
from avalon.site_viewing_direction import evaluate_sites_viewing_direction
from avalon.v4_replay import local_guard


def _assert_privacy_safe(obj: object, forbidden_paths: list[str], path: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k.lower() not in FORBIDDEN_COORDINATE_KEYS, f"Forbidden key leaked at {path}{k}"
            _assert_privacy_safe(v, forbidden_paths, f"{path}{k}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_privacy_safe(item, forbidden_paths, f"{path}[{idx}].")
    elif isinstance(obj, str):
        for fp in forbidden_paths:
            if fp:
                assert fp not in obj, f"Local path leaked at {path}: {fp}"
        for token in (".sqlite", "catalogs/"):
            assert token not in obj, f"DB filename leaked at {path}"


def _make_horizons_doc(
    anchor_id: str,
    target_id: str,
    rows: list[tuple[str, str, str, str, str]],
    *,
    start_hdr: str = "2026-Jun-01 00:00:00.0000",
    stop_hdr: str = "2026-Jun-01 02:00:00.0000",
) -> dict:
    naif_map = {
        "sun": ("10", "Sun"),
        "moon": ("301", "Moon"),
        "jupiter": ("599", "Jupiter"),
        "saturn": ("699", "Saturn"),
        "mars": ("499", "Mars"),
        "venus": ("299", "Venus"),
    }
    naif, name = naif_map[target_id]
    site = NL_ANCHORS[anchor_id]
    lon_e = site.longitude_deg % 360.0
    alt_km = site.height_m / 1000.0
    lines = [
        f"Target body name: {name} ({naif}) {{source: DE441}}",
        f"Center geodetic : {lon_e:.4f}, {site.latitude_deg:.4f}, {alt_km:.3f}",
        "Atmos refraction: NO (AIRLESS)",
        f"Start time      : A.D. {start_hdr} UT",
        f"Stop  time      : A.D. {stop_hdr} UT",
        "Step-size       : 60 minutes",
        "EOP file        : eop.dat",
        "Date__(UT)__HR:MN, , , Azi_(a-app), Elev_(a-app), APmag, Illu%",
        "$$SOE",
    ]
    for ts_str, az, alt, mag, illu in rows:
        lines.append(f" {ts_str}, , , {az}, {alt}, {mag}, {illu}")
    lines.append("$$EOE")
    return {
        "signature": {"source": "NASA/JPL Horizons API", "version": "1.3"},
        "result": "\n".join(lines),
    }


def _make_synthetic_dem(
    center_lat: float,
    center_lon: float,
    *,
    size: int = 21,
    step_lat: float = 0.00027,
    step_lon: float = 0.00040,
    base_elev: float = 20.0,
    north_ridge_m: float = 0.0,
) -> tuple[np.ndarray, dict]:
    half = size // 2
    lat_axis = center_lat + (np.arange(size, dtype=np.float64) - half) * step_lat
    lon_axis = center_lon + (np.arange(size, dtype=np.float64) - half) * step_lon
    arr = np.full((size, size), base_elev, dtype=np.float32)
    if north_ridge_m > 0.0:
        # Place ridge directly north (higher latitude rows) spanning central columns.
        arr[half + 3 : half + 7, half - 2 : half + 3] = base_elev + north_ridge_m
    grid_meta = {
        "crs": "EPSG:4326",
        "lat_axis": lat_axis.tolist(),
        "lon_axis": lon_axis.tolist(),
    }
    return arr, grid_meta


class TestNLContextIngest(unittest.TestCase):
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
        self.forbidden_paths = [self.tmp.name, str(self.archive_dir)]

    def tearDown(self) -> None:
        self._audit_active = False
        self.assertEqual(self._blocked_net, [], f"Network attempts detected: {self._blocked_net}")
        self.tmp.cleanup()

    def test_regional_anchor_lookup_and_url_builder(self) -> None:
        expected = {
            "st-johns",
            "whitbourne",
            "terra-nova",
            "gander",
            "grand-falls",
            "corner-brook",
            "st-anthony",
        }
        self.assertEqual(set(NL_ANCHORS.keys()), expected)

        near_cb = nearest_nl_anchor(48.94, -57.93)
        self.assertEqual(near_cb["anchor_id"], "corner-brook")
        self.assertTrue(near_cb["within_nl_island_bbox"])
        self.assertLess(near_cb["distance_km"], 5.0)
        _assert_privacy_safe(near_cb, self.forbidden_paths)

        near_sj = nearest_nl_anchor(47.58, -52.73)
        self.assertEqual(near_sj["anchor_id"], "st-johns")
        self.assertTrue(near_sj["within_nl_island_bbox"])
        _assert_privacy_safe(near_sj, self.forbidden_paths)

        near_sa = nearest_nl_anchor(51.40, -55.60)
        self.assertEqual(near_sa["anchor_id"], "st-anthony")

        # Point outside Island bbox is flagged honestly.
        outside = nearest_nl_anchor(44.65, -63.57)
        self.assertFalse(outside["within_nl_island_bbox"])

        with self.assertRaises(ContextIngestError):
            nearest_nl_anchor(float("nan"), -52.71)

        url = build_nl_horizons_url(
            "jupiter",
            "corner-brook",
            datetime(2025, 12, 24, 0, 0, tzinfo=timezone.utc),
            datetime(2027, 12, 24, 0, 0, tzinfo=timezone.utc),
        )
        self.assertIn("ssd.jpl.nasa.gov/api/horizons.api", url)
        self.assertIn("599", url)
        self.assertIn("AIRLESS", url)

    def test_horizons_ingest_load_gaps_and_cutoff(self) -> None:
        doc_v1 = _make_horizons_doc(
            "corner-brook",
            "jupiter",
            [
                ("2026-Jun-01 00:00", "180.5", "32.1", "-2.10", "99.5"),
                ("2026-Jun-01 01:00", "n.a.", "n.a.", "n.a.", "n.a."),
                ("2026-Jun-01 02:00", "210.0", "25.4", "-2.10", "99.5"),
            ],
        )
        doc_v2_late = _make_horizons_doc(
            "corner-brook",
            "jupiter",
            [
                ("2026-Jun-01 00:00", "180.5", "32.1", "-2.10", "99.5"),
                ("2026-Jun-01 01:00", "195.0", "30.0", "-2.10", "99.5"),
                ("2026-Jun-01 02:00", "210.0", "25.4", "-2.10", "99.5"),
            ],
        )

        with NLArchive(self.archive_dir) as arc:
            r1 = ingest_horizons_table(
                arc,
                doc_v1,
                anchor_id="corner-brook",
                target_id="jupiter",
                received_utc="2026-05-01T12:00:00Z",
                revision="v1",
            )
            self.assertEqual(r1["row_count"], 2)
            self.assertEqual(r1["missing_row_count"], 1)
            self.assertEqual(r1["tier"], "live")

            # Late revision arrives after cutoff.
            ingest_horizons_table(
                arc,
                doc_v2_late,
                anchor_id="corner-brook",
                target_id="jupiter",
                received_utc="2026-05-15T12:00:00Z",
                revision="v2",
            )

            # Query at earlier cutoff must NOT see late v2 fill.
            early = load_anchor_ephemeris(
                arc,
                "corner-brook",
                "jupiter",
                "2026-06-01T00:00:00Z",
                "2026-06-01T02:00:00Z",
                decision_cutoff_utc="2026-05-05T00:00:00Z",
            )
            self.assertEqual(early["row_count"], 2)
            self.assertEqual(early["missing_rows"], ["2026-06-01T01:00:00Z"])
            self.assertFalse(early["interpolation_across_gaps"])
            _assert_privacy_safe(early, self.forbidden_paths)

            # Query after v2 receipt merges v2 cleanly.
            after = load_anchor_ephemeris(
                arc,
                "corner-brook",
                "jupiter",
                "2026-06-01T00:00:00Z",
                "2026-06-01T02:00:00Z",
                decision_cutoff_utc="2026-05-20T00:00:00Z",
            )
            self.assertEqual(after["row_count"], 3)
            self.assertEqual(after["missing_rows"], [])

            # Mismatched anchor coordinates must be rejected.
            bad_doc = _make_horizons_doc("st-johns", "jupiter", [("2026-Jun-01 00:00", "180.0", "20.0", "-2.0", "99.0")])
            with self.assertRaises(ContextIngestError) as ctx:
                ingest_horizons_table(
                    arc,
                    bad_doc,
                    anchor_id="corner-brook",
                    target_id="jupiter",
                    received_utc="2026-05-01T12:00:00Z",
                )
            self.assertEqual(ctx.exception.code, "horizons_site_mismatch")

    def test_mrdem_horizon_flat_vs_ridge_and_viewing_direction(self) -> None:
        c_lat, c_lon = 48.95, -55.66  # near Grand Falls
        flat_arr, gmeta = _make_synthetic_dem(c_lat, c_lon, size=41, base_elev=20.0, north_ridge_m=0.0)
        ridge_arr, _ = _make_synthetic_dem(c_lat, c_lon, size=41, base_elev=20.0, north_ridge_m=60.0)
        rec_utc = "2026-12-20T12:00:00Z"

        with NLArchive(self.archive_dir) as arc:
            # Non-CGVD2013 datum must be rejected strictly.
            with self.assertRaises(ContextIngestError) as ctx:
                ingest_mrdem_tile(
                    arc,
                    tile_id="bad-datum",
                    dtm_array=flat_arr,
                    grid_meta=gmeta,
                    received_utc=rec_utc,
                    vertical_datum="CGVD28",
                )
            self.assertEqual(ctx.exception.code, "datum_mismatch")

            ingest_mrdem_tile(
                arc,
                tile_id="central-flat",
                dtm_array=flat_arr,
                grid_meta=gmeta,
                received_utc=rec_utc,
            )

        with NLArchive(self.archive_dir, read_only=True) as arc_ro:
            with local_guard():
                flat_site, flat_diag = compute_island_horizon(
                    arc_ro,
                    c_lat,
                    c_lon,
                    site_id="gf-flat",
                    far_field_margin_deg=2.5,
                    now_utc="2026-12-24T00:00:00Z",
                    track=[
                        {"utc": "2026-12-24T02:00:00Z", "azimuth_deg": 0.0, "altitude_deg": 10.0},
                        {"utc": "2026-12-24T03:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 10.0},
                    ],
                )
        self.assertEqual(flat_diag["resolution"], "mrdem-30m")
        self.assertFalse(flat_diag["hrdem_upgraded"])
        self.assertEqual(flat_site["access_status"], "unknown")
        self.assertEqual(flat_site["access_disposition"], "unresolved")
        self.assertEqual(len(flat_site["terrain"]["sectors"]), 72)
        _assert_privacy_safe(flat_site, self.forbidden_paths)
        _assert_privacy_safe(flat_diag, self.forbidden_paths)

        # Evaluate directly with site_viewing_direction.evaluate_sites_viewing_direction().
        eval_flat = evaluate_sites_viewing_direction({
            "decision_cutoff_utc": "2026-12-24T00:00:00Z",
            "observer_datum": "CGVD2013",
            "evidence_kind": "retained",
            "sites": [flat_site],
        })
        self.assertEqual(eval_flat["sites"][0]["access_status"], "unknown")
        self.assertEqual(eval_flat["sites"][0]["overall_status"], "clear")
        _assert_privacy_safe(eval_flat, self.forbidden_paths)

        # Now test ridge to the north in a separate archive dir.
        ridge_dir = Path(self.tmp.name) / "nl-ridge"
        with NLArchive(ridge_dir) as arc_r:
            ingest_mrdem_tile(
                arc_r,
                tile_id="central-ridge",
                dtm_array=ridge_arr,
                grid_meta=gmeta,
                received_utc=rec_utc,
            )
            ridge_site, ridge_diag = compute_island_horizon(
                arc_r,
                c_lat,
                c_lon,
                site_id="gf-ridge",
                far_field_margin_deg=2.0,
                now_utc="2026-12-24T00:00:00Z",
                track=[
                    {"utc": "2026-12-24T02:00:00Z", "azimuth_deg": 0.0, "altitude_deg": 8.0},
                    {"utc": "2026-12-24T03:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 8.0},
                ],
            )
        north_sec = next(s for s in ridge_site["terrain"]["sectors"] if s["azimuth_min_deg"] == 0.0)
        south_sec = next(s for s in ridge_site["terrain"]["sectors"] if s["azimuth_min_deg"] == 180.0)
        self.assertGreater(north_sec["elevation_deg"], south_sec["elevation_deg"] + 15.0)
        self.assertGreater(ridge_diag["horizon_max_deg"], flat_diag["horizon_max_deg"] + 15.0)

        eval_ridge = evaluate_sites_viewing_direction({
            "decision_cutoff_utc": "2026-12-24T00:00:00Z",
            "observer_datum": "CGVD2013",
            "evidence_kind": "retained",
            "sites": [ridge_site],
        })
        # North point at 8 deg is blocked by the ridge!
        self.assertGreater(eval_ridge["sites"][0]["duration_totals_seconds"]["obstructed"], 0.0)

    def test_mrdem_masked_observer_cell_and_hrdem_overture_upgrade(self) -> None:
        c_lat, c_lon = 47.56, -52.71
        m_arr, m_meta = _make_synthetic_dem(c_lat, c_lon, size=21, base_elev=15.0)
        masked_arr = m_arr.copy()
        masked_arr[10, 10] = np.nan

        with NLArchive(self.archive_dir) as arc:
            ingest_mrdem_tile(
                arc,
                tile_id="avalon-masked",
                dtm_array=masked_arr,
                grid_meta=m_meta,
                received_utc="2026-12-20T00:00:00Z",
            )
            site_m, diag_m = compute_island_horizon(
                arc, c_lat, c_lon, site_id="masked-pt", now_utc="2026-12-24T00:00:00Z"
            )
            self.assertIsNone(site_m["terrain"])
            self.assertEqual(diag_m["reason"], "observer_cell_masked")
            self.assertEqual(diag_m["resolution"], "unavailable")

        # Test automatic HRDEM 1 m + Overture upgrade (and ADR 0001 late-cutoff isolation!).
        upg_dir = Path(self.tmp.name) / "nl-upgrade"
        h_arr, h_meta = _make_synthetic_dem(
            c_lat, c_lon, size=21, step_lat=0.00001, step_lon=0.000015, base_elev=18.0
        )
        # Small 12 m building with height + one building missing height (must NOT invent height!)
        overture_fc = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"id": "b1", "height": 12.0},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[
                            [c_lon - 0.00008, c_lat + 0.00025],
                            [c_lon + 0.00008, c_lat + 0.00025],
                            [c_lon + 0.00008, c_lat + 0.00032],
                            [c_lon - 0.00008, c_lat + 0.00032],
                            [c_lon - 0.00008, c_lat + 0.00025],
                        ]],
                    },
                },
                {
                    "type": "Feature",
                    "properties": {"id": "b-no-height"},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[
                            [c_lon + 0.00020, c_lat + 0.00010],
                            [c_lon + 0.00030, c_lat + 0.00010],
                            [c_lon + 0.00030, c_lat + 0.00015],
                            [c_lon + 0.00020, c_lat + 0.00015],
                            [c_lon + 0.00020, c_lat + 0.00010],
                        ]],
                    },
                },
            ],
        }
        with NLArchive(upg_dir) as arc_u:
            ingest_mrdem_tile(
                arc_u, tile_id="avalon-base", dtm_array=m_arr, grid_meta=m_meta, received_utc="2026-12-20T00:00:00Z"
            )
            cache_on_demand_hrdem_site(
                arc_u,
                site_id="pilot-site",
                dtm_array=h_arr,
                surface_array=h_arr + 4.0,
                grid_meta=h_meta,
                received_utc="2026-12-22T00:00:00Z",
            )
            cache_on_demand_overture_site(
                arc_u,
                site_id="pilot-site",
                buildings_geojson=overture_fc,
                release="2026-11-18.0",
                received_utc="2026-12-22T00:00:00Z",
            )

            # Before HRDEM receipt -> stays MRDEM 30 m!
            _, diag_before = compute_island_horizon(
                arc_u,
                c_lat,
                c_lon,
                site_id="pilot-site",
                decision_cutoff_utc="2026-12-21T00:00:00Z",
                now_utc="2026-12-21T00:00:00Z",
            )
            self.assertEqual(diag_before["resolution"], "mrdem-30m")
            self.assertFalse(diag_before["hrdem_upgraded"])
            self.assertFalse(diag_before["overture_attached"])

            # After HRDEM + Overture receipt -> auto-upgrades!
            site_after, diag_after = compute_island_horizon(
                arc_u,
                c_lat,
                c_lon,
                site_id="pilot-site",
                decision_cutoff_utc="2026-12-24T00:00:00Z",
                now_utc="2026-12-24T00:00:00Z",
            )
            self.assertEqual(diag_after["resolution"], "hrdem-1m")
            self.assertTrue(diag_after["hrdem_upgraded"])
            self.assertTrue(diag_after["overture_attached"])
            self.assertEqual(diag_after["terrain_tier"], "hrdem-1m+overture")
            self.assertEqual(diag_after["buildings"]["missing_height_count"], 1)
            self.assertEqual(diag_after["buildings"]["obstacles_kept"], 1)
            self.assertEqual(site_after["access_status"], "unknown")
            _assert_privacy_safe(site_after, self.forbidden_paths)
            _assert_privacy_safe(diag_after, self.forbidden_paths)

    def test_stj_sentinels_and_private_licence(self) -> None:
        iaga_text = "\n".join([
            " # Synthetic STJ test fixture",
            "DATE       TIME         DOY     STJX      STJY      STJZ      STJF   |",
            "2026-11-01 00:00:00.000 305   18200.5   99999.0   48900.2   52100.0",
            "2026-11-01 01:00:00.000 305       0.0   88888.0   -999.0       NaN",
            "2026-11-01 02:00:00.000 305   18210.0   -4500.0   999.9    n/a",
        ])
        parsed = parse_stj_hourly_records(iaga_text)
        self.assertEqual(parsed["row_count"], 3)
        # 6 sentinels: 99999.0, 88888.0, -999.0, NaN, 999.9, n/a
        self.assertEqual(parsed["missing_sentinel_count"], 6)
        # Quiet field 0.0 is preserved, NOT turned into None!
        self.assertEqual(parsed["rows"][1]["components_nT"]["STJX"], 0.0)
        self.assertIsNone(parsed["rows"][0]["components_nT"]["STJY"])
        self.assertIsNone(parsed["rows"][1]["components_nT"]["STJZ"])
        self.assertIsNone(parsed["rows"][2]["components_nT"]["STJZ"])
        self.assertIsNone(parsed["rows"][2]["components_nT"]["STJF"])

        with NLArchive(self.archive_dir) as arc:
            out = ingest_stj_records(arc, iaga_text, received_utc="2026-11-02T00:00:00Z")
            self.assertTrue(out["private_non_redistributed"])
            series = load_stj_series(arc, "2026-11-01T00:00:00Z", "2026-11-01T02:00:00Z", now_utc="2026-11-02T00:00:00Z")
            self.assertEqual(series["row_count"], 3)
            self.assertTrue(series["private_non_redistributed"])
            self.assertEqual(series["rights_tag"], PRIVATE_NO_REDIST_RIGHTS_TAG)
            self.assertIn("private-local-non-redistributed", series["licence"])
            _assert_privacy_safe(series, self.forbidden_paths)

    def test_ovation_fresh_vs_expired_and_native_zero(self) -> None:
        sj_lon_e = int(round(NL_ANCHORS["st-johns"].longitude_deg % 360.0))
        sj_lat = int(round(NL_ANCHORS["st-johns"].latitude_deg))
        doc = {
            "Observation Time": "2026-12-24T01:00:00Z",
            "Forecast Time": "2026-12-24T01:30:00Z",
            "coordinates": [
                [sj_lon_e, sj_lat, 0],     # native zero (distinct from missing!)
                [sj_lon_e, 55, 28],        # northern sky 52-57N
            ],
        }
        with NLArchive(self.archive_dir) as arc:
            ing = ingest_ovation_snapshot(arc, doc, received_utc="2026-12-24T01:05:00Z")
            self.assertEqual(ing["expires_utc"], "2026-12-24T02:00:00Z")
            self.assertEqual(ing["tier"], "live")

            fresh = load_latest_ovation(arc, now_utc="2026-12-24T01:45:00Z", mode="live")
            self.assertIsNotNone(fresh)
            assert fresh is not None
            sj_meta = fresh["snapshot"]["anchors"]["st-johns"]
            self.assertEqual(sj_meta["overhead"]["ovation_probability_pct"], 0.0)
            self.assertEqual(sj_meta["overhead"]["value_status"], "native_zero")
            self.assertTrue(sj_meta["overhead"]["available"])
            self.assertEqual(sj_meta["northern_sky_52_57n"]["ovation_probability_pct"], 28.0)
            self.assertFalse(fresh["snapshot"]["historical_backfill_available"])
            # Missing cell (corner-brook overhead not in grid) stays unavailable/None.
            cb_meta = fresh["snapshot"]["anchors"]["corner-brook"]
            self.assertIsNone(cb_meta["overhead"]["ovation_probability_pct"])
            self.assertFalse(cb_meta["overhead"]["available"])
            _assert_privacy_safe(fresh, self.forbidden_paths)

            # After expiry (02:05Z > 02:00Z), mode="live" must NOT serve it!
            self.assertIsNone(load_latest_ovation(arc, now_utc="2026-12-24T02:05:00Z", mode="live"))
            # Historical replay still exposes it with is_expired=True.
            expired = load_latest_ovation(arc, now_utc="2026-12-24T02:05:00Z", mode="historical_replay")
            self.assertIsNotNone(expired)
            assert expired is not None
            self.assertTrue(expired["is_expired"])

    def test_viirs_and_modis_metadata_and_resumable_sync_once(self) -> None:
        with NLArchive(self.archive_dir) as arc:
            v_out = ingest_viirs_metadata(
                arc,
                {
                    "granule_id": "VNP46A2.A2026355.h13v04.002",
                    "radiance_mean": 4.25,
                    "cloud_masked_fraction": 0.35,
                    "snow_flag": "snow_free",
                    "retrieval_age_days": 3,
                },
                tile_id="h13v04",
                valid_utc="2026-12-21T00:00:00Z",
                received_utc="2026-12-23T00:00:00Z",
            )
            self.assertTrue(v_out["gap_filled"])

            m_out = ingest_modis_snow_metadata(
                arc,
                {
                    "version": "061",
                    "snow_cover_pct": None,
                    "cloud_obscured_pct": 85.0,
                },
                valid_utc="2026-12-10T00:00:00Z",
                received_utc="2026-12-23T00:00:00Z",
            )
            self.assertIsNone(m_out["snow_cover_pct"])
            self.assertTrue(any("v061" in w for w in m_out["warnings"]))

            # Test resumable sync_once(): first run fails one pair, second run skips completed pair.
            calls: list[str] = []

            def _flaky_horizons(a_id: str, t_id: str, s_dt: datetime, e_dt: datetime):
                key = f"{a_id}:{t_id}"
                calls.append(key)
                if key == "st-johns:moon" and calls.count(key) == 1:
                    raise RuntimeError("transient synthetic failure")
                return _make_horizons_doc(
                    a_id,
                    t_id,
                    [("2026-Jun-01 00:00", "180.0", "25.0", "-1.0", "95.0")],
                    start_hdr="2026-Jun-01 00:00:00.0000",
                    stop_hdr="2026-Jun-01 01:00:00.0000",
                ), None

            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop(EARTHDATA_TOKEN_ENV, None)
                rep1 = sync_once(
                    arc,
                    now_utc="2026-05-01T00:00:00Z",
                    start_utc="2026-06-01T00:00:00Z",
                    end_utc="2026-06-01T01:00:00Z",
                    sources=(HORIZONS_SOURCE, VIIRS_SOURCE, MODIS_SNOW_SOURCE),
                    anchors=("st-johns",),
                    targets=("sun", "moon"),
                    offline=True,
                    horizons_fetcher=_flaky_horizons,
                )
            self.assertEqual(rep1["sources"][HORIZONS_SOURCE]["status"], "partial")
            self.assertEqual(rep1["sources"][VIIRS_SOURCE]["status"], "missing_earthdata_token")
            self.assertEqual(rep1["sources"][MODIS_SNOW_SOURCE]["status"], "missing_earthdata_token")
            _assert_privacy_safe(rep1, self.forbidden_paths)

            calls_before_resume = list(calls)
            rep2 = sync_once(
                arc,
                now_utc="2026-05-01T00:05:00Z",
                start_utc="2026-06-01T00:00:00Z",
                end_utc="2026-06-01T01:00:00Z",
                sources=(HORIZONS_SOURCE,),
                anchors=("st-johns",),
                targets=("sun", "moon"),
                offline=True,
                horizons_fetcher=_flaky_horizons,
            )
            self.assertEqual(rep2["sources"][HORIZONS_SOURCE]["status"], "ok")
            # st-johns:sun was NOT re-fetched on resume!
            self.assertEqual(calls[len(calls_before_resume):], ["st-johns:moon"])

            # Dry-run writes nothing and passes privacy check.
            dry = sync_once(
                arc,
                now_utc="2026-05-01T00:10:00Z",
                dry_run=True,
                offline=True,
            )
            self.assertEqual(dry["mode"], "dry_run")
            _assert_privacy_safe(dry, self.forbidden_paths)

        # CLI --dry-run on a fresh non-existent directory creates zero files.
        nonexistent = Path(self.tmp.name) / "never-created"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli_main(["--archive-dir", str(nonexistent), "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertFalse(nonexistent.exists())
        cli_out = json.loads(buf.getvalue())
        self.assertEqual(cli_out["mode"], "dry_run")
        _assert_privacy_safe(cli_out, self.forbidden_paths)

    def test_cli_dry_run_recognizes_per_source_archive_and_no_read_conn(self) -> None:
        import inspect
        from avalon import nl_context_ingest
        from avalon.nl_context_ingest import _load_latest_grid_slices_for_source

        self.assertNotIn("_read_conn", inspect.getsource(nl_context_ingest))
        arc_dir = Path(self.tmp.name) / "per_source_ctx"
        ts1 = "2026-05-01T00:00:00Z"
        ts2 = "2026-05-02T00:00:00Z"
        with NLArchive(arc_dir) as arc:
            arc.put_grid_slice(
                source=MRDEM_SOURCE,
                field="tile_a",
                array=np.full((3, 3), 100.0, dtype=np.float32),
                run_utc=ts1,
                release_utc=ts1,
                received_utc=ts1,
                valid_utc=ts1,
                revision="v1",
                units="m",
                grid_meta={"lat_axis": [47.5, 47.6, 47.7], "lon_axis": [-52.8, -52.7, -52.6]},
                extra_meta={"vertical_datum": "CGVD2013"},
            )
            arc.put_grid_slice(
                source=MRDEM_SOURCE,
                field="tile_a",
                array=np.full((3, 3), 110.0, dtype=np.float32),
                run_utc=ts2,
                release_utc=ts2,
                received_utc=ts2,
                valid_utc=ts2,
                revision="v1",
                units="m",
                grid_meta={"lat_axis": [47.5, 47.6, 47.7], "lon_axis": [-52.8, -52.7, -52.6]},
                extra_meta={"vertical_datum": "CGVD2013"},
            )
            loaded = _load_latest_grid_slices_for_source(
                arc, MRDEM_SOURCE, decision_cutoff_utc=ts1, now_utc=ts2
            )
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0][0].run_utc, ts1)
            self.assertIn("lat_axis", loaded[0][1])

            # Newest run wins, then revision. A departure-only slice, or one released or
            # received after the cutoff, never does. Fields come back sorted.
            ts3 = "2026-05-03T00:00:00Z"
            ts4 = "2026-05-04T00:00:00Z"
            for field, value, run, received, valid, revision, role in (
                ("tile_a", 120.0, ts2, ts2, ts1, "v2", "latest_valid"),
                ("tile_a", 130.0, ts3, ts3, ts3, "v1", "departure_18z"),
                ("tile_a", 140.0, ts3, ts4, ts3, "v2", "latest_valid"),
                ("tile_0", 150.0, ts1, ts1, ts1, "v1", "both"),
            ):
                arc.put_grid_slice(
                    source=MRDEM_SOURCE,
                    field=field,
                    array=np.full((3, 3), value, dtype=np.float32),
                    run_utc=run,
                    release_utc=run,
                    received_utc=received,
                    valid_utc=valid,
                    revision=revision,
                    snapshot_role=role,
                    units="m",
                )

            def _values(**kwargs: str) -> list[tuple[str, float]]:
                return [
                    (rec.field, float(rec.array[0, 0]))
                    for rec, _ in _load_latest_grid_slices_for_source(arc, MRDEM_SOURCE, now_utc=ts4, **kwargs)
                ]

            self.assertEqual(_values(decision_cutoff_utc=ts3), [("tile_0", 150.0), ("tile_a", 120.0)])
            self.assertEqual(_values(), [("tile_0", 150.0), ("tile_a", 140.0)])
            self.assertEqual(_values(field="tile_0"), [("tile_0", 150.0)])

        # CLI --dry-run must recognize per-source catalogs/*.sqlite archive (not fall through to uninitialized branch).
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli_main(["--archive-dir", str(arc_dir), "--dry-run"])
        self.assertEqual(rc, 0)
        cli_out = json.loads(buf.getvalue())
        self.assertEqual(cli_out["mode"], "dry_run")
        self.assertNotIn("archive_initialized", cli_out)
        _assert_privacy_safe(cli_out, self.forbidden_paths)


if __name__ == "__main__":
    unittest.main()
