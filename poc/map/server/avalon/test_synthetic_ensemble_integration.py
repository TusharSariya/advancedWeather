"""Epic #940 integration test: one ingestor module and one registry entry (#945).

Copy this file to test a new ensemble, then swap ``SyntheticUpstream`` for the
new module with its network reader faked. All data here is synthetic.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np

from avalon.backfill_nl_year import run_backfill
from avalon.backtest_year import run_backtest
from avalon.nl_archive import NLArchive
from avalon.nl_ecmwf_ingest import build_v4_scenarios_from_ecmwf_archive
from avalon.source_registry import SourceRegistry, ensemble_source
from avalon.sync_manager import SyncManager

_NETWORK_EVENTS = frozenset({"socket.connect", "socket.getaddrinfo", "urllib.Request"})


def _no_network(event: str, args: object) -> None:
    if event in _NETWORK_EVENTS:
        raise AssertionError(f"Offline test attempted forbidden network event: {event}")


sys.addaudithook(_no_network)

MODULE = "nl_synthetic_ingest"
SOURCE = "synthetic-ens"
MEMBERS = 51  # The reused total-cloud scenario builder is for 51 members.
BACKFILL_NOW = "2026-08-09T12:00:00Z"
REFRESH_NOW = "2026-08-10T12:00:00Z"
NIGHT = "2026-08-10"  # Scored 01:00 to 05:00 UTC on August 11.
VALID = "2026-08-11T02:00:00Z"


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def _z(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class SyntheticUpstream:
    """Stands in for the ingestor module: one 00 UTC run a day, steps 25 to 27 h."""

    def __init__(self, *, has_data: bool = True) -> None:
        self.has_data = has_data

    def sync_once(self, archive, *, start_utc, end_utc, now_utc, resume=True, max_workers=1):
        start, end = _utc(start_utc), _utc(end_utc)
        run = start.replace(hour=0, minute=0, second=0)
        written = 0
        while run <= end:
            if self.has_data and run >= start:
                for lead in (25, 26, 27):
                    archive.put_grid_slice(
                        source=SOURCE,
                        field="total_cloud_cover",
                        array=np.full((MEMBERS, 2, 2), 40.0, dtype=np.float32),
                        run_utc=_z(run),
                        release_utc=now_utc,
                        received_utc=now_utc,
                        valid_utc=_z(run + timedelta(hours=lead)),
                        revision="r1",
                        units="%",
                        grid_meta={"lat_axis": [46.5, 51.5], "lon_axis": [-59.5, -52.7]},
                        member_ids=list(range(MEMBERS)),
                        provider_attribution="Synthetic fixture",
                        licence="Test only",
                    )
                    written += 1
            run += timedelta(days=1)
        return {"status": "ok", "slices_written": written}

    def installed(self):
        module = types.ModuleType(f"avalon.{MODULE}")
        module.sync_once = self.sync_once
        module.build_scenarios = build_v4_scenarios_from_ecmwf_archive
        return patch.dict(sys.modules, {module.__name__: module})


# The one registry entry.
REGISTRY = SourceRegistry((
    ensemble_source(
        id="nl-synthetic",
        backfill_id="synthetic",
        module=MODULE,
        source_id=SOURCE,
        label="Synthetic",
        description="Synthetic 51-member test ensemble",
        member_count=MEMBERS,
        attribution="Synthetic fixture",
        licence="Test only",
        cadence_seconds=6 * 3600,
        cadence_label="6 h",
        backtest_scenarios="build_scenarios",
    ),
))


class TestSyntheticEnsembleEverywhere(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.archive_dir = Path(tmp.name) / "nl-archive"

    def _surfaces(self, upstream: SyntheticUpstream) -> dict:
        with upstream.installed():
            backfill = run_backfill(archive_dir=self.archive_dir, now_utc=BACKFILL_NOW, days=2, registry=REGISTRY)
            manager = SyncManager(
                self.archive_dir, auto_sync=True, offline_mode=False, registry=REGISTRY,
                now_fn=lambda: _utc(REFRESH_NOW),
            )
            manager.trigger_refresh(background=False)
            found = manager.inspect_island_point({"anchor_id": "st-johns", "valid_utc": VALID})
            backtest = run_backtest(
                archive_dir=self.archive_dir, start_date=NIGHT, end_date=NIGHT,
                pairs=["st-johns-vs-whitbourne"], lead_days=(1,), include_nights=True, registry=REGISTRY,
            )
        (status,) = manager.status()["sources"]
        (panel,) = found["forecast_readings"]
        return {
            "backfill": backfill["sources"]["synthetic"],
            "status": status,
            "lookup": found["readings"]["synthetic"],
            "panel": panel,
            "gaps": found["coverage_gaps"],
            "backtest": backtest["nights"][0]["pairs"]["st-johns-vs-whitbourne"]["synthetic_51_v4"],
            "model": backtest["models"]["synthetic_51_v4"],
        }

    def test_backfill_refresh_lookup_panel_and_backtest(self) -> None:
        seen = self._surfaces(SyntheticUpstream())
        self.assertEqual((seen["backfill"]["status"], seen["backfill"]["records_written"]), ("ok", 6))
        self.assertEqual(seen["status"]["state"], "up_to_date")
        self.assertEqual(seen["status"]["records_added"], 3)  # Refresh added the newer run.
        self.assertEqual(seen["status"]["latest_run_utc"], "2026-08-10T00:00:00Z")
        self.assertEqual(seen["lookup"]["status"], "available")
        self.assertEqual(seen["lookup"]["summary"]["median"], 40.0)
        self.assertEqual(
            (seen["panel"]["id"], seen["panel"]["label"], seen["panel"]["status"]),
            ("nl-synthetic", "Synthetic", "available"),
        )
        self.assertEqual(seen["panel"]["reading"]["provider_attribution"], "Synthetic fixture")
        self.assertEqual(seen["panel"]["reading"]["licence"], "Test only")
        self.assertEqual((seen["backtest"]["status"], seen["backtest"]["run_utc"]), ("ok", "2026-08-10T00:00:00Z"))
        self.assertEqual(seen["model"]["member_count"], MEMBERS)

    def test_without_data_every_surface_says_unavailable_never_zero_cloud(self) -> None:
        seen = self._surfaces(SyntheticUpstream(has_data=False))
        self.assertEqual(seen["backfill"]["records_written"], 0)
        self.assertIsNone(seen["status"]["latest_run_utc"])
        self.assertIsNone(seen["status"]["valid_span"]["min_valid_utc"])
        for surface in (seen["lookup"], seen["panel"]):
            self.assertEqual((surface["status"], surface["reason"]), ("unavailable", "no_archived_slice"))
            self.assertNotIn("summary", surface)
            self.assertNotIn("value", surface)
        self.assertNotIn("summary", seen["panel"]["reading"])
        self.assertIn("synthetic_missing", seen["gaps"])
        self.assertEqual(seen["backtest"]["status"], "forecast_unavailable")
        self.assertEqual(seen["backtest"]["reason"], f"{SOURCE}_archive_unavailable")
        self.assertEqual(seen["backtest"]["sites"], {})

    def test_removed_data_is_unavailable(self) -> None:
        with SyntheticUpstream().installed():
            run_backfill(archive_dir=self.archive_dir, now_utc=REFRESH_NOW, days=2, registry=REGISTRY)
        self.archive_dir = self.archive_dir.with_name("emptied")
        with NLArchive(self.archive_dir):
            pass
        manager = SyncManager(self.archive_dir, registry=REGISTRY, now_fn=lambda: _utc(REFRESH_NOW))
        found = manager.inspect_island_point({"anchor_id": "st-johns", "valid_utc": VALID})
        self.assertEqual(found["forecast_readings"][0]["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
