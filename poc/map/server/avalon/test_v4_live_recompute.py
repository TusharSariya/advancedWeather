"""Offline regression tests for departure & en-route V4 recompute (M6.5.5 / #846)."""

from copy import deepcopy
import json
import unittest

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from poc.map.server.avalon.v4_live_recompute import (
    LiveRecomputeError,
    PROBABILITY_CLAIM_STATUS,
    RECOMPUTE_SCHEMA_VERSION,
    build_751_parked_stop_request,
    evaluate_recompute,
    freeze_decision,
    resolve_recompute_payload,
    verify_decision_chain,
)


def _stj_whb_update(
    snapshot_id: str,
    *,
    issued: str,
    published: str,
    receipt: str,
    parent_receipts: list[str] | None = None,
    expires: str = "2026-12-24T04:00:00Z",
    valid: str = "2026-12-23T23:30:00Z",
    interval: list[str] | None = None,
) -> dict:
    iv = interval or ["2026-12-23T22:00:00Z", valid]
    return {
        "feed": "whb-cloud",
        "snapshotId": snapshot_id,
        "source": "synthetic-cloud",
        "model": "fixture-cloud",
        "field": "cloud",
        "statistic": "deterministic",
        "grid": "synthetic",
        "initialization": "2026-12-23T18:00:00Z",
        "issued": issued,
        "published": published,
        "receipt": receipt,
        "parentReceipts": parent_receipts or [],
        "expires": expires,
        "ready": True,
        "revision": snapshot_id,
        "validTimes": [valid],
        "cachedTimes": [valid],
        "intervals": {valid: iv},
    }


def _home_departure_request(
    *,
    prior_decision: dict,
    cutoff_utc: str = "2026-12-23T21:00:00Z",
    received_updates: list[dict] | None = None,
    signal_action: str = "delayed_departure",
    delayed_deadline_utc: str = "2026-12-24T02:00:00Z",
    include_hypotheses: bool = True,
    plan_mode: str = "simulation",
    evidence_kind: str = "simulation",
) -> dict:
    req: dict = {
        "prior_decision": prior_decision,
        "stage": "home_departure",
        "location_status": "home",
        "decision_cutoff_utc": cutoff_utc,
        "as_of_utc": cutoff_utc,
        "common_window": {
            "start_utc": "2026-12-23T22:30:00Z",
            "end_utc": "2026-12-23T23:30:00Z",
        },
        "received_updates": received_updates or [],
        "signal_config": {
            "feed": "whb-cloud",
            "previous_snapshot": "whb-initial-2000",
            "signals": {"whb-update-2105": "clearing"},
            "arrival": "2026-12-23T22:00:00Z",
            "setup": "2026-12-23T22:30:00Z",
            "end": "2026-12-23T23:30:00Z",
            "action_map": {
                "clearing": signal_action,
                "stale": "recheck",
                "absent": "recheck",
                "uninformative": "recheck",
            },
        },
        "departure_options": [
            {
                "choice": "stay",
                "policy_id": "home",
                "site_id": "st-johns",
                "outbound_seconds": 0,
                "return_seconds": 0,
                "wait_seconds": 0,
                "setup_seconds": 60,
                "packup_seconds": 60,
                "depart_utc": "2026-12-23T22:25:00Z",
                "return_deadline_utc": "2026-12-24T02:00:00Z",
                "access_status": "verified_open",
                "viewing_direction_status": "clear",
            },
            {
                "choice": "recheck",
                "policy_id": "recheck-home",
                "site_id": "st-johns",
                "wait_seconds": 600,
                "next_recheck_utc": "2026-12-23T21:20:00Z",
            },
            {
                "choice": "delayed_departure",
                "policy_id": "delayed-whb",
                "site_id": "whitbourne",
                "outbound_seconds": 1800,
                "return_seconds": 1800,
                "wait_seconds": 900,
                "setup_seconds": 60,
                "packup_seconds": 60,
                "depart_utc": "2026-12-23T21:30:00Z",
                "return_deadline_utc": delayed_deadline_utc,
                "access_status": "verified_open",
                "viewing_direction_status": "clear",
            },
        ],
        "prices": {
            "preferred_drive_hours": "1",
            "drive": "0.08",
            "excess": "0.04",
            "wait": "0.05",
            "regret": "0.20",
        },
        "switch_hurdle": "0.15",
        "evidence_kind": evidence_kind,
        "plan_mode": plan_mode,
        "path_models": ["stationary"],
        "require_all_path_models": False,
    }
    if include_hypotheses:
        req["hypotheses"] = {
            "stationary": {
                "member_weights": {"m0": "1/2", "m1": "1/2"},
                "worlds": [
                    {
                        "member": "m0",
                        "draw": "w0",
                        "weight": "1/2",
                        "outcomes": {"home": "0", "delayed-whb": "1"},
                    },
                    {
                        "member": "m1",
                        "draw": "w1",
                        "weight": "1/2",
                        "outcomes": {"home": "0", "delayed-whb": "1"},
                    },
                ],
            }
        }
    return req


class V4LiveRecomputeTest(unittest.TestCase):
    # ------------------------------------------------------------------
    # CRITICAL 1: Identical received histories imply identical actions
    # ------------------------------------------------------------------

    def test_identical_received_histories_imply_identical_actions_across_hidden_worlds(self):
        for qualifier in ("informative", "late", "absent", "uninformative", "expired"):
            with self.subTest(qualifier=qualifier):
                early = resolve_recompute_payload(
                    build_751_parked_stop_request(qualifier=qualifier, hidden_world="early")
                )
                late = resolve_recompute_payload(
                    build_751_parked_stop_request(qualifier=qualifier, hidden_world="late")
                )
                for field in (
                    "signal",
                    "action",
                    "desired_action_from_signal",
                    "fallback_applied",
                    "recommended_site_id",
                    "drive_hours",
                    "drive_hours_exact",
                    "wait_hours",
                    "wait_hours_exact",
                ):
                    self.assertEqual(early[field], late[field], f"Mismatch on {field} for {qualifier}")
                self.assertTrue(early["measurable_policy"]["depends_only_on_received_history"])
                self.assertFalse(early["measurable_policy"]["latent_outcomes_inspected_at_choice"])
                self.assertTrue(early["adaptive_comparison"]["all_worlds_same_action"])

    def test_pooled_adaptive_worlds_never_peek_at_hidden_outcome(self):
        res = resolve_recompute_payload(build_751_parked_stop_request(qualifier="informative"))
        ac = res["adaptive_comparison"]
        self.assertTrue(ac["all_worlds_same_action"])
        self.assertEqual({c["action"] for c in ac["per_world_choices"]}, {"continue"})
        self.assertEqual(sorted(ac["same_stop_candidates"]), ["continue", "return"])
        self.assertEqual(sorted(ac["original_candidates"]), ["direct", "home"])
        self.assertIn("continue", ac["recheck_vs_same_stop"])
        self.assertIn("return", ac["recheck_vs_same_stop"])
        self.assertIsNotNone(ac["recheck_vs_home"])

    # ------------------------------------------------------------------
    # CRITICAL 2: Late update cannot rewrite initial recommendation
    # ------------------------------------------------------------------

    def test_late_update_cannot_rewrite_initial_decision_2026_12_23_2100z(self):
        d0 = freeze_decision(
            {
                "decision_id": "v4dec-20261223-2100z",
                "decision_cutoff_utc": "2026-12-23T21:00:00Z",
                "status": "abstain",
                "action": "abstain",
                "recommended_site_id": None,
                "margin_range": [-0.25, 0.40],
                "drive_hours": 0.0,
                "wait_hours": 0.0,
                "evidence_kind": "simulation",
                "has_simulation": True,
                "received_snapshot_ids": ["whb-initial-2000"],
                "signal": "stale",
            }
        )
        d0_before = deepcopy(d0)
        d0_sha_before = d0["decision_sha256"]

        late_update = _stj_whb_update(
            "whb-update-2105",
            issued="2026-12-23T21:01:00Z",
            published="2026-12-23T21:03:00Z",
            receipt="2026-12-23T21:05:00Z",
        )

        # Replay at 21:00Z: the 21:05Z update MUST be excluded as late.
        d0_replay = resolve_recompute_payload(
            _home_departure_request(
                prior_decision=d0,
                cutoff_utc="2026-12-23T21:00:00Z",
                received_updates=[late_update],
            )
        )
        self.assertEqual(d0_replay["exclusions_by_kind"]["late"], ["whb-update-2105"])
        self.assertEqual(d0_replay["signal"], "absent")
        self.assertEqual(d0_replay["action"], "recheck")
        self.assertEqual(d0_replay["received_snapshot_ids"], [])
        self.assertIn("late_updates_excluded", d0_replay["reasons"])
        self.assertEqual(d0, d0_before)
        self.assertEqual(d0["decision_sha256"], d0_sha_before)

        # Recompute at 21:10Z: creates NEW linked revision D1 without mutating D0.
        d1 = resolve_recompute_payload(
            _home_departure_request(
                prior_decision=d0,
                cutoff_utc="2026-12-23T21:10:00Z",
                received_updates=[late_update],
            )
        )
        self.assertEqual(d0, d0_before)
        self.assertEqual(d0["decision_sha256"], d0_sha_before)
        self.assertEqual(d1["parent_decision_id"], d0["decision_id"])
        self.assertEqual(d1["prior_decision_sha256"], d0_sha_before)
        self.assertTrue(d1["prior_decision_preserved"])
        self.assertNotEqual(d1["decision_id"], d0["decision_id"])
        self.assertEqual(d1["revision_index"], 1)
        self.assertEqual(d1["signal"], "clearing")
        self.assertEqual(d1["action"], "delayed_departure")
        self.assertEqual(d1["recommended_site_id"], "whitbourne")
        self.assertEqual(d1["exclusions_by_kind"]["late"], [])
        self.assertEqual(d1["received_snapshot_ids"], ["whb-update-2105"])
        self.assertEqual(d1["display_timezone"], "America/St_Johns")
        self.assertEqual(d1["decision_cutoff_local"]["zone"], "NST")

        diff = d1["revision_diff"]
        self.assertEqual(diff["parent_decision_id"], d0["decision_id"])
        self.assertEqual(diff["new_decision_id"], d1["decision_id"])
        self.assertEqual(diff["cutoff_changed"]["elapsed_seconds"], 600.0)
        self.assertEqual(diff["received_updates_delta"]["added_snapshot_ids"], ["whb-update-2105"])
        self.assertTrue(diff["received_updates_delta"]["signal_changed"])
        self.assertTrue(diff["action_changed"]["changed"])
        self.assertEqual(diff["action_changed"]["from_action"], "abstain")
        self.assertEqual(diff["action_changed"]["to_action"], "delayed_departure")
        self.assertTrue(diff["explanation"])
        self.assertEqual(d1["prior_snapshot"], d0_before)

        chain_check = verify_decision_chain([d0, d1])
        self.assertTrue(chain_check["valid"])
        self.assertEqual(chain_check["length"], 2)

        # Mutating D0 invalidates chain verification and future recomputes.
        tampered = deepcopy(d0)
        tampered["action"] = "drive"
        with self.assertRaises(LiveRecomputeError) as ctx:
            verify_decision_chain([tampered, d1])
        self.assertEqual(ctx.exception.code, "prior_decision_tampered")
        with self.assertRaises(LiveRecomputeError) as ctx2:
            resolve_recompute_payload(
                _home_departure_request(prior_decision=tampered, cutoff_utc="2026-12-23T21:10:00Z")
            )
        self.assertEqual(ctx2.exception.code, "prior_decision_tampered")

    # ------------------------------------------------------------------
    # CRITICAL 3: #751 parked stop parity (`continue` vs `return`)
    # ------------------------------------------------------------------

    def test_751_parked_stop_parity_continue_and_return(self):
        cont = resolve_recompute_payload(build_751_parked_stop_request(qualifier="informative"))
        self.assertEqual(cont["schema_version"], RECOMPUTE_SCHEMA_VERSION)
        self.assertEqual(cont["action"], "continue")
        self.assertEqual(cont["signal"], "opening-update")
        self.assertEqual(cont["recommended_site_id"], "whitbourne")
        self.assertEqual(cont["drive_hours"], 1.0)
        self.assertEqual(cont["drive_hours_exact"], "1/1")
        self.assertEqual(cont["wait_hours"], 0.1)
        self.assertEqual(cont["wait_hours_exact"], "1/10")
        self.assertFalse(cont["fallback_applied"])
        self.assertTrue(cont["explicit_choices"]["recheck"]["available"])
        self.assertTrue(cont["explicit_choices"]["continue"]["available"])
        self.assertTrue(cont["explicit_choices"]["return"]["available"])
        self.assertFalse(cont["explicit_choices"]["delayed_departure"]["available"])
        self.assertEqual(cont["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertFalse(cont["silent_fallback_permitted"])
        self.assertFalse(cont["demo_fallback_used"])
        self.assertTrue(cont["has_simulation"])
        self.assertEqual(cont["handoff_targets"], ["M6.6.3/#848"])

        for q, expected_sig in (
            ("late", "stale"),
            ("absent", "absent"),
            ("uninformative", "uninformative"),
            ("expired", "stale"),
        ):
            with self.subTest(qualifier=q):
                ret = resolve_recompute_payload(build_751_parked_stop_request(qualifier=q))
                self.assertEqual(ret["action"], "return")
                self.assertEqual(ret["signal"], expected_sig)
                self.assertEqual(ret["recommended_site_id"], "st-johns")
                self.assertEqual(ret["drive_hours"], 0.4)
                self.assertEqual(ret["drive_hours_exact"], "2/5")
                self.assertEqual(ret["wait_hours"], 0.1)
                self.assertEqual(ret["wait_hours_exact"], "1/10")
                if q == "late":
                    self.assertEqual(ret["exclusions_by_kind"]["late"], ["cloud-revision"])
                if q == "expired":
                    self.assertTrue(ret["exclusions_by_kind"]["expired"])

    # ------------------------------------------------------------------
    # Multi-step chain D0 -> D1 (home_departure) -> D2 (parked_stop)
    # ------------------------------------------------------------------

    def test_multi_step_immutable_chain_home_to_parked_stop(self):
        d0 = freeze_decision(
            {
                "decision_id": "v4dec-chain-root",
                "decision_cutoff_utc": "2027-01-11T00:00:00Z",
                "status": "abstain",
                "action": "abstain",
                "evidence_kind": "simulation",
                "has_simulation": True,
            }
        )
        d1 = evaluate_recompute(
            prior_decision=d0,
            stage="home_departure",
            location_status="home",
            decision_cutoff_utc="2027-01-11T00:30:00Z",
            common_window={
                "start_utc": "2027-01-11T01:00:00Z",
                "end_utc": "2027-01-11T02:00:00Z",
            },
            received_updates=[],
            signal_config={
                "feed": "branch-cloud",
                "previous_snapshot": "cloud-initial",
                "signals": {"cloud-revision": "opening-update"},
                "arrival": "2027-01-11T01:00:00Z",
                "setup": "2027-01-11T01:15:00Z",
                "end": "2027-01-11T02:00:00Z",
                "action_map": {
                    "opening-update": "delayed_departure",
                    "stale": "recheck",
                    "absent": "recheck",
                    "uninformative": "recheck",
                },
            },
            departure_options=[
                {"choice": "recheck", "site_id": "st-johns", "wait_seconds": 600},
                {"choice": "delayed_departure", "site_id": "whitbourne", "outbound_seconds": 1800, "return_seconds": 1800},
            ],
            evidence_kind="simulation",
            plan_mode="simulation",
        )
        self.assertEqual(d1["action"], "recheck")
        self.assertEqual(d1["revision_index"], 1)

        stop_req = build_751_parked_stop_request(qualifier="informative")
        stop_req["prior_decision"] = d1
        d2 = resolve_recompute_payload(stop_req)
        self.assertEqual(d2["revision_index"], 2)
        self.assertEqual(d2["parent_decision_id"], d1["decision_id"])
        self.assertEqual(d2["action"], "continue")

        verified = verify_decision_chain([d0, d1, d2])
        self.assertTrue(verified["valid"])
        self.assertEqual(verified["length"], 3)
        self.assertEqual(verified["root_decision_id"], d0["decision_id"])
        self.assertEqual(verified["head_decision_id"], d2["decision_id"])

    # ------------------------------------------------------------------
    # Negative cases & fail-closed guards
    # ------------------------------------------------------------------

    def test_unparked_en_route_recheck_forbidden(self):
        for bad_loc in ("driving", "en_route_unparked", "unparked", "moving", "illegal_stop", "shoulder"):
            with self.subTest(location_status=bad_loc):
                req = build_751_parked_stop_request(qualifier="informative")
                req["location_status"] = bad_loc
                with self.assertRaises(LiveRecomputeError) as ctx:
                    resolve_recompute_payload(req)
                self.assertEqual(ctx.exception.code, "unparked_en_route_recheck_forbidden")

    def test_return_deadline_violation_forces_return(self):
        req = build_751_parked_stop_request(
            qualifier="informative",
            return_deadline_utc="2027-01-11T02:00:00Z",  # continue home_at is 02:26Z!
        )
        res = resolve_recompute_payload(req)
        self.assertEqual(res["action"], "return")
        self.assertTrue(res["fallback_applied"])
        self.assertIn("return_deadline_exceeded", res["fallback_reason"])
        self.assertFalse(res["explicit_choices"]["continue"]["available"])
        self.assertEqual(res["drive_hours"], 0.4)

    def test_closed_or_unknown_access_on_continue_forces_return(self):
        for access in ("closed", "unknown"):
            with self.subTest(access=access):
                req = build_751_parked_stop_request(qualifier="informative", continue_access_status=access)
                res = resolve_recompute_payload(req)
                self.assertEqual(res["action"], "return")
                self.assertTrue(res["fallback_applied"])
                self.assertFalse(res["explicit_choices"]["continue"]["available"])

    def test_missing_fallback_signals_rejected(self):
        req = build_751_parked_stop_request(qualifier="informative")
        req["signal_config"]["action_map"] = {"opening-update": "continue"}
        with self.assertRaises(LiveRecomputeError) as ctx:
            resolve_recompute_payload(req)
        self.assertEqual(ctx.exception.code, "missing_fallback_signals")

    def test_non_monotonic_cutoff_rejected(self):
        req = build_751_parked_stop_request(qualifier="informative")
        req["decision_cutoff_utc"] = "2027-01-10T23:55:00Z"  # before D0 2027-01-11T00:00:00Z
        with self.assertRaises(LiveRecomputeError) as ctx:
            resolve_recompute_payload(req)
        self.assertEqual(ctx.exception.code, "non_monotonic_cutoff")

    def test_simulation_disallowed_for_live_plan(self):
        req = build_751_parked_stop_request(qualifier="informative")
        req["plan_mode"] = "live_plan"
        with self.assertRaises(LiveRecomputeError) as ctx:
            resolve_recompute_payload(req)
        self.assertEqual(ctx.exception.code, "simulation_disallowed_for_non_simulation_plan")

    def test_private_coordinates_and_uncalibrated_probability_rejected(self):
        bad_coord = build_751_parked_stop_request(qualifier="informative")
        bad_coord["metadata"] = {"latitude": 47.5615}
        with self.assertRaises(LiveRecomputeError) as ctx:
            resolve_recompute_payload(bad_coord)
        self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        bad_pair = build_751_parked_stop_request(qualifier="informative")
        bad_pair["metadata"] = {"note": "near 47.5615, -52.7126"}
        with self.assertRaises(LiveRecomputeError) as ctx2:
            resolve_recompute_payload(bad_pair)
        self.assertEqual(ctx2.exception.code, "private_coordinates_forbidden")

        bad_prob = build_751_parked_stop_request(qualifier="informative")
        bad_prob["metadata"] = {"trip_success_probability": 0.85}
        with self.assertRaises(LiveRecomputeError) as ctx3:
            resolve_recompute_payload(bad_prob)
        self.assertEqual(ctx3.exception.code, "uncalibrated_probability_forbidden")

    # ------------------------------------------------------------------
    # Loopback HTTP route: POST /avalon/v4/recompute
    # ------------------------------------------------------------------

    def test_loopback_recompute_route(self):
        client = TestClient(create_app())
        payload = build_751_parked_stop_request(qualifier="informative")
        resp = client.post("/avalon/v4/recompute", json=payload)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("cache-control"), "no-store")
        body = resp.json()
        self.assertEqual(body["schema_version"], RECOMPUTE_SCHEMA_VERSION)
        self.assertEqual(body["action"], "continue")
        self.assertTrue(body["prior_decision_preserved"])
        self.assertEqual(body["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

        # Unparked driving check -> 400
        bad_drive = deepcopy(payload)
        bad_drive["location_status"] = "driving"
        r_drive = client.post("/avalon/v4/recompute", json=bad_drive)
        self.assertEqual(r_drive.status_code, 400)
        self.assertEqual(r_drive.json()["code"], "unparked_en_route_recheck_forbidden")

        # Private coordinate -> 400
        bad_coord = deepcopy(payload)
        bad_coord["metadata"] = {"longitude": -52.7126}
        r_coord = client.post("/avalon/v4/recompute", json=bad_coord)
        self.assertEqual(r_coord.status_code, 400)
        self.assertEqual(r_coord.json()["code"], "private_coordinates_forbidden")

        # Uncalibrated probability -> 400
        bad_prob = deepcopy(payload)
        bad_prob["metadata"] = {"trip_success_probability": 0.9}
        r_prob = client.post("/avalon/v4/recompute", json=bad_prob)
        self.assertEqual(r_prob.status_code, 400)
        self.assertEqual(r_prob.json()["code"], "uncalibrated_probability_forbidden")

        # Duplicate JSON key -> 400
        dup_raw = '{"stage":"parked_stop","stage":"parked_stop"}'
        r_dup = client.post(
            "/avalon/v4/recompute",
            content=dup_raw,
            headers={"content-type": "application/json"},
        )
        self.assertEqual(r_dup.status_code, 400)
        self.assertEqual(r_dup.json()["code"], "malformed_json")

        # Cross-origin -> 403
        r_cors = client.post(
            "/avalon/v4/recompute",
            json=payload,
            headers={"origin": "https://evil.example"},
        )
        self.assertEqual(r_cors.status_code, 403)


if __name__ == "__main__":
    unittest.main()
