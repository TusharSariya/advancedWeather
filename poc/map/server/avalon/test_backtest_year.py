"""100% offline unit & integration tests for avalon.backtest_year (M7.6.1 / #910).

Uses a synthetic multi-season ``NLArchive`` fixture containing:
- GEFS v12 (31-member) cloud layers across 4 seasons + a late-received run
  verifying zero future leakage past the strict ``18Z`` causal cutoff
- WeatherNext 3 (64-member) cloud layers on summer nights
- ECCC HRDPS 2.5 km deterministic cloud cover (post-``2026-07-09`` only, with
  pre-``2026-07-09`` gap verified honestly as ``forecast_unavailable``)
- GOES-19 ``ABI-L2-ACMF`` ground truth (including DQF-masked night kept as
  ``truth_unavailable``)
- ECCC station cross-check records (including missing-cloud row)
- Multi-lead Day 3 forecast slice verifying ``by_lead_bucket``

Enforces ``sys.addaudithook`` zero-network guard and ``v4_replay.local_guard()``
read-only archive verification. Zero spend; zero external I/O.
"""

from __future__ import annotations

from contextlib import redirect_stdout
from datetime import date, datetime, timedelta
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

import numpy as np

from avalon.backtest_year import (
    BACKTEST_SCHEMA_VERSION,
    DEFAULT_PAIRS,
    MODEL_GEFS,
    MODEL_HRDPS,
    MODEL_WN3,
    BacktestError,
    _assert_privacy_safe,
    _assert_text_privacy_safe,
    format_backtest_markdown,
    main as backtest_cli_main,
    run_backtest,
    run_backtest_with_archive,
    run_threshold_sensitivity,
    season_for_date,
)
from avalon.nl_archive import NLArchive, NL_ISLAND_BBOX
from avalon.nl_context_ingest import NL_ANCHORS
from avalon.nl_gefs_ingest import GEFS_MEMBER_COUNT, GEFS_SOURCE_ID
from avalon.nl_hrdps_ingest import HRDPS_GAP_REASON_PRE_DYNAMICAL, HRDPS_SOURCE_ID
from avalon.nl_truth_ingest import (
    ECCC_SOURCE_ID,
    GOES19_SOURCE_ID,
    STATION_RECORD_TYPE,
)
from avalon.nl_wn3_ingest import SOURCE_ID as WN3_SOURCE_ID
from avalon.provider_cache_policy import FORBIDDEN_COORDINATE_KEYS, PROBABILITY_CLAIM_STATUS
from avalon.v4_replay import local_guard


# Small regular grid covering the Island of Newfoundland anchors cleanly.
LAT_AXIS = np.array([46.5, 47.4, 47.6, 48.5, 49.0, 51.5], dtype=np.float64)
LON_AXIS = np.array([-59.5, -58.0, -55.7, -54.0, -53.5, -52.7], dtype=np.float64)
GRID_META = {
    "crs": "EPSG:4326",
    "bbox": dict(NL_ISLAND_BBOX),
    "lat_axis": LAT_AXIS.tolist(),
    "lon_axis": LON_AXIS.tolist(),
}


def _nearest_rc(site_id: str) -> tuple[int, int]:
    site = NL_ANCHORS[site_id]
    r = int(np.argmin(np.abs(LAT_AXIS - site.latitude_deg)))
    c = int(np.argmin(np.abs(LON_AXIS - site.longitude_deg)))
    return r, c


def _make_site_grid_2d(site_values: dict[str, float], default: float = np.nan) -> np.ndarray:
    arr = np.full((LAT_AXIS.size, LON_AXIS.size), default, dtype=np.float32)
    for sid, val in site_values.items():
        r, c = _nearest_rc(sid)
        arr[r, c] = np.float32(val)
    return arr


def _put_gefs_night(
    arc: NLArchive,
    night_str: str,
    *,
    site_member_clouds: dict[str, list[tuple[float, float, float, float]]],
    run_utc: str | None = None,
    received_utc: str | None = None,
    snapshot_role: str = "both",
    revision: str = "r1",
    hours_utc: tuple[int, ...] = (1, 2, 3),
    evidence_kind: str = "simulation",
) -> None:
    """Write 31-member GEFS cloud slices (values in %, T/L/M/H) for one night."""
    d = date.fromisoformat(night_str)
    next_d = d + timedelta(days=1)
    run_s = run_utc or f"{night_str}T18:00:00Z"
    rec_s = received_utc or f"{night_str}T17:50:00Z"
    # Ensure run_utc <= release_utc <= received_utc for NLArchive validation.
    run_dt = datetime.fromisoformat(run_s.replace("Z", "+00:00"))
    rec_dt = datetime.fromisoformat(rec_s.replace("Z", "+00:00"))
    if run_dt > rec_dt:
        run_s = rec_s
    rel_s = run_s

    fields = ("total_cloud_cover", "low_cloud_cover", "medium_cloud_cover", "high_cloud_cover")
    for h in hours_utc:
        v_s = f"{next_d.isoformat()}T{h:02d}:00:00Z"
        for f_idx, fname in enumerate(fields):
            arr = np.full((GEFS_MEMBER_COUNT, LAT_AXIS.size, LON_AXIS.size), 50.0, dtype=np.float32)
            for sid, member_tuples in site_member_clouds.items():
                assert len(member_tuples) == GEFS_MEMBER_COUNT
                r, c = _nearest_rc(sid)
                for m_idx, tup in enumerate(member_tuples):
                    arr[m_idx, r, c] = np.float32(tup[f_idx])
            arc.put_grid_slice(
                source=GEFS_SOURCE_ID,
                field=fname,
                array=arr,
                run_utc=run_s,
                release_utc=rel_s,
                received_utc=rec_s,
                valid_utc=v_s,
                expires_utc=f"{(next_d + timedelta(days=2)).isoformat()}T00:00:00Z",
                revision=revision,
                snapshot_role=snapshot_role,
                evidence_kind=evidence_kind,
                tier="historical_archive",
                grid_id="synth-gefs",
                units="%",
                provider_attribution="NOAA GEFS synthetic fixture",
                licence="test-fixture",
                grid_meta=GRID_META,
                member_ids=list(range(GEFS_MEMBER_COUNT)),
            )


def _put_wn3_night(
    arc: NLArchive,
    night_str: str,
    *,
    site_clouds_01: dict[str, tuple[float, float, float, float]],
    hours_utc: tuple[int, ...] = (1, 2, 3),
    revision: str = "wn3-r1",
) -> None:
    """Write 64-member WN3 cloud slices (fractions 0..1) for one night."""
    d = date.fromisoformat(night_str)
    next_d = d + timedelta(days=1)
    run_s = f"{night_str}T12:00:00Z"
    rel_s = f"{night_str}T16:30:00Z"
    rec_s = f"{night_str}T17:15:00Z"
    fields = ("total_cloud_cover", "low_cloud_cover", "medium_cloud_cover", "high_cloud_cover")
    for h in hours_utc:
        v_s = f"{next_d.isoformat()}T{h:02d}:00:00Z"
        for f_idx, fname in enumerate(fields):
            arr = np.full((64, LAT_AXIS.size, LON_AXIS.size), 0.1, dtype=np.float32)
            for sid, tup in site_clouds_01.items():
                r, c = _nearest_rc(sid)
                arr[:, r, c] = np.float32(tup[f_idx])
            arc.put_grid_slice(
                source=WN3_SOURCE_ID,
                field=fname,
                array=arr,
                run_utc=run_s,
                release_utc=rel_s,
                received_utc=rec_s,
                valid_utc=v_s,
                expires_utc=f"{(next_d + timedelta(days=5)).isoformat()}T00:00:00Z",
                revision=revision,
                snapshot_role="both",
                evidence_kind="simulation",
                tier="historical_archive",
                grid_id="synth-wn3",
                units="1",
                provider_attribution="WeatherNext 3 synthetic fixture",
                licence="test-fixture",
                grid_meta=GRID_META,
                member_ids=list(range(64)),
            )


def _put_hrdps_night(
    arc: NLArchive,
    night_str: str,
    *,
    site_tcdc_pct: dict[str, float],
    hours_utc: tuple[int, ...] = (1, 2, 3),
    nan_hour: int | None = None,
) -> None:
    d = date.fromisoformat(night_str)
    next_d = d + timedelta(days=1)
    run_s = f"{night_str}T12:00:00Z"
    rel_s = f"{night_str}T16:00:00Z"
    rec_s = f"{night_str}T17:00:00Z"
    for h in hours_utc:
        v_s = f"{next_d.isoformat()}T{h:02d}:00:00Z"
        vals = {sid: (np.nan if h == nan_hour else v) for sid, v in site_tcdc_pct.items()}
        arr = _make_site_grid_2d(vals, default=50.0)
        arc.put_grid_slice(
            source=HRDPS_SOURCE_ID,
            field="total_cloud_cover",
            array=arr,
            run_utc=run_s,
            release_utc=rel_s,
            received_utc=rec_s,
            valid_utc=v_s,
            expires_utc=f"{(next_d + timedelta(days=2)).isoformat()}T00:00:00Z",
            revision="hrdps-r1",
            snapshot_role="both",
            evidence_kind="simulation",
            tier="historical_archive",
            grid_id="synth-hrdps",
            units="%",
            provider_attribution="HRDPS synthetic fixture",
            licence="test-fixture",
            grid_meta=GRID_META,
        )


def _put_goes_truth(
    arc: NLArchive,
    night_str: str,
    *,
    site_acm: dict[str, int],
    site_dqf: dict[str, int] | None = None,
    hours_utc: tuple[int, ...] = (1, 2, 3),
) -> None:
    d = date.fromisoformat(night_str)
    next_d = d + timedelta(days=1)
    for h in hours_utc:
        v_s = f"{next_d.isoformat()}T{h:02d}:00:00Z"
        acm_arr = np.full((LAT_AXIS.size, LON_AXIS.size), 255, dtype=np.uint8)
        dqf_arr = np.full((LAT_AXIS.size, LON_AXIS.size), 1, dtype=np.uint8)
        for sid, cat in site_acm.items():
            r, c = _nearest_rc(sid)
            acm_arr[r, c] = np.uint8(cat)
            dqf_val = 0 if site_dqf is None else site_dqf.get(sid, 0)
            dqf_arr[r, c] = np.uint8(dqf_val)
        arc.put_grid_slice(
            source=GOES19_SOURCE_ID,
            field="acm",
            array=acm_arr,
            run_utc=v_s,
            release_utc=v_s,
            received_utc=v_s,
            valid_utc=v_s,
            expires_utc=None,
            revision="goes-r1",
            snapshot_role="latest_valid",
            evidence_kind="simulation",
            tier="historical_archive",
            grid_id="synth-goes",
            units="category_code",
            provider_attribution="GOES-19 synthetic fixture",
            licence="test-fixture",
            grid_meta=GRID_META,
            dtype="uint8",
            nodata=255,
        )
        arc.put_grid_slice(
            source=GOES19_SOURCE_ID,
            field="acm_dqf",
            array=dqf_arr,
            run_utc=v_s,
            release_utc=v_s,
            received_utc=v_s,
            valid_utc=v_s,
            expires_utc=None,
            revision="goes-r1",
            snapshot_role="latest_valid",
            evidence_kind="simulation",
            tier="historical_archive",
            grid_id="synth-goes",
            units="dqf_code",
            provider_attribution="GOES-19 synthetic fixture",
            licence="test-fixture",
            grid_meta=GRID_META,
            dtype="uint8",
            nodata=255,
        )


def _put_station_obs(
    arc: NLArchive,
    night_str: str,
    station_id: str,
    *,
    cloud_category: str | None,
    cloud_oktas: int | None,
) -> None:
    d = date.fromisoformat(night_str)
    next_d = d + timedelta(days=1)
    v_s = f"{next_d.isoformat()}T02:00:00Z"
    arc.put_json_record(
        source=ECCC_SOURCE_ID,
        record_type=STATION_RECORD_TYPE,
        entity_id=station_id,
        payload={
            "station_id": station_id,
            "valid_utc": v_s,
            "cloud_category": cloud_category,
            "cloud_oktas": cloud_oktas,
            "visibility_km": 24.0,
        },
        run_utc=v_s,
        release_utc=v_s,
        received_utc=v_s,
        valid_utc=v_s,
        expires_utc=None,
        revision="st-r1",
        snapshot_role="latest_valid",
        evidence_kind="simulation",
        tier="historical_archive",
        provider_attribution="ECCC synthetic fixture",
        licence="test-fixture",
    )


def _const_31(t: float, l: float, m: float, h: float) -> list[tuple[float, float, float, float]]:
    return [(t, l, m, h)] * GEFS_MEMBER_COUNT


def _mixed_31(
    clear_count: int,
    *,
    clear_tuple: tuple[float, float, float, float] = (5.0, 5.0, 0.0, 0.0),
    cloudy_tuple: tuple[float, float, float, float] = (100.0, 100.0, 0.0, 0.0),
) -> list[tuple[float, float, float, float]]:
    return [clear_tuple if i < clear_count else cloudy_tuple for i in range(GEFS_MEMBER_COUNT)]


_SQLITE_LEAK_RE = re.compile(
    r"(?i)(?:catalogs[/\\])?[A-Za-z0-9._-]+\.sqlite(?:-(?:wal|shm|journal)|\.legacy-bak)?"
)


def _assert_no_leaks(obj: object, forbidden_paths: tuple[str, ...], path: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k.lower() not in FORBIDDEN_COORDINATE_KEYS, f"Forbidden key leaked at {path}{k}"
            _assert_no_leaks(v, forbidden_paths, f"{path}{k}.")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_no_leaks(item, forbidden_paths, f"{path}[{idx}].")
    elif isinstance(obj, str):
        for fp in forbidden_paths:
            if fp:
                assert fp not in obj, f"Local path leaked at {path}"
        assert not _SQLITE_LEAK_RE.search(obj), f"SQLite filename leaked at {path}: {obj}"


class TestBacktestYear(unittest.TestCase):
    def setUp(self) -> None:
        self._blocked_net: list[tuple[str, object]] = []
        self._audit_active = True

        def _zero_net(event: str, args: tuple[object, ...]) -> None:
            if not self._audit_active:
                return
            if event in ("socket.getaddrinfo", "socket.connect", "socket.sendto"):
                self._blocked_net.append((event, args))
                raise RuntimeError(f"Zero-network guard blocked {event}")

        sys.addaudithook(_zero_net)
        self.tmp = tempfile.TemporaryDirectory()
        self.archive_dir = Path(self.tmp.name) / "nl-archive"
        self.forbidden_paths = (str(self.archive_dir), str(self.tmp.name), "/Users/", "/tmp/")

    def tearDown(self) -> None:
        self._audit_active = False
        self.assertEqual(self._blocked_net, [])
        self.tmp.cleanup()

    def _build_four_season_archive(self, archive_dir: Path | None = None, *, layout: str | None = None) -> None:
        target = archive_dir or self.archive_dir
        with NLArchive(target, layout=layout) as arc:
            # 1. Winter 2026-01-15: true_drive_win (GEFS) + Day-3 causal run + LATE 00Z LEAK TRAP!
            _put_gefs_night(
                arc,
                "2026-01-15",
                site_member_clouds={
                    "st-johns": _const_31(100.0, 100.0, 0.0, 0.0),
                    "whitbourne": _const_31(5.0, 5.0, 0.0, 0.0),
                },
                run_utc="2026-01-15T12:00:00Z",
                received_utc="2026-01-15T17:30:00Z",
                snapshot_role="both",
                revision="r1-causal",
            )
            # Late-received run AFTER 18Z cutoff predicting OPPOSITE (must NEVER leak!).
            _put_gefs_night(
                arc,
                "2026-01-15",
                site_member_clouds={
                    "st-johns": _const_31(5.0, 5.0, 0.0, 0.0),
                    "whitbourne": _const_31(100.0, 100.0, 0.0, 0.0),
                },
                run_utc="2026-01-15T18:00:00Z",
                received_utc="2026-01-16T00:05:00Z",
                snapshot_role="latest_valid",
                revision="r2-late-leak",
            )
            # Day 3 causal slice received 2026-01-13T17:00:00Z.
            _put_gefs_night(
                arc,
                "2026-01-15",
                site_member_clouds={
                    "st-johns": _const_31(100.0, 100.0, 0.0, 0.0),
                    "whitbourne": _const_31(10.0, 10.0, 0.0, 0.0),
                },
                run_utc="2026-01-13T12:00:00Z",
                received_utc="2026-01-13T17:00:00Z",
                snapshot_role="departure_18z",
                revision="r0-day3",
            )
            _put_goes_truth(arc, "2026-01-15", site_acm={"st-johns": 3, "whitbourne": 0})
            _put_station_obs(arc, "2026-01-15", "CYYT", cloud_category="cloudy", cloud_oktas=8)

            # 2. Winter 2026-01-16: DQF-masked truth => truth_unavailable (NEVER coerced!)
            _put_gefs_night(
                arc,
                "2026-01-16",
                site_member_clouds={
                    "st-johns": _const_31(100.0, 100.0, 0.0, 0.0),
                    "whitbourne": _const_31(5.0, 5.0, 0.0, 0.0),
                },
            )
            _put_goes_truth(
                arc,
                "2026-01-16",
                site_acm={"st-johns": 0, "whitbourne": 0},
                site_dqf={"st-johns": 1, "whitbourne": 1},
            )
            _put_station_obs(arc, "2026-01-16", "CYYT", cloud_category=None, cloud_oktas=None)

            # 3. Spring 2026-04-15: both clear, GEFS predicts both clear => good_stay_home
            _put_gefs_night(
                arc,
                "2026-04-15",
                site_member_clouds={
                    "st-johns": _const_31(5.0, 5.0, 0.0, 0.0),
                    "whitbourne": _const_31(5.0, 5.0, 0.0, 0.0),
                },
            )
            _put_goes_truth(arc, "2026-04-15", site_acm={"st-johns": 0, "whitbourne": 0})

            # 4. Summer 2026-07-15 (post-2026-07-09!): WN3 64-member V4 + HRDPS 2.5 km det!
            _put_gefs_night(
                arc,
                "2026-07-15",
                site_member_clouds={
                    "st-johns": _const_31(100.0, 100.0, 0.0, 0.0),
                    "whitbourne": _const_31(5.0, 5.0, 0.0, 0.0),
                },
            )
            _put_wn3_night(
                arc,
                "2026-07-15",
                site_clouds_01={
                    "st-johns": (0.98, 0.80, 0.20, 0.0),
                    "whitbourne": (0.05, 0.03, 0.02, 0.0),
                },
            )
            _put_hrdps_night(
                arc,
                "2026-07-15",
                site_tcdc_pct={"st-johns": 98.0, "whitbourne": 5.0},
                nan_hour=1,  # Ensure NaN hour is excluded, never coerced to 0%.
            )
            _put_goes_truth(arc, "2026-07-15", site_acm={"st-johns": 3, "whitbourne": 0})

            # 5. Summer 2026-07-16: both clear, GEFS predicts drive => unnecessary_drive
            _put_gefs_night(
                arc,
                "2026-07-16",
                site_member_clouds={
                    "st-johns": _const_31(100.0, 100.0, 0.0, 0.0),
                    "whitbourne": _const_31(5.0, 5.0, 0.0, 0.0),
                },
            )
            _put_goes_truth(arc, "2026-07-16", site_acm={"st-johns": 0, "whitbourne": 0})

            # 6. Fall 2026-10-15: both cloudy, GEFS predicts drive => false_drive
            _put_gefs_night(
                arc,
                "2026-10-15",
                site_member_clouds={
                    "st-johns": _const_31(100.0, 100.0, 0.0, 0.0),
                    "whitbourne": _const_31(5.0, 5.0, 0.0, 0.0),
                },
            )
            _put_goes_truth(arc, "2026-10-15", site_acm={"st-johns": 3, "whitbourne": 3})

            # 7. Fall 2026-10-16: inland clear / home cloudy, GEFS predicts stay => missed_inland_clear
            _put_gefs_night(
                arc,
                "2026-10-16",
                site_member_clouds={
                    "st-johns": _const_31(100.0, 100.0, 0.0, 0.0),
                    "whitbourne": _const_31(100.0, 100.0, 0.0, 0.0),
                },
            )
            _put_goes_truth(arc, "2026-10-16", site_acm={"st-johns": 3, "whitbourne": 0})

    def test_causal_zero_leakage_payoff_brier_and_local_guard(self) -> None:
        self._build_four_season_archive()

        with local_guard():
            with NLArchive(self.archive_dir, read_only=True) as arc:
                res = run_backtest_with_archive(
                    arc,
                    start_date="2026-01-15",
                    end_date="2026-10-16",
                    pairs=["st-johns-vs-whitbourne"],
                    lead_days=(1, 3, 7, 14),
                    include_nights=True,
                    forbidden_paths=self.forbidden_paths,
                )

        self.assertEqual(res["schema_version"], BACKTEST_SCHEMA_VERSION)
        self.assertEqual(res["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertFalse(res["silent_fallback_permitted"])
        self.assertTrue(res["conditional_on_site_access"])
        _assert_no_leaks(res, self.forbidden_paths)

        by_date = {n["night_date"]: n for n in res["nights"]}

        # Zero future leakage: 2026-01-15 MUST use causal r1-causal (drive), NOT late r2-late-leak (stay)!
        n_jan15 = by_date["2026-01-15"]
        self.assertEqual(n_jan15["decision_cutoff_utc"], "2026-01-15T18:00:00Z")
        gefs_jan15 = n_jan15["pairs"]["st-johns-vs-whitbourne"][MODEL_GEFS]
        self.assertEqual(gefs_jan15["status"], "ok")
        self.assertEqual(gefs_jan15["snapshot_role_used"], "departure_18z")
        self.assertEqual(gefs_jan15["run_utc"], "2026-01-15T12:00:00Z")
        self.assertEqual(gefs_jan15["action"], "drive")
        self.assertEqual(gefs_jan15["payoff"], "true_drive_win")
        self.assertEqual(n_jan15["station_truth"]["CYYT"]["status"], "available")

        # DQF-masked night stays truth_unavailable (NEVER coerced to clear or cloudy).
        n_jan16 = by_date["2026-01-16"]
        self.assertEqual(n_jan16["truth"]["st-johns"]["status"], "truth_unavailable")
        self.assertEqual(n_jan16["truth"]["whitbourne"]["status"], "truth_unavailable")
        self.assertEqual(n_jan16["pairs"]["st-johns-vs-whitbourne"][MODEL_GEFS]["payoff"], "truth_unavailable")
        self.assertEqual(n_jan16["station_truth"]["CYYT"]["status"], "missing_cloud")
        # Pre-2026-07-09 HRDPS is honestly marked forecast_unavailable with gap reason.
        self.assertEqual(n_jan16["pairs"]["st-johns-vs-whitbourne"][MODEL_HRDPS]["status"], "forecast_unavailable")
        self.assertEqual(
            n_jan16["pairs"]["st-johns-vs-whitbourne"][MODEL_HRDPS]["reason"],
            HRDPS_GAP_REASON_PRE_DYNAMICAL,
        )

        # Summer 2026-07-15: GEFS, WN3 64-member V4, AND HRDPS all agree on true_drive_win!
        n_jul15 = by_date["2026-07-15"]["pairs"]["st-johns-vs-whitbourne"]
        self.assertEqual(n_jul15[MODEL_GEFS]["payoff"], "true_drive_win")
        self.assertEqual(n_jul15[MODEL_WN3]["payoff"], "true_drive_win")
        self.assertEqual(n_jul15[MODEL_HRDPS]["payoff"], "true_drive_win")
        self.assertEqual(n_jul15[MODEL_HRDPS]["sites"]["whitbourne"]["valid_count"], 2)  # hour 1 NaN skipped!

        # Exact GEFS payoff counts across the 7 populated nights:
        pm = res["models"][MODEL_GEFS]["payoff_matrix"]
        self.assertEqual(pm["true_drive_win"], 2)        # 01-15, 07-15
        self.assertEqual(pm["good_stay_home"], 1)        # 04-15
        self.assertEqual(pm["unnecessary_drive"], 1)     # 07-16
        self.assertEqual(pm["false_drive"], 1)           # 10-15
        self.assertEqual(pm["missed_inland_clear"], 1)   # 10-16
        self.assertEqual(pm["truth_unavailable_count"], 1)  # 01-16
        self.assertEqual(pm["evaluated_with_truth_count"], 6)
        self.assertAlmostEqual(pm["drive_precision"], 2 / 4, places=6)

        # Exact GEFS Brier score across 6 truth-available nights * 2 sites = 12 samples:
        #   01-15: (0,0)->0, (1,1)->0
        #   04-15: (1,1)->0, (1,1)->0
        #   07-15: (0,0)->0, (1,1)->0
        #   07-16: (0,1)->1, (1,1)->0
        #   10-15: (0,0)->0, (1,0)->1
        #   10-16: (0,0)->0, (0,1)->1
        # Total squared error = 3 / 12 = 0.25 exact!
        ov = res["models"][MODEL_GEFS]["overall"]
        self.assertEqual(ov["n_samples"], 12)
        self.assertAlmostEqual(ov["brier_score"], 0.25, places=6)

        # Seasonal breakdown covers all 4 seasons.
        bs = res["models"][MODEL_GEFS]["by_season"]
        self.assertAlmostEqual(bs["winter_djf"]["brier_score"], 0.0, places=6)
        self.assertAlmostEqual(bs["spring_mam"]["brier_score"], 0.0, places=6)
        self.assertAlmostEqual(bs["summer_jja"]["brier_score"], 0.25, places=6)  # 1/4
        self.assertAlmostEqual(bs["fall_son"]["brier_score"], 0.5, places=6)    # 2/4

        # Lead-time bucket: Day 1 and Day 3 populated; Day 7 and Day 14 honestly no_data.
        lb = res["models"][MODEL_GEFS]["by_lead_bucket"]
        self.assertEqual(lb["day_1"]["status"], "ok")
        self.assertEqual(lb["day_3"]["status"], "ok")
        self.assertEqual(lb["day_3"]["n_samples"], 2)
        self.assertAlmostEqual(lb["day_3"]["brier_score"], 0.0, places=6)
        self.assertEqual(lb["day_7"]["status"], "no_data")
        self.assertEqual(lb["day_14"]["status"], "no_data")

        # WN3 & HRDPS exact Brier scores on 2026-07-15 (perfect 0.0!).
        self.assertEqual(res["models"][MODEL_WN3]["overall"]["n_samples"], 2)
        self.assertAlmostEqual(res["models"][MODEL_WN3]["overall"]["brier_score"], 0.0, places=6)
        self.assertEqual(res["models"][MODEL_HRDPS]["overall"]["n_samples"], 2)
        self.assertAlmostEqual(res["models"][MODEL_HRDPS]["overall"]["brier_score"], 0.0, places=6)
        self.assertAlmostEqual(res["models"][MODEL_HRDPS]["continuous_metrics"]["clear_fraction_mae"], 0.035, places=6)

        # Ensure markdown formatting succeeds and has zero privacy leaks.
        md = format_backtest_markdown(res, forbidden_paths=self.forbidden_paths)
        self.assertIn("uncalibrated-withheld", md)
        self.assertIn("gefs_31_v4", md)
        self.assertIn("wn3_64_v4", md)
        self.assertIn("hrdps_2p5km_det", md)

    def test_sensitivity_sweep_and_cli_json_markdown(self) -> None:
        # Build a single marginal night:
        # - Home overcast (0/31 clear)
        # - Inland 11/31 clear (p ≈ 0.3548), minus whitbourne drive cost 0.1843 => u_diff ≈ 0.1706
        #   -> clears switch_hurdle 0.10 & 0.15 (drive), FAILS switch_hurdle 0.20 (abstain)!
        # - Cloud residual on inland clear members: T=10%, L=18%, M=0%, H=0% (residual = 0.08)
        #   -> max_union_residual=0.05 leaves members unresolved (abstain), 0.10/0.15 reconciles (drive)!
        with NLArchive(self.archive_dir) as arc:
            _put_gefs_night(
                arc,
                "2026-08-10",
                site_member_clouds={
                    "st-johns": _const_31(100.0, 100.0, 0.0, 0.0),
                    "whitbourne": _mixed_31(11, clear_tuple=(10.0, 18.0, 0.0, 0.0)),
                },
            )
            _put_goes_truth(arc, "2026-08-10", site_acm={"st-johns": 3, "whitbourne": 0})

        with NLArchive(self.archive_dir, read_only=True) as arc:
            sens = run_threshold_sensitivity(
                arc,
                start_date="2026-08-10",
                end_date="2026-08-10",
                pairs=["st-johns-vs-whitbourne"],
                forbidden_paths=self.forbidden_paths,
            )

        _assert_no_leaks(sens, self.forbidden_paths)
        self.assertEqual(sens["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

        # Residual sweep: 0.05 abstains; 0.10 and 0.15 drive!
        res_rows = {r["max_union_residual"]: r["models"][MODEL_GEFS] for r in sens["sweeps"]["max_union_residual"]}
        self.assertEqual(res_rows[0.05]["abstain_count"], 1)
        self.assertEqual(res_rows[0.10]["true_drive_win"], 1)
        self.assertEqual(res_rows[0.15]["true_drive_win"], 1)

        # Hurdle sweep: 0.10 & 0.15 drive; 0.20 abstains!
        hurdle_rows = {r["switch_hurdle"]: r["models"][MODEL_GEFS] for r in sens["sweeps"]["switch_hurdle"]}
        self.assertEqual(hurdle_rows[0.10]["true_drive_win"], 1)
        self.assertEqual(hurdle_rows[0.15]["true_drive_win"], 1)
        self.assertEqual(hurdle_rows[0.20]["abstain_count"], 1)

        # Weather threshold sweep carries all 3 pairs (0.75/0.05, 0.80/0.10, 0.70/0.05).
        wt_rows = sens["sweeps"]["weather_thresholds"]
        self.assertEqual(
            [(r["clear_min_fraction"], r["overcast_max_fraction"]) for r in wt_rows],
            [(0.75, 0.05), (0.80, 0.10), (0.70, 0.05)],
        )

        # CLI --json + --sensitivity
        buf_json = io.StringIO()
        with redirect_stdout(buf_json):
            rc = backtest_cli_main([
                "--archive-dir", str(self.archive_dir),
                "--start-date", "2026-08-10",
                "--end-date", "2026-08-10",
                "--pairs", "st-johns-vs-whitbourne",
                "--sensitivity",
                "--json",
            ])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf_json.getvalue())
        self.assertIn("sensitivity", parsed)
        _assert_no_leaks(parsed, self.forbidden_paths)

        # CLI Markdown + --sensitivity
        buf_md = io.StringIO()
        with redirect_stdout(buf_md):
            rc_md = backtest_cli_main([
                "--archive-dir", str(self.archive_dir),
                "--start-date", "2026-08-10",
                "--end-date", "2026-08-10",
                "--pairs", "st-johns-vs-whitbourne",
                "--sensitivity",
            ])
        self.assertEqual(rc_md, 0)
        md_out = buf_md.getvalue()
        self.assertIn("Threshold Sensitivity Sweep", md_out)
        self.assertNotIn(str(self.archive_dir), md_out)

    def test_default_three_pairs_and_season_mapping(self) -> None:
        self.assertEqual(
            [(p.home_site_id, p.inland_site_id) for p in DEFAULT_PAIRS],
            [
                ("st-johns", "whitbourne"),
                ("st-johns", "terra-nova"),
                ("corner-brook", "grand-falls"),
            ],
        )
        self.assertEqual(season_for_date("2026-12-01"), "winter_djf")
        self.assertEqual(season_for_date("2026-03-01"), "spring_mam")
        self.assertEqual(season_for_date("2026-06-01"), "summer_jja")
        self.assertEqual(season_for_date("2026-09-01"), "fall_son")

        # Empty archive still runs cleanly across all 3 default pairs with zero leaks.
        with NLArchive(self.archive_dir) as _:
            pass
        with NLArchive(self.archive_dir, read_only=True) as arc:
            res = run_backtest_with_archive(
                arc,
                start_date="2026-05-01",
                end_date="2026-05-02",
                forbidden_paths=self.forbidden_paths,
            )
        self.assertEqual(len(res["pairs"]), 3)
        self.assertEqual(res["models"][MODEL_GEFS]["payoff_matrix"]["forecast_unavailable_count"], 6)
        # 5 unique anchors (st-johns shared by 2 pairs) * 2 nights = 10 unique site-nights.
        self.assertEqual(res["truth_coverage"]["truth_unavailable_site_nights"], 10)
        _assert_no_leaks(res, self.forbidden_paths)

    def test_per_source_and_legacy_parity_strictly_read_only_local_guard(self) -> None:
        per_source_dir = Path(self.tmp.name) / "nl-archive-per-source"
        legacy_dir = Path(self.tmp.name) / "nl-archive-legacy"
        self._build_four_season_archive(per_source_dir, layout="per_source")
        self._build_four_season_archive(legacy_dir, layout="legacy")

        self.assertTrue((per_source_dir / "catalogs" / f"{GEFS_SOURCE_ID}.sqlite").is_file())
        self.assertTrue((legacy_dir / "catalog.sqlite").is_file())

        def _snapshot_tree(root: Path) -> set[str]:
            return {str(p.relative_to(root)) for p in root.rglob("*")}

        before_ps = _snapshot_tree(per_source_dir)
        before_leg = _snapshot_tree(legacy_dir)
        self.assertFalse(any(name.endswith(("-wal", "-shm", "-journal")) for name in before_ps))
        self.assertFalse(any(name.endswith(("-wal", "-shm", "-journal")) for name in before_leg))

        with local_guard():
            res_ps = run_backtest(
                archive_dir=per_source_dir,
                start_date="2026-01-15",
                end_date="2026-10-16",
                pairs=["st-johns-vs-whitbourne"],
                lead_days=(1, 3, 7, 14),
                include_nights=True,
            )
            res_leg = run_backtest(
                archive_dir=legacy_dir,
                start_date="2026-01-15",
                end_date="2026-10-16",
                pairs=["st-johns-vs-whitbourne"],
                lead_days=(1, 3, 7, 14),
                include_nights=True,
            )

        after_ps = _snapshot_tree(per_source_dir)
        after_leg = _snapshot_tree(legacy_dir)
        self.assertEqual(before_ps, after_ps, "Read-only per-source backtest must create zero sidecars")
        self.assertEqual(before_leg, after_leg, "Read-only legacy backtest must create zero sidecars")

        self.assertEqual(res_ps["models"], res_leg["models"])
        self.assertEqual(res_ps["truth_coverage"], res_leg["truth_coverage"])
        self.assertEqual(res_ps["nights"], res_leg["nights"])
        _assert_no_leaks(res_ps, (str(per_source_dir), str(self.tmp.name), "/Users/", "/tmp/"))
        _assert_no_leaks(res_leg, (str(legacy_dir), str(self.tmp.name), "/Users/", "/tmp/"))

    def test_privacy_rejects_per_source_sqlite_filenames(self) -> None:
        for leaked in (
            "catalogs/eccc-hrdps.sqlite",
            "catalogs/noaa-gefs-v12.sqlite-wal",
            "noaa-swpc-ovation.sqlite-shm",
            "catalog.sqlite.legacy-bak",
        ):
            with self.assertRaises(BacktestError) as ctx_obj:
                _assert_privacy_safe({"note": f"error in {leaked}"})
            self.assertEqual(ctx_obj.exception.code, "local_path_leaked")
            with self.assertRaises(BacktestError) as ctx_txt:
                _assert_text_privacy_safe(f"error in {leaked}")
            self.assertEqual(ctx_txt.exception.code, "local_path_leaked")


if __name__ == "__main__":
    unittest.main()
