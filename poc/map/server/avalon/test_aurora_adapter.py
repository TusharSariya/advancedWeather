"""Regression tests for NOAA SWPC OVATION forecast-validity EventAdapter (M6.2.6 / #833)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from m4.cache import CAMPAIGN_CACHE

from .aurora_adapter import (
    ADAPTER_VERSION,
    AURORA_CATEGORY,
    DEFAULT_EVENT_ID,
    DEFAULT_PROVIDER_ID,
    EMISSION_HEIGHTS_KM,
    NOAA_ATTRIBUTION,
    PROBABILITY_CLAIM_STATUS,
    PROVIDER_METRIC,
    AuroraForecastAdapter,
    OvationEdition,
    SiteOvationReading,
    build_replay_aurora_fixture,
    compute_viewing_sectors,
    evaluate_setup_support,
    load_retained_ovation_edition,
    ovation_reading_from_raw,
)
from .aurora_geometry import EARTH_RADIUS_KM, altitude_deg
from .event_geometry import FRAME, PUBLIC_SITES
from .event_index import (
    CoverageSpan,
    EventIndex,
    EventIndexError,
    EventQuery,
    HorizonProfile,
    HorizonSector,
    default_event_index,
)


def _sim_edition(
    edition_id: str = "ov-1",
    *,
    observation_utc: str = "2026-12-23T20:50:00Z",
    forecast_target_utc: str = "2026-12-23T22:00:00Z",
    release_utc: str | None = "2026-12-23T20:55:00Z",
    received_utc: str | None = "2026-12-23T20:58:00Z",
    expires_utc: str | None = "2026-12-24T20:58:00Z",
    valid_end_utc: str | None = None,
    cadence_minutes: float = 5,
    driver_mode: str = "solar_wind",
    quality: str | None = "good",
    zero_lead_fallback: bool = False,
    evidence_kind: str = "simulation",
    revision: str = "r1",
    revision_seq: int = 1,
    site_readings: dict[str, SiteOvationReading] | None = None,
) -> OvationEdition:
    if site_readings is None:
        site_readings = {
            "st-johns": ovation_reading_from_raw(
                "st-johns", 0, cell_latitude_deg=53.0, cell_native_longitude_deg=307.0
            ),
            "whitbourne": ovation_reading_from_raw(
                "whitbourne", None, reason="missing_cell"
            ),
        }
    return OvationEdition(
        edition_id=edition_id,
        event_id=DEFAULT_EVENT_ID,
        provider_id=DEFAULT_PROVIDER_ID,
        revision=revision,
        revision_seq=revision_seq,
        observation_utc=observation_utc,
        forecast_target_utc=forecast_target_utc,
        release_utc=release_utc,
        received_utc=received_utc,
        expires_utc=expires_utc,
        valid_end_utc=valid_end_utc,
        cadence_minutes=cadence_minutes,
        driver_mode=driver_mode,
        quality=quality,
        zero_lead_fallback=zero_lead_fallback,
        evidence_kind=evidence_kind,
        site_readings=site_readings,
    )


class AuroraForecastValidityTests(unittest.TestCase):
    """Critical invariant: 22:00 UTC target cannot support 23:10 UTC setup."""

    def test_2200_target_cannot_support_2310_setup_without_newer_evidence(self) -> None:
        ed_2200 = _sim_edition(
            "ov-2200",
            observation_utc="2026-12-23T20:50:00Z",
            forecast_target_utc="2026-12-23T22:00:00Z",
            release_utc="2026-12-23T20:55:00Z",
            received_utc="2026-12-23T20:58:00Z",
        )
        adapter = AuroraForecastAdapter(editions=(ed_2200,), evidence_kind="simulation")
        plan = adapter.plan_aurora(
            site_ids=("st-johns", "whitbourne"),
            arrival_plus_setup_utc="2026-12-23T23:10:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(plan["version"], ADAPTER_VERSION)
        self.assertFalse(plan["supports_setup"])
        self.assertEqual(plan["forecast_support_status"], "unsupported_beyond_forecast_target")
        fs = plan["forecast_support"]
        self.assertEqual(fs["minutes_from_setup_to_target"], -70.0)
        self.assertEqual(fs["forecast_target_utc"], "2026-12-23T22:00:00Z")
        self.assertEqual(fs["arrival_plus_setup_utc"], "2026-12-23T23:10:00Z")
        self.assertEqual(fs["arrival_plus_setup_local"]["iso"], "2026-12-23T19:40:00-03:30")
        self.assertEqual(fs["next_update_utc"], "2026-12-23T21:05:00Z")
        self.assertEqual(fs["next_update_local"]["iso"], "2026-12-23T17:35:00-03:30")
        self.assertEqual(fs["next_update_basis"], "edition_cadence_estimate_not_sla")
        self.assertFalse(plan["silent_fallback_permitted"])
        self.assertEqual(plan["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

    def test_newer_2315_edition_before_cutoff_flips_support_after_cutoff_excluded(self) -> None:
        adapter = build_replay_aurora_fixture(arrival_plus_setup_utc="2026-12-23T23:10:00Z")

        # Cutoff 21:00 UTC: ed2 (received 21:05 UTC) MUST be excluded (ADR 0001).
        at_departure = adapter.plan_aurora(
            site_ids=("st-johns", "whitbourne"),
            arrival_plus_setup_utc="2026-12-23T23:10:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(at_departure["selected_edition"]["edition_id"], "sim-ov-20261223-2200")
        self.assertFalse(at_departure["supports_setup"])
        self.assertEqual(
            at_departure["forecast_support_status"], "unsupported_beyond_forecast_target"
        )
        self.assertEqual(at_departure["selection_audit"]["late_excluded_count"], 1)
        self.assertEqual(
            at_departure["selection_audit"]["excluded_editions"][0]["reason"],
            "receipt_after_cutoff",
        )
        self.assertEqual(at_departure["forecast_support"]["next_update_utc"], "2026-12-23T21:05:00Z")

        # Cutoff 21:10 UTC: ed2 (received 21:05 UTC, target 23:15 UTC) is now eligible.
        reassessment = adapter.plan_aurora(
            site_ids=("st-johns", "whitbourne"),
            arrival_plus_setup_utc="2026-12-23T23:10:00Z",
            decision_cutoff_utc="2026-12-23T21:10:00Z",
        )
        self.assertEqual(reassessment["selected_edition"]["edition_id"], "sim-ov-20261223-2315")
        self.assertTrue(reassessment["supports_setup"])
        self.assertEqual(reassessment["forecast_support_status"], "supported_future_target")
        self.assertEqual(reassessment["forecast_support"]["minutes_from_setup_to_target"], 5.0)
        self.assertEqual(reassessment["selection_audit"]["late_excluded_count"], 0)
        self.assertEqual(reassessment["sites"]["st-johns"]["ovation_probability_pct"], 35)
        self.assertEqual(reassessment["sites"]["st-johns"]["value_status"], "positive")
        self.assertEqual(reassessment["sites"]["whitbourne"]["ovation_probability_pct"], 0)
        self.assertEqual(reassessment["sites"]["whitbourne"]["value_status"], "native_zero")
        self.assertTrue(reassessment["sites"]["whitbourne"]["available"])

    def test_exact_target_match_and_validity_tolerance(self) -> None:
        ed = _sim_edition(
            "ov-exact",
            observation_utc="2026-12-23T20:50:00Z",
            forecast_target_utc="2026-12-23T22:00:00Z",
        )
        exact = evaluate_setup_support(ed, "2026-12-23T22:00:00Z", "2026-12-23T21:00:00Z")
        self.assertTrue(exact["supports_setup"])
        self.assertEqual(exact["forecast_support_status"], "supported_at_setup")
        self.assertEqual(exact["minutes_from_setup_to_target"], 0.0)

        strict_past = evaluate_setup_support(ed, "2026-12-23T22:05:00Z", "2026-12-23T21:00:00Z")
        self.assertFalse(strict_past["supports_setup"])
        self.assertEqual(strict_past["forecast_support_status"], "unsupported_beyond_forecast_target")

        with_tol = evaluate_setup_support(
            ed, "2026-12-23T22:05:00Z", "2026-12-23T21:00:00Z", tolerance_minutes=5
        )
        self.assertTrue(with_tol["supports_setup"])
        self.assertEqual(with_tol["forecast_support_status"], "supported_at_setup")

        with self.assertRaises(EventIndexError):
            evaluate_setup_support(ed, "2026-12-23T22:00:00Z", "2026-12-23T21:00:00Z", tolerance_minutes=-1)

    def test_half_open_interval_validity_and_kp_zero_lead_fallback(self) -> None:
        interval_ed = _sim_edition(
            "ov-interval",
            observation_utc="2026-12-23T20:50:00Z",
            forecast_target_utc="2026-12-23T22:00:00Z",
            valid_end_utc="2026-12-23T22:30:00Z",
        )
        self.assertTrue(
            evaluate_setup_support(interval_ed, "2026-12-23T22:29:00Z", "2026-12-23T21:00:00Z")[
                "supports_setup"
            ]
        )
        self.assertFalse(
            evaluate_setup_support(interval_ed, "2026-12-23T22:30:00Z", "2026-12-23T21:00:00Z")[
                "supports_setup"
            ]
        )

        kp_ed = _sim_edition(
            "ov-kp",
            observation_utc="2026-12-23T21:00:00Z",
            forecast_target_utc="2026-12-23T21:00:00Z",
            release_utc="2026-12-23T21:00:00Z",
            received_utc="2026-12-23T21:00:00Z",
            driver_mode="kp_fallback",
            zero_lead_fallback=True,
        )
        at_now = evaluate_setup_support(kp_ed, "2026-12-23T21:00:00Z", "2026-12-23T21:00:00Z")
        self.assertFalse(at_now["supports_setup"])
        self.assertTrue(at_now["contemporaneous_at_setup"])
        self.assertEqual(at_now["forecast_support_status"], "zero_lead_fallback")
        self.assertTrue(at_now["zero_lead_fallback"])
        self.assertEqual(at_now["next_update_utc"], "2026-12-23T21:05:00Z")

        at_setup = evaluate_setup_support(kp_ed, "2026-12-23T21:30:00Z", "2026-12-23T21:00:00Z")
        self.assertFalse(at_setup["supports_setup"])
        self.assertFalse(at_setup["contemporaneous_at_setup"])
        self.assertEqual(at_setup["forecast_support_status"], "zero_lead_fallback")

        # Contradictory Kp record with positive lead is rejected as invalid_time_support.
        bad_kp = replace(kp_ed, forecast_target_utc="2026-12-23T22:00:00Z")
        self.assertEqual(
            evaluate_setup_support(bad_kp, "2026-12-23T22:00:00Z", "2026-12-23T21:00:00Z")[
                "forecast_support_status"
            ],
            "invalid_time_support",
        )

    def test_unverified_mode_quality_or_missing_release_withholds_support(self) -> None:
        base = _sim_edition("ov-base", forecast_target_utc="2026-12-23T22:00:00Z")
        for mutated in (
            replace(base, driver_mode="unknown"),
            replace(base, quality=None),
            replace(base, quality="poor"),
            replace(base, release_utc=None),
        ):
            res = evaluate_setup_support(mutated, "2026-12-23T22:00:00Z", "2026-12-23T21:00:00Z")
            self.assertFalse(res["supports_setup"])
            self.assertEqual(res["forecast_support_status"], "unverified_forecast_mode")

    def test_invalid_time_support_cases(self) -> None:
        base = _sim_edition("ov-bad")
        for mutated in (
            replace(base, forecast_target_utc="2026-12-23T20:40:00Z"),  # target < obs
            replace(base, valid_end_utc="2026-12-23T22:00:00Z"),  # end == start
            replace(base, release_utc="2026-12-23T20:45:00Z"),  # obs > release
        ):
            res = evaluate_setup_support(mutated, "2026-12-23T22:00:00Z", "2026-12-23T21:00:00Z")
            self.assertFalse(res["supports_setup"])
            self.assertEqual(res["forecast_support_status"], "invalid_time_support")


class NativeZeroVsMissingTests(unittest.TestCase):
    """Critical invariant: valid native 0 is strictly distinct from missing/stale/expired."""

    def test_zero_vs_missing_side_by_side_two_sites(self) -> None:
        adapter = build_replay_aurora_fixture(arrival_plus_setup_utc="2026-12-23T23:10:00Z")
        plan = adapter.plan_aurora(
            site_ids=("st-johns", "whitbourne"),
            arrival_plus_setup_utc="2026-12-23T23:10:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        sj = plan["sites"]["st-johns"]
        wb = plan["sites"]["whitbourne"]

        # Site A: valid native zero
        self.assertEqual(sj["ovation_probability_pct"], 0)
        self.assertIsNotNone(sj["ovation_probability_pct"])
        self.assertEqual(sj["value_status"], "native_zero")
        self.assertTrue(sj["available"])
        self.assertEqual(sj["provider_metric"], PROVIDER_METRIC)
        self.assertEqual(sj["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertEqual(sj["observing_outcomes"], {"visual": "unknown", "camera": "unknown", "telescope": "unknown"})

        # Site B: missing reading (never coerced to 0!)
        self.assertIsNone(wb["ovation_probability_pct"])
        self.assertNotEqual(wb["ovation_probability_pct"], 0)
        self.assertEqual(wb["value_status"], "missing")
        self.assertFalse(wb["available"])
        self.assertEqual(wb["viewing_sectors"], [])
        self.assertEqual(wb["sector_status"], "unknown")

    def test_raw_decoder_distinguishes_zero_missing_corrupt_invalid_stale_expired(self) -> None:
        zero = ovation_reading_from_raw("st-johns", 0, cell_latitude_deg=53.0, cell_native_longitude_deg=307.0)
        self.assertEqual((zero.ovation_probability_pct, zero.value_status, zero.available), (0, "native_zero", True))

        zero_f = ovation_reading_from_raw("st-johns", 0.0, cell_latitude_deg=53.0, cell_native_longitude_deg=307.0)
        self.assertEqual((zero_f.ovation_probability_pct, zero_f.value_status, zero_f.available), (0, "native_zero", True))

        pos = ovation_reading_from_raw("st-johns", 42.5, cell_latitude_deg=53.0, cell_native_longitude_deg=307.0)
        self.assertEqual((pos.ovation_probability_pct, pos.value_status, pos.available), (42.5, "positive", True))

        missing = ovation_reading_from_raw("whitbourne", None)
        self.assertEqual((missing.ovation_probability_pct, missing.value_status, missing.available), (None, "missing", False))

        for bad in (float("nan"), float("inf"), float("-inf"), "0", True, False):
            corrupt = ovation_reading_from_raw("whitbourne", bad)
            self.assertEqual(
                (corrupt.ovation_probability_pct, corrupt.value_status, corrupt.available),
                (None, "corrupt", False),
            )

        for oor in (-0.1, 100.1, 150):
            invalid = ovation_reading_from_raw("whitbourne", oor)
            self.assertEqual(
                (invalid.ovation_probability_pct, invalid.value_status, invalid.available),
                (None, "invalid", False),
            )

        stale = ovation_reading_from_raw("whitbourne", 0, stale=True)
        self.assertEqual((stale.ovation_probability_pct, stale.value_status, stale.available), (None, "stale", False))

        expired = ovation_reading_from_raw("whitbourne", 0, expired=True)
        self.assertEqual((expired.ovation_probability_pct, expired.value_status, expired.available), (None, "expired", False))

    def test_constructor_rejects_zero_missing_conflation(self) -> None:
        with self.assertRaises(EventIndexError):
            SiteOvationReading("st-johns", None, "native_zero", True)
        with self.assertRaises(EventIndexError):
            SiteOvationReading("st-johns", 0, "native_zero", False)
        with self.assertRaises(EventIndexError):
            SiteOvationReading("st-johns", 0, "missing", False)
        with self.assertRaises(EventIndexError):
            SiteOvationReading("st-johns", 0, "stale", False)
        with self.assertRaises(EventIndexError):
            SiteOvationReading("st-johns", 0, "expired", False)
        with self.assertRaises(EventIndexError):
            SiteOvationReading("st-johns", None, "missing", True)
        with self.assertRaises(EventIndexError):
            SiteOvationReading("st-johns", 0, "positive", True)


class ViewingSectorAndHorizonTests(unittest.TestCase):
    def test_110_and_250_km_sectors_for_st_johns_and_whitbourne(self) -> None:
        sj_sectors = compute_viewing_sectors(PUBLIC_SITES["st-johns"], 53.0, 307.0)
        wb_sectors = compute_viewing_sectors(PUBLIC_SITES["whitbourne"], 53.0, 306.0)
        self.assertEqual([s["height_km"] for s in sj_sectors], list(EMISSION_HEIGHTS_KM))
        self.assertEqual([s["height_km"] for s in wb_sectors], list(EMISSION_HEIGHTS_KM))
        for s in sj_sectors + wb_sectors:
            self.assertEqual(s["frame"], FRAME)
            self.assertEqual(s["compass_sector"], "N")
            self.assertIsNone(s["uncertainty_deg"])
            self.assertEqual(s["terrain_status"], "unknown")
        # 250 km red emission layer projects higher than 110 km green layer.
        self.assertGreater(sj_sectors[1]["altitude_deg"], sj_sectors[0]["altitude_deg"])
        self.assertGreater(wb_sectors[1]["altitude_deg"], wb_sectors[0]["altitude_deg"])
        # Matches aurora_geometry.altitude_deg directly.
        expected_110 = altitude_deg(sj_sectors[0]["surface_distance_km"], 110)
        self.assertAlmostEqual(sj_sectors[0]["altitude_deg"], expected_110, places=2)

    def test_zenith_and_magnetic_coordinate_rejection(self) -> None:
        site = PUBLIC_SITES["st-johns"]
        zenith = compute_viewing_sectors(site, site.latitude_deg, site.longitude_deg % 360.0)
        self.assertEqual(zenith[0]["altitude_deg"], 90.0)
        self.assertIsNone(zenith[0]["azimuth_deg"])
        self.assertIsNone(zenith[0]["compass_sector"])
        with self.assertRaises(EventIndexError) as ctx:
            compute_viewing_sectors(site, 53.0, 307.0, coordinate_system="magnetic")
        self.assertEqual(ctx.exception.code, "magnetic_coordinates_unsupported")

    def test_site_matched_horizon_not_borrowed_across_sites(self) -> None:
        ridge = HorizonProfile(
            site_id="st-johns",
            sectors=(HorizonSector(315.0, 45.0, 8.0, 10.0, source="synthetic-north-ridge"),),
            source="synthetic-north-ridge",
            edition="v1",
        )
        # St. John's north cell (53.0, 307.0): ~7.49 deg at 110 km (blocked), ~19+ deg at 250 km (eligible).
        sj_sectors = compute_viewing_sectors(PUBLIC_SITES["st-johns"], 53.0, 307.0, horizon=ridge)
        self.assertEqual(sj_sectors[0]["terrain_status"], "blocked")
        self.assertEqual(sj_sectors[1]["terrain_status"], "eligible")

        # Whitbourne must NOT borrow St. John's horizon profile.
        wb_sectors = compute_viewing_sectors(PUBLIC_SITES["whitbourne"], 53.0, 306.0, horizon=ridge)
        self.assertEqual(wb_sectors[0]["terrain_status"], "unknown")
        self.assertIn("horizon_site_mismatch", wb_sectors[0]["horizon_gaps"])


class EventIndexIntegrationAndNegativeTests(unittest.TestCase):
    def test_event_index_integration_and_cutoff_enforcement(self) -> None:
        adapter = build_replay_aurora_fixture(arrival_plus_setup_utc="2026-12-23T23:10:00Z")
        idx = EventIndex()
        idx.register_adapter(adapter)

        q_dep = EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T04:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=(AURORA_CATEGORY,),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        )
        res_dep = idx.query(q_dep)
        self.assertEqual(res_dep["status"], "ok")
        self.assertEqual(res_dep["deduplication"]["late_excluded_count"], 1)
        self.assertEqual(len(res_dep["events"]), 1)
        ev = res_dep["events"][0]
        self.assertEqual(ev["provider_edition"], "sim-ov-20261223-2200")
        self.assertFalse(ev["metadata"]["supports_setup"])
        self.assertEqual(
            ev["metadata"]["forecast_support_status"], "unsupported_beyond_forecast_target"
        )
        self.assertEqual(ev["metadata"]["site_plans"]["st-johns"]["value_status"], "native_zero")
        self.assertEqual(ev["metadata"]["site_plans"]["st-johns"]["ovation_probability_pct"], 0)
        self.assertEqual(ev["metadata"]["site_plans"]["whitbourne"]["value_status"], "missing")
        self.assertIsNone(ev["metadata"]["site_plans"]["whitbourne"]["ovation_probability_pct"])
        self.assertEqual(ev["site_visibility"]["whitbourne"]["visibility_status"], "unknown")
        self.assertIn("missing_site_track", ev["site_visibility"]["whitbourne"]["missing_reasons"])

        # Reassessment at 21:10 UTC includes ed2 targeting 23:15 UTC.
        q_re = EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T04:00:00Z",
            decision_cutoff_utc="2026-12-23T21:10:00Z",
            categories=(AURORA_CATEGORY,),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        )
        res_re = idx.query(q_re)
        self.assertEqual(res_re["deduplication"]["late_excluded_count"], 0)
        ev_re = res_re["events"][0]
        self.assertEqual(ev_re["provider_edition"], "sim-ov-20261223-2315")
        self.assertTrue(ev_re["metadata"]["supports_setup"])
        self.assertEqual(ev_re["metadata"]["forecast_support_status"], "supported_future_target")

    def test_no_silent_fallback_to_simulation_when_provider_missing(self) -> None:
        sim_adapter = build_replay_aurora_fixture()
        idx = default_event_index(extra_adapters=(sim_adapter,))
        res = idx.query(
            EventQuery(
                start_utc="2026-12-23T21:00:00Z",
                end_utc="2026-12-24T04:00:00Z",
                decision_cutoff_utc="2026-12-23T21:00:00Z",
                categories=(AURORA_CATEGORY,),
                site_ids=("st-johns", "whitbourne"),
                evidence_kinds=("provider",),
            )
        )
        self.assertEqual(res["status"], "coverage_missing")
        self.assertEqual(res["events"], [])
        self.assertFalse(res["silent_fallback_permitted"])

    def test_stale_and_expired_editions_do_not_fall_back_to_older_edition(self) -> None:
        older = _sim_edition(
            "ov-older",
            revision="r1",
            revision_seq=1,
            received_utc="2026-12-23T20:50:00Z",
            expires_utc="2026-12-25T00:00:00Z",
        )
        newer_expired = _sim_edition(
            "ov-expired",
            revision="r2",
            revision_seq=2,
            received_utc="2026-12-23T20:58:00Z",
            expires_utc="2026-12-23T20:59:00Z",
        )
        adapter_exp = AuroraForecastAdapter(editions=(older, newer_expired), evidence_kind="simulation")
        res_exp = adapter_exp.plan_aurora(
            site_ids=("st-johns", "whitbourne"),
            arrival_plus_setup_utc="2026-12-23T22:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(res_exp["availability_status"], "expired")
        self.assertEqual(res_exp["selected_edition"]["edition_id"], "ov-expired")
        self.assertFalse(res_exp["supports_setup"])
        self.assertIsNone(res_exp["sites"]["st-johns"]["ovation_probability_pct"])
        self.assertEqual(res_exp["sites"]["st-johns"]["value_status"], "expired")
        self.assertFalse(res_exp["sites"]["st-johns"]["available"])

        newer_stale = _sim_edition(
            "ov-stale",
            revision="r3",
            revision_seq=3,
            received_utc="2026-12-23T20:59:00Z",
            expires_utc=None,
        )
        adapter_stale = AuroraForecastAdapter(editions=(older, newer_stale), evidence_kind="simulation")
        res_stale = adapter_stale.plan_aurora(
            site_ids=("st-johns", "whitbourne"),
            arrival_plus_setup_utc="2026-12-23T22:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(res_stale["availability_status"], "stale")
        self.assertFalse(res_stale["supports_setup"])
        self.assertIsNone(res_stale["sites"]["st-johns"]["ovation_probability_pct"])
        self.assertEqual(res_stale["sites"]["st-johns"]["value_status"], "stale")
        self.assertFalse(res_stale["sites"]["st-johns"]["available"])

    def test_ambiguous_tie_clock_conflicts_and_privacy_guards(self) -> None:
        ed_a = _sim_edition("ov-a", received_utc="2026-12-23T20:58:00Z")
        ed_b = _sim_edition("ov-b", received_utc="2026-12-23T20:58:00Z", forecast_target_utc="2026-12-23T22:10:00Z")
        amb = AuroraForecastAdapter(editions=(ed_a, ed_b), evidence_kind="simulation").plan_aurora(
            site_ids=("st-johns",),
            arrival_plus_setup_utc="2026-12-23T22:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(amb["forecast_support_status"], "ambiguous_edition")
        self.assertFalse(amb["supports_setup"])

        # Excluded: missing receipt, release after receipt, obs after receipt, release after cutoff.
        bad_editions = (
            _sim_edition("no-rec", received_utc=None),
            _sim_edition("rel-after-rec", release_utc="2026-12-23T20:59:00Z", received_utc="2026-12-23T20:58:00Z"),
            _sim_edition("obs-after-rec", observation_utc="2026-12-23T20:59:00Z", received_utc="2026-12-23T20:58:00Z"),
            _sim_edition("rel-after-cut", release_utc="2026-12-23T21:01:00Z", received_utc="2026-12-23T21:02:00Z"),
        )
        unavail = AuroraForecastAdapter(editions=bad_editions, evidence_kind="simulation").plan_aurora(
            site_ids=("st-johns",),
            arrival_plus_setup_utc="2026-12-23T22:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(unavail["availability_status"], "unavailable")
        self.assertFalse(unavail["supports_setup"])
        self.assertEqual(len(unavail["selection_audit"]["excluded_editions"]), 4)

        # Mixed evidence_kind rejected.
        with self.assertRaises(EventIndexError) as ctx_mix:
            AuroraForecastAdapter(editions=(_sim_edition(evidence_kind="simulation"),), evidence_kind="provider")
        self.assertEqual(ctx_mix.exception.code, "mixed_evidence_kind")

        # Private coordinate keys rejected.
        with self.assertRaises(EventIndexError) as ctx_priv:
            OvationEdition(
                edition_id="priv",
                observation_utc="2026-12-23T20:50:00Z",
                forecast_target_utc="2026-12-23T22:00:00Z",
                metadata={"latitude": 47.5},
            )
        self.assertEqual(ctx_priv.exception.code, "private_coordinates_forbidden")

        # Unknown site rejected.
        adapter = build_replay_aurora_fixture()
        with self.assertRaises(EventIndexError) as ctx_site:
            adapter.plan_aurora(
                site_ids=("private-driveway",),
                arrival_plus_setup_utc="2026-12-23T22:00:00Z",
                decision_cutoff_utc="2026-12-23T21:00:00Z",
            )
        self.assertEqual(ctx_site.exception.code, "unknown_site")

    def test_midnight_crossing_in_st_johns(self) -> None:
        # 2026-12-24T02:55Z == 2026-12-23T23:25-03:30; 2026-12-24T04:00Z == 2026-12-24T00:30-03:30.
        ed = _sim_edition(
            "ov-midnight",
            observation_utc="2026-12-24T02:50:00Z",
            forecast_target_utc="2026-12-24T04:00:00Z",
            release_utc="2026-12-24T02:52:00Z",
            received_utc="2026-12-24T02:55:00Z",
            expires_utc="2026-12-25T02:55:00Z",
        )
        res = evaluate_setup_support(ed, "2026-12-24T03:45:00Z", "2026-12-24T03:25:00Z")
        self.assertTrue(res["crosses_local_midnight"])
        self.assertEqual(res["observation_local"]["local_date"], "2026-12-23")
        self.assertEqual(res["forecast_target_local"]["local_date"], "2026-12-24")
        self.assertEqual(res["next_update_utc"], "2026-12-24T03:30:00Z")
        self.assertEqual(res["next_update_local"]["iso"], "2026-12-24T00:00:00-03:30")


class RetainedCacheIntegrationTests(unittest.TestCase):
    def test_missing_cache_returns_none_without_fixture_fallback(self) -> None:
        ed = load_retained_ovation_edition(cache_path=Path("/nonexistent/m4-cache.sqlite"))
        self.assertIsNone(ed)

    def test_retained_swpc_ovation_replay_offline(self) -> None:
        if not CAMPAIGN_CACHE.exists():
            self.skipTest("Local retained campaign cache not present")
        read_now = datetime(2026, 12, 23, 13, 0, tzinfo=timezone.utc)
        with patch.object(socket.socket, "connect", side_effect=AssertionError("offline replay")):
            ed = load_retained_ovation_edition(
                cache_path=CAMPAIGN_CACHE,
                target_utc="2026-12-22T16:25:00Z",
                cutoff_utc="2026-12-22T15:10:00Z",
                now=read_now,
            )
            self.assertIsNotNone(ed)
            assert ed is not None
            self.assertEqual(ed.evidence_kind, "retained")
            self.assertEqual(ed.attribution, NOAA_ATTRIBUTION)
            self.assertIsNone(ed.release_utc)
            self.assertEqual(ed.driver_mode, "unknown")
            self.assertIsNone(ed.quality)

            adapter = AuroraForecastAdapter(editions=(ed,), evidence_kind="retained")
            plan = adapter.plan_aurora(
                site_ids=("st-johns", "whitbourne"),
                arrival_plus_setup_utc="2026-12-22T16:25:00Z",
                decision_cutoff_utc="2026-12-22T15:10:00Z",
                as_of_utc=read_now.isoformat().replace("+00:00", "Z"),
            )
            self.assertFalse(plan["supports_setup"])
            self.assertEqual(plan["forecast_support_status"], "unverified_forecast_mode")
            for site_id in ("st-johns", "whitbourne"):
                s = plan["sites"][site_id]
                self.assertEqual(s["ovation_probability_pct"], 0)
                self.assertEqual(s["value_status"], "native_zero")
                self.assertTrue(s["available"])
                self.assertEqual([sec["height_km"] for sec in s["viewing_sectors"]], [110, 250])
            # Cross-check against 29-aurora-sightline retained elevations.
            sj_secs = plan["sites"]["st-johns"]["viewing_sectors"]
            self.assertAlmostEqual(sj_secs[0]["azimuth_deg"], 336.219, places=2)
            self.assertAlmostEqual(sj_secs[0]["altitude_deg"], 63.624, places=2)
            self.assertAlmostEqual(sj_secs[1]["altitude_deg"], 77.448, places=2)
            wb_secs = plan["sites"]["whitbourne"]["viewing_sectors"]
            self.assertAlmostEqual(wb_secs[0]["azimuth_deg"], 216.214, places=2)
            self.assertAlmostEqual(wb_secs[0]["altitude_deg"], 61.833, places=2)
            self.assertAlmostEqual(wb_secs[1]["altitude_deg"], 76.484, places=2)


if __name__ == "__main__":
    unittest.main()
