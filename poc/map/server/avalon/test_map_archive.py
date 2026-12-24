"""Archive-backed Avalon map reader and routes (#963). All data here is synthetic."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient
import numpy as np

from poc.map.server.app import create_app
from poc.map.server.avalon.map_archive import MapArchive
from poc.map.server.avalon.nl_archive import NLArchive
from poc.map.server.avalon.source_registry import DEFAULT_REGISTRY, SourceRegistry, ensemble_source

NOW = datetime(2026, 8, 10, 12, 20, tzinfo=timezone.utc)
AXES = {"lat_axis": [47.25, 47.5, 47.75], "lon_axis": [-53.75, -53.5, -53.25, -53.0, -52.75]}
IFS, AIFS, GEFS, WN3, HRDPS = (
    "ecmwf-ifs-ens", "ecmwf-aifs-ens", "noaa-gefs-v12", "weathernext-3", "eccc-hrdps")


def z(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def at(hour: float, day: int = 10) -> datetime:
    return datetime(2026, 8, day, tzinfo=timezone.utc) + timedelta(hours=hour)


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name) / "archive"
        self.writer = NLArchive(self.dir)
        self.addCleanup(self.writer.close)

    def put(self, source, run, valid, array, *, field="total_cloud_cover", units="%",
            grid_meta=None, extra_meta=None, revision="r1", expires=None):
        array = np.asarray(array, dtype=np.float32)
        return self.writer.put_grid_slice(
            source=source, field=field, array=array, units=units,
            run_utc=z(run), release_utc=z(run), received_utc=z(run), valid_utc=z(valid),
            expires_utc=None if expires is None else z(expires), revision=revision,
            grid_meta=dict(grid_meta or AXES), extra_meta=extra_meta,
            member_ids=list(range(array.shape[0])) if array.ndim == 3 else None,
            provider_attribution=f"Synthetic {source}", licence="Test only https://example.invalid/terms",
        )

    def members(self, value, count=3):
        return np.full((count, 3, 5), value, dtype=np.float32)

    def reader(self, registry=DEFAULT_REGISTRY, now=NOW):
        return MapArchive(self.dir, registry=registry, now_fn=lambda: now)

    def frame(self, model, field, valid, **kwargs):
        reader = self.reader(**kwargs)
        frame = reader.frame(model, field, z(valid))
        if "why" not in frame:
            frame["cells"] = reader.grid(frame["gridVersion"])["cells"]
        return frame


class Catalogue(Base):
    def test_every_registered_forecast_source_with_only_its_own_fields(self):
        self.put(IFS, at(0), at(12), self.members(40))
        self.put(WN3, at(0), at(12), self.members(0.4), units="1", field="low_cloud_cover")
        sources = {s["id"]: s for s in self.reader().catalogue()["sources"]}
        self.assertEqual(list(sources), ["hr", "gefs", "ecmwf-ifs", "ecmwf-aifs", "wn"])
        self.assertEqual(sources["ecmwf-ifs"]["fields"], ["cloud"])
        self.assertEqual(sources["wn"]["fields"], ["low"])
        self.assertEqual((sources["gefs"]["fields"], sources["gefs"]["hasData"]), (["cloud"], False))

    def test_a_source_added_only_through_the_registry_appears_and_draws(self):
        entry = ensemble_source(
            id="nl-synth", backfill_id="synth", module="nl_synthetic_ingest", source_id="synthetic-ens",
            label="Synthetic ensemble", description="Synthetic", member_count=3, attribution="Synthetic",
            licence="Test only", cadence_seconds=3600, cadence_label="1 h")
        registry = SourceRegistry((*DEFAULT_REGISTRY, entry))
        self.put("synthetic-ens", at(0), at(12), self.members(55))
        catalogue = self.reader(registry).catalogue()
        synth = catalogue["sources"][-1]
        self.assertEqual((synth["id"], synth["label"], synth["fields"]), ("synth", "Synthetic ensemble", ["cloud"]))
        self.assertEqual(self.frame("synth", "cloud", at(12), registry=registry)["values"][0], 55)

    def test_window_opens_at_the_current_hour_and_reaches_the_last_step(self):
        self.put(IFS, at(0), at(12), self.members(40))
        self.put(IFS, at(0), at(48), self.members(40))
        catalogue = self.reader().catalogue()
        self.assertTrue(catalogue["available"])
        self.assertEqual(catalogue["anchor"], "2026-08-10T12:00:00Z")
        self.assertEqual(catalogue["start"], "2026-08-08T12:00:00Z")
        self.assertEqual(catalogue["end"], "2026-08-12T00:00:00Z")

    def test_no_archive_is_reported_and_creates_nothing(self):
        missing = self.dir.parent / "absent"
        reader = MapArchive(missing, now_fn=lambda: NOW)
        self.assertFalse(reader.catalogue()["available"])
        self.assertIn("why", reader.frame("wn", "cloud", z(at(12))))
        self.assertFalse(missing.exists())


class Frames(Base):
    def test_ensemble_mean_equals_a_direct_decode_at_every_cell(self):
        array = np.random.default_rng(1).uniform(0, 100.5, (3, 3, 5)).astype(np.float32)
        self.put(IFS, at(0), at(12), array)
        frame = self.frame("ecmwf-ifs", "cloud", at(12))
        with NLArchive(self.dir, read_only=True) as archive:
            stored = archive.get_latest_valid(IFS, "total_cloud_cover", z(at(12))).array
        np.testing.assert_allclose(frame["values"], stored.astype(float).mean(axis=0).ravel(), atol=1e-4)
        self.assertEqual([c["index"] for c in frame["cells"]], list(range(15)))
        self.assertEqual(frame["cells"][6]["corners"][0], [-53.625, 47.375])
        self.assertEqual(frame["members"], {"expected": 51, "min": 3, "max": 3})
        self.assertEqual(frame["statistic"], "mean of 3 of 51 members")
        self.assertEqual((frame["run"], frame["stepValid"], frame["units"]), (z(at(0)), z(at(12)), "%"))
        self.assertEqual(frame["licenceShort"], "Test only")
        self.assertEqual(frame["sites"], {"stjohns": 9, "whitbourne": 6})

    def test_values_above_100_percent_are_served_as_stored(self):
        self.put(IFS, at(0), at(12), self.members(100.5))
        self.assertEqual(self.frame("ecmwf-ifs", "cloud", at(12))["values"][0], 100.5)

    def test_missing_members_and_cells_are_never_zero(self):
        array = self.members(60)
        array[2] = np.nan
        array[:, 0, 0] = np.nan
        self.put(GEFS, at(0), at(12), array)
        frame = self.frame("gefs", "cloud", at(12))
        self.assertIsNone(frame["values"][0])
        self.assertEqual(frame["values"][1], 60)
        self.assertEqual(frame["missingCells"], 1)
        self.assertEqual(frame["statistic"], "mean of 2 of 31 members")

    def test_wholly_missing_slice_is_unavailable_and_older_run_is_used_if_flagged(self):
        self.put(IFS, at(0), at(12), self.members(np.nan))
        self.assertIn("why", self.frame("ecmwf-ifs", "cloud", at(12)))
        self.put(HRDPS, at(0), at(12), np.full((3, 5), 30.0))
        self.put(HRDPS, at(12), at(12), np.full((3, 5), np.nan), extra_meta={"is_all_nan": True})
        frame = self.frame("hr", "cloud", at(12))
        self.assertEqual((frame["run"], frame["values"][0], frame["statistic"]), (z(at(0)), 30, "deterministic"))

    def test_fraction_is_shown_as_percent_and_an_unknown_unit_is_refused(self):
        self.put(WN3, at(0), at(12), self.members(0.25), units="1")
        frame = self.frame("wn", "cloud", at(12))
        self.assertEqual((frame["values"][0], frame["sourceUnits"]), (25, "1"))
        self.put(WN3, at(0), at(13), self.members(2), units="okta")
        self.assertIn("unit", self.frame("wn", "cloud", at(13))["why"])

    def test_newest_run_covering_the_time_wins(self):
        for hour in (12, 13, 14):
            self.put(HRDPS, at(0), at(hour), np.full((3, 5), 10.0))
        for hour in (13, 14):
            self.put(HRDPS, at(6), at(hour), np.full((3, 5), 20.0))
        self.assertEqual(self.frame("hr", "cloud", at(12))["run"], z(at(0)))
        self.assertEqual(self.frame("hr", "cloud", at(13))["run"], z(at(6)))

    def test_coarse_steps_show_the_nearest_step_with_its_own_time(self):
        for hour, value in ((6, 10.0), (12, 20.0), (18, 30.0)):
            self.put(AIFS, at(0), at(hour), self.members(value))
        for asked, step in ((8, 6), (9, 6), (10, 12), (12, 12), (17, 18)):
            frame = self.frame("ecmwf-aifs", "cloud", at(asked))
            self.assertEqual((frame["stepValid"], frame["valid"]), (z(at(step)), z(at(asked))), asked)
        self.assertIn("Past the last", self.frame("ecmwf-aifs", "cloud", at(19))["why"])
        self.assertIn("Before the first", self.frame("ecmwf-aifs", "cloud", at(5))["why"])

    def test_a_missing_hourly_step_is_not_filled_from_a_neighbour(self):
        for hour in (11, 12, 14, 15):
            self.put(HRDPS, at(0), at(hour), np.full((3, 5), 10.0))
        self.assertIn("No HRDPS step", self.frame("hr", "cloud", at(13))["why"])

    def test_an_average_covers_its_window_only(self):
        descriptor = {"idx_descriptor": "TCDC:entire atmosphere:12-18 hour ave fcst:ENS=low-res ctl"}
        self.put(GEFS, at(0), at(18), self.members(50), extra_meta=descriptor)
        frame = self.frame("gefs", "cloud", at(13))
        self.assertEqual((frame["stepValid"], frame["windowStart"]), (z(at(18)), z(at(12))))
        self.assertIn("6-hour average", frame["statistic"])
        for outside in (12, 19):
            self.assertIn("why", self.frame("gefs", "cloud", at(outside)))

    def test_no_data_missing_field_and_bad_selection(self):
        self.put(AIFS, at(0), at(12), self.members(1))
        self.assertIn("no ECMWF IFS 51m data", self.frame("ecmwf-ifs", "cloud", at(12))["why"])
        self.put(IFS, at(0), at(12), self.members(1))
        self.assertIn("no Wind", self.frame("ecmwf-ifs", "wind", at(12))["why"])
        for model, field, valid in (("nope", "cloud", z(at(12))), ("hr", "nope", z(at(12))), ("hr", "cloud", "x")):
            self.assertIn("why", self.reader().frame(model, field, valid))

    def test_curvilinear_grid_with_shared_geometry_is_cropped_around_the_avalon(self):
        rows, cols = np.mgrid[0:100, 0:120]
        lat = 46.0 + rows * 0.05 + cols * 0.001
        lon = -58.0 + cols * 0.05
        entity = "synthetic:100x120"
        self.writer.put_json_record(
            # Written by another run, later than the slice: geometry is found by entity id alone.
            source=HRDPS, record_type="hrdps_grid_geometry", entity_id=entity, run_utc=z(at(0, day=28)),
            release_utc=z(at(0, day=28)), received_utc=z(at(0, day=28)), valid_utc=z(at(0, day=28)),
            revision="geometry-v1",
            payload={"lat_grid": lat.tolist(), "lon_grid": lon.tolist()},
            provider_attribution="Synthetic", licence="Test only")
        values = (rows * 1000 + cols).astype(np.float32)
        self.put(HRDPS, at(0), at(12), values / 1000, grid_meta={"crs": "EPSG:4326"},
                 extra_meta={"grid_geometry_entity_id": entity})
        frame = self.frame("hr", "cloud", at(12))
        self.assertLess(len(frame["cells"]), 6000)
        for cell, value in zip(frame["cells"], frame["values"]):
            row, col = divmod(cell["index"], 120)
            self.assertAlmostEqual(value, float(values[row, col] / 1000), places=4)
            self.assertAlmostEqual(cell["lat"], lat[row, col], places=4)
        site = divmod(frame["sites"]["stjohns"], 120)
        self.assertLess(abs(lat[site] - 47.56), 0.05)

    def test_weathernext_licence_and_disclaimer_follow_the_valid_time(self):
        self.put(WN3, at(0), at(10), self.members(0.5), units="1")
        self.put(WN3, at(0), at(20), self.members(0.5), units="1", expires=at(6))
        past = self.frame("wn", "cloud", at(10))
        future = self.frame("wn", "cloud", at(20))
        self.assertIn("CC BY 4.0", past["licence"])
        self.assertIn("Experimental", future["licence"])
        self.assertIn("not an official", future["disclaimer"])
        self.assertTrue(future["expired"])


class Failures(Base):
    def test_corrupt_or_missing_blob_reads_as_unavailable(self):
        saved = self.put(IFS, at(0), at(12), self.members(40))
        self.put(AIFS, at(0), at(12), self.members(40))
        reader = self.reader()
        self.assertEqual(reader.frame("ecmwf-ifs", "cloud", z(at(12)))["values"][0], 40)
        blob = next((self.dir / "blobs" / IFS).rglob("*.bin"))
        blob.write_bytes(b"not the stored bytes")
        for current in (reader, self.reader()):
            frame = current.frame("ecmwf-ifs", "cloud", z(at(12)))
            self.assertIn("integrity", frame["why"])
            self.assertNotIn("values", frame)
        self.assertNotIn("why", reader.frame("ecmwf-aifs", "cloud", z(at(12))))
        blob.unlink()
        self.assertIn("integrity", reader.frame("ecmwf-ifs", "cloud", z(at(12)))["why"])

    def test_tampered_catalog_row_is_refused(self):
        self.put(IFS, at(0), at(12), self.members(40))
        db = sqlite3.connect(self.dir / "catalogs" / f"{IFS}.sqlite")
        with db:
            db.execute("UPDATE grid_slices SET units='1'")
        db.close()
        self.assertIn("integrity", self.frame("ecmwf-ifs", "cloud", at(12))["why"])

    def test_unreadable_catalog_takes_down_only_its_own_source(self):
        self.put(IFS, at(0), at(12), self.members(40))
        self.put(AIFS, at(0), at(12), self.members(40))
        self.writer.close()
        (self.dir / "catalogs" / f"{IFS}.sqlite").write_bytes(b"garbage" * 1000)
        sources = {s["id"]: s for s in self.reader().catalogue()["sources"]}
        self.assertEqual(sources["ecmwf-ifs"]["status"], "unreadable")
        self.assertIn("why", self.frame("ecmwf-ifs", "cloud", at(12)))
        self.assertNotIn("why", self.frame("ecmwf-aifs", "cloud", at(12)))

    def test_readable_while_a_refresh_writes(self):
        self.put(IFS, at(0), at(12), self.members(40))
        path = self.dir / "catalogs" / f"{IFS}.sqlite"
        # Hold a reader so the next commit stays in the WAL, as during a real refresh.
        holder = sqlite3.connect(path)
        self.addCleanup(holder.close)
        holder.execute("BEGIN")
        holder.execute("SELECT count(*) FROM grid_slices").fetchone()
        self.put(IFS, at(6), at(12), self.members(70))
        self.assertGreater(Path(f"{path}-wal").stat().st_size, 0)
        writer = sqlite3.connect(path, isolation_level=None)
        self.addCleanup(writer.close)
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE grid_slices SET units='half-written'")
        frame = self.frame("ecmwf-ifs", "cloud", at(12))
        self.assertEqual((frame["values"][0], frame["run"]), (70, z(at(6))))
        writer.execute("ROLLBACK")

    def test_a_new_run_changes_the_revision_and_extends_the_window(self):
        self.put(IFS, at(0), at(12), self.members(40))
        reader = self.reader()
        before = reader.revision(), reader.catalogue()["end"]
        self.assertEqual(before[0], reader.revision())
        self.put(IFS, at(12), at(36), self.members(80))
        self.assertNotEqual(reader.revision(), before[0])
        self.assertGreater(reader.catalogue()["end"], before[1])
        self.assertEqual(reader.frame("ecmwf-ifs", "cloud", z(at(36)))["values"][0], 80)


class Profiles(Base):
    def test_profile_follows_the_requested_hours(self):
        self.put(IFS, at(0), at(12), self.members(40))
        self.put(IFS, at(0), at(15), self.members(np.nan))
        self.put(IFS, at(0), at(18), self.members(60))
        reader = self.reader()
        profile = reader.profile("ecmwf-ifs", "cloud", z(at(12)), z(at(19)))
        self.assertEqual([f["valid"] for f in profile["frames"]], [z(at(h)) for h in range(12, 20)])
        self.assertEqual(profile["frames"][0]["values"], [40, 40])
        self.assertEqual(profile["frames"][3]["values"], [None, None])
        self.assertEqual(profile["frames"][7]["status"], "missing_frame")
        frame = reader.frame("ecmwf-ifs", "cloud", z(at(12)))
        point = reader.profile("ecmwf-ifs", "cloud", z(at(12)), z(at(13)),
                               grid_version=frame["gridVersion"], cell_id=3)
        self.assertEqual(point["cellId"], 3)
        self.assertEqual((point["frames"][0]["status"], point["frames"][0]["value"]), ("available", 40))
        with self.assertRaises(ValueError):
            reader.profile("ecmwf-ifs", "cloud", z(at(0)), z(at(0, day=10) + timedelta(days=60)))


class Routes(Base):
    def client(self):
        app = create_app()
        app.state.map_archive = self.reader()
        return TestClient(app)

    def test_map_routes(self):
        self.put(IFS, at(0), at(12), self.members(40))
        client = self.client()
        self.assertTrue(client.get("/avalon/map/catalogue").json()["available"])
        self.assertTrue(client.get("/avalon/map/revision").json()["revision"])
        frame = client.get("/avalon/map/frame", params=dict(model="ecmwf-ifs", field="cloud", valid=z(at(12)))).json()
        grid = client.get("/avalon/map/grid", params=dict(version=frame["gridVersion"])).json()
        self.assertEqual(len(grid["cells"]), len(frame["values"]))
        self.assertEqual(client.get("/avalon/map/grid?version=nope").status_code, 404)
        window = dict(model="ecmwf-ifs", field="cloud", start=z(at(12)), end=z(at(13)))
        self.assertEqual(len(client.get("/avalon/map/profile", params=window).json()["frames"]), 2)
        body = dict(window, gridVersion=frame["gridVersion"], cellId=2)
        self.assertEqual(client.post("/avalon/map/profile", json=body).json()["cellId"], 2)
        self.assertEqual(client.post("/avalon/map/profile", json={"model": "ecmwf-ifs"}).status_code, 400)
        self.assertEqual(client.get("/map_archive.js").status_code, 200)
        self.assertEqual(client.get("/avalon/map/catalogue", headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
