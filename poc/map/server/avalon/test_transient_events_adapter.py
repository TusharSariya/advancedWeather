"""Regression tests for M6.2.5 transient_events_adapter.py (#832)."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import unittest

from .brief_events import (
    PassSample,
    PropagatedPass,
    ShadowDisplacement,
    ShadowPrediction,
    ShadowSite,
)
from .event_geometry import FRAME, EventSpec, PUBLIC_SITES, Provenance, stamp, utc
from .event_index import (
    CoverageSpan,
    EventIndex,
    EventIndexError,
    EventQuery,
    HorizonProfile,
    HorizonSector,
    SkyPoint,
    default_event_index,
)
from .object_geometry import Comet as M5Comet, ECLIPTIC, Identity
from .transient_events_adapter import (
    ADAPTER_VERSION,
    CometRecord,
    FootprintCoverage,
    OccultationContact,
    OccultationRecord,
    OccultationSiteTrack,
    PassSampleRow,
    SatellitePassRecord,
    SatellitePassSiteTrack,
    TRANSIENT_CATEGORIES,
    TransientEventsAdapter,
    TransientProvenance,
    UncertaintySpec,
    build_synthetic_transient_adapter,
    comet_record_from_m5_object,
    normalize_celestrak_omm_rows,
    normalize_mpc_orbit_record,
    normalize_occultwatcher_my_events,
    occultation_record_from_brief_events,
    register_transient_events_adapter,
    satellite_pass_record_from_brief_events,
)


REPO_ROOT = Path(__file__).resolve().parents[4]
REPLAY_CUTOFF = "2026-12-23T21:00:00Z"


def _flat_horizon(site_id: str, min_alt: float = 0.0) -> HorizonProfile:
    return HorizonProfile(
        site_id=site_id,
        sectors=(HorizonSector(0.0, 360.0, min_alt, source="synthetic-flat-horizon"),),
        source="synthetic-flat-horizon",
        edition="v1",
        valid_start_utc="2026-01-01T00:00:00Z",
        valid_end_utc="2028-01-01T00:00:00Z",
    )


def _index_with_synthetic(*, with_horizons: bool = True) -> tuple[EventIndex, TransientEventsAdapter]:
    adapter = build_synthetic_transient_adapter()
    index = EventIndex()
    register_transient_events_adapter(index, adapter)
    if with_horizons:
        index.register_horizon(_flat_horizon("st-johns", 0.0))
        index.register_horizon(_flat_horizon("whitbourne", 0.0))
    return index, adapter


class TransientEventsAdapterTest(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Critical acceptance: Site isolation (no cross-site inheritance)
    # ------------------------------------------------------------------

    def test_occultation_missing_whitbourne_inherits_no_contacts(self) -> None:
        index, adapter = _index_with_synthetic()
        resp = index.query(
            EventQuery(
                start_utc="2026-12-24T01:00:00Z",
                end_utc="2026-12-24T02:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
                categories=("occultation",),
                site_ids=("st-johns", "whitbourne"),
                evidence_kinds=("simulation",),
            )
        )
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(len(resp["events"]), 1)
        self.assertFalse(resp["silent_fallback_permitted"])
        self.assertEqual(resp["probability_claim_status"], "none")

        ev = resp["events"][0]
        self.assertEqual(ev["site_ids"], ["st-johns"])
        self.assertEqual(ev["metadata"]["adapter_version"], ADAPTER_VERSION)
        self.assertTrue(ev["metadata"]["uncertainty"]["shared_path_error"])
        self.assertTrue(ev["metadata"]["observation_reports_excluded"])

        # St. John's gets exact millisecond D/R contacts.
        sj = ev["metadata"]["sites"]["st-johns"]
        self.assertEqual(sj["status"], "resolved")
        self.assertTrue(sj["in_footprint"])
        self.assertEqual(sj["contacts"]["D"]["utc"], "2026-12-24T01:14:22.370Z")
        self.assertEqual(sj["contacts"]["R"]["utc"], "2026-12-24T01:14:30.610Z")
        self.assertEqual(sj["contacts"]["D"]["precision_seconds"], 0.001)
        self.assertEqual(sj["contacts"]["D"]["local"]["local_iso_verbatim"], "2026-12-23T21:44:22.370-03:30")
        self.assertEqual(sj["duration_seconds"], 8.24)
        self.assertEqual(ev["site_visibility"]["st-johns"]["visibility_status"], "visible")

        # Whitbourne MUST remain unknown with zero inherited contacts!
        wb = ev["metadata"]["sites"]["whitbourne"]
        self.assertEqual(wb["status"], "unknown")
        self.assertIsNone(wb["in_footprint"])
        self.assertEqual(wb["contacts"], {})
        self.assertIsNone(wb["duration_seconds"])
        self.assertIn("missing_site_track", wb["missing_reasons"])
        self.assertIn("outside_declared_footprint", wb["missing_reasons"])
        self.assertFalse(wb["silent_fallback_permitted"])
        self.assertEqual(ev["site_visibility"]["whitbourne"]["visibility_status"], "unknown")
        self.assertEqual(ev["site_visibility"]["whitbourne"]["visibility_intervals"], [])
        self.assertIn("missing_site_track", ev["site_visibility"]["whitbourne"]["missing_reasons"])

        # Direct resolve_site check for whitbourne.
        direct_wb = adapter.resolve_site(
            "synthetic-occult-star-2026-12-24",
            "whitbourne",
            decision_cutoff_utc=REPLAY_CUTOFF,
        )
        self.assertEqual(direct_wb["status"], "unknown")
        self.assertEqual(direct_wb["contacts"], {})
        self.assertIn("missing_site_track", direct_wb["missing_reasons"])

        # Querying whitbourne alone must return ZERO events.
        wb_only = index.query(
            EventQuery(
                start_utc="2026-12-24T01:00:00Z",
                end_utc="2026-12-24T02:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
                categories=("occultation",),
                site_ids=("whitbourne",),
                evidence_kinds=("simulation",),
            )
        )
        self.assertEqual(wb_only["events"], [])
        self.assertEqual(wb_only["status"], "empty_search")

    def test_satellite_pass_missing_whitbourne_inherits_no_contacts(self) -> None:
        index, adapter = _index_with_synthetic()
        resp = index.query(
            EventQuery(
                start_utc="2026-12-24T03:00:00Z",
                end_utc="2026-12-24T04:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
                categories=("satellite_pass",),
                site_ids=("st-johns", "whitbourne"),
                evidence_kinds=("simulation",),
            )
        )
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(len(resp["events"]), 1)
        ev = resp["events"][0]
        self.assertEqual(ev["site_ids"], ["st-johns"])
        self.assertEqual(ev["metadata"]["norad_cat_id"], "100123")
        self.assertEqual(ev["metadata"]["element_representation"], "OMM_JSON")
        self.assertEqual(ev["metadata"]["orbital_epoch_utc"], "2026-12-23T12:00:00Z")

        sj = ev["metadata"]["sites"]["st-johns"]
        self.assertEqual(sj["status"], "resolved")
        self.assertEqual(sj["illumination_status"], "illuminated")
        self.assertEqual(sj["shadow_entry_utc"], "2026-12-24T03:29:30.000Z")
        self.assertEqual(len(sj["illumination_intervals"]), 1)
        iv = sj["illumination_intervals"][0]
        self.assertEqual(iv["end_utc"], "2026-12-24T03:29:30.000Z")
        self.assertEqual(iv["clipped_start_by"], "rise")
        self.assertEqual(iv["clipped_end_by"], "shadow_entry")
        # Local midnight crossing in America/St_Johns (03:28Z = 23:58-03:30, 03:31Z = 00:01-03:30)
        self.assertTrue(ev["crosses_local_midnight"])

        # Whitbourne MUST remain unknown with zero inherited pass/illumination data!
        wb = ev["metadata"]["sites"]["whitbourne"]
        self.assertEqual(wb["status"], "unknown")
        self.assertEqual(wb["illumination_status"], "unknown")
        self.assertEqual(wb["illumination_intervals"], [])
        self.assertIsNone(wb["rise_utc"])
        self.assertIsNone(wb["culmination_utc"])
        self.assertIsNone(wb["set_utc"])
        self.assertIsNone(wb["shadow_entry_utc"])
        self.assertIsNone(wb["shadow_exit_utc"])
        self.assertIn("missing_site_track", wb["missing_reasons"])
        self.assertEqual(ev["site_visibility"]["whitbourne"]["visibility_status"], "unknown")

        # Direct resolve_site check.
        direct_wb = adapter.resolve_site(
            "synthetic-pass-100123-2026-12-24",
            "whitbourne",
            decision_cutoff_utc=REPLAY_CUTOFF,
        )
        self.assertEqual(direct_wb["status"], "unknown")
        self.assertEqual(direct_wb["illumination_intervals"], [])

    def test_footprint_declared_but_missing_track_stays_unknown(self) -> None:
        prov = TransientProvenance(
            provider_id="test-occ",
            provider_edition="v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-22T00:00:00Z",
            release_utc="2026-12-23T18:00:00Z",
            received_utc="2026-12-23T18:05:00Z",
            expires_utc="2026-12-26T00:00:00Z",
        )
        rec = OccultationRecord(
            event_id="occ-declared-missing-wb",
            target_body="(123) Test",
            target_star="Gaia-1",
            title="Footprint includes whitbourne without track",
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T01:05:00Z",
            provenance=prov,
            footprint=FootprintCoverage("shadow_corridor", ("st-johns", "whitbourne")),
            uncertainty=UncertaintySpec("declared-synthetic", timing_sigma_seconds=0.2, shared_path_error=True),
            site_tracks={
                "st-johns": OccultationSiteTrack(
                    site_id="st-johns",
                    in_path=True,
                    contacts={
                        "D": OccultationContact("D", "2026-12-24T01:01:00.125Z"),
                        "R": OccultationContact("R", "2026-12-24T01:01:04.375Z"),
                    },
                )
            },
        )
        adapter = TransientEventsAdapter(provider_id="test-occ", evidence_kind="simulation")
        adapter.add_record(rec)
        wb = adapter.resolve_site("occ-declared-missing-wb", "whitbourne", decision_cutoff_utc=REPLAY_CUTOFF)
        self.assertEqual(wb["status"], "unknown")
        self.assertEqual(wb["contacts"], {})
        self.assertEqual(wb["missing_reasons"], ["missing_site_track"])

    def test_footprint_and_site_key_mismatches_fail_closed(self) -> None:
        prov = TransientProvenance(
            provider_id="test-occ",
            provider_edition="v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-22T00:00:00Z",
            received_utc="2026-12-23T18:05:00Z",
            expires_utc="2026-12-26T00:00:00Z",
        )
        with self.assertRaises(EventIndexError) as ctx:
            OccultationRecord(
                event_id="bad-footprint",
                target_body="(1) Test",
                target_star="Gaia-1",
                title="Mismatch footprint",
                valid_start_utc="2026-12-24T01:00:00Z",
                valid_end_utc="2026-12-24T01:05:00Z",
                provenance=prov,
                footprint=FootprintCoverage("shadow_corridor", ("st-johns",)),
                uncertainty=UncertaintySpec("declared", shared_path_error=True),
                site_tracks={"whitbourne": OccultationSiteTrack("whitbourne", True)},
            )
        self.assertEqual(ctx.exception.code, "footprint_site_mismatch")

        with self.assertRaises(EventIndexError) as ctx2:
            OccultationRecord(
                event_id="bad-key",
                target_body="(1) Test",
                target_star="Gaia-1",
                title="Mismatch site key",
                valid_start_utc="2026-12-24T01:00:00Z",
                valid_end_utc="2026-12-24T01:05:00Z",
                provenance=prov,
                footprint=FootprintCoverage("shadow_corridor", ("st-johns", "whitbourne")),
                uncertainty=UncertaintySpec("declared", shared_path_error=True),
                site_tracks={"whitbourne": OccultationSiteTrack("st-johns", True)},
            )
        self.assertEqual(ctx2.exception.code, "site_id_mismatch")

    # ------------------------------------------------------------------
    # 2. Critical acceptance: Expired orbital inputs suppress predictions
    # ------------------------------------------------------------------

    def test_expired_tle_omm_suppresses_satellite_pass_predictions(self) -> None:
        # Epoch is 33 hours before replay cutoff (exceeds 24h limit).
        stale_epoch_prov = TransientProvenance(
            provider_id="test-pass",
            provider_edition="omm-v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-22T12:00:00Z",
            max_orbital_age_seconds=86_400.0,
            release_utc="2026-12-22T14:00:00Z",
            received_utc="2026-12-22T14:05:00Z",
            expires_utc="2026-12-28T00:00:00Z",  # snapshot not expired, BUT orbit IS expired!
        )
        adapter = TransientEventsAdapter(provider_id="test-pass", evidence_kind="simulation")
        adapter.add_record(
            SatellitePassRecord(
                event_id="expired-pass-100123",
                object_name="SYNTHETIC-OLD",
                norad_cat_id=100123,
                title="Expired OMM satellite pass",
                valid_start_utc="2026-12-24T01:20:00Z",
                valid_end_utc="2026-12-24T01:24:00Z",
                provenance=stale_epoch_prov,
                footprint=FootprintCoverage("pass_swath", ("st-johns",)),
                uncertainty=UncertaintySpec("synthetic-tle", timing_sigma_seconds=1.0, shared_path_error=True),
                site_tracks={
                    "st-johns": SatellitePassSiteTrack(
                        site_id="st-johns",
                        samples=(
                            PassSampleRow("2026-12-24T01:20:00Z", -2.0, 5.0, azimuth_deg=210.0),
                            PassSampleRow("2026-12-24T01:22:00Z", 42.0, 3.0, azimuth_deg=280.0),
                            PassSampleRow("2026-12-24T01:24:00Z", -3.0, 1.0, azimuth_deg=350.0),
                        ),
                    )
                },
            )
        )
        index = EventIndex()
        register_transient_events_adapter(index, adapter)
        resp = index.query(
            EventQuery(
                start_utc="2026-12-24T01:00:00Z",
                end_utc="2026-12-24T02:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
                categories=("satellite_pass",),
                site_ids=("st-johns",),
                evidence_kinds=("simulation",),
            )
        )
        self.assertEqual(resp["status"], "expired")
        self.assertEqual(resp["events"], [])
        self.assertEqual(len(resp["unavailable_events"]), 1)
        unavail = resp["unavailable_events"][0]
        meta = unavail["metadata"]
        self.assertEqual(meta["orbital_status"], "expired")
        self.assertEqual(meta["suppressed_reason"], "orbital_elements_expired")
        self.assertTrue(meta["predictions_suppressed"])
        self.assertEqual(meta["predicted_count"], 0)
        self.assertIn("orbital_epoch_too_old", meta["orbital_reasons"])
        self.assertIn("event_window_exceeds_element_age_limit", meta["orbital_reasons"])
        self.assertEqual(meta["sites"]["st-johns"]["illumination_intervals"], [])
        self.assertIsNone(meta["sites"]["st-johns"]["rise_utc"])
        self.assertEqual(unavail["site_visibility"]["st-johns"]["visibility_status"], "unknown")

    def test_pass_window_past_epoch_limit_suppresses_even_before_as_of_expiry(self) -> None:
        # At as_of=2026-12-23T21:00Z epoch is only 9h old, BUT valid_end is 30h after epoch (>24h)!
        prov = TransientProvenance(
            provider_id="test-pass",
            provider_edition="omm-v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-23T12:00:00Z",
            max_orbital_age_seconds=86_400.0,
            release_utc="2026-12-23T14:00:00Z",
            received_utc="2026-12-23T14:05:00Z",
            expires_utc="2026-12-28T00:00:00Z",
        )
        adapter = TransientEventsAdapter(provider_id="test-pass", evidence_kind="simulation")
        adapter.add_record(
            SatellitePassRecord(
                event_id="future-expired-pass",
                object_name="SYNTHETIC-FUTURE",
                norad_cat_id=100124,
                title="Pass extending past element age limit",
                valid_start_utc="2026-12-24T17:55:00Z",
                valid_end_utc="2026-12-24T18:05:00Z",
                provenance=prov,
                footprint=FootprintCoverage("pass_swath", ("st-johns",)),
                uncertainty=UncertaintySpec("synthetic-tle", shared_path_error=True),
                site_tracks={
                    "st-johns": SatellitePassSiteTrack(
                        site_id="st-johns",
                        samples=(
                            PassSampleRow("2026-12-24T17:55:00Z", -1.0, 5.0, azimuth_deg=180.0),
                            PassSampleRow("2026-12-24T18:00:00Z", 50.0, 5.0, azimuth_deg=270.0),
                            PassSampleRow("2026-12-24T18:05:00Z", -1.0, 5.0, azimuth_deg=0.0),
                        ),
                    )
                },
            )
        )
        res = adapter.resolve_site("future-expired-pass", "st-johns", decision_cutoff_utc=REPLAY_CUTOFF)
        self.assertEqual(res["status"], "expired")
        self.assertTrue(res["predictions_suppressed"])
        self.assertEqual(res["suppressed_reason"], "orbital_elements_expired")
        self.assertIn("event_window_exceeds_element_age_limit", res["orbital_reasons"])
        self.assertEqual(res["illumination_intervals"], [])

    def test_expired_occultation_and_comet_suppress_predictions(self) -> None:
        # Occultation with expired astrometry (>14d old)
        exp_occ_prov = TransientProvenance(
            provider_id="test-exp",
            provider_edition="v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-01T00:00:00Z",
            max_orbital_age_seconds=14.0 * 86_400.0,
            release_utc="2026-12-01T01:00:00Z",
            received_utc="2026-12-01T01:05:00Z",
            expires_utc="2026-12-30T00:00:00Z",
        )
        # Comet with expired snapshot expires_utc <= as_of_utc
        exp_comet_prov = TransientProvenance(
            provider_id="test-exp",
            provider_edition="v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-20T00:00:00Z",
            release_utc="2026-12-20T01:00:00Z",
            received_utc="2026-12-20T01:05:00Z",
            expires_utc=REPLAY_CUTOFF,
        )
        adapter = TransientEventsAdapter(provider_id="test-exp", evidence_kind="simulation")
        adapter.add_record(
            OccultationRecord(
                event_id="expired-occ",
                target_body="(777) Old",
                target_star="Gaia-old",
                title="Expired occultation astrometry",
                valid_start_utc="2026-12-24T01:00:00Z",
                valid_end_utc="2026-12-24T01:02:00Z",
                provenance=exp_occ_prov,
                footprint=FootprintCoverage("shadow_corridor", ("st-johns",)),
                uncertainty=UncertaintySpec("declared", timing_sigma_seconds=0.5, shared_path_error=True),
                site_tracks={
                    "st-johns": OccultationSiteTrack(
                        site_id="st-johns",
                        in_path=True,
                        contacts={
                            "D": OccultationContact("D", "2026-12-24T01:00:10.500Z"),
                            "R": OccultationContact("R", "2026-12-24T01:00:18.250Z"),
                        },
                    )
                },
            )
        )
        adapter.add_record(
            CometRecord(
                event_id="expired-comet",
                designation="C/2026 Z9",
                title="Expired comet orbit",
                valid_start_utc="2026-12-24T00:00:00Z",
                valid_end_utc="2026-12-24T02:00:00Z",
                provenance=exp_comet_prov,
                footprint=FootprintCoverage("point_list", ("st-johns",)),
                uncertainty=UncertaintySpec("declared", angular_sigma_arcsec=20.0),
                site_tracks={"st-johns": (SkyPoint("2026-12-24T01:00:00Z", 250.0, 20.0),)},
            )
        )
        index = EventIndex()
        register_transient_events_adapter(index, adapter)

        occ_resp = index.query(
            EventQuery(
                start_utc="2026-12-24T00:00:00Z",
                end_utc="2026-12-24T03:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
                categories=("occultation",),
                site_ids=("st-johns",),
                evidence_kinds=("simulation",),
            )
        )
        self.assertEqual(occ_resp["status"], "expired")
        self.assertEqual(occ_resp["events"], [])
        self.assertEqual(occ_resp["unavailable_events"][0]["metadata"]["sites"]["st-johns"]["contacts"], {})
        self.assertEqual(occ_resp["unavailable_events"][0]["metadata"]["suppressed_reason"], "orbital_elements_expired")

        comet_resp = index.query(
            EventQuery(
                start_utc="2026-12-24T00:00:00Z",
                end_utc="2026-12-24T03:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
                categories=("comet",),
                site_ids=("st-johns",),
                evidence_kinds=("simulation",),
            )
        )
        self.assertEqual(comet_resp["status"], "expired")
        self.assertEqual(comet_resp["events"], [])
        self.assertTrue(comet_resp["unavailable_events"][0]["metadata"]["predictions_suppressed"])
        self.assertEqual(comet_resp["unavailable_events"][0]["metadata"]["predicted_count"], 0)

    def test_missing_expires_and_missing_epoch_mark_stale_and_suppress(self) -> None:
        no_exp = TransientProvenance(
            provider_id="test-stale",
            provider_edition="v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-23T12:00:00Z",
            received_utc="2026-12-23T18:00:00Z",
            expires_utc=None,
        )
        no_epoch = TransientProvenance(
            provider_id="test-stale",
            provider_edition="v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc=None,
            received_utc="2026-12-23T18:00:00Z",
            expires_utc="2026-12-28T00:00:00Z",
        )
        adapter = TransientEventsAdapter(provider_id="test-stale", evidence_kind="simulation")
        adapter.add_record(
            CometRecord(
                event_id="stale-no-exp",
                designation="C/2026 S1",
                title="Stale comet no expires",
                valid_start_utc="2026-12-24T00:00:00Z",
                valid_end_utc="2026-12-24T02:00:00Z",
                provenance=no_exp,
                footprint=FootprintCoverage("point_list", ("st-johns",)),
                uncertainty=UncertaintySpec("declared"),
                site_tracks={"st-johns": (SkyPoint("2026-12-24T01:00:00Z", 250.0, 20.0),)},
            )
        )
        adapter.add_record(
            CometRecord(
                event_id="stale-no-epoch",
                designation="C/2026 S2",
                title="Stale comet no epoch",
                valid_start_utc="2026-12-24T00:00:00Z",
                valid_end_utc="2026-12-24T02:00:00Z",
                provenance=no_epoch,
                footprint=FootprintCoverage("point_list", ("st-johns",)),
                uncertainty=UncertaintySpec("declared"),
                site_tracks={"st-johns": (SkyPoint("2026-12-24T01:00:00Z", 250.0, 20.0),)},
            )
        )
        r1 = adapter.resolve_site("stale-no-exp", "st-johns", decision_cutoff_utc=REPLAY_CUTOFF)
        self.assertEqual(r1["status"], "stale")
        self.assertTrue(r1["predictions_suppressed"])
        self.assertIn("missing_expires", r1["orbital_reasons"])

        r2 = adapter.resolve_site("stale-no-epoch", "st-johns", decision_cutoff_utc=REPLAY_CUTOFF)
        self.assertEqual(r2["status"], "stale")
        self.assertTrue(r2["predictions_suppressed"])
        self.assertIn("missing_orbital_epoch", r2["orbital_reasons"])

    # ------------------------------------------------------------------
    # 3. Subsecond precision, shadow clipping, dark pass vs unknown
    # ------------------------------------------------------------------

    def test_fractional_shadow_entry_and_exit_precision(self) -> None:
        # Sunlight clearance crosses 0 at exact +0.615s and +2.250s.
        track = SatellitePassSiteTrack(
            site_id="st-johns",
            precision_seconds=0.001,
            samples=(
                PassSampleRow("2026-12-24T03:29:00.000Z", -1.0, 2.0, azimuth_deg=250.0),
                PassSampleRow("2026-12-24T03:29:01.000Z", 10.0, 1.23, azimuth_deg=255.0),
                PassSampleRow("2026-12-24T03:29:02.000Z", 20.0, -0.77, azimuth_deg=260.0),
                PassSampleRow("2026-12-24T03:29:03.000Z", 30.0, -0.25, azimuth_deg=265.0),
                PassSampleRow("2026-12-24T03:29:04.000Z", 25.0, 0.75, azimuth_deg=270.0),
                PassSampleRow("2026-12-24T03:29:05.000Z", -2.0, 2.0, azimuth_deg=275.0),
            ),
        )
        self.assertEqual(track.shadow_entry_utc, "2026-12-24T03:29:01.615Z")
        self.assertEqual(track.shadow_exit_utc, "2026-12-24T03:29:03.250Z")
        self.assertEqual(len(track.illumination_intervals), 2)
        first, second = track.illumination_intervals
        self.assertEqual(first.end_utc, "2026-12-24T03:29:01.615Z")
        self.assertEqual(first.clipped_end_by, "shadow_entry")
        self.assertEqual(second.start_utc, "2026-12-24T03:29:03.250Z")
        self.assertEqual(second.clipped_start_by, "shadow_exit")
        self.assertEqual(second.clipped_end_by, "set")
        first_dict = first.to_dict()
        self.assertEqual(first_dict["end_local"]["local_iso_verbatim"], "2026-12-23T23:59:01.615-03:30")

    def test_dark_pass_distinct_from_unknown(self) -> None:
        dark = SatellitePassSiteTrack(
            site_id="st-johns",
            samples=(
                PassSampleRow("2026-12-24T03:29:00Z", -1.0, -5.0, azimuth_deg=200.0),
                PassSampleRow("2026-12-24T03:30:00Z", 35.0, -6.0, azimuth_deg=270.0),
                PassSampleRow("2026-12-24T03:31:00Z", -1.0, -7.0, azimuth_deg=340.0),
            ),
        )
        empty = SatellitePassSiteTrack(site_id="st-johns")
        self.assertEqual(dark.illumination_status, "dark_pass")
        self.assertEqual(dark.illumination_intervals, ())
        self.assertEqual(empty.illumination_status, "unknown")

    # ------------------------------------------------------------------
    # 4. Comet metadata & M5 bridges (brief_events + object_geometry)
    # ------------------------------------------------------------------

    def test_comet_preserves_motion_elongation_and_per_site_tracks(self) -> None:
        index, _adapter = _index_with_synthetic()
        resp = index.query(
            EventQuery(
                start_utc="2026-12-24T00:00:00Z",
                end_utc="2026-12-24T04:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
                categories=("comet",),
                site_ids=("st-johns", "whitbourne"),
                evidence_kinds=("simulation",),
            )
        )
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(len(resp["events"]), 1)
        ev = resp["events"][0]
        meta = ev["metadata"]
        self.assertEqual(meta["designation"], "C/2026 A1 (Synthetic)")
        self.assertEqual(meta["orbital_epoch_utc"], "2026-12-20T00:00:00Z")
        self.assertEqual(meta["native_epoch_text"], "2461394.5")
        self.assertEqual(meta["observation_arc_days"], 42.0)
        self.assertEqual(meta["motion_deg_per_hour"], 0.048)
        self.assertEqual(meta["solar_elongation_deg"], 58.5)
        self.assertEqual(meta["coma_diameter_arcmin"], 4.2)
        self.assertEqual(meta["tail_length_deg"], 1.1)
        self.assertEqual(ev["site_visibility"]["st-johns"]["visibility_status"], "visible")
        self.assertEqual(ev["site_visibility"]["whitbourne"]["visibility_status"], "visible")

    def test_m5_bridges_preserve_brief_events_and_object_geometry(self) -> None:
        start = "2027-01-10T01:00:00Z"
        end = "2027-01-10T02:00:00Z"
        cutoff = "2027-01-10T00:30:00Z"
        now = utc(cutoff)
        sites = (PUBLIC_SITES["st-johns"], PUBLIC_SITES["whitbourne"])
        specs = tuple(EventSpec("synthetic-star", s, cutoff, start, end) for s in sites)
        m5_prov = Provenance(
            "simulated geometry", "synthetic", "UTC", "synthetic local along/cross track",
            None, ("fixture-v1",), "linear-circular-shadow", start, end, None,
            "Declared synthetic timing error", None, None,
            "2027-01-09T23:00:00Z", "2027-01-10T00:00:00Z", None, "synthetic",
        )
        shadow = ShadowPrediction(
            "synthetic-star", "2027-01-10T01:21:05.500000Z", 5, 2,
            (ShadowSite(sites[0], 8, 2), ShadowSite(sites[1], 12, 5)), 0.25, m5_prov,
        )
        draw = ShadowDisplacement("synthetic-world-01", 8, 2)
        t_prov = TransientProvenance(
            provider_id="m5-bridge",
            provider_edition="fixture-v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2027-01-09T12:00:00Z",
            release_utc="2027-01-09T23:00:00Z",
            received_utc="2027-01-10T00:00:00Z",
            expires_utc="2027-01-11T00:00:00Z",
        )
        occ_rec = occultation_record_from_brief_events(
            event_id="m5-occ-bridge",
            target_body="synthetic-body",
            target_star="synthetic-star",
            title="Bridged M5 occultation",
            specs=specs,
            prediction=shadow,
            displacement=draw,
            now=now,
            max_timing_error_seconds=1.0,
            provenance=t_prov,
            cross_track_sigma_km=4.0,
            precision_seconds=0.001,
        )
        self.assertTrue(occ_rec.uncertainty.shared_path_error)
        self.assertEqual(occ_rec.uncertainty.error_structure_id, "synthetic-world-01")
        self.assertEqual(occ_rec.site_tracks["st-johns"].contacts["D"].utc, "2027-01-10T01:21:03.000Z")
        self.assertEqual(occ_rec.site_tracks["st-johns"].contacts["R"].utc, "2027-01-10T01:21:08.000Z")
        self.assertEqual(occ_rec.site_tracks["whitbourne"].contacts["D"].utc, "2027-01-10T01:21:05.500Z")
        self.assertEqual(occ_rec.site_tracks["whitbourne"].contacts["R"].utc, "2027-01-10T01:21:09.500Z")

        # Pass bridge
        p_spec = EventSpec("synthetic-100123", sites[0], cutoff, "2027-01-10T01:20:00Z", "2027-01-10T01:22:00Z")
        p_prov = replace(m5_prov, frame=FRAME, support="piecewise-linear-pass",
                         valid_start_utc=p_spec.start_utc, valid_end_utc=p_spec.end_utc, cadence_seconds=10)
        m5_pass = PropagatedPass(
            p_spec.target, p_spec.site, "2027-01-09T12:00:00Z", 86400, 1,
            tuple(PassSample(stamp(utc(p_spec.start_utc) + timedelta(seconds=t)),
                             45 - abs(t - 60), max(35 - t, t - 55))
                  for t in range(0, 121, 10)),
            p_prov,
        )
        pass_rec = satellite_pass_record_from_brief_events(
            event_id="m5-pass-bridge",
            object_name="SYNTHETIC",
            norad_cat_id=100123,
            title="Bridged M5 satellite pass",
            spec=p_spec,
            source=m5_pass,
            now=now,
            max_timing_error_seconds=10.0,
            provenance=t_prov,
            element_representation="OMM_JSON",
        )
        self.assertEqual(pass_rec.site_ids, ("st-johns",))
        self.assertEqual(len(pass_rec.site_tracks["st-johns"].illumination_intervals), 2)

        # Comet bridge
        m5_comet = M5Comet(
            Identity("synthetic-comet", "Synthetic Comet"),
            replace(m5_prov, frame=ECLIPTIC),
            "2027-01-10T00:00:00Z", 2.0, 0.4, 15.0, 50.0, 40.0, 10.0, 110.0, 8.5,
        )
        comet_rec = comet_record_from_m5_object(
            event_id="m5-comet-bridge",
            comet=m5_comet,
            title="Bridged M5 comet",
            provenance=t_prov,
            site_tracks={"st-johns": (SkyPoint("2027-01-10T01:00:00Z", 66.39, 17.99),)},
            uncertainty=UncertaintySpec("synthetic-m5", angular_sigma_arcsec=1800.0),
            valid_start_utc=start,
            valid_end_utc=end,
            motion_deg_per_hour=0.04,
            solar_elongation_deg=62.0,
        )
        self.assertEqual(comet_rec.designation, "synthetic-comet")
        self.assertEqual(comet_rec.total_magnitude, 8.5)

    # ------------------------------------------------------------------
    # 5. ADR 0001 late-cutoff exclusion & ADR 0002 no silent fallback
    # ------------------------------------------------------------------

    def test_late_orbital_update_excluded_before_cutoff(self) -> None:
        adapter = TransientEventsAdapter(provider_id="test-cutoff", evidence_kind="simulation")
        r1_prov = TransientProvenance(
            provider_id="test-cutoff",
            provider_edition="ed-1",
            revision="r1",
            revision_seq=1,
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-23T12:00:00Z",
            release_utc="2026-12-23T18:00:00Z",
            received_utc="2026-12-23T18:05:00Z",
            expires_utc="2026-12-25T12:00:00Z",
        )
        r2_late_prov = TransientProvenance(
            provider_id="test-cutoff",
            provider_edition="ed-2",
            revision="r2-late",
            revision_seq=2,
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-23T20:00:00Z",
            release_utc="2026-12-23T21:05:00Z",
            received_utc="2026-12-23T21:10:00Z",  # AFTER 21:00Z cutoff!
            expires_utc="2026-12-25T12:00:00Z",
        )
        for prov, mag in ((r1_prov, 8.2), (r2_late_prov, 6.1)):
            adapter.add_record(
                CometRecord(
                    event_id="cutoff-comet",
                    designation="C/2026 K1",
                    title="Cutoff exclusion test comet",
                    valid_start_utc="2026-12-24T00:00:00Z",
                    valid_end_utc="2026-12-24T02:00:00Z",
                    provenance=prov,
                    footprint=FootprintCoverage("point_list", ("st-johns",)),
                    uncertainty=UncertaintySpec("declared"),
                    total_magnitude=mag,
                    site_tracks={"st-johns": (SkyPoint("2026-12-24T01:00:00Z", 250.0, 22.0),)},
                )
            )
        index = EventIndex()
        register_transient_events_adapter(index, adapter)
        resp = index.query(
            EventQuery(
                start_utc="2026-12-24T00:00:00Z",
                end_utc="2026-12-24T02:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
                categories=("comet",),
                site_ids=("st-johns",),
                evidence_kinds=("simulation",),
            )
        )
        self.assertEqual(len(resp["events"]), 1)
        self.assertEqual(resp["events"][0]["revision"], "r1")
        self.assertEqual(resp["events"][0]["metadata"]["total_magnitude"], 8.2)
        self.assertEqual(resp["deduplication"]["late_excluded_count"], 1)
        self.assertEqual(resp["deduplication"]["excluded_editions"][0]["reason"], "receipt_after_cutoff")

        direct = adapter.resolve_site("cutoff-comet", "st-johns", decision_cutoff_utc=REPLAY_CUTOFF)
        self.assertEqual(direct["revision"], "r1")
        self.assertEqual(direct["excluded_editions"], [{"revision": "r2-late", "reason": "receipt_after_cutoff"}])

    def test_no_silent_fallback_to_simulation_when_provider_requested(self) -> None:
        index, _sim_adapter = _index_with_synthetic()
        empty_provider = TransientEventsAdapter(provider_id="empty-live-provider", evidence_kind="provider")
        register_transient_events_adapter(index, empty_provider)
        resp = index.query(
            EventQuery(
                start_utc="2026-12-24T00:00:00Z",
                end_utc="2026-12-24T04:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
                categories=TRANSIENT_CATEGORIES,
                site_ids=("st-johns", "whitbourne"),
                evidence_kinds=("provider",),
            )
        )
        self.assertEqual(resp["status"], "coverage_missing")
        self.assertEqual(resp["events"], [])
        self.assertFalse(resp["silent_fallback_permitted"])
        self.assertEqual(resp["probability_claim_status"], "none")

    def test_evidence_kind_mismatch_and_default_index_isolation(self) -> None:
        # Synthetic adapter is NOT wired into default_event_index().
        default_idx = default_event_index()
        ids = {row["provider_id"] for row in default_idx.registry.list_adapters()}
        self.assertNotIn("synthetic-transient-fixture", ids)

        # Plugs cleanly into default_event_index(extra_adapters=...).
        plugged = default_event_index(extra_adapters=(build_synthetic_transient_adapter(),))
        ids_plugged = {row["provider_id"] for row in plugged.registry.list_adapters()}
        self.assertIn("synthetic-transient-fixture", ids_plugged)

        # Mixing record evidence_kind with adapter evidence_kind raises.
        provider_adapter = TransientEventsAdapter(provider_id="strict-provider", evidence_kind="provider")
        sim_prov = TransientProvenance(
            provider_id="strict-provider",
            provider_edition="v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-23T12:00:00Z",
            received_utc="2026-12-23T18:00:00Z",
            expires_utc="2026-12-25T12:00:00Z",
        )
        with self.assertRaises(EventIndexError) as ctx:
            provider_adapter.add_record(
                CometRecord(
                    event_id="mixed-kind",
                    designation="C/2026 M1",
                    title="Mixed evidence kind",
                    valid_start_utc="2026-12-24T00:00:00Z",
                    valid_end_utc="2026-12-24T02:00:00Z",
                    provenance=sim_prov,
                    footprint=FootprintCoverage("point_list", ("st-johns",)),
                    uncertainty=UncertaintySpec("declared"),
                )
            )
        self.assertEqual(ctx.exception.code, "evidence_kind_mismatch")

    # ------------------------------------------------------------------
    # 6. Offline source-contract normalizers & validation failures
    # ------------------------------------------------------------------

    def test_source_contract_normalizers_with_repo_fixtures(self) -> None:
        # OccultWatcher fixture
        occ_fixture = json.loads((REPO_ROOT / "docs/experiments/source-occult/fixture.json").read_text())
        occ_rec = normalize_occultwatcher_my_events(
            occ_fixture,
            event_id="ow-fixture-75",
            site_id_by_station={1: "st-johns"},
            evidence_kind="simulation",
            expires_utc="2027-01-11T00:00:00Z",
            orbital_epoch_utc="2027-01-09T00:00:00Z",
        )
        self.assertEqual(occ_rec.site_ids, ("st-johns",))
        self.assertNotIn("whitbourne", occ_rec.site_tracks)
        self.assertEqual(occ_rec.uncertainty.timing_sigma_seconds, 2.0)
        self.assertTrue(occ_rec.observation_reports_excluded)

        # CelesTrak JSON & CSV fixture (6-digit NORAD ID preserved!)
        ct_fixture = json.loads((REPO_ROOT / "docs/experiments/source-celestrak/fixture.json").read_text())
        json_rows = normalize_celestrak_omm_rows(
            ct_fixture["json"],
            received_utc=ct_fixture["received"],
            expires_utc="2027-01-10T12:00:00Z",
            evidence_kind="simulation",
        )
        csv_rows = normalize_celestrak_omm_rows(
            ct_fixture["csv"],
            received_utc=ct_fixture["received"],
            expires_utc="2027-01-10T12:00:00Z",
            evidence_kind="simulation",
        )
        self.assertEqual(json_rows[0]["norad_cat_id"], "100123")
        self.assertEqual(csv_rows[0]["norad_cat_id"], "100123")
        self.assertEqual(json_rows[0]["orbital_epoch_utc"], csv_rows[0]["orbital_epoch_utc"])
        self.assertEqual(json_rows[0]["element_representation"], "OMM_JSON")
        self.assertEqual(csv_rows[0]["element_representation"], "OMM_CSV")

        # MPC fixture
        mpc_fixture = json.loads((REPO_ROOT / "docs/experiments/source-mpc/fixture.json").read_text())
        mpc_norm = normalize_mpc_orbit_record(
            mpc_fixture[0],
            evidence_kind="simulation",
            expires_utc="2027-01-20T00:00:00Z",
        )
        self.assertEqual(mpc_norm["designation"], "synthetic-object")
        self.assertEqual(mpc_norm["revision"], "A")
        self.assertEqual(mpc_norm["native_epoch_text"], "2461410.5")
        self.assertEqual(mpc_norm["frame"], "synthetic-ecliptic")
        self.assertEqual(mpc_norm["arc"], "synthetic-10-days")

    def test_validation_rejects_tle_overflow_private_coords_and_naive_timestamps(self) -> None:
        valid_prov = TransientProvenance(
            provider_id="val-test",
            provider_edition="v1",
            revision="r1",
            evidence_kind="simulation",
            orbital_epoch_utc="2026-12-23T12:00:00Z",
            received_utc="2026-12-23T18:00:00Z",
            expires_utc="2026-12-25T12:00:00Z",
        )

        # Legacy 5-digit TLE rejects 6-digit NORAD ID.
        with self.assertRaises(EventIndexError) as ctx_tle:
            SatellitePassRecord(
                event_id="tle-overflow",
                object_name="LONG-ID",
                norad_cat_id=100123,
                title="Legacy TLE overflow test",
                valid_start_utc="2026-12-24T01:00:00Z",
                valid_end_utc="2026-12-24T01:05:00Z",
                provenance=valid_prov,
                footprint=FootprintCoverage("pass_swath", ("st-johns",)),
                uncertainty=UncertaintySpec("declared"),
                element_representation="TLE",
            )
        self.assertEqual(ctx_tle.exception.code, "legacy_tle_id_overflow")

        # Private coordinate keys rejected in comet orbital_elements.
        with self.assertRaises(EventIndexError) as ctx_priv:
            CometRecord(
                event_id="priv-coord",
                designation="C/2026 P1",
                title="Private coord test",
                valid_start_utc="2026-12-24T00:00:00Z",
                valid_end_utc="2026-12-24T01:00:00Z",
                provenance=valid_prov,
                footprint=FootprintCoverage("point_list", ("st-johns",)),
                uncertainty=UncertaintySpec("declared"),
                orbital_elements={"nested": {"home_lat": 47.5}},
            )
        self.assertEqual(ctx_priv.exception.code, "private_coordinates_forbidden")

        # Raw coordinate pair rejected in title.
        with self.assertRaises(EventIndexError) as ctx_raw:
            CometRecord(
                event_id="raw-coord-text",
                designation="C/2026 P2",
                title="Target near 47.561, -52.712",
                valid_start_utc="2026-12-24T00:00:00Z",
                valid_end_utc="2026-12-24T01:00:00Z",
                provenance=valid_prov,
                footprint=FootprintCoverage("point_list", ("st-johns",)),
                uncertainty=UncertaintySpec("declared"),
            )
        self.assertEqual(ctx_raw.exception.code, "private_coordinates_forbidden")

        # Naive timestamp without UTC offset rejected.
        with self.assertRaises(EventIndexError) as ctx_tz:
            OccultationContact("D", "2026-12-24T01:14:22.370")
        self.assertEqual(ctx_tz.exception.code, "missing_or_invalid_offset")

        # Outside-path occultation cannot carry D/R contacts.
        with self.assertRaises(EventIndexError) as ctx_out:
            OccultationSiteTrack(
                site_id="st-johns",
                in_path=False,
                contacts={"D": OccultationContact("D", "2026-12-24T01:14:22.370Z")},
            )
        self.assertEqual(ctx_out.exception.code, "outside_path_cannot_have_contacts")

        # Observation reports cannot be used as prediction inputs.
        with self.assertRaises(EventIndexError) as ctx_obs:
            OccultationRecord(
                event_id="obs-report-bad",
                target_body="(1) Test",
                target_star="Gaia-1",
                title="Bad observation report flag",
                valid_start_utc="2026-12-24T01:00:00Z",
                valid_end_utc="2026-12-24T01:05:00Z",
                provenance=valid_prov,
                footprint=FootprintCoverage("shadow_corridor", ("st-johns",)),
                uncertainty=UncertaintySpec("declared"),
                observation_reports_excluded=False,
            )
        self.assertEqual(ctx_obs.exception.code, "observation_reports_forbidden")


if __name__ == "__main__":
    unittest.main()
