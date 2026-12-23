"""Regression tests for M6.7.1 (#849) real-trip and distant-event verification.

Self-contained checks run on every clean checkout without local provider caches.
Retained-cache checks run strictly read-only (`?mode=ro&immutable=1`) whenever
the local M3/M4/M5 stores are present, and skip explicitly when absent (never
silently substituting fixtures for release evidence).
"""

from __future__ import annotations

import json
import unittest

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from poc.map.server.avalon import m6_trip_verification as ver


class M6TripVerificationSelfContainedTests(unittest.TestCase):
    """Always-runnable pipeline, ADR 0001/0002, negative, and privacy checks."""

    def test_default_verification_runs_offline_without_network(self) -> None:
        result = ver.run_verification(require_retained=False)
        self.assertEqual(result["issue"], 849)
        self.assertEqual(result["provider_requests"], 0)
        self.assertEqual(result["provider_bytes"], 0)
        self.assertEqual(result["blocked_network_attempts"], 0)
        self.assertFalse(result["release_honesty"]["simulated_winner_satisfies_release"])
        self.assertEqual(result["release_honesty"]["probability_claim_status"], "uncalibrated-withheld")
        self.assertFalse(result["release_honesty"]["silent_fallback_permitted"])

        # Pipeline checks pass regardless of local retained cache presence.
        pipeline = result["live_m6_pipeline"]
        self.assertEqual(pipeline["plan_status"], "valid")
        self.assertAlmostEqual(pipeline["osrm_routing"]["outbound_duration_s"], 4179.7, places=1)
        self.assertAlmostEqual(pipeline["osrm_routing"]["return_duration_s"], 4112.2, places=1)
        self.assertFalse(pipeline["osrm_routing"]["straight_line_fallback_used"])
        self.assertEqual(pipeline["osrm_routing"]["geometry_status"], "unavailable_in_summary_reference")

        # Distant eclipse requests zero weather fetches and never invents weather.
        sched = pipeline["distant_eclipse_schedule"]
        self.assertEqual(sched["event_id"], ver.DISTANT_ECLIPSE_ID)
        self.assertEqual(sched["network_fetches"], 0)
        self.assertFalse(sched["invented_weather"])
        self.assertFalse(sched["download_permitted"])
        self.assertEqual(sched["next_useful_check_utc"], "2027-07-18T09:00:00Z")
        self.assertTrue(sched["next_useful_check_st_johns"].startswith("2027-07-18T06:30:00"))

        # Honest live V4 decision abstains (no fabricated winner).
        v4 = pipeline["live_v4_decision"]
        self.assertEqual(v4["action"], "abstain")
        self.assertIsNone(v4["winner_site_id"])
        self.assertIsNone(v4["recommended_site_id"])
        self.assertFalse(v4["demo_fallback_used"])
        self.assertEqual(v4["probability_claim_status"], "uncalibrated-withheld")

        # All negative guards pass.
        self.assertTrue(all(result["negative_guards"].values()))

        # Output contains no private filesystem paths or raw payload dumps.
        rendered = json.dumps(result)
        self.assertNotIn("/Users/", rendered)
        self.assertNotIn("m4-cache.sqlite", rendered)
        self.assertNotIn("m5-wn3.sqlite", rendered)
        self.assertNotIn("% chance", rendered.lower())
        self.assertNotIn("% probability", rendered.lower())

    def test_negative_invalid_inputs_rejected_without_silent_fallback(self) -> None:
        app = create_app()
        headers = {"content-type": "application/json"}
        with TestClient(app) as client:
            # Missing valid time or bad unit rejected cleanly by weather/check-schedule.
            bad_sched = client.post(
                "/avalon/weather/check-schedule",
                json={"event_id": "bad", "event_class": "eclipse"},
                headers=headers,
            )
            self.assertEqual(bad_sched.status_code, 400)

            # Unsupported observing plan field rejected.
            bad_plan = client.post(
                "/avalon/observing-plan/validate",
                json={"unexpected": True},
                headers=headers,
            )
            self.assertEqual(bad_plan.status_code, 400)

            # Unverified legal access forces abstain and hides recommendation.
            unknown_access = client.post(
                "/avalon/v4/live-decision",
                json={
                    "decision_cutoff_utc": ver.NEGATIVE_CUTOFF_UTC,
                    "as_of_utc": ver.NEGATIVE_CUTOFF_UTC,
                    "common_window": {
                        "start_utc": "2026-12-23T22:00:00Z",
                        "end_utc": "2026-12-23T23:00:00Z",
                    },
                    "home_policy_id": "home",
                    "evidence_kind": "retained",
                    "plan_mode": "live_plan",
                    "path_models": ["stationary", "advected", "advected-wide", "strips"],
                    "options": [
                        {
                            "policy_id": "home",
                            "site_id": "st-johns",
                            "kind": "stay",
                            "outbound_seconds": 0,
                            "return_seconds": 0,
                            "wait_seconds": 0,
                            "setup_seconds": 60,
                            "packup_seconds": 60,
                            "depart_utc": "2026-12-23T22:00:00Z",
                            "return_deadline_utc": "2026-12-24T01:00:00Z",
                            "access_status": "unknown",
                            "evidence_kind": "retained",
                        }
                    ],
                },
                headers=headers,
            )
            self.assertEqual(unknown_access.status_code, 200)
            body = unknown_access.json()
            self.assertEqual(body["action"], "abstain")
            self.assertIsNone(body["recommended_site_id"])
            self.assertFalse(body["demo_fallback_used"])

    def test_missing_retained_store_reports_unavailable_never_fixture(self) -> None:
        m3 = ver._load_m3_hrdps_trace(ver.Path("/nonexistent/m3-store"))
        m4 = ver._load_m4_hrdps_18z_trace(ver.Path("/nonexistent/m4-cache.sqlite"))
        wn3 = ver._load_wn3_windows_trace(ver.Path("/nonexistent/m5-wn3.sqlite"))
        self.assertEqual(m3["status"], "unavailable")
        self.assertEqual(m4["status"], "unavailable")
        self.assertEqual(wn3["status"], "unavailable")


@unittest.skipUnless(
    ver.M3_STORE_DIR.is_dir() and ver.M4_CACHE_PATH.is_file() and ver.M5_WN3_PATH.is_file(),
    "Local retained M3/M4/M5 stores absent; skipping retained-provider parity test",
)
class M6TripVerificationRetainedTests(unittest.TestCase):
    """Immutable read-only verification against real retained M3/M4/M5 captures."""

    def test_full_retained_provider_trace_and_abstentions(self) -> None:
        result = ver.run_verification(require_retained=True)
        self.assertEqual(result["immutable_stores_checked"], 3)
        self.assertEqual(result["blocked_network_attempts"], 0)

        retained = result["retained_inputs"]

        # 1. M3 Dec 22 00Z HRDPS (eligible at 20:00Z early cutoff)
        m3 = retained["m3_hrdps_00z"]
        self.assertEqual(m3["status"], "available")
        self.assertTrue(m3["eligible_at_early_cutoff"])
        self.assertEqual(m3["target_cloud_pct"], {"st-johns": 98.975, "whitbourne": 82.775})
        self.assertEqual(m3["whitbourne_minus_st_johns_pp"], -16.2)

        # 2. M4 Dec 22 18Z HRDPS (excluded at 20:00Z early cutoff; real run revision)
        m4 = retained["m4_hrdps_18z"]
        self.assertEqual(m4["status"], "available")
        r01 = m4["readings"]["2026-12-23T01:00:00Z"]
        self.assertFalse(r01["eligible_at_early_cutoff"])
        self.assertTrue(r01["eligible_at_negative_cutoff"])
        self.assertEqual(r01["cloud_pct"], {"st-johns": 82.475, "whitbourne": 82.475})
        r03 = m4["readings"]["2026-12-23T03:00:00Z"]
        self.assertEqual(r03["whitbourne_minus_st_johns_pp"], -20.8)

        # 3. JPL Horizons DE441 Sun/Moon
        jpl = retained["jpl_horizons_sun_moon"]
        self.assertEqual(jpl["status"], "available")
        self.assertTrue(jpl["eligible_at_early_cutoff"])
        self.assertGreater(jpl["geometry_at_01z"]["moon"]["st-johns"]["altitude_deg"], 60.0)
        self.assertLess(jpl["geometry_at_01z"]["sun"]["st-johns"]["altitude_deg"], -45.0)

        # 4. Native 64-member WeatherNext 3 (3 windows + early cutoff + unknown revision)
        wn3 = retained["m5_wn3_64_members"]
        self.assertEqual(wn3["status"], "available")
        self.assertFalse(wn3["eligible_at_early_cutoff"])
        self.assertEqual(wn3["early_cutoff_present_values"], 0)
        self.assertEqual(wn3["unknown_revision_present_values"], 0)
        self.assertEqual(wn3["windows"]["overlap_01z_02z_leads_7_8"]["paired_complete_members"], 42)
        self.assertEqual(wn3["windows"]["pinned_751_11z_12z_leads_17_18"]["paired_complete_members"], 36)
        self.assertEqual(wn3["windows"]["dec23_evening_22z_23z_leads_28_29"]["paired_complete_members"], 0)

        # 5. Expired NOAA SWPC OVATION (native zero when fresh, suppressed when expired)
        aurora = retained["noaa_swpc_ovation_expired"]
        self.assertEqual(aurora["status"], "suppressed_expired")
        self.assertTrue(aurora["loaded_when_fresh"])
        self.assertTrue(aurora["suppressed_when_expired"])
        self.assertEqual(aurora["native_avalon_values_when_fresh"], {"st-johns": 0, "whitbourne": 0})
        self.assertFalse(aurora["stale_advice_shown"])

        # 6. Actionable comparison recorded WITHOUT substituting a simulated winner
        comp = result["actionable_provider_comparison"]
        self.assertEqual(comp["status"], "available")
        self.assertFalse(comp["automated_drive_winner"])
        self.assertFalse(comp["simulated_winner_substituted"])
        self.assertEqual(comp["hrdps_00z_diff_pp"], -16.2)

        # 7. Pinned #751 parity preserved
        self.assertEqual(result["pinned_751_comparison"]["pairedMembers"], 36)
        self.assertEqual(result["pinned_751_comparison"]["nativeValues"], 1024)
        self.assertEqual(result["pinned_751_comparison"]["eventMissingMass"], 1)


if __name__ == "__main__":
    unittest.main()
