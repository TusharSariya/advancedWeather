"""100% offline unit tests for avalon.nl_hrdps_ingest (M7.3.1 / #905)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

from avalon.nl_archive import (
    CODEC_BLOSC2_ZSTD,
    NLArchive,
    NL_ISLAND_BBOX,
)
from avalon.nl_hrdps_ingest import (
    DynamicalCatalogLoader,
    DynamicalZarrBackend,
    HRDPS_DYNAMICAL_START_UTC,
    HRDPS_GAP_REASON_DYNAMICAL_RUN_ABSENT,
    HRDPS_GAP_REASON_PRE_DYNAMICAL,
    HRDPS_SOURCE_ID,
    HRDPSIngestError,
    LocalCaSPArBackend,
    MSCDatamartBackend,
    build_datamart_url,
    compute_coverage_gaps,
    crop_to_nl_bbox,
    decode_hrdps_grib2,
    load_hrdps_point_series,
    main as cli_main,
    parse_lead_hours,
    snapshot_role_for_run,
    sync_once,
)
from avalon.provider_cache_policy import FORBIDDEN_COORDINATE_KEYS, PROBABILITY_CLAIM_STATUS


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
        for token in (".sqlite", "catalogs/"):
            assert token not in obj, f"Database filename leaked at {path}"


def _build_synthetic_grib2(
    *,
    field: str,
    run_utc: str,
    lead_hour: int,
    values: np.ndarray,
    lat_first: float = 53.0,
    lat_last: float = 45.0,
    lon_first: float = 299.0,  # -61°W in 0..360 convention
    lon_last: float = 309.0,   # -51°W in 0..360 convention
    missing_mask: np.ndarray | None = None,
    missing_value: float = 9999.0,
    cloud_level_type: str = "surface",
) -> bytes:
    """Create a valid in-memory GRIB2 rotated_ll message via eccodes."""
    import eccodes as ec  # type: ignore[import-untyped]

    triplet_map = {
        "total_cloud_cover": (0, 6, 1, cloud_level_type, 0),
        "temperature_2m": (0, 0, 0, "heightAboveGround", 2),
        "relative_humidity_2m": (0, 1, 1, "heightAboveGround", 2),
        "wind_speed_10m": (0, 2, 1, "heightAboveGround", 10),
        "visibility": (0, 19, 0, "surface", 0),
    }
    disc, cat, num, level_type, level_val = triplet_map[field]
    nj, ni = values.shape
    dt = datetime.fromisoformat(run_utc.replace("Z", "+00:00")).astimezone(timezone.utc)

    h = ec.codes_grib_new_from_samples("rotated_ll_sfc_grib2")
    try:
        ec.codes_set(h, "discipline", disc)
        ec.codes_set(h, "parameterCategory", cat)
        ec.codes_set(h, "parameterNumber", num)
        ec.codes_set(h, "typeOfLevel", level_type)
        ec.codes_set(h, "level", level_val)
        ec.codes_set(h, "dataDate", int(dt.strftime("%Y%m%d")))
        ec.codes_set(h, "dataTime", int(dt.strftime("%H%M")))
        ec.codes_set(h, "stepType", "instant")
        ec.codes_set(h, "stepUnits", "h")
        ec.codes_set(h, "startStep", int(lead_hour))
        ec.codes_set(h, "endStep", int(lead_hour))

        # Unrotated southern pole (-90, 0) gives known geographic lat/lon in rotated_ll.
        ec.codes_set(h, "latitudeOfSouthernPoleInDegrees", -90.0)
        ec.codes_set(h, "longitudeOfSouthernPoleInDegrees", 0.0)
        ec.codes_set(h, "angleOfRotationInDegrees", 0.0)
        ec.codes_set(h, "Ni", int(ni))
        ec.codes_set(h, "Nj", int(nj))
        ec.codes_set(h, "latitudeOfFirstGridPointInDegrees", float(lat_first))
        ec.codes_set(h, "latitudeOfLastGridPointInDegrees", float(lat_last))
        ec.codes_set(h, "longitudeOfFirstGridPointInDegrees", float(lon_first))
        ec.codes_set(h, "longitudeOfLastGridPointInDegrees", float(lon_last))
        ec.codes_set(h, "iDirectionIncrementInDegrees", abs(lon_last - lon_first) / max(1, ni - 1))
        ec.codes_set(h, "jDirectionIncrementInDegrees", abs(lat_first - lat_last) / max(1, nj - 1))

        flat = np.asarray(values, dtype=np.float64).ravel().copy()
        if missing_mask is not None and np.any(missing_mask):
            ec.codes_set(h, "bitmapPresent", 1)
            ec.codes_set(h, "missingValue", float(missing_value))
            flat[np.asarray(missing_mask, dtype=bool).ravel()] = float(missing_value)
        else:
            ec.codes_set(h, "bitmapPresent", 0)
        ec.codes_set_values(h, flat)
        return bytes(ec.codes_get_message(h))
    finally:
        ec.codes_release(h)


def _make_synthetic_zarr_run(
    *,
    lead_hours: list[int],
    cloud_bias: float = 0.0,
    lead0_nan: bool = True,
    shape: tuple[int, int] = (17, 21),
    release_utc: str | None = None,
) -> dict[str, object]:
    """Create a synthetic regular-lat/lon grid slightly wider than NL_ISLAND_BBOX."""
    lat = np.linspace(45.0, 53.0, shape[0], dtype=np.float64)
    lon = np.linspace(299.0, 309.0, shape[1], dtype=np.float64)  # 0..360°E -> -61..-51°W
    t_len = len(lead_hours)
    tcdc = np.zeros((t_len, shape[0], shape[1]), dtype=np.float32)
    tmp = np.zeros((t_len, shape[0], shape[1]), dtype=np.float32)
    rh = np.zeros((t_len, shape[0], shape[1]), dtype=np.float32)
    u10 = np.zeros((t_len, shape[0], shape[1]), dtype=np.float32)
    v10 = np.zeros((t_len, shape[0], shape[1]), dtype=np.float32)

    for i, lh in enumerate(lead_hours):
        if lead0_nan and lh == 0:
            tcdc[i] = np.nan
        else:
            tcdc[i] = np.clip(25.0 + cloud_bias + lh * 1.5, 0.0, 100.0)
        tmp[i] = 273.15 + 5.0 + lh * 0.25
        rh[i] = np.clip(60.0 + lh * 0.5, 0.0, 100.0)
        u10[i] = 3.0 + lh * 0.1
        v10[i] = -4.0

    # Set one interior cell to exact 0.0% clear sky at lead > 0 to prove 0 != NaN.
    if t_len > 1:
        tcdc[1, shape[0] // 2, shape[1] // 2] = 0.0

    out: dict[str, object] = {
        "lead_hours": lead_hours,
        "lat": lat,
        "lon": lon,
        "variables": {
            "total_cloud_cover_atmosphere": {"data": tcdc, "units": "%"},
            "temperature_2m": {"data": tmp, "units": "K"},
            "relative_humidity_2m": {"data": rh, "units": "%"},
            "wind_u_10m": {"data": u10, "units": "m s**-1"},
            "wind_v_10m": {"data": v10, "units": "m s**-1"},
        },
    }
    if release_utc is not None:
        out["release_utc"] = release_utc
    return out


class _FakeArray:
    """The few DataArray operations the catalog loader uses, so xarray is not needed."""

    def __init__(self, values: np.ndarray, dims: tuple[str, ...], units: str, reads: list[str], name: str) -> None:
        self._values = values
        self._dims = dims
        self.attrs = {"units": units}
        self._reads = reads
        self._name = name

    def isel(self, **indexers: object) -> "_FakeArray":
        picked = self._values[tuple(indexers.get(d, slice(None)) for d in self._dims)]
        dims = tuple(d for d in self._dims if not isinstance(indexers.get(d), int))
        return _FakeArray(picked, dims, self.attrs["units"], self._reads, self._name)

    @property
    def values(self) -> np.ndarray:
        self._reads.append(self._name)
        return self._values


class _FakeCatalogDataset:
    """Synthetic north-up HRDPS dataset with the variable names and units dynamical.org publishes."""

    def __init__(self, runs: list[str], *, empty_runs: tuple[str, ...] = ()) -> None:
        self.reads: list[str] = []
        lat, lon = np.meshgrid(np.linspace(53.0, 45.0, 17), np.linspace(-61.0, -51.0, 21), indexing="ij")
        dims = ("init_time", "lead_time", "y", "x")
        base = np.broadcast_to(lat.astype(np.float32), (len(runs), 4, 17, 21))
        cloud = base.copy()
        cloud[:, 0] = np.nan
        temp, wind = base - 40.0, base / 10.0
        for run in empty_runs:
            for arr in (cloud, temp, wind):
                arr[runs.index(run)] = np.nan
        self._arrays = {
            "latitude": _FakeArray(lat, ("y", "x"), "degree_north", self.reads, "latitude"),
            "longitude": _FakeArray(lon, ("y", "x"), "degree_east", self.reads, "longitude"),
            "init_time": _FakeArray(
                np.array([r.rstrip("Z") for r in runs], dtype="datetime64[ns]"), ("init_time",), "", self.reads, "init_time"
            ),
            "lead_time": _FakeArray(
                np.arange(4).astype("timedelta64[h]").astype("timedelta64[us]"), ("lead_time",), "", self.reads, "lead_time"
            ),
            "total_cloud_cover_atmosphere": _FakeArray(cloud, dims, "percent", self.reads, "cloud"),
            "temperature_2m": _FakeArray(temp, dims, "degree_Celsius", self.reads, "temp"),
            "wind_speed_10m": _FakeArray(wind, dims, "m s-1", self.reads, "wind"),
        }
        self.data_vars = ("total_cloud_cover_atmosphere", "temperature_2m", "wind_speed_10m")

    def __getitem__(self, name: str) -> _FakeArray:
        return self._arrays[name]


class TestNLHRDPSIngest(unittest.TestCase):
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
        self.caspar_dir = Path(self.tmp.name) / "caspar"
        self.caspar_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._audit_active = False
        self.assertEqual(self._blocked_net, [], f"Network attempts detected: {self._blocked_net}")
        self.tmp.cleanup()

    def test_crop_and_helpers(self) -> None:
        self.assertEqual(snapshot_role_for_run("2026-12-20T18:00:00Z"), "both")
        self.assertEqual(snapshot_role_for_run("2026-12-20T00:00:00Z"), "latest_valid")
        self.assertEqual(snapshot_role_for_run("2026-12-20T06:00:00Z"), "latest_valid")
        self.assertEqual(snapshot_role_for_run("2026-12-20T12:00:00Z"), "latest_valid")
        self.assertEqual(parse_lead_hours("0,3-5,24"), [0, 3, 4, 5, 24])

        url = build_datamart_url("2026-12-20T18:00:00Z", "total_cloud_cover", 6)
        self.assertIn("20261220/WXO-DD/model_hrdps/continental/2.5km/18/006/", url)
        self.assertIn("MSC_HRDPS_TCDC_Sfc_RLatLon0.0225_PT006H.grib2", url)

        lat = np.linspace(44.0, 54.0, 21)
        lon = np.linspace(298.0, 310.0, 25)  # 0..360°E
        arr = np.arange(21 * 25, dtype=np.float32).reshape(21, 25)
        arr[10, 12] = np.nan
        cropped, meta, ext = crop_to_nl_bbox(arr, lat, lon, bbox=NL_ISLAND_BBOX)
        self.assertEqual(ext, {})
        self.assertTrue(all(NL_ISLAND_BBOX["lat_min"] <= x <= NL_ISLAND_BBOX["lat_max"] for x in meta["lat_axis"]))
        self.assertTrue(all(NL_ISLAND_BBOX["lon_min"] <= x <= NL_ISLAND_BBOX["lon_max"] for x in meta["lon_axis"]))
        self.assertEqual(cropped.shape, (len(meta["lat_axis"]), len(meta["lon_axis"])))
        self.assertEqual(int(np.sum(~np.isfinite(cropped))), 1)

    def test_datamart_grib2_decode_crop_and_blosc2_roundtrip(self) -> None:
        run_utc = "2026-12-20T18:00:00Z"
        now_utc = "2026-12-20T20:00:00Z"
        nj, ni = 17, 21
        tcdc = np.full((nj, ni), 62.5, dtype=np.float32)
        tcdc[8, 10] = 0.0  # clear pixel
        miss = np.zeros((nj, ni), dtype=bool)
        miss[7, 9] = True  # missing pixel inside NL bbox

        tmp_arr = np.full((nj, ni), 271.45, dtype=np.float32)
        rh_arr = np.full((nj, ni), 84.5, dtype=np.float32)
        wind_arr = np.full((nj, ni), 12.34, dtype=np.float32)
        vis_arr = np.full((nj, ni), 16100.0, dtype=np.float32)

        payloads = {
            "TCDC": _build_synthetic_grib2(
                field="total_cloud_cover", run_utc=run_utc, lead_hour=3, values=tcdc, missing_mask=miss
            ),
            "TMP": _build_synthetic_grib2(
                field="temperature_2m", run_utc=run_utc, lead_hour=3, values=tmp_arr
            ),
            "RH": _build_synthetic_grib2(
                field="relative_humidity_2m", run_utc=run_utc, lead_hour=3, values=rh_arr
            ),
            "WIND": _build_synthetic_grib2(
                field="wind_speed_10m", run_utc=run_utc, lead_hour=3, values=wind_arr
            ),
            "VIS": _build_synthetic_grib2(
                field="visibility", run_utc=run_utc, lead_hour=3, values=vis_arr
            ),
        }

        def fake_fetch(url: str) -> bytes:
            for code, data in payloads.items():
                if f"_{code}_" in url:
                    return data
            raise FileNotFoundError(url)

        backend = MSCDatamartBackend(fetch_fn=fake_fetch)
        with NLArchive(self.archive_dir, prefer_blosc2=True) as arc:
            summary = sync_once(
                arc,
                run_utcs=[run_utc],
                fields=("total_cloud_cover", "temperature_2m", "relative_humidity_2m", "wind_speed_10m", "visibility"),
                lead_hours=(3,),
                backends=[backend],
                now_utc=now_utc,
            )
            self.assertEqual(summary["status"], "ok")
            self.assertEqual(summary["slices_written"], 5)
            self.assertEqual(summary["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
            _assert_no_forbidden_keys_or_paths(summary, [self.tmp.name])

            valid_utc = "2026-12-20T21:00:00Z"
            cloud_rec = arc.get_departure_18z(HRDPS_SOURCE_ID, "total_cloud_cover", valid_utc, mode="any")
            self.assertIsNotNone(cloud_rec)
            assert cloud_rec is not None
            self.assertEqual(cloud_rec.snapshot_role, "both")
            self.assertEqual(cloud_rec.stored_dtype, "uint8")
            self.assertEqual(cloud_rec.codec, CODEC_BLOSC2_ZSTD)
            self.assertEqual(cloud_rec.units, "%")
            assert cloud_rec.array is not None
            # Missing pixel preserved as NaN; clear pixel preserved as 0.0.
            self.assertEqual(int(np.sum(np.isnan(cloud_rec.array))), 1)
            self.assertEqual(int(np.sum(cloud_rec.array == 0.0)), 1)
            self.assertAlmostEqual(float(np.nanmax(cloud_rec.array)), 62.5, delta=0.5)

            tmp_rec = arc.get_latest_valid(HRDPS_SOURCE_ID, "temperature_2m", valid_utc, mode="any")
            assert tmp_rec is not None and tmp_rec.array is not None
            self.assertEqual(tmp_rec.stored_dtype, "int16")
            self.assertAlmostEqual(float(np.nanmean(tmp_rec.array)), 271.45, delta=0.02)

            rh_rec = arc.get_latest_valid(HRDPS_SOURCE_ID, "relative_humidity_2m", valid_utc, mode="any")
            assert rh_rec is not None and rh_rec.array is not None
            self.assertEqual(rh_rec.stored_dtype, "uint8")
            self.assertAlmostEqual(float(np.nanmean(rh_rec.array)), 84.5, delta=0.5)

            wind_rec = arc.get_latest_valid(HRDPS_SOURCE_ID, "wind_speed_10m", valid_utc, mode="any")
            assert wind_rec is not None and wind_rec.array is not None
            self.assertEqual(wind_rec.stored_dtype, "int16")
            self.assertAlmostEqual(float(np.nanmean(wind_rec.array)), 12.34, delta=0.02)

            vis_rec = arc.get_latest_valid(HRDPS_SOURCE_ID, "visibility", valid_utc, mode="any")
            assert vis_rec is not None and vis_rec.array is not None
            self.assertAlmostEqual(float(np.nanmean(vis_rec.array)), 16100.0, delta=15.0)

            integrity = arc.verify_integrity(check_blobs=True)
            self.assertTrue(integrity["ok"])

    def test_datamart_optional_visibility_missing_and_grib_rejection(self) -> None:
        run_utc = "2026-12-20T12:00:00Z"
        now_utc = "2026-12-20T15:00:00Z"
        tcdc_bytes = _build_synthetic_grib2(
            field="total_cloud_cover",
            run_utc=run_utc,
            lead_hour=1,
            values=np.full((17, 21), 50.0, dtype=np.float32),
        )

        def fake_fetch(url: str) -> bytes:
            if "_TCDC_" in url:
                return tcdc_bytes
            raise FileNotFoundError("VIS not published")

        backend = MSCDatamartBackend(fetch_fn=fake_fetch)
        with NLArchive(self.archive_dir) as arc:
            summary = sync_once(
                arc,
                run_utcs=[run_utc],
                fields=("total_cloud_cover", "visibility"),
                lead_hours=(1,),
                backends=[backend],
                now_utc=now_utc,
            )
            self.assertEqual(summary["status"], "ok")
            self.assertEqual(summary["slices_written"], 1)
            self.assertIn("visibility@PT001H", summary["missing_fields"])
            self.assertIsNone(arc.get_latest_valid(HRDPS_SOURCE_ID, "visibility", "2026-12-20T13:00:00Z", mode="any"))

        # Wrong field triplet must raise (ADR 0002 strict validation).
        with self.assertRaises(HRDPSIngestError) as ctx:
            decode_hrdps_grib2(tcdc_bytes, field="temperature_2m", received_utc=now_utc)
        self.assertEqual(ctx.exception.code, "field_mismatch")

        # Truncated/corrupt framing must raise.
        with self.assertRaises(HRDPSIngestError) as ctx2:
            decode_hrdps_grib2(b"GRIBbad", field="total_cloud_cover", received_utc=now_utc)
        self.assertEqual(ctx2.exception.code, "malformed_grib2")

        # Verify entireAtmosphere resolves directly to '%' while surface records decoder_units_raw='unknown'.
        tcdc_atm_bytes = _build_synthetic_grib2(
            field="total_cloud_cover",
            run_utc=run_utc,
            lead_hour=1,
            values=np.full((17, 21), 45.0, dtype=np.float32),
            cloud_level_type="entireAtmosphere",
        )
        slc_atm = decode_hrdps_grib2(tcdc_atm_bytes, field="total_cloud_cover", received_utc=now_utc)
        self.assertEqual(slc_atm.units, "%")
        self.assertEqual(slc_atm.extra_meta["decoder_units_raw"], "%")
        slc_sfc = decode_hrdps_grib2(tcdc_bytes, field="total_cloud_cover", received_utc=now_utc)
        self.assertEqual(slc_sfc.units, "%")
        self.assertEqual(slc_sfc.extra_meta["decoder_units_raw"], "unknown")

    def test_dynamical_lead0_nan_preserved_and_causal_cutoff_isolation(self) -> None:
        run_18z = "2026-08-15T18:00:00Z"
        run_00z = "2026-08-16T00:00:00Z"
        valid_00z = "2026-08-16T00:00:00Z"
        valid_03z = "2026-08-16T03:00:00Z"
        now_utc = "2026-12-20T00:00:00Z"

        ds_map = {
            run_18z: _make_synthetic_zarr_run(
                lead_hours=[0, 6, 9],
                cloud_bias=10.0,
                lead0_nan=True,
                release_utc="2026-08-15T19:30:00Z",
            ),
            run_00z: _make_synthetic_zarr_run(
                lead_hours=[0, 3],
                cloud_bias=60.0,
                lead0_nan=True,
                release_utc="2026-08-16T01:30:00Z",
            ),
        }
        backend = DynamicalZarrBackend(dataset_loader=lambda r: ds_map[r])

        with NLArchive(self.archive_dir, prefer_blosc2=True) as arc:
            # First write run_18z with receipt at 2026-08-15T19:45:00Z.
            summary1 = sync_once(
                arc,
                run_utcs=[run_18z],
                lead_hours=(0, 6, 9),
                backends=[backend],
                now_utc="2026-08-15T19:45:00Z",
            )
            self.assertEqual(summary1["status"], "ok")
            # 6 fields (tcc, tmp, rh, u, v, speed) x 3 leads = 18 slices
            self.assertEqual(summary1["slices_written"], 18)

            # Verify lead_time=0 cloud is NaN (never coerced to 0.0!).
            lead0_rec = arc.get_departure_18z(
                HRDPS_SOURCE_ID,
                "total_cloud_cover",
                "2026-08-15T18:00:00Z",
                mode="historical_replay",
            )
            assert lead0_rec is not None and lead0_rec.array is not None
            self.assertTrue(np.all(np.isnan(lead0_rec.array)))
            self.assertTrue(lead0_rec.extra_meta["lead_zero_cloud_nan"])
            self.assertEqual(lead0_rec.extra_meta["quality_flag"], "lead_time_0_cloud_missing")
            self.assertEqual(lead0_rec.snapshot_role, "both")

            # Now write the later 00Z run (received 2026-08-16T01:45:00Z) which supersedes latest_valid for 03Z.
            summary2 = sync_once(
                arc,
                run_utcs=[run_00z],
                lead_hours=(0, 3),
                backends=[backend],
                now_utc="2026-08-16T01:45:00Z",
            )
            self.assertEqual(summary2["status"], "ok")

            # 00Z run must be stored as latest_valid (never departure_18z!).
            rec_00z_lead0 = arc.get_latest_valid(
                HRDPS_SOURCE_ID, "total_cloud_cover", valid_00z, mode="historical_replay"
            )
            assert rec_00z_lead0 is not None and rec_00z_lead0.array is not None
            self.assertEqual(rec_00z_lead0.snapshot_role, "latest_valid")
            self.assertTrue(np.all(np.isnan(rec_00z_lead0.array)))

            # Causal query at 18Z decision cutoff (2026-08-15T20:00:00Z) MUST NOT see 00Z run!
            st_johns_lat, st_johns_lon = 47.56, -52.71
            as_of_18z = load_hrdps_point_series(
                arc,
                st_johns_lat,
                st_johns_lon,
                "2026-08-15T18:00:00Z",
                valid_03z,
                decision_cutoff_utc="2026-08-15T20:00:00Z",
                fields=("total_cloud_cover", "wind_speed_10m"),
                now_utc=now_utc,
            )
            _assert_no_forbidden_keys_or_paths(as_of_18z, [self.tmp.name])
            self.assertFalse(as_of_18z["has_coverage_gap"])
            tcc_18z = as_of_18z["fields"]["total_cloud_cover"]["series"]
            self.assertTrue(all(pt["run_utc"] == run_18z for pt in tcc_18z))
            # lead_time=0 must surface as value=None, is_missing=True (NEVER 0.0!).
            self.assertIsNone(tcc_18z[0]["value"])
            self.assertTrue(tcc_18z[0]["is_missing"])
            self.assertTrue(tcc_18z[0]["lead_zero_cloud_nan"])

            # Verify derived wind speed matches hypot(u, v) at lead=6.
            ws_18z = as_of_18z["fields"]["wind_speed_10m"]["series"]
            self.assertAlmostEqual(ws_18z[1]["value"], float(np.hypot(3.6, -4.0)), delta=0.02)

            # Querying with snapshot_role="departure_18z" AFTER 00Z arrival STILL returns only 18Z!
            dep_after = load_hrdps_point_series(
                arc,
                st_johns_lat,
                st_johns_lon,
                "2026-08-15T18:00:00Z",
                valid_03z,
                decision_cutoff_utc="2026-08-16T12:00:00Z",
                snapshot_role="departure_18z",
                fields=("total_cloud_cover",),
                now_utc=now_utc,
            )
            tcc_dep = dep_after["fields"]["total_cloud_cover"]["series"]
            self.assertTrue(all(pt["run_utc"] == run_18z for pt in tcc_dep))

            # Querying with snapshot_role="latest_valid" AFTER 00Z arrival sees the newer 00Z run!
            latest_after = load_hrdps_point_series(
                arc,
                st_johns_lat,
                st_johns_lon,
                valid_03z,
                valid_03z,
                decision_cutoff_utc="2026-08-16T12:00:00Z",
                snapshot_role="latest_valid",
                fields=("total_cloud_cover",),
                now_utc=now_utc,
            )
            self.assertEqual(latest_after["fields"]["total_cloud_cover"]["series"][0]["run_utc"], run_00z)

    def test_pre_2026_07_09_coverage_gap_caspar_and_resumable_checkpointing(self) -> None:
        gaps = compute_coverage_gaps("2025-12-01T00:00:00Z", "2026-08-01T00:00:00Z")
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0].reason, HRDPS_GAP_REASON_PRE_DYNAMICAL)
        self.assertEqual(gaps[0].start_utc, "2025-12-01T00:00:00Z")
        self.assertEqual(gaps[0].end_utc, "2026-07-08T23:59:59Z")

        # Supply one local CaSPAr GRIB2 file for 2026-03-10T18Z, leave 2026-03-11T18Z uncovered.
        caspar_run = "2026-03-10T18:00:00Z"
        uncovered_run = "2026-03-11T18:00:00Z"
        dyn_run = "2026-07-10T18:00:00Z"
        now_utc = "2026-12-20T00:00:00Z"

        caspar_file = self.caspar_dir / "HRDPS_20260310T18Z_TCDC_Sfc.grib2"
        caspar_file.write_bytes(
            _build_synthetic_grib2(
                field="total_cloud_cover",
                run_utc=caspar_run,
                lead_hour=6,
                values=np.full((17, 21), 40.0, dtype=np.float32),
            )
        )

        dyn_calls: list[str] = []

        def dyn_loader(run_utc: str) -> dict[str, object]:
            dyn_calls.append(run_utc)
            return _make_synthetic_zarr_run(lead_hours=[0, 6], lead0_nan=True)

        backends = [
            DynamicalZarrBackend(dataset_loader=dyn_loader),
            LocalCaSPArBackend(self.caspar_dir),
        ]

        with NLArchive(self.archive_dir) as arc:
            # First run: process pre-boundary + dynamical runs.
            s1 = sync_once(
                arc,
                run_utcs=[caspar_run, uncovered_run, dyn_run],
                fields=("total_cloud_cover",),
                lead_hours=(0, 6),
                backends=backends,
                now_utc=now_utc,
            )
            self.assertEqual(s1["status"], "partial")
            self.assertEqual(s1["covered_pre_boundary_runs"], 1)
            self.assertEqual(dyn_calls, [dyn_run])
            # Uncovered 2026-03-11 must remain explicitly flagged as pre-2026-07-09 gap!
            self.assertTrue(any(g["reason"] == HRDPS_GAP_REASON_PRE_DYNAMICAL for g in s1["coverage_gaps"]))
            # Verify CaSPAr date is NOT in the gap list while uncovered date IS.
            self.assertTrue(
                any(g["start_utc"].startswith("2026-03-11") for g in s1["coverage_gaps"])
            )
            self.assertFalse(
                any(g["start_utc"].startswith("2026-03-10") for g in s1["coverage_gaps"])
            )
            _assert_no_forbidden_keys_or_paths(s1, [self.tmp.name, str(self.caspar_dir)])

            cp = arc.get_sync_checkpoint(HRDPS_SOURCE_ID)
            self.assertIsNotNone(cp)
            assert cp is not None
            self.assertEqual(cp.status, "partial")
            self.assertTrue(cp.cursor["has_pre_2026_07_09_gap"])
            self.assertIn(caspar_run, cp.cursor["completed_runs"])
            self.assertIn(dyn_run, cp.cursor["completed_runs"])

            # Second resumed run MUST skip already-completed runs (zero extra loader calls!).
            s2 = sync_once(
                arc,
                run_utcs=[caspar_run, uncovered_run, dyn_run],
                fields=("total_cloud_cover",),
                lead_hours=(0, 6),
                backends=backends,
                now_utc=now_utc,
                resume=True,
            )
            self.assertEqual(s2["runs_skipped_resumed"], 2)
            self.assertEqual(s2["slices_written"], 0)
            self.assertEqual(len(dyn_calls), 1)  # no redundant fetch!

            # Read-only coverage-report CLI command must work cleanly offline.
            import io
            from contextlib import redirect_stdout

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(
                    [
                        "--archive-dir",
                        str(self.archive_dir),
                        "--coverage-report",
                        "--start-utc",
                        "2025-12-01T00:00:00Z",
                        "--end-utc",
                        "2026-12-01T00:00:00Z",
                    ]
                )
            self.assertEqual(rc, 0)
            report = json.loads(buf.getvalue())
            self.assertEqual(report["hrdps_dynamical_start_utc"], HRDPS_DYNAMICAL_START_UTC)
            self.assertEqual(report["coverage_gaps"][0]["reason"], HRDPS_GAP_REASON_PRE_DYNAMICAL)
            self.assertIsNotNone(report["checkpoint"])
            _assert_no_forbidden_keys_or_paths(report, [self.tmp.name])

    def test_large_curvilinear_external_geometry_roundtrip(self) -> None:
        # Exercise external shared geometry path (> INLINE_CURVILINEAR_MAX_CELLS = 16384).
        lat_1d = np.linspace(46.6, 51.6, 140)
        lon_1d = np.linspace(-59.4, -52.6, 140)
        lon_2d, lat_2d = np.meshgrid(lon_1d, lat_1d)
        data = np.full((140, 140), 77.0, dtype=np.float32)
        cropped, meta, ext = crop_to_nl_bbox(data, lat_2d, lon_2d, bbox=NL_ISLAND_BBOX)
        self.assertEqual(cropped.shape, (140, 140))
        self.assertNotIn("lat_grid", meta)
        self.assertIn("lat_grid", ext)

        from avalon.nl_hrdps_ingest import DecodedHRDPSSlice, HRDPS_DYNAMICAL_ATTRIBUTION, HRDPS_DYNAMICAL_LICENCE, write_hrdps_slice

        with NLArchive(self.archive_dir) as arc:
            slc = DecodedHRDPSSlice(
                field="total_cloud_cover",
                data=cropped,
                run_utc="2026-09-01T18:00:00Z",
                release_utc="2026-09-01T19:00:00Z",
                received_utc="2026-09-01T19:10:00Z",
                valid_utc="2026-09-01T21:00:00Z",
                lead_hour=3,
                units="%",
                grid_id="nl-island-hrdps-large-test",
                grid_meta=meta,
                backend="dynamical_zarr",
                provider_attribution=HRDPS_DYNAMICAL_ATTRIBUTION,
                licence=HRDPS_DYNAMICAL_LICENCE,
                extra_meta={"_external_grid_geometry": ext},
            )
            write_hrdps_slice(arc, slc)

            pts = load_hrdps_point_series(
                arc,
                47.56,
                -52.71,
                "2026-09-01T21:00:00Z",
                "2026-09-01T21:00:00Z",
                decision_cutoff_utc="2026-09-01T22:00:00Z",
                fields=("total_cloud_cover",),
            )
            self.assertEqual(pts["fields"]["total_cloud_cover"]["count"], 1)
            self.assertAlmostEqual(pts["fields"]["total_cloud_cover"]["series"][0]["value"], 77.0, delta=0.5)
            _assert_no_forbidden_keys_or_paths(pts, [self.tmp.name])


    def test_parallel_workers_match_serial_and_skip_archived_leads(self) -> None:
        import threading

        run_utc = "2026-12-20T18:00:00Z"
        now_utc = "2026-12-20T20:00:00Z"
        leads = (0, 3, 6, 9, 12)
        payloads: dict[int, bytes] = {
            lh: _build_synthetic_grib2(
                field="total_cloud_cover",
                run_utc=run_utc,
                lead_hour=lh,
                values=np.full((17, 21), float(10 + lh * 5), dtype=np.float32),
            )
            for lh in leads
        }
        lock = threading.Lock()
        call_count = {"n": 0}

        def fake_fetch(url: str) -> bytes:
            with lock:
                call_count["n"] += 1
            for lh, blob in payloads.items():
                if f"PT{lh:03d}H" in url:
                    return blob
            raise FileNotFoundError(url)

        backend = MSCDatamartBackend(fetch_fn=fake_fetch)
        with NLArchive(self.archive_dir / "hrdps-serial") as arc1, NLArchive(self.archive_dir / "hrdps-par") as arc4:
            s1 = sync_once(
                arc1,
                run_utcs=[run_utc],
                fields=("total_cloud_cover",),
                lead_hours=leads,
                backends=[backend],
                now_utc=now_utc,
                max_workers=1,
            )
            calls_serial = call_count["n"]
            call_count["n"] = 0
            s4 = sync_once(
                arc4,
                run_utcs=[run_utc],
                fields=("total_cloud_cover",),
                lead_hours=leads,
                backends=[backend],
                now_utc=now_utc,
                max_workers=4,
            )
            self.assertEqual(s1["status"], "ok")
            self.assertEqual(s4["status"], "ok")
            self.assertEqual(s1["slices_written"], len(leads))
            self.assertEqual(s4["slices_written"], len(leads))
            self.assertEqual(call_count["n"], calls_serial)

            for lh in leads:
                valid_utc = (datetime.fromisoformat(run_utc.replace("Z", "+00:00")) + timedelta(hours=lh)).strftime("%Y-%m-%dT%H:%M:%SZ")
                r1 = arc1.get_latest_valid(HRDPS_SOURCE_ID, "total_cloud_cover", valid_utc, mode="any")
                r4 = arc4.get_latest_valid(HRDPS_SOURCE_ID, "total_cloud_cover", valid_utc, mode="any")
                assert r1 is not None and r4 is not None and r1.array is not None and r4.array is not None
                np.testing.assert_array_equal(r1.array, r4.array)

            # Clear checkpoint cursor: already-archived leads must skip with 0 HTTP calls!
            arc4.update_sync_checkpoint(HRDPS_SOURCE_ID, cursor={"completed_runs": []}, status="partial")
            call_count["n"] = 0
            s_resume = sync_once(
                arc4,
                run_utcs=[run_utc],
                fields=("total_cloud_cover",),
                lead_hours=leads,
                backends=[backend],
                now_utc=now_utc,
                max_workers=4,
            )
            self.assertEqual(s_resume["status"], "ok")
            self.assertEqual(call_count["n"], 0)
            self.assertEqual(s_resume["runs_skipped_resumed"], 1)

            for bad_w in (0, -1, 33, True):
                with self.assertRaises(HRDPSIngestError) as ctx:
                    sync_once(
                        arc4,
                        run_utcs=[run_utc],
                        fields=("total_cloud_cover",),
                        lead_hours=(0,),
                        backends=[backend],
                        now_utc=now_utc,
                        max_workers=bad_w,  # type: ignore[arg-type]
                    )
                self.assertEqual(ctx.exception.code, "invalid_max_workers")

    def test_catalog_loader_units_orientation_and_single_open(self) -> None:
        runs = ["2026-09-01T00:00:00Z", "2026-09-01T06:00:00Z"]
        ds = _FakeCatalogDataset(runs)
        opens: list[int] = []

        def _open() -> _FakeCatalogDataset:
            opens.append(1)
            return ds

        backend = DynamicalZarrBackend(dataset_loader=DynamicalCatalogLoader(open_dataset=_open))
        with NLArchive(self.archive_dir) as arc:
            summary = sync_once(
                arc, run_utcs=runs, lead_hours=(0, 1, 2), backends=[backend], now_utc="2026-12-20T00:00:00Z"
            )
            self.assertEqual(summary["errors"], [])
            # cloud, temperature and wind speed x 3 leads x 2 runs; u/v and humidity are not published.
            self.assertEqual(summary["slices_written"], 18)
            self.assertIn("relative_humidity_2m@PT001H", summary["missing_fields"])
            self.assertIn("wind_u_10m@PT001H", summary["missing_fields"])
            self.assertNotIn("wind_speed_10m@PT001H", summary["missing_fields"])
            self.assertEqual(len(opens), 1)
            # One read per variable per run, however many leads are stored.
            self.assertEqual({n: ds.reads.count(n) for n in ("cloud", "temp", "wind")}, {"cloud": 2, "temp": 2, "wind": 2})

            valid = "2026-09-01T01:00:00Z"
            cloud = arc.get_latest_valid(HRDPS_SOURCE_ID, "total_cloud_cover", valid)
            temp = arc.get_latest_valid(HRDPS_SOURCE_ID, "temperature_2m", valid)
            lead0 = arc.get_latest_valid(HRDPS_SOURCE_ID, "total_cloud_cover", runs[0])
            assert cloud is not None and temp is not None and lead0 is not None
            assert cloud.array is not None and temp.array is not None and lead0.array is not None
            # Rows run south to north, as in Datamart GRIB2. Values equal their latitude here.
            self.assertAlmostEqual(float(cloud.array[0, 0]), 46.5, places=5)
            self.assertAlmostEqual(float(cloud.array[-1, 0]), 51.5, places=5)
            self.assertAlmostEqual(float(temp.array[0, 0]), 46.5 - 40.0 + 273.15, places=2)
            self.assertEqual(temp.units, "K")
            self.assertEqual(temp.extra_meta["source_units"], "degree_Celsius")
            self.assertTrue(np.all(np.isnan(lead0.array)))

            series = load_hrdps_point_series(
                arc, 51.5, -56.0, valid, valid,
                decision_cutoff_utc="2026-12-20T00:00:00Z", fields=("total_cloud_cover",),
            )
            self.assertAlmostEqual(series["fields"]["total_cloud_cover"]["series"][0]["value"], 51.5, places=5)

    def test_missing_packages_reported_once_then_retry_fetches_blocked_runs(self) -> None:
        dyn_runs = ["2026-11-01T00:00:00Z", "2026-11-01T06:00:00Z", "2026-11-01T12:00:00Z"]
        datamart_run = "2026-12-19T00:00:00Z"
        now_utc = "2026-12-20T00:00:00Z"
        fields = ("total_cloud_cover", "temperature_2m")

        def _fetch(url: str) -> bytes:
            field = "total_cloud_cover" if "TCDC" in url else "temperature_2m"
            values = np.full((17, 21), 40.0 if field == "total_cloud_cover" else 280.0)
            return _build_synthetic_grib2(field=field, run_utc=datamart_run, lead_hour=1, values=values)

        datamart = MSCDatamartBackend(fetch_fn=_fetch)
        with NLArchive(self.archive_dir) as arc:
            with mock.patch.dict(sys.modules, {"dynamical_catalog": None}):
                with self.assertLogs("avalon.nl_hrdps_ingest", level="WARNING") as logs:
                    first = sync_once(
                        arc, run_utcs=[*dyn_runs, datamart_run], fields=fields, lead_hours=(1,),
                        backends=[datamart, DynamicalZarrBackend()], now_utc=now_utc,
                    )
            self.assertEqual(len(logs.records), 1)
            self.assertEqual(first["status"], "partial")
            self.assertEqual(first["slices_written"], 2)
            self.assertEqual(first["runs_blocked"], 3)
            self.assertEqual(len(first["errors"]), 1)
            error = first["errors"][0]
            self.assertEqual(error["code"], "dynamical_deps_unavailable")
            self.assertEqual((error["first_run_utc"], error["last_run_utc"]), (dyn_runs[0], dyn_runs[-1]))
            self.assertIn("dynamical-catalog", error["message"])
            checkpoint = arc.get_sync_checkpoint(HRDPS_SOURCE_ID)
            assert checkpoint is not None
            self.assertEqual(checkpoint.cursor["completed_runs"], [datamart_run])
            self.assertEqual(checkpoint.error_code, "dynamical_deps_unavailable")

            # A window served only by Datamart must not check or mention the packages.
            with mock.patch.object(DynamicalCatalogLoader, "check_ready", side_effect=AssertionError):
                only_datamart = sync_once(
                    arc, run_utcs=[datamart_run], fields=fields, lead_hours=(1,),
                    backends=[datamart, DynamicalZarrBackend()], now_utc=now_utc,
                )
            self.assertEqual(only_datamart["status"], "ok")

            ds = _FakeCatalogDataset(dyn_runs)
            retry = sync_once(
                arc, run_utcs=[*dyn_runs, datamart_run], fields=fields, lead_hours=(1,),
                backends=[
                    datamart,
                    DynamicalZarrBackend(dataset_loader=DynamicalCatalogLoader(open_dataset=lambda: ds)),
                ],
                now_utc=now_utc,
            )
            self.assertEqual(retry["status"], "ok")
            self.assertEqual(retry["slices_written"], 6)
            self.assertEqual(retry["runs_skipped_resumed"], 1)
            checkpoint = arc.get_sync_checkpoint(HRDPS_SOURCE_ID)
            assert checkpoint is not None
            self.assertEqual(checkpoint.cursor["completed_runs"], [*dyn_runs, datamart_run])

    def test_absent_or_empty_dynamical_run_is_a_gap_without_values(self) -> None:
        present, empty, absent = "2026-09-01T00:00:00Z", "2026-09-01T06:00:00Z", "2026-09-01T12:00:00Z"
        ds = _FakeCatalogDataset([present, empty], empty_runs=(empty,))
        backend = DynamicalZarrBackend(dataset_loader=DynamicalCatalogLoader(open_dataset=lambda: ds))
        with NLArchive(self.archive_dir) as arc:
            summary = sync_once(
                arc, run_utcs=[present, empty, absent], fields=("total_cloud_cover", "temperature_2m"),
                lead_hours=(0, 1), backends=[backend], now_utc="2026-12-20T00:00:00Z",
            )
            self.assertEqual(summary["status"], "partial")
            self.assertEqual(summary["errors"], [])
            self.assertEqual(summary["slices_written"], 4)
            self.assertEqual(
                [(g["start_utc"], g["reason"]) for g in summary["coverage_gaps"]],
                [(empty, HRDPS_GAP_REASON_DYNAMICAL_RUN_ABSENT), (absent, HRDPS_GAP_REASON_DYNAMICAL_RUN_ABSENT)],
            )
            self.assertEqual({key[1] for key in arc.existing_grid_slices(HRDPS_SOURCE_ID)}, {present})
            checkpoint = arc.get_sync_checkpoint(HRDPS_SOURCE_ID)
            assert checkpoint is not None
            self.assertEqual(checkpoint.cursor["completed_runs"], [present])

    def test_failed_variable_read_is_not_repeated_per_lead(self) -> None:
        run = "2026-09-01T00:00:00Z"
        ds = _FakeCatalogDataset([run])
        attempts: list[int] = []

        def _fail(**_: object) -> object:
            attempts.append(1)
            raise OSError("synthetic read failure")

        ds["temperature_2m"].isel = _fail  # type: ignore[method-assign]
        backend = DynamicalZarrBackend(dataset_loader=DynamicalCatalogLoader(open_dataset=lambda: ds))
        with NLArchive(self.archive_dir) as arc:
            summary = sync_once(
                arc, run_utcs=[run], fields=("total_cloud_cover", "temperature_2m"), lead_hours=(1, 2, 3),
                backends=[backend], now_utc="2026-12-20T00:00:00Z",
            )
            self.assertEqual(len(attempts), 1)
            self.assertEqual(len(summary["errors"]), 3)
            checkpoint = arc.get_sync_checkpoint(HRDPS_SOURCE_ID)
            assert checkpoint is not None
            self.assertEqual(checkpoint.cursor["completed_runs"], [])

    def test_existing_grid_keys_uses_public_api_only(self) -> None:
        import inspect
        from types import SimpleNamespace
        from avalon import nl_hrdps_ingest
        from avalon.nl_hrdps_ingest import _existing_grid_keys

        self.assertNotIn("_read_conn", inspect.getsource(nl_hrdps_ingest))

        ts = "2026-08-01T18:00:00Z"
        with NLArchive(self.archive_dir / "hrdps_pub") as arc:
            arc.put_grid_slice(
                source=HRDPS_SOURCE_ID,
                field="total_cloud_cover",
                array=np.full((2, 2), 25.0, dtype=np.float32),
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
                public_only, HRDPS_SOURCE_ID, fields=("total_cloud_cover",), run_utc=ts
            )
            self.assertEqual(keys, {("total_cloud_cover", ts, ts)})
        self.assertEqual(_existing_grid_keys(object(), HRDPS_SOURCE_ID), set())  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
