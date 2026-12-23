"""Regression tests for event-specific V4 observing success (M6.5.3 / #844)."""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
from math import log
from pathlib import Path
import sqlite3
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from .event_geometry import EventSpec, PUBLIC_SITES, utc
from .observing_methods import ExposureSegment
from .routes import register
from .site_viewing_direction import evaluate_sites_viewing_direction
from .test_observing_methods import BAND, sample as opt_sample
from .test_v4_live_scenarios import (
    CUTOFF_UTC,
    EXPIRES_UTC,
    RECEIPT_UTC,
    RUN_UTC,
    T17_UTC,
    T18_UTC,
    _make_live_request,
    _make_wn3_result,
)
from .v4_detection import Episode, Object as DetectionObject, Visual
from .v4_event_success import (
    DEFAULT_CLEAR_MIN_FRACTION,
    DEFAULT_OVERCAST_MAX_FRACTION,
    EVENT_SUCCESS_SCHEMA_VERSION,
    OBSERVING_MODES,
    EventSuccessError,
    build_mode_world_table,
    compare_with_m5_replay,
    evaluate_detection_episode,
    evaluate_event_success,
    resolve_event_success_payload,
)
from .v4_exposures import Margin, Segment, Window, clearance
from .v4_live_scenarios import (
    SCENARIOS_SCHEMA_VERSION,
    build_matched_directional_scenarios,
    build_scenarios_from_retained_wn3,
)
from .v4_worlds import Unknown
from .wn3_refresh import CandidateSite
from .test_object_geometry import FIELD, MID, RECEIPT as OBJ_RECEIPT


NEGATIVE_CUTOFF_21Z = "2026-12-23T21:00:00Z"


def _simple_opening(
    start_utc: str,
    end_utc: str,
    *,
    site_id: str = "st-johns",
    possible_start_utc: str | None = None,
    possible_end_utc: str | None = None,
    access_status: str = "open",
) -> list[dict]:
    return [{
        "world_id": "short-opening-01",
        "member_id": 0,
        "member_label": "member-00",
        "weight": "1",
        "sites": {
            site_id: {
                "access_status": access_status,
                "clear_intervals": [{"start_utc": start_utc, "end_utc": end_utc}],
                "possible_intervals": [{
                    "start_utc": possible_start_utc or start_utc,
                    "end_utc": possible_end_utc or end_utc,
                }],
            }
        },
    }]


def _simple_event(
    event_class: str,
    event_id: str,
    start_utc: str,
    end_utc: str,
    *,
    site_id: str = "st-johns",
    evidence_kind: str = "simulation",
    **extra,
) -> dict:
    site_extra = extra.pop("site_extra", {})
    site_rec = {
        "site_id": site_id,
        "status": "available",
        "intervals": [{"start_utc": start_utc, "end_utc": end_utc}],
        **site_extra,
    }
    return {
        "event_class": event_class,
        "event_id": event_id,
        "evidence_kind": evidence_kind,
        "release_utc": RUN_UTC,
        "received_utc": extra.pop("received_utc", "2026-12-23T00:10:00Z"),
        "expires_utc": EXPIRES_UTC,
        "sites": {site_id: site_rec},
        **extra,
    }


def _make_751_like_scenarios() -> dict:
    """Build a synthetic 64-member St. John's + Whitbourne scenario matching #751 leads."""
    req = _make_live_request(sites=["st-johns", "whitbourne"], cutoff_utc=CUTOFF_UTC, evidence_kind="retained")

    def _fill(member_id: int, site_id: str, valid_utc: str):
        if member_id < 36:
            return (0.0, 0.0, 0.0, 0.0)
        if member_id < 56:
            return (0.8, 0.5, 0.2, 0.9)
        return (None, None, None, None)

    wn3 = _make_wn3_result(fill_fn=_fill)
    return build_matched_directional_scenarios(req, wn3, None, now_utc=CUTOFF_UTC)


def _build_app() -> FastAPI:
    app = FastAPI()
    register(app)
    return app


class EventSuccessCoreInvariantsTest(unittest.TestCase):
    def test_short_opening_passes_recording_but_misses_scheduled_exposure(self):
        # Clear opening is 01:05Z–01:07Z (120 s). Fixed exposure starts at 01:10Z (60 s).
        # Continuous recording needs 90 s -> PASS; scheduled exposure at 01:10Z -> FAIL.
        openings = _simple_opening("2026-12-23T01:05:00Z", "2026-12-23T01:07:00Z")
        event = _simple_event("planets", "evt-jup-01", "2026-12-23T01:00:00Z", "2026-12-23T01:30:00Z")
        session = {
            "window_start_utc": "2026-12-23T01:00:00Z",
            "window_end_utc": "2026-12-23T01:30:00Z",
            "setup_seconds": 0,
            "pack_up_seconds": 0,
            "recording_duration_seconds": 90,
            "exposure_duration_seconds": 60,
            "visual_duration_seconds": 90,
            "telescope_duration_seconds": 90,
            "scheduled_start_utc": "2026-12-23T01:10:00Z",
        }
        res = evaluate_event_success(
            openings=openings,
            event_visibility=event,
            session=session,
            decision_cutoff_utc="2026-12-23T00:50:00Z",
        )
        modes = res["worlds"][0]["sites"]["st-johns"]["modes"]
        self.assertEqual(modes["continuous_recording"]["status"], "pass")
        self.assertEqual(modes["continuous_recording"]["quality"], 1.0)
        self.assertEqual(modes["scheduled_exposure"]["status"], "fail")
        self.assertEqual(modes["scheduled_exposure"]["quality"], 0.0)
        self.assertEqual(modes["scheduled_exposure"]["reason"], "scheduled_exposure_missed_opening")
        self.assertEqual(res["probability_claim_status"], "uncalibrated-withheld")
        self.assertFalse(res["silent_fallback_permitted"])
        self.assertFalse(res["demo_fallback_used"])
        self.assertEqual(res["handoff_target"], "M6.5.4/#845")

    def test_short_opening_shorter_than_fixed_exposure_also_splits(self):
        # Clear opening is 01:05Z–01:06:30Z (90 s), aligned with scheduled start 01:05Z.
        # Recording needs 60 s (PASS), fixed exposure needs 180 s (FAIL).
        openings = _simple_opening("2026-12-23T01:05:00Z", "2026-12-23T01:06:30Z")
        event = _simple_event("deep_sky", "evt-m31-01", "2026-12-23T01:00:00Z", "2026-12-23T01:30:00Z")
        session = {
            "window_start_utc": "2026-12-23T01:00:00Z",
            "window_end_utc": "2026-12-23T01:30:00Z",
            "recording_duration_seconds": 60,
            "exposure_duration_seconds": 180,
            "scheduled_start_utc": "2026-12-23T01:05:00Z",
        }
        res = evaluate_event_success(
            openings=openings,
            event_visibility=event,
            session=session,
            decision_cutoff_utc="2026-12-23T00:50:00Z",
        )
        modes = res["worlds"][0]["sites"]["st-johns"]["modes"]
        self.assertEqual(modes["continuous_recording"]["status"], "pass")
        self.assertEqual(modes["scheduled_exposure"]["status"], "fail")

    def test_unsupported_optics_yield_unknown_only_for_affected_mode(self):
        openings = _simple_opening("2026-12-23T01:00:00Z", "2026-12-23T01:30:00Z")
        event = _simple_event("planets", "evt-jup-02", "2026-12-23T01:00:00Z", "2026-12-23T01:30:00Z")
        session = {
            "window_start_utc": "2026-12-23T01:00:00Z",
            "window_end_utc": "2026-12-23T01:30:00Z",
            "recording_duration_seconds": 60,
            "exposure_duration_seconds": 60,
            "scheduled_start_utc": "2026-12-23T01:05:00Z",
        }
        # Missing/unqualified seeing and missing dew affect ONLY telescope.
        for bad_optics, expected_reason in (
            ({"seeing_qualified": None, "max_blur_arcsec": 2.0, "blur_arcsec_bounds": None}, "blur_unknown"),
            ({"seeing_qualified": False, "max_blur_arcsec": 2.0}, "seeing_unqualified"),
            ({"seeing_supported": False}, "seeing_unsupported"),
            ({"dew_supported": False}, "dew_unsupported"),
            ({"min_dew_margin_c": 2.0, "dew_margin_c_bounds": None}, "dew_margin_unknown"),
        ):
            with self.subTest(reason=expected_reason):
                res = evaluate_event_success(
                    openings=openings,
                    event_visibility=event,
                    session=session,
                    optics=bad_optics,
                    decision_cutoff_utc="2026-12-23T00:50:00Z",
                )
                modes = res["worlds"][0]["sites"]["st-johns"]["modes"]
                self.assertEqual(modes["telescope"]["status"], "unknown")
                self.assertIsNone(modes["telescope"]["quality"])
                self.assertEqual(modes["telescope"]["reason"], expected_reason)
                self.assertIsNotNone(modes["telescope"]["unknown_token"])
                # Unaffected modes remain PASS.
                self.assertEqual(modes["visual"]["status"], "pass")
                self.assertEqual(modes["continuous_recording"]["status"], "pass")
                self.assertEqual(modes["scheduled_exposure"]["status"], "pass")

                # Verify v4_worlds bridge keeps telescope unknown as Unknown(0, 1).
                jw = build_mode_world_table(res, mode="telescope")
                self.assertEqual(jw.unknown_weight(), Fraction(1))
                self.assertIsInstance(jw.worlds[0].qualities[0], Unknown)
                jw_vis = build_mode_world_table(res, mode="visual")
                self.assertEqual(jw_vis.unknown_weight(), Fraction(0))

    def test_causal_trigger_never_peeks_at_future_or_expired_observations(self):
        openings = _simple_opening("2026-12-23T01:10:00Z", "2026-12-23T01:20:00Z")
        event = _simple_event("planets", "evt-trig-01", "2026-12-23T01:00:00Z", "2026-12-23T01:30:00Z")
        session = {
            "window_start_utc": "2026-12-23T01:00:00Z",
            "window_end_utc": "2026-12-23T01:30:00Z",
            "recording_duration_seconds": 60,
            "exposure_duration_seconds": 120,
            "trigger": {
                "checks": ["2026-12-23T01:05:00Z"],
                "value": "clear",
                "delay_seconds": 300,
            },
            # Observation received AFTER the 01:05Z check -> cannot trigger!
            "observations": [{
                "value": "clear",
                "observed_utc": "2026-12-23T01:04:00Z",
                "received_utc": "2026-12-23T01:06:00Z",
                "expires_utc": "2026-12-23T01:20:00Z",
            }],
        }
        res = evaluate_event_success(
            openings=openings,
            event_visibility=event,
            session=session,
            decision_cutoff_utc="2026-12-23T00:50:00Z",
        )
        modes = res["worlds"][0]["sites"]["st-johns"]["modes"]
        self.assertEqual(modes["continuous_recording"]["status"], "pass")
        self.assertEqual(modes["scheduled_exposure"]["status"], "fail")
        self.assertEqual(modes["scheduled_exposure"]["timing"]["policy_reason"], "no usable trigger")


class EventClassGuardsTest(unittest.TestCase):
    def test_solar_partial_never_satisfies_totality_and_carries_nasa_safety_notice(self):
        openings = _simple_opening("2026-12-23T15:00:00Z", "2026-12-23T17:00:00Z")
        event = _simple_event(
            "eclipse",
            "evt-sol-2026",
            "2026-12-23T15:00:00Z",
            "2026-12-23T17:00:00Z",
            subtype="solar",
            global_phase="total",
            required_phase="total",
            protection_supported=True,
            site_extra={"phase": "partial", "has_totality": False},
        )
        session = {
            "window_start_utc": "2026-12-23T15:00:00Z",
            "window_end_utc": "2026-12-23T17:00:00Z",
            "recording_duration_seconds": 60,
            "exposure_duration_seconds": 60,
        }
        res = evaluate_event_success(
            openings=openings,
            event_visibility=event,
            session=session,
            decision_cutoff_utc="2026-12-23T04:00:00Z",
        )
        ev_out = res["sites"]["st-johns"]["event_visibility"]
        self.assertIsNotNone(ev_out["safety_notice"])
        self.assertTrue(ev_out["safety_notice"]["required"])
        self.assertEqual(ev_out["safety_notice"]["iso_filter_standard"], "ISO 12312-2")
        self.assertFalse(ev_out["constraints"]["has_totality"])
        self.assertFalse(ev_out["constraints"]["totality_inherited"])
        for m in OBSERVING_MODES:
            self.assertEqual(res["worlds"][0]["sites"]["st-johns"]["modes"][m]["status"], "fail")
            self.assertEqual(res["worlds"][0]["sites"]["st-johns"]["modes"][m]["reason"], "partial_site_cannot_satisfy_totality")

    def test_solar_without_protection_yields_unknown(self):
        openings = _simple_opening("2026-12-23T15:00:00Z", "2026-12-23T17:00:00Z")
        event = _simple_event(
            "eclipse",
            "evt-sol-unsafe",
            "2026-12-23T15:00:00Z",
            "2026-12-23T17:00:00Z",
            subtype="solar",
            protection_supported=False,
            site_extra={"phase": "partial"},
        )
        res = evaluate_event_success(
            openings=openings,
            event_visibility=event,
            session={"window_start_utc": "2026-12-23T15:00:00Z", "window_end_utc": "2026-12-23T17:00:00Z"},
            decision_cutoff_utc="2026-12-23T04:00:00Z",
        )
        for m in OBSERVING_MODES:
            self.assertEqual(res["worlds"][0]["sites"]["st-johns"]["modes"][m]["status"], "unknown")
            self.assertEqual(res["worlds"][0]["sites"]["st-johns"]["modes"][m]["reason"], "solar-protection-unsupported")

    def test_lunar_eclipse_clipped_at_moonset(self):
        openings = _simple_opening("2026-12-23T07:00:00Z", "2026-12-23T10:00:00Z")
        event = _simple_event(
            "eclipse",
            "evt-lun-2026",
            "2026-12-23T07:00:00Z",
            "2026-12-23T09:30:00Z",
            subtype="lunar",
            site_extra={"moonset_utc": "2026-12-23T08:00:00Z"},
        )
        session = {
            "window_start_utc": "2026-12-23T07:00:00Z",
            "window_end_utc": "2026-12-23T10:00:00Z",
            "recording_duration_seconds": 300,
            "exposure_duration_seconds": 300,
            # Scheduled AFTER moonset (08:30Z) -> must FAIL despite clear weather!
            "scheduled_start_utc": "2026-12-23T08:30:00Z",
        }
        res = evaluate_event_success(
            openings=openings,
            event_visibility=event,
            session=session,
            decision_cutoff_utc="2026-12-23T04:00:00Z",
        )
        ev_out = res["sites"]["st-johns"]["event_visibility"]
        self.assertTrue(ev_out["constraints"]["clipped_at_moonset"])
        self.assertEqual(ev_out["visible_intervals"][0]["end_utc"], "2026-12-23T08:00:00Z")
        self.assertEqual(ev_out["unavailable_intervals"][0]["reason"], "after_moonset")
        modes = res["worlds"][0]["sites"]["st-johns"]["modes"]
        self.assertEqual(modes["continuous_recording"]["status"], "pass")
        self.assertEqual(modes["scheduled_exposure"]["status"], "fail")

    def test_aurora_22z_target_cannot_support_2310z_setup_and_native_zero_distinct(self):
        openings = _simple_opening("2026-12-23T22:00:00Z", "2026-12-24T00:00:00Z")
        # 22:00Z target cannot support 23:10Z setup!
        late_setup_ev = _simple_event(
            "aurora",
            "noaa-swpc-ovation-aurora",
            "2026-12-23T22:00:00Z",
            "2026-12-24T00:00:00Z",
            site_extra={
                "ovation_probability_pct": 45,
                "value_status": "positive",
                "forecast_target_utc": "2026-12-23T22:00:00Z",
                "arrival_plus_setup_utc": "2026-12-23T23:10:00Z",
            },
        )
        res = evaluate_event_success(
            openings=openings,
            event_visibility=late_setup_ev,
            session={"window_start_utc": "2026-12-23T22:00:00Z", "window_end_utc": "2026-12-24T00:00:00Z"},
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        ev_out = res["sites"]["st-johns"]["event_visibility"]
        self.assertEqual(ev_out["constraints"]["forecast_support_status"], "expired_before_setup")
        self.assertEqual(ev_out["constraints"]["noaa_swpc_ovation_probability_pct"], 45.0)
        self.assertEqual(ev_out["status"], "unknown")
        self.assertEqual(res["worlds"][0]["sites"]["st-johns"]["modes"]["visual"]["status"], "unknown")

        # Native zero strictly distinct from missing.
        zero_ev = _simple_event(
            "aurora",
            "noaa-swpc-ovation-zero",
            "2026-12-23T22:00:00Z",
            "2026-12-23T23:00:00Z",
            site_extra={
                "ovation_probability_pct": 0,
                "value_status": "native_zero",
                "forecast_target_utc": "2026-12-23T22:30:00Z",
                "arrival_plus_setup_utc": "2026-12-23T22:00:00Z",
            },
        )
        zero_res = evaluate_event_success(
            openings=openings,
            event_visibility=zero_ev,
            session={"window_start_utc": "2026-12-23T22:00:00Z", "window_end_utc": "2026-12-23T23:00:00Z"},
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        z_con = zero_res["sites"]["st-johns"]["event_visibility"]["constraints"]
        self.assertEqual(z_con["value_status"], "native_zero")
        self.assertEqual(z_con["noaa_swpc_ovation_probability_pct"], 0.0)
        self.assertTrue(z_con["reading_available"])

        missing_ev = _simple_event(
            "aurora",
            "noaa-swpc-ovation-miss",
            "2026-12-23T22:00:00Z",
            "2026-12-23T23:00:00Z",
            site_extra={
                "ovation_probability_pct": None,
                "value_status": "missing",
                "forecast_target_utc": "2026-12-23T22:30:00Z",
                "arrival_plus_setup_utc": "2026-12-23T22:00:00Z",
            },
        )
        miss_res = evaluate_event_success(
            openings=openings,
            event_visibility=missing_ev,
            session={"window_start_utc": "2026-12-23T22:00:00Z", "window_end_utc": "2026-12-23T23:00:00Z"},
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        m_con = miss_res["sites"]["st-johns"]["event_visibility"]["constraints"]
        self.assertEqual(m_con["value_status"], "missing")
        self.assertIsNone(m_con["noaa_swpc_ovation_probability_pct"])
        self.assertFalse(m_con["reading_available"])
        self.assertEqual(miss_res["worlds"][0]["sites"]["st-johns"]["modes"]["visual"]["status"], "unknown")

        # Reject contradictory native_zero with None value.
        bad_zero = _simple_event(
            "aurora",
            "noaa-bad",
            "2026-12-23T22:00:00Z",
            "2026-12-23T23:00:00Z",
            site_extra={"ovation_probability_pct": None, "value_status": "native_zero"},
        )
        with self.assertRaises(EventSuccessError):
            evaluate_event_success(
                openings=openings,
                event_visibility=bad_zero,
                session={"window_start_utc": "2026-12-23T22:00:00Z", "window_end_utc": "2026-12-23T23:00:00Z"},
                decision_cutoff_utc="2026-12-23T21:00:00Z",
            )

    def test_occultation_subsecond_timing_site_isolation_and_expired_orbit(self):
        openings = [{
            "world_id": "dual-site",
            "member_id": 0,
            "member_label": "member-00",
            "weight": "1",
            "sites": {
                "st-johns": {"clear_intervals": [{"start_utc": "2026-12-23T01:20:00Z", "end_utc": "2026-12-23T01:25:00Z"}]},
                "whitbourne": {"clear_intervals": [{"start_utc": "2026-12-23T01:20:00Z", "end_utc": "2026-12-23T01:25:00Z"}]},
            },
        }]
        occ_ev = {
            "event_class": "occultation",
            "event_id": "occ-001",
            "evidence_kind": "simulation",
            "covered_sites": ["st-johns"],
            "orbital_epoch_utc": "2026-12-22T12:00:00Z",
            "max_orbital_age_seconds": 14 * 86400,
            "shared_path_error": {"cross_track_km": 1.2, "correlated_across_sites": True},
            "sites": {
                "st-johns": {
                    "site_id": "st-johns",
                    "status": "available",
                    "intervals": [{
                        "start_utc": "2026-12-23T01:21:00.250Z",
                        "end_utc": "2026-12-23T01:21:10.750Z",
                        "uncertainty_seconds": 1.0,
                    }],
                },
            },
        }
        session = {
            "window_start_utc": "2026-12-23T01:20:00Z",
            "window_end_utc": "2026-12-23T01:25:00Z",
            "recording_duration_seconds": 9.5,  # Longer than guaranteed 8.5 s, shorter than possible 12.5 s -> UNKNOWN!
            "exposure_duration_seconds": 5.0,
            "scheduled_start_utc": "2026-12-23T01:21:02Z",
        }
        res = evaluate_event_success(
            openings=openings,
            event_visibility=occ_ev,
            session=session,
            decision_cutoff_utc="2026-12-23T00:00:00Z",
        )
        # Verbatim subsecond timing preserved.
        stj_iv = res["sites"]["st-johns"]["event_visibility"]["visible_intervals"][0]
        self.assertEqual(stj_iv["verbatim_start_utc"], "2026-12-23T01:21:00.250Z")
        self.assertEqual(stj_iv["precision_seconds"], 0.001)
        self.assertTrue(res["sites"]["st-johns"]["event_visibility"]["shared_path_error"]["correlated_across_sites"])
        # Timing uncertainty yields UNKNOWN for recording (8.5 <= 9.5 <= 12.5) and PASS for short centered exposure.
        stj_modes = res["worlds"][0]["sites"]["st-johns"]["modes"]
        self.assertEqual(stj_modes["continuous_recording"]["status"], "unknown")
        self.assertEqual(stj_modes["scheduled_exposure"]["status"], "pass")
        # Strict site isolation: whitbourne is missing its track -> UNKNOWN, zero intervals.
        wtb_ev = res["sites"]["whitbourne"]["event_visibility"]
        self.assertEqual(wtb_ev["status"], "unknown")
        self.assertEqual(wtb_ev["missing_reasons"], ["missing_site_track"])
        self.assertEqual(wtb_ev["visible_intervals"], [])
        self.assertEqual(res["worlds"][0]["sites"]["whitbourne"]["modes"]["continuous_recording"]["status"], "unknown")

        # Expired orbital elements suppress ALL predictions.
        expired_pass = _simple_event(
            "satellite_pass",
            "iss-25544-pass",
            "2026-12-23T01:21:00Z",
            "2026-12-23T01:24:00Z",
            received_utc="2026-12-22T23:00:00Z",
            orbital_epoch_utc="2026-12-20T00:00:00Z",
            max_orbital_age_seconds=86400,
        )
        exp_res = evaluate_event_success(
            openings=_simple_opening("2026-12-23T01:20:00Z", "2026-12-23T01:25:00Z"),
            event_visibility=expired_pass,
            session={"window_start_utc": "2026-12-23T01:20:00Z", "window_end_utc": "2026-12-23T01:25:00Z"},
            decision_cutoff_utc="2026-12-23T00:00:00Z",
            as_of_utc="2026-12-23T00:00:00Z",
        )
        self.assertEqual(exp_res["status"], "expired")
        self.assertEqual(exp_res["sites"]["st-johns"]["event_visibility"]["reason"], "orbital_elements_expired")
        self.assertEqual(exp_res["sites"]["st-johns"]["event_visibility"]["visible_intervals"], [])

    def test_meteor_shower_zhr_honesty_and_single_midnight_id(self):
        # 2026-12-24T02:00Z is 2026-12-23T22:30 NST; 2026-12-24T05:00Z is 2026-12-24T01:30 NST (crosses midnight!).
        openings = _simple_opening("2026-12-24T02:00:00Z", "2026-12-24T05:00:00Z")
        event = _simple_event(
            "meteor_shower",
            "ursids-2026",
            "2026-12-24T02:00:00Z",
            "2026-12-24T05:00:00Z",
            nominal_zhr=10,
        )
        res = evaluate_event_success(
            openings=openings,
            event_visibility=event,
            session={"window_start_utc": "2026-12-24T02:00:00Z", "window_end_utc": "2026-12-24T05:00:00Z"},
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        ev_out = res["sites"]["st-johns"]["event_visibility"]
        self.assertTrue(ev_out["crosses_local_midnight"])
        self.assertTrue(ev_out["constraints"]["single_midnight_id_preserved"])
        self.assertFalse(ev_out["constraints"]["zhr_is_guaranteed_rate"])
        self.assertEqual(ev_out["constraints"]["observed_rate_status"], "uncalibrated_reference_only")
        self.assertEqual(ev_out["constraints"]["moon_separation_status"], "unknown")

        # Reject split event IDs across midnight.
        split_ev = {**event, "split_event_ids": ["ursids-2026-d1", "ursids-2026-d2"]}
        with self.assertRaises(EventSuccessError):
            evaluate_event_success(
                openings=openings,
                event_visibility=split_ev,
                session={"window_start_utc": "2026-12-24T02:00:00Z", "window_end_utc": "2026-12-24T05:00:00Z"},
                decision_cutoff_utc="2026-12-23T21:00:00Z",
            )

    def test_planets_gap_safe_suppresses_interpolation(self):
        openings = _simple_opening("2026-12-23T11:00:00Z", "2026-12-23T13:00:00Z")
        event = _simple_event(
            "planets",
            "jupiter-gap-test",
            "2026-12-23T11:00:00Z",
            "2026-12-23T11:30:00Z",
            site_extra={
                "gap_intervals": [{"start_utc": "2026-12-23T11:30:00Z", "end_utc": "2026-12-23T12:30:00Z", "reason": "ephemeris_gap"}],
                "suppressed_crossings": ["meridian_transit"],
            },
        )
        res = evaluate_event_success(
            openings=openings,
            event_visibility=event,
            session={
                "window_start_utc": "2026-12-23T11:00:00Z",
                "window_end_utc": "2026-12-23T13:00:00Z",
                "recording_duration_seconds": 600,
                "exposure_duration_seconds": 600,
                "scheduled_start_utc": "2026-12-23T12:00:00Z",  # inside gap!
            },
            decision_cutoff_utc="2026-12-23T04:00:00Z",
        )
        ev_out = res["sites"]["st-johns"]["event_visibility"]
        self.assertEqual(ev_out["status"], "partial")
        self.assertTrue(ev_out["constraints"]["gap_safe"])
        self.assertTrue(ev_out["constraints"]["interpolation_suppressed_across_gaps"])
        modes = res["worlds"][0]["sites"]["st-johns"]["modes"]
        self.assertEqual(modes["continuous_recording"]["status"], "pass")
        self.assertEqual(modes["scheduled_exposure"]["status"], "fail")


class ScenarioIntegrationAndNegativeCasesTest(unittest.TestCase):
    def test_end_to_end_64_member_scenario_and_m5_comparison(self):
        scenarios = _make_751_like_scenarios()
        event = {
            "event_class": "planets",
            "event_id": "jupiter-751",
            "evidence_kind": "retained",
            "release_utc": RUN_UTC,
            "received_utc": RECEIPT_UTC,
            "expires_utc": EXPIRES_UTC,
            "sites": {
                "st-johns": {"site_id": "st-johns", "status": "available", "intervals": [{"start_utc": T17_UTC, "end_utc": "2026-12-23T13:00:00Z"}]},
                "whitbourne": {"site_id": "whitbourne", "status": "available", "intervals": [{"start_utc": T17_UTC, "end_utc": "2026-12-23T13:00:00Z"}]},
            },
        }
        res = evaluate_event_success(
            scenarios=scenarios,
            event_visibility=event,
            session={
                "window_start_utc": T17_UTC,
                "window_end_utc": "2026-12-23T13:00:00Z",
                "recording_duration_seconds": 1800,
                "exposure_duration_seconds": 1800,
                "scheduled_start_utc": T18_UTC,
            },
        )
        self.assertEqual(len(res["worlds"]), 64)
        for site_id in ("st-johns", "whitbourne"):
            for mode in OBSERVING_MODES:
                ms = res["sites"][site_id]["modes"][mode]
                self.assertEqual(ms["mass"]["total"]["exact"], "1/1")
                self.assertFalse(ms["renormalization_applied"])
                self.assertTrue(ms["member_identity_preserved"])
        # Bridge to v4_worlds for M6.5.4 (#845).
        jw = build_mode_world_table(res, mode="continuous_recording")
        self.assertEqual(len(jw.worlds), 64)
        cmp_m5 = compare_with_m5_replay(res, scenarios=scenarios)
        self.assertFalse(cmp_m5["renormalization_applied"])
        self.assertEqual(cmp_m5["baseline_issue"], 751)
        self.assertEqual(cmp_m5["probability_claim_status"], "uncalibrated-withheld")

    def test_negative_cases_cutoff_expiry_privacy_and_simulation_separation(self):
        openings = _simple_opening("2026-12-23T21:00:00Z", "2026-12-23T23:00:00Z")
        session = {"window_start_utc": "2026-12-23T21:00:00Z", "window_end_utc": "2026-12-23T23:00:00Z"}

        # Late receipt after 2026-12-23T21:00:00Z cutoff -> excluded, status unavailable.
        late_ev = _simple_event("planets", "evt-late", "2026-12-23T21:00:00Z", "2026-12-23T23:00:00Z", received_utc="2026-12-23T21:00:01Z")
        late_res = evaluate_event_success(
            openings=openings,
            event_visibility=late_ev,
            session=session,
            decision_cutoff_utc=NEGATIVE_CUTOFF_21Z,
        )
        self.assertEqual(late_res["status"], "unavailable")
        self.assertEqual(late_res["sites"]["st-johns"]["event_visibility"]["reason"], "receipt_after_cutoff")

        # Missing event visibility -> unavailable, never silent pass.
        miss_res = evaluate_event_success(
            openings=openings,
            event_visibility=None,
            session=session,
            decision_cutoff_utc=NEGATIVE_CUTOFF_21Z,
        )
        self.assertEqual(miss_res["status"], "unavailable")
        self.assertEqual(miss_res["worlds"][0]["sites"]["st-johns"]["modes"]["visual"]["status"], "unknown")

        # Simulation weather disallowed on provider live plan.
        prov_ev = _simple_event("planets", "evt-prov", "2026-12-23T21:00:00Z", "2026-12-23T23:00:00Z", evidence_kind="provider")
        sim_res = evaluate_event_success(
            openings=openings,
            event_visibility=prov_ev,
            session=session,
            decision_cutoff_utc=NEGATIVE_CUTOFF_21Z,
            plan_mode="live_plan",
        )
        self.assertEqual(sim_res["status"], "unavailable")
        self.assertTrue(any(g["code"] == "simulation_disallowed_for_non_simulation_plan" for g in sim_res["gaps"]))

        # Private coordinate rejection.
        with self.assertRaises(EventSuccessError) as ctx:
            evaluate_event_success(
                openings=openings,
                event_visibility={**prov_ev, "lat": 47.56, "lon": -52.71},
                session=session,
                decision_cutoff_utc=NEGATIVE_CUTOFF_21Z,
            )
        self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        # Uncalibrated probability claim key rejection.
        with self.assertRaises(EventSuccessError) as ctx2:
            evaluate_event_success(
                openings=openings,
                event_visibility={**prov_ev, "trip_success_probability": 0.85},
                session=session,
                decision_cutoff_utc=NEGATIVE_CUTOFF_21Z,
            )
        self.assertEqual(ctx2.exception.code, "uncalibrated_probability_forbidden")

    def test_v4_detection_bridge(self):
        spec = EventSpec(FIELD.identity.id, PUBLIC_SITES["st-johns"], OBJ_RECEIPT, MID, FIELD.provenance.valid_end_utc)
        win = Window(utc(MID), utc(MID) + timedelta(seconds=4))
        obs = opt_sample(win.start, depth=log(2))
        path = replace(
            obs.path,
            identity=replace(obs.path.identity, site_id=spec.site.id, scenario_id="fixture"),
            provider_cover_fraction=0.9,
        )
        ep = Episode(
            win,
            "fixture",
            spec.site.id,
            spec.target,
            "field",
            (ExposureSegment(win.start, win.end, replace(obs, path=path)),),
        )
        event_win = Window(utc(spec.start_utc), utc(spec.end_utc))
        clr = clearance(event_win, ((Segment(event_win, Margin(1, 1), Margin(1, 1)),),))
        res = evaluate_detection_episode(spec, DetectionObject(FIELD, "field"), ep, Visual(0.2), clr, now=utc(spec.cutoff_utc))
        self.assertEqual(res["outcome"], "pass")
        self.assertEqual(res["probability_claim_status"], "uncalibrated-withheld")
        self.assertFalse(res["silent_fallback_permitted"])


class EventSuccessRouteTest(unittest.TestCase):
    def test_loopback_route_accepts_valid_and_rejects_bad_requests(self):
        client = TestClient(_build_app())
        payload = {
            "openings": _simple_opening("2026-12-23T01:05:00Z", "2026-12-23T01:07:00Z"),
            "event_visibility": _simple_event("planets", "evt-route-01", "2026-12-23T01:00:00Z", "2026-12-23T01:30:00Z"),
            "session": {
                "window_start_utc": "2026-12-23T01:00:00Z",
                "window_end_utc": "2026-12-23T01:30:00Z",
                "recording_duration_seconds": 90,
                "exposure_duration_seconds": 60,
                "scheduled_start_utc": "2026-12-23T01:10:00Z",
            },
            "decision_cutoff_utc": "2026-12-23T00:50:00Z",
        }
        resp = client.post("/avalon/v4/event-success", json=payload)
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["schema_version"], EVENT_SUCCESS_SCHEMA_VERSION)
        self.assertEqual(body["worlds"][0]["sites"]["st-johns"]["modes"]["continuous_recording"]["status"], "pass")
        self.assertEqual(body["worlds"][0]["sites"]["st-johns"]["modes"]["scheduled_exposure"]["status"], "fail")

        # Duplicate JSON key -> 400.
        dup = client.post(
            "/avalon/v4/event-success",
            content='{"session": {}, "session": {}}',
            headers={"content-type": "application/json"},
        )
        self.assertEqual(dup.status_code, 400)

        # Cross-origin -> 403.
        xo = client.post(
            "/avalon/v4/event-success",
            json=payload,
            headers={"origin": "https://evil.example"},
        )
        self.assertEqual(xo.status_code, 403)

        # Private coordinate -> 400.
        bad = {**payload, "optics": {"lat": 47.5}}
        bad_resp = client.post("/avalon/v4/event-success", json=bad)
        self.assertEqual(bad_resp.status_code, 400)
        self.assertEqual(bad_resp.json()["code"], "private_coordinates_forbidden")


def _make_bound_scenario(
    bounds_by_member: dict[int, tuple[Fraction, Fraction]],
    *,
    valid_times_utc: tuple[str, ...] = (T17_UTC,),
    include_frames: bool = True,
) -> dict:
    """Build a minimal v4_live_scenarios envelope with explicit combined clear-sky bounds."""
    members = []
    frames = []
    for m_id, (lo, hi) in sorted(bounds_by_member.items()):
        label = f"member-{m_id:02d}"
        bound_obj = {
            "lower_exact": f"{lo.numerator}/{lo.denominator}",
            "upper_exact": f"{hi.numerator}/{hi.denominator}",
            "lower": float(lo),
            "upper": float(hi),
        }
        members.append({
            "member_id": m_id,
            "member_label": label,
            "sites": {
                "st-johns": {
                    "combined_bounds": bound_obj,
                    "reasons": ["synthetic_bound"],
                }
            },
        })
        if include_frames:
            for t_utc in valid_times_utc:
                frames.append({
                    "member_id": m_id,
                    "site_id": "st-johns",
                    "valid_utc": t_utc,
                    "combined_status": "eligible",
                    "combined_bounds": bound_obj,
                })
    return {
        "schema_version": SCENARIOS_SCHEMA_VERSION,
        "scenario_id": "sc-threshold-test",
        "status": "partial",
        "decision_cutoff_utc": CUTOFF_UTC,
        "as_of_utc": CUTOFF_UTC,
        "evidence_kind": "retained",
        "silent_fallback_permitted": False,
        "candidate_sites": ["st-johns"],
        "sites": {"st-johns": {"access_status": "verified_open"}},
        "weather_provenance": {"valid_times_utc": list(valid_times_utc)},
        "members": members,
        "frames": frames,
        "frames_truncated": not include_frames,
    }


class WeatherThresholdClassificationTest(unittest.TestCase):
    def test_continuous_clear_overcast_intermediate_unresolved_and_boundary_bounds(self):
        cases = {
            0: (Fraction(991, 1000), Fraction(997, 1000)),  # continuous clear -> pass
            1: (Fraction(1, 1000), Fraction(4, 1000)),      # continuous overcast -> fail
            2: (Fraction(45, 100), Fraction(55, 100)),      # intermediate partial -> unknown
            3: (Fraction(1, 10), Fraction(1, 10)),          # 90% cloud (#751 lead) -> unknown
            4: (Fraction(0, 1), Fraction(1, 1)),            # unresolved [0, 1] -> unknown
            5: (Fraction(70, 100), Fraction(90, 100)),      # straddles clear threshold -> unknown
            6: (Fraction(2, 100), Fraction(8, 100)),        # straddles overcast threshold -> unknown
            7: (Fraction(3, 4), Fraction(3, 4)),            # exact clear boundary -> pass
            8: (Fraction(1, 20), Fraction(1, 20)),          # exact overcast boundary -> fail
        }
        expected = {
            0: "pass",
            1: "fail",
            2: "unknown",
            3: "unknown",
            4: "unknown",
            5: "unknown",
            6: "unknown",
            7: "pass",
            8: "fail",
        }
        event = _simple_event(
            "planets",
            "evt-threshold-cases",
            T17_UTC,
            T18_UTC,
            evidence_kind="retained",
        )
        session = {
            "window_start_utc": T17_UTC,
            "window_end_utc": T18_UTC,
            "recording_duration_seconds": 1800,
            "exposure_duration_seconds": 1800,
            "scheduled_start_utc": T17_UTC,
        }

        for include_frames in (True, False):
            with self.subTest(include_frames=include_frames):
                scenarios = _make_bound_scenario(cases, include_frames=include_frames)
                res = evaluate_event_success(
                    scenarios=scenarios,
                    event_visibility=event,
                    session=session,
                )
                # Provenance envelope records exact defaults and non-calibrated meaning.
                wt = res["weather_thresholds"]
                self.assertTrue(wt["is_default"])
                self.assertEqual(wt["clear_min_fraction"]["exact"], f"{DEFAULT_CLEAR_MIN_FRACTION.numerator}/{DEFAULT_CLEAR_MIN_FRACTION.denominator}")
                self.assertEqual(wt["clear_min_fraction"]["value"], 0.75)
                self.assertEqual(wt["overcast_max_fraction"]["exact"], f"{DEFAULT_OVERCAST_MAX_FRACTION.numerator}/{DEFAULT_OVERCAST_MAX_FRACTION.denominator}")
                self.assertEqual(wt["overcast_max_fraction"]["value"], 0.05)
                self.assertEqual(wt["clear_max_cloud_fraction"]["exact"], "1/4")
                self.assertEqual(wt["overcast_min_cloud_fraction"]["exact"], "19/20")
                self.assertIn("NOT calibrated trip-success probabilities", wt["meaning"])

                by_member = {w["member_id"]: w["sites"]["st-johns"]["modes"]["continuous_recording"] for w in res["worlds"]}
                for m_id, exp_status in expected.items():
                    rec = by_member[m_id]
                    self.assertEqual(rec["status"], exp_status, f"member {m_id} expected {exp_status}, got {rec}")
                    if exp_status == "pass":
                        self.assertGreater(rec["timing"]["guaranteed_seconds"], 0.0)
                    elif exp_status == "fail":
                        self.assertEqual(rec["timing"]["possible_seconds"], 0.0)
                    else:
                        self.assertEqual(rec["timing"]["guaranteed_seconds"], 0.0)
                        self.assertGreater(rec["timing"]["possible_seconds"], 0.0)
                        self.assertIsNotNone(rec["unknown_token"])

                ms = res["sites"]["st-johns"]["modes"]["continuous_recording"]
                self.assertEqual(ms["counts"], {"pass": 2, "fail": 2, "unknown": 5, "total": 9})
                self.assertEqual(ms["mass"]["total"]["exact"], "1/1")
                self.assertFalse(ms["renormalization_applied"])

    def test_custom_and_strict_binary_weather_thresholds_and_validation(self):
        scenarios = _make_bound_scenario({
            0: (Fraction(991, 1000), Fraction(997, 1000)),
            1: (Fraction(1, 1000), Fraction(4, 1000)),
            2: (Fraction(0, 1), Fraction(1, 1)),
            3: (Fraction(1, 1), Fraction(1, 1)),
            4: (Fraction(0, 1), Fraction(0, 1)),
        })
        event = _simple_event("planets", "evt-threshold-override", T17_UTC, T18_UTC, evidence_kind="retained")
        session = {
            "window_start_utc": T17_UTC,
            "window_end_utc": T18_UTC,
            "recording_duration_seconds": 1800,
        }

        default_res = evaluate_event_success(scenarios=scenarios, event_visibility=event, session=session)
        strict_res = resolve_event_success_payload({
            "scenarios": scenarios,
            "event_visibility": event,
            "session": session,
            "weather_thresholds": {"clear_min_fraction": "1/1", "overcast_max_fraction": "0/1"},
        })
        self.assertNotEqual(default_res["evaluation_id"], strict_res["evaluation_id"])
        self.assertFalse(strict_res["weather_thresholds"]["is_default"])
        self.assertEqual(strict_res["weather_thresholds"]["clear_min_fraction"]["exact"], "1/1")
        self.assertEqual(strict_res["weather_thresholds"]["overcast_max_fraction"]["exact"], "0/1")

        by_m = {w["member_id"]: w["sites"]["st-johns"]["modes"]["continuous_recording"]["status"] for w in strict_res["worlds"]}
        self.assertEqual(by_m, {0: "unknown", 1: "unknown", 2: "unknown", 3: "pass", 4: "fail"})

        # Invalid thresholds are rejected cleanly (both direct API and HTTP payload).
        bad_configs = [
            {"clear_min_fraction": "0.5", "overcast_max_fraction": "0.5"},
            {"clear_min_fraction": 0.4, "overcast_max_fraction": 0.6},
            {"clear_min_fraction": 1.1, "overcast_max_fraction": 0.05},
            {"clear_min_fraction": 0.75, "overcast_max_fraction": -0.01},
            {"clear_min_fraction": True, "overcast_max_fraction": 0.05},
            {"clear_min_fraction": float("nan"), "overcast_max_fraction": 0.05},
            {"clear_min_fraction": "not-a-fraction"},
            {"clear_min_fraction": None},
            {"clear_min_fraction": 0.75, "extra_key": 0.1},
        ]
        for bad_cfg in bad_configs:
            with self.subTest(bad_cfg=bad_cfg):
                with self.assertRaises(EventSuccessError):
                    resolve_event_success_payload({
                        "scenarios": scenarios,
                        "event_visibility": event,
                        "session": session,
                        "weather_thresholds": bad_cfg,
                    })

        # HTTP route forwards valid override and rejects invalid override with 400.
        client = TestClient(_build_app())
        ok_resp = client.post("/avalon/v4/event-success", json={
            "scenarios": scenarios,
            "event_visibility": event,
            "session": session,
            "weather_thresholds": {"clear_min_fraction": "1/1", "overcast_max_fraction": "0/1"},
        })
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.json()["weather_thresholds"]["clear_min_fraction"]["exact"], "1/1")

        bad_resp = client.post("/avalon/v4/event-success", json={
            "scenarios": scenarios,
            "event_visibility": event,
            "session": session,
            "weather_thresholds": {"clear_min_fraction": 0.5, "overcast_max_fraction": 0.5},
        })
        self.assertEqual(bad_resp.status_code, 400)
        self.assertEqual(bad_resp.json()["code"], "invalid_weather_thresholds")

    def test_m5_wn3_sqlite_clear_vs_overcast_smoke_if_present(self):
        """Read-only smoke test on local m5-wn3.sqlite verifying clear pass vs overcast fail mass."""
        db_path = Path.home() / ".local/state/advancedWeather/m5-wn3.sqlite"
        if not db_path.exists():
            self.skipTest("Local m5-wn3.sqlite archive not present.")

        stat_before = db_path.stat()
        with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            full_pin = None
            for rev, run, meta_raw in db.execute("SELECT revision, run, metadata FROM snapshots").fetchall():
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

        if full_pin is None:
            self.skipTest("Complete 360-lead pin not found in m5-wn3.sqlite.")
        rev, run, meta, receipt = full_pin
        if datetime.fromisoformat(meta["expires"]) <= datetime.now(timezone.utc):
            self.skipTest("Local m5-wn3.sqlite pin expired.")

        run_utc = datetime.fromisoformat(run).isoformat().replace("+00:00", "Z")
        receipt_utc = datetime.fromisoformat(receipt).isoformat().replace("+00:00", "Z")
        expires_utc = datetime.fromisoformat(meta["expires"]).isoformat().replace("+00:00", "Z")
        sites = tuple(CandidateSite(c["alias"], c["id"]) for c in meta["cells"])

        def _run_window(start_utc: str, end_utc: str, recording_s: int, thresholds: dict | None = None) -> dict:
            req = _make_live_request(
                plan_kind="pinned-replay",
                sites=[s.site_id for s in sites],
                cutoff_utc=receipt_utc,
                now_utc=receipt_utc,
            )
            vd = evaluate_sites_viewing_direction({
                "decision_cutoff_utc": receipt_utc,
                "as_of_utc": receipt_utc,
                "event_id": "rc6-smoke-planets",
                "target": "jupiter",
                "event_interval": {"start_utc": start_utc, "end_utc": end_utc},
                "evidence_kind": "simulation",
                "min_clearance_deg": 0.0,
                "sites": [
                    {
                        "site_id": s.site_id,
                        "label": s.site_id,
                        "access_status": "verified_open",
                        "access_disposition": "eligible",
                        "access_reasons": [],
                        "track": [
                            {"utc": start_utc, "azimuth_deg": 180.0, "altitude_deg": 35.0},
                            {"utc": end_utc, "azimuth_deg": 180.0, "altitude_deg": 35.0},
                        ],
                        "terrain": {
                            "site_id": s.site_id,
                            "source": "synthetic-vd",
                            "edition": "smoke-v1",
                            "product": "dem-horizon",
                            "evidence_kind": "simulation",
                            "release_utc": run_utc,
                            "received_utc": receipt_utc,
                            "expires_utc": expires_utc,
                            "vertical_datum": "CGVD2013",
                            "sector_width_deg": 360.0,
                            "resolution_m": 20.0,
                            "complete": True,
                            "sectors": [{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 2.0, "margin_deg": 0.5}],
                        },
                        "buildings": {
                            "site_id": s.site_id,
                            "source": "synthetic-vd",
                            "edition": "smoke-v1",
                            "evidence_kind": "simulation",
                            "release_utc": run_utc,
                            "received_utc": receipt_utc,
                            "expires_utc": expires_utc,
                            "vertical_datum": "CGVD2013",
                            "covered": True,
                            "obstacles": [],
                        },
                        "lighting": {
                            "site_id": s.site_id,
                            "source": "synthetic-vd",
                            "edition": "smoke-v1",
                            "product": "daily",
                            "units": "nW cm^-2 sr^-1",
                            "date": start_utc[:10],
                            "evidence_kind": "simulation",
                            "release_utc": run_utc,
                            "received_utc": receipt_utc,
                            "expires_utc": expires_utc,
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
                    for s in sites
                ],
            })
            sc = build_scenarios_from_retained_wn3(
                db_path,
                live_request=req,
                run_utc=run_utc,
                revision=rev,
                sites=sites,
                valid_start_utc=start_utc,
                valid_end_utc=end_utc,
                decision_cutoff_utc=receipt_utc,
                viewing_direction=vd,
                cloud_reconciliation="envelope",
                now_utc=receipt_utc,
            )
            ev = {
                "event_class": "planets",
                "event_id": f"rc6-smoke-{start_utc}",
                "evidence_kind": "simulation",
                "release_utc": run_utc,
                "received_utc": receipt_utc,
                "expires_utc": expires_utc,
                "sites": {
                    s.site_id: {
                        "site_id": s.site_id,
                        "status": "available",
                        "intervals": [{"start_utc": start_utc, "end_utc": end_utc}],
                    }
                    for s in sites
                },
            }
            return evaluate_event_success(
                scenarios=sc,
                event_visibility=ev,
                session={
                    "window_start_utc": start_utc,
                    "window_end_utc": end_utc,
                    "recording_duration_seconds": recording_s,
                    "exposure_duration_seconds": recording_s,
                },
                weather_thresholds=thresholds,
                plan_mode="simulation",
            )

        # Whitbourne Dec 23 22Z..24 09Z clear night gets strong pass mass vs strict binary cliff.
        clear_def = _run_window("2026-12-23T22:00:00Z", "2026-12-24T09:00:00Z", 3600)
        clear_strict = _run_window(
            "2026-12-23T22:00:00Z",
            "2026-12-24T09:00:00Z",
            3600,
            {"clear_min_fraction": "1/1", "overcast_max_fraction": "0/1"},
        )
        whb_def = clear_def["sites"]["whitbourne"]["modes"]["continuous_recording"]
        whb_strict = clear_strict["sites"]["whitbourne"]["modes"]["continuous_recording"]
        self.assertEqual(whb_def["mass"]["total"]["exact"], "1/1")
        self.assertGreaterEqual(whb_def["mass"]["pass"]["value"], 0.8)
        self.assertGreater(whb_def["mass"]["pass"]["value"], whb_strict["mass"]["pass"]["value"])

        # Jan 3 overcast night gets strong fail mass vs strict binary cliff.
        overcast_def = _run_window("2027-01-03T22:00:00Z", "2027-01-04T06:00:00Z", 3600)
        overcast_strict = _run_window(
            "2027-01-03T22:00:00Z",
            "2027-01-04T06:00:00Z",
            3600,
            {"clear_min_fraction": "1/1", "overcast_max_fraction": "0/1"},
        )
        stj_ov_def = overcast_def["sites"]["st-johns"]["modes"]["continuous_recording"]
        stj_ov_strict = overcast_strict["sites"]["st-johns"]["modes"]["continuous_recording"]
        self.assertEqual(stj_ov_def["mass"]["total"]["exact"], "1/1")
        self.assertGreaterEqual(stj_ov_def["mass"]["fail"]["value"], 0.5)
        self.assertGreater(stj_ov_def["mass"]["fail"]["value"], stj_ov_strict["mass"]["fail"]["value"])

        # Archive remains strictly unmodified.
        stat_after = db_path.stat()
        self.assertEqual(stat_before.st_size, stat_after.st_size)
        self.assertEqual(stat_before.st_mtime_ns, stat_after.st_mtime_ns)


if __name__ == "__main__":
    unittest.main()
