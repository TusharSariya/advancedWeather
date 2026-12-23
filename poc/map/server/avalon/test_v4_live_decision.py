"""Offline regression tests for the live V4 stay/wait/drive engine (M6.5.4 / #845)."""

from copy import deepcopy
from fractions import Fraction
import json
import random
import time
import unittest

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from poc.map.server.avalon.v4_benchmarks import error_bounds, gap_phase
from poc.map.server.avalon.v4_decision import MAX_COMPLETIONS
from poc.map.server.avalon.v4_error import evaluate_exact
from poc.map.server.avalon.v4_event_success import evaluate_event_success
from poc.map.server.avalon.v4_live_decision import (
    LIVE_DECISION_SCHEMA_VERSION,
    LiveDecisionError,
    PROBABILITY_CLAIM_STATUS,
    _compare_margins_component_linear,
    build_751_opening_request,
    evaluate_live_decision,
    resolve_live_decision_payload,
)
from poc.map.server.avalon.v4_margins import Burden, Case, METRICS, MassRange, Prices, compare_margins
from poc.map.server.avalon.v4_worlds import PolicyOutcome, Unknown, World, WorldKey, join_worlds


def _synthetic_graph(*, whitbourne_out_s=1800, whitbourne_ret_s=1800, pbf_utc="2026-12-20T00:00:00Z"):
    return {
        "schema_version": "avalon-osrm-graph/v1",
        "graph_id": "synthetic-avalon-test",
        "source_edition": "2026-12-20-synthetic",
        "attribution": "Synthetic test graph (OpenStreetMap contributors ODbL 1.0 placeholder)",
        "licence": "ODbL 1.0",
        "pbf_replication_utc": pbf_utc,
        "evidence_mode": "simulation",
        "data_kind": "synthetic_test_graph",
        "edges": [
            {
                "edge_id": "stj-whb",
                "from_site": "st-johns",
                "to_site": "whitbourne",
                "duration_seconds": whitbourne_out_s,
                "distance_meters": 82000,
                "evidence_mode": "simulation",
            },
            {
                "edge_id": "whb-stj",
                "from_site": "whitbourne",
                "to_site": "st-johns",
                "duration_seconds": whitbourne_ret_s,
                "distance_meters": 82000,
                "evidence_mode": "simulation",
            },
        ],
    }


def _supported_drive_request(
    *,
    access_status="verified_open",
    switch_hurdle="0.15",
    return_deadline_utc="2027-01-11T03:00:00Z",
    max_outbound_drive_seconds=3600,
    whitbourne_out_s=1800,
    whitbourne_ret_s=1800,
    viewing_direction_status="clear",
    dropped_worlds_detected=False,
    home_outcomes=("0", "0"),
    drive_outcomes=("1", "1"),
    prices=None,
    path_models=("stationary", "advected", "advected-wide", "strips"),
):
    hyp = {
        "member_weights": {"member-00": "1/2", "member-01": "1/2"},
        "worlds": [
            {
                "member": "member-00",
                "draw": "d0",
                "weight": "1/2",
                "outcomes": {"home": home_outcomes[0], "drive": drive_outcomes[0]},
            },
            {
                "member": "member-01",
                "draw": "d1",
                "weight": "1/2",
                "outcomes": {"home": home_outcomes[1], "drive": drive_outcomes[1]},
            },
        ],
    }
    return {
        "decision_cutoff_utc": "2027-01-11T00:00:00Z",
        "as_of_utc": "2027-01-11T00:00:00Z",
        "common_window": {
            "start_utc": "2027-01-11T01:00:00Z",
            "end_utc": "2027-01-11T02:00:00Z",
        },
        "home_policy_id": "home",
        "evidence_kind": "simulation",
        "plan_mode": "simulation",
        "path_models": list(path_models),
        "prices": prices or {
            "preferred_drive_hours": "1",
            "drive": "0.08",
            "excess": "0.04",
            "wait": "0.05",
            "regret": "0.50",
        },
        "switch_hurdle": switch_hurdle,
        "dropped_worlds_detected": dropped_worlds_detected,
        "options": [
            {
                "policy_id": "home",
                "site_id": "st-johns",
                "kind": "stay",
                "outbound_seconds": 0,
                "return_seconds": 0,
                "setup_seconds": 60,
                "packup_seconds": 60,
                "depart_utc": "2027-01-11T00:55:00Z",
                "return_deadline_utc": return_deadline_utc,
                "access_status": "verified_open",
                "viewing_direction_status": "clear",
                "evidence_kind": "simulation",
            },
            {
                "policy_id": "drive",
                "site_id": "whitbourne",
                "kind": "drive",
                "setup_seconds": 60,
                "packup_seconds": 60,
                "max_outbound_drive_seconds": max_outbound_drive_seconds,
                "depart_utc": "2027-01-11T00:20:00Z",
                "return_deadline_utc": return_deadline_utc,
                "access_status": access_status,
                "viewing_direction_status": viewing_direction_status,
                "evidence_kind": "simulation",
            },
        ],
        "routing_request": {
            "decision_cutoff_utc": "2027-01-11T00:00:00Z",
            "as_of_utc": "2027-01-11T00:00:00Z",
            "origin_site_id": "st-johns",
            "departure_utc": "2027-01-11T00:20:00Z",
            "return_deadline_utc": return_deadline_utc,
            "setup_seconds": 60,
            "packup_seconds": 60,
            "max_outbound_drive_seconds": max_outbound_drive_seconds,
            "graph": _synthetic_graph(
                whitbourne_out_s=whitbourne_out_s,
                whitbourne_ret_s=whitbourne_ret_s,
            ),
            "candidates": [
                {
                    "site_id": "whitbourne",
                    "label": "Whitbourne",
                    "kind": "public",
                    "access_status": access_status,
                    "disposition": (
                        "eligible" if access_status == "verified_open"
                        else ("excluded" if access_status == "closed" else "unresolved")
                    ),
                }
            ],
        },
        "hypotheses": {m: deepcopy(hyp) for m in path_models},
    }


def _find_pair(result, candidate, rival):
    return next(
        row for row in result["paired_margins"]
        if row["candidate"] == candidate and row["rival"] == rival
    )


class OpeningReversal751Tests(unittest.TestCase):
    """Exact Discussion #682 / #751 opening-reversal benchmark parity."""

    def test_unknown_timing_weights_tie_and_abstain(self):
        oracle = gap_phase()["final"]
        req = build_751_opening_request(late_lower=0, late_upper=1)
        res = evaluate_live_decision(**req)

        self.assertEqual(res["schema_version"], LIVE_DECISION_SCHEMA_VERSION)
        self.assertEqual(res["action"], "abstain")
        self.assertEqual(res["status"], "abstain")
        self.assertIsNone(res["recommended_site_id"])
        self.assertIsNone(res["winner_site_id"])
        self.assertEqual(res["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertFalse(res["silent_fallback_permitted"])
        self.assertTrue(res["has_simulation"])

        pair = _find_pair(res, "drive", "home")
        self.assertEqual(pair["utility"], [float(v) for v in oracle["full_margin"]])
        self.assertEqual(pair["utility_exact"], ["-27/25", "23/25"])
        self.assertAlmostEqual(pair["tie_weight"], 0.54, places=12)
        self.assertEqual(res["reversals"][0]["mass_at_tie"], float(oracle["tie_weight"]))
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "timing_weights")
        json.dumps(res, allow_nan=False)

    def test_stipulated_late_weights_fail_switch_hurdle_and_abstain(self):
        oracle = gap_phase()["final"]
        req = build_751_opening_request(
            late_lower=Fraction(3, 5),
            late_upper=Fraction(4, 5),
            switch_hurdle=Fraction(15, 100),
        )
        res = evaluate_live_decision(**req)

        pair = _find_pair(res, "drive", "home")
        self.assertEqual(pair["utility"], [float(v) for v in oracle["conditional_margin"]])
        self.assertEqual(pair["utility_exact"], ["3/25", "13/25"])
        self.assertEqual(res["conditional_leader"], "drive")
        self.assertFalse(res["clears_switch_hurdle"])
        self.assertEqual(res["action"], "abstain")
        self.assertEqual(res["status"], "abstain")
        self.assertIsNone(res["recommended_site_id"])
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "switch_hurdle")
        self.assertAlmostEqual(res["pivotal_uncertainty"]["margin_gap_to_hurdle"], -0.03, places=12)

    def test_hoeffding_simultaneous_allowance_removes_lead_and_abstains(self):
        eb = error_bounds()
        req = build_751_opening_request(
            late_lower=Fraction(3, 5),
            late_upper=Fraction(4, 5),
            switch_hurdle=Fraction(15, 100),
            with_sampling_control=True,
        )
        res = evaluate_live_decision(**req)

        self.assertAlmostEqual(res["sampling_allowance"], 0.1323937557, places=9)
        self.assertAlmostEqual(res["sampling_allowance"], eb["allowance"], places=9)
        pair = _find_pair(res, "drive", "home")
        self.assertEqual(pair["utility"], [0.12, 0.52])
        self.assertLess(pair["adjusted_lower"], 0.0)
        self.assertAlmostEqual(pair["adjusted_lower"], eb["adjusted_lower_lead"], places=9)
        self.assertEqual(res["action"], "abstain")
        self.assertIsNone(res["recommended_site_id"])
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "sampling_error")


class FragileAbstentionTests(unittest.TestCase):
    """A fragile winner must abstain; home never gets an automatic win on ties/gaps."""

    def test_hypothesis_disagreement_abstains(self):
        req = _supported_drive_request()
        # Flip 'strips' so drive fails and home wins under that hypothesis.
        req["hypotheses"]["strips"]["worlds"][0]["outcomes"] = {"home": "1", "drive": "0"}
        req["hypotheses"]["strips"]["worlds"][1]["outcomes"] = {"home": "1", "drive": "0"}
        res = evaluate_live_decision(**req)

        self.assertEqual(res["action"], "abstain")
        self.assertEqual(res["status"], "abstain")
        self.assertIsNone(res["recommended_site_id"])
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "hypothesis_spread")
        self.assertEqual(res["sensitivity"]["stationary"]["winner"], "drive")
        self.assertEqual(res["sensitivity"]["strips"]["winner"], "home")

    def test_missing_mass_unknown_outcome_prevents_winner(self):
        req = _supported_drive_request()
        # Make one half-weight world unknown for both policies (different unknown tokens).
        for m in req["hypotheses"]:
            req["hypotheses"][m]["worlds"][1]["outcomes"] = {
                "home": {"unknown": f"u_home_{m}", "domain": ["0", "1"]},
                "drive": {"unknown": f"u_drive_{m}", "domain": ["0", "1"]},
            }
        res = evaluate_live_decision(**req)

        self.assertEqual(res["action"], "abstain")
        self.assertIsNone(res["recommended_site_id"])
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "missing_mass")
        self.assertAlmostEqual(res["pivotal_uncertainty"]["missing_mass"], 0.5, places=12)

    def test_exact_tie_abstains_without_auto_home_win(self):
        req = _supported_drive_request(
            home_outcomes=("1", "1"),
            drive_outcomes=("1", "1"),
            prices={"preferred_drive_hours": "1", "drive": "0", "excess": "0", "wait": "0", "regret": "0"},
            switch_hurdle="0",
        )
        res = evaluate_live_decision(**req)

        self.assertEqual(res["action"], "abstain")
        self.assertIsNone(res["recommended_site_id"])
        pair = _find_pair(res, "drive", "home")
        self.assertEqual(pair["utility"], [0.0, 0.0])

    def test_missing_declared_path_model_abstains(self):
        req = _supported_drive_request()
        del req["hypotheses"]["advected-wide"]
        res = evaluate_live_decision(**req)

        self.assertEqual(res["action"], "abstain")
        self.assertEqual(res["path_models_missing"], ["advected-wide"])
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "hypothesis_spread")


class HurdleGatedDriveAndUtilityTests(unittest.TestCase):
    """Supported synthetic drive wins ONLY after constraints, hurdle, and hard worlds."""

    def test_supported_synthetic_drive_wins_and_revokes_under_every_tightening(self):
        # 1. Baseline supported synthetic drive: verified open, routed within cap/deadline, clears hurdle.
        req = _supported_drive_request()
        res = evaluate_live_decision(**req)

        self.assertEqual(res["status"], "decided")
        self.assertEqual(res["action"], "drive")
        self.assertEqual(res["winner_site_id"], "whitbourne")
        self.assertEqual(res["recommended_site_id"], "whitbourne")
        self.assertTrue(res["clears_switch_hurdle"])
        self.assertTrue(res["has_simulation"])
        self.assertEqual(res["evidence_kind"], "simulation")
        self.assertEqual(res["display_timezone"], "America/St_Johns")
        self.assertEqual(res["routing_summary"]["graph_status"], "ready")
        self.assertFalse(res["routing_summary"]["straight_line_fallback_permitted"])
        # Exact utility: drive q=1, D=1.0h, B=1.0h, a=0.08 -> U_drive=0.92, U_home=0.00 -> margin=0.92
        pair = _find_pair(res, "drive", "home")
        self.assertEqual(pair["utility_exact"], ["23/25", "23/25"])

        # 2. Tightening return deadline immediately revokes the drive win!
        tight_deadline = _supported_drive_request(return_deadline_utc="2027-01-11T02:20:00Z")
        res_dl = evaluate_live_decision(**tight_deadline)
        self.assertNotEqual(res_dl["action"], "drive")
        self.assertNotEqual(res_dl["winner_site_id"], "whitbourne")
        self.assertEqual(res_dl["excluded_alternatives"][0]["policy_id"], "drive")
        self.assertIn("return_deadline_exceeded", res_dl["excluded_alternatives"][0]["reasons"])

        # 3. Tightening outbound drive cap immediately revokes the drive win!
        tight_cap = _supported_drive_request(max_outbound_drive_seconds=1200)
        res_cap = evaluate_live_decision(**tight_cap)
        self.assertNotEqual(res_cap["action"], "drive")
        self.assertEqual(res_cap["excluded_alternatives"][0]["policy_id"], "drive")

        # 4. Setting access_status="unknown" immediately revokes the drive win -> abstain!
        unk_access = _supported_drive_request(access_status="unknown")
        res_unk = evaluate_live_decision(**unk_access)
        self.assertEqual(res_unk["action"], "abstain")
        self.assertIsNone(res_unk["winner_site_id"])
        self.assertIsNone(res_unk["recommended_site_id"])
        self.assertEqual(res_unk["unresolved_alternatives"][0]["policy_id"], "drive")
        self.assertEqual(res_unk["pivotal_uncertainty"]["kind"], "unresolved_alternative")

        # 5. Setting access_status="closed" excludes whitbourne so it NEVER wins!
        closed_access = _supported_drive_request(access_status="closed")
        res_closed = evaluate_live_decision(**closed_access)
        self.assertNotEqual(res_closed["action"], "drive")
        self.assertNotEqual(res_closed["winner_site_id"], "whitbourne")
        self.assertEqual(res_closed["excluded_alternatives"][0]["policy_id"], "drive")

        # 6. Raising switch hurdle above lower margin (0.92 < 0.95) immediately revokes drive win!
        high_hurdle = _supported_drive_request(switch_hurdle="0.95")
        res_hurdle = evaluate_live_decision(**high_hurdle)
        self.assertEqual(res_hurdle["action"], "abstain")
        self.assertIsNone(res_hurdle["winner_site_id"])
        self.assertFalse(res_hurdle["clears_switch_hurdle"])
        self.assertEqual(res_hurdle["pivotal_uncertainty"]["kind"], "switch_hurdle")

        # 7. Dropping hard worlds immediately revokes the drive win!
        dropped = _supported_drive_request(dropped_worlds_detected=True)
        res_drop = evaluate_live_decision(**dropped)
        self.assertEqual(res_drop["action"], "abstain")
        self.assertIsNone(res_drop["winner_site_id"])
        self.assertIn("hard_worlds_dropped_renormalization_forbidden", res_drop["reasons"])

        # 8. Renormalized / incomplete member weights rejected with abstain!
        bad_mass = _supported_drive_request()
        bad_mass["hypotheses"]["stationary"]["member_weights"] = {"member-00": "1/2"}
        res_bad = evaluate_live_decision(**bad_mass)
        self.assertEqual(res_bad["action"], "abstain")
        self.assertIn("world_mass_not_conserved", res_bad["reasons"])

        # 9. Obstructed viewing direction excludes drive site!
        obstructed = _supported_drive_request(viewing_direction_status="obstructed")
        res_obs = evaluate_live_decision(**obstructed)
        self.assertNotEqual(res_obs["action"], "drive")
        self.assertEqual(res_obs["excluded_alternatives"][0]["policy_id"], "drive")

    def test_exact_utility_includes_excess_drive_regret_and_wait_penalties(self):
        # D = 2.0h (3600 out + 3600 ret), B = 1.0h -> excess = 1.0h
        # a=0.08, b=0.10, rho=0.50, lambda=0.20
        # World 0 (1/2): home=1, drive=0, wait=0 -> U_home=1, U_drive=0 - 0.16 - 0.10 - 0.50 = -0.76
        # World 1 (1/2): home=0, drive=1, wait=1 -> U_home=0, U_drive=1 - 0.16 - 0.10 - 0 = +0.74
        # Expected Drive - Home = (-1.76 + 0.74) / 2 = -0.51
        req = _supported_drive_request(
            whitbourne_out_s=3600,
            whitbourne_ret_s=3600,
            max_outbound_drive_seconds=7200,
            return_deadline_utc="2027-01-11T04:00:00Z",
            home_outcomes=("1", "0"),
            drive_outcomes=("0", "1"),
            prices={
                "preferred_drive_hours": "1",
                "drive": "0.08",
                "excess": "0.10",
                "wait": "0.20",
                "regret": "0.50",
            },
            path_models=("stationary",),
        )
        res = evaluate_live_decision(**req)
        pair = _find_pair(res, "drive", "home")
        self.assertEqual(pair["utility_exact"], ["-51/100", "-51/100"])
        self.assertEqual(res["action"], "stay")
        self.assertEqual(res["recommended_site_id"], "st-johns")

        # Also check wait policy with lambda*W cost.
        req_wait = {
            "decision_cutoff_utc": "2027-01-11T00:00:00Z",
            "common_window": {"start_utc": "2027-01-11T01:00:00Z", "end_utc": "2027-01-11T02:00:00Z"},
            "evidence_kind": "simulation",
            "plan_mode": "simulation",
            "path_models": ["stationary"],
            "prices": {"preferred_drive_hours": "1", "drive": "0.08", "excess": "0", "wait": "0.10", "regret": "0"},
            "switch_hurdle": "0.15",
            "options": [
                {"policy_id": "home", "site_id": "st-johns", "kind": "stay", "access_status": "verified_open", "evidence_kind": "simulation"},
                {"policy_id": "wait", "site_id": "st-johns", "kind": "wait", "wait_hours": "1", "access_status": "verified_open", "evidence_kind": "simulation"},
            ],
            "hypotheses": {
                "stationary": {
                    "member_weights": {"m0": "1"},
                    "worlds": [
                        {"member": "m0", "draw": "w0", "weight": "1", "outcomes": {"home": "0", "wait": "1"}},
                    ],
                }
            },
        }
        res_wait = evaluate_live_decision(**req_wait)
        # U_wait - U_home = 1 - 0.10*1 = 0.90 >= 0.15 -> action="wait"
        self.assertEqual(res_wait["action"], "wait")
        self.assertEqual(res_wait["recommended_policy_id"], "wait")
        self.assertEqual(_find_pair(res_wait, "wait", "home")["utility_exact"], ["9/10", "9/10"])


class DistantEventAndNegativeCasesTests(unittest.TestCase):
    """M6.3.4 distant gate, M6.5.3 bridge, ADR 0001/0002 negative cases, privacy, & route."""

    def test_distant_event_triggers_zero_downloads_and_next_useful_check(self):
        # Pinned replay cutoff: 2026-12-23T21:00:00Z; distant solar eclipse far beyond 15d WN3 / 48h HRDPS horizons.
        res = evaluate_live_decision(
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            as_of_utc="2026-12-23T21:00:00Z",
            common_window={"start_utc": "2027-06-01T14:00:00Z", "end_utc": "2027-06-01T17:00:00Z"},
            evidence_kind="provider",
            plan_mode="live_plan",
            options=[
                {"policy_id": "home", "site_id": "st-johns", "kind": "stay", "access_status": "verified_open", "evidence_kind": "provider"},
                {"policy_id": "drive", "site_id": "whitbourne", "kind": "drive", "access_status": "verified_open", "evidence_kind": "provider"},
            ],
            schedule_request={
                "event_id": "synthetic-distant-eclipse-2027",
                "event_class": "eclipse",
                "valid_start_utc": "2027-06-01T14:00:00Z",
                "valid_end_utc": "2027-06-01T17:00:00Z",
                "now_utc": "2026-12-23T21:00:00Z",
                "decision_cutoff_utc": "2026-12-23T21:00:00Z",
                "site_ids": ["st-johns", "whitbourne"],
                "offline": False,
            },
        )
        self.assertEqual(res["action"], "abstain")
        self.assertEqual(res["weather_schedule_state"], "distant")
        self.assertFalse(res["weather_schedule"]["download_permitted"])
        self.assertEqual(res["weather_schedule"]["network_fetches"], 0)
        self.assertFalse(res["weather_schedule"]["invented_weather"])
        self.assertIsNotNone(res["weather_schedule"]["next_useful_check_utc"])
        self.assertEqual(
            res["weather_schedule"]["next_useful_check_local"]["zone"],
            "NDT",
        )
        self.assertEqual(
            res["weather_schedule"]["next_useful_check_local"]["offset"],
            "-02:30",
        )
        self.assertIsNone(res["winner_site_id"])

    def test_event_success_bridge_preserves_unknown_telescope_optics(self):
        ev_eval = evaluate_event_success(
            openings=[
                {
                    "world_id": "w0",
                    "member_label": "member-00",
                    "weight": "1",
                    "sites": {
                        "st-johns": {
                            "access_status": "verified_open",
                            "clear_intervals": [{"start_utc": "2027-01-11T01:05:00Z", "end_utc": "2027-01-11T01:25:00Z"}],
                        },
                        "whitbourne": {
                            "access_status": "verified_open",
                            "clear_intervals": [{"start_utc": "2027-01-11T01:05:00Z", "end_utc": "2027-01-11T01:25:00Z"}],
                        },
                    },
                }
            ],
            event_visibility={
                "event_class": "deep_sky",
                "event_id": "m42-test",
                "evidence_kind": "simulation",
                "sites": {
                    "st-johns": {"intervals": [{"start_utc": "2027-01-11T01:00:00Z", "end_utc": "2027-01-11T02:00:00Z"}]},
                    "whitbourne": {"intervals": [{"start_utc": "2027-01-11T01:00:00Z", "end_utc": "2027-01-11T02:00:00Z"}]},
                },
            },
            session={
                "window_start_utc": "2027-01-11T01:00:00Z",
                "window_end_utc": "2027-01-11T02:00:00Z",
                "recording_duration_seconds": 300,
                "telescope_duration_seconds": 300,
            },
            optics={
                "visual_contrast_ok": True,
                "seeing_supported": False,
                "dew_supported": True,
            },
            modes=("continuous_recording", "telescope"),
            decision_cutoff_utc="2027-01-11T00:00:00Z",
            as_of_utc="2027-01-11T00:00:00Z",
            plan_mode="simulation",
        )
        res = evaluate_live_decision(
            decision_cutoff_utc="2027-01-11T00:00:00Z",
            common_window={"start_utc": "2027-01-11T01:00:00Z", "end_utc": "2027-01-11T02:00:00Z"},
            event_success=ev_eval,
            mode="telescope",
            path_models=["stationary"],
            evidence_kind="simulation",
            plan_mode="simulation",
            options=[
                {"policy_id": "home", "site_id": "st-johns", "kind": "stay", "access_status": "verified_open", "evidence_kind": "simulation"},
                {"policy_id": "drive", "site_id": "whitbourne", "kind": "drive", "outbound_seconds": 1800, "return_seconds": 1800, "access_status": "verified_open", "evidence_kind": "simulation"},
            ],
        )
        self.assertEqual(res["action"], "abstain")
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "missing_mass")
        self.assertEqual(res["pivotal_uncertainty"]["missing_mass"], 1.0)

    def test_missing_stale_expired_late_and_evidence_separation_cases(self):
        base_opts = [
            {"policy_id": "home", "site_id": "st-johns", "kind": "stay", "access_status": "verified_open", "evidence_kind": "provider"},
            {"policy_id": "drive", "site_id": "whitbourne", "kind": "drive", "access_status": "verified_open", "evidence_kind": "provider"},
        ]
        # Missing scenarios -> unavailable, zero silent fixture fallback.
        missing = evaluate_live_decision(
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            common_window={"start_utc": "2026-12-23T22:00:00Z", "end_utc": "2026-12-23T23:00:00Z"},
            options=base_opts,
            evidence_kind="provider",
            plan_mode="live_plan",
        )
        self.assertEqual(missing["status"], "unavailable")
        self.assertEqual(missing["action"], "abstain")
        self.assertFalse(missing["demo_fallback_used"])

        # Stale weather schedule -> unavailable.
        stale = evaluate_live_decision(
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            common_window={"start_utc": "2026-12-23T22:00:00Z", "end_utc": "2026-12-23T23:00:00Z"},
            options=base_opts,
            weather_schedule={"state": "stale", "stale_providers": ["wn3"], "evidence_kind": "retained"},
            evidence_kind="retained",
            plan_mode="live_plan",
        )
        self.assertEqual(stale["status"], "unavailable")
        self.assertEqual(stale["action"], "abstain")
        self.assertIn("weather_schedule_stale", stale["reasons"])

        # Expired weather provider -> expired.
        expired = evaluate_live_decision(
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            common_window={"start_utc": "2026-12-23T22:00:00Z", "end_utc": "2026-12-23T23:00:00Z"},
            options=base_opts,
            weather_schedule={"state": "offline", "expired_providers": ["hrdps"], "evidence_kind": "retained"},
            evidence_kind="retained",
            plan_mode="live_plan",
        )
        self.assertEqual(expired["status"], "expired")
        self.assertEqual(expired["action"], "abstain")

        # Late receipt hypothesis after decision_cutoff_utc -> excluded!
        late_req = _supported_drive_request(path_models=("stationary",))
        late_req["hypotheses"]["stationary"]["received_utc"] = "2027-01-11T00:05:00Z"
        late_res = evaluate_live_decision(**late_req)
        self.assertEqual(late_res["action"], "abstain")
        self.assertIn("receipt_after_cutoff", late_res["reasons"])

        # Simulation evidence disallowed in non-simulation live_plan (ADR 0002).
        sim_leak = _supported_drive_request(path_models=("stationary",))
        sim_leak["plan_mode"] = "live_plan"
        leak_res = evaluate_live_decision(**sim_leak)
        self.assertEqual(leak_res["status"], "unavailable")
        self.assertEqual(leak_res["action"], "abstain")
        self.assertIn("simulation_disallowed_for_non_simulation_plan", leak_res["reasons"])

    def test_privacy_uncalibrated_probability_and_timezone_guards(self):
        # Private coordinate key rejected.
        bad_coord = _supported_drive_request(path_models=("stationary",))
        bad_coord["options"][0]["latitude"] = 47.5615
        with self.assertRaises(LiveDecisionError) as ctx:
            resolve_live_decision_payload(bad_coord)
        self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        # Raw coordinate pair string rejected.
        bad_pair = _supported_drive_request(path_models=("stationary",))
        bad_pair["metadata"] = {"note": "47.5615, -52.7126"}
        with self.assertRaises(LiveDecisionError) as ctx:
            resolve_live_decision_payload(bad_pair)
        self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        # Uncalibrated probability claim field rejected.
        bad_prob = _supported_drive_request(path_models=("stationary",))
        bad_prob["metadata"] = {"trip_success_probability": 0.92}
        with self.assertRaises(LiveDecisionError) as ctx:
            resolve_live_decision_payload(bad_prob)
        self.assertEqual(ctx.exception.code, "uncalibrated_probability_forbidden")

        # Naive timestamp rejected.
        bad_ts = _supported_drive_request(path_models=("stationary",))
        bad_ts["decision_cutoff_utc"] = "2027-01-11T00:00:00"
        with self.assertRaises(LiveDecisionError) as ctx:
            resolve_live_decision_payload(bad_ts)
        self.assertEqual(ctx.exception.code, "invalid_timestamp")

        # Midnight crossing in America/St_Johns (UTC 03:00Z..04:00Z = 23:30 NST..00:30 NST next day).
        cross = _supported_drive_request(path_models=("stationary",))
        cross["decision_cutoff_utc"] = "2027-01-11T02:00:00Z"
        cross["as_of_utc"] = "2027-01-11T02:00:00Z"
        cross["common_window"] = {"start_utc": "2027-01-11T03:00:00Z", "end_utc": "2027-01-11T04:00:00Z"}
        cross["options"][0]["depart_utc"] = "2027-01-11T02:55:00Z"
        cross["options"][0]["return_deadline_utc"] = "2027-01-11T05:30:00Z"
        cross["options"][1]["depart_utc"] = "2027-01-11T02:20:00Z"
        cross["options"][1]["return_deadline_utc"] = "2027-01-11T05:30:00Z"
        cross["routing_request"]["decision_cutoff_utc"] = "2027-01-11T02:00:00Z"
        cross["routing_request"]["as_of_utc"] = "2027-01-11T02:00:00Z"
        cross["routing_request"]["departure_utc"] = "2027-01-11T02:20:00Z"
        cross["routing_request"]["return_deadline_utc"] = "2027-01-11T05:30:00Z"
        cross_res = evaluate_live_decision(**cross)
        self.assertTrue(cross_res["common_window"]["crosses_local_midnight"])
        self.assertEqual(cross_res["common_window"]["start_local"]["zone"], "NST")
        self.assertEqual(cross_res["common_window"]["start_local"]["offset"], "-03:30")

    def test_loopback_route_validation_and_origin_guard(self):
        app = create_app()
        client = TestClient(app)

        req = build_751_opening_request(late_lower=0, late_upper=1)
        resp = client.post("/avalon/v4/live-decision", json=req)
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["schema_version"], LIVE_DECISION_SCHEMA_VERSION)
        self.assertEqual(body["action"], "abstain")
        self.assertEqual(_find_pair(body, "drive", "home")["utility"], [-1.08, 0.92])
        self.assertEqual(resp.headers.get("cache-control"), "no-store")

        # Duplicate JSON key rejected with 400.
        dup = client.post(
            "/avalon/v4/live-decision",
            content=b'{"decision_cutoff_utc":"2027-01-11T00:00:00Z","decision_cutoff_utc":"2027-01-11T00:00:00Z"}',
            headers={"content-type": "application/json"},
        )
        self.assertEqual(dup.status_code, 400)

        # Private coordinate rejected with 400.
        bad = deepcopy(req)
        bad["latitude"] = 47.56
        priv = client.post("/avalon/v4/live-decision", json=bad)
        self.assertEqual(priv.status_code, 400)
        self.assertEqual(priv.json()["code"], "private_coordinates_forbidden")

        # Uncalibrated probability rejected with 400.
        badp = deepcopy(req)
        badp["trip_success_probability"] = 0.85
        prob = client.post("/avalon/v4/live-decision", json=badp)
        self.assertEqual(prob.status_code, 400)
        self.assertEqual(prob.json()["code"], "uncalibrated_probability_forbidden")

        # Cross-origin rejected with 403.
        xorig = client.post(
            "/avalon/v4/live-decision",
            json=req,
            headers={"origin": "https://example.invalid"},
        )
        self.assertEqual(xorig.status_code, 403)


class LinearComponentBoundsTests(unittest.TestCase):
    """Exact O(N) component-decomposed bounds equivalence and 64-member WN3 scaling (RC-3 / #887)."""

    def _assert_results_exact_equal(self, actual, expected):
        self.assertEqual(actual.status, expected.status)
        self.assertEqual(actual.winner, expected.winner)
        self.assertEqual(actual.limiting_rival, expected.limiting_rival)
        self.assertEqual(actual.adjusted_margin, expected.adjusted_margin)
        self.assertEqual(actual.clears_switch_hurdle, expected.clears_switch_hurdle)
        self.assertEqual(actual.frontier, expected.frontier)
        self.assertEqual(actual.reason, expected.reason)

        self.assertEqual(set(actual.expected.keys()), set(expected.expected.keys()))
        for policy in expected.expected:
            self.assertEqual(actual.maximum_drive[policy].value, expected.maximum_drive[policy].value)
            for metric in METRICS:
                self.assertEqual(
                    actual.expected[policy][metric].low.value,
                    expected.expected[policy][metric].low.value,
                    f"expected[{policy}][{metric}].low mismatch",
                )
                self.assertEqual(
                    actual.expected[policy][metric].high.value,
                    expected.expected[policy][metric].high.value,
                    f"expected[{policy}][{metric}].high mismatch",
                )

        self.assertEqual(set(actual.comparisons.keys()), set(expected.comparisons.keys()))
        for pair in expected.comparisons:
            ac = actual.comparisons[pair]
            ec = expected.comparisons[pair]
            for metric in METRICS:
                self.assertEqual(
                    ac.components[metric].low.value,
                    ec.components[metric].low.value,
                    f"comparisons[{pair}].components[{metric}].low mismatch",
                )
                self.assertEqual(
                    ac.components[metric].high.value,
                    ec.components[metric].high.value,
                    f"comparisons[{pair}].components[{metric}].high mismatch",
                )
            self.assertEqual(ac.quality_gain.low.value, ec.quality_gain.low.value)
            self.assertEqual(ac.quality_gain.high.value, ec.quality_gain.high.value)
            self.assertEqual(ac.quality_loss.low.value, ec.quality_loss.low.value)
            self.assertEqual(ac.quality_loss.high.value, ec.quality_loss.high.value)
            if ec.utility is None:
                self.assertIsNone(ac.utility)
            else:
                self.assertEqual(ac.utility.low.value, ec.utility.low.value)
                self.assertEqual(ac.utility.high.value, ec.utility.high.value)

    def _assert_witness_valid(self, cases, endpoint, *, home, prices, metric_fn):
        w = endpoint.witness
        case = cases[w.case]
        assign = dict(w.completion)
        weights = dict(w.weights)
        recomputed = metric_fn(case, assign, weights, home, prices)
        self.assertEqual(recomputed, endpoint.value)

    def test_randomized_and_systematic_exact_equivalence_with_evaluate_exact(self):
        rng = random.Random(887)
        snapshot = "equiv-snap"

        for trial in range(40):
            policies = ("home", "drive") if trial % 2 == 0 else ("home", "wait", "drive")
            n_members = rng.randint(2, 4)
            # Random member weights summing exactly to 1.
            raw_mw = [rng.randint(1, 5) for _ in range(n_members)]
            total_mw = sum(raw_mw)
            member_weights = {f"m{m}": Fraction(raw_mw[m], total_mw) for m in range(n_members)}

            # Add 2 cases on some trials to test multi-case min/max aggregation.
            case_names = ("stationary", "strips") if trial % 4 == 0 else ("stationary",)
            cases = {}
            for cname in case_names:
                worlds = []
                outcomes = []
                burdens = {}
                domains = {}
                mass_ranges = None
                all_keys = []
                # Keep total completions <= 256 (u <= 8 binary unknowns) so exhaustive enumeration is fast.
                u_budget = rng.randint(1, 6)
                u_pool = []
                for m in range(n_members):
                    draws = 2 if (m == 0 and trial % 5 == 0) else 1
                    for d in range(draws):
                        w_key = WorldKey(snapshot, "joint", f"m{m}", f"d{d}", "absent")
                        all_keys.append(w_key)
                        wt = member_weights[f"m{m}"] / draws
                        worlds.append(World(w_key, wt))
                        # Deliberately include shared-world tokens on some trials.
                        for p in policies:
                            use_unk = len(u_pool) < u_budget and rng.random() < 0.45
                            if use_unk:
                                if u_pool and rng.random() < 0.30:
                                    # Reuse existing token (creates shared-world or cross-world component).
                                    tok = rng.choice(u_pool)
                                else:
                                    tok = f"u_{cname}_{len(u_pool)}"
                                    u_pool.append(tok)
                                    domains[tok] = (
                                        (Fraction(0), Fraction(1, 2), Fraction(1))
                                        if len(u_pool) <= 3 and rng.random() < 0.25
                                        else (Fraction(0), Fraction(1))
                                    )
                                q = Unknown(tok)
                            else:
                                q = Fraction(rng.randint(0, 4), 4)
                            outcomes.append(PolicyOutcome(w_key, p, q))
                            drive_h = Fraction(0) if p == "home" else Fraction(rng.randint(0, 8), 4)
                            wait_h = Fraction(rng.randint(0, 4), 4) if p == "wait" else Fraction(0)
                            burdens[(w_key, p)] = Burden(drive_h, wait_h)
                    if m == 0 and draws == 2:
                        lo = Fraction(rng.randint(0, 2), 4)
                        hi = Fraction(rng.randint(2, 4), 4)
                        mass_ranges = (MassRange((all_keys[0],), lo * member_weights["m0"], hi * member_weights["m0"]),)

                # Include a zero-weight deterministic world on some trials.
                if trial % 7 == 0:
                    z_key = WorldKey(snapshot, "joint", "m0", "zero", "absent")
                    worlds.append(World(z_key, Fraction(0)))
                    for p in policies:
                        outcomes.append(PolicyOutcome(z_key, p, Fraction(1)))
                        burdens[(z_key, p)] = Burden(Fraction(99), Fraction(0))

                joined = join_worlds(snapshot, policies, worlds, outcomes, member_weights, domains)
                cases[cname] = Case(joined, burdens, mass_ranges)

            # Exercise non-zero drive, excess, wait, regret prices AND prices=None.
            prices = None if trial % 8 == 0 else Prices(
                preferred_drive=Fraction(rng.randint(0, 4), 4),
                drive=Fraction(rng.randint(0, 20), 100),
                excess=Fraction(rng.randint(0, 20), 100),
                wait=Fraction(rng.randint(0, 15), 100),
                regret=Fraction(rng.randint(0, 80), 100),
            )
            hurdle = Fraction(rng.randint(0, 30), 100)
            err = Fraction(rng.randint(0, 10), 100)
            unresolved = ("policy/extra",) if trial % 11 == 0 else ()

            expected = evaluate_exact(
                cases,
                home="home",
                prices=prices,
                switch_hurdle=hurdle,
                numerical_error=err,
                unresolved=unresolved,
            ).margins
            actual = _compare_margins_component_linear(
                cases,
                home="home",
                prices=prices,
                switch_hurdle=hurdle,
                error_allowance=err,
                unresolved=unresolved,
            )
            self._assert_results_exact_equal(actual, expected)

            # Verify utility witness endpoints actually evaluate to their recorded exact Fractions.
            if prices is not None:
                costs = (prices.drive, prices.excess, prices.wait, prices.regret)

                def _eval_pair(left, right):
                    def _fn(case, assign, weights, home_id, p_obj):
                        pols = case.worlds.policies
                        h_i = pols.index(home_id)
                        l_i = pols.index(left)
                        r_i = pols.index(right)
                        total = Fraction(0)
                        for jw in case.worlds.worlds:
                            wt = weights[jw.key]
                            if not wt:
                                continue
                            quals = [assign[q.name] if isinstance(q, Unknown) else q for q in jw.qualities]
                            hq = quals[h_i]
                            bl = case.burdens[(jw.key, left)]
                            br = case.burdens[(jw.key, right)]
                            dl, wl = bl.drive, bl.wait
                            dr, wr = br.drive, br.wait
                            ul = quals[l_i] - costs[0] * dl - costs[1] * max(0, dl - p_obj.preferred_drive) - costs[2] * wl - costs[3] * max(0, hq - quals[l_i])
                            ur = quals[r_i] - costs[0] * dr - costs[1] * max(0, dr - p_obj.preferred_drive) - costs[2] * wr - costs[3] * max(0, hq - quals[r_i])
                            total += wt * (ul - ur)
                        return total
                    return _fn

                for (left, right), comp in actual.comparisons.items():
                    self._assert_witness_valid(cases, comp.utility.low, home="home", prices=prices, metric_fn=_eval_pair(left, right))
                    self._assert_witness_valid(cases, comp.utility.high, home="home", prices=prices, metric_fn=_eval_pair(left, right))

    def _wn3_64_request(self, *, unknown_count, decisive_drive_count, prices=None, switch_hurdle="0.15"):
        assert unknown_count + decisive_drive_count <= 64
        member_weights = {f"m{i:02d}": "1/64" for i in range(64)}
        worlds = []
        for i in range(64):
            if i < decisive_drive_count:
                outcomes = {"home": "0", "drive": "1"}
            elif i < decisive_drive_count + unknown_count:
                outcomes = {
                    "home": {"unknown": f"unk:{i}:st-johns", "domain": ["0", "1"]},
                    "drive": {"unknown": f"unk:{i}:whitbourne", "domain": ["0", "1"]},
                }
            else:
                outcomes = {"home": "1", "drive": "0"}
            worlds.append({
                "member": f"m{i:02d}",
                "draw": f"d{i:02d}",
                "weight": "1/64",
                "outcomes": outcomes,
            })
        req = _supported_drive_request(
            path_models=("stationary",),
            switch_hurdle=switch_hurdle,
            prices=prices or {
                "preferred_drive_hours": "1",
                "drive": "0.08",
                "excess": "0",
                "wait": "0",
                "regret": "0.50",
            },
        )
        req["hypotheses"] = {"stationary": {"member_weights": member_weights, "worlds": worlds}}
        return req

    def test_exact_equivalence_at_u_equal_8_with_nonzero_prices(self):
        snapshot = "equiv-u8"
        policies = ("home", "wait", "drive")
        n_members = 4
        member_weights = {f"m{i}": Fraction(1, n_members) for i in range(n_members)}
        worlds = []
        outcomes = []
        burdens = {}
        domains = {}
        for i in range(n_members):
            w_key = WorldKey(snapshot, "joint", f"m{i}", f"d{i}", "absent")
            worlds.append(World(w_key, Fraction(1, n_members)))
            u_h = f"uh_{i}"
            u_d = f"ud_{i}"
            domains[u_h] = (Fraction(0), Fraction(1))
            domains[u_d] = (Fraction(0), Fraction(1))
            outcomes.append(PolicyOutcome(w_key, "home", Unknown(u_h)))
            outcomes.append(PolicyOutcome(w_key, "wait", Fraction(i % 2, 2)))
            outcomes.append(PolicyOutcome(w_key, "drive", Unknown(u_d)))
            burdens[(w_key, "home")] = Burden(Fraction(0), Fraction(0))
            burdens[(w_key, "wait")] = Burden(Fraction(1, 2), Fraction(3, 4))
            burdens[(w_key, "drive")] = Burden(Fraction(3, 2), Fraction(1, 4))
        joined = join_worlds(snapshot, policies, worlds, outcomes, member_weights, domains)
        cases = {"stationary": Case(joined, burdens)}
        prices = Prices(
            preferred_drive=Fraction(1, 2),
            drive=Fraction(1, 10),
            excess=Fraction(3, 20),
            wait=Fraction(1, 25),
            regret=Fraction(1, 2),
        )
        expected = evaluate_exact(
            cases,
            home="home",
            prices=prices,
            switch_hurdle=Fraction(1, 5),
            numerical_error=Fraction(1, 50),
        ).margins
        actual = _compare_margins_component_linear(
            cases,
            home="home",
            prices=prices,
            switch_hurdle=Fraction(1, 5),
            error_allowance=Fraction(1, 50),
        )
        self._assert_results_exact_equal(actual, expected)

    def test_mixed_small_coupled_and_64_member_independent_hypotheses(self):
        # One hypothesis has a small explicit compatible table (2 rows <= MAX_COMPLETIONS),
        # while the second has 64 independent unknown pairs (2^128 completions).
        req = self._wn3_64_request(unknown_count=14, decisive_drive_count=50)
        req["path_models"] = ["stationary", "strips"]
        req["hypotheses"]["strips"] = {
            "member_weights": {"m0": "1"},
            "worlds": [
                {
                    "member": "m0",
                    "draw": "d0",
                    "weight": "1",
                    "outcomes": {
                        "home": {"unknown": "c0", "domain": ["0", "1"]},
                        "drive": {"unknown": "c1", "domain": ["0", "1"]},
                    },
                }
            ],
            "compatible": [
                {"c0": "0", "c1": "1"},
                {"c0": "1", "c1": "1"},
            ],
        }
        t0 = time.perf_counter()
        res = evaluate_live_decision(**req)
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 0.5)
        self.assertNotIn("completion_budget_exceeded", res["reasons"])
        self.assertEqual(res["action"], "abstain")  # coupled_small allows (c0=1, c1=1) -> margin -0.08 < 0
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "missing_mass")
        pair = _find_pair(res, "drive", "home")
        # min over stationary (597/1600) and coupled_small (0 - 2/25 = -2/25)
        self.assertEqual(pair["utility_exact"][0], "-2/25")

    def test_64_member_all_unknown_abstains_fast(self):
        req = self._wn3_64_request(unknown_count=64, decisive_drive_count=0)
        t0 = time.perf_counter()
        res = evaluate_live_decision(**req)
        elapsed = time.perf_counter() - t0

        self.assertLess(elapsed, 0.5)
        self.assertEqual(res["action"], "abstain")
        self.assertIsNone(res["winner_site_id"])
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "missing_mass")
        self.assertEqual(res["pivotal_uncertainty"]["missing_mass"], 1.0)
        self.assertNotIn("completion_budget_exceeded", res["reasons"])
        pair = _find_pair(res, "drive", "home")
        # drive cost=0.08, regret=0.50:
        # worst drive vs home: q_d=0, q_h=1 -> (0 - 1) - 0.5*(1) - 0.08 = -1.58 = -79/50
        # best  drive vs home: q_d=1, q_h=0 -> (1 - 0) - 0 - 0.08 = +0.92 = 23/25
        self.assertEqual(pair["utility_exact"], ["-79/50", "23/25"])

    def test_64_member_14_unknown_50_decisive_drive_wins_with_exact_bounds(self):
        # 2^28 independent completions (> MAX_COMPLETIONS=1024), solved exactly in O(N) time.
        req = self._wn3_64_request(unknown_count=14, decisive_drive_count=50)
        t0 = time.perf_counter()
        res = evaluate_live_decision(**req)
        elapsed = time.perf_counter() - t0

        self.assertLess(elapsed, 0.5)
        self.assertNotIn("completion_budget_exceeded", res["reasons"])
        self.assertEqual(res["status"], "decided")
        self.assertEqual(res["action"], "drive")
        self.assertEqual(res["winner_site_id"], "whitbourne")
        self.assertTrue(res["clears_switch_hurdle"])
        pair = _find_pair(res, "drive", "home")
        # Exact: (50/64)*(1) + (14/64)*(-3/2) - 2/25 = 29/64 - 2/25 = 597/1600
        # Upper: 1 - 2/25 = 23/25
        self.assertEqual(pair["utility_exact"], ["597/1600", "23/25"])
        self.assertEqual(res["pivotal_uncertainty"]["missing_mass"], 14 / 64)

    def test_64_member_28_unknown_36_decisive_crosses_zero_and_abstains(self):
        # 2^56 independent completions (> MAX_COMPLETIONS=1024), exact lower bound crosses 0.
        req = self._wn3_64_request(unknown_count=28, decisive_drive_count=36)
        t0 = time.perf_counter()
        res = evaluate_live_decision(**req)
        elapsed = time.perf_counter() - t0

        self.assertLess(elapsed, 0.5)
        self.assertNotIn("completion_budget_exceeded", res["reasons"])
        self.assertEqual(res["action"], "abstain")
        self.assertIsNone(res["winner_site_id"])
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "missing_mass")
        pair = _find_pair(res, "drive", "home")
        # Exact: (36/64)*(1) + (28/64)*(-3/2) - 2/25 = -6/64 - 2/25 = -139/800 < 0
        self.assertEqual(pair["utility_exact"], ["-139/800", "23/25"])

    def test_coupled_compatible_table_over_budget_triggers_completion_budget_exceeded(self):
        # Construct 11 binary unknowns coupled via an explicit _compatible table of 1025 rows (> MAX_COMPLETIONS).
        n_tokens = 11
        tok_names = [f"u{i}" for i in range(n_tokens)]
        compatible = []
        for mask in range(MAX_COMPLETIONS + 1):
            compatible.append({tok_names[i]: "1" if (mask >> i) & 1 else "0" for i in range(n_tokens)})
        req = _supported_drive_request(path_models=("stationary",))
        req["hypotheses"]["stationary"] = {
            "member_weights": {f"m{i}": f"1/{n_tokens}" for i in range(n_tokens)},
            "worlds": [
                {
                    "member": f"m{i}",
                    "draw": f"d{i}",
                    "weight": f"1/{n_tokens}",
                    "outcomes": {"home": "0", "drive": {"unknown": tok_names[i], "domain": ["0", "1"]}},
                }
                for i in range(n_tokens)
            ],
            "compatible": compatible,
        }
        res = evaluate_live_decision(**req)
        self.assertEqual(res["action"], "abstain")
        self.assertIsNone(res["winner_site_id"])
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "missing_mass")
        self.assertIn("completion_budget_exceeded", res["reasons"])

    def test_single_coupled_connected_component_over_budget_triggers_completion_budget_exceeded(self):
        # 11 worlds each have a distinct unknown token plus one shared token chaining them into one component
        # of size 2^12 = 4096 > MAX_COMPLETIONS=1024 (no explicit compatible table).
        n_worlds = 11
        worlds = []
        for i in range(n_worlds):
            worlds.append({
                "member": f"m{i}",
                "draw": f"d{i}",
                "weight": f"1/{n_worlds}",
                "outcomes": {
                    "home": {"unknown": "shared_tok", "domain": ["0", "1"]},
                    "drive": {"unknown": f"u_{i}", "domain": ["0", "1"]},
                },
            })
        req = _supported_drive_request(path_models=("stationary",))
        req["hypotheses"]["stationary"] = {
            "member_weights": {f"m{i}": f"1/{n_worlds}" for i in range(n_worlds)},
            "worlds": worlds,
        }
        res = evaluate_live_decision(**req)
        self.assertEqual(res["action"], "abstain")
        self.assertIsNone(res["winner_site_id"])
        self.assertEqual(res["pivotal_uncertainty"]["kind"], "missing_mass")
        self.assertIn("completion_budget_exceeded", res["reasons"])


if __name__ == "__main__":
    unittest.main()
