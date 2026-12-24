"""Offline unit tests for avalon.nl_truth_ingest (M7.2.1 / #903)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stdout

import numpy as np

from avalon.nl_archive import ArchiveValidationError, NLArchive, NL_ISLAND_BBOX
from avalon.nl_truth_ingest import (
    ECCC_SOURCE_ID,
    GHCNH_SOURCE_ID,
    GOES19_DEFAULT_PROJECTION,
    GOES19_SOURCE_ID,
    GoesKeyInfo,
    GoesScene,
    STATION_RECORD_TYPE,
    TruthIngestError,
    build_goes19_hour_prefix,
    build_goes19_list_url,
    build_goes19_object_url,
    classify_codf_dqf_flag,
    compute_solar_zenith_angle_deg,
    crop_goes_scene,
    decode_goes19_netcdf_bytes,
    discover_eccc_stations,
    goes_latlon_to_xy,
    goes_xy_to_latlon,
    ingest_eccc_geojson_bytes,
    ingest_ghcnh_text,
    ingest_goes19_scene,
    load_goes_point_truth,
    load_station_truth,
    main as cli_main,
    normalize_eccc_hourly_feature,
    parse_ghcnh_csv,
    parse_ghcnh_psv,
    parse_goes19_filename,
    parse_s3_list_bucket_xml,
    select_hourly_goes19_key,
    sync_once,
)
from avalon.observing_plan import canonical_json
from avalon.provider_cache_policy import FORBIDDEN_COORDINATE_KEYS, PROBABILITY_CLAIM_STATUS


def _assert_privacy_clean(obj: object, forbidden_paths: list[str], path: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k.lower() not in FORBIDDEN_COORDINATE_KEYS, f"Forbidden key leaked at {path}{k}"
            _assert_privacy_clean(v, forbidden_paths, f"{path}{k}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_privacy_clean(item, forbidden_paths, f"{path}[{idx}].")
    elif isinstance(obj, str):
        for fp in forbidden_paths:
            if fp:
                assert fp not in obj, f"Local filesystem path leaked at {path}: {fp}"
        for token in (".sqlite", "catalogs/"):
            assert token not in obj, f"Database filename leaked at {path}"


def _make_synthetic_goes_axes(ny: int = 16, nx: int = 20) -> tuple[np.ndarray, np.ndarray]:
    """Build synthetic GOES-19 scan-angle axes covering slightly more than NL_ISLAND_BBOX."""
    lat_pad = [NL_ISLAND_BBOX["lat_min"] - 1.0, NL_ISLAND_BBOX["lat_max"] + 1.0]
    lon_pad = [NL_ISLAND_BBOX["lon_min"] - 1.0, NL_ISLAND_BBOX["lon_max"] + 1.0]
    corners_lat = np.array([lat_pad[0], lat_pad[0], lat_pad[1], lat_pad[1]])
    corners_lon = np.array([lon_pad[0], lon_pad[1], lon_pad[0], lon_pad[1]])
    cx, cy = goes_latlon_to_xy(corners_lat, corners_lon, GOES19_DEFAULT_PROJECTION)
    x_axis = np.linspace(float(np.min(cx)), float(np.max(cx)), nx)
    y_axis = np.linspace(float(np.min(cy)), float(np.max(cy)), ny)
    return x_axis, y_axis


def _eccc_page(temps_by_hour: dict[int, float], next_url: str | None = None) -> bytes:
    """Build a synthetic CYYT hourly page for 2026-11-01 plus ``hour`` offsets."""
    base = datetime(2026, 11, 1, tzinfo=timezone.utc)
    return json.dumps({
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "CLIMATE_IDENTIFIER": "8403505",
                    "UTC_DATE": (base + timedelta(hours=hour)).strftime("%Y-%m-%d %H:%M:%S"),
                    "TEMP": temp,
                    "VISIBILITY": 24.1,
                },
            }
            for hour, temp in temps_by_hour.items()
        ],
        "links": [{"rel": "next", "href": next_url}] if next_url else [],
    }).encode("utf-8")


def _store_as_before_935(arc: NLArchive, page: bytes, received_utc: str) -> None:
    """Write records in the exact format used before #935, independent of current code."""
    for feature in json.loads(page)["features"]:
        rec = normalize_eccc_hourly_feature(feature, received_utc=received_utc)
        core = {k: v for k, v in rec.items() if k != "received_utc"}
        arc.put_json_record(
            source=ECCC_SOURCE_ID,
            record_type=STATION_RECORD_TYPE,
            entity_id="CYYT",
            payload=rec,
            run_utc=rec["valid_utc"],
            release_utc=rec["valid_utc"],
            received_utc=received_utc,
            valid_utc=rec["valid_utc"],
            revision="p" + hashlib.sha256(canonical_json(core).encode("utf-8")).hexdigest()[:12],
            tier="historical_archive",
            provider_attribution=rec["provider_attribution"],
            licence=rec["licence"],
            units="mixed_si_obs",
        )


class TestNLTruthIngest(unittest.TestCase):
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
        self.forbidden_paths = [str(self.tmp.name), str(self.archive_dir)]

    def tearDown(self) -> None:
        self._audit_active = False
        self.assertEqual(self._blocked_net, [], f"Network attempts detected: {self._blocked_net}")
        self.tmp.cleanup()

    def test_goes19_projection_roundtrip_and_limb(self) -> None:
        pts_lat = np.array([47.6186, 48.9370, 49.1800, 48.5440, 51.3920])
        pts_lon = np.array([-52.7524, -54.5681, -57.3910, -58.5500, -56.0830])
        for sweep in ("x", "y"):
            proj = dict(GOES19_DEFAULT_PROJECTION, sweep_angle_axis=sweep)
            x, y = goes_latlon_to_xy(pts_lat, pts_lon, proj)
            self.assertTrue(np.all(np.isfinite(x)))
            self.assertTrue(np.all(np.isfinite(y)))
            lat_rt, lon_rt = goes_xy_to_latlon(x, y, proj)
            np.testing.assert_allclose(lat_rt, pts_lat, atol=1e-4)
            np.testing.assert_allclose(lon_rt, pts_lon, atol=1e-4)

        # Point on opposite side of Earth is beyond limb -> NaN.
        bx, by = goes_latlon_to_xy(0.0, 105.0, GOES19_DEFAULT_PROJECTION)
        self.assertTrue(np.isnan(bx))
        self.assertTrue(np.isnan(by))

    def test_goes19_filename_prefix_and_xml_selection(self) -> None:
        key_m6 = "ABI-L2-ACMF/2026/150/15/OR_ABI-L2-ACMF-M6_G19_s20261501500205_e20261501509513_c20261501510207.nc"
        key_m6_later = "ABI-L2-ACMF/2026/150/15/OR_ABI-L2-ACMF-M6_G19_s20261501520205_e20261501529513_c20261501530207.nc"
        key_g16 = "ABI-L2-ACMF/2026/150/15/OR_ABI-L2-ACMF-M6_G16_s20261501500205_e20261501509513_c20261501510207.nc"
        key_m3 = "ABI-L2-ACMF/2026/150/15/OR_ABI-L2-ACMF-M3_G19_s20261501500000_e20261501505000_c20261501505300.nc"

        info = parse_goes19_filename(key_m6)
        self.assertEqual(info.product, "ABI-L2-ACMF")
        self.assertEqual(info.platform_id, "G19")
        self.assertEqual(info.mode, "6")
        self.assertEqual(info.scan_start_utc, "2026-05-30T15:00:20.5Z")
        self.assertEqual(info.created_utc, "2026-05-30T15:10:20.7Z")

        # Reject GOES-16 key cleanly.
        with self.assertRaises(TruthIngestError) as ctx:
            parse_goes19_filename(key_g16)
        self.assertEqual(ctx.exception.code, "unsupported_satellite")

        # Reject pre-operational GOES-19 epoch (before 2025-04-07).
        with self.assertRaises(TruthIngestError) as ctx2:
            build_goes19_hour_prefix("ABI-L2-ACMF", "2025-04-06T23:00:00Z")
        self.assertEqual(ctx2.exception.code, "unsupported_satellite_epoch")

        self.assertEqual(build_goes19_hour_prefix("ABI-L2-ACMF", "2026-05-30T15:00:00Z"), "ABI-L2-ACMF/2026/150/15/")
        self.assertIn("noaa-goes19.s3.amazonaws.com", build_goes19_list_url("ABI-L2-ACMF", "2026-05-30T15:00:00Z"))
        self.assertEqual(build_goes19_object_url(key_m6), f"https://noaa-goes19.s3.amazonaws.com/{key_m6}")

        xml_payload = f"""
        <ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
            <IsTruncated>false</IsTruncated>
            <Contents><Key>{key_g16}</Key></Contents>
            <Contents><Key>{key_m3}</Key></Contents>
            <Contents><Key>{key_m6_later}</Key></Contents>
            <Contents><Key>{key_m6}</Key></Contents>
        </ListBucketResult>
        """.encode("utf-8")
        keys, token = parse_s3_list_bucket_xml(xml_payload)
        self.assertIsNone(token)
        self.assertEqual(len(keys), 4)
        chosen = select_hourly_goes19_key(keys, "ABI-L2-ACMF", "2026-05-30T15:00:00Z")
        self.assertEqual(chosen.key, key_m6)

    def test_acmf_crop_and_strict_dqf_masking(self) -> None:
        x_axis, y_axis = _make_synthetic_goes_axes(ny=20, nx=24)
        data = np.full((20, 24), 3.0, dtype=np.float32)  # cloudy default
        dqf = np.zeros((20, 24), dtype=np.uint8)
        # Put a clear pixel and several bad-DQF pixels (including DQF=1, 2, 6, 255).
        data[10, 12] = 0.0  # genuinely clear with DQF=0
        data[10, 13] = 0.0  # bad DQF must NOT become clear/0!
        dqf[10, 13] = 1
        data[11, 12] = 2.0
        dqf[11, 12] = 2  # space_qf
        data[11, 13] = 1.0
        dqf[11, 13] = 6  # degraded_quality_qf
        data[9, 12] = 255.0  # fill value with DQF=0 must still be masked

        scene = GoesScene(
            product="ABI-L2-ACMF",
            data=data,
            dqf=dqf,
            x=x_axis,
            y=y_axis,
            projection=GOES19_DEFAULT_PROJECTION,
            scan_start_utc="2026-06-21T16:00:20Z",
            scan_end_utc="2026-06-21T16:09:50Z",
            created_utc="2026-06-21T16:10:20Z",
            source_key="ABI-L2-ACMF/2026/172/16/OR_ABI-L2-ACMF-M6_G19_s20261721600200_e20261721609500_c20261721610200.nc",
        )
        cropped = crop_goes_scene(scene)
        self.assertTrue(cropped["extra_meta"]["parallax_warning"])
        self.assertEqual(cropped["extra_meta"]["satellite"], "GOES-19")
        self.assertEqual(cropped["extra_meta"]["dqf_masked_pixels"], 3)
        self.assertGreaterEqual(cropped["extra_meta"]["masked_pixels"], 4)
        self.assertEqual(cropped["extra_meta"]["acm_category_counts"]["clear"], 1)
        _assert_privacy_clean(cropped["extra_meta"], self.forbidden_paths)

        with NLArchive(self.archive_dir) as arc:
            res = ingest_goes19_scene(arc, scene, received_utc="2026-06-21T16:12:00Z")
            self.assertFalse(res["deduplicated"])
            rec = arc.get_latest_valid(GOES19_SOURCE_ID, "acm", "2026-06-21T16:00:20Z")
            self.assertIsNotNone(rec)
            assert rec is not None and rec.array is not None
            dqf_rec = arc.get_latest_valid(GOES19_SOURCE_ID, "acm_dqf", "2026-06-21T16:00:20Z")
            self.assertIsNotNone(dqf_rec)
            assert dqf_rec is not None and dqf_rec.array is not None

            # Every pixel with DQF != 0 MUST be NaN (never 0!).
            bad_mask = dqf_rec.array != 0
            self.assertEqual(int(np.sum(bad_mask)), 3)
            self.assertTrue(np.all(np.isnan(rec.array[bad_mask])))

            # Query the bad-DQF pixel coordinate and confirm load_goes_point_truth masks it.
            r_off, c_off = cropped["extra_meta"]["crop_row_bounds"][0], cropped["extra_meta"]["crop_col_bounds"][0]
            bad_lat = cropped["grid_meta"]["lat_grid"][10 - r_off][13 - c_off]
            bad_lon = cropped["grid_meta"]["lon_grid"][10 - r_off][13 - c_off]
            pt_bad = load_goes_point_truth(
                arc, bad_lat, bad_lon, "2026-06-21T15:00:00Z", "2026-06-21T17:00:00Z", product="ABI-L2-ACMF"
            )
            self.assertEqual(pt_bad["count"], 1)
            self.assertEqual(pt_bad["series"][0]["status"], "masked_dqf")
            self.assertIsNone(pt_bad["series"][0]["value"])
            self.assertEqual(pt_bad["series"][0]["dqf"], 1)
            _assert_privacy_clean(pt_bad, self.forbidden_paths)

            # Query the genuinely clear DQF=0 pixel.
            ok_lat = cropped["grid_meta"]["lat_grid"][10 - r_off][12 - c_off]
            ok_lon = cropped["grid_meta"]["lon_grid"][10 - r_off][12 - c_off]
            pt_ok = load_goes_point_truth(
                arc, ok_lat, ok_lon, "2026-06-21T15:00:00Z", "2026-06-21T17:00:00Z", product="ABI-L2-ACMF"
            )
            self.assertEqual(pt_ok["series"][0]["status"], "value")
            self.assertEqual(pt_ok["series"][0]["value"], 0.0)
            self.assertEqual(pt_ok["series"][0]["category"], "clear")

    def test_codf_daytime_and_nighttime_masking(self) -> None:
        self.assertEqual(classify_codf_dqf_flag(2)["algorithm"], "day")
        self.assertEqual(classify_codf_dqf_flag(2)["quality"], "good")
        self.assertEqual(classify_codf_dqf_flag(1 | 4)["quality"], "degraded")
        self.assertEqual(classify_codf_dqf_flag(0)["status"], "unavailable")

        x_axis, y_axis = _make_synthetic_goes_axes(ny=16, nx=18)
        # Nighttime in January at 04:00 UTC over Newfoundland (SZA >> 82 deg).
        sza_night = compute_solar_zenith_angle_deg(48.0, -55.0, datetime(2026, 1, 15, 4, 0, tzinfo=timezone.utc))
        self.assertGreater(float(sza_night), 82.0)

        night_scene = GoesScene(
            product="ABI-L2-CODF",
            data=np.full((16, 18), 5.0, dtype=np.float32),
            dqf=np.zeros((16, 18), dtype=np.uint16),
            x=x_axis,
            y=y_axis,
            projection=GOES19_DEFAULT_PROJECTION,
            scan_start_utc="2026-01-15T04:00:20Z",
            scan_end_utc="2026-01-15T04:09:50Z",
            created_utc="2026-01-15T04:10:20Z",
        )
        # Daytime in June at 16:00 UTC over Newfoundland (SZA << 82 deg).
        day_data = np.full((16, 18), 12.5, dtype=np.float32)
        day_dqf = np.zeros((16, 18), dtype=np.uint16)
        day_dqf[8, 9] = 4  # degraded flag -> masked to NaN even during daytime
        day_scene = GoesScene(
            product="ABI-L2-CODF",
            data=day_data,
            dqf=day_dqf,
            x=x_axis,
            y=y_axis,
            projection=GOES19_DEFAULT_PROJECTION,
            scan_start_utc="2026-06-21T16:00:20Z",
            scan_end_utc="2026-06-21T16:09:50Z",
            created_utc="2026-06-21T16:10:20Z",
        )

        with NLArchive(self.archive_dir) as arc:
            ingest_goes19_scene(arc, night_scene, received_utc="2026-01-15T04:12:00Z")
            ingest_goes19_scene(arc, day_scene, received_utc="2026-06-21T16:12:00Z")

            night_rec = arc.get_latest_valid(GOES19_SOURCE_ID, "cod", "2026-01-15T04:00:20Z")
            self.assertIsNotNone(night_rec)
            assert night_rec is not None and night_rec.array is not None
            self.assertTrue(night_rec.extra_meta["daytime_only_product"])
            self.assertTrue(night_rec.extra_meta["is_nighttime_only_scene"])
            # All pixels MUST be NaN at night, never 0!
            self.assertTrue(np.all(np.isnan(night_rec.array)))

            night_pt = load_goes_point_truth(
                arc, 48.0, -55.0, "2026-01-15T03:00:00Z", "2026-01-15T05:00:00Z", product="ABI-L2-CODF"
            )
            self.assertEqual(night_pt["series"][0]["status"], "unavailable_nighttime")
            self.assertIsNone(night_pt["series"][0]["value"])
            self.assertTrue(night_pt["series"][0]["is_nighttime_only_scene"])

            day_rec = arc.get_latest_valid(GOES19_SOURCE_ID, "cod", "2026-06-21T16:00:20Z")
            self.assertIsNotNone(day_rec)
            assert day_rec is not None and day_rec.array is not None
            self.assertFalse(day_rec.extra_meta["is_nighttime_only_scene"])
            self.assertGreater(day_rec.extra_meta["valid_pixels"], 0)
            day_dqf_rec = arc.get_latest_valid(GOES19_SOURCE_ID, "cod_dqf", "2026-06-21T16:00:20Z")
            self.assertIsNotNone(day_dqf_rec)
            assert day_dqf_rec is not None and day_dqf_rec.array is not None
            self.assertEqual(day_dqf_rec.stored_dtype, "uint16")
            self.assertTrue(np.all(np.isnan(day_rec.array[day_dqf_rec.array != 0])))

    def test_decoder_missing_hdf5_fails_cleanly(self) -> None:
        key_info = GoesKeyInfo(
            key="ABI-L2-ACMF/2026/172/16/OR_ABI-L2-ACMF-M6_G19_s20261721600200_e20261721609500_c20261721610200.nc",
            product="ABI-L2-ACMF",
            mode="6",
            platform_id="G19",
            scan_start_utc="2026-06-21T16:00:20.0Z",
            scan_end_utc="2026-06-21T16:09:50.0Z",
            created_utc="2026-06-21T16:10:20.0Z",
        )
        # HDF5 magic header (not classic CDF); offline env has no netCDF4/h5netcdf/h5py.
        with self.assertRaises(TruthIngestError) as ctx:
            decode_goes19_netcdf_bytes(b"\x89HDF\r\n\x1a\nsynthetic", "ABI-L2-ACMF", key_info)
        self.assertEqual(ctx.exception.code, "decoder_unavailable")

    def test_eccc_discovery_and_hourly_normalization(self) -> None:
        page1 = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-57.391, 49.180]},
                    "properties": {
                        "CLIMATE_IDENTIFIER": "8401501",
                        "TC_ID": "YDF",
                        "STATION_NAME": "DEER LAKE A",
                        "PROV_STATE_TERR_CODE": "NL",
                        "ELEVATION": 21.9,
                    },
                }
            ],
            "links": [{"rel": "next", "href": "https://api.weather.gc.ca/collections/climate-stations/items?page=2"}],
        }
        page2 = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-52.7524, 47.6186]},
                    "properties": {
                        "CLIMATE_IDENTIFIER": "8403505",
                        "TC_ID": "YYT",
                        "STATION_NAME": "ST. JOHN'S INT'L",
                        "PROV_STATE_TERR_CODE": "NL",
                        "ELEVATION": 140.5,
                    },
                }
            ],
            "links": [],
        }

        def _fake_fetch(url: str) -> bytes:
            if "page=2" in url:
                return json.dumps(page2).encode("utf-8")
            return json.dumps(page1).encode("utf-8")

        stations = discover_eccc_stations(fetcher=_fake_fetch)
        self.assertEqual(len(stations), 2)
        by_icao = {s["station_id"]: s for s in stations}
        self.assertEqual(by_icao["CYDF"]["climate_identifier"], "8401501")
        self.assertEqual(by_icao["CYYT"]["climate_identifier"], "8403505")
        _assert_privacy_clean(stations, self.forbidden_paths)

        hourly_geojson = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-52.7524, 47.6186]},
                    "properties": {
                        "CLIMATE_IDENTIFIER": "8403505",
                        "UTC_DATE": "2026-11-01 00:00:00",
                        "TEMP": 4.2,
                        "TEMP_FLAG": None,
                        "DEW_POINT_TEMP": 1.1,
                        "RELATIVE_HUMIDITY": 80,
                        "WIND_SPEED": 19,
                        "WIND_DIRECTION": 27,
                        "STATION_PRESSURE": 100.8,
                        "VISIBILITY": None,
                        "VISIBILITY_FLAG": "M",
                        "WEATHER": None,
                    },
                },
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-52.7524, 47.6186]},
                    "properties": {
                        "CLIMATE_IDENTIFIER": "8403505",
                        "UTC_DATE": "2026-11-01 01:00:00",
                        "TEMP": 3.8,
                        "DEW_POINT_TEMP": 1.0,
                        "RELATIVE_HUMIDITY": 82,
                        "WIND_SPEED": 15,
                        "WIND_DIRECTION": 26,
                        "STATION_PRESSURE": 100.9,
                        "VISIBILITY": "<0.4",
                        "VISIBILITY_FLAG": "E",
                        "WEATHER": "Fog",
                    },
                },
            ],
            "links": [],
        }
        rec0 = normalize_eccc_hourly_feature(hourly_geojson["features"][0], received_utc="2026-11-01T02:00:00Z")
        self.assertIsNone(rec0["visibility_km"])
        self.assertTrue(rec0["is_visibility_missing"])
        self.assertTrue(rec0["is_missing_cloud_or_sky"])
        self.assertIsNone(rec0["cloud_oktas"])
        self.assertEqual(rec0["quality_flags"]["visibility_km"], "M")
        self.assertIn("visibility_km", rec0["missing_fields"])
        self.assertIn("weather_text", rec0["missing_fields"])
        _assert_privacy_clean(rec0, self.forbidden_paths)

        with NLArchive(self.archive_dir) as arc:
            res = ingest_eccc_geojson_bytes(
                arc, json.dumps(hourly_geojson).encode("utf-8"), received_utc="2026-11-01T02:00:00Z"
            )
            self.assertEqual(res["written"], 2)
            # Duplicate ingest deduplicates cleanly.
            res_dup = ingest_eccc_geojson_bytes(
                arc, json.dumps(hourly_geojson).encode("utf-8"), received_utc="2026-11-01T02:00:00Z"
            )
            self.assertEqual(res_dup["written"], 0)
            self.assertEqual(res_dup["deduplicated"], 2)

            loaded = load_station_truth(
                arc, "CYYT", "2026-11-01T00:00:00Z", "2026-11-01T02:00:00Z", sources=(ECCC_SOURCE_ID,)
            )
            self.assertEqual(loaded["count"], 2)
            obs0, obs1 = loaded["observations"]
            self.assertIsNone(obs0["visibility_km"])
            self.assertEqual(obs1["visibility_km"], 0.4)
            self.assertTrue(obs1["is_visibility_censored"])
            self.assertEqual(obs1["cloud_category"], "fog_obscured")
            self.assertEqual(loaded["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
            _assert_privacy_clean(loaded, self.forbidden_paths)

    def _temps(self, arc: NLArchive, cutoff: str | None = None, source: str = ECCC_SOURCE_ID) -> dict[int, float]:
        loaded = load_station_truth(
            arc, "CYYT", "2026-11-01T00:00:00Z", "2026-11-01T23:00:00Z",
            sources=(source,), decision_cutoff_utc=cutoff,
        )
        return {int(o["valid_utc"][11:13]): o["temperature_c"] for o in loaded["observations"]}

    def test_overlapping_eccc_window_continues_past_archived_hours(self) -> None:
        first, later = "2026-11-02T00:00:00Z", "2026-11-03T00:00:00Z"
        temps = {h: float(h) for h in range(12)}
        for layout in ("per_source", "legacy"):
            with self.subTest(layout=layout), NLArchive(self.archive_dir / layout, layout=layout) as arc:
                # The last part of the window is already archived in the pre-#935 format.
                _store_as_before_935(arc, _eccc_page({h: temps[h] for h in range(6, 12)}), first)

                corrected = {**temps, 8: 99.0}
                page2_url = "https://api.weather.gc.ca/collections/climate-hourly/items?page=2"
                pages = [
                    _eccc_page({h: corrected[h] for h in range(7)}, next_url=page2_url),
                    _eccc_page({h: corrected[h] for h in range(7, 12)}),
                ]
                result = sync_once(
                    arc,
                    start_utc="2026-11-01T00:00:00Z",
                    end_utc="2026-11-01T11:00:00Z",
                    sources=(ECCC_SOURCE_ID,),
                    station_ids=("CYYT",),
                    eccc_fetcher=lambda url: pages[1 if "page=2" in url else 0],
                    now_utc=later,
                )["sources"][ECCC_SOURCE_ID]
                self.assertEqual(result["status"], "ok", result["errors"])
                self.assertEqual((result["written"], result["deduplicated"]), (7, 5))
                self.assertEqual(result["last_valid_utc"], "2026-11-01T11:00:00Z")

                records = arc.list_json_records(ECCC_SOURCE_ID)
                self.assertEqual(len(records), 13)
                new = [r for r in records if r.received_utc == later]
                self.assertEqual(sorted(int(r.valid_utc[11:13]) for r in new), [0, 1, 2, 3, 4, 5, 8])
                self.assertEqual(result["bytes_ingested"], sum(r.blob_bytes for r in new))
                checkpoint = arc.get_sync_checkpoint(ECCC_SOURCE_ID)
                self.assertEqual(len(checkpoint.cursor["completed_windows"]), 1)
                self.assertEqual(checkpoint.records_ingested, 7)

                # The earlier decision still sees exactly what was known then.
                self.assertEqual(self._temps(arc, first), {h: temps[h] for h in range(6, 12)})
                self.assertEqual(self._temps(arc, later), corrected)
                self.assertTrue(arc.verify_integrity()["ok"])

    def test_station_corrections_and_reverts_are_served_in_receipt_order(self) -> None:
        # Several values, so that at least some digests sort against receipt order.
        values = [1.0, 2.0, 3.0, 2.0, 1.0, 4.0, 1.0]
        with NLArchive(self.archive_dir) as arc:
            for day, value in enumerate(values, start=2):
                for hour_of_day, expected in ((0, (1, 0)), (12, (0, 1))):
                    res = ingest_eccc_geojson_bytes(
                        arc, _eccc_page({5: value}), received_utc=f"2026-11-{day:02d}T{hour_of_day:02d}:00:00Z"
                    )
                    self.assertEqual((res["written"], res["deduplicated"]), expected)
                latest = arc.get_latest_json(ECCC_SOURCE_ID, STATION_RECORD_TYPE, "CYYT", "2026-11-01T05:00:00Z")
                self.assertEqual(latest.data["temperature_c"], value)
                self.assertTrue(latest.is_latest_for_valid)
            for day, value in enumerate(values, start=2):
                self.assertEqual(self._temps(arc, f"2026-11-{day:02d}T18:00:00Z"), {5: value})

    def test_station_receipts_arriving_out_of_order(self) -> None:
        def _ingest(arc: NLArchive, value: float, day: int) -> int:
            return ingest_eccc_geojson_bytes(
                arc, _eccc_page({5: value}), received_utc=f"2026-11-{day:02d}T00:00:00Z"
            )["written"]

        with NLArchive(self.archive_dir) as arc:
            self.assertEqual(_ingest(arc, 1.0, 10), 1)
            # An identical earlier receipt never backdates the archived one.
            self.assertEqual(_ingest(arc, 1.0, 8), 0)
            self.assertEqual(self._temps(arc, "2026-11-09T00:00:00Z"), {})
            # Different earlier values are kept without replacing the later one.
            for day, value in ((4, 2.0), (6, 3.0), (5, 4.0)):
                self.assertEqual(_ingest(arc, value, day), 1)
            for day, value in ((4, 2.0), (5, 4.0), (6, 3.0), (10, 1.0), (20, 1.0)):
                self.assertEqual(self._temps(arc, f"2026-11-{day:02d}T00:00:00Z"), {5: value})

    def test_repeated_hour_in_one_station_response_stays_deduplicated(self) -> None:
        doc = json.loads(_eccc_page({5: 1.0}))
        doc["features"] += json.loads(_eccc_page({5: 2.0}))["features"]
        page = json.dumps(doc).encode("utf-8")
        with NLArchive(self.archive_dir) as arc:
            for day, expected in ((2, (2, 0)), (3, (0, 2)), (4, (0, 2))):
                res = ingest_eccc_geojson_bytes(arc, page, received_utc=f"2026-11-{day:02d}T00:00:00Z")
                self.assertEqual((res["written"], res["deduplicated"]), expected)

    def test_station_version_key_with_different_content_still_conflicts(self) -> None:
        page = _eccc_page({5: 1.0})
        rec = normalize_eccc_hourly_feature(json.loads(page)["features"][0], received_utc="2026-11-02T00:00:00Z")
        core = {k: v for k, v in rec.items() if k != "received_utc"}
        with NLArchive(self.archive_dir) as arc:
            arc.put_json_record(
                source=ECCC_SOURCE_ID,
                record_type=STATION_RECORD_TYPE,
                entity_id="CYYT",
                payload={**rec, "temperature_c": -40.0},
                run_utc=rec["valid_utc"],
                release_utc=rec["valid_utc"],
                received_utc=rec["received_utc"],
                valid_utc=rec["valid_utc"],
                revision="p" + hashlib.sha256(canonical_json(core).encode("utf-8")).hexdigest()[:12],
            )
            with self.assertRaises(ArchiveValidationError) as ctx:
                ingest_eccc_geojson_bytes(arc, page, received_utc="2026-11-03T00:00:00Z")
            self.assertEqual(ctx.exception.code, "immutable_conflict")
            self.assertEqual(len(arc.list_json_records(ECCC_SOURCE_ID)), 1)

    def test_ghcnh_refetch_deduplicates_and_reads_history_once(self) -> None:
        def _psv(temps: dict[int, float]) -> str:
            rows = [f"CA008403505|2026-11-01T{h:02d}:00:00|{t}|1" for h, t in temps.items()]
            return "\n".join(["STATION|DATE|temperature|temperature_Quality_Code", *rows])

        with NLArchive(self.archive_dir) as arc:
            ingest_ghcnh_text(arc, _psv({3: 3.0, 4: 4.0}), station_id="CYYT", received_utc="2026-11-02T00:00:00Z")
            with mock.patch.object(arc, "list_json_records", wraps=arc.list_json_records) as lookup:
                res = ingest_ghcnh_text(
                    arc, _psv({1: 1.0, 2: 2.0, 3: 3.0, 4: 9.0}),
                    station_id="CYYT", received_utc="2026-11-03T00:00:00Z",
                )
            self.assertEqual(lookup.call_count, 1)
            self.assertEqual((res["written"], res["deduplicated"]), (3, 1))
            self.assertEqual(self._temps(arc, "2026-11-02T00:00:00Z", GHCNH_SOURCE_ID), {3: 3.0, 4: 4.0})
            self.assertEqual(self._temps(arc, None, GHCNH_SOURCE_ID), {1: 1.0, 2: 2.0, 3: 3.0, 4: 9.0})

    def test_ghcnh_psv_and_csv_parsing_and_roundtrip(self) -> None:
        psv = "\n".join([
            "STATION|DATE|temperature|temperature_Quality_Code|dew_point_temperature|relative_humidity|wind_speed|wind_direction|visibility|visibility_Quality_Code|sky_cover_1|sky_cover_1_Quality_Code|sky_cover_baseht_1|pres_wx_MW1",
            "CA008403505|2026-06-21T03:00:00|10.5|1|8.2|86|5.0|240|24.1|1|CLR:00|1||",
            "CA008403505|2026-06-21T04:00:00|10.0|3|8.5|90|4.5|235|>24.1|1|BKN|1|1200|BR",
            "CA008403505|2026-06-21T05:00:00||9|||3.0|230||9|OVC:08|3||FG",
        ])
        csv_text = psv.replace("|", ",")
        psv_recs = parse_ghcnh_psv(psv, station_id="CYYT", received_utc="2026-06-21T06:00:00Z")
        csv_recs = parse_ghcnh_csv(csv_text, station_id="CYYT", received_utc="2026-06-21T06:00:00Z")
        self.assertEqual(len(psv_recs), 3)
        self.assertEqual(len(csv_recs), 3)

        self.assertEqual(psv_recs[0]["cloud_category"], "clear")
        self.assertEqual(psv_recs[0]["cloud_oktas"], 0)
        self.assertAlmostEqual(psv_recs[0]["wind_speed_kmh"], 18.0)

        # Bad QC=3 rejects temperature; >24.1 marks visibility censored; BKN has no fabricated oktas.
        self.assertIsNone(psv_recs[1]["temperature_c"])
        self.assertIn("temperature_c", psv_recs[1]["missing_fields"])
        self.assertTrue(psv_recs[1]["is_visibility_censored"])
        self.assertEqual(psv_recs[1]["cloud_category"], "broken")
        self.assertIsNone(psv_recs[1]["cloud_oktas"])
        self.assertEqual(psv_recs[1]["ceiling_m"], 1200.0)

        # Bad sky_cover QC=3 must NOT report overcast or clear.
        self.assertIsNone(psv_recs[2]["cloud_category"])
        self.assertIsNone(psv_recs[2]["cloud_oktas"])
        self.assertTrue(psv_recs[2]["is_missing_cloud_or_sky"])

        with NLArchive(self.archive_dir) as arc:
            res = ingest_ghcnh_text(arc, psv, station_id="CYYT", received_utc="2026-06-21T06:00:00Z", fmt="psv")
            self.assertEqual(res["written"], 3)
            loaded = load_station_truth(
                arc, "CYYT", "2026-06-21T03:00:00Z", "2026-06-21T05:00:00Z", sources=(GHCNH_SOURCE_ID,)
            )
            self.assertEqual(loaded["count"], 3)
            _assert_privacy_clean(loaded, self.forbidden_paths)

    def test_sync_once_resumable_idempotent_and_partial_recovery(self) -> None:
        x_axis, y_axis = _make_synthetic_goes_axes(ny=12, nx=14)
        k15 = "ABI-L2-ACMF/2026/172/15/OR_ABI-L2-ACMF-M6_G19_s20261721500200_e20261721509500_c20261721510200.nc"
        k16 = "ABI-L2-ACMF/2026/172/16/OR_ABI-L2-ACMF-M6_G19_s20261721600200_e20261721609500_c20261721610200.nc"
        calls = {"goes": 0, "eccc": 0, "ghcnh": 0}
        fail_hour_16 = {"active": True}

        def _goes_fetch(url: str) -> bytes:
            calls["goes"] += 1
            if "list-type=2" in url and "2026%2F172%2F15%2F" in url:
                return f"<ListBucketResult><IsTruncated>false</IsTruncated><Contents><Key>{k15}</Key></Contents></ListBucketResult>".encode()
            if "list-type=2" in url and "2026%2F172%2F16%2F" in url:
                if fail_hour_16["active"]:
                    raise RuntimeError("transient timeout")
                return f"<ListBucketResult><IsTruncated>false</IsTruncated><Contents><Key>{k16}</Key></Contents></ListBucketResult>".encode()
            return b"synthetic-nc-bytes"

        def _goes_decode(raw: bytes, product: str, key_info: GoesKeyInfo) -> GoesScene:
            return GoesScene(
                product=product,
                data=np.zeros((12, 14), dtype=np.float32),
                dqf=np.zeros((12, 14), dtype=np.uint8),
                x=x_axis,
                y=y_axis,
                projection=GOES19_DEFAULT_PROJECTION,
                scan_start_utc=key_info.scan_start_utc,
                scan_end_utc=key_info.scan_end_utc,
                created_utc=key_info.created_utc,
            )

        def _eccc_fetch(url: str) -> bytes:
            calls["eccc"] += 1
            return json.dumps({
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-52.7524, 47.6186]},
                    "properties": {
                        "CLIMATE_IDENTIFIER": "8403505",
                        "UTC_DATE": "2026-06-21 15:00:00",
                        "TEMP": 14.0,
                        "VISIBILITY": 24.1,
                    },
                }],
                "links": [],
            }).encode("utf-8")

        def _ghcnh_fetch(url: str) -> bytes:
            calls["ghcnh"] += 1
            return (
                "STATION|DATE|temperature|temperature_Quality_Code|visibility|visibility_Quality_Code|sky_cover_1|sky_cover_1_Quality_Code\n"
                "CA008403505|2026-06-21T15:00:00|14.0|1|24.1|1|FEW:02|1\n"
            ).encode("utf-8")

        with NLArchive(self.archive_dir) as arc:
            s1 = sync_once(
                arc,
                start_utc="2026-06-21T15:00:00Z",
                end_utc="2026-06-21T16:00:00Z",
                sources=(GOES19_SOURCE_ID, ECCC_SOURCE_ID, GHCNH_SOURCE_ID),
                goes_products=("ABI-L2-ACMF",),
                station_ids=("CYYT",),
                ghcnh_station_map={"CYYT": "CA008403505"},
                goes_fetcher=_goes_fetch,
                goes_decoder=_goes_decode,
                eccc_fetcher=_eccc_fetch,
                ghcnh_fetcher=_ghcnh_fetch,
                now_utc="2026-06-21T17:00:00Z",
            )
            self.assertEqual(s1["status"], "partial")
            self.assertEqual(s1["sources"][GOES19_SOURCE_ID]["status"], "partial")
            self.assertEqual(s1["sources"][GOES19_SOURCE_ID]["written"], 1)
            self.assertEqual(s1["sources"][ECCC_SOURCE_ID]["status"], "ok")
            self.assertEqual(s1["sources"][GHCNH_SOURCE_ID]["status"], "ok")
            _assert_privacy_clean(s1, self.forbidden_paths)

            # Retry after transient error clears -> hour 15 skipped, hour 16 ingested!
            fail_hour_16["active"] = False
            calls_before_retry = dict(calls)
            s2 = sync_once(
                arc,
                start_utc="2026-06-21T15:00:00Z",
                end_utc="2026-06-21T16:00:00Z",
                sources=(GOES19_SOURCE_ID, ECCC_SOURCE_ID, GHCNH_SOURCE_ID),
                goes_products=("ABI-L2-ACMF",),
                station_ids=("CYYT",),
                ghcnh_station_map={"CYYT": "CA008403505"},
                goes_fetcher=_goes_fetch,
                goes_decoder=_goes_decode,
                eccc_fetcher=_eccc_fetch,
                ghcnh_fetcher=_ghcnh_fetch,
                now_utc="2026-06-21T17:05:00Z",
            )
            self.assertEqual(s2["status"], "ok")
            self.assertEqual(s2["sources"][GOES19_SOURCE_ID]["skipped_resumed"], 1)
            self.assertEqual(s2["sources"][GOES19_SOURCE_ID]["written"], 1)
            self.assertEqual(calls["eccc"], calls_before_retry["eccc"])
            self.assertEqual(calls["ghcnh"], calls_before_retry["ghcnh"])

            # Third run is completely idempotent (zero fetcher calls!).
            calls_before_noop = dict(calls)
            s3 = sync_once(
                arc,
                start_utc="2026-06-21T15:00:00Z",
                end_utc="2026-06-21T16:00:00Z",
                sources=(GOES19_SOURCE_ID, ECCC_SOURCE_ID, GHCNH_SOURCE_ID),
                goes_products=("ABI-L2-ACMF",),
                station_ids=("CYYT",),
                ghcnh_station_map={"CYYT": "CA008403505"},
                goes_fetcher=_goes_fetch,
                goes_decoder=_goes_decode,
                eccc_fetcher=_eccc_fetch,
                ghcnh_fetcher=_ghcnh_fetch,
                now_utc="2026-06-21T17:10:00Z",
            )
            self.assertEqual(s3["status"], "ok")
            self.assertEqual(calls, calls_before_noop)
            self.assertEqual(s3["total_written"], 0)
            self.assertEqual(s3["total_skipped_resumed"], 4)

            # Verify archive integrity & non-purged data.
            integrity = arc.verify_integrity(check_blobs=True)
            self.assertTrue(integrity["ok"])
            self.assertEqual(integrity["grid_slices_verified"], 4)  # 2 hours * (acm + acm_dqf)
            self.assertEqual(integrity["json_records_verified"], 2)  # 1 ECCC + 1 GHCNh
            summary = arc.coverage_summary(now_utc="2026-06-21T17:10:00Z")
            _assert_privacy_clean(summary, self.forbidden_paths)

    def test_parallel_workers_match_serial_and_skip_archived_hours(self) -> None:
        import threading

        x_axis, y_axis = _make_synthetic_goes_axes(ny=12, nx=14)
        hours = [f"2026-06-21T{hh:02d}:00:00Z" for hh in range(0, 6)]
        key_by_token: dict[str, str] = {}
        val_by_key: dict[str, float] = {}
        for idx, h in enumerate(hours):
            hh = f"{idx:02d}"
            key = f"ABI-L2-ACMF/2026/172/{hh}/OR_ABI-L2-ACMF-M6_G19_s2026172{hh}00200_e2026172{hh}09500_c2026172{hh}10200.nc"
            key_by_token[f"2026%2F172%2F{hh}%2F"] = key
            val_by_key[key] = float(idx % 4)

        lock = threading.Lock()
        call_count = {"n": 0}

        def _fetcher(url: str) -> bytes:
            with lock:
                call_count["n"] += 1
            if "list-type=2" in url:
                for tok, key in key_by_token.items():
                    if tok in url:
                        return (
                            f"<ListBucketResult><IsTruncated>false</IsTruncated>"
                            f"<Contents><Key>{key}</Key></Contents></ListBucketResult>"
                        ).encode("utf-8")
                raise AssertionError(f"Unexpected list URL: {url}")
            return b"nc-bytes"

        def _decoder(raw: bytes, product: str, key_info: GoesKeyInfo) -> GoesScene:
            v = val_by_key[key_info.key]
            return GoesScene(
                product=product,
                data=np.full((12, 14), v, dtype=np.float32),
                dqf=np.zeros((12, 14), dtype=np.uint8),
                x=x_axis,
                y=y_axis,
                projection=GOES19_DEFAULT_PROJECTION,
                scan_start_utc=key_info.scan_start_utc,
                scan_end_utc=key_info.scan_end_utc,
                created_utc=key_info.created_utc,
            )

        dir_serial = Path(self.tmp.name) / "goes-serial"
        dir_par = Path(self.tmp.name) / "goes-par"
        with NLArchive(dir_serial) as arc1, NLArchive(dir_par) as arc4:
            s1 = sync_once(
                arc1,
                start_utc=hours[0],
                end_utc=hours[-1],
                sources=(GOES19_SOURCE_ID,),
                goes_products=("ABI-L2-ACMF",),
                goes_fetcher=_fetcher,
                goes_decoder=_decoder,
                now_utc="2026-06-21T10:00:00Z",
                max_workers=1,
            )
            calls_serial = call_count["n"]
            call_count["n"] = 0
            s4 = sync_once(
                arc4,
                start_utc=hours[0],
                end_utc=hours[-1],
                sources=(GOES19_SOURCE_ID,),
                goes_products=("ABI-L2-ACMF",),
                goes_fetcher=_fetcher,
                goes_decoder=_decoder,
                now_utc="2026-06-21T10:00:00Z",
                max_workers=4,
            )
            self.assertEqual(s1["status"], "ok")
            self.assertEqual(s4["status"], "ok")
            self.assertEqual(s1["total_written"], 6)
            self.assertEqual(s4["total_written"], 6)
            self.assertEqual(call_count["n"], calls_serial)
            self.assertEqual(s4["max_workers"], 4)

            for idx in range(len(hours)):
                valid_utc = f"2026-06-21T{idx:02d}:00:20Z"
                r1 = arc1.get_latest_valid(GOES19_SOURCE_ID, "acm", valid_utc)
                r4 = arc4.get_latest_valid(GOES19_SOURCE_ID, "acm", valid_utc)
                self.assertIsNotNone(r1)
                self.assertIsNotNone(r4)
                assert r1 is not None and r4 is not None and r1.array is not None and r4.array is not None
                np.testing.assert_array_equal(r1.array, r4.array)

            # Simulate lost checkpoint cursor: already-archived hours must still skip with 0 fetches!
            arc4.update_sync_checkpoint(GOES19_SOURCE_ID, cursor={"completed_keys": []}, status="partial")
            call_count["n"] = 0
            s_resume = sync_once(
                arc4,
                start_utc=hours[0],
                end_utc=hours[-1],
                sources=(GOES19_SOURCE_ID,),
                goes_products=("ABI-L2-ACMF",),
                goes_fetcher=_fetcher,
                goes_decoder=_decoder,
                now_utc="2026-06-21T10:05:00Z",
                max_workers=4,
            )
            self.assertEqual(s_resume["status"], "ok")
            self.assertEqual(call_count["n"], 0)
            self.assertEqual(s_resume["sources"][GOES19_SOURCE_ID]["skipped_resumed"], 6)

            for bad_w in (0, -1, 33, True):
                with self.assertRaises(TruthIngestError) as ctx:
                    sync_once(
                        arc4,
                        start_utc=hours[0],
                        end_utc=hours[0],
                        sources=(GOES19_SOURCE_ID,),
                        goes_products=("ABI-L2-ACMF",),
                        goes_fetcher=_fetcher,
                        goes_decoder=_decoder,
                        now_utc="2026-06-21T10:05:00Z",
                        max_workers=bad_w,  # type: ignore[arg-type]
                    )
                self.assertEqual(ctx.exception.code, "invalid_max_workers")

    def test_night_only_skips_daytime_nl_hours_and_keeps_dark_hours(self) -> None:
        from avalon.nl_truth_ingest import compute_solar_altitude_deg, is_nl_nighttime_hour

        # 15:00Z = 11:30 NST (daytime), 03:00Z = 23:30 NST (dark) in both winter & summer.
        self.assertGreater(compute_solar_altitude_deg(48.9, -56.0, datetime(2026, 6, 21, 15, 0, tzinfo=timezone.utc)), -6.0)
        self.assertFalse(is_nl_nighttime_hour("2026-06-21T15:00:00Z"))
        self.assertFalse(is_nl_nighttime_hour("2026-01-15T15:00:00Z"))
        self.assertTrue(is_nl_nighttime_hour("2026-06-21T03:00:00Z"))
        self.assertTrue(is_nl_nighttime_hour("2026-01-15T03:00:00Z"))

        x_axis, y_axis = _make_synthetic_goes_axes(ny=12, nx=14)
        fetched_urls: list[str] = []

        def _fetcher(url: str) -> bytes:
            fetched_urls.append(url)
            if "list-type=2" in url:
                import re
                m = re.search(r"2026%2F015%2F(\d{2})%2F", url)
                if not m:
                    raise AssertionError(f"Unexpected list URL: {url}")
                hh = m.group(1)
                if not is_nl_nighttime_hour(f"2026-01-15T{hh}:00:00Z"):
                    raise AssertionError(f"Daytime hour should not have been fetched: {url}")
                key = f"ABI-L2-ACMF/2026/015/{hh}/OR_ABI-L2-ACMF-M6_G19_s2026015{hh}00200_e2026015{hh}09500_c2026015{hh}10200.nc"
                return (
                    f"<ListBucketResult><IsTruncated>false</IsTruncated>"
                    f"<Contents><Key>{key}</Key></Contents></ListBucketResult>"
                ).encode("utf-8")
            return b"nc-bytes"

        def _decoder(raw: bytes, product: str, key_info: GoesKeyInfo) -> GoesScene:
            return GoesScene(
                product=product,
                data=np.zeros((12, 14), dtype=np.float32),
                dqf=np.zeros((12, 14), dtype=np.uint8),
                x=x_axis,
                y=y_axis,
                projection=GOES19_DEFAULT_PROJECTION,
                scan_start_utc=key_info.scan_start_utc,
                scan_end_utc=key_info.scan_end_utc,
                created_utc=key_info.created_utc,
            )

        with NLArchive(self.archive_dir) as arc:
            summary = sync_once(
                arc,
                start_utc="2026-01-15T03:00:00Z",
                end_utc="2026-01-15T16:00:00Z",
                sources=(GOES19_SOURCE_ID,),
                goes_products=("ABI-L2-ACMF",),
                goes_fetcher=_fetcher,
                goes_decoder=_decoder,
                now_utc="2026-01-16T00:00:00Z",
                max_workers=4,
                night_only=True,
            )
            self.assertEqual(summary["status"], "ok")
            self.assertTrue(summary["night_only"])
            self.assertGreater(summary["skipped_daytime_hours"], 0)
            self.assertEqual(summary["sources"][GOES19_SOURCE_ID]["skipped_daytime_hours"], summary["skipped_daytime_hours"])
            self.assertFalse(any("2026%2F015%2F15%2F" in u for u in fetched_urls))
            self.assertTrue(any("2026%2F015%2F03%2F" in u for u in fetched_urls))

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main([
                "--start-utc", "2026-01-15T03:00:00Z",
                "--end-utc", "2026-01-15T16:00:00Z",
                "--night-only",
                "--workers", "4",
                "--dry-run",
            ])
        self.assertEqual(rc, 0)
        plan = json.loads(buf.getvalue())
        self.assertTrue(plan["night_only"])
        self.assertEqual(plan["max_workers"], 4)
        self.assertGreater(plan["skipped_daytime_hours"], 0)

    def test_cli_dry_run_offline(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main([
                "--start-utc", "2026-06-21T15:00:00Z",
                "--end-utc", "2026-06-21T17:00:00Z",
                "--dry-run",
            ])
        self.assertEqual(rc, 0)
        plan = json.loads(buf.getvalue())
        self.assertTrue(plan["dry_run"])
        self.assertEqual(plan["goes_hour_count"], 3)
        _assert_privacy_clean(plan, self.forbidden_paths)

    def test_existing_goes_hours_uses_public_existing_grid_slices_directly(self) -> None:
        import inspect
        from types import SimpleNamespace
        from avalon import nl_truth_ingest
        from avalon.nl_truth_ingest import _existing_goes_hours

        self.assertNotIn("_read_conn", inspect.getsource(nl_truth_ingest))

        seen_kwargs: list[dict] = []
        with NLArchive(self.archive_dir / "goes_pub") as arc:
            arr = np.full((2, 2), 1.0, dtype=np.float32)
            for valid_s in ("2026-06-21T15:05:00Z", "2026-06-21T17:00:00Z"):
                arc.put_grid_slice(
                    source=GOES19_SOURCE_ID,
                    field="acm",
                    array=arr,
                    run_utc=valid_s,
                    release_utc=valid_s,
                    received_utc=valid_s,
                    valid_utc=valid_s,
                    revision="v1",
                    units="1",
                )
            real_fn = arc.existing_grid_slices

            def _spy(source, **kwargs):
                seen_kwargs.append({"source": source, **kwargs})
                return real_fn(source, **kwargs)

            # Exposes the public lookup and nothing else, so any private access fails.
            found = _existing_goes_hours(
                SimpleNamespace(existing_grid_slices=_spy),  # type: ignore[arg-type]
                products=("ABI-L2-ACMF",),
                start_utc="2026-06-21T15:00:00Z",
                end_utc="2026-06-21T16:00:00Z",
            )
            self.assertEqual(found, {("acm", "2026-06-21T15:00:00Z")})
            self.assertEqual(len(seen_kwargs), 1)
            self.assertEqual(seen_kwargs[0]["start_valid_utc"], "2026-06-21T15:00:00Z")
            self.assertEqual(seen_kwargs[0]["end_valid_utc"], "2026-06-21T17:00:00Z")

        # Minimal test double without existing_grid_slices returns empty set cleanly.
        self.assertEqual(
            _existing_goes_hours(
                object(),  # type: ignore[arg-type]
                products=("ABI-L2-ACMF",),
                start_utc="2026-06-21T15:00:00Z",
                end_utc="2026-06-21T16:00:00Z",
            ),
            set(),
        )


if __name__ == "__main__":
    unittest.main()
