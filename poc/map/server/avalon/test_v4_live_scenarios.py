"""Regression tests for matched directional V4 live scenarios (M6.5.2 / #842)."""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
import os
from pathlib import Path
import sqlite3
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from .event_index import EventIndex
from .observing_plan import PLAN_SCHEMA_VERSION, build_observing_plan
from .routes import register
from .site_viewing_direction import evaluate_sites_viewing_direction
from .v4_cloud_inputs import CLOUD_FIELDS
from .v4_live_adapter import build_live_v4_request
from .v4_live_scenarios import (
    M5_REPLAY_BASELINE_751,
    SCENARIOS_SCHEMA_VERSION,
    LiveScenarioError,
    build_matched_directional_scenarios,
    build_scenarios_from_retained_wn3,
    build_world_table_for_scenarios,
    compare_with_m5_replay,
    resolve_live_scenarios_payload,
)
from .wn3_refresh import (
    MEMBER_COUNT,
    MEMBER_LABELS,
    MEMBERS,
    WN3_REFRESH_SCHEMA_VERSION,
    CandidateSite,
)


RUN_UTC = "2026-12-22T18:00:00Z"
T17_UTC = "2026-12-23T11:00:00Z"  # Lead 17 (07:30 NST)
T18_UTC = "2026-12-23T12:00:00Z"  # Lead 18 (08:30 NST)
RECEIPT_UTC = "2026-12-23T03:36:28Z"
READINESS_UTC = "2026-12-23T01:34:24Z"
CUTOFF_UTC = "2026-12-23T04:00:00Z"
EXPIRES_UTC = "2026-12-30T03:22:10Z"
NEGATIVE_CUTOFF_UTC = "2026-12-23T21:00:00Z"
FAKE_REV = "a" * 64


def _make_live_request(
    *,
    plan_id: str = "plan-m652-test",
    sites: list[str] | None = None,
    cutoff_utc: str = CUTOFF_UTC,
    evidence_kind: str = "retained",
    plan_kind: str = "live",
    path_models: list[str] | None = None,
    now_utc: str = CUTOFF_UTC,
) -> dict:
    candidate_sites = sites or ["st-johns", "whitbourne"]
    raw_plan: dict = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_id": plan_id,
        "plan_kind": plan_kind,
        "replay_ref": None,
        "event": {
            "event_id": "evt-m652-001",
            "event_class": "planet",
            "target_id": "jupiter",
            "evidence_kind": evidence_kind,
            "provider": {
                "source_id": "horizons",
                "edition": "sim-1",
                "release_utc": RUN_UTC,
                "receipt_utc": RECEIPT_UTC,
                "expires_utc": EXPIRES_UTC,
                "content_sha256": FAKE_REV,
            },
        },
        "observer": {
            "origin_ref": {
                "kind": "public-site",
                "id": "st-johns",
                "label": "St. John's",
                "private_coordinates_redacted": True,
            },
            "candidate_site_ids": candidate_sites,
            "map_pin_ref": None,
            "display_timezone": "America/St_Johns",
        },
        "observing_mode": {
            "method": "visual",
            "timing_mode": "continuous",
            "minimum_continuous_seconds": 600,
            "scheduled_exposure_seconds": None,
            "band": "visible",
            "path_models": path_models or ["stationary", "advected", "advected-wide", "strips"],
        },
        "interval": {
            "start_utc": T17_UTC,
            "end_utc": T18_UTC,
            "display_timezone": "America/St_Johns",
        },
        "decision_cutoff": {"cutoff_utc": cutoff_utc},
        "constraints": {
            "setup_minutes": 15,
            "pack_up_minutes": 10,
            "cooldown_minutes": 0,
            "max_outbound_drive_seconds": 3600,
            "preferred_round_trip_drive_hours": 1,
            "return_deadline_utc": "2026-12-27T06:00:00Z",
            "darkness_preference": "astronomical",
            "min_horizon_clearance_deg": 0,
            "switch_hurdle": 0.15,
            "prices": {"drive": 0.08, "excess": 0, "wait": 0, "regret": 0},
            "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
        },
        "evidence_state": {
            "silent_fallback_permitted": False,
            "probability_claim_status": "uncalibrated-withheld",
        },
    }
    if plan_kind == "pinned-replay":
        raw_plan["replay_ref"] = {
            "issue": 739,
            "pin_id": "m5-replay-pin",
            "source_receipt_utc": RECEIPT_UTC,
            "expires_utc": EXPIRES_UTC,
            "explicit_selection": True,
        }
    plan = build_observing_plan(raw_plan, now_utc=now_utc)
    return build_live_v4_request(plan, now_utc=now_utc)


def _make_wn3_result(
    *,
    sites: tuple[str, ...] = ("st-johns", "whitbourne"),
    valid_times: tuple[str, ...] = (T17_UTC, T18_UTC),
    fill_fn=None,
    evidence_kind: str = "retained",
    status: str = "available",
    reason: str | None = None,
    release_utc: str | None = None,
    readiness_utc: str | None = READINESS_UTC,
    received_utc: str | None = RECEIPT_UTC,
    expires_utc: str | None = EXPIRES_UTC,
    units: dict[str, str | None] | None = None,
    revision: str = FAKE_REV,
    ensemble_mean_substituted: bool = False,
) -> dict:
    trajectories: dict[str, dict[str, dict[str, dict[str, float | None]]]] = {}
    member_gaps: list[dict] = []
    for m in MEMBERS:
        label = MEMBER_LABELS[m]
        s_map: dict[str, dict[str, dict[str, float | None]]] = {}
        for site_id in sites:
            f_map: dict[str, dict[str, float | None]] = {f: {} for f in CLOUD_FIELDS}
            for t in valid_times:
                vals = fill_fn(m, site_id, t) if fill_fn else (0.1, 0.1, 0.1, 0.2)
                for f, v in zip(CLOUD_FIELDS, vals, strict=True):
                    f_map[f][t] = v
                    if v is None:
                        member_gaps.append({
                            "member_id": m,
                            "member_label": label,
                            "site_id": site_id,
                            "field": f,
                            "valid_utc": t,
                            "reason": "dropped_frame",
                        })
            s_map[site_id] = f_map
        trajectories[label] = s_map

    return {
        "schema_version": WN3_REFRESH_SCHEMA_VERSION,
        "status": status,
        "reason": reason,
        "provider_id": "weathernext-3",
        "product_id": "wn3-ens-64",
        "evidence_kind": evidence_kind,
        "probability_claim_status": "uncalibrated-withheld",
        "silent_fallback_permitted": False,
        "ensemble_mean_substituted": ensemble_mean_substituted,
        "display_timezone": "America/St_Johns",
        "window": {
            "run_utc": RUN_UTC,
            "valid_start_utc": valid_times[0],
            "valid_end_utc": valid_times[-1],
            "valid_times_utc": list(valid_times),
            "decision_cutoff_utc": CUTOFF_UTC,
        },
        "units": units if units is not None else {f: "1" for f in CLOUD_FIELDS},
        "member_identity": {
            "expected_member_count": MEMBER_COUNT,
            "expected_member_ids": list(MEMBERS),
            "expected_member_labels": list(MEMBER_LABELS),
            "member_gaps": member_gaps,
        },
        "trajectories": trajectories,
        "provenance": {
            "source": "weathernext-3",
            "revision": revision,
            "release_utc": release_utc,
            "readiness_utc": readiness_utc,
            "received_utc": received_utc,
            "expires_utc": expires_utc,
        },
    }


def _make_site_vd_input(
    site_id: str,
    *,
    access_status: str = "verified_open",
    access_disposition: str = "eligible",
    terrain_alt_deg: float = 2.0,
    terrain_complete: bool = True,
    terrain_sectors: list[dict] | None = None,
    buildings: list[dict] | None = None,
    target_az_start: float = 180.0,
    target_az_end: float = 180.0,
    target_alt_start: float = 35.0,
    target_alt_end: float = 35.0,
    start_utc: str = T17_UTC,
    end_utc: str = T18_UTC,
    cutoff_utc: str = CUTOFF_UTC,
    evidence_kind: str = "simulation",
) -> dict:
    sectors = terrain_sectors if terrain_sectors is not None else [
        {"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": terrain_alt_deg, "margin_deg": 0.5}
    ]
    return {
        "site_id": site_id,
        "label": site_id,
        "access_status": access_status,
        "access_disposition": access_disposition,
        "access_reasons": [] if access_status == "verified_open" else ["site_closed_fixture"],
        "track": [
            {"utc": start_utc, "azimuth_deg": target_az_start, "altitude_deg": target_alt_start},
            {"utc": end_utc, "azimuth_deg": target_az_end, "altitude_deg": target_alt_end},
        ],
        "terrain": {
            "site_id": site_id,
            "source": "dem-sim-v1",
            "edition": "synthetic-v1",
            "product": "dem-horizon",
            "evidence_kind": evidence_kind,
            "release_utc": RUN_UTC,
            "received_utc": RECEIPT_UTC,
            "expires_utc": EXPIRES_UTC,
            "vertical_datum": "CGVD2013",
            "sector_width_deg": 360.0,
            "resolution_m": 20.0,
            "complete": terrain_complete,
            "sectors": sectors,
        },
        "buildings": {
            "site_id": site_id,
            "source": "bld-sim-v1",
            "edition": "synthetic-v1",
            "evidence_kind": evidence_kind,
            "release_utc": RUN_UTC,
            "received_utc": RECEIPT_UTC,
            "expires_utc": EXPIRES_UTC,
            "vertical_datum": "CGVD2013",
            "covered": True,
            "obstacles": buildings or [],
        },
        "lighting": {
            "site_id": site_id,
            "source": "light-sim-v1",
            "edition": "synthetic-v1",
            "product": "daily",
            "units": "nW cm^-2 sr^-1",
            "date": "2026-12-22",
            "evidence_kind": evidence_kind,
            "release_utc": RUN_UTC,
            "received_utc": RECEIPT_UTC,
            "expires_utc": EXPIRES_UTC,
            "sectors": [{
                "azimuth_min_deg": 0.0,
                "azimuth_max_deg": 360.0,
                "radiance": 1.0,
                "local_glare": "none",
                "snow_flag": "snow_free",
                "lunar_flag": "none",
            }],
        },
    }


def _make_viewing_direction(
    site_inputs: list[dict],
    *,
    cutoff_utc: str = CUTOFF_UTC,
    evidence_kind: str = "simulation",
) -> dict:
    return evaluate_sites_viewing_direction({
        "decision_cutoff_utc": cutoff_utc,
        "as_of_utc": cutoff_utc,
        "event_id": "evt-m652-001",
        "target": "jupiter",
        "event_interval": {"start_utc": T17_UTC, "end_utc": T18_UTC},
        "evidence_kind": evidence_kind,
        "min_clearance_deg": 0.0,
        "sites": site_inputs,
    })


class TestV4LiveScenarios(unittest.TestCase):
    def test_reproduces_751_paired_coverage_on_deterministic_fixture(self):
        """Reproduce exact #751 paired counts: 116/128 STJ, 106/128 WTB, 36/64 paired, 28/64 missing."""
        # Make exact union violations on:
        # - STJ: members 0..5 at both hours = 12 impossible frames -> 116/128 eligible
        # - WTB: members 0..5 at T17 (6) + members 6..21 at T17 (16) = 22 impossible frames -> 106/128 eligible
        # Wait: union of affected members = {0..5} U {6..21} = 22? We want 28 paired missing!
        # Let STJ fail members 0..5 at both hours (12 frames, 6 members)
        # and WTB fail members 6..27 at T17 (22 frames, 22 members).
        # Total incompatible: 12 + 22 = 34. Paired missing: 6 + 22 = 28. Paired complete: 36!
        def fill_751(m: int, site_id: str, t_utc: str):
            if site_id == "st-johns" and 0 <= m < 6:
                return (0.8, 0.8, 0.8, 0.2)  # impossible: max(0.8) > 0.2
            if site_id == "whitbourne" and 6 <= m < 28 and t_utc == T17_UTC:
                return (0.1, 0.1, 0.1, 0.9)  # impossible: 0.9 > 0.3
            return (0.4, 0.4, 0.4, 0.6)      # compatible non-trivial overlap

        req = _make_live_request(plan_kind="pinned-replay")
        wn3 = _make_wn3_result(fill_fn=fill_751, evidence_kind="retained")
        vd = _make_viewing_direction([
            _make_site_vd_input("st-johns"),
            _make_site_vd_input("whitbourne"),
        ])

        result = build_matched_directional_scenarios(req, wn3, vd, assume_cell_union=True)
        cov = result["coverage"]
        self.assertEqual(result["schema_version"], SCENARIOS_SCHEMA_VERSION)
        self.assertEqual(cov["frames"]["total"], 256)
        self.assertEqual(cov["frames"]["eligible"], 222)
        self.assertEqual(cov["frames"]["impossible"], 34)
        self.assertEqual(cov["frames"]["missing"], 0)
        self.assertEqual(cov["eligible_by_site"], {"st-johns": 116, "whitbourne": 106})
        self.assertEqual(cov["paired_complete_members"], 36)
        self.assertEqual(cov["paired_missing_members"], 28)
        self.assertEqual(cov["paired_input_mass"]["exact"], "9/16")
        self.assertEqual(cov["paired_missing_mass"]["exact"], "7/16")
        self.assertEqual(cov["total_mass"]["exact"], "1/1")
        self.assertTrue(cov["mass_conservation_ok"])
        self.assertFalse(cov["renormalization_applied"])
        self.assertFalse(result["ensemble_mean_substituted"])
        self.assertFalse(result["silent_fallback_permitted"])
        self.assertEqual(result["probability_claim_status"], "uncalibrated-withheld")
        self.assertEqual(result["display_timezone"], "America/St_Johns")
        # December UTC-3:30 check (11:00Z -> 07:30 NST).
        self.assertEqual(result["weather_provenance"]["valid_times_local"][0]["iso"], "2026-12-23T07:30:00-03:30")
        self.assertEqual(result["weather_provenance"]["valid_times_local"][0]["zone"], "NST")

        parity = compare_with_m5_replay(result)
        self.assertTrue(parity["exact_parity"])
        self.assertEqual(parity["paired_complete_members_delta"], 0)
        self.assertEqual(parity["paired_missing_members_delta"], 0)

        # Bridge to v4_worlds preserves exact missing mass as Unknown tokens.
        joint = build_world_table_for_scenarios(result)
        self.assertEqual(joint.unknown_weight(), Fraction(28, 64))

    def test_reproduces_751_on_local_immutable_m5_sqlite_if_present(self):
        """Verify exact #751 parity directly against local read-only m5-wn3.sqlite when available."""
        db_path = Path.home() / ".local/state/advancedWeather/m5-wn3.sqlite"
        if not db_path.exists():
            self.skipTest("Local m5-wn3.sqlite archive not present.")

        stat_before = db_path.stat()
        with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            rows = db.execute("SELECT revision, run, metadata FROM snapshots").fetchall()
            full_pin = None
            for rev, run, meta_raw in rows:
                meta = json.loads(meta_raw)
                leads = [
                    r[0]
                    for r in db.execute(
                        "SELECT DISTINCT samples.lead FROM snapshot_bands "
                        "JOIN samples ON samples.band = snapshot_bands.band "
                        "WHERE snapshot_bands.revision = ? ORDER BY samples.lead",
                        (rev,),
                    ).fetchall()
                ]
                if len(leads) == 360:
                    receipt = db.execute(
                        "SELECT MAX(bands.receipt) FROM snapshot_bands "
                        "JOIN bands ON bands.id = snapshot_bands.band "
                        "WHERE snapshot_bands.revision = ?",
                        (rev,),
                    ).fetchone()[0]
                    full_pin = (rev, run, meta, receipt)
                    break

        self.assertIsNotNone(full_pin, "Expected one complete 360-lead pin in m5-wn3.sqlite.")
        rev, run, meta, receipt = full_pin
        expires_dt = datetime.fromisoformat(meta["expires"])
        if expires_dt <= datetime.now(timezone.utc):
            self.skipTest("Local m5-wn3.sqlite pin expired.")

        run_dt = datetime.fromisoformat(run)
        start_utc = (run_dt + timedelta(hours=17)).isoformat().replace("+00:00", "Z")
        end_utc = (run_dt + timedelta(hours=18)).isoformat().replace("+00:00", "Z")
        receipt_utc = datetime.fromisoformat(receipt).isoformat().replace("+00:00", "Z")
        sites = tuple(CandidateSite(c["alias"], c["id"]) for c in meta["cells"])

        req = _make_live_request(
            plan_kind="pinned-replay",
            sites=[s.site_id for s in sites],
            cutoff_utc=receipt_utc,
            now_utc=receipt_utc,
        )
        vd = _make_viewing_direction(
            [_make_site_vd_input(s.site_id, start_utc=start_utc, end_utc=end_utc, cutoff_utc=receipt_utc) for s in sites],
            cutoff_utc=receipt_utc,
        )
        result = build_scenarios_from_retained_wn3(
            db_path,
            live_request=req,
            run_utc=run_dt.isoformat().replace("+00:00", "Z"),
            revision=rev,
            sites=sites,
            valid_start_utc=start_utc,
            valid_end_utc=end_utc,
            decision_cutoff_utc=receipt_utc,
            viewing_direction=vd,
            cloud_reconciliation="exact",
            now_utc=receipt_utc,
        )
        parity = compare_with_m5_replay(result, baseline=M5_REPLAY_BASELINE_751)
        self.assertTrue(parity["exact_parity"], f"Parity mismatch: {parity}")
        self.assertEqual(result["coverage"]["eligible_by_site"], {"st-johns": 116, "whitbourne": 106})
        self.assertEqual(result["coverage"]["frames"]["eligible"], 222)
        self.assertEqual(result["coverage"]["frames"]["impossible"], 34)
        self.assertEqual(result["coverage"]["paired_complete_members"], 36)
        self.assertEqual(result["coverage"]["paired_missing_members"], 28)

        # Negative cutoff before receipt must yield zero eligible frames.
        early_req = _make_live_request(
            plan_kind="pinned-replay",
            sites=[s.site_id for s in sites],
            cutoff_utc=run_dt.isoformat().replace("+00:00", "Z"),
            now_utc=run_dt.isoformat().replace("+00:00", "Z"),
        )
        early = build_scenarios_from_retained_wn3(
            db_path,
            live_request=early_req,
            run_utc=run_dt.isoformat().replace("+00:00", "Z"),
            revision=rev,
            sites=sites,
            valid_start_utc=start_utc,
            valid_end_utc=end_utc,
            decision_cutoff_utc=run_dt.isoformat().replace("+00:00", "Z"),
            now_utc=run_dt.isoformat().replace("+00:00", "Z"),
        )
        self.assertEqual(early["coverage"]["frames"]["eligible"], 0)
        self.assertEqual(early["coverage"]["paired_missing_mass"]["exact"], "1/1")
        self.assertEqual(early["status"], "unavailable")

        # Verify immutable store metadata unchanged and no private DB path leaked.
        stat_after = db_path.stat()
        self.assertEqual((stat_before.st_ino, stat_before.st_size, stat_before.st_mtime_ns),
                         (stat_after.st_ino, stat_after.st_size, stat_after.st_mtime_ns))
        serialized = json.dumps(result)
        self.assertNotIn(str(db_path), serialized)
        self.assertNotIn("m5-wn3.sqlite", serialized)

    def test_dropped_and_corrupted_hard_worlds_never_improve_score(self):
        """Anti-inflation proof: dropping or corrupting 1 or 10 hard cloudy frames retains missing mass."""
        # Baseline: members 0..39 clear (total=0.0, clear=1.0), members 40..63 hard cloudy (total=1.0, clear=0.0).
        def base_fill(m: int, site_id: str, t_utc: str):
            if m < 40:
                return (0.0, 0.0, 0.0, 0.0)
            return (1.0, 0.0, 0.0, 1.0)

        def drop_fill(dropped: set[int], corrupt: set[int]):
            def fn(m: int, site_id: str, t_utc: str):
                if site_id == "st-johns" and t_utc == T17_UTC:
                    if m in dropped:
                        return (None, 0.0, 0.0, 1.0)
                    if m in corrupt:
                        return (0.8, 0.8, 0.8, 0.1)  # impossible exact-union
                return base_fill(m, site_id, t_utc)
            return fn

        req = _make_live_request()
        vd = _make_viewing_direction([_make_site_vd_input("st-johns"), _make_site_vd_input("whitbourne")])

        base = build_matched_directional_scenarios(req, _make_wn3_result(fill_fn=base_fill), vd)
        base_stj = base["sites"]["st-johns"]["weather_coverage"]
        base_lo = Fraction(base_stj["score_bounds"]["lower_exact"])
        base_hi = Fraction(base_stj["score_bounds"]["upper_exact"])
        self.assertEqual(base_lo, Fraction(40, 64))
        self.assertEqual(base_hi, Fraction(40, 64))
        self.assertEqual(base_stj["missing_mass"]["exact"], "0/1")

        # Drop 1 hard cloudy frame (member 40), then 10 (members 40..49).
        prev_lo, prev_hi = base_lo, base_hi
        for count in (1, 10):
            dropped = set(range(40, 40 + count))
            res = build_matched_directional_scenarios(req, _make_wn3_result(fill_fn=drop_fill(dropped, set())), vd)
            stj = res["sites"]["st-johns"]["weather_coverage"]
            lo = Fraction(stj["score_bounds"]["lower_exact"])
            hi = Fraction(stj["score_bounds"]["upper_exact"])
            miss = Fraction(stj["missing_mass"]["exact"])
            pres = Fraction(stj["present_mass"]["exact"])
            self.assertEqual(miss, Fraction(count, 64))
            self.assertEqual(pres + miss, Fraction(1))
            self.assertFalse(stj["renormalization_applied"])
            # Crucially: guaranteed score NEVER rises above 40/64 (would be 40/63 or 40/54 if renormalized!).
            self.assertLessEqual(lo, prev_lo)
            self.assertGreaterEqual(hi, prev_hi)
            self.assertEqual(lo, Fraction(40, 64))
            # Paired comparison A-B lower bound never increases when hard world at A is dropped.
            pair_lo = Fraction(res["paired_comparisons"][0]["combined_difference_bounds"]["lower_exact"])
            self.assertLessEqual(pair_lo, Fraction(0))
            prev_lo, prev_hi = lo, hi

        # Corrupt 10 hard cloudy frames into incompatible exact-union values.
        corrupt_res = build_matched_directional_scenarios(
            req, _make_wn3_result(fill_fn=drop_fill(set(), set(range(50, 60)))), vd
        )
        c_stj = corrupt_res["sites"]["st-johns"]["weather_coverage"]
        self.assertEqual(Fraction(c_stj["missing_mass"]["exact"]), Fraction(10, 64))
        self.assertLessEqual(Fraction(c_stj["score_bounds"]["lower_exact"]), base_lo)
        self.assertGreaterEqual(Fraction(c_stj["score_bounds"]["upper_exact"]), base_hi)

        # Drop 1 clear frame -> lower bound strictly decreases!
        clear_drop = build_matched_directional_scenarios(req, _make_wn3_result(fill_fn=drop_fill({0}, set())), vd)
        cd_stj = clear_drop["sites"]["st-johns"]["weather_coverage"]
        self.assertEqual(Fraction(cd_stj["missing_mass"]["exact"]), Fraction(1, 64))
        self.assertLess(Fraction(cd_stj["score_bounds"]["lower_exact"]), base_lo)
        self.assertEqual(Fraction(cd_stj["score_bounds"]["upper_exact"]), base_hi)

    def test_overlap_extremes_and_assume_cell_union_flag(self):
        """Carry exact 8-mask overlap vertices and refuse overlap laws when assume_cell_union=False."""
        req = _make_live_request()
        wn3 = _make_wn3_result(fill_fn=lambda m, s, t: (0.4, 0.4, 0.4, 0.6))
        vd = _make_viewing_direction([_make_site_vd_input("st-johns"), _make_site_vd_input("whitbourne")])

        # Probe weights favoring high-only (mask 4) over triple-overlap (mask 7) expose non-degenerate spread.
        probe = (1, 0, Fraction(1, 2), 0, Fraction(3, 4), 0, Fraction(1, 4), 0)
        res = build_matched_directional_scenarios(req, wn3, vd, overlap_probe_scores=probe)
        frame0 = res["frames"][0]
        self.assertEqual(frame0["weather_status"], "eligible")
        self.assertEqual(frame0["clear_fraction_exact"], "2/5")
        self.assertGreater(frame0["overlap"]["vertex_count"], 1)
        self.assertLess(frame0["overlap"]["probe_bounds"]["lower"], frame0["overlap"]["probe_bounds"]["upper"])
        self.assertFalse(frame0["overlap"]["probe_bounds"]["calibrated"])

        disabled = build_matched_directional_scenarios(req, wn3, vd, assume_cell_union=False)
        self.assertEqual(disabled["coverage"]["frames"]["unsupported"], 256)
        self.assertEqual(disabled["coverage"]["frames"]["eligible"], 0)
        self.assertEqual(disabled["coverage"]["paired_missing_mass"]["exact"], "1/1")
        self.assertEqual(disabled["path_hypotheses"], {})
        self.assertEqual(disabled["status"], "partial")

    def test_path_hypotheses_and_subhourly_timing_uncertainty(self):
        """All four path models run coherently across sites and mark out-of-bracket offsets unknown."""
        req = _make_live_request()
        wn3 = _make_wn3_result(fill_fn=lambda m, s, t: (0.2, 0.2, 0.1, 0.4))
        vd = _make_viewing_direction([_make_site_vd_input("st-johns"), _make_site_vd_input("whitbourne")])

        res = build_matched_directional_scenarios(
            req, wn3, vd, seed=42, replicates=2, timing_offsets_seconds=(-600, 0, 600), subhourly_window_seconds=600
        )
        hyps = res["path_hypotheses"]
        self.assertEqual(set(hyps.keys()), {"stationary", "advected", "advected-wide", "strips"})
        for model_id, h in hyps.items():
            self.assertTrue(h["paired_member_identity_preserved"], model_id)
            self.assertEqual(h["draw_count"], 128, model_id)
            self.assertEqual(h["paired_mass"]["total"]["exact"], "1/1", model_id)
            # -600s starts before T17_UTC -> MUST be explicitly marked unknown (never extrapolated).
            self.assertEqual(h["by_timing_offset_counts"]["-600s"]["unknown"], 256, model_id)
            # 0s and +600s lie strictly within [T17, T18] -> resolved as pass/fail (zero unknown).
            self.assertEqual(h["by_timing_offset_counts"]["+0s"]["unknown"], 0, model_id)
            self.assertEqual(h["by_timing_offset_counts"]["+600s"]["unknown"], 0, model_id)

    def test_directional_obstructions_terrain_gap_and_access_preservation(self):
        """Propagate #840 ridge/building/below_horizon obstructions, terrain gaps, and access_status."""
        req = _make_live_request(sites=["ridge-site", "bld-site", "horizon-site", "gap-site", "closed-site"])
        wn3 = _make_wn3_result(
            sites=("ridge-site", "bld-site", "horizon-site", "gap-site", "closed-site"),
            fill_fn=lambda m, s, t: (0.0, 0.0, 0.0, 0.0),  # 100% clear skies everywhere
        )
        vd = _make_viewing_direction([
            # Ridge at 45 deg blocks target at 35 deg.
            _make_site_vd_input("ridge-site", terrain_alt_deg=45.0, target_alt_start=35.0, target_alt_end=35.0),
            # Building obstacle at 50 deg blocks target at 35 deg.
            _make_site_vd_input(
                "bld-site",
                terrain_alt_deg=2.0,
                buildings=[{
                    "obstacle_id": "tower-1",
                    "kind": "tower",
                    "azimuth_min_deg": 170.0,
                    "azimuth_max_deg": 190.0,
                    "elevation_deg": 50.0,
                    "margin_deg": 0.0,
                    "vertical_datum": "CGVD2013",
                }],
            ),
            # Target below astronomical horizon (-5 deg).
            _make_site_vd_input("horizon-site", terrain_alt_deg=0.0, target_alt_start=-5.0, target_alt_end=-5.0),
            # Incomplete terrain creates unknown terrain gap -> unresolved mass (never clear!).
            _make_site_vd_input("gap-site", terrain_complete=False, terrain_sectors=[]),
            # Clear sky & terrain, but access closed -> access_status MUST stay "closed".
            _make_site_vd_input("closed-site", access_status="closed", access_disposition="excluded"),
        ])

        res = build_matched_directional_scenarios(req, wn3, vd)
        ridge = res["sites"]["ridge-site"]
        self.assertEqual(ridge["combined_directional"]["score_bounds"]["lower"], 0.0)
        self.assertEqual(ridge["combined_directional"]["score_bounds"]["upper"], 0.0)
        self.assertIn("terrain_ridge", ridge["combined_directional"]["directional_hours"][T17_UTC]["obstruction_causes"])

        bld = res["sites"]["bld-site"]
        self.assertEqual(bld["combined_directional"]["score_bounds"]["upper"], 0.0)
        self.assertIn("building_obstacle", bld["combined_directional"]["directional_hours"][T17_UTC]["obstruction_causes"])

        horiz = res["sites"]["horizon-site"]
        self.assertEqual(horiz["combined_directional"]["score_bounds"]["upper"], 0.0)
        self.assertIn("below_horizon", horiz["combined_directional"]["directional_hours"][T17_UTC]["obstruction_causes"])

        gap = res["sites"]["gap-site"]
        self.assertTrue(gap["combined_directional"]["directional_hours"][T17_UTC]["has_terrain_gap"])
        self.assertEqual(gap["combined_directional"]["score_bounds"]["lower"], 0.0)
        self.assertEqual(gap["combined_directional"]["score_bounds"]["upper"], 1.0)
        self.assertEqual(gap["combined_directional"]["missing_mass"]["exact"], "1/1")

        closed = res["sites"]["closed-site"]
        self.assertEqual(closed["access_status"], "closed")
        self.assertEqual(closed["access_disposition"], "excluded")
        self.assertTrue(closed["darkness_cannot_prove_access"])

    def test_negative_missing_stale_expired_late_and_privacy_guards(self):
        """ADR 0001/0002 negative cases: zero silent fallback, strict cutoff, privacy, and no mean substitution."""
        req = _make_live_request(cutoff_utc=CUTOFF_UTC, now_utc=CUTOFF_UTC, evidence_kind="provider")
        vd_ok = _make_viewing_direction([_make_site_vd_input("st-johns"), _make_site_vd_input("whitbourne")],
                                        cutoff_utc=CUTOFF_UTC)

        # Missing WN3 trajectories -> unavailable, missing_mass=1, no demo fallback.
        missing_wn3 = build_matched_directional_scenarios(req, None, vd_ok)
        self.assertEqual(missing_wn3["status"], "unavailable")
        self.assertEqual(missing_wn3["coverage"]["paired_missing_mass"]["exact"], "1/1")
        self.assertFalse(missing_wn3["demo_fallback_used"])
        self.assertFalse(missing_wn3["silent_fallback_permitted"])

        # Missing viewing direction -> partial, combined missing_mass=1.
        wn3_ok = _make_wn3_result(evidence_kind="provider")
        missing_vd = build_matched_directional_scenarios(req, wn3_ok, None)
        self.assertEqual(missing_vd["status"], "partial")
        self.assertEqual(missing_vd["coverage"]["combined_missing_mass"]["exact"], "1/1")

        # Late receipt after decision cutoff -> excluded!
        late_receipt = _make_wn3_result(evidence_kind="provider", received_utc="2026-12-23T05:00:00Z")
        res_late = build_matched_directional_scenarios(req, late_receipt, vd_ok)
        self.assertEqual(res_late["status"], "unavailable")
        self.assertEqual(res_late["coverage"]["frames"]["eligible"], 0)
        self.assertTrue(any(g["code"] == "receipt_after_cutoff" for g in res_late["gaps"]))

        # Late release after decision cutoff -> excluded!
        late_release = _make_wn3_result(evidence_kind="provider", release_utc="2026-12-23T05:00:00Z")
        res_rel = build_matched_directional_scenarios(req, late_release, vd_ok)
        self.assertEqual(res_rel["status"], "unavailable")
        self.assertTrue(any(g["code"] == "release_after_cutoff" for g in res_rel["gaps"]))

        # Expired snapshot -> expired status, zero eligible frames.
        expired = _make_wn3_result(evidence_kind="provider", expires_utc="2026-12-23T03:00:00Z")
        res_exp = build_matched_directional_scenarios(req, expired, vd_ok)
        self.assertEqual(res_exp["status"], "expired")
        self.assertEqual(res_exp["coverage"]["frames"]["eligible"], 0)

        # Incompatible units ("%" instead of "1") -> zero eligible frames.
        bad_units = _make_wn3_result(evidence_kind="provider", units={f: "%" for f in CLOUD_FIELDS})
        res_units = build_matched_directional_scenarios(req, bad_units, vd_ok)
        self.assertEqual(res_units["coverage"]["frames"]["eligible"], 0)
        self.assertTrue(any(g["code"] == "incompatible_unit" for g in res_units["gaps"]))

        # Simulation weather disallowed on provider live plan.
        sim_wn3 = _make_wn3_result(evidence_kind="simulation")
        res_sim = build_matched_directional_scenarios(req, sim_wn3, vd_ok)
        self.assertEqual(res_sim["status"], "unavailable")
        self.assertTrue(any(g["code"] == "simulation_disallowed_for_non_simulation_plan" for g in res_sim["gaps"]))

        # Late viewing direction cutoff excluded.
        vd_late = _make_viewing_direction([_make_site_vd_input("st-johns"), _make_site_vd_input("whitbourne")],
                                          cutoff_utc="2026-12-23T05:00:00Z")
        res_vd_late = build_matched_directional_scenarios(req, wn3_ok, vd_late)
        self.assertEqual(res_vd_late["viewing_direction_provenance"]["reason"], "viewing_cutoff_after_decision_cutoff")
        self.assertEqual(res_vd_late["coverage"]["combined_missing_mass"]["exact"], "1/1")

        # Ensemble mean substitution rejected immediately.
        mean_wn3 = _make_wn3_result(evidence_kind="provider", ensemble_mean_substituted=True)
        with self.assertRaises(LiveScenarioError) as ctx:
            build_matched_directional_scenarios(req, mean_wn3, vd_ok)
        self.assertEqual(ctx.exception.code, "ensemble_mean_forbidden")

        # Private coordinate keys and uncalibrated probability claim keys rejected.
        with self.assertRaises(LiveScenarioError) as ctx:
            resolve_live_scenarios_payload({"live_request": req, "latitude": 47.56})
        self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        with self.assertRaises(LiveScenarioError) as ctx:
            resolve_live_scenarios_payload({"live_request": req, "success_probability": 0.9})
        self.assertEqual(ctx.exception.code, "uncalibrated_probability_forbidden")

    def test_loopback_route_contract(self):
        """POST /avalon/v4/live-scenarios returns no-store JSON and rejects bad/cross-origin inputs."""
        app = FastAPI()
        app.state.event_index = EventIndex()
        register(app)
        req = _make_live_request(plan_kind="pinned-replay")
        wn3 = _make_wn3_result()
        vd = _make_viewing_direction([_make_site_vd_input("st-johns"), _make_site_vd_input("whitbourne")])
        payload = {"live_request": req, "wn3_result": wn3, "viewing_direction": vd}

        with TestClient(app) as client:
            ok = client.post("/avalon/v4/live-scenarios", json=payload)
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.headers.get("cache-control"), "no-store")
            body = ok.json()
            self.assertEqual(body["schema_version"], SCENARIOS_SCHEMA_VERSION)
            self.assertEqual(body["coverage"]["paired_complete_members"], 64)

            dup = client.post(
                "/avalon/v4/live-scenarios",
                content=b'{"live_request":{},"live_request":{}}',
                headers={"content-type": "application/json"},
            )
            self.assertEqual(dup.status_code, 400)

            xorg = client.post(
                "/avalon/v4/live-scenarios",
                json=payload,
                headers={"origin": "https://example.invalid"},
            )
            self.assertEqual(xorg.status_code, 403)

    def test_cloud_reconciliation_envelope_and_exact_policies(self):
        """Envelope mode reconciles small residuals soundly while rejecting gross violations."""
        def fill_mixed(m: int, site_id: str, t_utc: str):
            if m < 20:
                # Clear-sky small positive residual (total_above_sum_layers = 0.0060).
                return (0.0, 0.0007, 0.0, 0.0067)
            if m < 40:
                # Small negative residual (total_below_max_layer = 0.0200).
                return (0.05, 0.02, 0.0, 0.03)
            if m < 44:
                # Gross violation (> 0.10): must remain impossible under both policies.
                return (0.0, 0.0, 0.0, 0.25)
            # Exact feasible frame.
            return (0.2, 0.2, 0.1, 0.4)

        req = _make_live_request(plan_kind="pinned-replay")
        wn3 = _make_wn3_result(fill_fn=fill_mixed, evidence_kind="retained")
        vd = _make_viewing_direction([
            _make_site_vd_input("st-johns"),
            _make_site_vd_input("whitbourne"),
        ])

        env = build_matched_directional_scenarios(req, wn3, vd)
        self.assertEqual(env["cloud_reconciliation_policy"], "envelope")
        self.assertEqual(env["coverage"]["cloud_reconciliation_policy"], "envelope")
        self.assertEqual(env["max_union_residual"]["exact"], "1/10")
        # 60 eligible members * 2 sites * 2 hours = 240 eligible; 40 reconciled members * 4 = 160 reconciled.
        self.assertEqual(env["reconciled_frames_count"], 160)
        self.assertEqual(env["coverage"]["reconciled_frames_count"], 160)
        self.assertEqual(env["coverage"]["frames"]["eligible"], 240)
        self.assertEqual(env["coverage"]["frames"]["reconciled"], 160)
        self.assertEqual(env["coverage"]["frames"]["impossible"], 16)
        self.assertEqual(env["coverage"]["paired_complete_members"], 60)
        self.assertEqual(env["coverage"]["paired_missing_members"], 4)
        self.assertFalse(env["coverage"]["renormalization_applied"])

        by_member = {(f["member_id"], f["site_id"], f["valid_utc"]): f for f in env["frames"]}
        f_above = by_member[(0, "st-johns", T17_UTC)]
        self.assertEqual(f_above["weather_status"], "eligible")
        self.assertEqual(f_above["reconciliation_mode"], "envelope")
        self.assertEqual(f_above["reconciliation_violation_kind"], "total_above_sum_layers")
        self.assertEqual(f_above["reconciliation_residual_exact"], "3/500")
        self.assertIsNone(f_above["clear_fraction_exact"])
        self.assertEqual(f_above["weather_bounds"]["lower_exact"], "9933/10000")
        self.assertEqual(f_above["weather_bounds"]["upper_exact"], "9993/10000")
        self.assertTrue(f_above["overlap"]["reconciled"])

        f_below = by_member[(20, "st-johns", T17_UTC)]
        self.assertEqual(f_below["weather_status"], "eligible")
        self.assertEqual(f_below["reconciliation_mode"], "envelope")
        self.assertEqual(f_below["reconciliation_violation_kind"], "total_below_max_layer")
        self.assertEqual(f_below["reconciliation_residual_exact"], "1/50")
        self.assertIsNone(f_below["clear_fraction_exact"])

        f_gross = by_member[(40, "st-johns", T17_UTC)]
        self.assertEqual(f_gross["weather_status"], "impossible")
        self.assertEqual(f_gross["reconciliation_mode"], "envelope")
        self.assertEqual(f_gross["reconciliation_residual_exact"], "1/4")
        self.assertIsNone(f_gross["overlap"])

        f_exact = by_member[(50, "st-johns", T17_UTC)]
        self.assertEqual(f_exact["weather_status"], "eligible")
        self.assertEqual(f_exact["reconciliation_mode"], "exact")
        self.assertEqual(f_exact["reconciliation_residual_exact"], "0/1")
        self.assertEqual(f_exact["clear_fraction_exact"], "3/5")
        self.assertFalse(f_exact["overlap"]["reconciled"])

        # Reconciled interval uncertainty propagates as Unknown domains, never point collapse:
        # 4 gross missing + 20 reconciled (above) + 20 reconciled (below) = 44/64 = 11/16.
        joint = build_world_table_for_scenarios(env)
        self.assertEqual(joint.unknown_weight(), Fraction(44, 64))
        domains = dict(joint._domains)
        self.assertEqual(
            domains[f"unk:{MEMBER_LABELS[0]}:st-johns"],
            (Fraction(9933, 10000), Fraction(9993, 10000)),
        )
        self.assertNotIn(f"unk:{MEMBER_LABELS[50]}:st-johns", domains)

        # Exact policy rejects all 40 non-exact members (160 frames) plus the 4 gross members (16 frames).
        exact = build_matched_directional_scenarios(req, wn3, vd, cloud_reconciliation="exact")
        self.assertEqual(exact["cloud_reconciliation_policy"], "exact")
        self.assertEqual(exact["reconciled_frames_count"], 0)
        self.assertEqual(exact["coverage"]["frames"]["eligible"], 80)
        self.assertEqual(exact["coverage"]["frames"]["reconciled"], 0)
        self.assertEqual(exact["coverage"]["frames"]["impossible"], 176)
        self.assertEqual(exact["coverage"]["paired_complete_members"], 20)
        self.assertEqual(exact["coverage"]["paired_missing_members"], 44)

        # Invalid reconciliation policy or residual cap rejected via envelope API.
        with self.assertRaises(LiveScenarioError) as ctx:
            resolve_live_scenarios_payload({
                "live_request": req,
                "wn3_result": wn3,
                "cloud_reconciliation": "clip",
            })
        self.assertEqual(ctx.exception.code, "invalid_cloud_reconciliation")
        for bad_cap in (-0.1, 1.1, True, "0.1"):
            with self.subTest(bad_cap=bad_cap), self.assertRaises(LiveScenarioError) as ctx:
                resolve_live_scenarios_payload({
                    "live_request": req,
                    "wn3_result": wn3,
                    "max_union_residual": bad_cap,
                })
            self.assertEqual(ctx.exception.code, "invalid_max_union_residual")

    def test_envelope_reconciliation_recovers_clear_nights_on_m5_sqlite_if_present(self):
        """Read-only smoke check on real clear nights in local m5-wn3.sqlite when available."""
        db_path = Path.home() / ".local/state/advancedWeather/m5-wn3.sqlite"
        if not db_path.exists():
            self.skipTest("Local m5-wn3.sqlite archive not present.")

        stat_before = db_path.stat()
        with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            rows = db.execute("SELECT revision, run, metadata FROM snapshots").fetchall()
            full_pin = None
            for rev, run, meta_raw in rows:
                meta = json.loads(meta_raw)
                leads = db.execute(
                    "SELECT COUNT(DISTINCT samples.lead) FROM snapshot_bands "
                    "JOIN samples ON samples.band = snapshot_bands.band "
                    "WHERE snapshot_bands.revision = ?",
                    (rev,),
                ).fetchone()[0]
                if leads == 360:
                    receipt = db.execute(
                        "SELECT MAX(bands.receipt) FROM snapshot_bands "
                        "JOIN bands ON bands.id = snapshot_bands.band "
                        "WHERE snapshot_bands.revision = ?",
                        (rev,),
                    ).fetchone()[0]
                    full_pin = (rev, run, meta, receipt)
                    break

        self.assertIsNotNone(full_pin, "Expected one complete 360-lead pin in m5-wn3.sqlite.")
        rev, run, meta, receipt = full_pin
        expires_dt = datetime.fromisoformat(meta["expires"])
        if expires_dt <= datetime.now(timezone.utc):
            self.skipTest("Local m5-wn3.sqlite pin expired.")

        run_utc = datetime.fromisoformat(run).isoformat().replace("+00:00", "Z")
        receipt_utc = datetime.fromisoformat(receipt).isoformat().replace("+00:00", "Z")
        sites = tuple(CandidateSite(c["alias"], c["id"]) for c in meta["cells"])

        expectations = (
            ("2026-12-23T22:00:00Z", "2026-12-24T02:00:00Z", 607, 537, 33, 40),
            ("2026-12-26T22:00:00Z", "2026-12-27T01:00:00Z", 497, 460, 15, 52),
        )
        for start_utc, end_utc, exp_elig, exp_rec, exp_imp, exp_paired in expectations:
            req = _make_live_request(
                plan_kind="pinned-replay",
                sites=[s.site_id for s in sites],
                cutoff_utc=receipt_utc,
                now_utc=receipt_utc,
            )
            exact = build_scenarios_from_retained_wn3(
                db_path,
                live_request=req,
                run_utc=run_utc,
                revision=rev,
                sites=sites,
                valid_start_utc=start_utc,
                valid_end_utc=end_utc,
                decision_cutoff_utc=receipt_utc,
                viewing_direction=None,
                cloud_reconciliation="exact",
                now_utc=receipt_utc,
            )
            self.assertEqual(exact["coverage"]["paired_complete_members"], 0)
            self.assertEqual(exact["reconciled_frames_count"], 0)

            env = build_scenarios_from_retained_wn3(
                db_path,
                live_request=req,
                run_utc=run_utc,
                revision=rev,
                sites=sites,
                valid_start_utc=start_utc,
                valid_end_utc=end_utc,
                decision_cutoff_utc=receipt_utc,
                viewing_direction=None,
                cloud_reconciliation="envelope",
                now_utc=receipt_utc,
            )
            self.assertEqual(env["cloud_reconciliation_policy"], "envelope")
            self.assertEqual(env["coverage"]["frames"]["eligible"], exp_elig)
            self.assertEqual(env["coverage"]["frames"]["reconciled"], exp_rec)
            self.assertEqual(env["coverage"]["frames"]["impossible"], exp_imp)
            self.assertEqual(env["reconciled_frames_count"], exp_rec)
            self.assertEqual(env["coverage"]["paired_complete_members"], exp_paired)
            self.assertEqual(env["coverage"]["paired_missing_members"], 64 - exp_paired)
            self.assertFalse(env["coverage"]["renormalization_applied"])
            serialized = json.dumps(env)
            self.assertNotIn(str(db_path), serialized)
            self.assertNotIn("m5-wn3.sqlite", serialized)

        stat_after = db_path.stat()
        self.assertEqual(
            (stat_before.st_ino, stat_before.st_size, stat_before.st_mtime_ns),
            (stat_after.st_ino, stat_after.st_size, stat_after.st_mtime_ns),
        )


if __name__ == "__main__":
    unittest.main()
