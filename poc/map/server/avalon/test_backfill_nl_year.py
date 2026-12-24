"""100% offline unit tests for avalon.backfill_nl_year (M7.6.2 / #911)."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import numpy as np

from avalon.backfill_nl_year import (
    ALL_BACKFILL_SOURCES,
    BACKFILL_SCHEMA_VERSION,
    BackfillError,
    ORCHESTRATOR_SOURCE_ID,
    build_backfill_plan,
    main,
    run_backfill,
)
from avalon.nl_archive import NLArchive

_NETWORK_EVENTS = frozenset({
    "socket.connect",
    "socket.connect_ex",
    "socket.getaddrinfo",
    "socket.bind",
    "urllib.Request",
})

_ZERO_NET_INSTALLED = False


def _install_zero_network_guard() -> None:
    global _ZERO_NET_INSTALLED
    if _ZERO_NET_INSTALLED:
        return

    def _hook(event: str, args: object) -> None:
        if event in _NETWORK_EVENTS:
            raise AssertionError(f"Offline test attempted forbidden network event: {event} {args!r}")

    sys.addaudithook(_hook)
    _ZERO_NET_INSTALLED = True


_install_zero_network_guard()

FIXED_NOW = "2026-12-24T01:00:00Z"


class TestBackfillNLYear(unittest.TestCase):
    def test_dry_run_makes_zero_writes_and_quotes_wn3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-archive-should-not-exist"
            plan = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                days=365,
                wn3_days=14,
                dry_run=True,
            )
            self.assertFalse(arc_dir.exists(), "--dry-run must not create archive directory")
            self.assertEqual(plan["schema_version"], BACKFILL_SCHEMA_VERSION)
            self.assertEqual(plan["mode"], "dry_run")
            self.assertEqual(plan["dry_run_cost_usd"], "0.000000")
            self.assertEqual(plan["estimated_free_cost_usd"], "0.000000")
            self.assertEqual(plan["estimated_spend_this_run_usd"], "0.000000")
            self.assertEqual(set(plan["selected_sources"]), set(ALL_BACKFILL_SOURCES))
            self.assertEqual(plan["sources"]["wn3"]["status"], "skipped_billable")
            est = float(plan["estimated_wn3_cost_usd"])
            self.assertGreater(est, 0.5)
            self.assertLess(est, 1.0)
            self.assertTrue(plan["sources"]["hrdps"]["coverage_gaps"])
            self.assertEqual(
                plan["sources"]["hrdps"]["coverage_gaps"][0]["reason"],
                "hrdps_archive_starts_2026_07_09",
            )
            self.assertEqual(plan["probability_claim_status"], "uncalibrated-withheld")
            self.assertFalse(plan["silent_fallback_permitted"])

    def test_billable_gating_blocks_without_flag_project_budget_or_transport(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"
            calls: list[str] = []

            def _should_not_run(archive: NLArchive, ctx: dict) -> dict:
                calls.append("wn3")
                return {"status": "ok"}

            # 1. Default without --include-billable skips WN3 cleanly ($0 spent).
            r1 = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                sources=("wn3",),
                dry_run=False,
                runners={"wn3": _should_not_run},
            )
            self.assertEqual(r1["status"], "ok")
            self.assertFalse(r1["billable_blocked"])
            self.assertEqual(r1["sources"]["wn3"]["status"], "skipped_billable")
            self.assertEqual(r1["total_cost_usd_this_run"], "0.000000")
            self.assertEqual(calls, [])

            # 2. --include-billable without --gcp-project fails closed.
            r2 = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                sources=("wn3",),
                include_billable=True,
                gcp_project=None,
                runners={"wn3": _should_not_run},
            )
            self.assertEqual(r2["status"], "blocked")
            self.assertTrue(r2["billable_blocked"])
            self.assertEqual(r2["sources"]["wn3"]["status"], "blocked_missing_gcp_project")
            self.assertEqual(calls, [])

            # 3. --include-billable with project but tiny budget fails closed.
            r3 = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                sources=("wn3",),
                include_billable=True,
                gcp_project="my-valid-proj-123",
                max_cost_usd="0.10",
                runners={"wn3": _should_not_run},
            )
            self.assertEqual(r3["status"], "blocked")
            self.assertTrue(r3["billable_blocked"])
            self.assertEqual(r3["sources"]["wn3"]["status"], "blocked_budget_exceeded")
            self.assertEqual(calls, [])

            # 4. --include-billable with project + budget but unavailable GCS auth fails closed cleanly.
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("GOOGLE_OAUTH_ACCESS_TOKEN", None)
                with patch("avalon.nl_wn3_ingest.subprocess.run", side_effect=FileNotFoundError("gcloud")):
                    r4 = run_backfill(
                        archive_dir=arc_dir,
                        now_utc=FIXED_NOW,
                        sources=("wn3",),
                        include_billable=True,
                        gcp_project="my-valid-proj-123",
                        max_cost_usd="10.00",
                    )
            self.assertEqual(r4["status"], "blocked")
            self.assertTrue(r4["billable_blocked"])
            self.assertEqual(r4["sources"]["wn3"]["status"], "blocked_auth_unavailable")
            self.assertEqual(r4["sources"]["wn3"]["reason"], "gcs_auth_unavailable")

    def test_auto_wires_gcs_range_transport_when_billable_and_project_set(self) -> None:
        plan = build_backfill_plan(
            now_utc=FIXED_NOW,
            sources=("wn3",),
            include_billable=True,
            gcp_project="my-valid-proj-123",
            max_cost_usd="10.00",
        )
        self.assertEqual(plan["sources"]["wn3"]["status"], "authorized_ready")
        self.assertEqual(plan["estimated_spend_this_run_usd"], plan["wn3_plan"]["estimated_total_usd"])

        closed: list[bool] = []
        created_projects: list[str] = []
        passed_transports: list[object] = []

        class _StubGCS:
            def __init__(self, *, gcp_project: str) -> None:
                created_projects.append(gcp_project)

            def close(self) -> None:
                closed.append(True)

        def _fake_sync_wn3(archive: NLArchive, **kwargs: object) -> dict:
            passed_transports.append(kwargs.get("transport"))
            return {
                "status": "ok",
                "slices_written": 2,
                "budget": {"bytes_used": 256, "cost_usd_used": "0.001000"},
            }

        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"
            with patch("avalon.backfill_nl_year.GCSRangeTransport", _StubGCS):
                with patch("avalon.backfill_nl_year.sync_wn3_once", side_effect=_fake_sync_wn3):
                    res = run_backfill(
                        archive_dir=arc_dir,
                        now_utc=FIXED_NOW,
                        sources=("wn3",),
                        include_billable=True,
                        gcp_project="my-valid-proj-123",
                        max_cost_usd="10.00",
                    )
        self.assertEqual(res["status"], "ok")
        self.assertEqual(created_projects, ["my-valid-proj-123"])
        self.assertEqual(len(passed_transports), 1)
        self.assertIsInstance(passed_transports[0], _StubGCS)
        self.assertEqual(closed, [True])

    def test_resumability_and_per_source_failure_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"
            invocations: list[str] = []
            fail_gefs = True

            def _make_runner(name: str, recs: int, bts: int):
                def _run(archive: NLArchive, ctx: dict) -> dict:
                    invocations.append(name)
                    if name == "gefs" and fail_gefs:
                        raise RuntimeError(f"Simulated error reading {arc_dir}/catalog.sqlite at 47.5615,-52.7126")
                    return {"status": "ok", "slices_written": recs, "bytes_written": bts}
                return _run

            runners = {
                "context": _make_runner("context", 2, 100),
                "truth": _make_runner("truth", 3, 200),
                "hrdps": _make_runner("hrdps", 4, 300),
                "gefs": _make_runner("gefs", 5, 400),
                "ecmwf-ifs": _make_runner("ecmwf-ifs", 6, 500),
                "ecmwf-aifs": _make_runner("ecmwf-aifs", 7, 600),
            }

            r1 = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                days=30,
                runners=runners,
            )
            self.assertEqual(r1["status"], "partial")
            self.assertEqual(r1["sources"]["context"]["status"], "ok")
            self.assertEqual(r1["sources"]["truth"]["status"], "ok")
            self.assertEqual(r1["sources"]["hrdps"]["status"], "ok")
            self.assertEqual(r1["sources"]["gefs"]["status"], "error")
            self.assertEqual(r1["sources"]["wn3"]["status"], "skipped_billable")
            # Error message must have local path & raw coords sanitized.
            err_msg = r1["sources"]["gefs"]["error"]
            self.assertNotIn(str(arc_dir), err_msg)
            self.assertNotIn("catalog.sqlite", err_msg)
            self.assertNotIn("47.5615", err_msg)

            # Re-run with resume=True after clearing GEFS fault: only GEFS should execute.
            invocations.clear()
            fail_gefs = False
            r2 = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                days=30,
                resume=True,
                runners=runners,
            )
            self.assertEqual(r2["status"], "ok")
            self.assertEqual(invocations, ["gefs"])
            self.assertEqual(r2["sources"]["context"]["status"], "skipped_resumed")
            self.assertEqual(r2["sources"]["truth"]["status"], "skipped_resumed")
            self.assertEqual(r2["sources"]["hrdps"]["status"], "skipped_resumed")
            self.assertEqual(r2["sources"]["gefs"]["status"], "ok")
            self.assertEqual(r2["sources"]["ecmwf-ifs"]["status"], "skipped_resumed")
            self.assertEqual(r2["sources"]["ecmwf-aifs"]["status"], "skipped_resumed")

            # Verify orchestrator checkpoint persisted without raw paths.
            with NLArchive(arc_dir, read_only=True) as arc:
                cp = arc.get_sync_checkpoint(ORCHESTRATOR_SOURCE_ID)
                self.assertIsNotNone(cp)
                assert cp is not None
                self.assertEqual(cp.status, "ok")
                self.assertEqual(len(cp.cursor["completed_keys"]), 6)

    def test_cli_dry_run_json_and_zero_path_or_coord_leaks(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([
                "--dry-run",
                "--json",
                "--now-utc", FIXED_NOW,
                "--days", "365",
                "--wn3-days", "14",
                "--wn3-chunk-mode", "6-chunk",
                "--wn3-fields", "all8",
            ])
        self.assertEqual(rc, 0)
        raw_out = buf.getvalue()
        for bad in ("/Users/", "/home/", "catalog.sqlite", "m4-cache.sqlite", ".sqlite", "catalogs/"):
            self.assertNotIn(bad, raw_out)
        data = json.loads(raw_out)
        self.assertEqual(data["mode"], "dry_run")
        self.assertAlmostEqual(float(data["estimated_wn3_cost_usd"]), 1.2262, places=3)

    def test_cli_blocks_include_billable_without_project(self) -> None:
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(buf):
                rc = main([
                    "--archive-dir", str(Path(tmp) / "arc"),
                    "--sources", "wn3",
                    "--include-billable",
                    "--now-utc", FIXED_NOW,
                    "--json",
                ])
        self.assertEqual(rc, 2)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["sources"]["wn3"]["status"], "blocked_missing_gcp_project")

    def test_rejects_invalid_gcp_project(self) -> None:
        with self.assertRaises(BackfillError):
            build_backfill_plan(now_utc=FIXED_NOW, include_billable=True, gcp_project="BAD PROJECT!")

    def test_billable_cumulative_budget_enforced_across_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"

            def _paid_runner(archive: NLArchive, ctx: dict) -> dict:
                return {
                    "status": "ok",
                    "slices_written": 10,
                    "bytes_written": 1000,
                    "budget": {"cost_usd_used": "0.613224", "bytes_used": 1000},
                }

            r1 = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                sources=("wn3",),
                include_billable=True,
                gcp_project="valid-proj-001",
                max_cost_usd="1.00",
                runners={"wn3": _paid_runner},
            )
            self.assertEqual(r1["status"], "ok")
            self.assertEqual(r1["total_cost_usd_cumulative"], "0.613224")

            # Second run has only ~$0.386776 remaining < $0.613224 quote -> blocked!
            r2 = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                sources=("wn3",),
                include_billable=True,
                gcp_project="valid-proj-001",
                max_cost_usd="1.00",
                runners={"wn3": _paid_runner},
            )
            self.assertEqual(r2["status"], "blocked")
            self.assertTrue(r2["billable_blocked"])
            self.assertEqual(r2["sources"]["wn3"]["status"], "blocked_budget_exceeded")


    def test_workers_and_goes_night_only_flags_forwarded(self) -> None:
        captured: dict[str, dict] = {}

        def _stub_truth(arc, **kwargs):
            captured["truth"] = dict(kwargs)
            return {"status": "ok", "slices_written": 0}

        def _stub_hrdps(arc, **kwargs):
            captured["hrdps"] = dict(kwargs)
            return {"status": "ok", "slices_written": 0}

        def _stub_gefs(arc, **kwargs):
            captured["gefs"] = dict(kwargs)
            return {"status": "ok", "slices_written": 0}

        def _stub_wn3(arc, **kwargs):
            captured["wn3"] = dict(kwargs)
            return {"status": "ok", "slices_written": 0, "budget": {"bytes_used": 0, "cost_usd_used": "0.000000"}}

        class _StubGCS:
            def __init__(self, *, gcp_project: str) -> None:
                self.gcp_project = gcp_project

            def close(self) -> None:
                pass

        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"
            with (
                patch("avalon.backfill_nl_year.sync_truth_once", side_effect=_stub_truth),
                patch("avalon.backfill_nl_year.sync_hrdps_once", side_effect=_stub_hrdps),
                patch("avalon.backfill_nl_year.sync_gefs_once", side_effect=_stub_gefs),
                patch("avalon.backfill_nl_year.sync_wn3_once", side_effect=_stub_wn3),
                patch("avalon.backfill_nl_year.GCSRangeTransport", _StubGCS),
            ):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = main([
                        "--archive-dir", str(arc_dir),
                        "--sources", "truth,hrdps,gefs,wn3",
                        "--include-billable",
                        "--gcp-project", "valid-proj-001",
                        "--workers", "4",
                        "--goes-night-only",
                        "--now-utc", FIXED_NOW,
                        "--json",
                    ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["max_workers"], 4)
            self.assertTrue(payload["goes_night_only"])
            self.assertEqual(captured["truth"]["max_workers"], 4)
            self.assertTrue(captured["truth"]["night_only"])
            self.assertEqual(captured["hrdps"]["max_workers"], 4)
            self.assertEqual(captured["gefs"]["max_workers"], 4)
            self.assertEqual(captured["wn3"]["max_workers"], 4)
            self.assertTrue(captured["wn3"]["resume"])

        for bad_w in (0, -1, 33, True):
            with self.assertRaises(BackfillError) as ctx:
                build_backfill_plan(now_utc=FIXED_NOW, max_workers=bad_w)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.code, "invalid_max_workers")

    def test_parallel_sources_barrier_and_per_source_db_integrity(self) -> None:
        barrier = threading.Barrier(2, timeout=5.0)
        arr = np.full((2, 2), 42.0, dtype=np.float32)

        def _make_grid_runner(source_id: str, field_name: str):
            def _run(archive: NLArchive, ctx: dict) -> dict:
                barrier.wait()
                archive.put_grid_slice(
                    source=source_id,
                    field=field_name,
                    array=arr,
                    run_utc=FIXED_NOW,
                    release_utc=FIXED_NOW,
                    received_utc=FIXED_NOW,
                    valid_utc=FIXED_NOW,
                    revision="v1",
                    units="%",
                )
                return {"status": "ok", "slices_written": 1, "bytes_written": 16}

            return _run

        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"
            res = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                days=7,
                sources=("hrdps", "gefs"),
                parallel_sources=True,
                source_workers=2,
                runners={
                    "hrdps": _make_grid_runner("eccc-hrdps", "total_cloud_cover"),
                    "gefs": _make_grid_runner("noaa-gefs", "total_cloud_cover"),
                },
            )
            self.assertEqual(res["status"], "ok")
            self.assertTrue(res["parallel_sources"])
            self.assertEqual(res["source_workers"], 2)
            self.assertEqual(list(res["sources"].keys()), ["hrdps", "gefs"])
            self.assertEqual(res["total_records_written"], 2)
            self.assertTrue((arc_dir / "catalogs" / "eccc-hrdps.sqlite").is_file())
            self.assertTrue((arc_dir / "catalogs" / "noaa-gefs.sqlite").is_file())
            with NLArchive(arc_dir, read_only=True) as ro_arc:
                integrity = ro_arc.verify_integrity()
                self.assertTrue(integrity["ok"])

    def test_parallel_sources_failure_isolation_and_sqlite_redaction(self) -> None:
        barrier = threading.Barrier(2, timeout=5.0)

        def _ok_runner(archive: NLArchive, ctx: dict) -> dict:
            barrier.wait()
            return {"status": "ok", "slices_written": 3, "bytes_written": 120}

        def _fail_runner(archive: NLArchive, ctx: dict) -> dict:
            barrier.wait()
            raise RuntimeError(
                "Read failed on catalogs/noaa-gefs.sqlite in catalogs/ and /Users/alice/archive/custom.sqlite at 47.5615,-52.7126"
            )

        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"
            res = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                days=7,
                sources=("hrdps", "gefs"),
                parallel_sources=True,
                source_workers=2,
                runners={"hrdps": _ok_runner, "gefs": _fail_runner},
            )
            self.assertEqual(res["status"], "partial")
            self.assertEqual(list(res["sources"].keys()), ["hrdps", "gefs"])
            self.assertEqual(res["sources"]["hrdps"]["status"], "ok")
            self.assertEqual(res["sources"]["gefs"]["status"], "error")
            serialized = json.dumps(res)
            for forbidden in (".sqlite", "catalogs/", "/Users/", "47.5615"):
                self.assertNotIn(forbidden, serialized)

    def test_sequential_sources_and_invalid_source_workers_cli(self) -> None:
        active = 0
        max_active = 0
        lock = threading.Lock()
        order: list[str] = []

        def _make_seq_runner(name: str):
            def _run(archive: NLArchive, ctx: dict) -> dict:
                nonlocal active, max_active
                with lock:
                    active += 1
                    max_active = max(max_active, active)
                    order.append(name)
                try:
                    return {"status": "ok", "slices_written": 1}
                finally:
                    with lock:
                        active -= 1

            return _run

        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"
            runners = {s: _make_seq_runner(s) for s in ("context", "truth", "hrdps")}
            res = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                days=7,
                sources=("context", "truth", "hrdps"),
                parallel_sources=False,
                runners=runners,
            )
            self.assertEqual(res["status"], "ok")
            self.assertFalse(res["parallel_sources"])
            self.assertEqual(res["source_workers"], 1)
            self.assertEqual(max_active, 1)
            self.assertEqual(order, ["context", "truth", "hrdps"])
            self.assertEqual(list(res["sources"].keys()), ["context", "truth", "hrdps"])

        # CLI --sequential-sources dry-run emits expected flags.
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([
                "--dry-run",
                "--json",
                "--now-utc", FIXED_NOW,
                "--sequential-sources",
                "--sources", "context,truth,hrdps",
            ])
        self.assertEqual(rc, 0)
        plan = json.loads(buf.getvalue())
        self.assertFalse(plan["parallel_sources"])
        self.assertEqual(plan["source_workers"], 1)

        # Invalid source_workers rejected via API and CLI.
        for bad_sw in (0, -1, len(ALL_BACKFILL_SOURCES) + 1, True):
            with self.assertRaises(BackfillError) as ctx:
                build_backfill_plan(now_utc=FIXED_NOW, source_workers=bad_sw)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.code, "invalid_source_workers")

        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            rc_bad = main([
                "--dry-run",
                "--json",
                "--now-utc", FIXED_NOW,
                "--source-workers", str(len(ALL_BACKFILL_SOURCES) + 1),
            ])
        self.assertEqual(rc_bad, 2)
        self.assertEqual(json.loads(err_buf.getvalue())["code"], "invalid_source_workers")

    def test_legacy_single_file_archive_runs_sources_sequentially(self) -> None:
        lock = threading.Lock()
        overlaps: list[str] = []

        def _runner(archive: NLArchive, ctx: dict) -> dict:
            if not lock.acquire(blocking=False):
                overlaps.append("overlap")
                return {"status": "ok"}
            try:
                self.assertIs(threading.current_thread(), threading.main_thread())
                return {"status": "ok", "slices_written": 1}
            finally:
                lock.release()

        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"
            NLArchive(arc_dir, layout="legacy").close()
            res = run_backfill(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                days=7,
                sources=("hrdps", "gefs"),
                parallel_sources=True,
                runners={"hrdps": _runner, "gefs": _runner},
            )
            self.assertFalse((arc_dir / "catalogs").exists())
        self.assertEqual(res["status"], "ok")
        self.assertEqual(overlaps, [])
        self.assertFalse(res["parallel_sources"])
        self.assertEqual(res["source_workers"], 1)

    def test_parallel_order_and_checkpoints_stay_on_main_thread(self) -> None:
        gefs_done = threading.Event()
        writers: list[threading.Thread] = []
        real_update = NLArchive.update_sync_checkpoint

        def _spy_update(archive: NLArchive, source: str, **kwargs: object):
            if source == ORCHESTRATOR_SOURCE_ID:
                writers.append(threading.current_thread())
                if "gefs" in kwargs["cursor"]["last_sources"]:  # type: ignore[index]
                    gefs_done.set()
            return real_update(archive, source, **kwargs)  # type: ignore[arg-type]

        def _hrdps(archive: NLArchive, ctx: dict) -> dict:
            # Finish strictly after gefs has been recorded.
            self.assertTrue(gefs_done.wait(5.0))
            return {"status": "ok"}

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(NLArchive, "update_sync_checkpoint", _spy_update):
                res = run_backfill(
                    archive_dir=Path(tmp) / "nl-arc",
                    now_utc=FIXED_NOW,
                    days=7,
                    sources=("hrdps", "gefs", "context"),
                    runners={
                        "hrdps": _hrdps,
                        "gefs": lambda archive, ctx: {"status": "ok"},
                        "context": lambda archive, ctx: None,  # type: ignore[dict-item,return-value]
                    },
                )
        self.assertEqual(list(res["sources"]), ["hrdps", "gefs", "context"])
        # A runner that returns nothing is an isolated error, not a crash.
        self.assertEqual([v["status"] for v in res["sources"].values()], ["ok", "ok", "error"])
        self.assertEqual(len(writers), 4)
        self.assertEqual(set(writers), {threading.main_thread()})

    def test_finished_source_never_waits_on_a_sibling_write_lock(self) -> None:
        # NLArchive.close() checkpoints every catalog, so closing a handle per worker
        # would block here for its 30 s busy timeout.
        hrdps_recorded = threading.Event()
        sibling_locked = threading.Event()
        waited_ok: list[bool] = []
        checkpoints_while_locked: list[str | None] = []
        real_update = NLArchive.update_sync_checkpoint
        real_checkpoint = NLArchive.checkpoint

        def _spy_update(archive: NLArchive, source: str, **kwargs: object):
            out = real_update(archive, source, **kwargs)  # type: ignore[arg-type]
            if source == ORCHESTRATOR_SOURCE_ID and "hrdps" in kwargs["cursor"]["last_sources"]:  # type: ignore[index]
                hrdps_recorded.set()
            return out

        def _spy_checkpoint(archive: NLArchive, source: str | None = None) -> None:
            if sibling_locked.is_set():
                checkpoints_while_locked.append(source)
            real_checkpoint(archive, source)

        def _gefs(archive: NLArchive, ctx: dict) -> dict:
            with archive._transaction("noaa-gefs-v12"):
                sibling_locked.set()
                waited_ok.append(hrdps_recorded.wait(5.0))
                sibling_locked.clear()
            return {"status": "ok"}

        def _hrdps(archive: NLArchive, ctx: dict) -> dict:
            self.assertTrue(sibling_locked.wait(5.0))
            archive.update_sync_checkpoint("eccc-hrdps", status="ok")
            return {"status": "ok"}

        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch.object(NLArchive, "update_sync_checkpoint", _spy_update),
                patch.object(NLArchive, "checkpoint", _spy_checkpoint),
            ):
                res = run_backfill(
                    archive_dir=Path(tmp) / "nl-arc",
                    now_utc=FIXED_NOW,
                    days=7,
                    sources=("hrdps", "gefs"),
                    runners={"hrdps": _hrdps, "gefs": _gefs},
                )
        self.assertEqual(res["status"], "ok")
        self.assertEqual(waited_ok, [True])
        self.assertEqual(checkpoints_while_locked, [])

    def test_interrupted_parallel_run_records_wn3_spend_and_skips_queued(self) -> None:
        wn3_started = threading.Event()
        gefs_started = threading.Event()
        interrupted = threading.Event()
        raised: list[bool] = []
        invoked: list[str] = []
        real_update = NLArchive.update_sync_checkpoint

        def _wn3(archive: NLArchive, ctx: dict) -> dict:
            invoked.append("wn3")
            wn3_started.set()
            interrupted.wait(5.0)
            return {"status": "ok", "budget": {"bytes_used": 10, "cost_usd_used": "4.000000"}}

        def _context(archive: NLArchive, ctx: dict) -> dict:
            invoked.append("context")
            wn3_started.wait(5.0)
            return {"status": "ok"}

        def _gefs(archive: NLArchive, ctx: dict) -> dict:
            invoked.append("gefs")
            gefs_started.set()
            interrupted.wait(5.0)
            return {"status": "ok"}

        def _hrdps(archive: NLArchive, ctx: dict) -> dict:
            invoked.append("hrdps")
            return {"status": "ok"}

        def _interrupt_once(archive: NLArchive, source: str, **kwargs: object):
            if source == ORCHESTRATOR_SOURCE_ID and not raised:
                raised.append(True)
                # Hold the interrupt until both workers are busy, so hrdps is still queued.
                self.assertTrue(gefs_started.wait(5.0))
                threading.Timer(0.3, interrupted.set).start()
                raise KeyboardInterrupt
            return real_update(archive, source, **kwargs)  # type: ignore[arg-type]

        with tempfile.TemporaryDirectory() as tmp:
            arc_dir = Path(tmp) / "nl-arc"
            kwargs = dict(
                archive_dir=arc_dir,
                now_utc=FIXED_NOW,
                days=7,
                sources=("wn3", "context", "gefs", "hrdps"),
                include_billable=True,
                gcp_project="my-valid-proj-123",
                max_cost_usd="10.00",
                source_workers=2,
                runners={"wn3": _wn3, "context": _context, "gefs": _gefs, "hrdps": _hrdps},
            )
            with patch.object(NLArchive, "update_sync_checkpoint", _interrupt_once):
                with self.assertRaises(KeyboardInterrupt):
                    run_backfill(**kwargs)  # type: ignore[arg-type]
            self.assertNotIn("hrdps", invoked)
            with NLArchive(arc_dir, read_only=True) as arc:
                cp = arc.get_sync_checkpoint(ORCHESTRATOR_SOURCE_ID)
            assert cp is not None
            self.assertEqual(cp.cursor["total_cost_usd"], "4.000000")


if __name__ == "__main__":
    unittest.main()
