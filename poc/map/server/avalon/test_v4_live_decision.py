"""Offline regression tests for the live V4 stay/wait/drive engine (M6.5.4 / #845)."""

from copy import deepcopy
from fractions import Fraction
import json
import unittest

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from poc.map.server.avalon.v4_benchmarks import error_bounds, gap_phase
from poc.map.server.avalon.v4_event_success import evaluate_event_success
from poc.map.server.avalon.v4_live_decision import (
    LIVE_DECISION_SCHEMA_VERSION,
    LiveDecisionError,
    PROBABILITY_CLAIM_STATUS,
    build_751_opening_request,
    evaluate_live_decision,
    resolve_live_decision_payload,
)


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


if __name__ == "__main__":
    unittest.main()
