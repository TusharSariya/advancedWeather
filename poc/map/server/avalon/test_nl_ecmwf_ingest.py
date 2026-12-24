"""Offline tests for the ECMWF IFS/AIFS ensemble ingestor and V4 adapter (#942).

Every fixture is synthetic and injected through the reader protocol, so no
optional package (``icechunk``, ``xarray``, ``zarr``) is needed. A
``sys.addaudithook`` guard fails any network use.
"""

from __future__ import annotations

from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from .backfill_nl_year import run_backfill
from .backtest_year import run_backtest
from .nl_archive import NLArchive
from .nl_ecmwf_ingest import (
    ECMWF_AIFS_SOURCE_ID,
    ECMWF_DATASETS,
    ECMWF_IFS_SOURCE_ID,
    ECMWF_LICENCE,
    ECMWF_STAC_CATALOG_URL,
    SCORE_ROLE_TOTAL_CLOUD_ONLY,
    ECMWFIngestError,
    ECMWFSiteCoord,
    FieldRead,
    build_v4_scenarios_from_ecmwf_archive,
    main,
    read_ecmwf_point_series,
    resolve_stac_dataset,
    sync_once,
)
from .observing_plan import PLAN_SCHEMA_VERSION, build_observing_plan
from .source_registry import DEFAULT_REGISTRY, SourceRegistry, ensemble_source
from .sync_manager import SyncManager
from .v4_event_success import resolve_event_success_payload
from .v4_live_adapter import build_live_v4_request
from .v4_live_decision import resolve_live_decision_payload


_BLOCK_NETWORK = False
_NET_EVENTS = frozenset(
    {"socket.connect", "socket.connect_ex", "socket.bind", "socket.sendto", "socket.getaddrinfo",
     "urllib.Request", "http.client.connect"}
)


def _zero_network_hook(event: str, args: tuple) -> None:
    if _BLOCK_NETWORK and event in _NET_EVENTS:
        raise RuntimeError(f"Zero-network guard blocked audit event: {event}")


sys.addaudithook(_zero_network_hook)


RUN = "2026-12-20T00:00:00Z"
SOON = "2026-12-20T10:00:00Z"  # "now" while the run is still recent
LATER = "2026-12-24T00:00:00Z"  # "now" after the recent window
RECEIVED = "2026-12-20T09:00:00Z"
RETRY_RECEIVED = "2026-12-20T09:30:00Z"
T12 = "2026-12-20T12:00:00Z"
T15 = "2026-12-20T15:00:00Z"
ST_JOHNS = ECMWFSiteCoord(site_id="st-johns", lat=47.56, lon=-52.71)
GANDER = ECMWFSiteCoord(site_id="gander", lat=48.95, lon=-54.61)

# Descending latitude like the source, with one cell outside each island edge.
LATS = np.array([52.0, 51.5, 49.0, 47.5, 46.5, 46.25])
LONS = np.array([-59.75, -59.5, -54.5, -52.75, -52.5, -52.25])


class FakeReader:
    """Synthetic dataset: each value is ``value_fn(source_var, lead, member, lat, lon)``."""

    attribution = "Synthetic attribution"
    licence = "Synthetic licence"
    store_version = "synthetic"

    def __init__(self, *, value_fn=None, absent=(), unpublished=(), missing_members=(), units=None):
        self.value_fn = value_fn or (lambda var, lead, member, lat, lon: float(member))
        self.absent = set(absent)
        self.unpublished = set(unpublished)
        self.missing_members = set(missing_members)
        self.units = units
        self.reads: list[tuple[str, tuple[int, ...]]] = []

    def has_run(self, run_dt: datetime) -> bool:
        return run_dt.strftime("%Y-%m-%dT%H:%M:%SZ") not in self.absent

    def planned_bytes(self, run_dt, source_var, bbox) -> int:
        return 1000

    def read_field(self, run_dt, source_var, lead_hours, bbox) -> FieldRead:
        self.reads.append((source_var, tuple(lead_hours)))
        values = np.array(
            [[[[self.value_fn(source_var, h, m, la, lo) for lo in LONS] for la in LATS]
              for m in range(51)] for h in lead_hours],
            dtype=np.float32,
        )
        for i, h in enumerate(lead_hours):
            if h in self.unpublished:
                values[i] = np.nan
        for m in self.missing_members:
            values[:, m] = np.nan
        units = self.units or {
            "total_cloud_cover_atmosphere": "percent",
            "temperature_2m": "degree_Celsius",
            "dew_point_temperature_2m": "degree_Celsius",
        }.get(source_var, "m s-1")
        return FieldRead(values, list(lead_hours), list(range(51)), LATS, LONS, units)


def _sync(archive, reader, **kwargs):
    options = {"run_utcs": [RUN], "lead_hours": (12, 15), "now_utc": SOON, "received_utc": RECEIVED}
    options.update(kwargs)
    return sync_once(archive, reader=reader, **options)


def _point(archive, field="total_cloud_cover", site=ST_JOHNS, cutoff=SOON, source=ECMWF_IFS_SOURCE_ID):
    return read_ecmwf_point_series(
        archive, site.lat, site.lon, valid_start_utc=T12, valid_end_utc=T15,
        decision_cutoff_utc=cutoff, fields=(field,), source_id=source, now_utc=LATER,
    )["fields"][field]["series"]


def _live_request() -> dict:
    plan = build_observing_plan(
        {
            "schema_version": PLAN_SCHEMA_VERSION,
            "plan_id": "plan-942-ecmwf-test",
            "plan_kind": "live",
            "replay_ref": None,
            "event": {
                "event_id": "evt-942", "event_class": "planet", "target_id": "jupiter",
                "evidence_kind": "provider",
                "provider": {
                    "source_id": "horizons", "edition": "ecmwf-test-1", "release_utc": RUN,
                    "receipt_utc": RECEIVED, "expires_utc": "2026-12-27T00:00:00Z",
                    "content_sha256": "b" * 64,
                },
            },
            "observer": {
                "origin_ref": {"kind": "public-site", "id": "st-johns", "label": "St. John's",
                               "private_coordinates_redacted": True},
                "candidate_site_ids": ["st-johns", "gander"],
                "map_pin_ref": None,
                "display_timezone": "America/St_Johns",
            },
            "observing_mode": {
                "method": "visual", "timing_mode": "continuous", "minimum_continuous_seconds": 600,
                "scheduled_exposure_seconds": None, "band": "visible", "path_models": ["stationary"],
            },
            "interval": {"start_utc": T12, "end_utc": T15, "display_timezone": "America/St_Johns"},
            "decision_cutoff": {"cutoff_utc": SOON},
            "constraints": {
                "setup_minutes": 10, "pack_up_minutes": 10, "cooldown_minutes": 0,
                "max_outbound_drive_seconds": 14400, "preferred_round_trip_drive_hours": 8,
                "return_deadline_utc": "2026-12-22T12:00:00Z", "darkness_preference": "astronomical",
                "min_horizon_clearance_deg": 0, "switch_hurdle": 0.15,
                "prices": {"drive": 0.08, "excess": 0, "wait": 0, "regret": 0},
                "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
            },
            "evidence_state": {"silent_fallback_permitted": False,
                               "probability_claim_status": "uncalibrated-withheld"},
        },
        now_utc=SOON,
    )
    return build_live_v4_request(plan, now_utc=SOON)


class TestNLECMWFIngestOffline(unittest.TestCase):
    def setUp(self) -> None:
        global _BLOCK_NETWORK
        _BLOCK_NETWORK = True
        self._tmp = tempfile.TemporaryDirectory()
        self.archive = NLArchive(Path(self._tmp.name) / "nl-archive")

    def tearDown(self) -> None:
        global _BLOCK_NETWORK
        _BLOCK_NETWORK = False
        self.archive.close()
        self._tmp.cleanup()

    def test_dataset_table_leads_and_run_hours(self) -> None:
        ifs, aifs = ECMWF_DATASETS[ECMWF_IFS_SOURCE_ID], ECMWF_DATASETS[ECMWF_AIFS_SOURCE_ID]
        self.assertEqual((len(ifs.lead_hours), ifs.run_hours), (85, (0,)))
        self.assertEqual((len(aifs.lead_hours), aifs.run_hours), (61, (0, 6, 12, 18)))
        with self.assertRaises(ECMWFIngestError) as ctx:
            _sync(self.archive, FakeReader(), run_utcs=["2026-12-20T18:00:00Z"])
        self.assertEqual(ctx.exception.code, "invalid_cycle")

    def test_stac_resolution_uses_catalog_href_attribution_and_licences(self) -> None:
        dataset = ECMWF_DATASETS[ECMWF_IFS_SOURCE_ID].dataset_id
        url = f"https://stac.dynamical.org/{dataset}/collection.json"
        docs = {
            ECMWF_STAC_CATALOG_URL: {"links": [{"rel": "child", "href": url}]},
            url: {
                "attribution": "A",
                "assets": {"icechunk-https": {"href": "https://store.invalid/x"}},
                "links": [{"rel": "license", "title": "CC-BY-4.0", "href": "https://l.invalid/a"},
                          {"rel": "license", "title": "ECMWF", "href": "https://l.invalid/b"}],
            },
        }
        out = resolve_stac_dataset(dataset, get_json=docs.__getitem__)
        self.assertEqual(out["href"], "https://store.invalid/x")
        self.assertEqual(out["licence"], "CC-BY-4.0 https://l.invalid/a; ECMWF https://l.invalid/b")

    def test_members_units_orientation_timing_and_point_reader(self) -> None:
        def value(var, lead, member, lat, lon):
            if var == "temperature_2m":
                return -10.0
            if var.startswith("wind"):
                return 3.0
            if member == 50 and lat == 47.5 and lon == -52.75:
                return np.nan  # One masked cell stays masked.
            return lat + member * 0.5 if lat > 48 else member * 1.0

        out = _sync(
            self.archive, FakeReader(value_fn=value),
            fields=("total_cloud_cover", "temperature_2m", "u_wind_10m"),
        )
        self.assertEqual((out["status"], out["slices_written"], out["bytes_fetched"]), ("ok", 6, 3000))

        rec = self.archive.list_grid_history(
            ECMWF_IFS_SOURCE_ID, "total_cloud_cover", T12, include_array=True
        )[0]
        self.assertEqual(rec.array.shape, (51, 4, 4))  # Cells outside the island are cropped.
        self.assertEqual(rec.member_ids, tuple(range(51)))
        self.assertEqual((rec.run_utc, rec.valid_utc), (RUN, T12))
        self.assertEqual((rec.release_utc, rec.received_utc), (RECEIVED, RECEIVED))
        self.assertEqual(rec.extra_meta["release_utc_source"], "received_utc_fallback")
        self.assertEqual(rec.snapshot_role, "latest_valid")  # A 00 UTC run is not an 18Z departure run.
        self.assertEqual(rec.units, "%")
        self.assertEqual((rec.provider_attribution, rec.licence), ("Synthetic attribution", "Synthetic licence"))

        gander = _point(self.archive, site=GANDER)[0]  # 49.0 N row after the ascending sort.
        self.assertEqual(gander["values"][2], 50.0)
        st_johns = _point(self.archive)[0]
        self.assertEqual(st_johns["values"][7], 7.0)
        self.assertIsNone(st_johns["values"][50])
        self.assertEqual(st_johns["member_ids"], list(range(51)))
        self.assertAlmostEqual(_point(self.archive, "temperature_2m")[0]["values"][0], 263.15, places=3)
        self.assertEqual(_point(self.archive, "temperature_2m")[0]["units"], "K")
        self.assertEqual(_point(self.archive, "u_wind_10m")[0]["units"], "m/s")
        # Received after the cutoff is invisible (ADR 0001).
        self.assertEqual(_point(self.archive, cutoff="2026-12-20T08:00:00Z"), [])

    def test_missing_package_fails_once_before_any_run(self) -> None:
        with patch.dict(sys.modules, {"icechunk": None}):
            with self.assertRaises(ECMWFIngestError) as ctx:
                sync_once(
                    self.archive, start_utc="2026-12-01T00:00:00Z", end_utc="2026-12-20T00:00:00Z",
                    now_utc=LATER,
                )
        self.assertEqual(ctx.exception.code, "packages_unavailable")
        self.assertIn("icechunk", ctx.exception.message)
        self.assertIsNone(self.archive.get_sync_checkpoint(ECMWF_IFS_SOURCE_ID))

    def test_absent_run_is_a_named_gap_and_is_retried(self) -> None:
        runs = ["2026-12-19T00:00:00Z", RUN]
        reader = FakeReader(absent={runs[0]})
        out = _sync(self.archive, reader, run_utcs=runs)
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["gaps"], [{"run_utc": runs[0], "reason": "run_absent"}])
        self.assertEqual(out["slices_written"], 2)
        self.assertEqual(self.archive.get_sync_checkpoint(ECMWF_IFS_SOURCE_ID).cursor["incomplete_runs"], runs[:1])
        retry = _sync(self.archive, FakeReader(), run_utcs=runs)
        self.assertEqual((retry["status"], retry["slices_written"], retry["slices_skipped_cached"]), ("ok", 2, 2))

    def test_partly_published_run_keeps_what_arrived_then_completes(self) -> None:
        first = _sync(self.archive, FakeReader(unpublished={15}))
        self.assertEqual((first["status"], first["slices_written"]), ("partial", 1))
        self.assertEqual(first["incomplete_runs"], [RUN])
        self.assertEqual(first["gaps"][0]["reason"], "lead_unpublished")
        self.assertEqual([r["valid_utc"] for r in _point(self.archive)], [T12])  # No fabricated 0% at the unpublished step.
        reader = FakeReader()
        second = _sync(self.archive, reader, received_utc=RETRY_RECEIVED)
        self.assertEqual((second["status"], second["slices_written"]), ("ok", 1))
        self.assertEqual(reader.reads, [("total_cloud_cover_atmosphere", (15,))])
        self.assertEqual(len(_point(self.archive)), 2)

    def test_one_member_all_missing_is_kept_then_filled_as_a_new_revision(self) -> None:
        first = _sync(self.archive, FakeReader(missing_members={13}))
        self.assertEqual((first["status"], first["missing_member_slices"]), ("partial", 2))
        row = _point(self.archive)[0]
        self.assertIsNone(row["values"][13])
        self.assertEqual((row["member_count"], row["missing_member_count"]), (51, 1))
        self.assertEqual(row["values"][14], 14.0)

        unchanged = _sync(self.archive, FakeReader(missing_members={13}), received_utc=RETRY_RECEIVED)
        self.assertEqual((unchanged["slices_written"], unchanged["slices_deduplicated"]), (0, 2))

        filled = _sync(self.archive, FakeReader(), received_utc=RETRY_RECEIVED)
        self.assertEqual((filled["status"], filled["slices_written"]), ("ok", 2))
        self.assertEqual(_point(self.archive)[0]["revision"], "r2")
        self.assertEqual(_point(self.archive)[0]["values"][13], 13.0)
        # The earlier decision still sees only what had arrived.
        self.assertIsNone(_point(self.archive, cutoff=RECEIVED)[0]["values"][13])

    def test_old_run_with_a_missing_member_is_final(self) -> None:
        _sync(self.archive, FakeReader(missing_members={13}), now_utc=LATER)
        reader = FakeReader()
        out = _sync(self.archive, reader, now_utc=LATER)
        self.assertEqual((out["status"], out["slices_skipped_cached"], reader.reads), ("ok", 2, []))

    def test_identical_refetch_deduplicates_and_changed_values_conflict(self) -> None:
        _sync(self.archive, FakeReader())
        reader = FakeReader()
        self.assertEqual(_sync(self.archive, reader)["slices_skipped_cached"], 2)
        self.assertEqual(reader.reads, [])
        again = _sync(self.archive, FakeReader(), resume=False, received_utc=RETRY_RECEIVED)
        self.assertEqual((again["status"], again["slices_written"], again["slices_deduplicated"]), ("ok", 0, 2))
        changed = _sync(
            self.archive, FakeReader(value_fn=lambda *a: 99.0), resume=False, received_utc=RETRY_RECEIVED
        )
        self.assertEqual((changed["status"], changed["slices_written"]), ("error", 0))
        self.assertEqual(changed["errors"][0]["code"], "immutable_conflict")
        self.assertEqual(_point(self.archive)[0]["values"][7], 7.0)

    def test_byte_limit_unit_mismatch_and_read_failure(self) -> None:
        over = _sync(self.archive, FakeReader(), max_bytes=999)
        self.assertEqual((over["budget_hit"], over["slices_written"], over["status"]), (True, 0, "error"))
        partial = _sync(self.archive, FakeReader(), fields=("total_cloud_cover", "temperature_2m"), max_bytes=1500)
        self.assertEqual((partial["budget_hit"], partial["slices_written"], partial["bytes_fetched"]), (True, 2, 1000))
        bad = _sync(self.archive, FakeReader(units="fraction"), fields=("dew_point_temperature_2m",))
        self.assertEqual((bad["errors"][0]["code"], bad["slices_written"]), ("incompatible_unit", 0))

        class Broken(FakeReader):
            def read_field(self, *args):
                raise TimeoutError("synthetic")

        failed = _sync(self.archive, Broken(), fields=("v_wind_10m",))
        self.assertEqual((failed["errors"][0]["code"], failed["status"]), ("TimeoutError", "error"))

    def test_aifs_18z_is_a_departure_run_and_cli_runs(self) -> None:
        run = "2026-12-19T18:00:00Z"
        out = _sync(self.archive, FakeReader(), source_id=ECMWF_AIFS_SOURCE_ID, run_utcs=[run], lead_hours=(18,))
        self.assertEqual((out["source"], out["slices_written"]), (ECMWF_AIFS_SOURCE_ID, 1))
        row = _point(self.archive, source=ECMWF_AIFS_SOURCE_ID)[0]
        self.assertEqual(row["snapshot_role"], "both")
        buf = io.StringIO()
        with patch(f"{main.__module__}.DynamicalECMWFReader", lambda dataset_id: FakeReader()), redirect_stdout(buf):
            code = main([
                "--source", ECMWF_AIFS_SOURCE_ID, "--archive-dir", str(Path(self._tmp.name) / "cli"),
                "--run-utc", run, "--leads", "18",
            ])
        self.assertEqual((code, json.loads(buf.getvalue())["slices_written"]), (0, 1))

    def test_v4_end_to_end_51_members_keeps_missing_mass(self) -> None:
        missing = (2, 11, 50)

        def value(var, lead, member, lat, lon):
            return 0.0 if lat > 48 else 100.0  # Gander clear, St. John's overcast.

        _sync(self.archive, FakeReader(value_fn=value, missing_members=missing))
        scn = build_v4_scenarios_from_ecmwf_archive(
            self.archive, live_request=_live_request(), sites=(ST_JOHNS, GANDER),
            valid_start_utc=T12, valid_end_utc=T15, decision_cutoff_utc=SOON, now_utc=SOON,
        )
        self.assertEqual(scn["score_role"], SCORE_ROLE_TOTAL_CLOUD_ONLY)
        self.assertEqual(scn["weather_provenance"]["source"], ECMWF_IFS_SOURCE_ID)
        self.assertEqual(scn["weather_provenance"]["licence"], "Synthetic licence")
        self.assertEqual(scn["coverage"]["member_count"], 51)
        self.assertEqual(scn["coverage"]["paired_missing_member_ids"], list(missing))
        self.assertEqual(scn["coverage"]["paired_missing_mass"]["exact"], "1/17")  # 3/51
        self.assertFalse(scn["coverage"]["renormalization_applied"])
        self.assertEqual(scn["members"][50]["ensemble_member"], 50)

        es = resolve_event_success_payload({
            "scenarios": scn,
            "event_visibility": {
                "event_class": "planets", "event_id": "evt-942-e2e", "evidence_kind": "provider",
                "sites": {s: {"status": "available", "intervals": [{"start_utc": T12, "end_utc": T15}]}
                          for s in ("st-johns", "gander")},
            },
            "session": {"window_start_utc": T12, "window_end_utc": T15, "setup_seconds": 60,
                        "pack_up_seconds": 60, "recording_duration_seconds": 1800,
                        "visual_duration_seconds": 1800},
            "modes": ["continuous_recording"],
            "decision_cutoff_utc": SOON,
            "as_of_utc": SOON,
            "plan_mode": "live_plan",
        })
        self.assertEqual(len(es["worlds"]), 51)
        self.assertEqual(es["worlds"][0]["weight"]["exact"], "1/51")
        gander = es["sites"]["gander"]["modes"]["continuous_recording"]["mass"]
        self.assertEqual((gander["pass"]["exact"], gander["unknown"]["exact"]), ("16/17", "1/17"))

        option = {"setup_seconds": 60, "packup_seconds": 60, "access_status": "verified_open",
                  "evidence_kind": "provider"}
        decision = resolve_live_decision_payload({
            "decision_cutoff_utc": SOON, "as_of_utc": SOON,
            "common_window": {"start_utc": T12, "end_utc": T15},
            "home_policy_id": "home",
            "options": [
                {"policy_id": "home", "site_id": "st-johns", "kind": "stay",
                 "outbound_seconds": 0, "return_seconds": 0, **option},
                {"policy_id": "drive-gander", "site_id": "gander", "kind": "drive",
                 "outbound_seconds": 1800, "return_seconds": 1800, **option},
            ],
            "prices": {"preferred_drive_hours": 1, "drive": "0.08", "excess": 0, "wait": 0, "regret": 0},
            "switch_hurdle": "0.15", "path_models": ["stationary"], "require_all_path_models": False,
            "event_success": es, "mode": "continuous_recording", "evidence_kind": "provider",
            "plan_mode": "live_plan",
        })
        self.assertEqual(decision["recommended_site_id"], "gander")

    def test_v4_with_no_data_is_unavailable_never_clear(self) -> None:
        scn = build_v4_scenarios_from_ecmwf_archive(
            self.archive, live_request=_live_request(), sites=(ST_JOHNS, GANDER),
            valid_start_utc=T12, valid_end_utc=T15, decision_cutoff_utc=SOON, now_utc=SOON,
        )
        self.assertEqual(scn["status"], "unavailable")
        self.assertEqual(scn["coverage"]["paired_complete_members"], 0)
        self.assertIsNone(scn["weather_provenance"]["licence"])
        self.assertEqual(
            read_ecmwf_point_series(
                self.archive, ST_JOHNS.lat, ST_JOHNS.lon, valid_start_utc=T12, valid_end_utc=T15,
                decision_cutoff_utc=SOON,
            )["licence"],
            ECMWF_LICENCE,
        )


class RunAwareReader(FakeReader):
    """``FakeReader`` where only the ``half`` runs stop publishing after 24 h."""

    def __init__(self, *, half=(), down=False, **kwargs):
        super().__init__(**kwargs)
        self.half, self.down = set(half), down
        self.run_reads: list[tuple[str, int]] = []

    def has_run(self, run_dt: datetime) -> bool:
        if self.down:
            raise TimeoutError("synthetic unreachable")
        return super().has_run(run_dt)

    def read_field(self, run_dt, source_var, lead_hours, bbox) -> FieldRead:
        read = super().read_field(run_dt, source_var, lead_hours, bbox)
        run = run_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.run_reads.append((run, len(lead_hours)))
        if run in self.half:
            read.values[[i for i, h in enumerate(lead_hours) if h > 24]] = np.nan
        return read


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def _reader(reader):
    return patch(f"{main.__module__}.DynamicalECMWFReader", lambda dataset_id: reader)


def _registry(*ids: str) -> SourceRegistry:
    return SourceRegistry(tuple(DEFAULT_REGISTRY.get(i) for i in ids))


class TestECMWFThroughRegistry(unittest.TestCase):
    """The default entries, with synthetic readers instead of dynamical.org."""

    def setUp(self) -> None:
        global _BLOCK_NETWORK
        _BLOCK_NETWORK = True
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(lambda: globals().__setitem__("_BLOCK_NETWORK", False))
        self.dir = Path(tmp.name) / "nl-archive"

    def _refresh(self, now: str, reader, registry=None) -> dict:
        registry = registry or _registry("nl-ecmwf-ifs")
        manager = SyncManager(
            self.dir, auto_sync=True, offline_mode=False, registry=registry, now_fn=lambda: _utc(now)
        )
        with _reader(reader):
            manager.trigger_refresh(background=False)
        return {row["source_id"]: row for row in manager.status()["sources"]}

    def _runs(self, source: str) -> dict[str, int]:
        with NLArchive(self.dir, read_only=True) as arc:
            out: dict[str, int] = {}
            for _, run, _ in arc.existing_grid_slices(source, fields=("total_cloud_cover",)):
                out[run] = out.get(run, 0) + 1
        return out

    def test_entries(self) -> None:
        for sync_id, source_id, cycles in (
            ("nl-ecmwf-ifs", ECMWF_IFS_SOURCE_ID, (0,)), ("nl-ecmwf-aifs", ECMWF_AIFS_SOURCE_ID, (18,)),
        ):
            definition = DEFAULT_REGISTRY.get(sync_id)
            self.assertEqual(definition.archive_sources, (source_id,))
            self.assertEqual(definition.attribution, ECMWF_DATASETS[source_id].attribution)
            self.assertEqual(definition.licence, ECMWF_LICENCE)
            self.assertEqual((definition.member_count, definition.cadence_seconds), (51, 6 * 3600))
            self.assertEqual(definition.plan({"start_utc": RUN, "end_utc": SOON})["cycle_hours"], cycles)

    def test_half_published_newest_run_is_completed_without_repeating_complete_runs(self) -> None:
        first = RunAwareReader(half={RUN})
        rows = self._refresh("2026-12-20T10:00:00Z", first)
        self.assertEqual(rows["nl-ecmwf-ifs"]["state"], "up_to_date")
        held = self._runs(ECMWF_IFS_SOURCE_ID)
        self.assertEqual((held["2026-12-19T00:00:00Z"], held[RUN]), (85, 9))  # 0 to 24 h only.

        second = RunAwareReader()
        self._refresh("2026-12-20T16:00:00Z", second)
        self.assertEqual(second.run_reads, [(RUN, 76)])
        self.assertEqual(self._runs(ECMWF_IFS_SOURCE_ID)[RUN], 85)

        third = RunAwareReader()
        self._refresh("2026-12-20T22:00:00Z", third)
        self.assertEqual(third.run_reads, [])

    def test_catches_up_after_days_off_but_not_past_14_days(self) -> None:
        self._refresh("2026-12-01T12:00:00Z", RunAwareReader())
        newest = max(self._runs(ECMWF_IFS_SOURCE_ID))
        self.assertEqual(newest, "2026-12-01T00:00:00Z")
        away = RunAwareReader()
        self._refresh("2026-12-06T12:00:00Z", away)
        self.assertEqual([run[8:10] for run, _ in away.run_reads], ["02", "03", "04", "05", "06"])
        long_away = RunAwareReader()
        self._refresh("2026-12-30T12:00:00Z", long_away)
        self.assertEqual(long_away.run_reads[0][0], "2026-12-17T00:00:00Z")
        self.assertNotIn("2026-12-16T00:00:00Z", self._runs(ECMWF_IFS_SOURCE_ID))

    def test_unreachable_ecmwf_is_an_error_while_another_source_refreshes(self) -> None:
        other = ensemble_source(
            id="nl-other", backfill_id="other", module="nl_other_ingest", source_id="other-ens", label="Other",
            description="Other", member_count=2, attribution="a", licence="l", cadence_seconds=1, cadence_label="1 s",
        )
        module = type(sys)(f"{__package__}.nl_other_ingest")
        module.sync_once = lambda archive, **kwargs: {"status": "ok", "slices_written": 1}
        registry = SourceRegistry((DEFAULT_REGISTRY.get("nl-ecmwf-ifs"), other))
        with patch.dict(sys.modules, {module.__name__: module}):
            self._refresh(SOON, RunAwareReader(), registry)
            held = self._runs(ECMWF_IFS_SOURCE_ID)
            # Older runs are stored, so only the newest one reaches the network.
            rows = self._refresh("2026-12-21T10:00:00Z", RunAwareReader(down=True), registry)
        self.assertEqual(rows["nl-other"]["state"], "up_to_date")
        self.assertEqual(rows["nl-ecmwf-ifs"]["state"], "error")
        self.assertIn("open:TimeoutError", rows["nl-ecmwf-ifs"]["error"])
        self.assertEqual(self._runs(ECMWF_IFS_SOURCE_ID), held)

    def test_offline_mode_reads_nothing(self) -> None:
        reader = RunAwareReader()
        manager = SyncManager(self.dir, registry=_registry("nl-ecmwf-ifs", "nl-ecmwf-aifs"))
        with _reader(reader):
            self.assertEqual(manager.trigger_refresh(background=False)["status"], "offline")
        self.assertEqual(reader.run_reads, [])

    def _backfill(self, now: str, reader, sources="ecmwf-aifs", **kwargs) -> dict:
        with _reader(reader):
            return run_backfill(
                archive_dir=self.dir, now_utc=now, days=2, sources=sources,
                registry=_registry("nl-ecmwf-ifs", "nl-ecmwf-aifs"), **kwargs,
            )

    def test_aifs_backfill_uses_18z_and_adds_the_newest_complete_run(self) -> None:
        now = "2026-12-20T16:00:00Z"
        half = "2026-12-20T12:00:00Z"
        absent = RunAwareReader(half={half})
        out = self._backfill(now, absent)["sources"]["ecmwf-aifs"]
        runs = self._runs(ECMWF_AIFS_SOURCE_ID)
        # 18 UTC for the past, the half-published 12 UTC kept, 06 UTC is the newest complete.
        self.assertEqual(
            sorted(runs), ["2026-12-18T18:00:00Z", "2026-12-19T18:00:00Z", "2026-12-20T06:00:00Z", half]
        )
        self.assertEqual((runs["2026-12-20T06:00:00Z"], runs[half]), (61, 5))
        self.assertEqual(out["records_written"], 61 * 3 + 5)

    def test_backfill_names_an_unreachable_provider(self) -> None:
        out = self._backfill(SOON, RunAwareReader(down=True))["sources"]["ecmwf-aifs"]
        self.assertEqual((out["status"], out["reason"]), ("error", "open:TimeoutError"))

    def test_missing_packages_affect_only_ecmwf_and_keep_archived_values(self) -> None:
        self._refresh(SOON, RunAwareReader())
        other_ok = ensemble_source(
            id="nl-other", backfill_id="other", module="nl_other_ingest", source_id="other-ens", label="Other",
            description="Other", member_count=2, attribution="a", licence="l", cadence_seconds=1, cadence_label="1 s",
        )
        module = type(sys)(f"{__package__}.nl_other_ingest")
        module.sync_once = lambda archive, **kwargs: {"status": "ok", "slices_written": 1}
        registry = SourceRegistry((DEFAULT_REGISTRY.get("nl-ecmwf-ifs"), other_ok))
        manager = SyncManager(
            self.dir, auto_sync=True, offline_mode=False, registry=registry, now_fn=lambda: _utc(SOON)
        )
        with patch.dict(sys.modules, {"icechunk": None, module.__name__: module}):
            backfill = run_backfill(archive_dir=self.dir, now_utc=SOON, days=1, registry=registry)
            manager.trigger_refresh(background=False)
            # Stored receipt times are the wall clock, so the cutoff is far ahead.
            found = manager.inspect_island_point(
                {"anchor_id": "st-johns", "valid_utc": T12, "decision_cutoff_utc": "2099-01-01T00:00:00Z"}
            )
        rows = {row["source_id"]: row for row in manager.status()["sources"]}
        self.assertEqual(backfill["sources"]["other"]["status"], "ok")
        self.assertIn("icechunk", backfill["sources"]["ecmwf-ifs"]["error"])
        self.assertEqual(rows["nl-other"]["state"], "up_to_date")
        self.assertEqual(rows["nl-ecmwf-ifs"]["state"], "error")
        self.assertIn("icechunk>=2, xarray and zarr", rows["nl-ecmwf-ifs"]["error"])
        self.assertEqual(found["readings"]["ecmwf-ifs"]["status"], "available")

    def test_backtest_runs_the_real_builder_with_missing_members(self) -> None:
        run = "2026-08-10T00:00:00Z"
        with NLArchive(self.dir) as arc:
            for source_id in (ECMWF_IFS_SOURCE_ID, ECMWF_AIFS_SOURCE_ID):
                sync_once(
                    arc, source_id=source_id, run_utcs=[run], now_utc="2026-08-10T09:00:00Z",
                    received_utc="2026-08-10T09:00:00Z", reader=FakeReader(missing_members={2, 11, 50}),
                )
        result = run_backtest(
            archive_dir=self.dir, start_date="2026-08-10", end_date="2026-08-10",
            pairs=["st-johns-vs-whitbourne"], include_nights=True,
            registry=_registry("nl-ecmwf-ifs", "nl-ecmwf-aifs"),
        )
        night = result["nights"][0]["pairs"]["st-johns-vs-whitbourne"]
        ifs, aifs = night["ecmwf_ifs_51_v4"], night["ecmwf_aifs_51_v4"]
        # IFS has one 3-hourly step (03 UTC) inside the 01:00 to 05:00 window.
        self.assertEqual((ifs["status"], ifs["valid_hours_count"], ifs["paired_missing_members"]), ("ok", 1, 3))
        self.assertEqual(ifs["sites"]["st-johns"]["counts"]["total"], 51)
        # AIFS is 6-hourly (00 and 06 UTC), so nothing is inside the window (#947).
        self.assertEqual(
            (aifs["status"], aifs["reason"]), ("forecast_unavailable", "ecmwf-aifs-ens_archive_unavailable")
        )
        self.assertEqual(aifs["sites"], {})
        for model in result["models"].values():
            self.assertIn("CC-BY-4.0, ECMWF Terms of Use", model["label"])


if __name__ == "__main__":
    unittest.main()
