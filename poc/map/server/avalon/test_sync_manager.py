"""100% offline unit & route tests for avalon.sync_manager (M7.5.1 / #908)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np

from poc.map.server.app import create_app
from poc.map.server.avalon.nl_archive import (
    CATALOGS_DIRNAME,
    LEGACY_CATALOG_NAME,
    NLArchive,
    NL_ISLAND_BBOX,
    split_legacy_catalog,
)
from poc.map.server.avalon.nl_context_ingest import HORIZONS_SOURCE, MRDEM_SOURCE, REQUIRED_VERTICAL_DATUM, ingest_mrdem_tile
from poc.map.server.avalon.nl_gefs_ingest import GEFS_SOURCE_ID
from poc.map.server.avalon.nl_hrdps_ingest import HRDPS_GAP_REASON_PRE_DYNAMICAL, HRDPS_SOURCE_ID
from poc.map.server.avalon.nl_truth_ingest import ECCC_SOURCE_ID, GOES19_SOURCE_ID, STATION_RECORD_TYPE
from poc.map.server.avalon.nl_wn3_ingest import SOURCE_ID as WN3_SOURCE_ID
from poc.map.server.avalon.provider_cache_policy import FORBIDDEN_COORDINATE_KEYS, PROBABILITY_CLAIM_STATUS
from poc.map.server.avalon.sync_manager import (
    INSPECT_SCHEMA_VERSION,
    SYNC_STATUS_SCHEMA_VERSION,
    SyncManager,
    SyncValidationError,
    _assert_privacy_safe,
    _sanitize_error_text,
)

_SQLITE_LEAK_RE = re.compile(
    r"(?i)(?:catalogs[/\\])?[A-Za-z0-9._-]+\.sqlite(?:-(?:wal|shm|journal)|\.legacy-bak)?"
)


def _assert_no_leaks(obj: object, forbidden_paths: list[str], path: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k.lower() not in FORBIDDEN_COORDINATE_KEYS, f"Forbidden coordinate key leaked at {path}{k}"
            _assert_no_leaks(v, forbidden_paths, f"{path}{k}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_no_leaks(item, forbidden_paths, f"{path}[{idx}].")
    elif isinstance(obj, str):
        for fp in forbidden_paths:
            if fp:
                assert fp not in obj, f"Local path leaked at {path}: {fp}"
        assert not _SQLITE_LEAK_RE.search(obj), f"Database filename leaked at {path}: {obj}"


def _populate_test_archive(
    archive_dir: Path,
    *,
    now_utc: str = "2026-12-24T18:00:00Z",
    layout: str | None = None,
) -> None:
    lat_axis = np.linspace(47.2, 48.0, 9)
    lon_axis = np.linspace(-53.2, -52.4, 9)
    gmeta = {
        "crs": "EPSG:4326",
        "bbox": dict(NL_ISLAND_BBOX),
        "lat_axis": lat_axis.tolist(),
        "lon_axis": lon_axis.tolist(),
    }
    valid_live = "2026-12-25T00:00:00Z"
    valid_hist = "2026-12-23T00:00:00Z"
    with NLArchive(archive_dir, now_fn=lambda: now_utc, layout=layout) as arc:
        # HRDPS deterministic (live + historical)
        for v_utc, val, tier, run_utc, rel_utc, rec_utc, exp_utc in (
            (valid_live, 0.25, "live", "2026-12-24T12:00:00Z", "2026-12-24T13:00:00Z", "2026-12-24T13:05:00Z", "2026-12-26T00:00:00Z"),
            (valid_hist, 0.70, "historical_archive", "2026-12-22T12:00:00Z", "2026-12-22T13:00:00Z", "2026-12-22T13:05:00Z", None),
        ):
            arc.put_grid_slice(
                source=HRDPS_SOURCE_ID,
                field="total_cloud_cover",
                array=np.full((9, 9), val, dtype=np.float32),
                run_utc=run_utc,
                release_utc=rel_utc,
                received_utc=rec_utc,
                valid_utc=v_utc,
                expires_utc=exp_utc,
                revision="r001",
                grid_meta=gmeta,
                tier=tier,
                units="1",
                provider_attribution="ECCC HRDPS",
                licence="Open Government Licence - Canada",
            )
        # Late-received HRDPS revision that must be excluded at earlier decision cutoff
        arc.put_grid_slice(
            source=HRDPS_SOURCE_ID,
            field="total_cloud_cover",
            array=np.full((9, 9), 0.99, dtype=np.float32),
            run_utc="2026-12-24T18:00:00Z",
            release_utc="2026-12-24T19:00:00Z",
            received_utc="2026-12-24T19:05:00Z",
            valid_utc=valid_live,
            expires_utc="2026-12-26T00:00:00Z",
            revision="r002",
            grid_meta=gmeta,
            tier="live",
            units="1",
            provider_attribution="ECCC HRDPS",
            licence="Open Government Licence - Canada",
        )
        # GEFS 31-member ensemble
        gefs_arr = np.linspace(0.0, 0.60, 31, dtype=np.float32)[:, None, None] * np.ones((1, 9, 9), dtype=np.float32)
        arc.put_grid_slice(
            source=GEFS_SOURCE_ID,
            field="total_cloud_cover",
            array=gefs_arr,
            run_utc="2026-12-24T12:00:00Z",
            release_utc="2026-12-24T15:00:00Z",
            received_utc="2026-12-24T15:10:00Z",
            valid_utc=valid_live,
            expires_utc="2026-12-26T00:00:00Z",
            revision="r001",
            grid_meta=gmeta,
            tier="live",
            units="1",
            provider_attribution="NOAA GEFS v12",
            licence="U.S. Gov public domain",
        )
        # WeatherNext 3 64-member ensemble
        wn3_arr = np.linspace(0.10, 0.73, 64, dtype=np.float32)[:, None, None] * np.ones((1, 9, 9), dtype=np.float32)
        arc.put_grid_slice(
            source=WN3_SOURCE_ID,
            field="total_cloud_cover",
            array=wn3_arr,
            run_utc="2026-12-23T18:00:00Z",
            release_utc="2026-12-24T01:00:00Z",
            received_utc="2026-12-24T01:15:00Z",
            valid_utc=valid_live,
            expires_utc="2026-12-31T00:00:00Z",
            revision="r001",
            grid_meta=gmeta,
            tier="live",
            units="1",
            provider_attribution="Google WeatherNext 3",
            licence="GDM Experimental Terms",
        )
        # GOES-19 ACM truth
        arc.put_grid_slice(
            source=GOES19_SOURCE_ID,
            field="acm",
            array=np.full((9, 9), 1, dtype=np.uint8),
            run_utc=valid_hist,
            release_utc=valid_hist,
            received_utc="2026-12-23T00:05:00Z",
            valid_utc=valid_hist,
            expires_utc=None,
            revision="r001",
            grid_meta=gmeta,
            tier="historical_archive",
            units="category_code",
            provider_attribution="NOAA GOES-19 ABI",
            licence="U.S. Gov public domain",
        )
        # ECCC station obs for CYYT
        arc.put_json_record(
            source=ECCC_SOURCE_ID,
            record_type=STATION_RECORD_TYPE,
            entity_id="CYYT",
            payload={
                "station_id": "CYYT",
                "valid_utc": valid_hist,
                "temperature_c": -1.5,
                "dew_point_c": -3.2,
                "relative_humidity_pct": 88.0,
                "wind_speed_kmh": 18.0,
                "wind_direction_deg": 270.0,
                "visibility_km": 24.1,
                "ceiling_m": None,
                "cloud_category": "mainly_clear",
                "cloud_oktas": None,
                "weather_text": "Mainly Clear",
            },
            run_utc=valid_hist,
            release_utc=valid_hist,
            received_utc="2026-12-23T00:10:00Z",
            valid_utc=valid_hist,
            expires_utc=None,
            revision="r001",
            tier="historical_archive",
            provider_attribution="ECCC MSC GeoMet",
            licence="Open Government Licence - Canada",
        )
        # JPL Horizons anchor ephemeris for st-johns / jupiter
        arc.put_json_record(
            source=HORIZONS_SOURCE,
            record_type="ephemeris_hourly",
            entity_id="st-johns:jupiter",
            payload={
                "anchor_id": "st-johns",
                "target_id": "jupiter",
                "model": "DE440",
                "cadence_seconds": 3600,
                "rows": [
                    {
                        "valid_utc": valid_live,
                        "azimuth_deg": 182.4,
                        "altitude_deg": 48.2,
                    }
                ],
                "missing_rows": [],
            },
            run_utc="2026-12-24T00:00:00Z",
            release_utc="2026-12-24T00:05:00Z",
            received_utc="2026-12-24T00:10:00Z",
            valid_utc=valid_live,
            expires_utc="2027-01-24T00:00:00Z",
            revision="r001",
            tier="live",
            provider_attribution="NASA/JPL Horizons",
            licence="U.S. Gov public domain",
        )
        # NRCan MRDEM 30 m CGVD2013 tile covering St. John's area (via real ingest_mrdem_tile helper)
        dem_lats = np.linspace(47.50, 47.62, 41)
        dem_lons = np.linspace(-52.80, -52.62, 41)
        yy, xx = np.meshgrid(dem_lats, dem_lons, indexing="ij")
        dem_elev = (45.0 + 35.0 * np.exp(-((yy - 47.57) ** 2 + (xx + 52.70) ** 2) / 0.0005)).astype(np.float32)
        ingest_mrdem_tile(
            arc,
            tile_id="mrdem_stj_tile",
            dtm_array=dem_elev,
            grid_meta={
                "crs": "EPSG:4326",
                "lat_axis": dem_lats.tolist(),
                "lon_axis": dem_lons.tolist(),
            },
            received_utc="2026-12-24T00:00:00Z",
            vertical_datum=REQUIRED_VERTICAL_DATUM,
            resolution_m=30.0,
            revision="r001",
            expires_utc="2027-12-31T00:00:00Z",
        )


class TestSyncManager(unittest.TestCase):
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
        self.forbidden_paths = [str(self.archive_dir), str(Path.home()), self.tmp.name]

    def tearDown(self) -> None:
        self._audit_active = False
        self.assertEqual(self._blocked_net, [], f"Network attempts detected: {self._blocked_net}")
        self.tmp.cleanup()

    def test_offline_default_and_env_override_make_zero_calls_or_writes(self) -> None:
        called: list[str] = []

        def _adapter(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            called.append(now_s)
            return {"status": "ok", "records_added": 1, "bytes_used": 100}

        mgr = SyncManager(
            self.archive_dir,
            auto_sync=False,
            adapters={"nl-hrdps": _adapter},
        )
        self.assertTrue(mgr.offline_mode)
        st = mgr.status()
        self.assertEqual(st["schema_version"], SYNC_STATUS_SCHEMA_VERSION)
        self.assertEqual(st["overall_state"], "offline")
        self.assertFalse(st["archive_available"])
        self.assertEqual(st["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertFalse(self.archive_dir.exists())
        _assert_no_leaks(st, self.forbidden_paths)

        trig = mgr.trigger_refresh(force=True, include_billable=True, background=True)
        self.assertEqual(trig["status"], "offline")
        self.assertFalse(trig["started"])
        self.assertEqual(called, [])
        self.assertFalse(self.archive_dir.exists())

        with patch.dict(os.environ, {"ADVANCED_WEATHER_OFFLINE": "1"}):
            mgr_env = SyncManager(
                self.archive_dir,
                auto_sync=True,
                offline_mode=False,
                adapters={"nl-hrdps": _adapter},
            )
            self.assertTrue(mgr_env.offline_mode)
            self.assertFalse(mgr_env.auto_sync_enabled)
            self.assertEqual(mgr_env.trigger_refresh(force=True)["status"], "offline")
            self.assertEqual(called, [])

    def test_debounce_and_force_bypass_and_aliases(self) -> None:
        clock = [datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc)]
        calls: list[str] = []

        def _make_adapter(label: str):
            def _run(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
                calls.append(label)
                return {
                    "status": "ok",
                    "records_added": 2,
                    "bytes_used": 512,
                    "latest_run_utc": now_s,
                    "valid_min_utc": now_s,
                    "valid_max_utc": now_s,
                }
            return _run

        mgr = SyncManager(
            self.archive_dir,
            auto_sync=False,
            offline_mode=False,
            now_fn=lambda: clock[0],
            adapters={
                "noaa-ovation": _make_adapter("ovation"),
                "nl-hrdps": _make_adapter("hrdps"),
                "nl-gefs": _make_adapter("gefs"),
                "nl-truth": _make_adapter("truth"),
                "nl-context": _make_adapter("context"),
            },
        )
        # First pass hits alias eccc-hrdps -> nl-hrdps and noaa-gefs -> nl-gefs (may run concurrently)
        res1 = mgr.trigger_refresh(sources=["eccc-hrdps", "noaa-gefs"], background=False)
        self.assertEqual(res1["status"], "completed")
        self.assertCountEqual(calls, ["hrdps", "gefs"])

        # Within 6h cadence: debounced (no new calls)
        clock[0] += timedelta(minutes=30)
        mgr.trigger_refresh(sources=["nl-hrdps", "nl-gefs"], background=False)
        self.assertEqual(len(calls), 2)

        # force=True bypasses debounce
        mgr.trigger_refresh(sources=["nl-hrdps"], force=True, background=False)
        self.assertEqual(calls[2:], ["hrdps"])

        # After 6h cadence expires: runs again normally
        clock[0] += timedelta(hours=6, seconds=1)
        mgr.trigger_refresh(sources=["nl-hrdps"], background=False)
        self.assertEqual(calls[2:], ["hrdps", "hrdps"])

        with self.assertRaises(SyncValidationError):
            mgr.trigger_refresh(sources=["not-a-real-source"], background=False)

    def test_failure_isolation_sanitization_and_append_only_preservation(self) -> None:
        with NLArchive(self.archive_dir) as arc:
            arc.put_grid_slice(
                source=HRDPS_SOURCE_ID,
                field="total_cloud_cover",
                array=np.full((4, 4), 0.30, dtype=np.float32),
                run_utc="2026-12-24T06:00:00Z",
                release_utc="2026-12-24T07:00:00Z",
                received_utc="2026-12-24T07:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                expires_utc="2026-12-26T00:00:00Z",
                revision="r001",
                units="1",
                provider_attribution="ECCC HRDPS",
                licence="OGL-CA",
            )

        def _boom(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            raise RuntimeError(f"boom reading {self.archive_dir}/catalog.sqlite Bearer secretToken123456")

        def _append_hrdps(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            arc.put_grid_slice(
                source=HRDPS_SOURCE_ID,
                field="total_cloud_cover",
                array=np.full((4, 4), 0.45, dtype=np.float32),
                run_utc="2026-12-24T12:00:00Z",
                release_utc="2026-12-24T13:00:00Z",
                received_utc="2026-12-24T13:05:00Z",
                valid_utc="2026-12-25T00:00:00Z",
                expires_utc="2026-12-26T00:00:00Z",
                revision="r002",
                units="1",
                provider_attribution="ECCC HRDPS",
                licence="OGL-CA",
            )
            return {"status": "ok", "records_added": 1, "bytes_used": 256}

        mgr = SyncManager(
            self.archive_dir,
            auto_sync=False,
            offline_mode=False,
            adapters={
                "noaa-ovation": _boom,
                "nl-hrdps": _append_hrdps,
                "nl-context": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-truth": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-gefs": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-ecmwf-ifs": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-ecmwf-aifs": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
            },
        )
        mgr.trigger_refresh(background=False)
        st = mgr.status()
        self.assertEqual(st["overall_state"], "degraded")
        by_id = {s["source_id"]: s for s in st["sources"]}
        self.assertEqual(by_id["noaa-ovation"]["state"], "error")
        self.assertNotIn("secretToken123456", by_id["noaa-ovation"]["error"] or "")
        self.assertEqual(by_id["nl-hrdps"]["state"], "up_to_date")
        self.assertEqual(by_id["nl-wn3"]["state"], "skipped_billable")
        _assert_no_leaks(st, self.forbidden_paths)

        # Verify append-only: BOTH r001 and r002 survive intact!
        with NLArchive(self.archive_dir, read_only=True) as arc:
            hist = arc.list_grid_history(HRDPS_SOURCE_ID, "total_cloud_cover", "2026-12-25T00:00:00Z")
            self.assertEqual([h.revision for h in hist], ["r001", "r002"])
            self.assertTrue(hist[0].superseded)
            self.assertTrue(hist[1].is_latest_for_valid)

    def test_concurrent_trigger_coalescing(self) -> None:
        entered = threading.Event()
        release = threading.Event()
        run_count = [0]

        def _slow(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            run_count[0] += 1
            entered.set()
            release.wait(timeout=3.0)
            return {"status": "ok", "records_added": 1, "bytes_used": 10}

        mgr = SyncManager(
            self.archive_dir,
            auto_sync=False,
            offline_mode=False,
            adapters={
                "noaa-ovation": _slow,
                "nl-hrdps": lambda a, n, b, r: {"status": "ok", "records_added": 1, "bytes_used": 10},
            },
        )
        t1 = mgr.trigger_refresh(sources=["noaa-ovation"], background=True)
        self.assertEqual(t1["status"], "started")
        self.assertTrue(entered.wait(timeout=2.0))
        t2 = mgr.trigger_refresh(sources=["nl-hrdps"], background=True)
        self.assertEqual(t2["status"], "already_syncing")
        self.assertEqual(mgr.status()["overall_state"], "syncing")
        release.set()
        self.assertTrue(mgr.wait_idle(timeout=3.0))
        self.assertEqual(run_count[0], 1)
        by_id = {s["source_id"]: s for s in mgr.status()["sources"]}
        self.assertEqual(by_id["noaa-ovation"]["state"], "up_to_date")
        self.assertEqual(by_id["nl-hrdps"]["state"], "up_to_date")

    def test_wn3_billable_gating_and_persistent_budget_cap(self) -> None:
        wn3_calls: list[Decimal] = []

        def _wn3_adapter(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            wn3_calls.append(rem)
            return {
                "status": "ok",
                "slices_written": 4,
                "budget": {"bytes_used": 1000, "cost_usd_used": "6.000000"},
            }

        mgr = SyncManager(
            self.archive_dir,
            auto_sync=False,
            offline_mode=False,
            wn3_budget_usd=Decimal("10.00"),
            adapters={"nl-wn3": _wn3_adapter},
        )
        # Default include_billable=False must skip WN3
        mgr.trigger_refresh(sources=["nl-wn3"], include_billable=False, background=False)
        self.assertEqual(wn3_calls, [])
        by_id = {s["source_id"]: s for s in mgr.status()["sources"]}
        self.assertEqual(by_id["nl-wn3"]["state"], "skipped_billable")

        # Explicit include_billable=True runs and consumes $6.00
        mgr.trigger_refresh(sources=["nl-wn3"], include_billable=True, force=True, background=False)
        self.assertEqual(wn3_calls, [Decimal("10.00")])
        self.assertEqual(mgr.status()["budget"]["wn3_spent_usd"], "6.000000")
        self.assertEqual(mgr.status()["budget"]["wn3_remaining_usd"], "4.000000")

        # Second run consumes another $6.00 -> total $12.00 >= $10.00 cap
        mgr.trigger_refresh(sources=["nl-wn3"], include_billable=True, force=True, background=False)
        self.assertEqual(len(wn3_calls), 2)
        self.assertEqual(wn3_calls[1], Decimal("4.000000"))

        # Fresh SyncManager reloads persisted spend from NLArchive checkpoint and refuses further calls!
        mgr2 = SyncManager(
            self.archive_dir,
            auto_sync=False,
            offline_mode=False,
            wn3_budget_usd=Decimal("10.00"),
            adapters={"nl-wn3": _wn3_adapter},
        )
        mgr2.trigger_refresh(sources=["nl-wn3"], include_billable=True, force=True, background=False)
        self.assertEqual(len(wn3_calls), 2)
        st2 = mgr2.status()
        by_id2 = {s["source_id"]: s for s in st2["sources"]}
        self.assertEqual(by_id2["nl-wn3"]["state"], "skipped_budget")
        self.assertFalse(st2["budget"]["wn3_headroom"])

    def test_http_routes_and_inspect_live_historical_causal_privacy(self) -> None:
        now_s = "2026-12-24T18:00:00Z"
        _populate_test_archive(self.archive_dir, now_utc=now_s)

        mgr = SyncManager(
            self.archive_dir,
            auto_sync=False,
            offline_mode=False,
            now_fn=lambda: datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc),
            adapters={
                "noaa-ovation": lambda a, n, b, r: {"status": "ok", "records_added": 1, "bytes_used": 64},
            },
        )
        app = create_app(sync_manager=mgr)
        client = TestClient(app)

        # GET /avalon/sync/status
        r = client.get("/avalon/sync/status")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        body = r.json()
        self.assertEqual(body["schema_version"], SYNC_STATUS_SCHEMA_VERSION)
        self.assertTrue(body["archive_available"])
        _assert_no_leaks(body, self.forbidden_paths)
        self.assertEqual(client.get("/avalon/sync/status?bad=1").status_code, 400)
        self.assertEqual(client.get("/avalon/sync/status", headers={"sec-fetch-site": "cross-site"}).status_code, 403)

        # POST /avalon/sync/refresh validation & execution
        self.assertEqual(
            client.post("/avalon/sync/refresh", json={}, headers={"origin": "https://evil.example"}).status_code,
            403,
        )
        self.assertEqual(
            client.post("/avalon/sync/refresh", content='{"a":1,"a":2}', headers={"content-type": "application/json"}).status_code,
            400,
        )
        self.assertEqual(
            client.post("/avalon/sync/refresh", json={"sources": ["bogus"]}).status_code,
            400,
        )
        self.assertEqual(
            client.post("/avalon/sync/refresh", content="{" + '"x":"' + "a" * 5000 + '"}', headers={"content-type": "application/json"}).status_code,
            413,
        )
        rr = client.post("/avalon/sync/refresh", json={"sources": ["noaa-ovation"], "force": False})
        self.assertEqual(rr.status_code, 200)
        self.assertEqual(rr.headers.get("cache-control"), "no-store")
        self.assertEqual(rr.json()["status"], "started")
        self.assertTrue(mgr.wait_idle(timeout=3.0))

        # POST /avalon/nl/inspect (live tier + causal cutoff excluding r002 received at 19:05Z)
        ri_live = client.post(
            "/avalon/nl/inspect",
            json={
                "lat": 47.5615,
                "lon": -52.7126,
                "valid_utc": "2026-12-25T00:00:00Z",
                "decision_cutoff_utc": "2026-12-24T18:00:00Z",
                "now_utc": now_s,
            },
        )
        self.assertEqual(ri_live.status_code, 200)
        self.assertEqual(ri_live.headers.get("cache-control"), "no-store")
        live = ri_live.json()
        self.assertEqual(live["schema_version"], INSPECT_SCHEMA_VERSION)
        self.assertEqual(live["tier"], "live")
        self.assertEqual(live["display_timezone"], "America/St_Johns")
        self.assertEqual(live["readings"]["hrdps"]["status"], "available")
        self.assertAlmostEqual(live["readings"]["hrdps"]["value"], 0.25, places=3)
        self.assertEqual(live["readings"]["gefs"]["member_count"], 31)
        self.assertEqual(live["readings"]["weathernext_3"]["member_count"], 64)
        self.assertTrue(live["readings"]["weathernext_3"]["adr0003_licence_tier"]["real_time_terms_apply"])
        self.assertEqual(live["readings"]["horizons"]["status"], "available")
        self.assertIn("jupiter", live["readings"]["horizons"]["targets"])
        self.assertEqual(live["horizon_profile"]["resolution"], "mrdem-30m")
        self.assertEqual(live["horizon_profile"]["access_status"], "unknown")
        self.assertEqual(live["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        _assert_no_leaks(live, self.forbidden_paths)
        self.assertNotIn("47.5615", json.dumps(live))
        self.assertNotIn("-52.7126", json.dumps(live))

        # POST /avalon/nl/inspect (historical tier with GOES-19 & CYYT station obs)
        ri_hist = client.post(
            "/avalon/nl/inspect",
            json={
                "anchor_id": "st-johns",
                "valid_utc": "2026-12-23T00:00:00Z",
                "now_utc": now_s,
            },
        )
        self.assertEqual(ri_hist.status_code, 200)
        hist = ri_hist.json()
        self.assertEqual(hist["tier"], "historical_archive")
        self.assertEqual(hist["readings"]["goes19_truth"]["status"], "available")
        self.assertEqual(hist["readings"]["goes19_truth"]["acm_category"], "probably_clear")
        self.assertEqual(hist["readings"]["station_obs"]["status"], "available")
        self.assertEqual(hist["readings"]["station_obs"]["station_id"], "CYYT")
        self.assertAlmostEqual(hist["readings"]["hrdps"]["value"], 0.70, places=3)
        _assert_no_leaks(hist, self.forbidden_paths)

        # date_local scrubbing + pre-2026-07-09 HRDPS gap + out-of-range rejection
        ri_pre = client.post(
            "/avalon/nl/inspect",
            json={"anchor_id": "gander", "date_local": "2026-03-15", "now_utc": now_s},
        )
        self.assertEqual(ri_pre.status_code, 200)
        self.assertIn(HRDPS_GAP_REASON_PRE_DYNAMICAL, ri_pre.json()["coverage_gaps"])
        self.assertEqual(
            client.post("/avalon/nl/inspect", json={"anchor_id": "gander", "date_local": "2020-01-01", "now_utc": now_s}).status_code,
            400,
        )
        self.assertEqual(
            client.post("/avalon/nl/inspect", json={"valid_utc": "2026-12-25T00:00:00Z"}).status_code,
            400,
        )
        self.assertEqual(
            client.post("/avalon/nl/inspect", json={"anchor_id": "st-johns"}, headers={"origin": "https://evil.example"}).status_code,
            403,
        )

    def test_inspect_missing_archive_and_app_lifespan_auto_sync(self) -> None:
        empty_dir = Path(self.tmp.name) / "nonexistent-archive"
        mgr_default = SyncManager(empty_dir, auto_sync=False)
        app = create_app(sync_manager=mgr_default)
        with TestClient(app) as client:
            r = client.post("/avalon/nl/inspect", json={"anchor_id": "st-johns", "now_utc": "2026-12-24T18:00:00Z"})
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertFalse(body["archive_available"])
            self.assertIn("archive_not_initialized", body["coverage_gaps"])
            self.assertEqual(body["horizon_profile"]["access_status"], "unknown")
            self.assertFalse(empty_dir.exists())
            _assert_no_leaks(body, [str(empty_dir), str(Path.home())])
            # Default offline refresh returns offline with 0 writes
            rr = client.post("/avalon/sync/refresh", json={})
            self.assertEqual(rr.status_code, 200)
            self.assertEqual(rr.json()["status"], "offline")
            self.assertFalse(empty_dir.exists())

        # App lifespan triggers auto-sync ONLY when auto_sync=True and offline_mode=False
        triggered = threading.Event()
        mgr_auto = SyncManager(
            self.archive_dir,
            auto_sync=True,
            offline_mode=False,
            adapters={
                "noaa-ovation": lambda a, n, b, r: (triggered.set(), {"status": "ok", "records_added": 0, "bytes_used": 0})[1],
                "nl-context": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-truth": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-hrdps": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-gefs": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-ecmwf-ifs": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-ecmwf-aifs": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
            },
        )
        with TestClient(create_app(sync_manager=mgr_auto)):
            self.assertTrue(triggered.wait(timeout=3.0))
            self.assertTrue(mgr_auto.wait_idle(timeout=3.0))

        # Env guard: ADVANCED_WEATHER_OFFLINE=1 blocks ADVANCED_WEATHER_AUTO_SYNC=1
        with patch.dict(os.environ, {"ADVANCED_WEATHER_AUTO_SYNC": "1", "ADVANCED_WEATHER_OFFLINE": "1"}):
            app_guarded = create_app()
            self.assertFalse(app_guarded.state.sync_manager.auto_sync_enabled)
            self.assertTrue(app_guarded.state.sync_manager.offline_mode)

    def test_wn3_live_gcs_wiring_and_fail_closed_defaults(self) -> None:
        # 1. Offline mode stays strictly offline even with ADVANCED_WEATHER_GCP_PROJECT set
        with patch.dict(os.environ, {"ADVANCED_WEATHER_GCP_PROJECT": "env-proj-001"}):
            mgr_off = SyncManager(self.archive_dir, auto_sync=False)
            res_off = mgr_off.trigger_refresh(sources=["nl-wn3"], include_billable=True, background=False)
            self.assertEqual(res_off["status"], "offline")
            self.assertFalse(self.archive_dir.exists())

        # 2. Online + include_billable=True without gcp_project fails closed with gcp_project_required
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ADVANCED_WEATHER_GCP_PROJECT", None)
            mgr_noproj = SyncManager(self.archive_dir, auto_sync=False, offline_mode=False)
            mgr_noproj.trigger_refresh(sources=["nl-wn3"], include_billable=True, background=False)
            by_id = {s["source_id"]: s for s in mgr_noproj.status()["sources"]}
            self.assertEqual(by_id["nl-wn3"]["state"], "skipped_billable")
            self.assertIn("gcp_project", (by_id["nl-wn3"]["error"] or ""))

        # 3. Online + include_billable=True + ADVANCED_WEATHER_GCP_PROJECT wires GCSRangeTransport
        captured: list[tuple[str, bool, object]] = []
        with patch.dict(os.environ, {"ADVANCED_WEATHER_GCP_PROJECT": "env-proj-001"}):
            mgr_env = SyncManager(self.archive_dir, auto_sync=False, offline_mode=False)
            with patch("poc.map.server.avalon.nl_wn3_ingest.GCSRangeTransport") as mock_tx_cls:
                fake_tx = mock_tx_cls.return_value.__enter__.return_value

                def _fake_sync(arc, **kwargs):
                    captured.append((
                        mock_tx_cls.call_args.kwargs["gcp_project"],
                        bool(kwargs.get("dry_run")),
                        kwargs.get("transport"),
                    ))
                    return {"status": "ok", "slices_written": 1, "budget": {"bytes_used": 100, "cost_usd_used": "0.000100"}}

                with patch("poc.map.server.avalon.nl_wn3_ingest.sync_once", side_effect=_fake_sync):
                    mgr_env.trigger_refresh(sources=["nl-wn3"], include_billable=True, force=True, background=False)
                self.assertEqual(len(captured), 1)
                self.assertEqual(captured[0][0], "env-proj-001")
                self.assertFalse(captured[0][1])
                self.assertIs(captured[0][2], fake_tx)

        # 4. Explicit gcp_project overrides ADVANCED_WEATHER_GCP_PROJECT
        with patch.dict(os.environ, {"ADVANCED_WEATHER_GCP_PROJECT": "env-proj-001"}):
            mgr_exp = SyncManager(self.archive_dir, auto_sync=False, offline_mode=False, gcp_project="explicit-proj-02")
            with patch("poc.map.server.avalon.nl_wn3_ingest.GCSRangeTransport") as mock_tx_cls:
                with patch(
                    "poc.map.server.avalon.nl_wn3_ingest.sync_once",
                    return_value={"status": "ok", "slices_written": 0, "budget": {"bytes_used": 0, "cost_usd_used": "0.000000"}},
                ):
                    mgr_exp.trigger_refresh(sources=["nl-wn3"], include_billable=True, force=True, background=False)
                mock_tx_cls.assert_called_once_with(gcp_project="explicit-proj-02")

    def test_concurrent_free_source_refresh_per_source_dbs(self) -> None:
        barrier = threading.Barrier(2, timeout=5.0)
        thread_names: dict[str, int] = {}
        name_lock = threading.Lock()
        wn3_saw_free_active = [False]
        free_active = [0]

        def _ovation_adapter(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            with name_lock:
                free_active[0] += 1
                thread_names["ovation"] = threading.get_ident()
            try:
                barrier.wait()
                arc.put_json_record(
                    source="noaa-swpc-ovation",
                    record_type="ovation_snapshot",
                    entity_id="latest",
                    payload={"kp": 3, "note": "concurrent"},
                    run_utc=now_s,
                    release_utc=now_s,
                    received_utc=now_s,
                    valid_utc=now_s,
                    expires_utc="2026-12-25T00:00:00Z",
                    revision="r001",
                    tier="live",
                    provider_attribution="NOAA SWPC",
                    licence="U.S. Gov public domain",
                )
            finally:
                with name_lock:
                    free_active[0] -= 1
            return {"status": "ok", "records_added": 1, "bytes_used": 128}

        def _hrdps_adapter(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            with name_lock:
                free_active[0] += 1
                thread_names["hrdps"] = threading.get_ident()
            try:
                barrier.wait()
                arc.put_grid_slice(
                    source=HRDPS_SOURCE_ID,
                    field="total_cloud_cover",
                    array=np.full((4, 4), 0.4, dtype=np.float32),
                    run_utc=now_s,
                    release_utc=now_s,
                    received_utc=now_s,
                    valid_utc="2026-12-25T00:00:00Z",
                    expires_utc="2026-12-26T00:00:00Z",
                    revision="r001",
                    units="1",
                    provider_attribution="ECCC HRDPS",
                    licence="Open Government Licence - Canada",
                )
            finally:
                with name_lock:
                    free_active[0] -= 1
            return {"status": "ok", "records_added": 1, "bytes_used": 256}

        def _wn3_adapter(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            with name_lock:
                wn3_saw_free_active[0] = free_active[0] > 0
            return {"status": "ok", "slices_written": 0, "budget": {"bytes_used": 0, "cost_usd_used": "0.000000"}}

        mgr = SyncManager(
            self.archive_dir,
            auto_sync=False,
            offline_mode=False,
            now_fn=lambda: datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc),
            adapters={
                "noaa-ovation": _ovation_adapter,
                "nl-hrdps": _hrdps_adapter,
                "nl-wn3": _wn3_adapter,
            },
        )
        res = mgr.trigger_refresh(
            sources=["noaa-ovation", "nl-hrdps", "nl-wn3"],
            include_billable=True,
            background=False,
        )
        self.assertEqual(res["status"], "completed")
        self.assertNotEqual(thread_names["ovation"], thread_names["hrdps"])
        self.assertFalse(wn3_saw_free_active[0], "Billable WN3 must run after concurrent free batch completes")

        st = mgr.status()
        self.assertEqual(st["catalog_layout"], "per_source")
        self.assertTrue(st["archive_available"])
        by_id = {s["source_id"]: s for s in st["sources"]}
        self.assertEqual(by_id["noaa-ovation"]["state"], "up_to_date")
        self.assertEqual(by_id["nl-hrdps"]["state"], "up_to_date")
        self.assertEqual(by_id["nl-wn3"]["state"], "up_to_date")
        _assert_no_leaks(st, self.forbidden_paths)

        self.assertTrue((self.archive_dir / CATALOGS_DIRNAME / "noaa-swpc-ovation.sqlite").is_file())
        self.assertTrue((self.archive_dir / CATALOGS_DIRNAME / f"{HRDPS_SOURCE_ID}.sqlite").is_file())
        self.assertFalse((self.archive_dir / LEGACY_CATALOG_NAME).exists())

        with NLArchive(self.archive_dir, read_only=True) as arc:
            self.assertEqual(arc.layout, "per_source")
            integrity = arc.verify_integrity(check_blobs=True)
            self.assertTrue(integrity["ok"])

    def test_status_refresh_inspect_per_source_legacy_and_migrated(self) -> None:
        now_s = "2026-12-24T18:00:00Z"
        inspect_req = {
            "anchor_id": "st-johns",
            "valid_utc": "2026-12-25T00:00:00Z",
            "decision_cutoff_utc": now_s,
            "now_utc": now_s,
        }

        # Missing archive reports catalog_layout=None
        missing_dir = Path(self.tmp.name) / "missing-archive"
        mgr_missing = SyncManager(missing_dir, auto_sync=False)
        st_missing = mgr_missing.status()
        self.assertFalse(st_missing["archive_available"])
        self.assertIsNone(st_missing["catalog_layout"])
        _assert_no_leaks(st_missing, [str(missing_dir), str(Path.home())])

        # (a) Fresh per-source archive
        per_src_dir = Path(self.tmp.name) / "per-source-arc"
        _populate_test_archive(per_src_dir, now_utc=now_s, layout="per_source")
        mgr_ps = SyncManager(
            per_src_dir,
            auto_sync=False,
            offline_mode=False,
            now_fn=lambda: datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc),
            adapters={
                "noaa-ovation": lambda a, n, b, r: {"status": "ok", "records_added": 1, "bytes_used": 10},
                "nl-context": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
            },
        )
        client_ps = TestClient(create_app(sync_manager=mgr_ps))
        st_ps = client_ps.get("/avalon/sync/status").json()
        self.assertTrue(st_ps["archive_available"])
        self.assertEqual(st_ps["catalog_layout"], "per_source")
        _assert_no_leaks(st_ps, [str(per_src_dir), str(Path.home())])
        rr_ps = client_ps.post("/avalon/sync/refresh", json={"sources": ["noaa-ovation", "nl-context"]})
        self.assertEqual(rr_ps.status_code, 200)
        self.assertTrue(mgr_ps.wait_idle(timeout=3.0))
        insp_ps = client_ps.post("/avalon/nl/inspect", json=inspect_req).json()
        self.assertTrue(insp_ps["archive_available"])
        self.assertAlmostEqual(insp_ps["readings"]["hrdps"]["value"], 0.25, places=3)
        self.assertEqual(insp_ps["readings"]["gefs"]["member_count"], 31)
        _assert_no_leaks(insp_ps, [str(per_src_dir), str(Path.home())])

        # (b) Legacy single-file archive
        legacy_dir = Path(self.tmp.name) / "legacy-arc"
        _populate_test_archive(legacy_dir, now_utc=now_s, layout="legacy")
        self.assertTrue((legacy_dir / LEGACY_CATALOG_NAME).is_file())
        mgr_leg = SyncManager(
            legacy_dir,
            auto_sync=False,
            offline_mode=False,
            now_fn=lambda: datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc),
            adapters={
                "noaa-ovation": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
                "nl-context": lambda a, n, b, r: {"status": "ok", "records_added": 0, "bytes_used": 0},
            },
        )
        self.assertTrue(mgr_leg._is_legacy_layout())
        client_leg = TestClient(create_app(sync_manager=mgr_leg))
        st_leg = client_leg.get("/avalon/sync/status").json()
        self.assertTrue(st_leg["archive_available"])
        self.assertEqual(st_leg["catalog_layout"], "legacy")
        _assert_no_leaks(st_leg, [str(legacy_dir), str(Path.home())])
        rr_leg = client_leg.post("/avalon/sync/refresh", json={"sources": ["noaa-ovation", "nl-context"]})
        self.assertEqual(rr_leg.status_code, 200)
        self.assertTrue(mgr_leg.wait_idle(timeout=3.0))
        insp_leg = client_leg.post("/avalon/nl/inspect", json=inspect_req).json()
        self.assertEqual(insp_leg["readings"], insp_ps["readings"])
        _assert_no_leaks(insp_leg, [str(legacy_dir), str(Path.home())])

        # (c) Migrated via split_legacy_catalog()
        mig = split_legacy_catalog(legacy_dir, dry_run=False, verify=True)
        self.assertEqual(mig["status"], "migrated")
        mgr_mig = SyncManager(
            legacy_dir,
            auto_sync=False,
            offline_mode=False,
            now_fn=lambda: datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc),
        )
        self.assertFalse(mgr_mig._is_legacy_layout())
        client_mig = TestClient(create_app(sync_manager=mgr_mig))
        st_mig = client_mig.get("/avalon/sync/status").json()
        self.assertTrue(st_mig["archive_available"])
        self.assertEqual(st_mig["catalog_layout"], "per_source")
        _assert_no_leaks(st_mig, [str(legacy_dir), str(Path.home())])
        insp_mig = client_mig.post("/avalon/nl/inspect", json=inspect_req).json()
        self.assertEqual(insp_mig["readings"], insp_leg["readings"])
        _assert_no_leaks(insp_mig, [str(legacy_dir), str(Path.home())])

    def test_concurrent_inspect_read_while_writer_writes_other_source_db(self) -> None:
        now_s = "2026-12-24T18:00:00Z"
        _populate_test_archive(self.archive_dir, now_utc=now_s, layout="per_source")
        mgr = SyncManager(
            self.archive_dir,
            auto_sync=False,
            offline_mode=False,
            now_fn=lambda: datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc),
        )
        client = TestClient(create_app(sync_manager=mgr))
        writer_started = threading.Event()
        stop_writer = threading.Event()
        writer_errors: list[BaseException] = []
        writes_done = [0]

        def _bg_writer() -> None:
            try:
                with NLArchive(self.archive_dir, now_fn=lambda: now_s) as arc:
                    idx = 0
                    while not stop_writer.is_set() and idx < 25:
                        arc.put_json_record(
                            source="noaa-swpc-ovation",
                            record_type="ovation_snapshot",
                            entity_id="latest",
                            payload={"seq": idx},
                            run_utc=now_s,
                            release_utc=now_s,
                            received_utc=now_s,
                            valid_utc=now_s,
                            expires_utc="2026-12-25T00:00:00Z",
                            revision=f"r{idx:03d}",
                            tier="live",
                            provider_attribution="NOAA SWPC",
                            licence="U.S. Gov public domain",
                        )
                        idx += 1
                        writes_done[0] = idx
                        writer_started.set()
            except BaseException as exc:  # pragma: no cover - surfaced by assertEqual below
                writer_errors.append(exc)
                writer_started.set()

        t = threading.Thread(target=_bg_writer, name="test-bg-ovation-writer", daemon=True)
        t.start()
        self.assertTrue(writer_started.wait(timeout=5.0))
        try:
            for _ in range(5):
                ri = client.post(
                    "/avalon/nl/inspect",
                    json={
                        "anchor_id": "st-johns",
                        "valid_utc": "2026-12-25T00:00:00Z",
                        "decision_cutoff_utc": now_s,
                        "now_utc": now_s,
                    },
                )
                self.assertEqual(ri.status_code, 200)
                body = ri.json()
                self.assertTrue(body["archive_available"])
                self.assertAlmostEqual(body["readings"]["hrdps"]["value"], 0.25, places=3)
                _assert_no_leaks(body, self.forbidden_paths)
        finally:
            stop_writer.set()
            t.join(timeout=5.0)
        self.assertEqual(writer_errors, [])
        self.assertGreater(writes_done[0], 0)

    def test_routes_do_not_block_on_locked_other_source_db(self) -> None:
        now_s = "2026-12-24T18:00:00Z"
        _populate_test_archive(self.archive_dir, now_utc=now_s, layout="per_source")

        def _ovation(arc: NLArchive, now: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            arc.update_sync_checkpoint("noaa-swpc-ovation", last_success_utc=now, updated_utc=now)
            return {"status": "ok", "records_added": 0, "bytes_used": 0}

        mgr = SyncManager(
            self.archive_dir,
            offline_mode=False,
            now_fn=lambda: datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc),
            adapters={"noaa-ovation": _ovation},
        )
        client = TestClient(create_app(sync_manager=mgr))
        with NLArchive(self.archive_dir, now_fn=lambda: now_s) as backfill:
            # Hold the GOES-19 write lock for the whole block, as a backfill commit would.
            with backfill._transaction(GOES19_SOURCE_ID):
                started = time.monotonic()
                st = client.get("/avalon/sync/status").json()
                self.assertTrue(st["archive_available"])
                rr = client.post("/avalon/sync/refresh", json={"sources": ["noaa-ovation"]})
                self.assertEqual(rr.status_code, 200)
                self.assertTrue(mgr.wait_idle(timeout=5.0))
                ri = client.post(
                    "/avalon/nl/inspect",
                    json={"anchor_id": "st-johns", "valid_utc": "2026-12-25T00:00:00Z", "now_utc": now_s},
                )
                self.assertEqual(ri.status_code, 200)
                self.assertAlmostEqual(ri.json()["readings"]["hrdps"]["value"], 0.25, places=3)
                # SQLite would wait 30 s for a contended write lock.
                self.assertLess(time.monotonic() - started, 10.0)
        by_id = {s["source_id"]: s for s in mgr.status()["sources"]}
        self.assertEqual(by_id["noaa-ovation"]["state"], "up_to_date")

    def test_legacy_layout_runs_free_sources_sequentially(self) -> None:
        _populate_test_archive(self.archive_dir, layout="legacy")
        guard = threading.Lock()
        overlaps: list[str] = []
        ran: list[str] = []

        def _make(name: str):
            def _adapter(arc: NLArchive, now: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
                if not guard.acquire(blocking=False):
                    overlaps.append(name)
                    return {"status": "ok"}
                try:
                    time.sleep(0.03)
                    ran.append(name)
                finally:
                    guard.release()
                return {"status": "ok"}
            return _adapter

        ids = ["noaa-ovation", "nl-hrdps", "nl-gefs"]
        mgr = SyncManager(self.archive_dir, offline_mode=False, adapters={i: _make(i) for i in ids})
        mgr.trigger_refresh(sources=ids, background=False)
        self.assertEqual(overlaps, [])
        self.assertEqual(ran, ids)

    def test_retrigger_while_batch_runs_coalesces_and_never_overlaps(self) -> None:
        entered = threading.Event()
        release = threading.Event()
        lock = threading.Lock()
        active = [0]
        peak = [0]
        calls = {"goes": 0, "ovation": 0}

        def _goes(arc: NLArchive, now: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
                calls["goes"] += 1
            entered.set()
            release.wait(timeout=5.0)
            with lock:
                active[0] -= 1
            return {"status": "ok"}

        def _ovation(arc: NLArchive, now: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            calls["ovation"] += 1
            return {"status": "ok"}

        mgr = SyncManager(
            self.archive_dir, offline_mode=False, adapters={"nl-truth": _goes, "noaa-ovation": _ovation}
        )
        sources = ["nl-truth", "noaa-ovation"]
        try:
            mgr.trigger_refresh(sources=sources)
            self.assertTrue(entered.wait(timeout=5.0))
            # Two forced re-triggers collapse into one follow-up; the unforced one is debounced.
            for _ in range(2):
                res = mgr.trigger_refresh(sources=["nl-truth"], force=True)
                self.assertEqual(res["status"], "already_syncing")
            mgr.trigger_refresh(sources=["noaa-ovation"])
        finally:
            release.set()
        self.assertTrue(mgr.wait_idle(timeout=5.0))
        self.assertEqual(calls, {"goes": 2, "ovation": 1})
        self.assertEqual(peak[0], 1)

    def test_stop_skips_queued_sources_while_pool_runs(self) -> None:
        release = threading.Event()
        all_busy = threading.Barrier(5, timeout=5.0)
        ran: list[str] = []

        def _slow(arc: NLArchive, now: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            all_busy.wait()
            release.wait(timeout=5.0)
            return {"status": "ok"}

        def _queued(name: str):
            def _adapter(arc: NLArchive, now: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
                ran.append(name)
                return {"status": "ok"}
            return _adapter

        adapters = {i: _slow for i in ("noaa-ovation", "nl-context", "nl-truth", "nl-hrdps")}
        adapters["nl-gefs"] = _queued("nl-gefs")
        adapters["nl-wn3"] = _queued("nl-wn3")
        mgr = SyncManager(self.archive_dir, offline_mode=False, adapters=adapters)
        try:
            mgr.trigger_refresh(include_billable=True)
            all_busy.wait()
            started = time.monotonic()
            mgr.stop(timeout=0.1)
            self.assertLess(time.monotonic() - started, 2.0)
        finally:
            release.set()
        self.assertTrue(mgr.wait_idle(timeout=5.0))
        self.assertEqual(ran, [], "Queued free and billable sources must not start after stop()")

    def test_unexpected_worker_fault_is_reported_per_source(self) -> None:
        mgr = SyncManager(
            self.archive_dir,
            offline_mode=False,
            adapters={"noaa-ovation": lambda a, n, b, r: {"status": "ok"}},
        )
        original = mgr._run_source_once

        def _faulty(source_id: str, req: object) -> None:
            if source_id == "nl-hrdps":
                raise RuntimeError("fault near catalogs/eccc-hrdps.sqlite")
            original(source_id, req)

        with patch.object(mgr, "_run_source_once", side_effect=_faulty):
            mgr.trigger_refresh(sources=["noaa-ovation", "nl-hrdps"], background=False)
        st = mgr.status()
        by_id = {s["source_id"]: s for s in st["sources"]}
        self.assertEqual(by_id["noaa-ovation"]["state"], "up_to_date")
        self.assertEqual(by_id["nl-hrdps"]["state"], "error")
        self.assertIn("RuntimeError", by_id["nl-hrdps"]["error"])
        _assert_no_leaks(st, self.forbidden_paths)

    def test_finishing_worker_does_not_clear_successor_flag(self) -> None:
        mgr = SyncManager(self.archive_dir, offline_mode=False)
        real_lock = mgr._lock

        class _HandoverLock:
            """Simulates a new worker claiming the flag right after the old one releases it."""

            handed_over = False

            def __enter__(self) -> None:
                real_lock.acquire()

            def __exit__(self, *exc: object) -> None:
                if not mgr._worker_running and not self.handed_over:
                    self.handed_over = True
                    mgr._worker_running = True
                real_lock.release()

        mgr._worker_running = True
        mgr._lock = _HandoverLock()  # type: ignore[assignment]
        with patch.object(mgr, "_stop_event") as stop_event:
            stop_event.is_set.return_value = False
            mgr._drain_pending()
        self.assertTrue(mgr._worker_running, "Successor worker must keep ownership of the running flag")

    def test_default_truth_adapter_fetches_stations_before_goes(self) -> None:
        mgr = SyncManager(self.archive_dir, offline_mode=False)
        with patch(
            "poc.map.server.avalon.nl_truth_ingest.sync_once", return_value={"status": "ok"}
        ) as sync_once:
            mgr.trigger_refresh(sources=["nl-truth"], background=False)
        self.assertEqual(sync_once.call_args.kwargs["sources"], (ECCC_SOURCE_ID, GOES19_SOURCE_ID))

    def test_privacy_redaction_strips_per_source_sqlite_paths(self) -> None:
        samples = [
            f"SQLite error in {self.archive_dir}/catalogs/eccc-hrdps.sqlite",
            "Lock error on catalogs/noaa-gefs-v12.sqlite-wal",
            r"Failure at catalogs\goes19-abi.sqlite-shm",
            "Corrupt backup catalog.sqlite.legacy-bak",
            "Unexpected m5-wn3.sqlite reference",
        ]
        for raw in samples:
            cleaned = _sanitize_error_text(raw, self.archive_dir)
            self.assertIsNone(_SQLITE_LEAK_RE.search(cleaned), f"Unredacted sqlite leak: {cleaned}")
            self.assertNotIn(str(self.archive_dir), cleaned)

        for bad in (
            "catalog.sqlite",
            "catalogs/eccc-hrdps.sqlite",
            "catalogs/noaa-gefs-v12.sqlite-wal",
            "catalog.sqlite.legacy-bak",
            "m5-wn3.sqlite",
        ):
            with self.assertRaises(SyncValidationError):
                _assert_privacy_safe({"error": f"failed reading {bad}"}, [])

        def _boom(arc: NLArchive, now_s: str, inc_bill: bool, rem: Decimal) -> dict[str, object]:
            raise RuntimeError(f"disk error in {self.archive_dir}/catalogs/eccc-hrdps.sqlite-wal")

        mgr = SyncManager(
            self.archive_dir,
            auto_sync=False,
            offline_mode=False,
            adapters={"nl-hrdps": _boom},
        )
        mgr.trigger_refresh(sources=["nl-hrdps"], background=False)
        st = mgr.status()
        by_id = {s["source_id"]: s for s in st["sources"]}
        self.assertEqual(by_id["nl-hrdps"]["state"], "error")
        self.assertIsNone(_SQLITE_LEAK_RE.search(by_id["nl-hrdps"]["error"] or ""))
        _assert_no_leaks(st, self.forbidden_paths)


if __name__ == "__main__":
    unittest.main()
