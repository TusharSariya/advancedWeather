"""Offline tests for the opt-in research reconstruction in ``backtest_year`` (#947).

Every record here is synthetic. Runs carry a receipt time months after the nights
they cover, like a backfill, so the strict mode can score none of them.
"""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

from avalon.backtest_year import (
    MODEL_GEFS,
    MODEL_HRDPS,
    NO_DELAY_REASON,
    RECONSTRUCTION_LABEL,
    BacktestError,
    format_backtest_markdown,
    format_reconstruction_markdown,
    main,
    run_backtest_with_archive,
    run_reconstruction_with_archive,
)
from avalon.nl_archive import NLArchive, NL_ISLAND_BBOX
from avalon.nl_context_ingest import NL_ANCHORS
from avalon.source_registry import (
    DEFAULT_REGISTRY,
    AvailabilityDelay,
    RegistryError,
    SourceRegistry,
)
from avalon.v4_replay import local_guard

PAIR = "st-johns-vs-whitbourne"
_SITES = [NL_ANCHORS["st-johns"], NL_ANCHORS["whitbourne"]]
_LATS = sorted({s.latitude_deg for s in _SITES} | {46.5, 51.5})
_LONS = sorted({s.longitude_deg for s in _SITES} | {-59.5, -52.0})
GRID = {"crs": "EPSG:4326", "bbox": dict(NL_ISLAND_BBOX), "lat_axis": _LATS, "lon_axis": _LONS}
START = date(2026, 8, 1)
RECEIVED = "2026-12-20T00:00:00Z"
HRDPS = "eccc-hrdps"
GEFS = "noaa-gefs-v12"


def _z(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _at(day: date, hour: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)


def _grid(value: float, members: int | None = None, dtype=np.float32) -> np.ndarray:
    shape = (len(_LATS), len(_LONS))
    return np.full(shape if members is None else (members, *shape), value, dtype=dtype)


def _put(arc: NLArchive, source: str, field: str, array: np.ndarray, run: datetime, valid: datetime,
         *, units: str, role: str = "latest_valid", received: str = RECEIVED, release: str | None = None,
         revision: str = "r1", **extra) -> None:
    arc.put_grid_slice(
        source=source, field=field, array=array, run_utc=_z(run), release_utc=release or received,
        received_utc=received, valid_utc=_z(valid), expires_utc=None, revision=revision,
        snapshot_role=role, evidence_kind="simulation", tier="historical_archive", grid_id="synth",
        units=units, provider_attribution="synthetic fixture", licence="test-fixture", grid_meta=GRID,
        extra_meta={"release_utc_source": "received_utc_fallback"} if release is None else {},
        **extra,
    )


def _put_forecast(arc: NLArchive, run: datetime, cloud: float, hours, *, source: str = HRDPS, **kwargs) -> None:
    members = 31 if source == GEFS else None
    for valid in hours:
        _put(arc, source, "total_cloud_cover", _grid(cloud, members), run, valid, units="%",
             member_ids=None if members is None else list(range(members)), **kwargs)


def _put_truth(arc: NLArchive, hour: datetime, code: int, *, dqf: int = 0, offset_s: int = 20) -> None:
    valid = hour + timedelta(seconds=offset_s)
    for field, value in (("acm", code), ("acm_dqf", dqf)):
        _put(arc, "goes19-abi", field, _grid(value, dtype=np.uint8), valid, valid, units="code",
             dtype="uint8", nodata=255)


def _hours(night: date) -> list[datetime]:
    following = night + timedelta(days=1)
    return [_at(following, 0), _at(following, 6)]


class TestReconstruction(unittest.TestCase):
    def setUp(self) -> None:
        self._active = True
        self._blocked: list[str] = []

        def _no_net(event: str, _args: tuple[object, ...]) -> None:
            if self._active and event in ("socket.getaddrinfo", "socket.connect", "socket.sendto"):
                self._blocked.append(event)
                raise RuntimeError("Zero-network guard")

        sys.addaudithook(_no_net)
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "nl-archive"

    def tearDown(self) -> None:
        self._active = False
        self.assertEqual(self._blocked, [])
        self.tmp.cleanup()

    def _run(self, end: date = START, **kwargs):
        with local_guard(), NLArchive(self.dir, read_only=True) as arc:
            return run_reconstruction_with_archive(
                arc, start_date=kwargs.pop("start", START), end_date=end, pairs=(PAIR,),
                lead_days=kwargs.pop("leads", (1,)), **kwargs,
            )

    def _digest(self) -> dict[str, str]:
        return {
            str(p.relative_to(self.dir)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(self.dir.rglob("*")) if p.is_file()
        }

    def _one_night(self, *, truth_code: int = 0) -> None:
        with NLArchive(self.dir) as arc:
            _put_forecast(arc, _at(START, 12), 0.0, _hours(START))
            for hour in _hours(START):
                _put_truth(arc, hour, truth_code)

    def _day(self, result, model: str = MODEL_HRDPS, lead: int = 1):
        return result["models"][model]["by_lead"][f"day_{lead}"]

    def test_backfilled_run_scores_only_in_reconstruction_and_archive_is_unchanged(self) -> None:
        self._one_night()
        before = self._digest()
        with NLArchive(self.dir, read_only=True) as arc:
            strict = run_backtest_with_archive(arc, start_date=START, end_date=START, pairs=(PAIR,), lead_days=(1,))
        self.assertEqual(strict["models"][MODEL_HRDPS]["sample_counts"]["day1_forecast_available"], 0)
        result = self._run()
        entry = self._day(result)
        self.assertEqual((entry["nights_scored"], entry["n_samples_with_truth"]), (1, 4))
        self.assertEqual(entry["brier_model_all_samples"], 0.0)
        self.assertEqual(self._digest(), before)
        self.assertEqual(result["result_kind"], RECONSTRUCTION_LABEL)
        self.assertEqual(result["models"][MODEL_HRDPS]["result_kind"], RECONSTRUCTION_LABEL)
        self.assertNotIn("result_kind", strict)

    def test_run_initialised_before_cutoff_but_available_after_it_is_excluded(self) -> None:
        with NLArchive(self.dir) as arc:
            _put_forecast(arc, _at(START, 12), 0.0, _hours(START))
            for hour in _hours(START):
                _put_truth(arc, hour, 0)
        # 12 UTC + 5 h is inside the 18 UTC cutoff; + 7 h is not.
        result = self._run()
        self.assertEqual(self._day(result)["nights_scored"], 1)
        later = result["later_delay_sensitivity"][MODEL_HRDPS]["by_lead"]["day_1"]
        self.assertEqual((later["nights_scored"], later["nights_with_a_different_run"]), (0, 1))
        slow = replace(DEFAULT_REGISTRY.get("nl-hrdps").backtest.availability, delay_hours=7, later_delay_hours=8)
        definition = DEFAULT_REGISTRY.get("nl-hrdps")
        registry = SourceRegistry((replace(definition, backtest=replace(definition.backtest, availability=slow)),))
        entry = self._day(self._run(registry=registry))
        self.assertEqual(entry["nights_scored"], 0)
        self.assertEqual(entry["missing_night_reasons"], {"run_not_available_by_cutoff": 1})

    def test_source_without_a_documented_delay_is_refused(self) -> None:
        self._one_night()
        definition = DEFAULT_REGISTRY.get("nl-hrdps")
        registry = SourceRegistry((replace(definition, backtest=replace(definition.backtest, availability=None)),))
        result = self._run(registry=registry)
        self.assertEqual(result["models"], {})
        self.assertEqual(
            [(s["source_id"], s["reason"]) for s in result["skipped_sources"]], [("nl-hrdps", NO_DELAY_REASON)]
        )
        with self.assertRaises(RegistryError):
            AvailabilityDelay(5, 5, "basis", ("https://example.invalid/",), "2026-12-24")
        with self.assertRaises(RegistryError):
            AvailabilityDelay(5, 7, "basis", (), "2026-12-24")

    def test_every_default_model_has_a_delay(self) -> None:
        for definition in DEFAULT_REGISTRY.backtest_sources():
            self.assertIsNotNone(definition.backtest.availability, definition.id)

    def test_missing_step_is_not_reported_as_a_missing_archive(self) -> None:
        # GEFS as backfilled: 18 UTC runs, leads 0, 6 and 12 only.
        with NLArchive(self.dir) as arc:
            for day in (START - timedelta(days=1), START):
                run = _at(day, 18)
                _put_forecast(arc, run, 0.0, [run + timedelta(hours=h) for h in (0, 6, 12)], source=GEFS)
            for hour in _hours(START):
                _put_truth(arc, hour, 0)
        entry = self._day(self._run(), MODEL_GEFS)
        self.assertEqual(entry["missing_night_reasons"], {"missing_step": 1})
        self.assertEqual(self._day(self._run(), MODEL_HRDPS)["missing_night_reasons"], {"source_not_archived": 1})

    def test_newer_late_or_incomplete_runs_and_snapshot_roles_do_not_hide_the_right_run(self) -> None:
        with NLArchive(self.dir) as arc:
            # Older pinned run says overcast; newer unpinned eligible run says clear.
            _put_forecast(arc, _at(START - timedelta(days=1), 18), 100.0, _hours(START), role="both")
            _put_forecast(arc, _at(START, 6), 0.0, _hours(START))
            _put_forecast(arc, _at(START, 12), 100.0, _hours(START)[:1])  # one hour only
            _put_forecast(arc, _at(START, 18), 100.0, _hours(START), role="both")  # too late
            for hour in _hours(START):
                _put_truth(arc, hour, 0)
        entry = self._day(self._run())
        self.assertEqual(entry["brier_model_all_samples"], 0.0)
        self.assertEqual(entry["mean_run_age_hours_at_cutoff"], 12.0)

    def test_recorded_provider_release_later_than_the_delay_is_respected(self) -> None:
        with NLArchive(self.dir) as arc:
            _put_forecast(arc, _at(START, 12), 0.0, _hours(START), release=_z(_at(START, 20)))
            for hour in _hours(START):
                _put_truth(arc, hour, 0)
        entry = self._day(self._run())
        self.assertEqual(entry["missing_night_reasons"], {"run_not_available_by_cutoff": 1})
        self.assertEqual(entry["rows_delayed_by_provider_release"], 2)

    def test_large_hrdps_grids_read_their_geometry_record(self) -> None:
        with NLArchive(self.dir) as arc:
            run = _at(START, 12)
            arc.put_json_record(
                source=HRDPS, record_type="hrdps_grid_geometry", entity_id="geom-1",
                payload={"lat_axis": _LATS, "lon_axis": _LONS}, run_utc=_z(run), release_utc=RECEIVED,
                received_utc=RECEIVED, valid_utc=_z(run), revision="r1", snapshot_role="latest_valid",
                evidence_kind="simulation", tier="historical_archive", expires_utc=None,
                provider_attribution="synthetic fixture", licence="test-fixture", units="degrees",
            )
            for hour in _hours(START):
                arc.put_grid_slice(
                    source=HRDPS, field="total_cloud_cover", array=_grid(0.0), run_utc=_z(run),
                    release_utc=RECEIVED, received_utc=RECEIVED, valid_utc=_z(hour), expires_utc=None,
                    revision="r1", snapshot_role="latest_valid", evidence_kind="simulation",
                    tier="historical_archive", grid_id="synth-large", units="%",
                    provider_attribution="synthetic fixture", licence="test-fixture",
                    grid_meta={"crs": "EPSG:4326", "bbox": dict(NL_ISLAND_BBOX)},
                    extra_meta={"grid_geometry_entity_id": "geom-1",
                                "release_utc_source": "unknown_conservative_received"},
                )
                _put_truth(arc, hour, 0)
        self.assertEqual(self._day(self._run())["brier_model_all_samples"], 0.0)

    def test_truth_gaps_stay_missing(self) -> None:
        with NLArchive(self.dir) as arc:
            _put_forecast(arc, _at(START, 12), 0.0, _hours(START))
            _put_truth(arc, _hours(START)[0], 0, dqf=1)
            _put_truth(arc, _hours(START)[1], 0, offset_s=30 * 60)  # outside the hour's tolerance
        entry = self._day(self._run())
        self.assertEqual(entry["missing_night_reasons"], {"truth_unavailable": 1})
        self.assertEqual(entry["truth_missing_site_hours"], 4)
        self.assertIsNone(entry["against_baselines"]["brier_model"])

    def test_baselines_use_only_earlier_nights_and_intervals_are_reproducible(self) -> None:
        first = START - timedelta(days=40)
        with NLArchive(self.dir) as arc:
            # Observed: clear on even days, cloudy on odd days, up to the last scored night.
            for i in range(61):
                night = first + timedelta(days=i)
                for hour in _hours(night):
                    _put_truth(arc, hour, 0 if i % 2 == 0 else 3)
            for i in range(40, 61):
                night = first + timedelta(days=i)
                _put_forecast(arc, _at(night, 12), 0.0 if i % 2 == 0 else 100.0, _hours(night))
        end = START + timedelta(days=20)
        result = self._run(end)
        block = self._day(result)["against_baselines"]
        self.assertEqual((block["n_nights"], block["n_samples"]), (21, 84))
        self.assertEqual(block["brier_model"], 0.0)
        self.assertEqual(block["brier_persistence"], 1.0)  # yesterday is always the opposite
        self.assertAlmostEqual(block["brier_climatology"], 0.25, places=2)
        self.assertEqual(block["skill_vs_climatology"], 1.0)
        self.assertEqual(block["brier_model_ci95"], [0.0, 0.0])
        self.assertEqual(block["brier_model_minus_persistence_ci95"], [-1.0, -1.0])
        self.assertEqual(result, self._run(end))
        self.assertIn("[0.000 to 0.000]", format_reconstruction_markdown(result))
        self.assertEqual(result["shared_nights"]["day_1"]["n_nights"], 21)
        self.assertEqual(result["shared_nights"]["day_1"]["compared_models"], [MODEL_HRDPS])
        self.assertIn(MODEL_GEFS, result["shared_nights"]["day_1"]["excluded_models_with_no_scored_night"])

    def test_outputs_are_labelled_and_modes_cannot_be_mixed(self) -> None:
        self._one_night()
        result = self._run()
        text = format_reconstruction_markdown(result)
        self.assertTrue(text.startswith("# Research reconstruction"))
        for heading in (line for line in text.splitlines() if line.startswith("## ")):
            self.assertIn("research reconstruction", heading)
        with self.assertRaises(BacktestError):
            format_backtest_markdown(result)
        with NLArchive(self.dir, read_only=True) as arc:
            strict = run_backtest_with_archive(arc, start_date=START, end_date=START, pairs=(PAIR,), lead_days=(1,))
        with self.assertRaises(BacktestError):
            format_reconstruction_markdown(strict)

        base = ["--archive-dir", str(self.dir), "--start-date", START.isoformat(),
                "--end-date", START.isoformat(), "--pairs", PAIR, "--reconstruction"]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(main([*base, "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())["result_kind"], RECONSTRUCTION_LABEL)
        self.assertIn("research reconstruction", err.getvalue())
        self.assertNotIn(str(self.dir), out.getvalue())
        for extra in (["--sensitivity"], ["--include-nights"], ["--night-end-hour-utc", "6"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main([*base, *extra])


if __name__ == "__main__":
    unittest.main()
