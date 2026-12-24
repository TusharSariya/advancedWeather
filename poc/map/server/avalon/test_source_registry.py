"""Offline tests for avalon.source_registry (#941). All data here is synthetic."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np

from avalon import nl_context_ingest, nl_gefs_ingest, nl_hrdps_ingest, nl_truth_ingest, nl_wn3_ingest, source_registry
from avalon.backfill_nl_year import build_backfill_plan, run_backfill
from avalon.nl_archive import NLArchive
from avalon.source_registry import (
    DEFAULT_REGISTRY,
    BacktestSpec,
    PointReading,
    RegistryError,
    SourceDefinition,
    SourceRegistry,
    ensemble_source,
)
from avalon.sync_manager import SyncManager, SyncValidationError

_NETWORK_EVENTS = frozenset({"socket.connect", "socket.getaddrinfo", "urllib.Request"})


def _no_network(event: str, args: object) -> None:
    if event in _NETWORK_EVENTS:
        raise AssertionError(f"Offline test attempted forbidden network event: {event}")


sys.addaudithook(_no_network)

NOW = "2026-12-24T01:00:00Z"
NOW_DT = datetime(2026, 12, 24, 1, tzinfo=timezone.utc)
MODULE = "nl_synthetic_ingest"
ARCHIVE_ID = "synthetic-ens"


def _synthetic(**overrides: object) -> SourceDefinition:
    """The one registry entry a new ensemble needs."""
    fields: dict = dict(
        id="nl-synthetic",
        backfill_id="synthetic",
        module=MODULE,
        source_id=ARCHIVE_ID,
        label="Synthetic",
        description="Synthetic 3-member test ensemble",
        member_count=3,
        attribution="Synthetic fixture",
        licence="Test only",
        cadence_seconds=3600,
        cadence_label="1 h",
    )
    fields.update(overrides)
    return ensemble_source(**fields)


def _fake_module(calls: list[dict], source_id: str = ARCHIVE_ID, name: str = MODULE):
    """The one ingestor module a new ensemble needs, shaped like the GEFS one."""

    def sync_once(archive, *, start_utc, end_utc, now_utc, resume=True, max_workers=1):
        calls.append({"start_utc": start_utc, "end_utc": end_utc})
        archive.put_grid_slice(
            source=source_id,
            field="total_cloud_cover",
            array=np.stack([np.full((2, 2), v, dtype=np.float32) for v in (10.0, 20.0, np.nan)]),
            run_utc=end_utc,
            release_utc=end_utc,
            received_utc=now_utc,
            valid_utc=end_utc,
            revision="r1",
            units="%",
            grid_meta={"lat_axis": [47.0, 48.0], "lon_axis": [-53.5, -52.5]},
            member_ids=[0, 1, 2],
            provider_attribution="Synthetic fixture",
            licence="Test only",
        )
        return {"status": "ok", "slices_written": 1}

    module = types.ModuleType(f"{source_registry.__package__}.{name}")
    module.sync_once = sync_once
    return patch.dict(sys.modules, {module.__name__: module})


def _manager(archive_dir: Path, registry: SourceRegistry, **kwargs: object) -> SyncManager:
    return SyncManager(
        archive_dir, auto_sync=True, offline_mode=False, registry=registry, now_fn=lambda: NOW_DT, **kwargs
    )


def _inspect(manager: SyncManager) -> dict:
    return manager.inspect_island_point({"anchor_id": "st-johns", "valid_utc": NOW})


class TestDefaultRegistry(unittest.TestCase):
    def test_existing_ids_aliases_and_order(self) -> None:
        self.assertEqual(
            DEFAULT_REGISTRY.ids,
            ("noaa-ovation", "nl-context", "nl-truth", "nl-hrdps", "nl-gefs", "nl-ecmwf-ifs", "nl-ecmwf-aifs", "nl-wn3"),
        )
        self.assertEqual(
            DEFAULT_REGISTRY.backfill_ids,
            ("context", "truth", "hrdps", "gefs", "ecmwf-ifs", "ecmwf-aifs", "wn3"),
        )
        self.assertEqual(DEFAULT_REGISTRY.resolve("eccc-stations"), "nl-truth")
        self.assertEqual(DEFAULT_REGISTRY.resolve("noaa-gefs"), "nl-gefs")
        # Backfill group names are not sync names, as before.
        self.assertIsNone(DEFAULT_REGISTRY.resolve("truth"))
        self.assertEqual(DEFAULT_REGISTRY.by_backfill_id("truth").id, "nl-truth")
        self.assertEqual([d.id for d in DEFAULT_REGISTRY if d.billable], ["nl-wn3"])

    def test_repeated_literals_match_provider_modules(self) -> None:
        ctx, truth = nl_context_ingest, nl_truth_ingest
        archive = {d.id: d.archive_sources for d in DEFAULT_REGISTRY}
        self.assertEqual(archive["noaa-ovation"], (ctx.OVATION_SOURCE,))
        self.assertEqual(
            archive["nl-context"],
            (ctx.HORIZONS_SOURCE, ctx.MRDEM_SOURCE, ctx.STJ_SOURCE, ctx.VIIRS_SOURCE, ctx.MODIS_SNOW_SOURCE),
        )
        self.assertEqual(archive["nl-truth"], (truth.GOES19_SOURCE_ID, truth.ECCC_SOURCE_ID, truth.GHCNH_SOURCE_ID))
        self.assertEqual(archive["nl-hrdps"], (nl_hrdps_ingest.HRDPS_SOURCE_ID,))
        self.assertEqual(archive["nl-gefs"], (nl_gefs_ingest.GEFS_SOURCE_ID,))
        self.assertEqual(archive["nl-wn3"], (nl_wn3_ingest.SOURCE_ID,))

        hrdps = DEFAULT_REGISTRY.get("nl-hrdps")
        self.assertEqual(hrdps.earliest_utc, nl_hrdps_ingest.HRDPS_DYNAMICAL_START_UTC)
        self.assertEqual(hrdps.earliest_gap, nl_hrdps_ingest.HRDPS_GAP_REASON_PRE_DYNAMICAL)
        gefs = DEFAULT_REGISTRY.get("nl-gefs")
        self.assertEqual(gefs.member_count, nl_gefs_ingest.GEFS_MEMBER_COUNT)
        self.assertEqual(gefs.attribution, nl_gefs_ingest.GEFS_PROVIDER_ATTRIBUTION)
        self.assertEqual(gefs.licence, nl_gefs_ingest.GEFS_LICENCE)
        self.assertEqual(DEFAULT_REGISTRY.get("nl-wn3").attribution, nl_wn3_ingest.PROVIDER_ATTRIBUTION)
        self.assertEqual(source_registry._WN3_DISCLAIMER, nl_wn3_ingest.EXPERIMENTAL_DISCLAIMER)
        self.assertEqual(Decimal(nl_wn3_ingest.DEFAULT_MAX_COST_USD), Decimal("10.00"))

    def test_importing_consumers_needs_no_optional_package(self) -> None:
        script = (
            "import sys\n"
            "class Block:\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name.split('.')[0] in {'eccodes','httpx','numcodecs','blosc2','google_crc32c','netCDF4','h5py','zarr','xarray'}:\n"
            "            raise ImportError(name)\n"
            "sys.meta_path.insert(0, Block())\n"
            "import avalon.source_registry\n"
            "assert not [m for m in sys.modules if m.startswith('avalon.nl_') and m != 'avalon.nl_archive']\n"
            "import avalon.sync_manager, avalon.backfill_nl_year\n"
        )
        server = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "-B", "-c", script],
            env={"PYTHONPATH": f"{server}:{':'.join(p for p in sys.path if p)}"},
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


class TestRegistryValidation(unittest.TestCase):
    def test_duplicates_are_rejected(self) -> None:
        base = _synthetic()
        other = dict(id="nl-other", backfill_id="other", source_id="other-ens")
        cases = {
            "id": _synthetic(**{**other, "id": "nl-synthetic"}),
            "alias": _synthetic(**other, aliases=(ARCHIVE_ID,)),
            "alias of an id": _synthetic(**other, aliases=("nl-synthetic",)),
            "backfill id": _synthetic(**{**other, "backfill_id": "synthetic"}),
            "archive source": _synthetic(**{**other, "source_id": ARCHIVE_ID}, aliases=()),
        }
        for label, clash in cases.items():
            with self.subTest(label), self.assertRaises(RegistryError):
                SourceRegistry((base, clash))
        with self.assertRaises(RegistryError):
            SourceRegistry((_synthetic(aliases=("a", "a")),))
        with self.assertRaises(RegistryError):
            SourceRegistry((_synthetic(backfill_id="all"),))
        with self.assertRaises(RegistryError):  # reading key already used by GEFS
            SourceRegistry((*DEFAULT_REGISTRY, replace(
                _synthetic(), point_readings=(PointReading("gefs", "x_missing", ARCHIVE_ID),)
            )))

    def test_inconsistent_definitions_are_rejected(self) -> None:
        base = _synthetic()
        for changes in (
            {"member_count": None},
            {"member_count": 1},
            {"kind": "deterministic"},
            {"kind": "custom"},
            {"kind": "grid"},
            {"primary_field": None},
            {"backfill": None},
            {"backfill_id": None},
            {"cadence_seconds": -1},
            {"billable": "yes"},
            {"attribution": ""},
            {"licence": " "},
            {"archive_sources": ()},
            {"earliest_utc": "yesterday"},
            {"earliest_gap": "gap_without_date"},
        ):
            with self.subTest(changes), self.assertRaises(RegistryError):
                replace(base, **changes)

    def test_definitions_are_immutable(self) -> None:
        with self.assertRaises(AttributeError):
            DEFAULT_REGISTRY.get("nl-gefs").billable = True  # type: ignore[misc]


class TestBacktestSpec(unittest.TestCase):
    def test_default_models_and_order(self) -> None:
        self.assertEqual(
            [(d.id, d.backtest.model_id, d.backtest.max_lead_day) for d in DEFAULT_REGISTRY.backtest_sources()],
            [
                ("nl-gefs", "gefs_31_v4", None), ("nl-wn3", "wn3_64_v4", None), ("nl-hrdps", "hrdps_2p5km_det", 3),
                ("nl-ecmwf-ifs", "ecmwf_ifs_51_v4", None), ("nl-ecmwf-aifs", "ecmwf_aifs_51_v4", None),
            ],
        )

    def test_backtest_is_opt_in(self) -> None:
        self.assertIsNone(_synthetic().backtest)
        spec = _synthetic(backtest_scenarios="build").backtest
        self.assertEqual((spec.model_id, spec.label), ("synthetic_3_v4", "Synthetic"))
        with self.assertRaises(RegistryError):
            _synthetic(backtest_label="No builder")

    def test_inconsistent_specs_are_rejected(self) -> None:
        def fn(*args: object, **kwargs: object) -> dict:
            return {}

        for kwargs in (
            {},
            {"scenarios": fn, "points": fn},
            {"scenarios": "name"},
            {"scenarios": fn, "model_id": " "},
            {"scenarios": fn, "min_lead_day": 0},
            {"scenarios": fn, "min_lead_day": 3, "max_lead_day": 2},
        ):
            with self.subTest(kwargs), self.assertRaises(RegistryError):
                BacktestSpec(**{"model_id": "m", "label": "M", **kwargs})
        points_only = BacktestSpec(model_id="m", label="M", points=fn)
        with self.assertRaises(RegistryError):  # an ensemble needs scenarios
            replace(_synthetic(), backtest=points_only)
        with self.assertRaises(RegistryError):  # not a forecast source
            replace(DEFAULT_REGISTRY.get("noaa-ovation"), backtest=points_only)
        with self.assertRaises(RegistryError):  # duplicate model id
            SourceRegistry((*DEFAULT_REGISTRY, _synthetic(backtest_scenarios=fn, backtest_model_id="gefs_31_v4")))


class TestSyntheticEnsemble(unittest.TestCase):
    """A new ensemble: one registry entry plus one ingestor module."""

    def test_backfills_refreshes_and_appears_in_status_and_lookup(self) -> None:
        registry = SourceRegistry((_synthetic(),))
        calls: list[dict] = []
        with tempfile.TemporaryDirectory() as tmp, _fake_module(calls):
            backfill_dir = Path(tmp) / "backfill"
            plan = build_backfill_plan(now_utc=NOW, days=2, registry=registry)
            self.assertEqual(plan["sources"]["synthetic"]["status"], "planned")
            result = run_backfill(archive_dir=backfill_dir, now_utc=NOW, days=2, registry=registry)
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["sources"]["synthetic"]["records_written"], 1)
            self.assertEqual(calls[-1], {"start_utc": "2026-12-22T01:00:00Z", "end_utc": NOW})

            manager = _manager(Path(tmp) / "refresh", registry)
            manager.trigger_refresh(sources=[ARCHIVE_ID], background=False)
            self.assertEqual(calls[-1], {"start_utc": "2026-12-23T01:00:00Z", "end_utc": NOW})
            (row,) = manager.status()["sources"]
            self.assertEqual(
                {k: row[k] for k in ("source_id", "state", "label", "kind", "member_count", "cadence_label")},
                {"source_id": "nl-synthetic", "state": "up_to_date", "label": "Synthetic", "kind": "ensemble",
                 "member_count": 3, "cadence_label": "1 h"},
            )
            self.assertEqual((row["attribution"], row["licence"]), ("Synthetic fixture", "Test only"))

            found = _inspect(manager)
            reading = found["readings"]["synthetic"]
            self.assertEqual(reading["status"], "available")
            self.assertEqual(reading["expected_member_count"], 3)
            self.assertEqual(reading["summary"]["mean"], 15.0)
            self.assertEqual(reading["summary"]["missing_count"], 1)
            self.assertEqual(
                found["forecast_readings"],
                [{"id": "nl-synthetic", "label": "Synthetic", "kind": "ensemble", "status": "available",
                  "reading": reading}],
            )

    def test_without_data_it_is_unavailable_not_zero(self) -> None:
        registry = SourceRegistry((*DEFAULT_REGISTRY, _synthetic()))
        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "arc"
            for reason in ("archive_not_initialized", "no_archived_slice"):
                if reason == "no_archived_slice":
                    with NLArchive(arc_dir) as arc:
                        arc.update_sync_checkpoint(ARCHIVE_ID, status="ok")
                found = _inspect(_manager(arc_dir, registry))
                self.assertEqual(
                    [e["id"] for e in found["forecast_readings"]],
                    ["nl-hrdps", "nl-gefs", "nl-ecmwf-ifs", "nl-ecmwf-aifs", "nl-wn3", "nl-synthetic"],
                )
                entry = found["forecast_readings"][-1]
                self.assertEqual((entry["status"], entry["reason"]), ("unavailable", reason))
                self.assertNotIn("summary", entry["reading"])
                self.assertIn("synthetic_missing", found["coverage_gaps"])

    def test_unknown_names_are_still_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SyncValidationError):
                _manager(Path(tmp), SourceRegistry((_synthetic(),))).trigger_refresh(sources=["nl-gefs"])


class TestIsolation(unittest.TestCase):
    def _registry(self) -> SourceRegistry:
        broken = _synthetic(
            id="nl-broken", backfill_id="broken", source_id="broken-ens", module="nl_absent_ingest"
        )
        return SourceRegistry((broken, _synthetic()))

    def test_missing_module_is_named_and_others_finish(self) -> None:
        registry = self._registry()
        with tempfile.TemporaryDirectory() as tmp, _fake_module([]):
            result = run_backfill(archive_dir=Path(tmp) / "b", now_utc=NOW, days=1, registry=registry)
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["sources"]["synthetic"]["status"], "ok")
            self.assertEqual(result["sources"]["broken"]["status"], "error")
            self.assertIn("nl_absent_ingest", result["sources"]["broken"]["error"])

            manager = _manager(Path(tmp) / "s", registry)
            manager.trigger_refresh(background=False)
            rows = {r["source_id"]: r for r in manager.status()["sources"]}
            self.assertEqual(rows["nl-synthetic"]["state"], "up_to_date")
            self.assertEqual(rows["nl-broken"]["state"], "error")
            self.assertIn("nl_absent_ingest", rows["nl-broken"]["error"])

    def test_plan_and_lookup_name_a_missing_package(self) -> None:
        def needs_zarr(*args: object) -> dict:
            raise ImportError("No module named 'zarr'", name="zarr")

        def explodes(*args: object) -> dict:
            raise RuntimeError("boom at /Users/someone/private")

        def with_reader(source_id: str, key: str, read: object, **changes: object) -> SourceDefinition:
            definition = _synthetic(id=f"nl-{key}", backfill_id=key, source_id=source_id)
            return replace(definition, point_readings=(PointReading(key, f"{key}_missing", source_id, read),), **changes)

        registry = SourceRegistry((
            with_reader("zarr-ens", "zarr", needs_zarr, plan=needs_zarr),
            with_reader("bad-ens", "bad", explodes),
            _synthetic(),
        ))
        plan = build_backfill_plan(now_utc=NOW, registry=registry)
        self.assertEqual(plan["sources"]["zarr"]["reason"], "missing_package:zarr")
        self.assertEqual(plan["sources"]["synthetic"]["status"], "planned")
        with tempfile.TemporaryDirectory() as tmp, _fake_module([]):
            manager = _manager(Path(tmp) / "arc", registry)
            manager.trigger_refresh(sources=["nl-synthetic"], background=False)
            found = _inspect(manager)
        self.assertEqual(found["readings"]["zarr"]["reason"], "missing_package:zarr")
        self.assertEqual(found["readings"]["bad"]["reason"], "bad_lookup_failed")
        self.assertEqual(found["readings"]["synthetic"]["status"], "available")


class TestNewBillableSource(unittest.TestCase):
    """A billable definition has no approved paid gate, so it never runs."""

    def test_backfill_refuses_it_whatever_flags_are_passed(self) -> None:
        registry = SourceRegistry((_synthetic(billable=True),))
        calls: list[dict] = []

        def runner(archive: NLArchive, ctx: dict) -> dict:
            calls.append({})
            return {"status": "ok"}

        with tempfile.TemporaryDirectory() as tmp, _fake_module(calls):
            common = dict(archive_dir=Path(tmp) / "arc", now_utc=NOW, days=1, registry=registry)
            default = run_backfill(**common)
            self.assertEqual(default["sources"]["synthetic"]["status"], "skipped_billable")
            for extra in ({}, {"runners": {"synthetic": runner}}):
                forced = run_backfill(
                    include_billable=True, gcp_project="my-valid-proj-123", max_cost_usd="10.00", **common, **extra
                )
                self.assertEqual(forced["status"], "blocked")
                self.assertTrue(forced["billable_blocked"])
                self.assertEqual(forced["sources"]["synthetic"]["status"], "blocked_billable_not_approved")
        self.assertEqual(calls, [])

    def test_refresh_refuses_it_even_with_a_custom_adapter(self) -> None:
        registry = SourceRegistry((_synthetic(billable=True),))
        calls: list[dict] = []
        with tempfile.TemporaryDirectory() as tmp, _fake_module(calls):
            adapters = {"nl-synthetic": lambda *a: calls.append({}) or {"status": "ok"}}
            for kwargs in ({}, {"adapters": adapters}):
                manager = _manager(Path(tmp) / "arc", registry, gcp_project="my-valid-proj-123", **kwargs)
                for include in (False, True):
                    manager.trigger_refresh(include_billable=include, force=True, background=False)
                    (row,) = manager.status()["sources"]
                    self.assertEqual(row["state"], "skipped_billable")
                    self.assertEqual(row["error"], "billable_source_not_approved" if include else None)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
