"""App-open GEFS and HRDPS refresh: unpublished runs, missed days, failing hosts (#961).

The real registry and ``SyncManager`` run against a temporary archive. Only
``httpx.Client`` and the two GRIB decoders are replaced, with fake providers and
a fixed clock. All values are synthetic.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest.mock import patch

import httpx
import numpy as np

from avalon import nl_gefs_ingest, nl_hrdps_ingest
from avalon.nl_archive import ArchiveValidationError, NLArchive
from avalon.sync_manager import SyncManager

NOW = datetime(2026, 12, 24, 18, 26, 28, tzinfo=timezone.utc)
GEFS = "noaa-gefs-v12"
HRDPS = "eccc-hrdps"
CLOUD = "total_cloud_cover"
LAT = np.arange(46.5, 51.76, 0.25)
LON = np.arange(-59.5, -52.49, 0.25)


def utc(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H").replace(tzinfo=timezone.utc)


def iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class Response:
    def __init__(self, url: str, status_code: int, content: bytes = b""):
        self.url, self.status_code, self.content, self.headers = url, status_code, content, {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("GET", self.url)
            raise httpx.HTTPStatusError(
                "error", request=request, response=httpx.Response(self.status_code, request=request)
            )


class Provider:
    """Both fake hosts. ``published[source][run]`` is the newest lead available."""

    def __init__(self) -> None:
        self.published: dict[str, dict[datetime, int]] = {GEFS: {}, HRDPS: {}}
        self.requests: list[tuple[str, str]] = []
        self.clients = 0
        self.fail = lambda url: None  # may return an exception or an HTTP status
        self._lock = threading.Lock()

    def publish(self, source: str, run: str, max_lead: int = 384) -> None:
        self.published[source][utc(run)] = max_lead

    def publish_every_cycle(self, source: str, first: str, last: str) -> None:
        run = utc(first)
        while run <= utc(last):
            self.publish(source, iso(run)[:13])
            run += timedelta(hours=6)

    def get(self, url: str, headers=None) -> Response:
        ranged = (headers or {}).get("Range", "")
        with self._lock:
            self.requests.append((url, ranged))
        failure = self.fail(url)
        if isinstance(failure, Exception):
            raise failure
        if failure is not None:
            return Response(url, failure)
        gefs = re.search(r"gefs\.(\d{8})/(\d\d)/.*\.f(\d{3})(\.idx)?$", url)
        hrdps = re.search(r"/(\d{8})/WXO-DD/model_hrdps/continental/2\.5km/(\d\d)/(\d{3})/", url)
        source, match = (GEFS, gefs) if gefs else (HRDPS, hrdps)
        run = datetime.strptime(match[1] + match[2], "%Y%m%d%H").replace(tzinfo=timezone.utc)
        lead = int(match[3])
        newest = self.published[source].get(run)
        if newest is None or lead > newest:
            return Response(url, 404)
        if gefs and gefs[4]:
            stamp = run.strftime("d=%Y%m%d%H")
            idx = f"1:0:{stamp}:TCDC:entire atmosphere:{lead} hour fcst:\n2:100:{stamp}:HGT:cloud ceiling:x:\n"
            return Response(url, 200, idx.encode())
        return Response(url, 206 if ranged else 200, b"GRIB")

    def client(self, *args, **kwargs):
        self.clients += 1
        provider = self

        class Client:
            def get(self, url, headers=None):
                return provider.get(url, headers)

            def close(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        return Client()


def fake_gefs_decode(payload: bytes):
    values = np.full((LAT.size, LON.size), 40.0, dtype=np.float32)
    return nl_gefs_ingest.DecodedGribField(values, LAT, LON, "%", "tcc")


# The real Datamart decoder returns the 2.5 km grid as an external geometry, which
# is archived once as a JSON record. A fixture with inline axes would skip that.
GRID = {"shift": 0.0}


def geometry() -> dict:
    lats = [[46.5 + GRID["shift"]] * 3, [49.0 + GRID["shift"]] * 3, [51.5 + GRID["shift"]] * 3]
    return {"grid_kind": "rotated_ll", "crop_shape": [3, 3], "lat_grid": lats,
            "lon_grid": [[-59.0, -56.0, -53.0]] * 3}


def fake_hrdps_decode(payload, *, field, run_utc, expected_lead_hour, received_utc, now_utc, grid_id, backend,
                      revision, bbox):
    run = datetime.strptime(run_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    spec = nl_hrdps_ingest.HRDPS_FIELD_SPECS[field]
    value = 270.0 if field == "temperature_2m" else 5.0
    valid = iso(run + timedelta(hours=expected_lead_hour))
    return nl_hrdps_ingest.DecodedHRDPSSlice(
        field=field, data=np.full((3, 3), value, dtype=np.float32), run_utc=run_utc, release_utc=received_utc,
        received_utc=received_utc, valid_utc=valid, lead_hour=expected_lead_hour, units=spec.units,
        grid_id=grid_id, grid_meta={"crs": "rotated", "bbox": dict(bbox)},
        backend=backend, provider_attribution="synthetic", licence="synthetic", revision=revision,
        extra_meta={"_external_grid_geometry": geometry()},
    )


class RefreshCase(unittest.TestCase):
    source = ""
    sync_id = ""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "archive"
        self.provider = Provider()
        self.clock = [NOW]
        for patcher in (
            patch("httpx.Client", self.provider.client),
            patch.object(nl_gefs_ingest, "decode_grib2_message", fake_gefs_decode),
            patch.object(nl_hrdps_ingest, "decode_hrdps_grib2", fake_hrdps_decode),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.manager = SyncManager(self.dir, offline_mode=False, now_fn=lambda: self.clock[0])

    def open_app(self, **kwargs) -> dict:
        self.manager.trigger_refresh(sources=[self.sync_id], background=False, **kwargs)
        return next(s for s in self.manager.status()["sources"] if s["source_id"] == self.sync_id)

    def rows(self) -> dict:
        with NLArchive(self.dir, read_only=True) as archive:
            return archive.existing_grid_slices(self.source)

    def records(self) -> set:
        """Every stored row with its identity and content (not the latest-run pointer flags)."""
        import sqlite3

        db = sqlite3.connect(f"file:{self.dir}/catalogs/{self.source}.sqlite?mode=ro", uri=True)
        try:
            return set(db.execute(
                "SELECT slice_id, field, run_utc, valid_utc, received_utc, record_sha256 FROM grid_slices"
            ))
        finally:
            db.close()

    def leads(self, run: str, field: str = CLOUD) -> list[int]:
        start = utc(run)
        return sorted(
            int((datetime.strptime(valid, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) - start)
                / timedelta(hours=1))
            for f, r, valid in self.rows() if f == field and r == iso(start)
        )


class GEFSRefresh(RefreshCase):
    source = GEFS
    sync_id = "nl-gefs"
    current = [3, 6, 9, 12, 15, 18, 21, 24, 30, 36, 42, 48]

    def test_unpublished_newest_run_is_not_an_error_and_keeps_data(self) -> None:
        self.provider.publish(GEFS, "2026-12-24T12")
        self.clock[0] = NOW - timedelta(hours=3)
        self.open_app()
        before = self.records()
        self.clock[0] = NOW
        self.provider.requests.clear()
        row = self.open_app(force=True)
        self.assertEqual(row["state"], "not_published", row["error"])
        self.assertIsNone(row["error"])
        self.assertIn("2026-12-24 18:00 UTC", row["note"])
        self.assertLessEqual(len(self.provider.requests), 2)
        self.assertEqual(self.records(), before)

    def test_requests_total_cloud_only_at_the_documented_leads(self) -> None:
        self.provider.publish(GEFS, "2026-12-24T12")
        row = self.open_app()
        self.assertEqual(self.leads("2026-12-24T12"), self.current)
        self.assertEqual({f for f, _, _ in self.rows()}, {CLOUD})
        ranged = [url for url, ranged in self.provider.requests if ranged]
        self.assertEqual(len(ranged), 31 * len(self.current))
        self.assertEqual(row["latest_run_utc"], "2026-12-24T12:00:00Z")

    def test_partly_published_run_stores_only_complete_leads_then_finishes(self) -> None:
        self.provider.publish(GEFS, "2026-12-24T12", max_lead=9)
        self.provider.fail = lambda url: 404 if "gep07" in url and ".f009" in url else None
        row = self.open_app()
        self.assertEqual(row["state"], "not_published", row["error"])
        self.assertEqual(self.leads("2026-12-24T12"), [3, 6])
        before = self.records()

        # Published now. A quick reopen waits; one after the retry delay picks it up.
        self.provider.publish(GEFS, "2026-12-24T12")
        self.provider.publish(GEFS, "2026-12-24T18")
        self.provider.fail = lambda url: None
        self.provider.requests.clear()
        self.clock[0] = NOW + timedelta(minutes=5)
        self.assertEqual(self.open_app()["state"], "not_published")
        self.assertEqual(self.provider.requests, [])
        self.clock[0] = NOW + timedelta(minutes=20)
        self.assertEqual(self.open_app()["state"], "up_to_date")
        self.assertEqual(self.leads("2026-12-24T18"), self.current)
        self.assertLessEqual(before, self.records())

    def test_a_cycle_started_after_a_good_refresh_is_not_hidden_by_the_debounce(self) -> None:
        self.provider.publish(GEFS, "2026-12-24T12")
        self.clock[0] = utc("2026-12-24T17")
        self.assertEqual(self.open_app()["state"], "up_to_date")
        self.provider.requests.clear()
        self.clock[0] = utc("2026-12-24T17") + timedelta(minutes=30)
        self.assertEqual(self.open_app()["state"], "up_to_date")
        self.assertEqual(self.provider.requests, [])
        self.clock[0] = NOW
        self.assertEqual(self.open_app()["state"], "not_published")

    def test_host_timing_out_is_an_error_after_one_request_and_keeps_data(self) -> None:
        self.provider.publish(GEFS, "2026-12-24T12")
        self.open_app()
        before = self.records()
        self.provider.fail = lambda url: httpx.ConnectTimeout("synthetic timeout")
        self.provider.requests.clear()
        self.clock[0] = NOW + timedelta(hours=7)
        row = self.open_app()
        self.assertEqual(row["state"], "error")
        self.assertIn("ConnectTimeout", row["error"])
        self.assertLessEqual(len(self.provider.requests), 2)
        self.assertEqual(self.records(), before)
        # App reopens do not repeat the failing pass at once.
        self.provider.requests.clear()
        self.clock[0] += timedelta(minutes=2)
        self.assertEqual(self.open_app()["state"], "error")
        self.assertEqual(self.provider.requests, [])

    def test_long_absent_newest_run_is_a_real_failure(self) -> None:
        row = self.open_app()
        self.assertEqual(row["state"], "error")
        self.assertIn("run_overdue", row["error"])

    def test_missed_days_are_filled_up_to_the_limit(self) -> None:
        self.provider.publish_every_cycle(GEFS, "2026-12-10T00", "2026-12-24T12")
        self.clock[0] = utc("2026-12-14T12")
        self.open_app()
        before = self.records()
        self.clock[0] = NOW
        self.open_app()
        for day in range(18, 25):
            self.assertLessEqual({18, 24}, set(self.leads(f"2026-12-{day}T06")), day)
        self.assertEqual(self.leads("2026-12-20T06"), [18, 24])
        self.assertEqual(self.leads("2026-12-17T06"), [], "older than the 7 day limit")
        self.assertLessEqual(before, self.records())

    def test_first_open_does_not_reach_back(self) -> None:
        self.provider.publish_every_cycle(GEFS, "2026-12-10T00", "2026-12-24T12")
        self.open_app()
        self.assertEqual({r for _, r, _ in self.rows()}, {"2026-12-24T12:00:00Z", "2026-12-24T06:00:00Z"})

    def test_interrupted_catch_up_resumes_without_partial_slices(self) -> None:
        self.provider.publish_every_cycle(GEFS, "2026-12-18T00", "2026-12-24T12")
        self.clock[0] = utc("2026-12-20T12")
        self.open_app()
        self.clock[0] = NOW
        self.provider.fail = (
            lambda url: httpx.ReadTimeout("synthetic") if "gefs.20261222/06" in url and "gep30" in url
            and not url.endswith(".idx") else None
        )
        row = self.open_app()
        self.assertEqual(row["state"], "error")
        self.assertEqual(self.leads("2026-12-22T06"), [], "a lead with a failed member must not be stored")
        self.assertEqual(self.leads("2026-12-21T06"), [18, 24])
        before = self.records()
        self.provider.fail = lambda url: None
        self.provider.requests.clear()
        self.clock[0] = NOW + timedelta(minutes=20)
        self.assertEqual(self.open_app()["state"], "not_published")
        for day in (21, 22, 23, 24):
            self.assertLessEqual({18, 24}, set(self.leads(f"2026-12-{day}T06")), day)
        self.assertFalse([u for u, _ in self.provider.requests if "gefs.20261221/06" in u])
        self.assertLessEqual(before, self.records())


class HRDPSGeometry(RefreshCase):
    """One run stored in more than one pass, as on the live archive."""

    source = HRDPS
    sync_id = "nl-hrdps"

    def tearDown(self) -> None:
        GRID["shift"] = 0.0

    def geometry_records(self) -> list:
        with NLArchive(self.dir, read_only=True) as archive:
            return archive.list_json_records(HRDPS, record_type="hrdps_grid_geometry", include_data=True)

    def two_passes(self, shift: float = 0.0) -> dict:
        self.provider.publish(HRDPS, "2026-12-24T18", max_lead=4)
        self.open_app()
        before = self.records()
        self.provider.publish(HRDPS, "2026-12-24T18")
        GRID["shift"] = shift
        self.clock[0] = NOW + timedelta(minutes=20)
        row = self.open_app()
        self.assertLessEqual(before, self.records())
        return row

    def latitude_of(self, lead: int) -> float:
        """The latitude a reader attaches to the north-most row of one stored slice."""
        valid = iso(utc("2026-12-24T18") + timedelta(hours=lead))
        with NLArchive(self.dir, read_only=True) as archive:
            rows = archive._query_grid_rows(
                source=HRDPS, field=CLOUD, valid_start_dt=utc(valid[:13]), valid_end_dt=utc(valid[:13]),
                decision_cutoff_dt=None, snapshot_role=None, mode="any", now_dt=NOW, include_array=False,
                latest_per_valid=True,
            )
        geom_id = rows[0][0].extra_meta["grid_geometry_entity_id"]
        (record,) = [r for r in self.geometry_records() if r.entity_id == geom_id]
        return record.data["lat_grid"][2][0]

    def test_a_later_pass_completes_a_run_and_reuses_the_geometry(self) -> None:
        row = self.two_passes()
        self.assertEqual(row["state"], "up_to_date", row["error"])
        self.assertEqual(self.leads("2026-12-24T18"), list(range(25)))
        self.assertEqual(len(self.geometry_records()), 1)

    def test_a_different_geometry_gets_its_own_record(self) -> None:
        row = self.two_passes(shift=0.01)
        self.assertEqual(row["state"], "up_to_date", row["error"])
        self.assertEqual(len(self.geometry_records()), 2)
        self.assertEqual(self.latitude_of(2), 51.5)
        self.assertEqual(self.latitude_of(20), 51.51)

    def test_a_record_under_the_old_entity_id_stays_and_the_run_completes(self) -> None:
        self.provider.publish(HRDPS, "2026-12-24T12")
        with NLArchive(self.dir) as archive:
            archive.put_json_record(
                source=HRDPS, record_type="hrdps_grid_geometry", entity_id="nl-island-hrdps-2p5km:3x3",
                payload=geometry(), run_utc="2026-12-24T12:00:00Z", release_utc="2026-12-24T15:00:00Z",
                received_utc="2026-12-24T15:00:00Z", valid_utc="2026-12-24T12:00:00Z", revision="r001",
                tier="historical_archive", provider_attribution="synthetic", licence="synthetic",
                units="degrees",
            )
        old = self.geometry_records()
        row = self.open_app()
        self.assertEqual(row["state"], "not_published", row["error"])
        self.assertEqual(self.leads("2026-12-24T12"), list(range(25)))
        self.assertIn(old[0], self.geometry_records())

    def test_point_reads_find_the_geometry_whatever_pass_stored_it(self) -> None:
        self.two_passes()
        with NLArchive(self.dir, read_only=True) as archive:
            series = nl_hrdps_ingest.load_hrdps_point_series(
                archive, 49.0, -56.0, "2026-12-24T18:00:00Z", "2026-12-25T18:00:00Z", fields=(CLOUD,),
                decision_cutoff_utc=iso(NOW + timedelta(hours=1)), mode="any",
                now_utc=iso(NOW + timedelta(hours=1)),
            )
        self.assertEqual(len(series["fields"][CLOUD]["series"]), 25)

    def test_a_reused_geometry_received_after_the_cutoff_is_still_read(self) -> None:
        self.provider.publish(HRDPS, "2026-12-24T12")
        self.open_app()
        earlier = iso(NOW - timedelta(hours=1))
        with NLArchive(self.dir) as archive:
            nl_hrdps_ingest.sync_once(
                archive, run_utcs=["2026-12-24T06:00:00Z"], lead_hours=(6,), now_utc=earlier, fields=(CLOUD,),
                backends=[nl_hrdps_ingest.MSCDatamartBackend(fetch_fn=lambda url: b"GRIB")],
            )
        self.provider.publish(HRDPS, "2026-12-24T06")
        with NLArchive(self.dir, read_only=True) as archive:
            series = nl_hrdps_ingest.load_hrdps_point_series(
                archive, 49.0, -56.0, "2026-12-24T12:00:00Z", "2026-12-24T12:00:00Z", fields=(CLOUD,),
                decision_cutoff_utc=earlier, mode="any", now_utc=earlier,
            )
        self.assertEqual(len(series["fields"][CLOUD]["series"]), 1)

    def test_one_rejected_write_does_not_lose_the_other_slices_or_runs(self) -> None:
        self.provider.publish_every_cycle(HRDPS, "2026-12-23T12", "2026-12-24T12")
        real = nl_hrdps_ingest.write_hrdps_slice

        def write(archive, slc, **kwargs):
            if slc.run_utc == "2026-12-24T12:00:00Z" and slc.lead_hour == 3 and slc.field == CLOUD:
                raise ArchiveValidationError("immutable_conflict", "synthetic")
            return real(archive, slc, **kwargs)

        with patch.object(nl_hrdps_ingest, "write_hrdps_slice", write):
            row = self.open_app()
        self.assertEqual((row["state"], row["error"]), ("error", "hrdps:immutable_conflict"))
        self.assertEqual(self.leads("2026-12-24T12"), [h for h in range(25) if h != 3])
        self.assertEqual(self.leads("2026-12-24T06"), [0, 1, 2, 3, 4, 5, 12, 18])
        with NLArchive(self.dir, read_only=True) as archive:
            completed = archive.get_sync_checkpoint(HRDPS).cursor["completed_runs"]
        self.assertNotIn("2026-12-24T12:00:00Z", completed)


class HRDPSRefresh(RefreshCase):
    source = HRDPS
    sync_id = "nl-hrdps"
    core = ("total_cloud_cover", "temperature_2m", "relative_humidity_2m", "wind_speed_10m")
    reduced = [0, 1, 2, 3, 4, 5, 12, 18]

    def test_unpublished_newest_run_is_not_an_error_and_keeps_data(self) -> None:
        self.provider.publish(HRDPS, "2026-12-24T12")
        self.clock[0] = NOW - timedelta(hours=3)
        self.open_app()
        before = self.records()
        self.clock[0] = NOW
        self.provider.requests.clear()
        row = self.open_app(force=True)
        self.assertEqual(row["state"], "not_published", row["error"])
        self.assertIsNone(row["error"])
        self.assertIn("2026-12-24 18:00 UTC", row["note"])
        self.assertLessEqual(len(self.provider.requests), 2)
        self.assertEqual(self.records(), before)

    def test_current_run_takes_the_full_set_over_one_client(self) -> None:
        self.provider.publish(HRDPS, "2026-12-24T12")
        self.open_app()
        for field in self.core:
            self.assertEqual(self.leads("2026-12-24T12", field), list(range(25)), field)
        self.assertEqual(self.provider.clients, 1)
        self.assertFalse([u for u, _ in self.provider.requests if "VIS" in u])
        self.assertEqual(len(self.provider.requests), len({u for u, _ in self.provider.requests}) )

    def test_partly_published_run_keeps_what_exists_then_finishes(self) -> None:
        self.provider.publish(HRDPS, "2026-12-24T18", max_lead=4)
        row = self.open_app()
        self.assertEqual(row["state"], "not_published", row["error"])
        self.assertEqual(self.leads("2026-12-24T18"), [0, 1, 2, 3, 4])
        before = self.records()
        self.provider.publish(HRDPS, "2026-12-24T18")
        self.clock[0] = NOW + timedelta(minutes=20)
        self.assertEqual(self.open_app()["state"], "up_to_date")
        self.assertEqual(self.leads("2026-12-24T18"), list(range(25)))
        self.assertLessEqual(before, self.records())

    def test_one_host_timing_out_is_tried_once(self) -> None:
        self.provider.publish(HRDPS, "2026-12-24T12")
        self.provider.fail = (
            lambda url: httpx.ConnectTimeout("synthetic handshake") if "dd.weather.gc.ca" in url else None
        )
        row = self.open_app()
        self.assertEqual(row["state"], "not_published", row["error"])
        self.assertEqual(self.leads("2026-12-24T12"), list(range(25)))
        slow = [u for u, _ in self.provider.requests if "dd.weather.gc.ca" in u]
        self.assertLessEqual(len(slow), 8, "only requests already in flight may reach a failing host")

    def test_both_hosts_timing_out_is_an_error_after_a_few_requests(self) -> None:
        self.provider.publish(HRDPS, "2026-12-24T12")
        self.open_app()
        before = self.records()
        self.provider.fail = lambda url: httpx.ConnectTimeout("synthetic handshake")
        self.provider.requests.clear()
        self.clock[0] = NOW + timedelta(hours=7)
        row = self.open_app()
        self.assertEqual(row["state"], "error")
        self.assertIn("fetch_failed", row["error"])
        self.assertLessEqual(len(self.provider.requests), 2)
        self.assertEqual(self.records(), before)

    def test_hosts_failing_mid_run_stop_the_pass(self) -> None:
        self.provider.publish(HRDPS, "2026-12-24T12")
        self.provider.fail = lambda url: None if "/000/" in url else httpx.ReadTimeout("synthetic")
        row = self.open_app()
        self.assertEqual(row["state"], "error")
        self.assertIn("fetch_failed", row["error"])
        self.assertLessEqual(len(self.provider.requests), 24, "4 lead-0 files and only what was in flight")

    def test_a_pass_past_its_deadline_stops_and_says_so(self) -> None:
        self.provider.publish(HRDPS, "2026-12-24T12")
        with patch.object(nl_hrdps_ingest, "HRDPS_REFRESH_DEADLINE_SECONDS", -1.0):
            row = self.open_app()
        self.assertEqual(row["error"], "hrdps:deadline_exceeded")
        self.assertEqual(self.provider.requests, [])

    def test_server_error_and_long_absence_are_real_failures(self) -> None:
        self.provider.fail = lambda url: 500
        self.assertEqual(self.open_app()["state"], "error")
        self.provider.fail = lambda url: None
        row = self.open_app(force=True)
        self.assertEqual(row["state"], "error")
        self.assertIn("run_overdue", row["error"])

    def test_missed_days_are_filled_up_to_the_limit(self) -> None:
        self.provider.publish_every_cycle(HRDPS, "2026-12-18T00", "2026-12-24T12")
        self.clock[0] = utc("2026-12-19T12")
        self.open_app()
        before = self.records()
        self.clock[0] = NOW
        self.open_app()
        self.assertEqual(self.leads("2026-12-22T00"), self.reduced)
        self.assertEqual(self.leads("2026-12-22T00", "temperature_2m"), [])
        self.assertEqual(self.leads("2026-12-24T06"), self.reduced)
        self.assertEqual(self.leads("2026-12-21T12"), [], "older than the 3 day limit")
        self.assertEqual(self.leads("2026-12-24T12", "temperature_2m"), list(range(25)))
        self.assertLessEqual(before, self.records())

    def test_partial_run_listed_as_completed_is_repaired(self) -> None:
        with NLArchive(self.dir) as archive:
            backend = nl_hrdps_ingest.MSCDatamartBackend(fetch_fn=lambda url: b"GRIB")
            nl_hrdps_ingest.sync_once(
                archive, run_utcs=["2026-12-23T18:00:00Z"], lead_hours=(0, 6, 12, 24), backends=[backend],
                fields=self.core, now_utc="2026-12-24T01:00:00Z",
            )
            self.assertIn(
                "2026-12-23T18:00:00Z", archive.get_sync_checkpoint(HRDPS).cursor["completed_runs"]
            )
            # As on the live archive, the newest run is already whole, so the top-up of the
            # older run is the pass's first write.
            nl_hrdps_ingest.sync_once(
                archive, run_utcs=["2026-12-24T12:00:00Z"], backends=[backend], fields=self.core,
                now_utc="2026-12-24T16:00:00Z",
            )
        before = self.records()
        self.provider.publish_every_cycle(HRDPS, "2026-12-23T00", "2026-12-24T12")
        self.open_app()
        self.assertEqual(self.leads("2026-12-23T18"), [0, 1, 2, 3, 4, 5, 6, 12, 18, 24])
        self.assertLessEqual(before, self.records())

    def test_interrupted_catch_up_resumes(self) -> None:
        self.provider.publish_every_cycle(HRDPS, "2026-12-22T00", "2026-12-24T12")
        self.clock[0] = utc("2026-12-22T06")
        self.open_app()
        self.clock[0] = NOW
        self.provider.fail = lambda url: httpx.ReadTimeout("synthetic") if "/20261223/" in url else None
        self.assertEqual(self.open_app()["state"], "error")
        self.assertEqual(self.leads("2026-12-23T00"), [])
        before = self.records()
        self.provider.fail = lambda url: None
        self.clock[0] = NOW + timedelta(minutes=20)
        self.open_app()
        self.assertEqual(self.leads("2026-12-23T00"), self.reduced)
        self.assertEqual(self.leads("2026-12-24T06"), self.reduced)
        self.assertLessEqual(before, self.records())


class AIFSBackfillCycle(unittest.TestCase):
    def test_dry_run_lists_aifs_at_06_utc(self) -> None:
        from avalon.backfill_nl_year import run_backfill

        plan = run_backfill(dry_run=True, sources=["ecmwf-aifs"], now_utc=iso(NOW))
        self.assertIn('"cycle_hours": [6]', json.dumps(plan["sources"]["ecmwf-aifs"]))


if __name__ == "__main__":
    unittest.main()
